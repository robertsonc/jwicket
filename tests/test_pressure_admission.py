"""Session admission under Spec 004 section 5.8. HTTP, a fake clock and no device access."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator
from unittest.mock import patch

from jwicket import app as daemon
from jwicket import live, pressure
from jwicket.junos.errors import RpcTimeout
from jwicket.settings import AuthSettings, LogSettings, ServerSettings, Settings
from jwicket.web.http import COOKIE_PLAIN

from test_live import SUMMARY_OK, LiveHttpBase, SessionsDevice, xml

LIST = "/api/sessions"
FILTERED = LIST + "?dport=9001"
SUMMARY = LIST + "?rows=none"


def matching(n: int) -> Any:
    return xml(f"<flow-session-information><displayed-session-count>{n}</displayed-session-count>"
               "</flow-session-information>")


class PressureGuardTests(LiveHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.device = SessionsDevice(xml(SUMMARY_OK.format(n=1)))
        token, _ = self.app.sessions.create(user="op", backend="fixture", device=self.device, source="127.0.0.1")
        self.cookie = f"{COOKIE_PLAIN}={token}"
        self.level = pressure.Pressure("cp_time", self.clock(), self.app.wall_clock())
        self.app.pressure = self.level

    def observe(self, busy: float) -> None:
        self.level.observe(pressure.Sample(True, busy, busy, 0.01), self.clock(), self.app.wall_clock())

    def test_high_refuses_with_429(self) -> None:
        self.observe(90)
        for path in (LIST, LIST + "?rows=list&limit=1", LIST + "?dport="):
            status, headers, body = self.get(path)
            self.assertEqual((status, body["reason"], body["retry_after_s"]), (429, "pressure", 30))
            self.assertEqual(headers["retry-after"], "30")
            self.assertEqual(body["pressure"], {"level": "high"})
        self.assertEqual(self.get(LIST + "?dport=bad")[0], 400)
        self.assertEqual(self.device.calls, [])

    def test_high_allows_a_narrow_list(self) -> None:
        self.observe(90)
        self.device.filtered_summary = matching(100)
        status, _, data = self.get(FILTERED)
        self.assertEqual((status, data["sessions"]["status"]), (200, "ok"))
        self.assertEqual(data["meta"]["max_listed"], 100)
        self.assertEqual(data["meta"]["pressure"], {"level": "high"})
        self.assertEqual([kw for _, kw in self.device.calls], [
            {"destination_port": "9001", "summary": True}, {"summary": True}, {"destination_port": "9001"},
        ])

    def test_high_rejects_large_or_unknown_counts_before_gauge(self) -> None:
        self.observe(90)
        partial = xml("<rpc-reply><multi-routing-engine-item><displayed-session-count>1</displayed-session-count>"
                      "</multi-routing-engine-item><multi-routing-engine-item/></rpc-reply>")
        for answer in (matching(101), matching(-1), xml(SUMMARY_OK.format(n=1)), partial, RpcTimeout("timeout")):
            self.clock.now += 5
            self.device.calls.clear()
            self.device.filtered_summary = answer
            status, _, data = self.get(FILTERED + "&limit=1")
            self.assertEqual((status, data["reason"]), (429, "pressure"))
            self.assertEqual([kw for _, kw in self.device.calls], [{"destination_port": "9001", "summary": True}])

    def test_high_keeps_summary_available_and_caches_gauge(self) -> None:
        self.observe(90)
        self.assertEqual(self.get(LIST)[0], 429)
        status, _, data = self.get(SUMMARY)
        self.assertEqual((status, data["meta"]["min_interval_s"]), (200, 5))
        self.clock.now += 2
        status, _, refusal = self.get(SUMMARY)
        self.assertEqual((status, refusal["reason"], refusal["interval_s"]), (429, "rate", 5))
        self.clock.now += 3
        self.assertTrue(self.get(SUMMARY)[2]["summary"]["cached"])
        self.assertEqual(len(self.device.calls), 1)
        self.clock.now += 25
        self.assertFalse(self.get(SUMMARY)[2]["summary"]["cached"])
        self.assertEqual(len(self.device.calls), 2)
        self.assertEqual(self.get("/api/health")[0], 200)

    def test_elevated_raises_floor_without_renewing_cached_reads(self) -> None:
        self.observe(75)
        self.device.summary = matching(200)
        status, _, data = self.get(LIST)
        self.assertEqual((status, data["sessions"]["status"]), (200, "ok"))
        meta = data["meta"]
        # The list is paced by its own cost at every level: elevated's 10 s is under the 15 s floor.
        self.assertEqual((meta["max_listed"], meta["min_interval_s"], meta["suggested_interval_s"]), (200, 3, 15))
        self.assertEqual(self.get(LIST)[2]["meta"]["reused"], True)
        self.clock.now += 1.5
        status, _, data = self.get(LIST)
        self.assertEqual((status, data["reason"], data["pressure_level"]), (429, "rate", "elevated"))
        self.assertEqual(len(self.device.calls), 2)
        self.clock.now += 1.5
        self.device.summary = matching(201)
        status, _, data = self.get(LIST)
        self.assertEqual((status, data["sessions"]["status"], data["sessions"]["max_listed"]), (200, "refused", 200))
        self.assertEqual(len(self.device.calls), 3)

    def test_stalled_sampler_caps_like_elevated_until_a_good_sample(self) -> None:
        self.observe(20)
        self.clock.now += 61
        self.device.summary = matching(201)
        _, _, data = self.get(LIST)
        self.assertEqual((data["meta"]["pressure"]["level"], data["sessions"]["status"]), ("unknown", "refused"))
        self.observe(20)
        self.clock.now += 5
        _, _, data = self.get(LIST)
        self.assertEqual((data["meta"]["pressure"]["level"], data["sessions"]["status"]), ("normal", "ok"))
        self.assertEqual(data["meta"]["max_listed"], 500)

    def test_high_while_waiting_for_list_slot_prevents_the_list(self) -> None:
        @contextmanager
        def busy_slot(app: Any) -> Iterator[None]:
            self.observe(90)
            yield

        with patch.object(live, "list_slot", busy_slot):
            status, _, data = self.get(LIST)
        self.assertEqual((status, data["reason"]), (429, "pressure"))
        self.assertEqual([kw for _, kw in self.device.calls], [{"summary": True}])

    def test_high_does_not_serve_payload_from_normal_cache(self) -> None:
        self.assertEqual(self.get(LIST)[0], 200)
        self.observe(90)
        self.assertEqual(self.get(LIST)[2]["reason"], "pressure")
        self.assertEqual(len(self.device.calls), 2)


class PressureLifecycleTests(LiveHttpBase):
    def test_daemon_starts_one_local_sampler_and_audits_only_changes(self) -> None:
        settings = Settings(ServerSettings(), AuthSettings(), LogSettings())
        probe = pressure.LoadavgSource(lambda: 90.0)
        sampler = pressure.Sampler(probe, self.clock, self.app.wall_clock)
        self.app.fixture = False

        def serve_forever(poll_interval: float) -> None:
            self.assertIs(self.app.pressure, sampler.pressure)
            sampler.step()
            sampler.step()
            self.assertEqual(self.get(LIST)[2]["reason"], "pressure")

        with patch.object(daemon, "JWicketServer") as listener, patch.object(daemon.signal, "signal"), \
                patch.object(pressure, "choose_source", return_value=probe) as choose, \
                patch.object(pressure, "Sampler", return_value=sampler) as factory, \
                patch.object(sampler, "start") as start, patch.object(sampler, "stop") as stop, \
                patch.object(self.app.audit, "record") as audit:
            listener.return_value.serve_forever.side_effect = serve_forever
            self.assertEqual(daemon.serve(settings, self.app), 0)
        choose.assert_called_once_with()
        factory.assert_called_once_with(probe, self.clock, self.app.wall_clock)
        start.assert_called_once_with()
        stop.assert_called_once_with()
        records = [args for args in audit.call_args_list if args[0][0] == "read_pressure"]
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0][1]["from"], records[0][1]["to"]), ("normal", "high"))
