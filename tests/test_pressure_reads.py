"""Log, health, Overview and sharing rules under routing-engine pressure (Spec 004 section 5.8.3).

HTTP against a fake device and a fake clock: which reads each level refuses or slows, how many RPCs
that costs, and what a reply says. Session-list admission itself is in test_pressure_admission.py.
"""

from __future__ import annotations

import unittest
from contextlib import contextmanager
from typing import Any, Iterator, List, Optional
from unittest.mock import patch

from jwicket import live, pressure
from jwicket.devserver import scripted_sampler
from jwicket.junos.errors import RpcDenied, RpcFailed, SessionLost
from jwicket.web.http import COOKIE_PLAIN

from helpers import FakeDevice
from test_live import SUMMARY_OK, LiveHttpBase, SessionsDevice, xml

SOURCES = "/api/logs/sources"
FILE = "/api/logs?source=file:messages"
REPORT = "/api/logs?source=report&type=session-close"
BUFFER = "/api/logs?source=buffer"
GAUGE = "/api/sessions?rows=none"
LIST = "/api/sessions?scope=root"
OVERVIEW = LIST + "&view=overview"
LEVELS = (pressure.NORMAL, pressure.ELEVATED, pressure.HIGH, pressure.UNKNOWN)
BUSY = {pressure.NORMAL: 20.0, pressure.ELEVATED: 75.0, pressure.HIGH: 90.0}
FIGURES = ("re_busy", "re_busy_sustained", "sampled_at")

CONFIG = """<configuration><system><syslog><file><name>messages</name><contents><name>any</name><any/></contents>
</file></syslog></system><security><log><mode>event</mode><report/></log></security></configuration>"""
RE_REPLY = """<route-engine-information><route-engine><cpu-idle>8</cpu-idle><cpu-idle1>9</cpu-idle1>
</route-engine></route-engine-information>"""


def log_device() -> FakeDevice:
    return FakeDevice("op", {
        "get-configuration": xml(CONFIG),
        "get-software-information": xml("<software-information><product-model>srx345</product-model>"
                                        "<junos-version>25.2R1</junos-version></software-information>"),
        "get-log": xml("<file-content>Nov 29 05:40:58 fw sshd[1]: hello</file-content>"),
        "get-sec-log-report-detail-session-close": xml("<sec-log-report>line</sec-log-report>"),
        "get-security-log-information": xml("<security-logs/>"),
        "get-flow-session-information": xml(SUMMARY_OK.format(n=1)),
        "get-route-engine-information": xml(RE_REPLY),
        "get-performance-summary-information": RpcDenied("permission denied"),
    })


class PressureHttpBase(LiveHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.device: Any = log_device()
        self.cookie = self.session_for(self.device)

    def session_for(self, device: Any, user: str = "op") -> str:
        token, self.web = self.app.sessions.create(
            user=user, backend="fixture", device=device, source="127.0.0.1")
        return f"{COOKIE_PLAIN}={token}"

    def at(self, level: str) -> None:
        """Put the daemon at ``level`` with a fresh sample."""
        source = None if level == pressure.UNKNOWN else "cp_time"
        state = pressure.Pressure(source, self.clock(), self.app.wall_clock())
        if source is not None:
            state.observe(pressure.Sample(True, BUSY[level], BUSY[level], 0.01), self.clock(), self.app.wall_clock())
        self.assertEqual(state.level, level)
        self.app.pressure = state

    def sent(self) -> List[str]:
        """The RPCs since the last call."""
        names = [name for name, _ in self.device.calls]
        self.device.calls.clear()
        return names

    def expect_paused(self, path: str, level: str = pressure.HIGH, cookie: Optional[str] = None) -> str:
        """``path`` gets the pressure 429 and costs no RPC. Returns its text."""
        self.sent()
        status, headers, body = self.get(path, cookie)
        self.assertEqual((status, body.get("reason"), body.get("retry_after_s")), (429, "pressure", 30), body)
        self.assertEqual(headers["retry-after"], "30")
        self.assertEqual(body["pressure"], {"level": level})
        self.assertEqual(self.sent(), [])
        return str(body["error"])


class LogPressureTests(PressureHttpBase):
    def test_high_refuses_a_whole_file_without_any_rpc(self) -> None:
        self.at(pressure.HIGH)
        self.assertIn("not reading log files", self.expect_paused(FILE))
        # With the sources known the answer is the same: a cursor cannot make get-log send less.
        self.at(pressure.NORMAL)
        self.assertEqual(self.get(SOURCES)[0], 200)
        self.at(pressure.HIGH)
        self.expect_paused(FILE + "&lines=1&contains=RT_FLOW")
        self.assertEqual(self.get(FILE + "&lines=x")[0], 400)

    def test_high_while_a_file_read_waits_for_its_turn_prevents_it(self) -> None:
        self.at(pressure.NORMAL)
        self.assertEqual(self.get(SOURCES)[0], 200)
        self.sent()
        turn = live.device_turn

        @contextmanager
        def busy_turn(sess: Any) -> Iterator[None]:
            with turn(sess):
                self.at(pressure.HIGH)
                yield

        with patch.object(live, "device_turn", busy_turn):
            self.expect_paused(FILE)

    def test_floors_and_suggestions_per_level(self) -> None:
        for path, level, floor, suggested in (
            (FILE, pressure.NORMAL, 1.5, 5), (FILE, pressure.ELEVATED, 10, 15), (FILE, pressure.UNKNOWN, 10, 15),
            (REPORT, pressure.NORMAL, 1.5, 5), (REPORT, pressure.ELEVATED, 5, 5), (REPORT, pressure.UNKNOWN, 5, 5),
            (REPORT, pressure.HIGH, 15, 15), (BUFFER, pressure.HIGH, 15, 15),
        ):
            with self.subTest(path=path, level=level):
                self.clock.now += 100
                self.at(level)
                status, _, data = self.get(path)
                self.assertEqual((status, data["log"]["status"]), (200, "ok"), data)
                meta = data["meta"]
                self.assertEqual((meta["min_interval_s"], meta["suggested_interval_s"]), (floor, suggested))
                self.clock.now += floor - 0.1
                refused = self.get(path)
                if floor > 1.5:  # past the 1.5 s reuse window, inside the raised floor
                    self.assertEqual((refused[0], refused[2]["reason"], refused[2]["interval_s"],
                                      refused[2]["pressure_level"]), (429, "rate", floor, level))
                self.clock.now += 0.2
                self.assertEqual(self.get(path)[0], 200)

    def test_sources_cache_lengthens_and_at_high_only_the_cache_answers(self) -> None:
        self.at(pressure.HIGH)
        self.assertIn("log configuration", self.expect_paused(SOURCES))
        self.at(pressure.NORMAL)
        self.assertEqual(self.get(SOURCES)[0], 200)
        self.assertIn("get-configuration", self.sent())
        for level, age, read in (
            (pressure.ELEVATED, 299, False), (pressure.UNKNOWN, 299, False), (pressure.HIGH, 3600, False),
            (pressure.NORMAL, 61, True), (pressure.ELEVATED, 301, True),
        ):
            with self.subTest(level=level, age=age):
                self.web.cache["log-sources"] = (self.clock() - age, self.web.cache["log-sources"][1])
                self.at(level)
                status, _, data = self.get(SOURCES)
                self.assertEqual((status, data["sources"]["status"]), (200, "ok"))
                self.assertRegex(data["sources"]["read_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
                self.assertEqual("get-configuration" in self.sent(), read)

    def test_a_denied_sources_answer_is_kept_as_long_as_a_good_one(self) -> None:
        self.device.replies["get-configuration"] = RpcDenied("permission denied")
        self.at(pressure.NORMAL)
        self.assertEqual(self.get(SOURCES)[2]["sources"]["status"], "denied")
        self.sent()
        self.clock.now += 800
        self.at(pressure.HIGH)
        self.assertEqual(self.get(SOURCES)[2]["sources"]["status"], "denied")
        self.assertEqual(self.sent(), [])
        # A failure that may pass is not an answer to keep: past 10 s there is nothing to serve.
        other = log_device()
        other.replies["get-configuration"] = RpcFailed("boom")
        cookie = self.session_for(other, "op2")
        self.at(pressure.NORMAL)
        self.assertEqual(self.get(SOURCES, cookie)[2]["sources"]["status"], "failed")
        self.clock.now += 11
        self.at(pressure.HIGH)
        self.expect_paused(SOURCES, cookie=cookie)


class NeverRefusedTests(PressureHttpBase):
    """AC-004-40: these reads get no pressure 429 at any level, with nothing cached."""

    def test_health_gauge_and_bounded_logs_are_answered_at_every_level(self) -> None:
        for level in LEVELS:
            for path, rpc in (
                ("/api/health", "get-route-engine-information"), (GAUGE, "get-flow-session-information"),
                (REPORT, "get-sec-log-report-detail-session-close"), (BUFFER, "get-security-log-information"),
            ):
                with self.subTest(level=level, path=path):
                    for kept in (self.web.cache, self.web.last_read, self.web.reuse):
                        kept.clear()
                    self.sent()
                    self.at(level)
                    status, _, data = self.get(path)
                    self.assertEqual(status, 200, data)
                    self.assertEqual(data["meta"]["pressure"]["level"], level)
                    sent = self.sent()
                    self.assertIn(rpc, sent)
                    # At high the bounded log read goes out without the configuration read.
                    self.assertEqual("get-configuration" in sent, "/logs" in path and level != pressure.HIGH)
                    # Inside its floor each is told "rate" or reused, never "pressure".
                    status, _, again = self.get(path)
                    self.assertIn((status, again.get("reason")), ((200, None), (429, "rate")))

    def test_health_keeps_its_floor(self) -> None:
        self.at(pressure.HIGH)
        meta = self.get("/api/health")[2]["meta"]
        self.assertEqual((meta["min_interval_s"], meta["suggested_interval_s"]), (5, 10))
        self.clock.now += 5
        self.assertEqual(self.get("/api/health")[0], 200)


class OverviewListTests(PressureHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.device = SessionsDevice(xml(SUMMARY_OK.format(n=1)))
        self.cookie = self.session_for(self.device)

    def test_paused_above_normal_without_an_rpc_while_sessions_still_lists(self) -> None:
        for level, words in ((pressure.ELEVATED, "is busy"), (pressure.HIGH, "very busy"),
                             (pressure.UNKNOWN, "load is unavailable")):
            self.at(level)
            text = self.expect_paused(OVERVIEW, level)
            self.assertIn(words, text)
            self.assertIn("Overview", text)
        self.assertEqual(self.get(LIST)[0], 200)  # unknown caps the Sessions list but does not refuse it

    def test_at_normal_it_is_the_same_read_as_the_sessions_list(self) -> None:
        self.at(pressure.NORMAL)
        self.assertEqual(self.get(OVERVIEW)[2]["sessions"]["status"], "ok")
        self.assertTrue(self.get(LIST)[2]["meta"]["reused"])
        self.assertEqual(self.get(LIST + "&view=sessions")[0], 400)

    def test_a_level_that_rises_while_it_waits_prevents_the_list(self) -> None:
        @contextmanager
        def busy_slot(app: Any) -> Iterator[None]:
            self.at(pressure.ELEVATED)
            yield

        self.at(pressure.NORMAL)
        with patch.object(live, "list_slot", busy_slot):
            status, _, data = self.get(OVERVIEW)
        self.assertEqual((status, data["reason"], data["pressure"]), (429, "pressure", {"level": "elevated"}))
        self.assertEqual([kw for _, kw in self.device.calls], [{"summary": True}])


class PressureSharingTests(PressureHttpBase):
    """Spec 004 open question 15 (owner-decided 2026-12-24, conservative) and AC-004-34:
    only the coarse level crosses login classes; reasons, since, source and CPU figures stay
    scoped to a web session whose own /api/health read returned routing-engine CPU within P11."""

    def test_only_the_coarse_level_crosses_login_classes(self) -> None:
        denied = log_device()
        denied.replies["get-route-engine-information"] = RpcDenied("permission denied")
        other = self.session_for(denied, "ops-limited")
        for level in LEVELS:
            self.clock.now += 100
            self.at(level)
            # Before its own /api/health read, even an authorized session gets only the coarse level.
            _, _, before_health = self.get(GAUGE, self.cookie)
            self.assertEqual(before_health["meta"]["pressure"], {"level": level})
            # Authorized session reads /api/health, proving RE CPU access within P11.
            self.clock.now += 5
            status, _, health_data = self.get("/api/health", self.cookie)
            self.assertEqual((status, health_data["route_engine"]["status"]), (200, "ok"))
            for path in ("/api/health", GAUGE, LIST, OVERVIEW, SOURCES, FILE, REPORT, BUFFER):
                self.clock.now += 5
                with self.subTest(level=level, path=path, limited=False):
                    st, _, data = self.get(path, self.cookie)
                    info = data["meta"]["pressure"] if "meta" in data else data["pressure"]
                    self.assertEqual(info["level"], level)
                    self.assertIn("since", info)
                    self.assertIn("reasons", info)
                    self.assertIn("source", info)
                    if st == 429:
                        for name in FIGURES:
                            self.assertNotIn(name, info)
                    elif level != pressure.UNKNOWN:
                        self.assertIn("sampled_at", info)
                        self.assertIn("re_busy", info)
                        self.assertIn("re_busy_sustained", info)
                with self.subTest(level=level, path=path, limited=True):
                    _, _, data = self.get(path, other)
                    shared = data["meta"]["pressure"] if "meta" in data else data["pressure"]
                    self.assertEqual(shared, {"level": level})
                    for key in ("since", "reasons", "source", *FIGURES):
                        self.assertNotIn(key, shared)

    def test_authorized_session_reverts_to_coarse_level_after_p11_or_denial(self) -> None:
        self.at(pressure.HIGH)
        self.assertEqual(self.get("/api/health", self.cookie)[0], 200)
        # Within P11: 429 carries detail (reasons/since/source) but never CPU figures.
        self.clock.now += 5
        st, _, refused = self.get(LIST, self.cookie)
        self.assertEqual((st, refused["reason"]), (429, "pressure"))
        self.assertEqual(set(refused["pressure"]), {"level", "since", "reasons", "source"})
        # Past P11 without a fresh /api/health read: reverts to coarse level only.
        self.clock.now += pressure.P11_STALE_S + 1
        self.at(pressure.HIGH)
        st, _, stale_refused = self.get(LIST, self.cookie)
        self.assertEqual((st, stale_refused["pressure"]), (429, {"level": pressure.HIGH}))
        # Re-authorize, then revoke RE health RPC: denied /api/health immediately clears detail.
        self.assertEqual(self.get("/api/health", self.cookie)[0], 200)
        self.clock.now += 5
        self.device.replies["get-route-engine-information"] = RpcDenied("permission denied")
        st, _, denied_health = self.get("/api/health", self.cookie)
        self.assertEqual((st, denied_health["route_engine"]["status"]), (200, "denied"))
        self.assertEqual(denied_health["meta"]["pressure"], {"level": pressure.HIGH})
        self.clock.now += 5
        st, _, after_denied = self.get(LIST, self.cookie)
        self.assertEqual((st, after_denied["pressure"]), (429, {"level": pressure.HIGH}))

    def test_a_lost_device_session_still_ends_the_web_session(self) -> None:
        self.at(pressure.HIGH)
        self.device.replies["get-security-log-information"] = SessionLost("closed")
        self.assertEqual(self.get(BUFFER)[0], 401)


class ScriptedSamplerTests(unittest.TestCase):
    """The development server's ``--re-busy``, for AC-004-36's browser check."""

    def test_one_figure_per_sample_and_the_last_repeats(self) -> None:
        sampler = scripted_sampler("20,75,90")
        levels = []
        for _ in range(4):
            sampler.step()
            levels.append(sampler.pressure.level)
        self.assertEqual(levels, ["normal", "elevated", "high", "high"])
        self.assertEqual(scripted_sampler("unknown").pressure.level, "unknown")
        for bad in ("", "x", "101", "-1", "nan", "20,,90"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scripted_sampler(bad)
