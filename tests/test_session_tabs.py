"""Spec 004 section 5.5 and Spec 009 section 6.3 (#170): several tabs of one login polling the session list.

The requests run through the real router and handlers. Time is virtual: a device read, a wait to join
a read and a wait for a lock take no real time, and every run is deterministic. ``Tab`` waits between
polls as the Sessions view does (``sessions.js`` ``poll``, checked by ``tests/js/sessions-join.test.mjs``).
Read times are 9.23 s (the SRX4100's median on 15 December) and 23 s (the vSRX's); nothing here is a
device result.
"""

from __future__ import annotations

import http.client
import json
import socket
import struct
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Callable, ClassVar, Dict, List, Optional, Tuple
from unittest.mock import patch

from jwicket import api
from jwicket.api import App, build_router
from jwicket.auth.sessions import PendingRead, SessionStore, WebSession
from jwicket.auth.throttle import LoginThrottle
from jwicket.junos.errors import RpcTimeout, SessionLost
from jwicket.logs import AuditTrail
from jwicket.web.http import COOKIE_PLAIN, Request

from test_live import SUMMARY_OK, LiveHttpBase, SessionsDevice, xml

WALL = 1_795_503_600.0
SRX4100_S = 9.23
VSRX_S = 23.0


class Actor:
    """One thread of the simulation, and what it is blocked on."""

    def __init__(self, thread: threading.Thread, wake_at: float) -> None:
        self.thread = thread
        self.wake_at = wake_at
        self.ready: Optional[Callable[[], bool]] = None
        self.go = threading.Event()


class VirtualTime:
    """Runs one thread at a time and moves the clock only when every thread is blocked."""

    def __init__(self) -> None:
        self.now = 0.0
        self._blocked: List[Actor] = []
        self._paused = threading.Event()
        self._local = threading.local()
        self._errors: List[BaseException] = []

    def __call__(self) -> float:
        return self.now

    def spawn(self, at: float, work: Callable[[], None]) -> None:
        def body() -> None:
            self._local.actor = actor
            actor.go.wait()
            try:
                work()
            except BaseException as exc:  # noqa: BLE001 - run() raises it in the test's thread
                self._errors.append(exc)
            finally:
                self._paused.set()

        actor = Actor(threading.Thread(target=body, daemon=True), at)
        self._blocked.append(actor)
        actor.thread.start()

    def block(self, seconds: float, ready: Optional[Callable[[], bool]] = None) -> None:
        """Called by a running thread: wait ``seconds``, or less once ``ready`` holds."""
        actor = self._local.actor
        actor.wake_at, actor.ready = self.now + seconds, ready
        actor.go.clear()
        self._blocked.append(actor)
        self._paused.set()
        actor.go.wait()

    def run(self) -> None:
        while self._blocked:
            woken = next((a for a in self._blocked if a.ready is not None and a.ready()), None)
            actor = woken or min(self._blocked, key=lambda a: a.wake_at)
            if woken is None:
                self.now = max(self.now, actor.wake_at)
            self._blocked.remove(actor)
            self._paused.clear()
            actor.go.set()
            if not self._paused.wait(20):
                raise AssertionError("a simulated request blocked on something other than virtual time")
            if self._errors:
                raise self._errors[0]


class VirtualEvent:
    def __init__(self, time: VirtualTime) -> None:
        self._time = time
        self._set = False

    def set(self) -> None:
        self._set = True

    def is_set(self) -> bool:
        return self._set

    def wait(self, timeout: float) -> bool:
        if not self._set:
            self._time.block(timeout, self.is_set)
        return self._set


class VirtualLock:
    def __init__(self, time: VirtualTime) -> None:
        self._time = time
        self._held = False

    def acquire(self, timeout: float) -> bool:
        if self._held:
            self._time.block(timeout, lambda: not self._held)
        if self._held:
            return False
        self._held = True
        return True

    def release(self) -> None:
        self._held = False

    def locked(self) -> bool:
        return self._held


class TimedDevice(SessionsDevice):
    """A list takes ``list_s`` of virtual time. ``errors`` maps a list's number, from 1, to its failure."""

    def __init__(self, time: VirtualTime, list_s: float, errors: Optional[Dict[int, BaseException]] = None) -> None:
        super().__init__(xml(SUMMARY_OK.format(n=1)))
        self.time = time
        self.list_s = list_s
        self.errors = errors or {}
        self.lists: List[Tuple[float, float]] = []  # (start, end)

    def rpc(self, name: str, **params: Any) -> Any:
        if not params.get("summary"):
            started = self.time.now
            self.lists.append((started, started + self.list_s))
            error = self.errors.get(len(self.lists))
            self.time.block(self.list_s)
            if error is not None:
                raise error
        return super().rpc(name, **params)


class Tab:
    """One Sessions tab: poll, then wait the last list reply's pace, or a longer Retry-After, after the reply."""

    def __init__(self, lab: TabsTests, cookie: str, start: float, query: Optional[Dict[str, str]] = None, *,
                 polls: int = 1000, until: float = 600.0, background: bool = False) -> None:
        self.lab = lab
        self.query = query or {}
        self.polls = polls
        self.until = until
        self.start = start
        self.headers = {"Cookie": cookie, "X-CSRF-Token": lab.csrf(cookie)}
        if background:
            self.headers["X-JWicket-Background"] = "1"
        self.replies: List[Tuple[float, float, int, Any]] = []  # (sent, received, status, body)
        lab.time.spawn(start, self.poll)

    def poll(self) -> None:
        time = self.lab.time
        pace = 15.0
        for _ in range(self.polls):
            sent = time.now
            try:
                reply = self.lab.router.dispatch(
                    Request("GET", "/api/sessions", self.query, self.headers, client="127.0.0.1", tls=False)
                )
                status, body = reply.status, json.loads(reply.body)
            except ZeroDivisionError:  # a handler's fault: the server answers 500, and the view tries again
                status, body = 500, {}
            self.replies.append((sent, time.now, status, body))
            if status == 200:
                pace = max(body["meta"]["suggested_interval_s"], body["meta"]["min_interval_s"])
            elif status not in (429, 500):
                return
            wait = max(pace, body.get("retry_after_s", 0))
            if time.now + wait >= self.until:
                return
            time.block(wait)

    def of(self, status: int) -> List[Tuple[float, float, int, Any]]:
        return [r for r in self.replies if r[2] == status]

    def statuses(self) -> List[int]:
        return [r[2] for r in self.replies]


class TabsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.start()
        # The read a tab waits for ends in virtual time too.
        patcher = patch.object(
            api, "PendingRead", lambda started_at: PendingRead(started_at, VirtualEvent(self.time))  # type: ignore
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self) -> None:
        self.time = VirtualTime()
        self.app = App(
            backend=None,  # type: ignore[arg-type]
            sessions=SessionStore(idle_s=900, absolute_s=28800, max_sessions=4, clock=self.time),
            throttle=LoginThrottle(per_name=50, per_source=50, clock=self.time),
            audit=AuditTrail(None),
            session_idle_s=900,
            mono_clock=self.time,
            wall_clock=lambda: WALL + self.time.now,
        )
        self.app._list_slot = VirtualLock(self.time)  # type: ignore[assignment]
        self.router = build_router(self.app)

    def sign_in(self, device: SessionsDevice, user: str = "op") -> Tuple[str, WebSession]:
        token, sess = self.app.sessions.create(user=user, backend="fixture", device=device, source="127.0.0.1")
        sess.lock = VirtualLock(self.time)  # type: ignore[assignment]
        return f"{COOKIE_PLAIN}={token}", sess

    def csrf(self, cookie: str) -> str:
        sess = self.app.sessions.get(cookie.split("=", 1)[1], client="127.0.0.1", touch=False)
        assert sess is not None
        return sess.csrf

    def assert_idle(self, sess: WebSession) -> None:
        """No coordination is left behind once nothing is running."""
        self.assertEqual((sess.inflight, sess.reuse_waiters), ({}, {}))
        self.assertFalse(sess.lock.locked())
        self.assertFalse(self.app._list_slot.locked())
        self.assertEqual(self.app._active_account_reads, {})


class TwoTabCountTests(TabsTests):
    """Unique lists, deliveries, busy replies and the second tab's time to fresh data (Spec 004, 5.5)."""

    # Second tab's offset: lists, 200 replies, joined ones among them, busy 429s, and the seconds from the
    # second tab's first request to its first rows. sessions-join.test.mjs expects the same lists of its model.
    TEN_MINUTES: ClassVar[Dict[float, Dict[Optional[float], Tuple[int, int, int, int, Optional[float]]]]] = {
        SRX4100_S: {
            None: (17, 17, 0, 0, None),
            0.02: (17, 34, 17, 0, 9.21),
            2.0: (17, 34, 17, 0, 7.23),
            4.5: (17, 34, 17, 0, 4.73),
            6.0: (17, 34, 17, 0, 3.23),
            10.0: (33, 33, 0, 0, 9.23),
            15.0: (33, 33, 0, 0, 9.23),
            30.0: (17, 33, 16, 0, 9.23),
        },
        VSRX_S: {
            None: (7, 7, 0, 0, None),
            0.02: (7, 14, 7, 0, 22.98),
            2.0: (7, 14, 7, 0, 21.0),
            4.5: (7, 14, 7, 0, 18.5),
            6.0: (7, 14, 7, 0, 17.0),
            10.0: (7, 14, 7, 0, 13.0),
            20.0: (7, 14, 7, 0, 3.0),
            30.0: (14, 14, 0, 0, 23.0),
        },
    }

    def test_ten_minutes_at_offset_starts(self) -> None:
        for list_s, rows in self.TEN_MINUTES.items():
            for offset, expected in rows.items():
                with self.subTest(list_s=list_s, offset=offset):
                    self.start()
                    device = TimedDevice(self.time, list_s)
                    cookie, sess = self.sign_in(device)
                    tabs = [Tab(self, cookie, start) for start in (0.0, offset) if start is not None]
                    self.time.run()
                    replies = [r for tab in tabs for r in tab.replies]
                    served = [r for tab in tabs for r in tab.of(200)]
                    joined = [r for r in served if r[3]["meta"].get("joined")]
                    fresh = round(tabs[1].of(200)[0][1] - tabs[1].start, 2) if len(tabs) > 1 else None
                    self.assertEqual(
                        (len(device.lists), len(served), len(joined), len(replies) - len(served), fresh), expected
                    )
                    self.check(device, replies)
                    self.assert_idle(sess)

    def check(self, device: TimedDevice, replies: List[Tuple[float, float, int, Any]]) -> None:
        for (_, ended), (started, _) in zip(device.lists, device.lists[1:]):
            self.assertGreaterEqual(started, ended)  # one list at a time
        ends = {api._utc(WALL + end) for _, end in device.lists}
        originals = [r[3]["meta"]["sample_id"] for r in replies if r[2] == 200 and "reused" not in r[3]["meta"]]
        self.assertEqual((len(originals), len(set(originals))), (len(device.lists), len(device.lists)))
        for sent, received, status, body in replies:
            if status == 200:
                # A joined reply arrives with the list and is dated by it, never by its own delivery.
                self.assertIn(body["meta"]["read_at"], ends)
                self.assertEqual(body["meta"]["read_at"], api._utc(WALL + received))
                self.assertIn(body["meta"]["sample_id"], originals)
            else:
                self.assertEqual((status, body["reason"]), (429, "busy"))
                self.assertLessEqual(received - sent, api.SESSION_LIST_JOIN_WAIT_S)
                self.assertNotIn("sessions", body)


class OwnerEndsTests(TabsTests):
    """The tab whose request reads the device goes away, or its read fails, while another tab waits."""

    def test_a_closed_owner_tab_still_hands_over_its_list(self) -> None:
        for list_s in (SRX4100_S, VSRX_S):
            with self.subTest(list_s=list_s):
                self.start()
                device = TimedDevice(self.time, list_s)
                cookie, sess = self.sign_in(device)
                Tab(self, cookie, 0.0, polls=1)  # closed during its first read; the server finishes that read
                second = Tab(self, cookie, list_s - 3)
                self.time.run()
                self.assertEqual(second.statuses(), [200] * len(device.lists))
                self.assertEqual([bool(r[3]["meta"].get("joined")) for r in second.replies[:2]], [True, False])
                # The survivor keeps one tab's rhythm: the wait starts when the shared list ended.
                self.assertEqual(second.replies[1][0], list_s + second.replies[0][3]["meta"]["suggested_interval_s"])
                self.assertEqual(len(device.lists), TwoTabCountTests.TEN_MINUTES[list_s][None][0])
                self.assert_idle(sess)

    def test_a_changed_filter_does_not_cancel_or_receive_the_running_list(self) -> None:
        for list_s in (SRX4100_S, VSRX_S):
            with self.subTest(list_s=list_s):
                self.start()
                device = TimedDevice(self.time, list_s)
                cookie, sess = self.sign_in(device)
                Tab(self, cookie, 0.0, polls=1)
                changed = Tab(self, cookie, 2.0, {"dport": "443"}, until=100.0)  # the same window, new filter
                second = Tab(self, cookie, list_s - 2, polls=1)
                self.time.run()
                self.assertEqual((changed.statuses()[0], changed.replies[0][3]["reason"]), (429, "busy"))
                self.assertNotIn("join_age_ms", changed.replies[0][3])
                self.assertEqual(changed.of(200)[0][3]["meta"]["device_filters"], {"destination-port": "443"})
                self.assertNotIn("reused", changed.of(200)[0][3]["meta"])
                self.assertIs(second.replies[0][3]["meta"]["joined"], True)
                self.assertEqual(second.replies[0][3]["meta"]["device_filters"], {})
                self.assert_idle(sess)

    def test_a_timed_out_list_reaches_both_tabs_and_the_next_poll_recovers(self) -> None:
        device = TimedDevice(self.time, 30.0, {1: RpcTimeout("RpcTimeoutError: timed out")})
        cookie, sess = self.sign_in(device)
        first, second = Tab(self, cookie, 0.0, until=200.0), Tab(self, cookie, 27.0, until=200.0)
        self.time.run()
        a, b = first.replies[0][3], second.replies[0][3]
        self.assertEqual([x["sessions"]["status"] for x in (a, b)], ["failed", "failed"])
        self.assertEqual((a["sessions"]["rows"], a["meta"]["sample_id"]), ([], b["meta"]["sample_id"]))
        self.assertEqual((a["meta"]["suggested_interval_s"], b["meta"]["suggested_interval_s"]), (90, 90))
        # Both come back 90 s after the failure. One reads; neither starts a list before that.
        self.assertEqual([start for start, _ in device.lists][:2], [0.0, 120.0])
        self.assertEqual(first.replies[1][3]["sessions"]["status"], "ok")
        self.assertEqual((second.replies[1][2], second.replies[1][3]["reason"]), (429, "busy"))
        self.assert_idle(sess)

    def test_an_owner_that_ends_without_a_reply_leaves_the_other_tab_busy_then_reading(self) -> None:
        for list_s in (SRX4100_S, VSRX_S):
            with self.subTest(list_s=list_s):
                self.start()
                device = TimedDevice(self.time, list_s, {1: ZeroDivisionError("a fault in the handler")})
                cookie, sess = self.sign_in(device)
                first = Tab(self, cookie, 0.0, polls=1)
                second = Tab(self, cookie, list_s - 3)
                self.time.run()
                self.assertEqual(first.statuses(), [500])
                sent, received, status, body = second.replies[0]
                self.assertEqual((status, body["reason"], round(received - sent, 3)), (429, "busy", 3.0))
                self.assertNotIn("join_age_ms", body)  # nothing is left to join
                self.assertEqual(second.statuses()[1:], [200] * (len(device.lists) - 1))
                self.assertEqual(device.lists[1][0], received + 15)
                self.assertNotIn("reused", second.replies[1][3]["meta"])
                self.assert_idle(sess)

    def test_a_lost_device_session_signs_both_tabs_out(self) -> None:
        for list_s in (SRX4100_S, VSRX_S):
            with self.subTest(list_s=list_s):
                self.start()
                device = TimedDevice(self.time, list_s, {1: SessionLost("connection closed")})
                cookie, sess = self.sign_in(device)
                first, second = Tab(self, cookie, 0.0), Tab(self, cookie, list_s - 3)
                self.time.run()
                self.assertEqual((first.statuses(), second.statuses()), ([401], [429, 401]))
                self.assertEqual(second.replies[1][3]["reason"], "session-lost")
                self.assertEqual((len(device.lists), sess.reuse), (1, {}))
                self.assert_idle(sess)

    def test_an_owner_refused_the_list_slot_leaves_no_read_to_join(self) -> None:
        other = TimedDevice(self.time, VSRX_S)
        other_cookie, _ = self.sign_in(other, "other")
        device = TimedDevice(self.time, SRX4100_S)
        cookie, sess = self.sign_in(device)
        Tab(self, other_cookie, 0.0, polls=1)
        first, second = Tab(self, cookie, 1.0, until=60.0), Tab(self, cookie, 3.0, until=60.0)
        self.time.run()
        self.assertEqual([t.replies[0][1:3] for t in (first, second)], [(6.0, 429), (6.0, 429)])
        self.assertNotIn("join_age_ms", second.replies[0][3])
        # 15 s later one of them waits for the other operator's list to end, then reads once.
        self.assertEqual(device.lists[0][0], other.lists[0][1])
        self.assertEqual(first.replies[1][2], 200)
        self.assertEqual(first.replies[1][3]["meta"]["timing_ms"]["list_wait"], 2000.0)
        self.assert_idle(sess)


class IsolationTests(TabsTests):
    def test_polling_tabs_do_not_keep_the_login_alive(self) -> None:
        for list_s in (SRX4100_S, VSRX_S):
            with self.subTest(list_s=list_s):
                self.start()
                device = TimedDevice(self.time, list_s)
                cookie, sess = self.sign_in(device)
                tabs = [Tab(self, cookie, at, until=2000.0, background=True) for at in (0.0, list_s - 3)]
                self.time.run()
                self.assertTrue(any(r[3]["meta"].get("joined") for r in tabs[1].of(200)))
                self.assertEqual(sess.last_seen, sess.created)
                for tab in tabs:
                    sent, _, status, body = tab.replies[-1]
                    self.assertEqual((status, body["reason"]), (401, "idle"))
                    self.assertGreater(sent, 900)
                    self.assertEqual([r for r in tab.replies[:-1] if r[0] > 900], [])
                self.assertEqual([start for start, _ in device.lists if start > 900], [])
                self.assertEqual(sess.reuse, {})
                self.assert_idle(sess)

    def sign_out(self, cookie: str) -> None:
        self.assertIsNotNone(self.app.sessions.remove(cookie.split("=", 1)[1], client="127.0.0.1"))

    def test_sign_out_clears_the_wait_and_keeps_no_result(self) -> None:
        # The 1 s list ends inside the 1.5 s reuse window, when a live login would keep it.
        for list_s, joins, leaves in ((1.0, 0.25, 0.5), (SRX4100_S, 5.0, 7.0), (VSRX_S, 19.0, 21.0)):
            with self.subTest(list_s=list_s):
                self.start()
                device = TimedDevice(self.time, list_s)
                cookie, sess = self.sign_in(device)
                Tab(self, cookie, 0.0)
                second = Tab(self, cookie, joins)
                self.time.spawn(leaves, partial(self.sign_out, cookie))
                self.time.run()
                _, received, status, body = second.replies[0]
                self.assertEqual((received, status, body["reason"]), (leaves, 429, "busy"))
                self.assertEqual(set(body), {"error", "reason", "retry_after_s"})
                self.assertEqual((second.statuses(), second.replies[1][3]["reason"]), ([429, 401], "signed-out"))
                self.assertEqual((len(device.lists), sess.reuse), (1, {}))  # the list ended after the sign-out
                self.assert_idle(sess)

    def test_another_query_or_login_never_receives_the_running_list(self) -> None:
        for name, query, own_login in (
            ("filter", {"dport": "443"}, True), ("limit", {"limit": "10"}, True), ("login", {}, False),
        ):
            with self.subTest(other=name):
                self.start()
                device = TimedDevice(self.time, SRX4100_S)
                cookie, _ = self.sign_in(device)
                other_device = device if own_login else TimedDevice(self.time, SRX4100_S)
                other_cookie = cookie if own_login else self.sign_in(other_device)[0]
                first = Tab(self, cookie, 0.0, polls=1)
                second = Tab(self, other_cookie, 4.5, query, polls=1)
                self.time.run()
                self.assertEqual((first.statuses(), second.statuses()), ([200], [200]))
                a, b = first.replies[0][3]["meta"], second.replies[0][3]["meta"]
                self.assertNotEqual(a["sample_id"], b["sample_id"])
                self.assertNotIn("reused", b)
                self.assertEqual(len(device.lists) + (0 if own_login else len(other_device.lists)), 2)

    def test_another_scope_is_refused_without_a_read(self) -> None:
        device = TimedDevice(self.time, SRX4100_S)
        cookie, sess = self.sign_in(device)
        first = Tab(self, cookie, 0.0, polls=1)
        second = Tab(self, cookie, 4.5, {"scope": "lsys:OTHER"}, polls=1)
        self.time.run()
        self.assertEqual((first.statuses(), second.statuses()), ([200], [400]))
        self.assertEqual((second.replies[0][1], len(device.lists)), (4.5, 1))
        self.assert_idle(sess)


class DisconnectedOwnerHttpTests(LiveHttpBase):
    def test_a_reset_owner_connection_still_hands_its_list_to_the_waiting_tab(self) -> None:
        """The browser aborts the request (a closed tab, a changed filter): over a real socket the read
        goes on, the waiting tab gets it, and nothing of the coordination is left."""
        started, release = threading.Event(), threading.Event()
        device = SessionsDevice(xml(SUMMARY_OK.format(n=1)))
        rpc = device.rpc

        def held(name: str, **params: Any) -> Any:
            if not params.get("summary"):
                started.set()
                release.wait(5)
            return rpc(name, **params)

        device.rpc = held  # type: ignore[method-assign]
        token, sess = self.app.sessions.create(user="op", backend="fixture", device=device, source="127.0.0.1")
        cookie = f"{COOKIE_PLAIN}={token}"
        owner = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(release.set)
        self.server.handle_error = lambda *args: None  # type: ignore[method-assign]  # the reset, on stderr
        owner.request("GET", "/api/sessions", headers={"Cookie": cookie, "X-CSRF-Token": sess.csrf})
        self.assertTrue(started.wait(5))
        wait = api._wait_for_read

        def joined(*args: Any) -> Any:
            assert owner.sock is not None
            owner.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            owner.close()  # a reset, as an aborted fetch sends
            self.clock.now += SRX4100_S
            release.set()
            return wait(*args)

        with patch.object(api, "_wait_for_read", joined), ThreadPoolExecutor(max_workers=1) as pool:
            status, _, data = pool.submit(self.get, "/api/sessions", cookie).result(10)
        self.assertEqual((status, data["sessions"]["status"]), (200, "ok"))
        self.assertIs(data["meta"]["joined"], True)
        self.assertEqual(len(device.calls), 2)  # one summary and one list
        self.assertEqual((sess.inflight, sess.reuse_waiters, self.app._list_slot.locked()), ({}, {}, False))
        self.clock.now += 28
        status, _, data = self.get("/api/sessions", cookie)
        self.assertEqual((status, len(device.calls)), (200, 4))
        self.assertNotIn("reused", data["meta"])
        self.assertEqual(self.app._active_account_reads, {})


class JoinWaitBoundTests(TabsTests):
    """Spec 004 open question 23 Option A: identical session lists wait up to 25 s; other waits keep 5 s."""

    def test_a_list_over_25s_still_bounds_the_waiter_and_reports_join_age(self) -> None:
        device = TimedDevice(self.time, 28.0)
        cookie, sess = self.sign_in(device)
        first = Tab(self, cookie, 0.0, polls=1)
        second = Tab(self, cookie, 1.0, polls=1)
        self.time.run()
        self.assertEqual(first.statuses(), [200])
        sent, received, status, body = second.replies[0]
        self.assertEqual((status, body["reason"]), (429, "busy"))
        self.assertEqual(round(received - sent, 2), api.SESSION_LIST_JOIN_WAIT_S)
        self.assertEqual(body["join_age_ms"], 26000)
        self.assertEqual(len(device.lists), 1)
        self.assert_idle(sess)

    def test_sign_out_during_a_long_join_wait_wakes_the_waiter_immediately(self) -> None:
        device = TimedDevice(self.time, 23.0)
        cookie, sess = self.sign_in(device)
        Tab(self, cookie, 0.0, polls=1)
        second = Tab(self, cookie, 1.0, polls=1)

        def sign_out() -> None:
            self.assertIsNotNone(self.app.sessions.remove(cookie.split("=", 1)[1], client="127.0.0.1"))

        self.time.spawn(10.0, sign_out)
        self.time.run()
        sent, received, status, body = second.replies[0]
        self.assertEqual((status, body["reason"]), (429, "busy"))
        self.assertEqual(round(received - sent, 2), 9.0)  # woken at t=10s, well before the 25 s bound
        self.assertNotIn("join_age_ms", body)
        self.assertNotIn("sessions", body)
        self.assert_idle(sess)


if __name__ == "__main__":
    unittest.main()
