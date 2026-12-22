"""AC-004-32 under contention (Spec 004 section 5.8.3, #145): the daemon's one session-list slot.

The basic slot tests are ``test_live.ListSlotTests``. Here a watched slot says when a request has
reached the wait, so the tests need no sleeps, and the operators' device sessions are the real
``PyEzUserSession`` over a fake PyEZ Device. The slot counts the daemon's own calls: nothing here says
what Junos does with a list after J-Wicket stops waiting for its reply.
"""

from __future__ import annotations

import ast
import threading
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

from jwicket import api, pressure
from jwicket.auth.sessions import WebSession
from jwicket.junos.session import PyEzUserSession
from jwicket.web.http import COOKIE_PLAIN

import test_live
from helpers import csrf_token
from test_live import SUMMARY_OK, SharedListDevice, xml

SRC = Path(__file__).resolve().parents[1] / "src" / "jwicket"
LIST_RPC = "get-flow-session-information"
LIST = "/api/sessions"
FILTERED = LIST + "?dport=443"
SUMMARY = LIST + "?rows=none"


class WatchedSlot:
    """The slot's lock. ``waiting`` is set when a request finds it taken; ``timeouts`` are the waits asked."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.waiting = threading.Event()
        self.timeouts: List[float] = []

    def acquire(self, timeout: float = -1) -> bool:
        self.timeouts.append(timeout)
        if self._lock.acquire(blocking=False):
            return True
        self.waiting.set()
        return self._lock.acquire(timeout=timeout)

    def release(self) -> None:
        self._lock.release()

    def locked(self) -> bool:
        return self._lock.locked()


class PyEzDevice:
    """What PyEzUserSession needs of a PyEZ Device: ``rpc.<method>(**params)`` and ``close()``."""

    def __init__(self, wire: SharedListDevice) -> None:
        self.rpc = self
        self._wire = wire

    def __getattr__(self, method: str) -> Any:
        return lambda **params: self._wire.rpc(method.replace("_", "-"), **params)

    def close(self) -> None:
        self._wire.close()


def pyez_error(name: str) -> Exception:
    """An exception with a PyEZ class name, which is what errors.classify goes by."""
    error: Exception = type(name, (Exception,), {})("from PyEZ")
    return error


class Operator:
    def __init__(self, wire: SharedListDevice, cookie: str, sess: WebSession) -> None:
        self.wire, self.cookie, self.sess = wire, cookie, sess

    def lists(self) -> int:
        return sum(1 for name, params in self.wire.calls if name == LIST_RPC and not params.get("summary"))


class Pending:
    """One request on its own thread."""

    def __init__(self, case: test_live.LiveHttpBase, path: str, cookie: str) -> None:
        self._out: List[Tuple[int, Dict[str, str], Any]] = []
        self._thread = threading.Thread(target=lambda: self._out.append(case.get(path, cookie)), daemon=True)
        self._thread.start()

    def answer(self) -> Tuple[int, Dict[str, str], Any]:
        self._thread.join(10)
        return self._out[0]


class ContentionBase(test_live.LiveHttpBase):
    def setUp(self) -> None:
        super().setUp()
        self.tally: Dict[str, Any] = {"lock": threading.Lock(), "now": 0, "most": 0}
        self.slot = WatchedSlot()
        self.app._list_slot = self.slot  # type: ignore[assignment]

    def operator(self, user: str, error: Optional[BaseException] = None, matching: int = 12) -> Operator:
        wire = SharedListDevice(self.tally, error)
        self.matching(wire, matching)
        device = PyEzUserSession(PyEzDevice(wire), user)
        token, sess = self.app.sessions.create(user=user, backend="netconf", device=device, source="127.0.0.1")
        return Operator(wire, f"{COOKIE_PLAIN}={token}", sess)

    @staticmethod
    def matching(wire: SharedListDevice, count: int) -> None:
        wire.summary = xml(SUMMARY_OK.format(n=count))
        wire.filtered_summary = xml(
            f"<flow-session-information><displayed-session-count>{count}</displayed-session-count>"
            "</flow-session-information>")

    def hold(self, op: Operator, path: str = LIST) -> Pending:
        """Start ``op``'s list and leave it running on the device."""
        op.wire.release.clear()
        pending = Pending(self, path, op.cookie)
        self.assertTrue(op.wire.entered.wait(5))
        return pending

    def queue(self, op: Operator, path: str = LIST) -> Pending:
        """Start ``op``'s list and return once it waits for the slot."""
        self.slot.waiting.clear()
        pending = Pending(self, path, op.cookie)
        self.assertTrue(self.slot.waiting.wait(5))
        self.assertEqual(op.lists(), 0)
        return pending

    def sign_out(self, op: Operator) -> int:
        return self.request("POST", "/api/logout", {}, {
            "Cookie": op.cookie, "X-CSRF-Token": csrf_token(self.app, op.cookie),
            "Origin": f"http://127.0.0.1:{self.port}"})[0]


class ListSlotContentionTests(ContentionBase):
    def test_a_waiting_operator_lists_after_the_first_list_fails(self) -> None:
        cases = (
            ("RpcTimeoutError", 200, "failed"),
            ("ConnectClosedError", 401, None),
            ("UnexpectedError", 200, "failed"),
        )
        for name, status, panel in cases:
            with self.subTest(error=name):
                first, second = self.operator("op1", pyez_error(name)), self.operator("op2")
                running = self.hold(first)
                waiting = self.queue(second)
                first.wire.release.set()
                got = running.answer()
                self.assertEqual((got[0], got[2].get("sessions", {}).get("status")), (status, panel))
                got = waiting.answer()
                self.assertEqual((got[0], got[2]["sessions"]["status"]), (200, "ok"))
                self.assertEqual((first.lists(), second.lists(), self.tally["most"]), (1, 1, 1))
                self.assertFalse(self.slot.locked())
                for op in (first, second):
                    self.app.sessions.drop(op.sess, "end of subtest")
        self.assertEqual(set(self.slot.timeouts), {5.0})  # AC-004-32's bound, on every wait

    def test_signing_out_in_mid_list_keeps_the_slot_until_the_list_returns(self) -> None:
        first, second = self.operator("op1"), self.operator("op2")
        running = self.hold(first)
        self.assertEqual(self.sign_out(first), 200)
        self.assertEqual(first.wire.closed, 1)
        self.assertTrue(self.slot.locked())
        waiting = self.queue(second)
        first.wire.release.set()
        running.answer()
        self.assertEqual(waiting.answer()[2]["sessions"]["status"], "ok")
        self.assertEqual((first.lists(), second.lists(), self.tally["most"]), (1, 1, 1))

    def test_the_same_user_signed_in_again_still_waits_for_the_old_list(self) -> None:
        old = self.operator("op1")
        running = self.hold(old)
        self.assertEqual(self.sign_out(old), 200)
        new = self.operator("op1")
        waiting = self.queue(new, FILTERED)  # another view, with its own filters
        old.wire.release.set()
        running.answer()
        self.assertEqual(waiting.answer()[2]["sessions"]["status"], "ok")
        self.assertEqual(self.tally["most"], 1)

    def test_signing_out_while_waiting_sends_no_list(self) -> None:
        first, second = self.operator("op1"), self.operator("op2")
        running = self.hold(first)
        waiting = self.queue(second)
        self.assertEqual(self.sign_out(second), 200)
        first.wire.release.set()
        self.assertEqual(running.answer()[0], 200)
        self.assertEqual(waiting.answer()[0], 401)
        self.assertEqual(second.lists(), 0)
        self.assertFalse(self.slot.locked())

    def test_a_list_whose_own_device_session_is_busy_gives_the_slot_back(self) -> None:
        # The other lock order: this operator's log read, say, has the device session when the list gets
        # the slot. Both waits are bounded, so neither can keep the other for good.
        first, second = self.operator("op1"), self.operator("op2")
        self.assertTrue(self.slot.acquire(timeout=5))
        waiting = self.queue(first)
        with patch.object(api, "SESSION_WAIT_S", 0.05), first.sess.lock:
            self.slot.release()
            status, _, body = waiting.answer()
        self.assertEqual((status, body["reason"], first.lists()), (429, "busy", 0))
        self.assertFalse(self.slot.locked())
        self.assertEqual(self.get(LIST, second.cookie)[2]["sessions"]["status"], "ok")


class PressureContentionTests(ContentionBase):
    """The caps, floors and suggested intervals of section 5.8.3 while another operator holds the slot."""

    def level(self, busy: Optional[float]) -> None:
        """A new pressure level from one sample; None is a daemon with no local CPU source."""
        now, wall = self.clock(), self.app.wall_clock()
        self.app.pressure = pressure.Pressure(None if busy is None else "cp_time", now, wall)
        if busy is not None:
            self.observe(busy)

    def observe(self, busy: float) -> None:
        assert self.app.pressure is not None
        self.app.pressure.observe(pressure.Sample(True, busy, busy, 0.01), self.clock(), self.app.wall_clock())

    def test_caps_and_intervals_at_every_level_while_the_slot_is_held(self) -> None:
        cases = (  # level, busy sample, cap (D25, P12, P12, P14), floor
            (pressure.NORMAL, 20, 500, 1.5),
            (pressure.ELEVATED, 75, 200, 3.0),
            (pressure.UNKNOWN, None, 200, 3.0),
            (pressure.HIGH, 90, 100, 3.0),
        )
        for level, busy, cap, floor in cases:
            with self.subTest(level=level):
                self.level(busy)
                first, second = self.operator("op1"), self.operator("op2", matching=cap + 1)
                running = self.hold(first, FILTERED)
                self.slot.waiting.clear()
                # One match too many is answered at once: it needs no list, so it does not wait.
                status, _, body = self.get(FILTERED, second.cookie)
                if level == pressure.HIGH:
                    self.assertEqual((status, body["reason"]), (429, "pressure"))
                else:
                    self.assertEqual((status, body["sessions"]["status"], body["sessions"]["max_listed"]),
                                     (200, "refused", cap))
                    self.assertEqual(body["meta"]["suggested_interval_s"], 15)
                # The gauge and the health read never need the slot.
                for path in (SUMMARY, "/api/health"):
                    self.assertEqual(self.get(path, second.cookie)[0], 200)
                self.assertFalse(self.slot.waiting.is_set())
                # At the cap it waits, then lists. Ten seconds pass meanwhile, and the wait counts.
                self.matching(second.wire, cap)
                self.clock.now += floor
                waiting = self.queue(second, FILTERED)
                self.clock.now += 10
                first.wire.release.set()
                for pending in (running, waiting):
                    status, _, body = pending.answer()
                    meta = body["meta"]
                    self.assertEqual((status, body["sessions"]["status"]), (200, "ok"))
                    self.assertEqual((meta["pressure"]["level"], meta["max_listed"], meta["min_interval_s"]),
                                     (level, cap, floor))
                self.assertEqual((meta["read_s"], meta["suggested_interval_s"]), (10.0, 30))
                self.assertEqual((first.lists(), second.lists(), self.tally["most"]), (1, 1, 1))
                for op in (first, second):
                    self.app.sessions.drop(op.sess, "end of subtest")

    def test_a_level_that_rises_during_the_wait_stops_the_list(self) -> None:
        for busy, status, answer in ((75, 200, "refused"), (90, 429, "pressure")):
            with self.subTest(busy=busy):
                self.level(20)
                first, second = self.operator("op1"), self.operator("op2", matching=201)
                running = self.hold(first)
                waiting = self.queue(second)
                self.observe(busy)
                first.wire.release.set()
                self.assertEqual(running.answer()[0], 200)
                got = waiting.answer()
                self.assertEqual((got[0], got[2].get("reason") or got[2]["sessions"]["status"]), (status, answer))
                self.assertEqual(second.lists(), 0)
                self.assertFalse(self.slot.locked())
                for op in (first, second):
                    self.app.sessions.drop(op.sess, "end of subtest")


class ListCallerTests(ContentionBase):
    """No list RPC outside the slot, and no request that reaches for the slot with a device session held."""

    def test_every_read_route_lists_only_under_the_slot(self) -> None:
        sess = self.app.sessions.live()[0]
        device_rpc, acquire = sess.device.rpc, self.slot.acquire
        held_at_list: List[bool] = []
        session_held_at_slot: List[bool] = []

        def rpc(name: str, **params: Any) -> Any:
            if name == LIST_RPC and not params.get("summary"):
                held_at_list.append(self.slot.locked())
            return device_rpc(name, **params)

        def watched(timeout: float = -1) -> bool:
            session_held_at_slot.append(sess.lock.locked())
            return acquire(timeout)

        paths = [p for m, p, prefix, public in api.build_router(self.app).routes()
                 if m == "GET" and not prefix and not public]
        self.assertIn(LIST, paths)
        with patch.object(sess.device, "rpc", rpc), patch.object(self.slot, "acquire", watched):
            for path in [*paths, "/api/logs?file=messages", SUMMARY, LIST + "?scope=root", FILTERED]:
                with self.subTest(path=path):
                    self.clock.now += 5
                    self.assertIn(self.get(path)[0], (200, 400))
        self.assertEqual(held_at_list, [True] * 3)
        self.assertEqual(session_held_at_slot, [False] * 3)

    def test_only_the_guarded_read_can_send_a_list(self) -> None:
        """A new caller of the RPC has to be looked at against AC-004-32 before it joins this list."""
        callers = []
        for path in sorted(SRC.rglob("*.py")):
            if path.name == "fixtures.py":
                continue  # the development fake, not a caller
            for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(function, ast.FunctionDef):
                    continue
                for node in ast.walk(function):
                    if isinstance(node, ast.Call) and any(repr(LIST_RPC) in ast.dump(a) for a in node.args):
                        summary = any(k.arg == "summary" for k in node.keywords)
                        callers.append((path.name, function.name, "summary" if summary else "list"))
        self.assertEqual(callers, [("live.py", "_summary_reply", "summary"), ("live.py", "_read_table", "list")])


if __name__ == "__main__":
    unittest.main()
