"""tools/lab/record_install_replies.py (Q-INST-01) against a fake NETCONF session. Nothing here talks to a device.

* ``RequestTests``: the closed list of requests is the installer's reads (the preflight's and the later
  steps' status read) plus the rollback read in the other order, which the installer never sends, every
  one a read of ``INSTALL_RPCS``, with get-configuration only under ``transport.CONFIG_FILTER``. The
  installer's rollback order is checked against what the installers' own ``_delta`` sends
  (``workstation.Executor`` and ``op_template.OpExecutor``), so the recorder cannot drift from it.
* ``RefusalTests``: file-show, a get-configuration without that filter, every write RPC and any other
  request raise before anything is sent, both before a run and in the channel itself.
* ``RecordTests``: what a run sends (only the fixed reads), what it writes (the layout, file modes,
  SOURCE.md rows), how an rpc-error reply (an answer: written, exit 0), a failed read and an
  unverifiable reply are recorded, and that a failed write leaves no partial file.
* ``RedactionTests``: secret material in a synthetic reply is masked, every other byte is kept, and a
  reply whose redaction cannot be verified is not written.
* ``CredentialTests`` and ``HostKeyTests``: no password on the command line, a private env file, the
  host-key pin checked before NETCONF opens.
* ``PyezEquivalenceTests``: the recorder's requests are the elements PyEZ builds for the installer's own
  calls, ncclient's raw reply is read where the tool reads it, and with raise mode NONE ncclient returns
  an rpc-error as a reply. They skip without the pinned PyEZ, and fail instead with
  ``JWICKET_REQUIRE_PYEZ=1`` (CI's install-autospec job).

The replies are synthetic (tests/fixtures/install/); a passing test proves nothing about a device.
"""

from __future__ import annotations

import ast
import contextlib
import errno
import importlib.util
import io
import os
import re
import stat
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple
from unittest import mock

import install_support  # puts tools/ on sys.path
from install_support import BASE, REPO, SCENARIOS

from jwicket_install import hostkeys, op_template, plan, state, transport, workstation

SCRIPT = REPO / "tools" / "lab" / "record_install_replies.py"
REQUIRE_PYEZ = os.environ.get("JWICKET_REQUIRE_PYEZ") == "1"
KEY_A = ("ssh-ed25519", b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + bytes(range(32)))
KEY_B = ("ssh-ed25519", b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + bytes(range(32, 64)))
PASSWORD = "fixture-only-password"
GENERIC = '<rpc-reply xmlns:junos="http://xml.juniper.net/junos/24.4R2/junos"><output>synthetic</output></rpc-reply>'
SECRETS = ("FIXTURE-PLACEHOLDER-NOT-A-SECRET", "FIXTURE-PLACEHOLDER-HASH", "fixture-pass", "fixture-user", "$9$", "$6$")
# A synthetic rollback delta in Junos's text form (shape inferred: Q-INST-01): an SNMP community name, which
# Junos keeps in clear text and does not mark, a $8$ and a $9$ value and a bare value on lines Junos marks
# ## SECRET-DATA, and a line naming "password" that is not a secret.
DELTA = (
    '<rpc-reply xmlns:junos="http://xml.juniper.net/junos/24.4R2/junos"><rollback-information>'
    "<configuration-information><configuration-output>"
    "[edit snmp]\n"
    "+   community FixtureCommunity {\n"
    "+       authorization read-only;\n"
    "+   }\n"
    '[edit snmp community "fixture two words"]\n'
    "-    authorization read-write;\n"
    "[edit system tacplus-server 192.0.2.5]\n"
    '+    secret "$8$aes256-gcm$hmac-sha2-256$100$FIXTURE8"; ## SECRET-DATA\n'
    "[edit system ntp]\n"
    '+    authentication-key 1 type md5 value "$9$FIXTURE9"; ## SECRET-DATA\n'
    "[edit protocols ospf area 0.0.0.0 interface ge-0/0/1.0 authentication]\n"
    "+      simple-password fixture-plain; ## SECRET-DATA\n"
    "[edit system]\n"
    "+   authentication-order [ radius password ];\n"
    "</configuration-output></configuration-information></rollback-information></rpc-reply>\n"
)
# A checksum of a file that is absent, answered as Junos answers a failed read (shape inferred: Q-INST-01).
RPC_ERROR = (
    '<rpc-reply xmlns:junos="http://xml.juniper.net/junos/24.4R2/junos"><rpc-error>'
    "<error-type>protocol</error-type><error-tag>operation-failed</error-tag><error-severity>error</error-severity>"
    "<error-message>/var/db/jwicket/tls.crt: No such file or directory</error-message>"
    "</rpc-error></rpc-reply>"
)
DELTA_SECRETS = ("FixtureCommunity", "fixture two words", "$8$", "FIXTURE8", "$9$", "FIXTURE9", "fixture-plain")


def load_script() -> Any:
    spec = importlib.util.spec_from_file_location("record_install_replies", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


r = load_script()


def shape(element: Any) -> Tuple[Any, ...]:
    """An element as a comparable tree: tag, sorted attributes, stripped text, children."""
    return (
        str(element.tag),
        tuple(sorted(element.attrib.items())),
        (element.text or "").strip(),
        tuple(shape(child) for child in element),
    )


def xml_shape(text: str) -> Tuple[Any, ...]:
    return shape(ET.fromstring(text))


# --- fakes --------------------------------------------------------------------------------------------


class FakeReply:
    """ncclient's RPCReply as the tool reads it: the raw text in ``xml``."""

    def __init__(self, xml: str) -> None:
        self.xml = xml


class FakeConn:
    """The ncclient manager PyEZ keeps in ``Device._conn``: records every request text it is given."""

    def __init__(self, replies: Dict[str, str], fail: Sequence[str] = ()) -> None:
        self.replies = replies
        self.fail = set(fail)
        self.sent: List[str] = []
        self.raise_mode: Any = "ALL"

    def rpc(self, text: str) -> FakeReply:
        self.sent.append(text)
        if text in self.fail:
            raise TimeoutError("ncclient timed out while waiting for an rpc reply.")
        return FakeReply(self.replies.get(text, GENERIC))


class FakeDevice:
    def __init__(self, conn: FakeConn, **kwargs: Any) -> None:
        self._conn = conn
        self.kwargs = kwargs
        self.timeout: Optional[int] = None
        self.opened = False
        self.closed = False

    def open(self) -> None:
        self.opened = True

    def close(self) -> None:
        self.closed = True


class FakeErrors:
    class ConnectError(Exception):
        pass


def fixture_replies(sequence: int = 0, config: Optional[str] = None) -> Dict[str, str]:
    """Each request's XML mapped to a synthetic reply: base/'s file of that name where there is one."""
    out: Dict[str, str] = {}
    for request in r.requests_for(sequence):
        path = BASE / request.file
        out[request.xml()] = path.read_text(encoding="utf-8") if path.is_file() else GENERIC
    if config is not None:
        out[r.FIXED_REQUESTS[4].xml()] = config
    return out


def channel(conn: FakeConn, login: Optional[Any] = None, made: Optional[List[FakeDevice]] = None) -> Any:
    def factory(**kwargs: Any) -> FakeDevice:
        device = FakeDevice(conn, **kwargs)
        if made is not None:
            made.append(device)
        return device

    pyez = r.PyezChannel(
        "192.0.2.10", 22, login or r.Login("labadmin"), "/run/ssh_config",
        device_factory=factory, errors=FakeErrors, raise_none=0,
    )  # fmt: skip
    pyez.open()
    return pyez


def clock() -> Callable[[], str]:
    ticks = iter(range(3600))

    def now() -> str:
        tick = next(ticks)
        return f"2026-12-09T00:{tick // 60:02d}:{tick % 60:02d}Z"

    return now


class ReadCapture:
    """The session method the installers' ``_delta`` calls, ``read``: each call is checked as the installer's
    sessions check it and kept with its arguments in the order given. It answers with no reply."""

    def __init__(self) -> None:
        self.reads: List[Tuple[str, Tuple[Tuple[str, Any], ...]]] = []

    def read(self, name: str, **args: Any) -> None:
        transport.check_rpc(name, args, "read")
        self.reads.append((name, tuple(args.items())))


# A part of an installer's executor that its _delta never uses.
UNUSED: Any = None


def workstation_executor(nc: Any) -> workstation.Executor:
    """A real workstation executor whose NETCONF session is ``nc``, the one part its ``_delta`` uses."""
    executor = workstation.Executor(
        transport.Target("192.0.2.10", "labadmin"), UNUSED, UNUSED, UNUSED, UNUSED, workstation.RunOptions()
    )
    executor.link = workstation.Link(UNUSED, nc, KEY_A, (), "/run/ssh_config")
    return executor


def installer_rollback_reads(sequence: int) -> Dict[str, List[Tuple[str, Tuple[Tuple[str, Any], ...]]]]:
    """What each installer's own ``_delta`` sends for history entry ``sequence``: the workstation executor's
    over NETCONF and the op script's on the box, each a real executor given only the session ``_delta`` uses."""
    session = ReadCapture()
    workstation_executor(session)._delta(sequence)
    box = ReadCapture()
    account = op_template.Account(0, "labadmin", None)
    onbox = op_template.OpExecutor(op_template.Payload(UNUSED, "", None, None), box, UNUSED, UNUSED, account)
    onbox._delta(sequence)
    return {"workstation.Executor": session.reads, "op_template.OpExecutor": box.reads}


class TempDir(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "recorded"


# --- the requests -------------------------------------------------------------------------------------


class RequestTests(unittest.TestCase):
    def test_the_fixed_requests_are_the_installer_reads(self) -> None:
        def listing(name: str, path: str) -> Tuple[str, str, Tuple[Any, ...]]:
            return (name, "file-list", (("detail", True), ("path", path)))

        def checksum(name: str, path: str) -> Tuple[str, str, Tuple[Any, ...]]:
            return (name, "get-sha256-checksum-information", (("path", path),))

        listed = [(q.file, q.rpc, q.args) for q in r.FIXED_REQUESTS]
        self.assertEqual(
            listed,
            [
                ("software-information.xml", "get-software-information", ()),
                ("chassis-cluster-status.xml", "get-chassis-cluster-status", ()),
                ("chassis-inventory.xml", "get-chassis-inventory", ()),
                ("flow-session-summary.xml", "get-flow-session-information", (("summary", True),)),
                ("config-raw.xml", "get-configuration", ()),
                ("config-inherited.xml", "get-configuration", ()),
                ("commit-information.xml", "get-commit-information", ()),
                listing("file-list-var-db-scripts-jet.xml", "/var/db/scripts/jet"),
                listing("file-list-var-db-scripts-op.xml", "/var/db/scripts/op"),
                listing("file-list-var-db.xml", "/var/db"),
                listing("file-list-var-db-jwicket.xml", "/var/db/jwicket"),
                listing("file-list-var-db-scripts-commit.xml", "/var/db/scripts/commit"),
                listing("file-list-var-db-scripts-event.xml", "/var/db/scripts/event"),
                listing("file-list-var-db-scripts-snmp.xml", "/var/db/scripts/snmp"),
                checksum("sha256-jwicket.py.xml", "/var/db/scripts/jet/jwicket.py"),
                checksum("sha256-jwicket_selftest.py.xml", "/var/db/scripts/jet/jwicket_selftest.py"),
                checksum("sha256-jwicket_probe.py.xml", "/var/db/scripts/jet/jwicket_probe.py"),
                checksum("sha256-jwicket.ini.xml", "/var/db/jwicket/jwicket.ini"),
                checksum("sha256-tls.crt.xml", "/var/db/jwicket/tls.crt"),
                ("jet-application-status.xml", "jet-application-status", (("application-name", "jwicket.py"),)),
                ("jet-status-command.xml", "command", ()),
            ],
        )
        raw, inherited = r.FIXED_REQUESTS[4], r.FIXED_REQUESTS[5]
        self.assertEqual(raw.attributes, (("database", "committed"),))
        self.assertEqual(inherited.attributes, (("database", "committed"), ("inherit", "inherit")))
        self.assertEqual({raw.body, inherited.body}, {transport.CONFIG_FILTER})
        self.assertEqual(r.FIXED_REQUESTS[-1].body, transport.JET_STATUS_COMMAND)

    def test_the_lists_follow_the_installer_constants(self) -> None:
        listed = [dict(q.args)["path"] for q in r.FIXED_REQUESTS if q.rpc == "file-list"]
        self.assertEqual(listed, [*plan.READ_DIRS, *plan.S1_SCRIPT_DIRS])
        summed = [dict(q.args)["path"] for q in r.FIXED_REQUESTS if q.rpc == "get-sha256-checksum-information"]
        self.assertEqual(summed, [*(f"{plan.JET_DIR}/{n}" for n in plan.JWICKET_JET_FILES), plan.SETTINGS_PATH,
                                  plan.TLS_CERT_PATH])  # fmt: skip

    def test_file_names_are_the_install_fixtures_names(self) -> None:
        names = {q.file for q in r.FIXED_REQUESTS}
        for name in install_support.LIST_FILES:
            self.assertIn(name, names)
        for path in BASE.iterdir():
            if path.suffix == ".xml":
                self.assertIn(path.name, names, "a base/ reply the recorder does not record")

    def test_every_allowed_request_is_a_read_of_install_rpcs(self) -> None:
        for request in r.ALLOWED_REQUESTS:
            self.assertEqual(transport.INSTALL_RPCS[request.rpc].kind, "read", request)
            transport.check_rpc(request.rpc, dict(request.args), "read")
            r.check_request(request)
            self.assertNotIn(request.rpc, transport.WRITE_RPCS)
            self.assertNotEqual(request.rpc, "file-show")
            self.assertNotIn(plan.TLS_KEY_PATH, request.xml())

    def test_rollback_in_both_argument_orders(self) -> None:
        installer, other = r.rollback_requests(3)
        self.assertEqual(installer.args, (("rollback", "3"), ("compare", "4")))
        self.assertEqual(other.args, (("rollback", "4"), ("compare", "3")))
        self.assertEqual((installer.file, other.file), ("rollback-3-compare-4.xml", "rollback-4-compare-3.xml"))
        self.assertEqual((installer.note, other.note), (r.INSTALLER_ORDER, r.OTHER_ORDER))
        self.assertEqual(r.requests_for(3)[-2:], (installer, other))
        oldest = r.rollback_requests(transport.MAX_ROLLBACK - 1)
        self.assertEqual([q.args for q in oldest], [(("rollback", "48"), ("compare", "49")),
                                                    (("rollback", "49"), ("compare", "48"))])  # fmt: skip
        for bad in (-1, transport.MAX_ROLLBACK, True, "1"):
            with self.subTest(sequence=bad), self.assertRaises(r.Refused):
                r.rollback_requests(bad)

    def test_the_installers_order_is_read_from_their_own_code(self) -> None:
        """The recorder's first rollback request is the one read each installer's _delta sends, and its
        second is that read with the two values swapped. Past the oldest entry the recorder reads, the
        installers read nothing either."""
        for sequence in (0, 3, r.MAX_SEQUENCE):
            installer, other = r.rollback_requests(sequence)
            for name, reads in installer_rollback_reads(sequence).items():
                with self.subTest(installer=name, sequence=sequence):
                    self.assertEqual(reads, [(installer.rpc, installer.args)])
            values = dict(installer.args)
            swapped = (("rollback", values["compare"]), ("compare", values["rollback"]))
            self.assertEqual((other.rpc, other.args), (installer.rpc, swapped))
        for name, reads in installer_rollback_reads(r.MAX_SEQUENCE + 1).items():
            with self.subTest(installer=name, sequence=r.MAX_SEQUENCE + 1):
                self.assertEqual(reads, [])
        with self.assertRaises(r.Refused):
            r.rollback_requests(r.MAX_SEQUENCE + 1)

    def test_the_allowed_set_is_closed(self) -> None:
        self.assertEqual(len(r.ALLOWED_REQUESTS), len(r.FIXED_REQUESTS) + 2 * transport.MAX_ROLLBACK)
        self.assertEqual(len({q.file for q in r.ALLOWED_REQUESTS}), len(r.ALLOWED_REQUESTS))

    def test_the_request_xml(self) -> None:
        self.assertEqual(r.FIXED_REQUESTS[0].xml(), "<get-software-information/>")
        self.assertEqual(
            r.FIXED_REQUESTS[3].xml(), "<get-flow-session-information><summary/></get-flow-session-information>"
        )
        self.assertEqual(
            r.FIXED_REQUESTS[5].xml(),
            f'<get-configuration database="committed" inherit="inherit">{transport.CONFIG_FILTER}</get-configuration>',
        )
        self.assertEqual(r.FIXED_REQUESTS[-1].xml(), "<command>show extension-service status jwicket.py</command>")
        for request in r.ALLOWED_REQUESTS:
            ET.fromstring(request.xml())


# --- refusals -----------------------------------------------------------------------------------------


class RefusalTests(TempDir):
    def refused(self, request: Any) -> None:
        with self.assertRaises(r.Refused):
            r.check_request(request)

    def test_file_show_is_refused_whatever_its_argument(self) -> None:
        for name in (plan.RECEIPT_PATH, plan.TLS_KEY_PATH, "/etc/master.passwd", "/config/juniper.conf.gz"):
            with self.subTest(name=name):
                self.refused(r.Request("device-receipt-show.xml", "file-show", (("filename", name),)))

    def test_get_configuration_without_the_fixed_filter_is_refused(self) -> None:
        committed = (("database", "committed"),)
        for request in (
            r.Request("config-raw.xml", "get-configuration", attributes=committed),  # the whole configuration
            r.Request("config-raw.xml", "get-configuration"),
            r.Request("config-raw.xml", "get-configuration", attributes=committed, body="<configuration/>"),
            r.Request(
                "config-raw.xml", "get-configuration", attributes=committed,
                body="<configuration><system><login/></system></configuration>",
            ),
            r.Request(
                "config-raw.xml", "get-configuration", attributes=committed,
                body=transport.CONFIG_FILTER.replace("<name/></client>", "<name/><secret/></client>"),
            ),
            r.Request("config-raw.xml", "get-configuration", attributes=(("database", "candidate"),),
                      body=transport.CONFIG_FILTER),
            r.Request("config-raw.xml", "get-configuration",
                      attributes=(("database", "committed"), ("format", "text")), body=transport.CONFIG_FILTER),
            r.Request("config-raw.xml", "get-configuration", (("compare", "rollback"),), committed,
                      transport.CONFIG_FILTER),
        ):  # fmt: skip
            with self.subTest(request=request.xml()[:120]):
                self.refused(request)

    def test_every_write_rpc_is_refused(self) -> None:
        self.assertTrue(transport.WRITE_RPCS)
        for name in sorted(transport.WRITE_RPCS):
            with self.subTest(rpc=name):
                self.refused(r.Request(f"{name}.xml", name))

    def test_any_other_request_is_refused(self) -> None:
        fixed = r.FIXED_REQUESTS
        for request in (
            r.Request("x.xml", "get-system-users-information"),  # a read, but not in INSTALL_RPCS
            r.Request("file-list-etc.xml", "file-list", (("detail", True), ("path", "/etc"))),
            r.Request("file-list-var-db.xml", "file-list", (("detail", True), ("path", "/var/db"), ("recurse", True))),
            r.Request("sha256-tls.key.xml", "get-sha256-checksum-information", (("path", plan.TLS_KEY_PATH),)),
            r.Request("jet-status-command.xml", "command", body="show configuration"),
            r.Request("jet-status-command.xml", "command", body="request system reboot"),
            r.Request("../escape.xml", fixed[0].rpc),
            r.Request("rollback-49-compare-50.xml", "get-rollback-information",
                      (("rollback", "49"), ("compare", "50"))),
            r.Request("rollback-50-compare-49.xml", "get-rollback-information",
                      (("rollback", "50"), ("compare", "49"))),
            r.Request("rollback-3-compare-4.xml", "get-rollback-information",
                      (("rollback", "4"), ("compare", "3"))),  # one order's file name with the other's arguments
            r.Request("rollback-3-compare-5.xml", "get-rollback-information",
                      (("rollback", "3"), ("compare", "5"))),  # entries that are not adjacent
            r.Request("jet-application-status.xml", "jet-application-status", (("application-name", "other.py"),)),
        ):  # fmt: skip
            with self.subTest(request=request):
                self.refused(request)
        with self.assertRaises(r.Refused):
            r.check_request("<get-software-information/>")  # type: ignore[arg-type]

    def test_a_refused_request_raises_before_anything_is_sent(self) -> None:
        conn = FakeConn(fixture_replies())
        pyez = channel(conn)
        for bad in (
            r.Request("commit-configuration.xml", "commit-configuration"),
            r.Request("device-receipt-show.xml", "file-show", (("filename", plan.RECEIPT_PATH),)),
            r.Request("config-raw.xml", "get-configuration", attributes=(("database", "committed"),)),
        ):
            with self.subTest(rpc=bad.rpc):
                with self.assertRaises(r.Refused):
                    r.record(pyez, [*r.requests_for(0), bad], self.out, account_class="super-user")
                self.assertEqual(conn.sent, [])
                self.assertFalse(self.out.exists())

    def test_the_channel_checks_every_request_again(self) -> None:
        conn = FakeConn({})
        pyez = channel(conn)
        for bad in (
            r.Request("lock-configuration.xml", "lock-configuration"),
            r.Request("file-delete.xml", "file-delete", (("path", plan.DAEMON_PATH),)),
            r.Request("device-receipt-show.xml", "file-show", (("filename", plan.RECEIPT_PATH),)),
            r.Request("config-raw.xml", "get-configuration"),
        ):
            with self.subTest(rpc=bad.rpc), self.assertRaises(r.Refused):
                pyez.send(bad)
        self.assertEqual(conn.sent, [])

    def test_the_rollback_sequence_has_no_default(self) -> None:
        argv = ["--host-key", hostkeys.fingerprint(KEY_A), "--account-class", "super-user", "--user", "labadmin",
                "--out", str(self.out)]  # fmt: skip
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as raised:
            r.parser().parse_args(argv)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--rollback-sequence", err.getvalue())
        self.assertFalse(self.out.exists())

    def test_no_option_adds_a_request(self) -> None:
        options = {o for action in r.parser()._actions for o in action.option_strings}
        self.assertEqual(
            options,
            {
                "-h", "--help", "--host", "--port", "--host-key", "--host-key-type", "--user", "--identity-file",
                "--password-prompt", "--env-file", "--role", "--account-class", "--rollback-sequence", "--out",
            },
        )  # fmt: skip


# --- a run --------------------------------------------------------------------------------------------


def source_rows(text: str) -> List[List[str]]:
    rows = []
    for line in text.splitlines():
        if line.startswith("| ") and not line.startswith(("| File ", "| ---")):
            rows.append([cell.strip() for cell in line.strip("|").split(" | ")])
    return rows


class RecordTests(TempDir):
    def run_record(self, conn: FakeConn, sequence: int = 0) -> List[Any]:
        rows: List[Any] = r.record(channel(conn), r.requests_for(sequence), self.out, account_class="super-user",
                                   now=clock())  # fmt: skip
        return rows

    def test_only_the_fixed_reads_are_sent(self) -> None:
        conn = FakeConn(fixture_replies(2))
        self.run_record(conn, 2)
        self.assertEqual(conn.sent, [q.xml() for q in r.requests_for(2)])
        for text in conn.sent:
            element = ET.fromstring(text)
            self.assertIn(element.tag, transport.READ_RPCS)
            self.assertNotEqual(element.tag, "file-show")
            if element.tag == "get-configuration":
                self.assertEqual([shape(c) for c in element], [xml_shape(transport.CONFIG_FILTER)])
                self.assertEqual(element.get("database"), "committed")

    def test_the_session_is_pinned_and_errors_come_back_as_replies(self) -> None:
        conn = FakeConn({})
        made: List[FakeDevice] = []
        channel(conn, made=made)
        kwargs = made[0].kwargs
        self.assertIs(kwargs["hostkey_verify"], True)
        self.assertEqual(kwargs["ssh_config"], "/run/ssh_config")
        self.assertIs(kwargs["gather_facts"], False)
        self.assertNotIn("passwd", kwargs)
        self.assertEqual(conn.raise_mode, 0)  # ncclient RaiseMode.NONE: an rpc-error is a reply to record
        self.assertEqual(made[0].timeout, plan.TIMEOUTS["rpc"])
        made.clear()
        channel(conn, r.Login("labadmin", password=PASSWORD), made)
        self.assertEqual(made[0].kwargs["passwd"], PASSWORD)

    def test_the_output_layout(self) -> None:
        replies = fixture_replies()
        self.run_record(FakeConn(replies))
        expected = {q.file for q in r.requests_for(0)} | {"SOURCE.md"}
        self.assertEqual({p.name for p in self.out.iterdir()}, expected)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode) & 0o077, 0)
        for request in r.requests_for(0):
            path = self.out / request.file
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, request.file)
            self.assertEqual(path.read_text(encoding="utf-8"), replies[request.xml()], request.file)
        self.assertEqual(stat.S_IMODE((self.out / "SOURCE.md").stat().st_mode), 0o600)

    def test_source_md_has_one_row_per_request(self) -> None:
        self.run_record(FakeConn(fixture_replies(1)), 1)
        text = (self.out / "SOURCE.md").read_text(encoding="utf-8")
        self.assertIn("| File | Request | Arguments | Account class | Junos release | Date (UTC) | Redacted |", text)
        facts = state.facts_from_replies((BASE / "software-information.xml").read_text(encoding="utf-8"), None, None,
                                         None)  # fmt: skip
        self.assertEqual(facts.junos_version, "24.4R2-S3.5")
        self.assertIn(f"# Recorded installer replies: {facts.model}, Junos {facts.junos_version}", text)
        rows = source_rows(text)
        requests = r.requests_for(1)
        self.assertEqual(len(rows), len(requests))
        times = clock()
        for row, request in zip(rows, requests):
            self.assertEqual(len(row), 7, row)
            self.assertEqual(row[0], f"`{request.file}`")
            self.assertEqual(row[1], f"`{request.rpc}`")
            self.assertTrue(row[2].startswith(request.arguments()), row)
            self.assertEqual(row[3:5], ["super-user", facts.junos_version])
            self.assertEqual(row[5], times())
            self.assertEqual(row[6], "0")
            self.assertIn(f"{request.file}: {request.xml()}", text)
        by_file = {row[0]: row for row in rows}
        self.assertIn("path `/var/db/jwicket`", by_file["`file-list-var-db-jwicket.xml`"][2])
        self.assertIn('database="committed", inherit="inherit"', by_file["`config-inherited.xml`"][2])
        self.assertIn("transport.CONFIG_FILTER", by_file["`config-raw.xml`"][2])
        self.assertEqual(by_file["`rollback-1-compare-2.xml`"][2], f"rollback `1`, compare `2` ({r.INSTALLER_ORDER})")
        self.assertEqual(by_file["`rollback-2-compare-1.xml`"][2], f"rollback `2`, compare `1` ({r.OTHER_ORDER})")
        self.assertIn(f"Rollback n, compare n+1 is {r.INSTALLER_ORDER}, which gave what entry n added as `+`", text)
        self.assertIn(f"Rollback n+1, compare n is {r.OTHER_ORDER}", text)
        self.assertIn("Status: recorded by the tool, not reviewed.", text)

    def test_secrets_never_reach_the_files(self) -> None:
        config = (SCENARIOS / "outbound-ssh" / "config-raw.xml").read_text(encoding="utf-8")
        rows = self.run_record(FakeConn(fixture_replies(config=config)))
        for path in self.out.iterdir():
            text = path.read_text(encoding="utf-8")
            for secret in SECRETS:
                self.assertNotIn(secret, text, path.name)
        written = (self.out / "config-raw.xml").read_text(encoding="utf-8")
        self.assertIn("<secret>REDACTED</secret>", written)
        self.assertIn("<name>sd-cloud</name>", written)
        row = next(x for x in rows if x.request.file == "config-raw.xml")
        self.assertEqual((row.redaction.elements, row.redaction.hashes, row.redaction.userinfo), (2, 0, 1))
        source = (self.out / "SOURCE.md").read_text(encoding="utf-8")
        self.assertIn("the text of 2 element(s) named in", source)
        self.assertIn("1 URL user part(s)", source)

    def test_a_rollback_delta_is_written_without_its_secrets(self) -> None:
        replies = fixture_replies()
        for request in r.rollback_requests(0):
            replies[request.xml()] = DELTA
        rows = self.run_record(FakeConn(replies))
        for request in r.rollback_requests(0):
            text = (self.out / request.file).read_text(encoding="utf-8")
            for secret in DELTA_SECRETS:
                self.assertNotIn(secret, text, request.file)
            self.assertIn("+   community REDACTED {", text)
            row = next(x for x in rows if x.request == request)
            self.assertTrue(row.written)
            self.assertEqual(row.redaction.statements, 6)
        source = (self.out / "SOURCE.md").read_text(encoding="utf-8")
        self.assertIn("12 value(s) in configuration text", source)
        self.assertIn("read them line by line", source)
        rollback_rows = [row for row in source_rows(source) if row[0].startswith("`rollback-")]
        self.assertEqual([row[6] for row in rollback_rows], ["6", "6"])

    def test_an_rpc_error_reply_is_an_answer_and_is_recorded(self) -> None:
        replies = fixture_replies()
        absent = next(q for q in r.FIXED_REQUESTS if q.file == "sha256-tls.crt.xml")
        replies[absent.xml()] = RPC_ERROR
        rows = self.run_record(FakeConn(replies))
        row = next(x for x in rows if x.request == absent)
        self.assertTrue(row.written)
        self.assertEqual((row.problem, row.redaction.total), ("", 0))
        self.assertEqual((self.out / absent.file).read_text(encoding="utf-8"), RPC_ERROR)
        self.assertTrue(all(x.written for x in rows))

    def test_a_run_with_an_rpc_error_reply_exits_0(self) -> None:
        replies = fixture_replies()
        absent = next(q for q in r.FIXED_REQUESTS if q.file == "sha256-tls.crt.xml")
        replies[absent.xml()] = RPC_ERROR
        argv = ["--host", "192.0.2.10", "--user", "labadmin", "--host-key", hostkeys.fingerprint(KEY_A),
                "--account-class", "super-user", "--rollback-sequence", "0", "--out", str(self.out)]  # fmt: skip
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = r.main(
                argv, fetch=lambda *a: KEY_A, channel_factory=lambda h, p, login, c: channel(FakeConn(replies))
            )
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual((self.out / absent.file).read_text(encoding="utf-8"), RPC_ERROR)
        row = next(x for x in source_rows((self.out / "SOURCE.md").read_text(encoding="utf-8")) if absent.file in x[0])
        self.assertEqual((row[0], row[6]), (f"`{absent.file}`", "0"))

    def test_a_failed_read_is_a_row_and_no_file(self) -> None:
        missing = r.FIXED_REQUESTS[7]
        rows = self.run_record(FakeConn(fixture_replies(), fail=[missing.xml()]))
        self.assertFalse((self.out / missing.file).exists())
        row = next(x for x in rows if x.request == missing)
        self.assertFalse(row.written)
        self.assertIn("not answered", row.problem)
        self.assertEqual(sum(1 for x in rows if x.written), len(rows) - 1)
        text = (self.out / "SOURCE.md").read_text(encoding="utf-8")
        self.assertIn("| not written (not answered: file-list: ncclient timed out", text)

    def test_a_reply_that_cannot_be_verified_is_not_written(self) -> None:
        replies = fixture_replies()
        unsafe = r.FIXED_REQUESTS[6]
        replies[unsafe.xml()] = "<rpc-reply><comment>&#36;9&#36;encoded-secret</comment></rpc-reply>"
        rows = self.run_record(FakeConn(replies))
        self.assertFalse((self.out / unsafe.file).exists())
        row = next(x for x in rows if x.request == unsafe)
        self.assertIn("not written", row.problem)

    def test_the_release_is_unknown_without_the_software_reply(self) -> None:
        rows = self.run_record(FakeConn(fixture_replies(), fail=[r.FIXED_REQUESTS[0].xml()]))
        self.assertFalse(rows[0].written)
        text = (self.out / "SOURCE.md").read_text(encoding="utf-8")
        self.assertIn("Junos unknown", text)
        self.assertTrue(all(row[4] == "unknown" for row in source_rows(text)))

    def test_the_output_directory_must_be_new_or_empty(self) -> None:
        self.out.mkdir()
        (self.out / "old.xml").write_text("<x/>", encoding="utf-8")
        conn = FakeConn({})
        with self.assertRaises(ValueError):
            r.record(channel(conn), r.requests_for(0), self.out, account_class="super-user")
        self.assertEqual(conn.sent, [])
        link = self.tmp / "link"
        link.symlink_to(self.tmp / "elsewhere")
        with self.assertRaises(ValueError):
            r.check_out(link)
        with self.assertRaises(ValueError):
            r.check_out(self.tmp / "no-such-parent" / "out")

    def test_files_are_never_replaced(self) -> None:
        path = self.tmp / "reply.xml"
        r.write_private(path, b"<a/>")
        with self.assertRaises(FileExistsError):
            r.write_private(path, b"<b/>")
        self.assertEqual(path.read_bytes(), b"<a/>")

    def test_a_short_write_is_completed(self) -> None:
        real = os.write
        path = self.tmp / "reply.xml"
        data = b"<rpc-reply>" + b"x" * 1000 + b"</rpc-reply>"
        with mock.patch.object(r.os, "write", side_effect=lambda fd, view: real(fd, bytes(view[:7]))) as write:
            r.write_private(path, data)
        self.assertEqual(path.read_bytes(), data)
        self.assertGreater(write.call_count, len(data) // 7)

    def test_a_failed_write_stops_the_run_and_leaves_no_partial_file(self) -> None:
        real = os.write
        calls: List[int] = []

        def write(fd: int, view: Any) -> int:
            calls.append(fd)
            if len(calls) == 2:
                return real(fd, bytes(view[:5]))  # the second reply: a short write...
            if len(calls) == 3:
                raise OSError(errno.ENOSPC, "No space left on device")  # ...then the disk is full
            return real(fd, view)

        with mock.patch.object(r.os, "write", side_effect=write), self.assertRaises(OSError):
            self.run_record(FakeConn(fixture_replies()))
        self.assertTrue((self.out / r.FIXED_REQUESTS[0].file).is_file())
        self.assertFalse((self.out / r.FIXED_REQUESTS[1].file).exists())
        self.assertFalse((self.out / "SOURCE.md").exists())


# --- redaction ----------------------------------------------------------------------------------------


class RedactionTests(unittest.TestCase):
    def test_secret_material_is_removed_from_a_synthetic_reply(self) -> None:
        reply = (
            '<rpc-reply xmlns:junos="http://xml.juniper.net/junos/24.4R2/junos">\n'
            "  <configuration><system>\n"
            "    <services><outbound-ssh><client><name>sd-cloud</name>"
            "<secret>$9$FIXTURE-PLACEHOLDER-NOT-A-SECRET</secret><services>netconf</services></client>"
            "</outbound-ssh></services>\n"
            '    <login><user><name>admin</name><authentication junos:group="g">'
            "<encrypted-password>$6$FIXTURE-PLACEHOLDER-HASH</encrypted-password></authentication></user></login>\n"
            "    <extensions><extension-service><application><file><name>other_app.py</name>"
            "<source>https://fixture-user:fixture-pass@mirror.example.net/other_app.py</source>"
            "</file></application></extension-service></extensions>\n"
            "  </system></configuration>\n"
            "  <commit-information><commit-history><comment>key $9$abc.DEF/ghi-jkl rotated</comment>"
            "<comment>master $8$aes256-gcm$hmac-sha2-256$100$FIXTURE8 set</comment>"
            '<log note="$1$salt$hash">x</log></commit-history></commit-information>\n'
            "</rpc-reply>\n"
        )
        result = r.redact(reply)
        for secret in (*SECRETS, "abc.DEF/ghi-jkl", "$1$salt$hash", "$8$", "FIXTURE8"):
            self.assertNotIn(secret, result.text)
        self.assertEqual((result.elements, result.hashes, result.userinfo, result.statements), (2, 3, 1, 0))
        for kept in (
            "<name>sd-cloud</name>", "<services>netconf</services>", "<name>admin</name>",
            "<encrypted-password>REDACTED</encrypted-password>", '<authentication junos:group="g">',
            "https://REDACTED@mirror.example.net/other_app.py", "<comment>key REDACTED rotated</comment>",
            "<comment>master REDACTED set</comment>",
            '<log note="REDACTED">x</log>', 'xmlns:junos="http://xml.juniper.net/junos/24.4R2/junos"',
        ):  # fmt: skip
            self.assertIn(kept, result.text)
        state.parse_xml(result.text)
        self.assertEqual(len(result.text.splitlines()), len(reply.splitlines()))

    def test_a_rollback_delta_is_masked_line_by_line(self) -> None:
        result = r.redact(DELTA)
        for secret in DELTA_SECRETS:
            self.assertNotIn(secret, result.text)
        self.assertEqual((result.elements, result.hashes, result.userinfo, result.statements), (0, 0, 0, 6))
        for kept in (
            "[edit snmp]\n+   community REDACTED {\n+       authorization read-only;\n",
            '[edit snmp community "REDACTED"]\n',
            '+    secret "REDACTED"; ## SECRET-DATA\n',
            '+    authentication-key REDACTED type md5 value "REDACTED"; ## SECRET-DATA\n',
            "+      simple-password REDACTED; ## SECRET-DATA\n",
            "+   authentication-order [ radius password ];\n",
        ):
            self.assertIn(kept, result.text)
        self.assertEqual(len(result.text.splitlines()), len(DELTA.splitlines()))
        self.assertEqual(r.redact(result.text).text, result.text)
        tags = ("configuration-output", "output", "rollback-information")  # as workstation.Executor._delta reads it
        self.assertIn("[edit snmp]", transport.output_text(result.text, tags) or "")
        command = r.redact("<rpc-reply><output>community FixtureCommunity;\n&quot;x&quot;</output></rpc-reply>")
        self.assertEqual(command.text, "<rpc-reply><output>community REDACTED;\n&quot;x&quot;</output></rpc-reply>")
        encoded = r.redact(
            "<rpc-reply><configuration-output>+   community a&amp;b {\n"
            "+   secret &#34;$8$x&#34;; ## SECRET-DATA\n</configuration-output></rpc-reply>"
        )  # an entity inside a word or for the quotes: the whole value is masked
        self.assertEqual(
            encoded.text,
            "<rpc-reply><configuration-output>+   community REDACTED {\n"
            "+   secret REDACTED; ## SECRET-DATA\n</configuration-output></rpc-reply>",
        )

    def test_configuration_text_that_cannot_be_masked_raises(self) -> None:
        for body in (
            "+   communit&#121; FixtureCommunity {\n",  # an entity hides the statement name
            "+   unknown-statement ## SECRET-DATA\n",  # a marked line with no value the tool can find
        ):
            reply = f"<rpc-reply><configuration-output>{body}</configuration-output></rpc-reply>"
            with self.subTest(body=body), self.assertRaises(r.RedactionError):
                r.redact(reply)

    def test_every_other_byte_is_kept(self) -> None:
        for path in sorted(BASE.glob("*.xml")):
            with self.subTest(file=path.name):
                text = path.read_text(encoding="utf-8")
                result = r.redact(text)
                self.assertEqual(result.text, text)
                self.assertEqual(result.total, 0)

    def test_prefixed_attributed_and_empty_secret_leaves(self) -> None:
        reply = (
            '<rpc-reply xmlns:junos="urn:x"><junos:secret junos:a="1">$9$prefixed</junos:secret>'
            '<pre-shared-key><ascii-text>$9$nested</ascii-text></pre-shared-key><secret/><secret junos:a="2"/>'
            "<keyring>not-a-key</keyring><password>\n</password><name>kept</name></rpc-reply>"
        )
        result = r.redact(reply)
        self.assertNotIn("prefixed", result.text)
        self.assertNotIn("nested", result.text)
        self.assertIn('<junos:secret junos:a="1">REDACTED</junos:secret>', result.text)
        self.assertIn("<pre-shared-key>REDACTED</pre-shared-key>", result.text)
        self.assertIn('<secret/><secret junos:a="2"/><keyring>not-a-key</keyring><password>\n</password>', result.text)
        self.assertEqual(result.elements, 2)

    def test_a_reply_that_cannot_be_verified_raises(self) -> None:
        for reply in (
            "<rpc-reply><comment>&#36;9&#36;encoded</comment></rpc-reply>",  # an entity hides the marker
            "<rpc-reply><key><a><key>inner</key></a></key></rpc-reply>",  # nested: masking breaks the XML
            "<rpc-reply><source>ftp&#58;//user:pass@host/x</source></rpc-reply>",  # the same, in the scheme
            "not XML",
            '<!DOCTYPE r [<!ENTITY e "x">]><rpc-reply>&e;</rpc-reply>',
        ):
            with self.subTest(reply=reply), self.assertRaises(r.RedactionError):
                r.redact(reply)


# --- credentials and the host key ---------------------------------------------------------------------


class CredentialTests(TempDir):
    def args(self, *extra: str) -> Any:
        return r.parser().parse_args([*self.args_list(), *extra])

    def env_file(self, mode: int, text: str = "") -> Path:
        path = self.tmp / "jwicket-env"
        path.write_text(
            text
            or f"# lab\nJWICKET_SRX_HOST=192.0.2.10\nexport JWICKET_ROOT_USERNAME='labadmin'\n"
            f'JWICKET_ROOT_PASSWORD="{PASSWORD}"\n',
            encoding="utf-8",
        )
        path.chmod(mode)
        return path

    def test_no_password_on_the_command_line(self) -> None:
        err = io.StringIO()
        for flag in ("--password", "--passwd", "--pass"):
            with self.subTest(flag=flag), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
                r.parser().parse_args([*self.args_list(), "--user", "labadmin", flag, PASSWORD])
            self.assertEqual(raised.exception.code, 2)

    def args_list(self) -> List[str]:
        return ["--host-key", hostkeys.fingerprint(KEY_A), "--account-class", "super-user", "--rollback-sequence", "0",
                "--out", str(self.out)]  # fmt: skip

    def test_a_private_env_file_gives_the_account(self) -> None:
        values: Dict[str, str] = {}
        host, login = r.resolve_login(self.args("--env-file", str(self.env_file(0o600)), "--role", "root"), values)
        self.assertEqual((host, login.user, login.password), ("192.0.2.10", "labadmin", PASSWORD))
        self.assertNotIn(PASSWORD, repr(login))
        self.assertIn("password=set", repr(login))

    def test_an_env_file_others_can_read_or_write_is_refused(self) -> None:
        for mode in (0o644, 0o640, 0o620, 0o602):
            with self.subTest(mode=oct(mode)), self.assertRaises(ValueError):
                r.resolve_login(self.args("--env-file", str(self.env_file(mode)), "--role", "root"), {})

    def test_a_linked_env_file_is_refused(self) -> None:
        target = self.env_file(0o600)
        link = self.tmp / "env-link"
        link.symlink_to(target)
        with self.assertRaises(ValueError):
            r.resolve_login(self.args("--env-file", str(link), "--role", "root"), {})

    def test_env_file_needs_a_role_and_the_pair(self) -> None:
        env = str(self.env_file(0o600))
        with self.assertRaises(ValueError):
            r.resolve_login(self.args("--env-file", env), {})
        with self.assertRaises(ValueError):
            r.resolve_login(self.args("--env-file", env, "--role", "ro"), {})
        with self.assertRaises(ValueError):
            r.resolve_login(self.args("--env-file", env, "--role", "root", "--password-prompt"), {})

    def test_a_typed_password_or_a_key(self) -> None:
        with mock.patch.object(r.sys.stdin, "isatty", return_value=True):
            host, login = r.resolve_login(
                self.args("--host", "lab-srx-1", "--user", "labadmin", "--password-prompt"), {}, lambda _: "typed"
            )
        self.assertEqual((host, login.password), ("lab-srx-1", "typed"))
        key = self.tmp / "id_lab"
        key.write_text("not a real key", encoding="utf-8")
        _, login = r.resolve_login(self.args("--host", "lab-srx-1", "--user", "labadmin", "--identity-file", str(key)),
                                   {})  # fmt: skip
        self.assertEqual((login.identity_file, login.password), (str(key), None))
        with self.assertRaises(ValueError):
            r.resolve_login(self.args("--host", "admin@lab-srx-1", "--user", "labadmin"), {})

    def test_the_main_refuses_a_shared_env_file_before_any_contact(self) -> None:
        fetched: List[Any] = []
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = r.main(
                [*self.args_list(), "--env-file", str(self.env_file(0o644)), "--role", "root"],
                fetch=lambda *a: fetched.append(a) or KEY_A,
            )
        self.assertEqual(code, 2)
        self.assertEqual(fetched, [])
        self.assertIn("chmod 600", err.getvalue())
        self.assertNotIn(PASSWORD, err.getvalue())


class HostKeyTests(TempDir):
    def run_main(self, pin: str, key: Tuple[str, bytes], *extra: str) -> Tuple[int, List[Any], str, str]:
        made: List[Any] = []
        seen: Dict[str, str] = {}
        fetched: List[Sequence[str]] = []

        def fetch(host: str, port: int, types: Sequence[str]) -> Tuple[str, bytes]:
            fetched.append(types)
            return key

        def factory(host: str, port: int, login: Any, ssh_config: str) -> Any:
            config = Path(ssh_config)
            seen["config"] = config.read_text(encoding="utf-8")
            seen["known"] = (config.parent / "known_hosts").read_text(encoding="utf-8")
            pyez = channel(FakeConn(fixture_replies()), login)
            made.append(pyez)
            return pyez

        out, err = io.StringIO(), io.StringIO()
        argv = ["--host", "192.0.2.10", "--user", "labadmin", "--host-key", pin, "--account-class", "super-user",
                "--rollback-sequence", "0", "--out", str(self.out), *extra]  # fmt: skip
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = r.main(argv, fetch=fetch, channel_factory=factory)
        self.seen = seen
        self.fetched = fetched
        return code, made, out.getvalue(), err.getvalue()

    def test_a_matching_key_records_through_a_pinned_session(self) -> None:
        code, made, out, err = self.run_main(hostkeys.fingerprint(KEY_A), KEY_A)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(made), 1)
        self.assertEqual(self.seen["known"].strip(), hostkeys.known_line("192.0.2.10", 22, KEY_A))
        self.assertIn("StrictHostKeyChecking yes", self.seen["config"])
        self.assertEqual(self.fetched, [()])
        self.assertTrue((self.out / "SOURCE.md").is_file())
        self.assertIn("review them before committing", out)

    def test_another_key_stops_before_netconf(self) -> None:
        code, made, _, err = self.run_main(hostkeys.fingerprint(KEY_A), KEY_B)
        self.assertEqual(code, 1)
        self.assertEqual(made, [])
        self.assertFalse(self.out.exists())
        self.assertIn("nothing was sent", err)

    def test_the_key_type_steers_the_key_exchange(self) -> None:
        code, _, _, err = self.run_main(hostkeys.fingerprint(KEY_A), KEY_A, "--host-key-type", "ssh-ed25519")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.fetched, [("ssh-ed25519",)])

    def test_a_bad_pin_is_a_usage_error(self) -> None:
        code, made, _, _ = self.run_main("SHA256:short", KEY_A)
        self.assertEqual(code, 2)
        self.assertEqual(made, [])

    def test_a_host_key_rejected_by_the_session_is_reported(self) -> None:
        class Rejected(FakeErrors.ConnectError):
            pass

        class SSHUnknownHostError(Exception):
            pass

        def factory(**kwargs: Any) -> Any:
            device = FakeDevice(FakeConn({}), **kwargs)

            def refuse() -> None:
                raise Rejected("ConnectRefusedError") from SSHUnknownHostError("unknown host key")

            device.open = refuse  # type: ignore[method-assign]
            return device

        pyez = r.PyezChannel("192.0.2.10", 22, r.Login("labadmin"), "/run/ssh_config", device_factory=factory,
                             errors=FakeErrors, raise_none=0)  # fmt: skip
        with self.assertRaises(transport.HostKeyRejected):
            pyez.open()
        with self.assertRaises(transport.SessionLost):
            pyez.send(r.FIXED_REQUESTS[0])


class SourceTests(unittest.TestCase):
    def test_python_37_syntax_and_no_process_calls(self) -> None:
        source = SCRIPT.read_text(encoding="utf-8")
        if sys.version_info >= (3, 8):
            tree = ast.parse(source, filename=str(SCRIPT), feature_version=(3, 7))
        else:  # pragma: no cover - 3.7's own grammar is the floor
            tree = ast.parse(source, filename=str(SCRIPT))
        imported: Set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertEqual(imported & {"subprocess", "pty", "multiprocessing", "socket", "paramiko", "urllib"}, set())
        self.assertNotIn("os.system", source)


# --- the real libraries (PyEZ 2.8.3, ncclient 0.7.1) --------------------------------------------------


def _pyez() -> Any:
    try:
        from jnpr.junos import exception as ez_errors
        from jnpr.junos.rpcmeta import _RpcMetaExec
        from lxml import etree
    except ImportError as exc:
        if REQUIRE_PYEZ:
            raise AssertionError(f"JWICKET_REQUIRE_PYEZ=1 but the pinned libraries are missing: {exc}") from exc
        return None
    return ez_errors, _RpcMetaExec, etree


@unittest.skipIf(_pyez() is None, "junos-eznc is not installed (JWICKET_REQUIRE_PYEZ=1 makes this fail)")
class PyezEquivalenceTests(unittest.TestCase):
    def test_the_requests_are_the_elements_pyez_builds_for_the_installer(self) -> None:
        ez_errors, rpc_meta, etree = _pyez()

        class CapturingDevice:
            """PyEZ's Device as far as its request builder needs it; it captures instead of sending."""

            def __init__(self, **kwargs: Any) -> None:
                self.sent: List[str] = []
                self.transform = None
                self.rpc = rpc_meta(self)
                self.timeout = 0

            def open(self) -> None:
                pass

            def close(self) -> None:
                pass

            def execute(self, rpc_cmd: Any, **kwargs: Any) -> Any:
                self.sent.append(etree.tostring(rpc_cmd, encoding="unicode"))
                return etree.Element("ok")

        class Clock:
            def monotonic(self) -> float:
                return 0.0

            def sleep(self, seconds: float) -> None:
                pass

        sequence = 5
        device = CapturingDevice()
        nc = transport.PyezNetconf(
            transport.Target("192.0.2.10", "labadmin"), transport.Credentials(), "/run/ssh_config", Clock(),
            device_factory=lambda **kw: device, config_factory=lambda dev: None, errors=ez_errors,
        )  # fmt: skip
        nc.open()
        # The calls of workstation.Executor._preflight, _delta and transport.read_jet_status, in the recorder's
        # order, then the rollback read in the other order, which only the recorder sends.
        for name in ("get-software-information", "get-chassis-cluster-status", "get-chassis-inventory"):
            nc.read(name)
        nc.read("get-flow-session-information", summary=True)
        nc.get_configuration(database="committed", inherit=False)
        nc.get_configuration(database="committed", inherit=True)
        nc.read("get-commit-information")
        for directory in (*plan.READ_DIRS, *plan.S1_SCRIPT_DIRS):
            nc.read("file-list", detail=True, path=directory)
        for path in r.CHECKSUM_PATHS:
            nc.read("get-sha256-checksum-information", path=path)
        transport.read_jet_status(nc.read)
        nc.read("command")
        workstation_executor(nc)._delta(sequence)  # the installer's own rollback read, through PyEZ
        nc.read("get-rollback-information", rollback=str(sequence + 1), compare=str(sequence))
        requests = r.requests_for(sequence)
        self.assertEqual(len(device.sent), len(requests))
        for built, request in zip(device.sent, requests):
            with self.subTest(file=request.file):
                self.assertEqual(xml_shape(built), xml_shape(request.xml()))

    def test_the_raw_reply_is_read_where_ncclient_keeps_it(self) -> None:
        from ncclient.devices.junos import JunosDeviceHandler
        from ncclient.operations import RaiseMode
        from ncclient.operations.rpc import RPCReply
        from ncclient.xml_ import NCElement

        raw = (
            '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0" message-id="7">'
            "<commit-information/></rpc-reply>"
        )
        handler = JunosDeviceHandler({"name": "junos"})
        element = NCElement(RPCReply(raw), handler.transform_reply())
        self.assertEqual(r._raw_reply(element), raw)
        self.assertEqual(r._raw_reply(RPCReply(raw)), raw)
        self.assertEqual(RaiseMode.NONE, 0)

    def test_an_rpc_error_comes_back_as_a_reply_with_raise_mode_none(self) -> None:
        """PyezChannel.open sets the raise mode of PyEZ's Device._conn to NONE, and send calls its rpc: with
        ncclient's own Manager and the Junos device handler PyEZ uses, an rpc-error then comes back as a
        reply instead of an RPCError. Only the transport is fake: the reply arrives as the request is sent."""
        from ncclient.devices.junos import JunosDeviceHandler
        from ncclient.manager import Manager
        from ncclient.operations import RaiseMode, RPCError

        error = (
            "<rpc-error><error-type>protocol</error-type><error-tag>operation-failed</error-tag>"
            "<error-severity>error</error-severity>"
            "<error-message>/var/db/jwicket/tls.crt: No such file or directory</error-message></rpc-error>"
        )

        class Session:
            id = None

            def __init__(self) -> None:
                self.listener: Any = None
                self.sent: List[str] = []

            def get_listener_instance(self, cls: Any) -> Any:
                return self.listener

            def add_listener(self, listener: Any) -> None:
                self.listener = listener

            def send(self, message: str) -> None:
                self.sent.append(message)
                found = re.search(r'message-id="([^"]+)"', message)
                assert found is not None
                raw = (
                    f'<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0" message-id="{found.group(1)}">'
                    f"{error}</rpc-reply>"
                )
                self.listener._id2rpc[found.group(1)].deliver_reply(raw)

        session = Session()
        manager = Manager(session, JunosDeviceHandler({"name": "junos"}), timeout=1)
        request = next(q for q in r.FIXED_REQUESTS if q.file == "sha256-tls.crt.xml")
        with self.assertRaises(RPCError):
            manager.rpc(request.xml())  # ncclient's default raise mode, ALL
        manager.raise_mode = RaiseMode.NONE
        raw = r._raw_reply(manager.rpc(request.xml()))
        self.assertIn(error, raw)
        self.assertEqual(r.redact(raw).text, raw)
        self.assertIn(request.xml(), session.sent[-1])

    def test_pyez_takes_the_device_keywords(self) -> None:
        from jnpr.junos import Device

        with tempfile.TemporaryDirectory() as tmp:
            _, config = hostkeys.pinned_files(Path(tmp), "192.0.2.10", [22], KEY_A)
            pyez = r.PyezChannel("192.0.2.10", 22, r.Login("labadmin", password=PASSWORD), str(config))
            device = Device(**pyez.device_kwargs())  # builds the object only: nothing connects
            self.assertIs(device._hostkey_verify, True)
            self.assertEqual(device._ssh_config, str(config))
            self.assertIs(device.connected, False)


if __name__ == "__main__":
    unittest.main()
