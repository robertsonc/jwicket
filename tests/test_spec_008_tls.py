"""Spec 008 (TLS and certificate provisioning) matches the code it describes, and is linked where it says.

Stdlib only, Python 3.7 syntax, no network, no device. The spec is Proposed; these tests check what it states
as true of the code today, its decision and acceptance tables, its mapping of Q-TLS-01's pass criteria, and the
links to it from governance, ADR 0003 and Spec 006, and the parity ledger row it covers. Tests that need a real
certificate make one with the ``openssl`` command and skip when it is missing. They show what this machine's
Python and OpenSSL do, not what the on-box ``ssl`` module does.
"""

from __future__ import annotations

import ast
import contextlib
import csv
import hashlib
import inspect
import os
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Dict, List, Optional, Set, Tuple, cast
from unittest import mock

import fakes_junos as f
from install_support import plan

from jwicket import app as app_mod
from jwicket import settings as S
from jwicket.settings import AuthSettings, ConfigError, LogSettings, ServerSettings, Settings
from jwicket.web.http import COOKIE_TLS, HSTS
from jwicket.web.server import make_tls_context
from jwicket_install import transport

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
SPEC = ROOT / "docs" / "specs" / "008-tls-and-certificates.md"
GOVERNANCE = ROOT / "docs" / "governance.md"
ADR_0003 = ROOT / "docs" / "adr" / "0003-tls-off-loopback.md"
SPEC_006 = ROOT / "docs" / "specs" / "006-installation.md"
LEDGER = ROOT / "docs" / "parity" / "jweb-24.4.csv"
SPEC_FILE = "008-tls-and-certificates.md"
OPENSSL = shutil.which("openssl")
CRYPTOGRAPHY = f.cryptography_works()

# The numbered sections Spec 008 keeps, in the template's order (docs/specs/000-template.md, rule 3).
SECTIONS = (
    "Status",
    "Problem",
    "Users and jobs",
    "Scope and non-scope",
    "Principles",
    "Behaviour",
    "Data sources",
    "Junos semantics this depends on",
    "What is verified, inferred and unknown, in one place",
    "UI requirements",
    "Security considerations",
    "Acceptance tests",
    "Qualification needed",
    "What this spec needs from other documents",
    "Open questions",
)
AC_ID = re.compile(r"\bAC-008-[0-9]{2}\b")
HEADING = re.compile(r"^(#{1,6})\s")


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(body: str, heading: str) -> str:
    """The lines under ``heading`` (an exact heading line), up to the next heading of its level or higher."""
    lines = body.splitlines()
    start = lines.index(heading)
    level = len(heading) - len(heading.lstrip("#"))
    found: List[str] = []
    for line in lines[start + 1 :]:
        match = HEADING.match(line)
        if match and len(match.group(1)) <= level:
            break
        found.append(line)
    return "\n".join(found)


def table_rows(body: str) -> List[List[str]]:
    """The cells of every Markdown table row in ``body``, separator rows left out."""
    rows: List[List[str]] = []
    for line in body.splitlines():
        if line.startswith("|") and not re.match(r"^\|\s*-", line):
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def methods_by_class(path: Path) -> Dict[str, Set[str]]:
    """Each top-level class in ``path`` and the methods defined in its own body (not inherited)."""
    tree = ast.parse(text(path), filename=str(path))
    return {
        node.name: {item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }


def q_tls_01_pass_criteria() -> List[str]:
    """Q-TLS-01's pass criteria in governance.md, split at '; ' as the entry writes them."""
    entry = section(text(GOVERNANCE), "#### Q-TLS-01 On-box TLS")
    joined = " ".join(line.strip() for line in entry.splitlines())
    match = re.search(r"- \*\*Pass:\*\* (.*?) - \*\*Platforms:\*\*", joined)
    assert match is not None, "governance.md: Q-TLS-01 has no Pass bullet followed by Platforms"
    return [part.strip().rstrip(".") for part in match.group(1).split("; ")]


class SpecDocumentTests(unittest.TestCase):
    """The spec keeps the template's shape, proposes all eight decisions, and claims nothing it has not met."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = text(SPEC)

    def test_status_is_proposed_and_nothing_is_accepted(self) -> None:
        rows = {row[0]: row[1] for row in table_rows(self.spec.split("\n## ", 1)[0]) if len(row) == 2}
        status = rows["Status"]
        self.assertTrue(status.startswith("**Proposed.**"), status)
        self.assertIn("Nothing in it is accepted", status)
        self.assertIn("Nothing qualified", status)
        self.assertNotIn("Accepted", status)

    def test_sections_follow_the_template_order(self) -> None:
        numbered = re.findall(r"^## ([0-9]+)\. (.+)$", self.spec, re.MULTILINE)
        self.assertEqual([int(n) for n, _ in numbered], list(range(1, len(SECTIONS) + 1)))
        self.assertEqual(tuple(title for _, title in numbered), SECTIONS)
        self.assertTrue(self.spec.rstrip().splitlines()[0].startswith("# Spec 008: "))
        self.assertIn("\n## Sources\n", self.spec)
        self.assertNotIn("<!--", self.spec, "the template's guidance comment is deleted in a real spec")

    def test_all_eight_decisions_are_proposed_and_point_at_a_section(self) -> None:
        rows = [row for row in table_rows(section(self.spec, "## 1. Status")) if re.fullmatch(r"[1-8]", row[0])]
        self.assertEqual([row[0] for row in rows], [str(n) for n in range(1, 9)])
        for number, _decision, answer, where in rows:
            self.assertTrue(answer.startswith("**Proposed:**"), f"decision {number} is not marked proposed")
            heading = f"### {where} " if "." in where else f"## {where}. "
            self.assertIn("\n" + heading, self.spec, f"decision {number} points at a missing section {where}")

    def test_acceptance_criteria_are_numbered_and_claim_no_certification(self) -> None:
        rows = [row for row in table_rows(section(self.spec, "## 12. Acceptance tests")) if AC_ID.fullmatch(row[0])]
        ids = [row[0] for row in rows]
        self.assertEqual(ids, [f"AC-008-{n:02d}" for n in range(1, len(ids) + 1)])
        self.assertGreaterEqual(len(ids), 19)
        for row in rows:
            status = row[3]
            self.assertTrue(
                status.startswith(("Met (unit)", "Met (fixtures", "**Not met**")), f"{row[0]}: status {status!r}"
            )
            self.assertIsNone(re.search(r"(?<!not )certified", status), f"{row[0]} claims a certification")
            self.assertNotIn("qualified", status.lower(), f"{row[0]} claims a qualification")
        cited = set(AC_ID.findall(self.spec))
        self.assertEqual(cited - set(ids), set(), "the spec cites acceptance criteria it does not define")

    def test_every_test_the_acceptance_table_names_exists(self) -> None:
        table = section(self.spec, "## 12. Acceptance tests")
        named = 0
        for row in table_rows(table):
            if not AC_ID.fullmatch(row[0]):
                continue
            for file_name, names in re.findall(r"`(test_[a-z0-9_]+\.py)`: ([^;|]+)", row[2]):
                classes = methods_by_class(TESTS / file_name)
                for cls, method in re.findall(r"`([A-Z][A-Za-z0-9]+)(?:\.([a-z_0-9]+))?`", names):
                    named += 1
                    self.assertIn(cls, classes, f"{row[0]}: {file_name} has no class {cls}")
                    if method:
                        # The method must be defined in the named class itself, not anywhere in the file.
                        self.assertIn(method, classes[cls], f"{row[0]}: {file_name} has no {cls}.{method}")
        self.assertGreater(named, 20)

    def test_each_q_tls_01_pass_criterion_is_mapped(self) -> None:
        mapping = table_rows(section(self.spec, "### 12.1 Q-TLS-01's pass criteria, mapped"))[1:]
        criteria = {row[0]: AC_ID.findall(row[1]) for row in mapping}
        table = table_rows(section(self.spec, "## 12. Acceptance tests"))
        defined = {row[0] for row in table if AC_ID.fullmatch(row[0])}
        for criterion in q_tls_01_pass_criteria():
            self.assertIn(criterion, criteria, f"Q-TLS-01 criterion not mapped: {criterion!r}")
        for criterion, ids in criteria.items():
            self.assertTrue(ids, f"no acceptance criterion serves {criterion!r}")
            self.assertEqual(set(ids) - defined, set())

    def test_the_spec_is_linked_where_it_answers(self) -> None:
        governance = text(GOVERNANCE)
        deliverable = [line for line in governance.splitlines() if line.startswith("| 3 | **TLS and the G1")]
        self.assertEqual(len(deliverable), 1)
        self.assertIn(f"](specs/{SPEC_FILE})", deliverable[0], "governance section 8, deliverable 3")
        self.assertIn(f"](specs/{SPEC_FILE})", section(governance, "#### Q-TLS-01 On-box TLS"))
        self.assertIn(f"](../specs/{SPEC_FILE})", section(text(ADR_0003), "## Consequences"))
        question = [line for line in text(SPEC_006).splitlines() if line.startswith("| 31 | ")]
        self.assertEqual(len(question), 1)
        self.assertIn(f"]({SPEC_FILE}#", question[0], "Spec 006 open question 31")

    def test_the_ledger_row_it_covers_names_it(self) -> None:
        # CONTRIBUTING step 4: a spec's pull request moves the rows it covers to `specified`.
        with LEDGER.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        covered = [row for row in rows if row["spec"] == "008"]
        self.assertEqual([row["id"] for row in covered], ["GS-ACCESS-HTTPS"])
        row = covered[0]
        self.assertEqual(row["jwicket_status"], "specified")
        self.assertIn("Spec 008 (Proposed, not accepted)", row["jwicket_notes"])
        self.assertNotIn("tunnel", row["jwicket_notes"], "the SSH tunnel was withdrawn by governance D27")
        table = table_rows(section(self.spec, "## 12. Acceptance tests"))
        defined = {cells[0] for cells in table if AC_ID.fullmatch(cells[0])}
        self.assertEqual(set(AC_ID.findall(row["jwicket_notes"])) - defined, set())
        self.assertIn("`GS-ACCESS-HTTPS`", self.spec)


# A throwaway CA certificate (CN=jwicket-test-root, valid to 2126, its key deleted when it was made). It stands
# for a system CA in the store of a new SSLContext, which some Python and OpenSSL builds put there (issue #136).
TEST_ROOT = """\
-----BEGIN CERTIFICATE-----
MIIBnjCCAUWgAwIBAgIUfyIMrbeDnggkfc9AqE7BYy20O7swCgYIKoZIzj0EAwIw
HDEaMBgGA1UEAwwRandpY2tldC10ZXN0LXJvb3QwIBcNMjYxMjIyMDE1NzI0WhgP
MjEyNjExMjgwMTU3MjRaMBwxGjAYBgNVBAMMEWp3aWNrZXQtdGVzdC1yb290MFkw
EwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE0nsv/Ssgs0Q4EqiQPcKVwUcg2wNZtAOt
LkGUaAUve8HaUmSzlWI0b7eA7VUFzixNXqBcixfNhKnD0EKsBFFWC6NjMGEwHQYD
VR0OBBYEFBo5demvy49Dvb9PnkVSE229liRqMB8GA1UdIwQYMBaAFBo5demvy49D
vb9PnkVSE229liRqMA8GA1UdEwEB/wQFMAMBAf8wDgYDVR0PAQH/BAQDAgIEMAoG
CCqGSM49BAMCA0cAMEQCIFOI8sPiBn5J+p+Sd0fMwCTUqyz6xGU+8aj0Xi1npMCG
AiA+R4nkRCUO1PVZ1SkMUicG12KbbKKWGOQB1UQjuaByUg==
-----END CERTIFICATE-----
"""


def recording_ssl(default_ca: Optional[str], made: List[ssl.SSLContext], loads: List[str]) -> ModuleType:
    """A copy of the ssl module whose ``SSLContext`` adds every context it makes to ``made`` and every call of a
    method that adds trust roots to ``loads`` (the call still happens). With ``default_ca``, a new context
    already holds that certificate. The CA methods are recorded, not only the store's contents compared, because
    a CA directory (capath) adds roots that ``get_ca_certs`` does not list."""

    class Recording(ssl.SSLContext):
        def __new__(cls, *args: Any, **kwargs: Any) -> Recording:
            self = super().__new__(cls, *args, **kwargs)
            if default_ca is not None:
                ssl.SSLContext.load_verify_locations(self, cadata=default_ca)
            made.append(self)
            return self

        def load_verify_locations(self, *args: Any, **kwargs: Any) -> None:
            loads.append("load_verify_locations")
            super().load_verify_locations(*args, **kwargs)

        def load_default_certs(self, *args: Any, **kwargs: Any) -> None:
            loads.append("load_default_certs")
            super().load_default_certs(*args, **kwargs)

        def set_default_verify_paths(self) -> None:
            loads.append("set_default_verify_paths")
            super().set_default_verify_paths()

    copy = ModuleType("ssl")
    vars(copy).update(vars(ssl))
    vars(copy)["SSLContext"] = Recording
    return copy


class CodeFactTests(unittest.TestCase):
    """What Spec 008 says the code does today, checked without a certificate."""

    def test_no_setting_changes_the_protocol_policy(self) -> None:
        # A quick check by name; the next test checks the guarantee itself.
        words = ("tls", "ssl", "cipher", "renegot", "compress", "protocol")
        keys = {key for keys in S.KNOWN_KEYS.values() for key in keys if any(w in key for w in words)}
        self.assertEqual(keys, {"tls_cert", "tls_key"})

    def test_the_tls_context_takes_only_the_two_file_paths(self) -> None:
        # The daemon builds its one TLS context in make_tls_context, which takes the two paths and nothing
        # else, and app.serve hands the listener that context unchanged. A new setting of any name (a
        # min_version, a seclevel) could reach the policy only by changing one of these.
        self.assertEqual(list(inspect.signature(make_tls_context).parameters), ["cert", "key"])
        made = [
            (path.relative_to(ROOT / "src").as_posix(), number)
            for path in sorted((ROOT / "src" / "jwicket").rglob("*.py"))
            for number, line in enumerate(text(path).splitlines(), 1)
            if re.search(r"\bSSLContext\(", line)
        ]
        self.assertEqual([name for name, _ in made], ["jwicket/web/server.py"], made)
        cert, key = Path("/var/db/jwicket/tls.crt"), Path("/var/db/jwicket/tls.key")
        server = ServerSettings(bind="192.0.2.10", port=9443, tls_cert=cert, tls_key=key)
        settings = Settings(server=server, auth=AuthSettings(), log=LogSettings())
        app = cast(Any, SimpleNamespace(max_account_reads=4))
        context = object()
        refuse = OSError("no socket is opened in this test")
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(app_mod, "check_tls_files"))
            maker = stack.enter_context(mock.patch.object(app_mod, "make_tls_context", return_value=context))
            listener = stack.enter_context(mock.patch.object(app_mod, "JWicketServer", side_effect=refuse))
            with self.assertRaises(ConfigError):
                app_mod.serve(settings, app)
        maker.assert_called_once_with(str(cert), str(key))
        self.assertIs(listener.call_args[1]["tls"], context)

    def test_the_installer_constants_are_the_profile(self) -> None:
        self.assertEqual(plan.TLS_KEY_BITS, 2048)
        self.assertEqual(plan.TLS_CERT_DAYS, 90)
        self.assertEqual(plan.TLS_RENEW_DAYS, 14)
        self.assertEqual(plan.TLS_KEY_MODE, 0o600)
        self.assertEqual(plan.TLS_CERT_MODE, 0o644)
        self.assertEqual(plan.TLS_SOURCES, ("in-memory", "device-openssl", "op-script"))

    def test_the_installer_refuses_a_validity_or_key_size_outside_the_profile(self) -> None:
        # The bounds are checked before the cryptography library is imported, so this runs without it.
        for kwargs in ({"days": 0}, {"days": 398}, {"bits": 1024}):
            with self.subTest(**kwargs), self.assertRaises(plan.InputError):
                transport.make_tls_pair("192.0.2.10", **cast(Dict[str, Any], kwargs))

    def test_the_shell_unit_makes_the_documented_pair(self) -> None:
        lines = plan.shell_tls_lines("192.0.2.10")
        self.assertIn("cd /var/db/jwicket", lines)
        self.assertIn("umask 077", lines)
        self.assertLess(lines.index("umask 077"), next(i for i, line in enumerate(lines) if "openssl req" in line))
        requests = [line for line in lines if line.startswith("openssl req ")]
        self.assertEqual(len(requests), 1)
        req = requests[0]
        for part in (
            "-x509",
            "-newkey rsa:2048",
            "-nodes",
            "-sha256",
            "-days 90",
            "-keyout tls.key",
            "-out tls.crt",
            "-subj /CN=192.0.2.10",
            "-addext subjectAltName=IP:192.0.2.10",
        ):
            self.assertIn(f" {part} ", f" {req} ")
        self.assertIn("chmod 600 tls.key", lines)
        self.assertIn("chmod 644 tls.crt", lines)
        self.assertIn("openssl x509 -in tls.crt -noout -fingerprint -sha256", lines)

    def test_hsts_and_the_tls_cookie_name(self) -> None:
        self.assertEqual(HSTS, ("Strict-Transport-Security", "max-age=31536000"))
        self.assertRegex(COOKIE_TLS, r"\A__Host-jwicket-[0-9a-f]{8}\Z")

    def test_c8_trusts_a_pin_not_a_ca_store(self) -> None:
        context = transport.pinned_context()
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(context.verify_mode, ssl.CERT_NONE)
        self.assertFalse(context.check_hostname)
        # Not "the store is empty": some builds put a CA in every new context (issue #136), and CERT_NONE plus the
        # pin make its contents irrelevant. The installer must add nothing to what this runtime starts with.
        fresh = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.assertEqual(context.get_ca_certs(), fresh.get_ca_certs())
        self.assertEqual(context.cert_store_stats(), fresh.cert_store_stats())

    def test_c8_loads_no_ca_whatever_a_new_context_holds(self) -> None:
        # The first case is this runtime's own default, which is empty on most builds; the second always holds a CA.
        for name, default_ca in (("this runtime's default", None), ("a CA in every new context", TEST_ROOT)):
            with self.subTest(name):
                made: List[ssl.SSLContext] = []
                loads: List[str] = []
                fake = recording_ssl(default_ca, made, loads)
                with mock.patch.object(transport, "ssl", fake):
                    context = transport.pinned_context()
                self.assertEqual(loads, [], "the installer loaded trust roots")
                self.assertEqual(len(made), 1)
                self.assertIs(context, made[0], "the installer's context was not made by ssl.SSLContext directly")
                fresh = fake.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                if default_ca is not None:
                    self.assertIn(
                        ssl.PEM_cert_to_DER_cert(default_ca), fresh.get_ca_certs(binary_form=True), "the simulation"
                    )
                self.assertEqual(context.get_ca_certs(), fresh.get_ca_certs())
                self.assertEqual(context.cert_store_stats(), fresh.cert_store_stats())
                self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
                self.assertEqual(context.verify_mode, ssl.CERT_NONE)
                self.assertFalse(context.check_hostname)

    def test_a_tls_file_below_a_directory_others_can_write_is_refused(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="jwicket-spec008-"))
        self.addCleanup(shutil.rmtree, base, True)
        os.chmod(base, 0o700)
        shared = base / "shared"
        shared.mkdir()
        os.chmod(shared, 0o775)  # noqa: S103 - group-writable without the sticky bit: the refusal under test
        cert, key = shared / "tls.crt", shared / "tls.key"
        for path, mode in ((cert, 0o644), (key, 0o600)):
            path.write_text("not read: only the file's metadata is checked\n", encoding="ascii")
            os.chmod(path, mode)
        server = ServerSettings(bind="192.0.2.10", tls_cert=cert, tls_key=key)
        with self.assertRaises(ConfigError) as ctx:
            S.check_tls_files(server)
        self.assertIn("writable by other accounts", str(ctx.exception))


@unittest.skipUnless(CRYPTOGRAPHY, "cryptography is not installed in this Python (requirements-install.txt pins it)")
class InstallerCertificateTests(unittest.TestCase):
    """Source (a)'s certificate profile (Spec 008, 6.3), beyond what PinnedHttpsTests checks."""

    def test_the_certificate_is_not_a_ca_and_is_for_server_auth(self) -> None:
        x509 = __import__("cryptography.x509", fromlist=["x509"])
        oid = __import__("cryptography.x509.oid", fromlist=["oid"])
        pair = transport.make_tls_pair("192.0.2.10")
        cert = x509.load_pem_x509_certificate(pair.cert_pem)
        constraints = cert.extensions.get_extension_for_class(x509.BasicConstraints)
        self.assertTrue(constraints.critical)
        self.assertFalse(constraints.value.ca)
        usage = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        self.assertEqual(list(usage), [oid.ExtendedKeyUsageOID.SERVER_AUTH])
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        self.assertEqual([str(ip) for ip in names.get_values_for_type(x509.IPAddress)], ["192.0.2.10"])
        self.assertEqual(names.get_values_for_type(x509.DNSName), [])
        common = cert.subject.get_attributes_for_oid(oid.NameOID.COMMON_NAME)
        self.assertEqual([a.value for a in common], ["192.0.2.10"])
        self.assertEqual(cert.signature_hash_algorithm.name, "sha256")
        self.assertTrue(pair.key_pem.startswith(b"-----BEGIN PRIVATE KEY-----"))  # PKCS#8, not encrypted


def openssl(directory: Path, *args: str) -> bool:
    """Run the openssl command in ``directory`` with a fixed argument list; True when it succeeded."""
    assert OPENSSL is not None
    done = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        [OPENSSL, *args], cwd=str(directory), capture_output=True, timeout=60, check=False
    )
    return done.returncode == 0


REQ_CONFIG = """\
[req]
distinguished_name = dn
[dn]
[v3_root]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
"""
SIGN_CONFIG = """\
[v3_intermediate]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
[v3_leaf]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = IP:127.0.0.1
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
"""


def handshake(server: ssl.SSLContext, client: ssl.SSLContext, server_hostname: Optional[str]) -> bytes:
    """One TLS handshake over a socket pair (no port is opened); the certificate the client was shown, in DER.
    Raises the client's ssl.SSLError when the handshake fails, and AssertionError when the client succeeded
    but the server side failed."""
    near, far = socket.socketpair()
    near.settimeout(10)
    far.settimeout(10)
    errors: List[BaseException] = []

    def serve() -> None:
        try:
            with server.wrap_socket(far, server_side=True) as tls:
                tls.sendall(b"ok")
        except (ssl.SSLError, OSError) as exc:
            errors.append(exc)

    worker = threading.Thread(target=serve, daemon=True)
    worker.start()
    try:
        with client.wrap_socket(near, server_hostname=server_hostname) as tls:
            der = tls.getpeercert(binary_form=True)
            if tls.recv(2) != b"ok":
                raise AssertionError("the server sent nothing after the handshake")
    finally:
        near.close()
        worker.join(10)
        far.close()
    if errors:
        raise AssertionError(f"the client finished the handshake but the server failed: {errors[0]!r}")
    if der is None:
        raise AssertionError("no peer certificate")
    return der


def pinned_client() -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # the test compares the fingerprint itself, as C8 does
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


@unittest.skipIf(OPENSSL is None, "the openssl command is not available")
class ServerContextTests(unittest.TestCase):
    """The daemon's own TLS context (web/server.py make_tls_context) and its start-up refusals (app.serve)."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="jwicket-spec008-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        os.chmod(self.dir, 0o700)

    def rsa_pair(self) -> Tuple[Path, Path]:
        cert, key = self.dir / "tls.crt", self.dir / "tls.key"
        made = openssl(
            self.dir, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "1",
            "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
            "-keyout", key.name, "-out", cert.name,
        )  # fmt: skip
        if not made:
            self.skipTest("openssl could not make a self-signed RSA pair")
        os.chmod(key, 0o600)
        os.chmod(cert, 0o644)
        return cert, key

    def test_minimum_version_is_tls_1_2(self) -> None:
        context = make_tls_context(*(str(p) for p in self.rsa_pair()))
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        # No maximum is set: the context keeps this library's default, so TLS 1.3 is offered where it exists.
        self.assertEqual(context.maximum_version, ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).maximum_version)

    def test_compression_is_off(self) -> None:
        if not ssl.OP_NO_COMPRESSION:
            self.skipTest("this ssl build has no compression to turn off (OP_NO_COMPRESSION is 0, as with LibreSSL)")
        context = make_tls_context(*(str(p) for p in self.rsa_pair()))
        self.assertTrue(context.options & ssl.OP_NO_COMPRESSION)

    def test_a_key_the_daemon_cannot_read_refuses_the_start(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root reads any file")
        cert, key = self.rsa_pair()
        os.chmod(key, 0o000)  # owned by this account, no group or other bits: the trust checks accept it
        server = ServerSettings(bind="192.0.2.10", port=9443, tls_cert=cert, tls_key=key)
        S.check_tls_files(server)
        settings = Settings(server=server, auth=AuthSettings(), log=LogSettings())
        app = cast(Any, SimpleNamespace(max_account_reads=4))
        with mock.patch.object(app_mod, "JWicketServer") as listener, self.assertRaises(ConfigError) as ctx:
            app_mod.serve(settings, app)
        listener.assert_not_called()
        self.assertIn("cannot load TLS certificate", str(ctx.exception))
        self.assertIn(str(key), str(ctx.exception))

    def test_a_chain_file_is_served_whole(self) -> None:
        d = self.dir
        (d / "req.cnf").write_text(REQ_CONFIG, encoding="ascii")
        (d / "sign.cnf").write_text(SIGN_CONFIG, encoding="ascii")
        steps = (
            ("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "1", "-config", "req.cnf",
             "-extensions", "v3_root", "-subj", "/CN=jwicket-test-root", "-keyout", "root.key", "-out", "root.crt"),
            ("req", "-new", "-newkey", "rsa:2048", "-nodes", "-config", "req.cnf",
             "-subj", "/CN=jwicket-test-intermediate", "-keyout", "int.key", "-out", "int.csr"),
            ("x509", "-req", "-in", "int.csr", "-CA", "root.crt", "-CAkey", "root.key", "-set_serial", "2",
             "-days", "1", "-sha256", "-extfile", "sign.cnf", "-extensions", "v3_intermediate", "-out", "int.crt"),
            ("req", "-new", "-newkey", "rsa:2048", "-nodes", "-config", "req.cnf",
             "-subj", "/CN=127.0.0.1", "-keyout", "leaf.key", "-out", "leaf.csr"),
            ("x509", "-req", "-in", "leaf.csr", "-CA", "int.crt", "-CAkey", "int.key", "-set_serial", "3",
             "-days", "1", "-sha256", "-extfile", "sign.cnf", "-extensions", "v3_leaf", "-out", "leaf.crt"),
        )  # fmt: skip
        for step in steps:
            if not openssl(d, *step):
                self.skipTest(f"openssl could not run: openssl {' '.join(step[:2])}")
        os.chmod(d / "leaf.key", 0o600)
        leaf = (d / "leaf.crt").read_text(encoding="ascii")
        (d / "chain.crt").write_text(leaf + (d / "int.crt").read_text(encoding="ascii"), encoding="ascii")
        client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        client.load_verify_locations(cafile=str(d / "root.crt"))
        # Without the intermediate, a client that trusts only the root cannot build the chain: the failure is
        # a certificate verification error for a missing issuer, not some other handshake failure.
        with self.assertRaises(ssl.SSLCertVerificationError) as ctx:
            handshake(make_tls_context(str(d / "leaf.crt"), str(d / "leaf.key")), client, "127.0.0.1")
        # X509_V_ERR_UNABLE_TO_GET_ISSUER_CERT (2) or X509_V_ERR_UNABLE_TO_GET_ISSUER_CERT_LOCALLY (20).
        self.assertIn(ctx.exception.verify_code, (2, 20), ctx.exception.verify_message)
        der = handshake(make_tls_context(str(d / "chain.crt"), str(d / "leaf.key")), client, "127.0.0.1")
        self.assertEqual(der, ssl.PEM_cert_to_DER_cert(leaf))

    def test_an_ecdsa_p256_pair_is_served(self) -> None:
        d = self.dir
        made = openssl(d, "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", "ec.key") and openssl(
            d, "req", "-x509", "-new", "-key", "ec.key", "-sha256", "-days", "1", "-subj", "/CN=127.0.0.1",
            "-addext", "subjectAltName=IP:127.0.0.1", "-out", "ec.crt",
        )  # fmt: skip
        if not made:
            self.skipTest("openssl could not make an ECDSA P-256 pair")
        os.chmod(d / "ec.key", 0o600)
        pem = (d / "ec.crt").read_text(encoding="ascii")
        der = handshake(make_tls_context(str(d / "ec.crt"), str(d / "ec.key")), pinned_client(), None)
        self.assertEqual(hashlib.sha256(der).hexdigest(), hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest())


if __name__ == "__main__":
    unittest.main()
