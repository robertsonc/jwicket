"""The lab-only phase-2 runner (tools/lab/re_load_phase2.py, Q-LOAD-04 phase 2)."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "tools" / "lab"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, LAB / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Phase2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.m = load("re_load_phase2")

    def test_valid_sessions_from_the_summary_text(self) -> None:
        text = "Unicast-sessions: 39\nSessions-in-use: 72\n  Valid sessions: 20004\n  Pending sessions: 0\n"
        self.assertEqual(self.m.valid_sessions(text), 20004)
        self.assertIsNone(self.m.valid_sessions("error: syntax error"))

    def test_alarm_count(self) -> None:
        self.assertEqual(self.m.alarm_count("No alarms currently active\n"), 0)
        self.assertEqual(self.m.alarm_count("2 alarms currently active\nAlarm time ..."), 2)
        self.assertEqual(self.m.alarm_count("1 alarm currently active\n"), 1)
        self.assertIsNone(self.m.alarm_count(""))

    def test_four_operators_at_most_two_sessions_each(self) -> None:
        self.assertEqual(self.m.operator_names("jw-ro, jw-su,jw-ro,jw-su"), ["jw-ro", "jw-su", "jw-ro", "jw-su"])
        with self.assertRaises(ValueError):
            self.m.operator_names("jw-ro,jw-su")
        with self.assertRaises(ValueError):
            self.m.operator_names("jw-ro,jw-ro,jw-ro,jw-su")

    def test_summarize_keeps_no_rows(self) -> None:
        reply = {"status": 200, "seconds": 1.2, "bytes": 999, "retry_after": None, "payload": {
            "meta": {"min_interval_s": 1.5, "suggested_interval_s": 5},
            "sessions": {"status": "ok", "rows": [{"src": "198.51.100.100"}] * 3},
            "summary": {"status": "ok"}, "matching": 3}}
        brief = self.m.summarize(reply)
        self.assertEqual((brief["rows"], brief["matching"], brief["table_status"]), (3, 3, "ok"))
        self.assertNotIn("198.51.100.100", repr(brief))

        self.assertIsNone(brief["sample_id"])
        self.assertEqual(brief["timing_ms"], {})

    def test_summarize_separates_read_and_delivery_with_only_known_measurements(self) -> None:
        meta = {"sample_id": "ad" * 16, "reused": True, "joined": True, "timing_ms": {
            "list_wait": 0, "list_rpc": 42.5, "gauge_rpc": True, "read_total": float("inf"),
            "normalize": -1, "summary_rpc": "unexpected", "unknown": 125}}
        reply = {"status": 200, "seconds": 0.2, "bytes": 432, "retry_after": None,
                 "payload": {"meta": meta}, "encode_ms": self.m._encode_ms("other;dur=13, encode;dur=0.350")}
        brief = self.m.summarize(reply)
        self.assertEqual(brief["sample_id"], "ad" * 16)
        self.assertTrue(brief["reused"] and brief["joined"])
        self.assertEqual(brief["timing_ms"], {"list_wait": 0, "list_rpc": 42.5})
        self.assertEqual(brief["encode_ms"], 0.35)
        meta["sample_id"] = "unexpected"
        self.assertIsNone(self.m.summarize(reply)["sample_id"])
        self.assertIsNone(self.m._encode_ms("encode;dur=-9"))

    def test_rpc_counts_exclude_reused_deliveries_and_unknown_fields(self) -> None:
        counts = {"summary": 1, "gauge": 1, "list": 0}
        reply = {"status": 200, "seconds": 0.2, "bytes": 432, "retry_after": None, "payload": {}}
        for flags, n in (({}, 2), ({"reused": True}, 0), ({"joined": True, "reused": True}, 0)):
            reply["payload"] = {"meta": {**flags, "rpc_attempts": {**counts, "extra": "sensitive"}}}
            brief = self.m.summarize(reply)
            self.assertEqual(brief["rpc_attempts"], counts)
            self.assertEqual(brief["new_rpc_attempts"], n)
            self.assertNotIn("sensitive", repr(brief))
        for missing in (None, {}, "unexpected", {**counts, "list": True}, {**counts, "summary": -1}):
            reply["payload"] = {"meta": {"rpc_attempts": missing}}
            brief = self.m.summarize(reply)
            self.assertEqual(brief["rpc_attempts"], {})
            self.assertIsNone(brief["new_rpc_attempts"])

    def test_cpu_metrics_are_optional_and_separate_from_elapsed_and_reuse(self) -> None:
        header = "encode;dur=2.3, encode-thread-cpu;dur=0.125"
        self.assertEqual(self.m._encode_ms(header), 2.3)
        self.assertIsNone(self.m._encode_ms("encode;dur=2.3", cpu=True))
        reply = {"status": 200, "seconds": 3, "bytes": 32, "retry_after": None,
                 "encode_thread_cpu_ms": self.m._encode_ms(header, cpu=True),
                 "payload": {"meta": {"reused": True, "timing_ms": {"list_rpc": 501},
                                      "thread_cpu_ms": {"list_rpc": 0, "unknown": "private", "normalize": False}}}}
        brief = self.m.summarize(reply)
        self.assertEqual(brief["thread_cpu_ms"], {"list_rpc": 0})
        self.assertEqual(brief["timing_ms"], {"list_rpc": 501})
        self.assertEqual(brief["encode_thread_cpu_ms"], 0.125)
        self.assertNotIn("private", repr(brief))

    def test_pin_refuses_any_other_certificate(self) -> None:
        der = b"certificate"

        class Sock:
            def getpeercert(self, binary_form: bool = False) -> bytes:
                return der

        pin = self.m.PinnedContext(":".join(hashlib.sha256(der).hexdigest()[i:i + 2] for i in range(0, 64, 2)))
        pin.check(Sock())
        other = self.m.PinnedContext("00" * 32)
        with self.assertRaises(Exception):  # noqa: B017 - ssl.SSLError, a subclass of OSError
            other.check(Sock())

    def test_busy_aborts_on_zero_and_a_long_spell(self) -> None:
        self.assertIsNotNone(self.m.Busy().check(0.0, 0.0))
        busy = self.m.Busy()
        self.assertIsNone(busy.check(8.0, 0.0))
        self.assertIsNone(busy.check(8.0, 60.0))
        self.assertIsNotNone(busy.check(8.0, 60.1))

    def test_emulated_reads_follow_jwicket_guard_and_gauge(self) -> None:
        calls = []
        counts = {"active": 6000, "matching": None}

        class Reply:
            def findall(self, path: str) -> list:
                return [1, 2, 3]

        class Rpc:
            def get_flow_session_information(self, **kwargs: str) -> object:
                calls.append(dict(kwargs))
                return kwargs if kwargs.get("summary") else Reply()

        class Dev:
            rpc = Rpc()

        class Sess:
            MAX_UNFILTERED = 5000

            @staticmethod
            def parse_summary(reply: dict) -> dict:
                if "destination_port" in reply:
                    return {"active": counts["active"], "matching": 100}
                return {"active": counts["active"], "matching": counts["matching"]}

        op = self.m.Emulated.__new__(self.m.Emulated)
        op.dev, op.user, op.sess, op.gauge_at = Dev(), "e1", Sess(), float("-inf")
        # Unfiltered above 5,000: the summary only, no list.
        out = op.read({})
        self.assertEqual((out["matching"], out["listed"]), (6000, False))
        self.assertEqual(calls, [{"summary": True}])
        # Unfiltered at or under 5,000: summary then list.
        calls.clear()
        counts["active"] = 5000
        self.assertTrue(op.read({})["listed"])
        self.assertEqual(calls, [{"summary": True}, {}])
        # Filtered: counted summary, the gauge once per 30 s, then the list of the 100.
        calls.clear()
        out = op.read({"destination-port": "9001"})
        self.assertEqual((out["matching"], out["rows"]), (100, 3))
        self.assertEqual(calls, [{"summary": True, "destination_port": "9001"}, {"summary": True},
                                 {"destination_port": "9001"}])
        calls.clear()
        op.read({"destination-port": "9001"})
        self.assertEqual(len(calls), 2)  # no second gauge within 30 s


if __name__ == "__main__":
    unittest.main()
