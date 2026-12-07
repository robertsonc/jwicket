"""tools/lab/signin_matrix.py against the real J-Wicket server over pinned TLS, with fixture users.

The fixture backend signs its users in with any non-empty password ("admin" sees everything; the
simulated "auditor" class is denied the configuration and data-plane reads), so the whole matrix runs
here as it would on a device: sign-in, each read, sign-out, the old cookie refused. What it records
must hold no account name, password, cookie or CSRF token.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, List, Optional, Tuple

from helpers import FakeClock, make_app

from jwicket import resources
from jwicket.api import build_router
from jwicket.devserver import FixtureBackend
from jwicket.web.server import JWicketServer, make_tls_context

REPO = Path(__file__).resolve().parent.parent
BRANCH = REPO / "tests" / "fixtures" / "branch"
SCRIPT = REPO / "tools" / "lab" / "signin_matrix.py"
PASSWORD = "fixture-only-password"  # the fixture backend accepts any non-empty password


def load_script() -> Any:
    spec = importlib.util.spec_from_file_location("signin_matrix", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m = load_script()


def self_signed(tmp: Path) -> Optional[Tuple[Path, Path]]:
    openssl = shutil.which("openssl")
    if openssl is None:
        return None
    cert, key = tmp / "tls.crt", tmp / "tls.key"
    proc = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
         "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(key), "-out", str(cert)],
        capture_output=True, timeout=60, check=False,
    )  # fmt: skip
    return (cert, key) if proc.returncode == 0 else None


class MatrixTests(unittest.TestCase):
    def setUp(self) -> None:
        resources.reset_cache()
        tmp = Path(tempfile.mkdtemp(prefix="jwicket-matrix-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        made = self_signed(tmp)
        if made is None:
            self.skipTest("the openssl command is not available")
        cert, key = made
        self.pin = m.hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))).hexdigest()
        self.clock = FakeClock()
        server = JWicketServer(
            ("127.0.0.1", 0), build_router(make_app(FixtureBackend(BRANCH), self.clock)),
            tls=make_tls_context(str(cert), str(key)), max_connections=4, socket_timeout_s=5.0, max_body_bytes=8192,
        )  # fmt: skip
        self.base = f"https://127.0.0.1:{int(server.server_address[1])}"
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()

        def stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop)
        self.out = tmp / "matrix.jsonl"

    def run_account(self, role: str, user: str) -> Tuple[bool, List[dict]]:  # type: ignore[type-arg]
        record = m.Record(self.out)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                ok = m.account_run(
                    m.Browser(self.base, m.PinnedContext(self.pin)), role, user, PASSWORD, record,
                    pause=0, sleep=self.clock.advance,
                )  # fmt: skip
        finally:
            record.close()
        return ok, record.rows

    def test_an_account_signs_in_reads_and_signs_out(self) -> None:
        ok, rows = self.run_account("root", "admin")
        self.assertTrue(ok, rows)
        steps = {r["step"]: r for r in rows}
        self.assertEqual(steps["session-before"]["credential"], "password")
        self.assertEqual(steps["login"]["http"], 200)
        self.assertTrue(steps["session-after-login"]["authenticated"])
        for name, _ in m.READS:
            self.assertIn(name, steps)
        self.assertEqual(steps["logout"]["http"], 200)
        self.assertIs(steps["session-after-logout"]["authenticated"], False)
        self.assertEqual(steps["old-cookie-read"]["http"], 401)

    def test_a_restricted_class_records_its_denied_reads(self) -> None:
        ok, rows = self.run_account("ro", "auditor")
        self.assertTrue(ok, rows)
        statuses = [v for r in rows for v in (r.get("panels") or {}).values()]
        self.assertTrue(any("denied" in v for v in statuses), rows)

    def test_the_record_holds_no_name_password_cookie_or_token(self) -> None:
        for role, user in (("root", "admin"), ("ro", "auditor")):
            self.run_account(role, user)
        text = self.out.read_text(encoding="utf-8")
        for secret in ("admin", "auditor", PASSWORD, "csrf", "Cookie", "Set-Cookie"):
            self.assertNotIn(secret, text)
        for line in text.splitlines():
            json.loads(line)

    def test_a_wrong_pin_sends_nothing(self) -> None:
        browser = m.Browser(self.base, m.PinnedContext("00" * 32))
        with self.assertRaises(OSError):
            browser.call("POST", "/api/login", {"username": "admin", "password": PASSWORD})


class CredentialTests(unittest.TestCase):
    def test_env_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "env"
            path.write_text(
                "# lab\nJWICKET_SRX_HOST=192.0.2.1\nexport JWICKET_RO_USERNAME='viewer'\n"
                'JWICKET_RO_PASSWORD="p=w d"\n\nnot a pair\n',
                encoding="utf-8",
            )
            values = m.read_env(path)
        self.assertEqual(values["JWICKET_SRX_HOST"], "192.0.2.1")
        self.assertEqual(m.accounts_from_env(values, ["ro"]), [("ro", "viewer", "p=w d")])
        with self.assertRaises(ValueError):
            m.accounts_from_env(values, ["rw"])

    def test_the_pin_must_be_a_sha256(self) -> None:
        with self.assertRaises(ValueError):
            m.PinnedContext("EE:45")
        self.assertEqual(len(m.PinnedContext("EE:" * 31 + "EE").fingerprint), 64)

    def test_base_must_be_https(self) -> None:
        with self.assertRaises(ValueError):
            m.Browser("http://192.0.2.1:9443", m.PinnedContext("00" * 32))


if __name__ == "__main__":
    unittest.main()
