"""Spec 004 session list diagnostics on a fixture HTTP server and a controlled monotonic clock."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator
from unittest.mock import patch

from jwicket import live
from jwicket.junos.errors import RpcDenied, RpcTimeout
from jwicket.web.http import COOKIE_PLAIN, Response

from test_live import SUMMARY_OK, LiveHttpBase, SessionsDevice, xml


class SessionTimingTests(LiveHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.device = SessionsDevice(xml(SUMMARY_OK.format(n=1)))
        rpc = self.device.rpc

        def timed_rpc(name: str, **params: Any) -> Any:
            if params.get("summary"):
                self.clock.now += 0.00125 if len(params) > 1 else 0.0025
            else:
                self.clock.now += 0.125
            return rpc(name, **params)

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
        self.assertEqual(len(self.device.calls), 3)

        self.clock.now += 5
        _, _, second = self.get(path)
        self.assertTrue(second["summary"]["cached"])
        self.assertNotIn("gauge_rpc", second["meta"]["timing_ms"])
        self.assertEqual(len(self.device.calls), 5)

    def test_each_delivery_encodes_once_and_preserves_the_sample_until_a_new_read(self) -> None:
        self.app.wall_clock = lambda: 1_795_503_600.0
        encode = Response.json
        delays = iter([0.00125, 0.000375])

        def delayed_encode(*args: Any) -> Response:
            self.clock.now += next(delays)
            return encode(*args)

        with patch.object(Response, "json", delayed_encode):
            _, headers, first = self.get("/api/sessions")
            _, again, cached = self.get("/api/sessions")
        self.assertEqual(headers["server-timing"], "encode;dur=1.250")
        self.assertEqual(again["server-timing"], "encode;dur=0.375")
        self.assertRegex(first["meta"]["sample_id"], r"^[0-9a-f]{32}$")
        self.assertEqual(first["meta"]["timing_ms"], {
            "summary_rpc": 2.5, "list_wait": 0, "list_rpc": 125, "normalize": 0, "read_total": 127.5,
        })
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
        self.assertEqual(data["meta"]["timing_ms"], {"summary_rpc": 2.5, "read_total": 2.5})
        self.assertEqual(len(self.device.calls), 1)

        self.clock.now += 5
        self.device.summary = RpcDenied("summary denied")
        _, _, denied = self.get("/api/sessions")
        self.assertEqual(denied["sessions"]["status"], "denied")
        self.assertEqual(denied["meta"]["timing_ms"], {"summary_rpc": 2.5, "read_total": 2.5})
        self.assertEqual(len(self.device.calls), 2)

        self.clock.now += 5
        self.device.summary = xml(SUMMARY_OK.format(n=1))
        self.device.listing = RpcTimeout("list timeout")
        _, _, failed = self.get("/api/sessions")
        self.assertEqual(failed["sessions"]["status"], "failed")
        self.assertEqual(failed["meta"]["timing_ms"], {
            "summary_rpc": 2.5, "list_wait": 0, "list_rpc": 125, "read_total": 127.5,
        })
        self.assertEqual(len(self.device.calls), 4)

    def test_no_list_diagnostics_on_gauge_or_bad_query(self) -> None:
        status, headers, data = self.get("/api/sessions?rows=none")
        self.assertEqual(status, 200)
        self.assertNotIn("timing_ms", data["meta"])
        self.assertNotIn("sample_id", data["meta"])
        self.assertNotIn("server-timing", headers)
        status, headers, _ = self.get("/api/sessions?limit=bad")
        self.assertEqual(status, 400)
        self.assertNotIn("server-timing", headers)
        self.assertEqual(len(self.device.calls), 1)
