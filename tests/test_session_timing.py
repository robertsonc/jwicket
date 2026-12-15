"""Spec 004 session list diagnostics on a fixture HTTP server and a controlled monotonic clock."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator
from unittest.mock import Mock, patch

from jwicket import live
from jwicket.junos.errors import RpcDenied, RpcTimeout
from jwicket.web.http import COOKIE_PLAIN, Response

from test_live import SUMMARY_OK, LiveHttpBase, SessionsDevice, xml


class SessionTimingTests(LiveHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.device = SessionsDevice(xml(SUMMARY_OK.format(n=1)))
        self.cpu_ns = 0
        clock = patch.object(live, "_THREAD_CLOCK", lambda: self.cpu_ns)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture_rpc = self.device.rpc

        def timed_rpc(name: str, **params: Any) -> Any:
            if params.get("summary"):
                self.cpu_ns += 125_000 if len(params) > 1 else 250_000
                self.clock.now += 0.00125 if len(params) > 1 else 0.0025
            else:
                self.cpu_ns += 50_000
                self.clock.now += 0.125
            return self.fixture_rpc(name, **params)

        self.device.rpc = timed_rpc  # type: ignore[method-assign]
        token, _ = self.app.sessions.create(user="op", backend="fixture", device=self.device, source="127.0.0.1")
        self.cookie = f"{COOKIE_PLAIN}={token}"

    def test_filtered_read_separates_slot_rpc_and_normalization(self) -> None:
        slot, turn = live.list_slot, live.device_turn
        parse = live.sessmod.parse_sessions

        @contextmanager
        def delayed_slot(app: Any) -> Iterator[None]:
            self.clock.now += 0.0065
            with slot(app):
                yield

        @contextmanager
        def delayed_turn(sess: Any) -> Iterator[None]:
            self.clock.now += 0.010
            with turn(sess):
                yield

        def normalize(*args: Any) -> Any:
            self.cpu_ns += 4_000_000
            self.clock.now += 0.004125
            return parse(*args)

        path = "/api/sessions?dport=443"
        with patch.object(live, "list_slot", delayed_slot), patch.object(live, "device_turn", delayed_turn), \
                patch.object(live.sessmod, "parse_sessions", normalize):
            status, _, data = self.get(path)
        self.assertEqual(status, 200)
        self.assertEqual(data["sessions"]["status"], "ok")
        # The two device turns add 20 ms to total, outside the slot wait and RPCs.
        self.assertEqual(data["meta"]["timing_ms"], {
            "summary_rpc": 1.25, "gauge_rpc": 2.5, "list_wait": 6.5, "list_rpc": 125,
            "normalize": 4.125, "read_total": 159.375,
        })
        # The slot and session waits add no thread time. Most of the RPC elapsed
        # time was spent waiting, while normalization consumed 4 of its 4.125 ms.
        self.assertEqual(data["meta"]["thread_cpu_ms"], {
            "summary_rpc": 0.125, "gauge_rpc": 0.25, "list_wait": 0, "list_rpc": 0.05,
            "normalize": 4, "read_total": 4.425,
        })
        self.assertEqual(data["meta"]["rpc_attempts"], {"summary": 1, "gauge": 1, "list": 1})
        self.assertEqual(len(self.device.calls), 3)

        self.clock.now += 5
        _, _, second = self.get(path)
        self.assertTrue(second["summary"]["cached"])
        self.assertNotIn("gauge_rpc", second["meta"]["timing_ms"])
        self.assertNotIn("gauge_rpc", second["meta"]["thread_cpu_ms"])
        self.assertEqual(second["meta"]["rpc_attempts"], {"summary": 1, "gauge": 0, "list": 1})
        self.assertEqual(len(self.device.calls), 5)

    def test_filtered_window_matches_device_log_with_zero_duration_calls(self) -> None:
        # Mirror the vSRX E cadence. Count attempts from a separate fixture RPC log.
        self.device.rpc = self.fixture_rpc  # type: ignore[method-assign]
        counts = {"summary": 0, "gauge": 0, "list": 0}
        for _ in range(53):
            status, _, data = self.get("/api/sessions?dport=9001")
            self.assertEqual(status, 200)
            self.assertEqual(data["meta"]["timing_ms"]["summary_rpc"], 0)
            for name, count in data["meta"]["rpc_attempts"].items():
                counts[name] += count
            self.clock.now += 11.3
        self.assertEqual(counts, {"summary": 53, "gauge": 18, "list": 53})
        actual = {"summary": 0, "gauge": 0, "list": 0}
        for _, params in self.device.calls:
            if params.get("summary"):
                actual["summary" if "destination_port" in params else "gauge"] += 1
            else:
                actual["list"] += 1
        self.assertEqual(actual, counts)

    def test_each_delivery_encodes_once_and_preserves_the_sample_until_a_new_read(self) -> None:
        self.app.wall_clock = lambda: 1_795_503_600.0
        encode = Response.json
        delays = iter([0.00125, 0.000375])
        cpu = iter([1_000_000, 320_000])

        def delayed_encode(*args: Any) -> Response:
            self.cpu_ns += next(cpu)
            self.clock.now += next(delays)
            return encode(*args)

        with patch.object(Response, "json", delayed_encode):
            _, headers, first = self.get("/api/sessions")
            _, again, cached = self.get("/api/sessions")
        self.assertEqual(headers["server-timing"], "encode;dur=1.250, encode-thread-cpu;dur=1.000")
        self.assertEqual(again["server-timing"], "encode;dur=0.375, encode-thread-cpu;dur=0.320")
        self.assertRegex(first["meta"]["sample_id"], r"^[0-9a-f]{32}$")
        self.assertEqual(first["meta"]["timing_ms"], {
            "summary_rpc": 2.5, "list_wait": 0, "list_rpc": 125, "normalize": 0, "read_total": 127.5,
        })
        self.assertEqual(first["meta"]["thread_cpu_ms"]["read_total"], 0.3)
        self.assertEqual(first["meta"]["rpc_attempts"], {"summary": 1, "gauge": 0, "list": 1})
        self.assertEqual(cached["meta"], {**first["meta"], "reused": True})
        self.assertEqual(len(self.device.calls), 2)

        self.clock.now += 5
        _, _, fresh = self.get("/api/sessions")
        self.assertEqual(fresh["meta"]["read_at"], first["meta"]["read_at"])
        self.assertNotEqual(fresh["meta"]["sample_id"], first["meta"]["sample_id"])
        self.assertEqual(len(self.device.calls), 4)

    def test_skipped_stages_are_absent_and_attempted_failures_are_timed(self) -> None:
        self.device.summary = xml(SUMMARY_OK.format(n=live.sessmod.MAX_UNFILTERED + 1))
        _, _, data = self.get("/api/sessions")
        self.assertEqual(data["sessions"]["status"], "refused")
        self.assertEqual(data["meta"]["thread_cpu_ms"], {"summary_rpc": 0.25, "read_total": 0.25})
        self.assertEqual(data["meta"]["timing_ms"], {"summary_rpc": 2.5, "read_total": 2.5})
        self.assertEqual(data["meta"]["rpc_attempts"], {"summary": 1, "gauge": 0, "list": 0})
        self.assertEqual(len(self.device.calls), 1)

        self.clock.now += 5
        self.device.summary = RpcDenied("summary denied")
        _, _, denied = self.get("/api/sessions")
        self.assertEqual(denied["sessions"]["status"], "denied")
        self.assertEqual(denied["meta"]["rpc_attempts"], {"summary": 1, "gauge": 0, "list": 0})
        self.assertEqual(denied["meta"]["timing_ms"], {"summary_rpc": 2.5, "read_total": 2.5})
        self.assertEqual(len(self.device.calls), 2)

        self.clock.now += 5
        self.device.summary = xml(SUMMARY_OK.format(n=1))
        self.device.listing = RpcTimeout("list timeout")
        _, _, failed = self.get("/api/sessions")
        self.assertEqual(failed["sessions"]["status"], "failed")
        self.assertEqual(failed["meta"]["thread_cpu_ms"], {
            "summary_rpc": 0.25, "list_wait": 0, "list_rpc": 0.05, "read_total": 0.3,
        })
        self.assertEqual(failed["meta"]["rpc_attempts"], {"summary": 1, "gauge": 0, "list": 1})
        self.assertEqual(failed["meta"]["timing_ms"], {
            "summary_rpc": 2.5, "list_wait": 0, "list_rpc": 125, "read_total": 127.5,
        })
        self.assertEqual(len(self.device.calls), 4)

    def test_no_thread_clock_or_failed_clock_keeps_wall_times(self) -> None:
        for source in (None, Mock(side_effect=OSError("clock unavailable")), Mock(side_effect=NotImplementedError)):
            self.clock.now += 5
            with patch.object(live, "_THREAD_CLOCK", source):
                status, headers, data = self.get("/api/sessions")
            self.assertEqual(status, 200)
            self.assertEqual(data["sessions"]["status"], "ok")
            self.assertEqual(data["meta"]["timing_ms"]["read_total"], 127.5)
            self.assertEqual(data["meta"]["thread_cpu_ms"], {})
            self.assertEqual(headers["server-timing"], "encode;dur=0.000")
        self.assertEqual(len(self.device.calls), 6)

    def test_missing_end_or_regressing_clock_omits_only_that_duration(self) -> None:
        for stop in (OSError("unavailable"), 900):
            with patch.object(live, "_THREAD_CLOCK", side_effect=[1000, stop, 1200, 1200]):
                times = live._ReadTimings()
                with live._timed(self.app, times, "list_rpc"):
                    self.clock.now += 0.125
                with live._timed(self.app, times, "normalize"):
                    pass
            self.assertEqual(times.wall_ms, {"list_rpc": 125, "normalize": 0})
            self.assertEqual(times.thread_cpu_ms, {"normalize": 0})

    def test_no_list_diagnostics_on_gauge_or_bad_query(self) -> None:
        status, headers, data = self.get("/api/sessions?rows=none")
        self.assertEqual(status, 200)
        self.assertNotIn("timing_ms", data["meta"])
        self.assertNotIn("thread_cpu_ms", data["meta"])
        self.assertNotIn("rpc_attempts", data["meta"])
        self.assertNotIn("sample_id", data["meta"])
        self.assertNotIn("server-timing", headers)
        status, headers, _ = self.get("/api/sessions?limit=bad")
        self.assertEqual(status, 400)
        self.assertNotIn("server-timing", headers)
        self.assertEqual(len(self.device.calls), 1)
