"""The phase-2 driver stops its own reads and generator (tools/lab/re_load_phase2.py).

The whole run is driven here with a faked device, load host and J-Wicket, on a clock of
milliseconds. Nothing in this file says how a device behaves.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Dict, List, Optional
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from test_live import LiveHttpBase
from test_re_load_phase2 import load

from jwicket import pressure

FAST = {"SAMPLE_EVERY_S": 0.02, "PROCESS_EVERY_S": 0.05, "CANARY_EVERY_S": 0.05}


class Rig:
    """One fake lab. ``events`` is the order in which things reached the device and the load host."""

    def __init__(self) -> None:
        self.m = load("re_load_phase2")
        self.cost = load("session_cost")
        self.events: List[str] = []
        self.idle: Callable[[], Optional[float]] = lambda: 70.0
        self.processes: Callable[[], str] = lambda: " 77 jwicket 20 0 1M 1M select 0 0:01 1.00% cscript\n"
        self.read: Callable[[], None] = lambda: None
        self.cli: Dict[str, str] = {}
        self.login = 200
        self.generator_exit = 0
        self.samples = 0
        self.records: List[Dict[str, Any]] = []

    def device(self, **_: Any) -> Any:
        rig = self

        def cpu() -> Any:
            rig.samples += 1
            idle = rig.idle()
            text = "" if idle is None else f"<cpu-idle>{idle}</cpu-idle>"
            return ElementTree.fromstring(f"<r>{text}<cpu-idle1>70</cpu-idle1></r>")

        def cli(command: str, format: str = "text") -> Any:  # noqa: A002 - PyEZ's own name
            reply = ElementTree.Element("output")
            reply.text = rig.processes() if "processes" in command else "Valid sessions: 480\n"
            return reply

        dev = Mock()
        dev.rpc.get_route_engine_information = cpu
        dev.rpc.get_performance_summary_information = lambda: ElementTree.fromstring(
            "<r><spu-cpu-utilization>0</spu-cpu-utilization></r>")
        dev.rpc.cli = cli
        return dev

    def ssh(self, command: List[str], **_: Any) -> Any:
        last = command[-1]
        if "srxload" in last:
            self.events.append("generator " + last.split()[-1])
            return Mock(returncode=self.generator_exit, stdout=b"")
        answers = {"show system connections | match 7804 | count": "Count: 3 lines",
                   "show system alarms": "No alarms currently active", **self.cli}
        return Mock(returncode=0, stdout=answers.get(last, "").encode())

    def operator(self, base: str, user: str, *_: Any) -> Any:
        op = Mock(user=user)
        op.sign_in.side_effect = lambda: self.events.append("sign-in") or {"login": self.login, "session": 200}
        op.sign_out.return_value = 200

        def sessions(query: str) -> Dict[str, Any]:
            self.events.append("read" + query)
            n = sum(e.startswith("read") for e in self.events)
            started = time.monotonic()
            self.read()
            only = "rows=none" in query
            return {"status": 200, "seconds": time.monotonic() - started, "bytes": 10, "retry_after": None, "payload": {
                "meta": {"min_interval_s": 0.01, "suggested_interval_s": 0.01, "sample_id": f"{n:032x}",
                         "pressure": {"level": "normal"}},
                "summary": {"status": "ok", "active": 480, "cached": False}, "matching": 480,
                "sessions": {"status": "not-requested" if only else "ok", "rows": [] if only else [{}] * 3}}}

        op.sessions.side_effect = sessions
        return op

    def run(self, *extra: str, **constants: float) -> int:
        junos = ModuleType("jnpr.junos")
        junos.Device = self.device  # type: ignore[attr-defined]
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()) as err, patch.multiple(self.m, **{**FAST, **constants}), \
                patch.dict(sys.modules, {"jnpr": ModuleType("jnpr"), "jnpr.junos": junos}), \
                patch.object(self.m, "Operator", self.operator), \
                patch.object(self.m.getpass, "getpass", return_value="x"), \
                patch.object(subprocess, "run", self.ssh):
            code = self.m.main([
                "--host", "h", "--user", "u", "--key", "k", "--jwicket", "https://j", "--cert-sha256", "00" * 32,
                "--loadhost", "l", "--loadhost-key", "k", "--sizes", "480", "--settle", "0.1", "--step", "0.2",
                "--hold", "1.2", "--out", folder, *extra])
            self.stderr = err.getvalue()
            self.records = [json.loads(x) for x in (Path(folder) / "samples.jsonl").read_text().splitlines()]
        return int(code)

    def reason(self) -> str:
        return str(self.records[-1]["aborted"])


class AbortTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rig = Rig()

    def reading(self) -> bool:
        return any(e.startswith("read") for e in self.rig.events)

    def test_zero_idle_stops_generator_while_a_read_is_in_flight_and_nothing_starts_after(self) -> None:
        finished = threading.Event()

        def slow() -> None:
            deadline = time.monotonic() + 2
            while "generator 0" not in self.rig.events and time.monotonic() < deadline:
                time.sleep(0.005)
            self.rig.events.append("read finished")
            finished.set()

        self.rig.read = slow
        self.rig.idle = lambda: 0.0 if self.reading() else 70.0
        self.assertEqual(self.rig.run(), 3)
        self.assertTrue(finished.is_set())
        self.assertIn("idle 0", self.rig.reason())
        events = self.rig.events
        self.assertLess(events.index("generator 0"), events.index("read finished"))
        self.assertEqual(events.count("sign-in"), 1)
        self.assertEqual(sum(e.startswith("read") and e != "read finished" for e in events), 1)

    def test_an_abort_does_not_wait_for_the_process_list(self) -> None:
        self.rig.idle = lambda: 0.0
        self.rig.processes = lambda: self.rig.events.append("processes") or ""
        self.assertEqual(self.rig.run(), 3)
        self.assertNotIn("processes", self.rig.events)

    def test_a_failed_monitor_stops_the_run(self) -> None:
        def broken() -> str:
            raise OSError("lost")

        self.rig.processes = broken
        self.assertEqual(self.rig.run(), 3)
        self.assertIn("the collector failed: OSError", self.rig.reason())

    def test_a_missing_figure_stops_the_run(self) -> None:
        self.rig.idle = lambda: None
        self.assertEqual(self.rig.run(), 3)
        self.assertIn("no short-window", self.rig.reason())
        rig = self.rig = Rig()
        rig.cli["show system alarms"] = "unreadable"
        self.assertEqual(rig.run(), 3)
        self.assertIn("alarm count", rig.reason())

    def test_a_stalled_sampler_stops_the_run(self) -> None:
        stalled = threading.Event()
        self.addCleanup(stalled.set)

        def idle() -> float:
            if self.reading():
                stalled.wait(1)
            return 70.0

        self.rig.idle = idle
        self.assertEqual(self.rig.run(STALE_S=0.15, WATCHDOG_EVERY_S=0.01), 3)
        self.assertIn("no routing-engine sample", self.rig.reason())

    def test_section_nine_stops_on_a_slow_read_and_on_a_read_that_holds_the_engine_busy(self) -> None:
        self.rig.read = lambda: time.sleep(0.3)
        self.assertEqual(self.rig.run(SLOW_READ_S=0.1, WATCHDOG_EVERY_S=0.01), 3)
        self.assertIn("one Sessions read", self.rig.reason())
        self.rig = Rig()
        self.rig.read = lambda: time.sleep(0.15)
        self.rig.idle = lambda: 9.0 if self.reading() else 70.0
        self.assertEqual(self.rig.run(), 3)
        self.assertIn("one read held", self.rig.reason())

    def test_two_high_samples_of_different_reads_are_not_one_held_read(self) -> None:
        held = self.rig.m.Held()
        self.assertFalse(held.check(9, 5, 1))
        self.assertFalse(held.check(9, 10, 6))  # the first read ended between the samples
        self.assertTrue(held.check(10, 15, 6))
        self.assertFalse(held.check(11, 20, 6))
        self.assertFalse(held.check(9, 25, 6))
        self.assertFalse(held.check(9, 30, None))

    def test_stop_file_failed_sign_in_and_interrupt_stop_the_run(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            flag = Path(folder) / "stop"
            self.rig.read = flag.touch
            self.assertEqual(self.rig.run("--stop-file", str(flag), WATCHDOG_EVERY_S=0.01), 3)
        self.assertIn("stop file", self.rig.reason())
        self.rig = Rig()
        self.rig.login = 401
        self.assertEqual(self.rig.run(), 3)
        self.assertFalse(self.reading())
        self.rig = Rig()
        with patch.object(self.rig.m, "valid_sessions", side_effect=KeyboardInterrupt):
            self.assertEqual(self.rig.run(), 3)
        self.assertEqual(self.rig.reason(), "stopped by the operator")
        self.assertEqual(self.rig.events[-1], "generator 0")

    def test_a_generator_that_will_not_stop_is_reported(self) -> None:
        self.rig.generator_exit = 255
        self.assertEqual(self.rig.run(), 4)
        self.assertIn("MAY STILL BE RUNNING", self.rig.stderr)
        self.assertIs(self.rig.records[-1]["generator_off"], False)

    def test_a_healthy_run_of_the_paced_steps_feeds_the_comparison(self) -> None:
        self.rig.read = lambda: time.sleep(0.03)
        self.assertEqual(self.rig.run("--steps", "one,filtered,summary,two", "--hold", "1.6", SECOND_WINDOW_S=0.01), 0)
        self.assertEqual(self.rig.events[0], "generator 480")
        self.assertEqual(self.rig.events[-1], "generator 0")
        self.assertEqual({e for e in self.rig.events if e.startswith("read")},
                         {"read", "read?dport=9001", "read?rows=none"})
        self.assertEqual(self.rig.events.count("sign-in"), 4)  # two windows share one sign-in
        reads = [r for r in self.rig.records if r["kind"] == "read"]
        self.assertEqual({r["pressure_level"] for r in reads}, {"normal"})
        self.assertEqual({r.get("client") for r in reads if r["step"] == "480:two"}, {0, 1})
        report = self.rig.cost.compare(self.rig.records, 480)
        self.assertEqual([s["mode"] for s in report["steps"]], ["one", "filtered", "summary", "two"])
        for step in report["steps"]:
            self.assertEqual(step["over_idle_after"]["added_points"], 0)
            self.assertEqual(step["over_idle_before"]["added_points"], 0)
            self.assertIsNotNone(step["over_idle_after"]["point_seconds_per_observation"])


class CollectorAbortTests(unittest.TestCase):
    def test_a_stop_or_a_missing_figure_ends_it_before_the_slower_reads(self) -> None:
        for idle, reason in ((0.0, "idle 0"), (None, "no short-window")):
            rig = Rig()
            rig.idle = lambda value=idle: value  # type: ignore[misc]
            rig.processes = lambda seen=rig.events: seen.append("processes") or ""  # type: ignore[misc]
            junos = ModuleType("jnpr.junos")
            junos.Device = rig.device  # type: ignore[attr-defined]
            with self.subTest(idle=idle), tempfile.TemporaryDirectory() as folder, redirect_stderr(io.StringIO()), \
                    patch.dict(sys.modules, {"jnpr": ModuleType("jnpr"), "jnpr.junos": junos}), \
                    patch.object(subprocess, "run", rig.ssh):
                code = load("re_load_collector").main(
                    ["--host", "h", "--user", "u", "--key", "k", "--out", folder, "--schedule", "c:0.1:0.05"])
                last = json.loads((Path(folder) / "samples.jsonl").read_text().splitlines()[-1])
                self.assertEqual((code, last["kind"]), (3, "abort"))
                self.assertIn(reason, last["reason"])
                self.assertEqual(rig.events, [])


class StepTests(unittest.TestCase):
    def test_steps_name_only_waits_the_driver_makes(self) -> None:
        m = load("re_load_phase2")
        self.assertEqual(m.parse_steps("one, one:30,filtered:60,summary:15"),
                         [("one", 0), ("one", 30), ("filtered", 60), ("summary", 15)])
        # The server suggests at least 15 s for a list, so these would mislabel the window.
        for bad in ("one:5", "filtered:10", "two:15", "summary:45", "five", ""):
            with self.subTest(step=bad), self.assertRaises(ValueError):
                m.parse_steps(bad)

    def test_a_floor_lengthens_and_never_shortens_the_servers_suggestion(self) -> None:
        m = load("re_load_phase2")
        for suggestion, wait in ((15, 30), (69, 69)):
            op, log, stop = Mock(), Mock(), Mock()
            stop.is_set.return_value = False
            op.sessions.return_value = {"status": 200, "seconds": 1, "bytes": 1, "payload": {
                "meta": {"suggested_interval_s": suggestion}, "sessions": {"status": "ok", "rows": []}}}
            with patch.object(m.time, "monotonic", side_effect=[0, 1, 1000]):
                m.poll(op, "480:one:30", "", 900, log, stop, 30)
            self.assertEqual(log.write.call_args[0][0]["delay_s"], wait)

    def test_options_that_would_leave_no_idle_window_or_run_unasked_steps_are_refused(self) -> None:
        for extra in (["--hold", "0.4"], ["--steps", "one:5"], ["--emulate", "--steps", "two"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                Rig().run(*extra)


class DaemonFieldTests(LiveHttpBase):
    """The names section 9 of the load plan records are the ones the daemon sends."""

    def brief(self, query: str = "") -> Dict[str, Any]:
        self.clock.now += 40
        status, _, payload = self.get("/api/sessions" + query)
        reply = {"status": status, "seconds": 0.1, "bytes": 1, "retry_after": None, "payload": payload}
        brief: Dict[str, Any] = load("re_load_phase2").summarize(reply)
        return brief

    def test_every_recorded_field_is_present_on_a_real_reply(self) -> None:
        listed = self.brief()
        for name in ("read_s", "suggested_interval_s", "min_interval_s", "matching", "max_listed", "active",
                     "summary_cached", "pressure_level", "sample_id"):
            self.assertIsNotNone(listed[name], name)
        self.assertEqual((listed["table_status"], listed["max_listed"], listed["suggested_interval_s"]),
                         ("ok", 500, 15))
        count = self.brief("?rows=none")
        self.assertEqual((count["table_status"], count["summary_cached"], count["suggested_interval_s"]),
                         ("not-requested", False, 5))

    def test_an_elevated_level_refuses_a_list_that_b1_needs_and_the_record_says_so(self) -> None:
        self.app.pressure = Mock()
        self.app.pressure.tick.return_value = pressure.ELEVATED
        with patch.object(pressure, "P12_ELEVATED_CAP", 1):
            brief = self.brief()
        self.assertEqual((brief["table_status"], brief["table_reason"], brief["max_listed"], brief["pressure_level"]),
                         ("refused", "over-limit", 1, "elevated"))


if __name__ == "__main__":
    unittest.main()
