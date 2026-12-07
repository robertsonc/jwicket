"""C13 reads J-Wicket's process state from recorded JET status replies, and an unclear read is never "gone"."""

from __future__ import annotations

import unittest
from pathlib import Path

import install_support  # noqa: F401 - puts tools/ on sys.path, as the other installer tests do

from jwicket_install import health, state

ROOT = Path(__file__).resolve().parent.parent

FIXTURES = ROOT / "tests" / "fixtures" / "install_rpc"


def recorded(name: str) -> str:
    return (FIXTURES / f"srx4100-25.2R1-S1.4-jet-status{name}.xml").read_text(encoding="utf-8")


class RecordedReplyTests(unittest.TestCase):
    """Shapes recorded on the lab SRX4100, Junos 25.2R1-S1.4, 2026-11-29 and 2026-11-30."""

    def test_running(self) -> None:
        found = health.process_state(recorded(""))
        self.assertEqual(found.kind, health.RUNNING)
        self.assertIsNotNone(found.pid)
        self.assertEqual(health.process_id_from_reply(recorded("")), found.pid)

    def test_exited_through_the_cli(self) -> None:
        self.assertEqual(health.process_state(recorded("-exited-cli")).kind, health.ABSENT)

    def test_unknown_name_is_absent_only_for_jwicket_py(self) -> None:
        # Recorded for jwicket_nosuch.py: another name is not evidence about J-Wicket.
        self.assertEqual(health.process_state(recorded("-invalid-name-cli")).kind, health.UNKNOWN)
        ours = recorded("-invalid-name-cli").replace("jwicket_nosuch.py", "jwicket.py")
        self.assertEqual(health.process_state(ours).kind, health.ABSENT)

    def test_another_apps_exit_is_not_jwickets(self) -> None:
        self.assertEqual(health.process_state(recorded("-exited-other-app-pyez")).kind, health.UNKNOWN)
        ours = recorded("-exited-other-app-pyez").replace("jwicket_probe", "jwicket")
        self.assertEqual(health.process_state(ours).kind, health.ABSENT)


class FailClosedTests(unittest.TestCase):
    def test_anything_unclear_is_unknown(self) -> None:
        for reply in (
            None,
            state.RpcErrorReply("RpcError(severity: error, bad_element: jwicket.py, message: syntax error)"),
            state.RpcErrorReply("permission denied"),
            "<rpc-reply><not-xml",
            "<rpc-reply/>",
            "<error><message>error: could not connect to extension-service</message></error>",
            "<error><message>a</message></error><error><message>b</message></error>",
            "<rpc-reply><jet-script-results><name>jwicket</name></jet-script-results></rpc-reply>",
            "<rpc-reply><jet-script-results><name>other</name><process-id>5</process-id></jet-script-results>"
            "</rpc-reply>",
            "<rpc-reply><output>Extension service application details:\nName : jwicket.py\n</output></rpc-reply>",
        ):
            with self.subTest(reply=reply):
                found = health.process_state(reply)
                self.assertEqual(found.kind, health.UNKNOWN)
                self.assertIsNone(health.process_id_from_reply(reply))

    def test_a_refused_native_read_with_the_exit_message_is_absent(self) -> None:
        # PyEZ's str(RpcError), on a release whose native RPC accepts the name (inferred shape).
        wrapped = "RpcError(severity: error, bad_element: None, message: Application: 'jwicket' has already exited)"
        self.assertEqual(health.process_state(state.RpcErrorReply(wrapped)).kind, health.ABSENT)

    def test_the_live_c13_reply_is_absent(self) -> None:
        # Recorded by C13 on the lab SRX4100, 2026-12-06: jwicket.py still in the script directory, its stanza
        # just removed; the same at both reads 10 s apart.
        live = "RpcError(severity: error, bad_element: None, message: invalid script name: jwicket.py)"
        self.assertEqual(health.process_state(state.RpcErrorReply(live)).kind, health.ABSENT)

    def test_documented_none_active_is_absent(self) -> None:
        reply = "<rpc-reply><output>warning: No active extension-services</output></rpc-reply>"
        self.assertEqual(health.process_state(reply).kind, health.ABSENT)

    def test_legacy_text_with_a_pid_is_running(self) -> None:
        reply = "<rpc-reply><output>Name : jwicket.py\nProcess-id: 4242\n</output></rpc-reply>"
        self.assertEqual(health.process_state(reply), health.ProcessState(health.RUNNING, pid=4242))


if __name__ == "__main__":
    unittest.main()
