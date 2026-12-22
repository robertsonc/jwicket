"""What the Sessions CPU figures charge, measured with the real clocks (#167, Spec 004 section 5.9).

A stage here burns a stated amount of its own thread's CPU, so a busy machine makes a test slower but
does not change what must be charged. The bounds leave at least a factor of two either way."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Optional
from unittest.mock import patch

from jwicket import live
from jwicket.web.http import COOKIE_PLAIN, Response

from test_live import SUMMARY_OK, LiveHttpBase, SessionsDevice, xml
from test_re_load_phase2 import load

SRC = Path(__file__).resolve().parent.parent / "src"
WAIT_S = 4.0  # below the list slot's five seconds


def burn(ms: float) -> None:
    """Spend ``ms`` of the calling thread's CPU."""
    end = time.thread_time_ns() + int(ms * 1_000_000)
    while time.thread_time_ns() < end:
        pass


class StagedDevice(SessionsDevice):
    """Runs one callable inside the summary RPC and one inside the list RPC."""

    def __init__(self, summary: Optional[Callable[[], None]] = None,
                 listing: Optional[Callable[[], None]] = None) -> None:
        super().__init__(xml(SUMMARY_OK.format(n=1)))
        self.stages = {True: summary, False: listing}

    def rpc(self, name: str, **params: Any) -> Any:
        stage = self.stages[bool(params.get("summary"))]
        if stage is not None:
            stage()
        return super().rpc(name, **params)


@unittest.skipUnless(hasattr(time, "thread_time_ns"), "this Python has no thread CPU clock")
class CpuScopeTests(LiveHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.app.mono_clock = time.monotonic

    def session_for(self, device: Any, user: str = "op") -> str:
        token, _ = self.app.sessions.create(user=user, backend="fixture", device=device, source="127.0.0.1")
        return f"{COOKIE_PLAIN}={token}"

    def test_a_slow_stage_costs_time_and_a_heavy_stage_costs_cpu(self) -> None:
        parse, encode = live.sessmod.parse_sessions, Response.json

        def heavy_parse(*args: Any) -> Any:
            burn(80)
            return parse(*args)

        def heavy_encode(*args: Any) -> Response:
            burn(60)
            return encode(*args)

        cookie = self.session_for(StagedDevice(listing=lambda: time.sleep(0.2)))
        with patch.object(live.sessmod, "parse_sessions", heavy_parse), \
                patch.object(Response, "json", heavy_encode):
            status, headers, data = self.get("/api/sessions", cookie)
        self.assertEqual((status, data["sessions"]["status"]), (200, "ok"))
        wall, cpu = data["meta"]["timing_ms"], data["meta"]["thread_cpu_ms"]
        self.assertGreaterEqual(wall["list_rpc"], 190)
        self.assertLess(cpu["list_rpc"], 50)
        self.assertGreaterEqual(cpu["normalize"], 80)
        self.assertGreaterEqual(cpu["read_total"], 80)
        self.assertLess(cpu["read_total"], 160)  # the 190 ms of waiting is not in it
        driver = load("re_load_phase2")
        self.assertGreaterEqual(driver._encode_ms(headers["server-timing"], cpu=True), 60)

    def test_one_readers_cpu_is_not_charged_to_a_reader_waiting_for_the_slot(self) -> None:
        listing, waiting = threading.Event(), threading.Event()
        slot = live.list_slot

        def heavy() -> None:
            listing.set()
            waiting.wait(WAIT_S)
            burn(200)

        @contextmanager
        def noted_slot(app: Any) -> Iterator[None]:
            if listing.is_set():
                waiting.set()  # the second reader; its wait is already being timed
            with slot(app):
                yield

        first = self.session_for(StagedDevice(listing=heavy), "first")
        second = self.session_for(StagedDevice(), "second")
        with patch.object(live, "list_slot", noted_slot), ThreadPoolExecutor(max_workers=1) as pool:
            busy = pool.submit(self.get, "/api/sessions", first)
            self.assertTrue(listing.wait(WAIT_S))
            status, _, waited = self.get("/api/sessions", second)
            other, _, worked = busy.result()
        self.assertEqual((status, other), (200, 200))
        self.assertTrue(waiting.is_set())
        self.assertGreaterEqual(worked["meta"]["thread_cpu_ms"]["list_rpc"], 200)
        self.assertGreaterEqual(waited["meta"]["timing_ms"]["list_wait"], 200)
        self.assertLess(waited["meta"]["thread_cpu_ms"]["list_wait"], 100)
        self.assertLess(waited["meta"]["thread_cpu_ms"]["read_total"], 100)

    def test_overlapping_calls_charge_each_reader_only_its_own_work(self) -> None:
        both = threading.Barrier(2, timeout=WAIT_S)

        def stage(work: Callable[[], None]) -> Callable[[], None]:
            def run() -> None:
                both.wait()  # both summary calls are open before either works
                work()
                both.wait()
            return run

        heavy = self.session_for(StagedDevice(stage(lambda: burn(200))), "heavy")
        idle = self.session_for(StagedDevice(stage(lambda: None)), "idle")
        with ThreadPoolExecutor(max_workers=2) as pool:
            (_, _, a), (_, _, b) = pool.map(lambda c: self.get("/api/sessions", c), (heavy, idle))
        self.assertGreaterEqual(a["meta"]["thread_cpu_ms"]["summary_rpc"], 200)
        self.assertGreaterEqual(b["meta"]["timing_ms"]["summary_rpc"], 200)
        self.assertLess(b["meta"]["thread_cpu_ms"]["summary_rpc"], 100)

    def test_a_transport_threads_cpu_is_unattributed_not_zero(self) -> None:
        # PyEZ's NETCONF session receives replies on its own thread while the handler waits.
        def transport() -> None:
            worker = threading.Thread(target=burn, args=(200,))
            worker.start()
            worker.join()

        cookie = self.session_for(StagedDevice(listing=transport))
        before = time.process_time()
        status, _, data = self.get("/api/sessions", cookie)
        self.assertGreaterEqual((time.process_time() - before) * 1000, 190)  # the process did the work
        self.assertLess(data["meta"]["thread_cpu_ms"]["list_rpc"], 100)
        brief = load("re_load_phase2").summarize(
            {"status": status, "seconds": 1.0, "bytes": 1, "retry_after": None, "payload": data})
        self.assertGreater(brief["unattributed_ms"]["list_rpc"], 100)
        self.assertEqual(set(brief["unattributed_ms"]), set(data["meta"]["timing_ms"]))


class ClockAvailabilityTests(LiveHttpBase):
    def test_a_python_with_only_a_process_clock_reports_no_cpu(self) -> None:
        # The choice is made at import, so ask a fresh interpreter.
        code = ("import time\nif hasattr(time, 'thread_time_ns'): del time.thread_time_ns\n"
                "assert time.process_time_ns() >= 0\n"
                "from jwicket import live\nprint(live._THREAD_CLOCK, live._thread_ns())")
        done = subprocess.run([sys.executable, "-c", code], cwd=str(SRC),  # noqa: S603 - our interpreter, fixed code
                              stdout=subprocess.PIPE, timeout=60, check=True)
        self.assertEqual(done.stdout.decode().split(), ["None", "None"])

    def test_a_stage_without_a_cpu_reading_is_not_reported_as_unattributed(self) -> None:
        summarize = load("re_load_phase2").summarize
        for cpu, expected in (
            ({}, {}),  # no clock: the stages were timed, their CPU is unknown
            ({"list_rpc": 0, "list_wait": 0.02}, {"list_rpc": 501, "list_wait": 0}),
        ):
            meta = {"timing_ms": {"list_wait": 0.01, "list_rpc": 501, "normalize": 4}, "thread_cpu_ms": cpu}
            brief = summarize({"status": 200, "seconds": 1, "bytes": 1, "retry_after": None, "payload": {"meta": meta}})
            self.assertEqual(brief["unattributed_ms"], expected)

    def test_the_number_of_clock_reads_does_not_grow_with_the_table(self) -> None:
        reads = 0

        def clock() -> int:
            nonlocal reads
            reads += 1
            return reads

        seen = []
        for rows in (1, 300):
            flows = "".join(f"<flow-session><session-identifier>{i + 1}</session-identifier></flow-session>"
                            for i in range(rows))
            listing = xml(f"<flow-session-information>{flows}<displayed-session-count>{rows}"
                          "</displayed-session-count></flow-session-information>")
            token, _ = self.app.sessions.create(
                user=f"op{rows}", backend="fixture", source="127.0.0.1",
                device=SessionsDevice(xml(SUMMARY_OK.format(n=rows)), listing))
            reads = 0
            with patch.object(live, "_THREAD_CLOCK", clock):
                _, _, data = self.get("/api/sessions", f"{COOKIE_PLAIN}={token}")
            self.assertEqual(data["sessions"]["returned"], rows)
            seen.append(reads)
        # A start and an end for summary, slot wait, list, normalize, total and encoding.
        self.assertEqual(seen, [12, 12])


if __name__ == "__main__":
    unittest.main()
