"""A web session is bound to the peer it signed in from (architecture section 15, gap 8).

Cookies are not isolated by port (RFC 6265, section 8.5), so another HTTPS service on the same host
name receives the J-Wicket cookie. Owner decision, 2026-12-09: a session answers only to the peer it
signed in from, the TCP peer's IPv4 address or its IPv6 /64 (``peer.peer_key``), never a request
header. From any other peer its cookie is an unknown token:

* every route answers as for a token J-Wicket never issued (401 ``unknown``; ``GET /api/session``
  unauthenticated), so the answer tells a replayer nothing, not even why or when the session ended;
* the session is not refreshed and not ended, so a replayer cannot sign the operator out, by
  sign-out or by signing in with another account while presenting the cookie (a sign-in by the same
  Junos user, whose address changed, does end it, so it does not linger);
* the presentation is audited as ``session_refused`` with ``reason: other-address``, aggregated
  like every refusal of a client without a session.

The cost: an operator whose address changes mid-session signs in again.
"""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from helpers import FakeClock, FakeDevice, LiveServer, StaticBackend, csrf_token, make_app

from jwicket import api
from jwicket.app import build_app
from jwicket.auth.sessions import ANY_PEER, SessionStore
from jwicket.logs import REFUSAL_WINDOW_S, AuditTrail
from jwicket.settings import parse_settings
from jwicket.web import http as H

SRC = Path(__file__).resolve().parent.parent / "src" / "jwicket"
HOST = "127.0.0.1:9443"
OPERATOR = "192.0.2.10"
REPLAYER = "198.51.100.66"
UNKNOWN_401 = {"error": "Your J-Wicket session has ended.", "reason": "unknown"}


class Recorder(AuditTrail):
    """An audit trail that keeps what it would write, on the test's clock (for the refusal window)."""

    def __init__(self, clock: FakeClock) -> None:
        super().__init__(None, clock=clock)
        self.records: List[Tuple[str, Optional[str], str, Dict[str, Any]]] = []

    def record(self, event: str, *, user: Optional[str], source: str, **fields: Any) -> None:
        self.records.append((event, user, source, fields))

    def of(self, event: str) -> List[Tuple[str, Optional[str], str, Dict[str, Any]]]:
        return [r for r in self.records if r[0] == event]


def request(method: str, path: str, client: str, headers: Optional[Dict[str, str]] = None,
            body: bytes = b"") -> H.Request:
    return H.Request(method=method, path=path, query={}, headers=headers or {}, client=client, tls=False, body=body)


def payload(resp: H.Response) -> Dict[str, Any]:
    data = json.loads(resp.body)
    assert isinstance(data, dict)
    return data


class StoreBindingTests(unittest.TestCase):
    """``SessionStore.get``, ``remove`` and ``ended`` with the presenting request's ``client``."""

    def setUp(self) -> None:
        self.clock = FakeClock()
        self.refused: List[str] = []
        self.ends: List[Tuple[str, str]] = []
        self.store = SessionStore(
            idle_s=100, absolute_s=300, max_sessions=4, clock=self.clock,
            on_end=lambda sess, reason: self.ends.append((sess.user, reason)),
            on_other_address=self.refused.append,
        )
        self.device = FakeDevice("alice")
        self.token, self.sess = self.store.create(user="alice", backend="netconf", device=self.device,
                                                  source=OPERATOR)

    def test_another_address_gets_nothing_and_leaves_the_session_as_it_was(self) -> None:
        signed_in = self.sess.last_seen
        self.clock.advance(50)
        self.assertIsNone(self.store.get(self.token, client=REPLAYER))
        self.assertIsNone(self.store.get(self.token, client=REPLAYER, touch=False))
        self.assertEqual(self.sess.last_seen, signed_in, "a replayer does not refresh the idle clock")
        self.assertEqual(self.refused, [REPLAYER, REPLAYER])
        self.assertIs(self.store.get(self.token, client=OPERATOR), self.sess)
        self.assertEqual(self.sess.last_seen, self.clock.now)
        self.assertEqual(self.refused, [REPLAYER, REPLAYER])

    def test_another_address_cannot_end_the_session(self) -> None:
        for reason in ("signed-out", "new-sign-in"):
            with self.subTest(reason=reason):
                self.assertIsNone(self.store.remove(self.token, client=REPLAYER, reason=reason))
                self.assertEqual(self.store.count(), 1)
                self.assertIsNone(self.store.ended(self.token, client=OPERATOR))
        self.assertEqual((self.device.closed, self.ends), (0, []))
        self.assertIs(self.store.remove(self.token, client=OPERATOR), self.sess)
        self.assertEqual((self.device.closed, self.ends), (1, [("alice", "signed-out")]))

    def test_an_expired_session_is_not_ended_by_another_address(self) -> None:
        self.clock.advance(101)
        self.assertIsNone(self.store.get(self.token, client=REPLAYER))
        self.assertEqual(self.store.count(), 1, "left for the reaper or the operator's own next request")
        self.assertIsNone(self.store.ended(self.token, client=REPLAYER))
        self.assertIsNone(self.store.get(self.token, client=OPERATOR))
        ended = self.store.ended(self.token, client=OPERATOR)
        assert ended is not None
        self.assertEqual(ended.reason, "idle")
        self.assertEqual(self.ends, [("alice", "idle")])

    def test_a_tombstone_answers_only_the_address_that_signed_in(self) -> None:
        self.store.remove(self.token, client=OPERATOR)
        self.assertIsNone(self.store.ended(self.token, client=REPLAYER))
        self.assertEqual(self.refused, [REPLAYER])
        ended = self.store.ended(self.token, client=OPERATOR)
        assert ended is not None
        self.assertEqual(ended.reason, "signed-out")
        self.assertEqual(set(ended.__dataclass_fields__), {"reason", "at_wall"})
        self.assertEqual(self.refused, [REPLAYER])

    def test_tombstones_keep_no_address(self) -> None:
        self.store.remove(self.token, client=OPERATOR)
        dumped = repr(self.store._ended)
        for value in (OPERATOR, "192.0.2", "alice", self.token, self.sess.csrf):
            self.assertNotIn(value, dumped)

    def test_the_same_ipv6_64_and_the_mapped_ipv4_form_are_the_same_peer(self) -> None:
        cases = (
            ("2001:db8:1:2::10", "2001:db8:1:2:a:b:c:d", True),  # a neighbour, or a new privacy address
            ("2001:db8:1:2::10", "2001:DB8:1:2:0:0:0:10", True),  # another spelling
            ("2001:db8:1:2::10", "2001:db8:1:3::10", False),  # another /64
            ("192.0.2.10", "::ffff:192.0.2.10", True),  # IPv4-mapped, on a dual-stack listener
            ("::ffff:192.0.2.10", "192.0.2.10", True),
            ("192.0.2.10", "192.0.2.11", False),  # the IPv4 neighbour is another peer
            ("192.0.2.10", "::ffff:192.0.2.11", False),
        )
        for source, client, same in cases:
            with self.subTest(source=source, client=client):
                token, sess = self.store.create(user="bob", backend="netconf", device=FakeDevice("bob"),
                                                source=source)
                found = self.store.get(token, client=client)
                self.assertIs(found, sess if same else None)
                self.store.remove(token, client=source)
                self.assertEqual(self.store.ended(token, client=client) is not None, same)

    def test_only_any_peer_skips_the_check(self) -> None:
        # For callers that hold no request; StructuralTests checks that the daemon never passes it.
        self.assertIs(self.store.get(self.token, client=ANY_PEER), self.sess)
        self.assertEqual(self.refused, [])
        self.store.remove(self.token, client=ANY_PEER)
        self.assertIsNotNone(self.store.ended(self.token, client=ANY_PEER))

    def test_a_missing_client_is_an_error_not_an_unchecked_lookup(self) -> None:
        calls = {
            "get": lambda **kw: self.store.get(self.token, **kw),
            "remove": lambda **kw: self.store.remove(self.token, **kw),
        }
        for name, call in calls.items():
            with self.subTest(call=name):
                with self.assertRaises(TypeError):
                    call()  # no client= at all
                with self.assertRaises(TypeError):
                    call(client=None)  # None is not ANY_PEER
        self.assertEqual((self.store.count(), self.refused), (1, []))
        self.store.remove(self.token, client=OPERATOR)
        with self.assertRaises(TypeError):
            self.store.ended(self.token)  # no client= at all
        with self.assertRaises(TypeError):
            self.store.ended(self.token, client=None)

    def test_a_wrong_client_is_an_error_even_when_no_session_matches(self) -> None:
        # The check comes before the token is looked at, so a caller that passes a missing address
        # fails on an unknown or empty token too, not only on one that names a session.
        lookups = {
            "get": self.store.get,
            "remove": self.store.remove,
            "ended": self.store.ended,
        }
        for name, lookup in lookups.items():
            for token in ("never-issued", "", None):
                for client in (None, 123):
                    with self.subTest(call=name, token=token, client=client):
                        with self.assertRaises(TypeError):
                            lookup(token, client=client)
        self.assertEqual((self.store.count(), self.refused), (1, []))

    def test_the_same_junos_user_signing_in_again_ends_the_earlier_session_from_anywhere(self) -> None:
        device = FakeDevice("Carol")
        token, sess = self.store.create(user="Carol", backend="netconf", device=device, source=OPERATOR,
                                        user_key="carol")
        self.assertIsNone(self.store.remove(token, client=REPLAYER, reason="new-sign-in", user_key="dave"))
        self.assertEqual((self.refused, device.closed), ([REPLAYER], 0), "another account cannot end it")
        self.assertIs(self.store.remove(token, client=REPLAYER, reason="new-sign-in", user_key="carol"), sess)
        self.assertEqual((self.refused, device.closed), ([REPLAYER], 1), "the same user's sign-in is no refusal")
        self.assertEqual(self.ends, [("Carol", "new-sign-in")])
        self.assertIsNone(self.store.ended(token, client=OPERATOR), "a new sign-in keeps no tombstone")
        # A session without a per-person key (the lab token's) is never matched.
        self.assertIsNone(self.store.remove(self.token, client=REPLAYER, reason="new-sign-in", user_key="alice"))
        self.assertEqual(self.store.count(), 1)

    def test_a_failing_hook_does_not_break_the_store(self) -> None:
        def explode(_client: str) -> None:
            raise RuntimeError("audit trail broken")

        self.store.on_other_address = explode
        with self.assertLogs("jwicket.sessions", "WARNING"):
            self.assertIsNone(self.store.get(self.token, client=REPLAYER))
        self.assertIs(self.store.get(self.token, client=OPERATOR), self.sess)


class RouterCase(unittest.TestCase):
    """The router the daemon serves, with requests from the operator's address and from another."""

    def setUp(self) -> None:
        self.clock = FakeClock()
        self.audit = Recorder(self.clock)
        self.backend = StaticBackend(lambda user: FakeDevice(user))
        self.app = make_app(self.backend, self.clock, audit=self.audit)
        self.app.sessions.on_other_address = lambda client: api.record_session_refused(self.app, client)
        self.router = api.build_router(self.app)
        self.device = FakeDevice("operator")
        self.token, self.sess = self.app.sessions.create(
            user="operator", backend="fake", device=self.device, source=OPERATOR)  # fmt: skip
        self.cookie = f"{H.COOKIE_PLAIN}={self.token}"

    def headers(self, *, cookie: Optional[str] = None, **extra: str) -> Dict[str, str]:
        """The UI's headers: the cookie and its session's CSRF token."""
        out = {"Host": HOST, "Cookie": cookie or self.cookie, "X-CSRF-Token": self.sess.csrf}
        out.update(extra)
        return out

    def send(self, method: str, path: str, client: str, headers: Optional[Dict[str, str]] = None,
             body: bytes = b"") -> H.Response:
        return self.router.dispatch(request(method, path, client, headers or self.headers(), body))

    def protected(self) -> List[Tuple[str, str]]:
        return [(m, p + "x" if prefix else p) for m, p, prefix, public in self.router.routes()
                if p.startswith("/api/") and not public]


class RouterBindingTests(RouterCase):
    def test_every_signed_in_route_answers_another_address_as_an_unknown_token(self) -> None:
        routes = self.protected()
        self.assertIn(("GET", "/api/inventory"), routes)
        self.assertGreaterEqual(len(routes), 6, routes)
        seen = self.sess.last_seen
        self.clock.advance(60)
        for method, path in routes:
            with self.subTest(route=f"{method} {path}"):
                replayed = self.send(method, path, REPLAYER)
                never_issued = self.send(method, path, REPLAYER,
                                         self.headers(cookie=f"{H.COOKIE_PLAIN}=never-issued"))
                self.assertEqual((replayed.status, payload(replayed)), (401, UNKNOWN_401))
                self.assertEqual((replayed.body, replayed.headers), (never_issued.body, never_issued.headers))
        self.assertEqual(self.device.calls, [])
        self.assertEqual(self.sess.last_seen, seen)
        resp = self.send("GET", "/api/inventory", OPERATOR)
        self.assertEqual(resp.status, 200, resp.body)
        self.assertNotEqual(self.device.calls, [])

    def test_the_session_endpoint_tells_another_address_nothing(self) -> None:
        replayed = self.send("GET", "/api/session", REPLAYER)
        never_issued = self.send("GET", "/api/session", REPLAYER, self.headers(cookie=f"{H.COOKIE_PLAIN}=x"))
        self.assertEqual(replayed.status, 200)
        self.assertEqual(payload(replayed), payload(never_issued))
        self.assertIs(payload(replayed)["authenticated"], False)
        self.assertNotIn(self.sess.csrf, replayed.body.decode())
        mine = payload(self.send("GET", "/api/session", OPERATOR))
        self.assertEqual((mine["authenticated"], mine["csrf"]), (True, self.sess.csrf))

    def test_request_headers_never_stand_in_for_the_peer(self) -> None:
        claims = {"X-Forwarded-For": OPERATOR, "Forwarded": f"for={OPERATOR}", "X-Real-IP": OPERATOR,
                  "Client-IP": OPERATOR, "True-Client-IP": OPERATOR}
        resp = self.send("GET", "/api/inventory", REPLAYER, self.headers(**claims))
        self.assertEqual((resp.status, payload(resp)), (401, UNKNOWN_401))
        resp = self.send("GET", "/api/inventory", OPERATOR, self.headers(**{"X-Forwarded-For": REPLAYER}))
        self.assertEqual(resp.status, 200, resp.body)

    def test_a_neighbour_in_the_same_ipv6_64_and_the_mapped_ipv4_form_are_accepted(self) -> None:
        for source, client in (("2001:db8:1:2::10", "2001:db8:1:2:a:b:c:d"), (OPERATOR, f"::ffff:{OPERATOR}")):
            with self.subTest(source=source, client=client):
                token, sess = self.app.sessions.create(user="v6", backend="fake", device=FakeDevice("v6"),
                                                       source=source)
                cookie = f"{H.COOKIE_PLAIN}={token}"
                headers = {"Host": HOST, "Cookie": cookie, "X-CSRF-Token": sess.csrf}
                resp = self.send("GET", "/api/session", client, headers)
                self.assertEqual(payload(resp)["authenticated"], True)
                self.clock.advance(5)
                self.assertEqual(self.send("GET", "/api/inventory", client, headers).status, 200)
                self.app.sessions.remove(token, client=source)
        token, sess = self.app.sessions.create(user="v6", backend="fake", device=FakeDevice("v6"),
                                               source="2001:db8:1:2::10")
        headers = {"Host": HOST, "Cookie": f"{H.COOKIE_PLAIN}={token}", "X-CSRF-Token": sess.csrf}
        resp = self.send("GET", "/api/inventory", "2001:db8:1:3::10", headers)
        self.assertEqual((resp.status, payload(resp)), (401, UNKNOWN_401))


class TombstoneBindingTests(RouterCase):
    """Why and when a session ended is told only to the address it signed in from."""

    def test_an_ended_session_answers_another_address_as_an_unknown_token(self) -> None:
        self.app.sessions.remove(self.token, client=OPERATOR)
        resp = self.send("GET", "/api/inventory", REPLAYER)
        self.assertEqual((resp.status, payload(resp)), (401, UNKNOWN_401))
        status = payload(self.send("GET", "/api/session", REPLAYER))
        self.assertEqual(status["authenticated"], False)
        self.assertNotIn("ended", status)
        mine = self.send("GET", "/api/inventory", OPERATOR)
        self.assertEqual((mine.status, payload(mine)["reason"]), (401, "signed-out"))
        self.assertIn("at", payload(mine))
        self.assertEqual(payload(self.send("GET", "/api/session", OPERATOR))["ended"]["reason"], "signed-out")

    def test_a_replayer_cannot_end_an_expired_session_or_learn_that_it_expired(self) -> None:
        self.clock.advance(901)
        resp = self.send("GET", "/api/sessions", REPLAYER)
        self.assertEqual((resp.status, payload(resp)), (401, UNKNOWN_401))
        self.assertNotIn("ended", payload(self.send("GET", "/api/session", REPLAYER)))
        self.assertEqual(self.app.sessions.count(), 1)
        mine = self.send("GET", "/api/sessions", OPERATOR)
        self.assertEqual((mine.status, payload(mine)["reason"]), (401, "idle"))
        resp = self.send("GET", "/api/sessions", REPLAYER)
        self.assertEqual((resp.status, payload(resp)), (401, UNKNOWN_401))


class SignOutBindingTests(RouterCase):
    """A stolen cookie cannot sign the operator out."""

    def origin(self, **extra: str) -> Dict[str, str]:
        return self.headers(Origin=f"http://{HOST}", **{"Content-Type": "application/json"}, **extra)

    def test_sign_out_from_another_address_leaves_the_session_live(self) -> None:
        resp = self.send("POST", "/api/logout", REPLAYER, self.origin(), b"{}")
        self.assertEqual((resp.status, payload(resp)), (200, {"authenticated": False}))
        self.assertTrue(any(name == "Set-Cookie" for name, _v in resp.headers), "only the replayer's cookie")
        self.assertEqual((self.app.sessions.count(), self.device.closed), (1, 0))
        self.assertEqual(self.audit.of("logout"), [])
        self.assertEqual(self.send("GET", "/api/inventory", OPERATOR).status, 200)

    def test_signing_in_from_another_address_does_not_end_the_cookies_session(self) -> None:
        sign_in = json.dumps({"username": "intruder", "password": "x"}).encode()
        resp = self.send("POST", "/api/login", REPLAYER, self.origin(), sign_in)
        self.assertEqual(resp.status, 200, resp.body)
        self.assertEqual(payload(resp)["user"], "intruder")
        self.assertEqual((self.app.sessions.count(), self.device.closed), (2, 0))
        self.assertEqual(self.audit.of("logout"), [])
        self.assertEqual(self.send("GET", "/api/inventory", OPERATOR).status, 200)
        # From the operator's own address a new sign-in still ends the browser's earlier session.
        resp = self.send("POST", "/api/login", OPERATOR, self.origin(), sign_in.replace(b"intruder", b"operator"))
        self.assertEqual(resp.status, 200, resp.body)
        self.assertEqual(self.device.closed, 1)
        self.assertEqual([(r[1], r[2], r[3]) for r in self.audit.of("logout")],
                         [("operator", OPERATOR, {"reason": "new-sign-in"})])


class SignInAgainTests(unittest.TestCase):
    """An operator whose address changed signs in again in the same browser, which still presents the
    earlier session's cookie: as the same Junos user, that ends the earlier session, so it does not
    linger with its device session and push the account's other session out at the per-person limit."""

    DESK, LAPTOP, MOVED = "192.0.2.1", "192.0.2.2", "203.0.113.9"

    def setUp(self) -> None:
        self.clock = FakeClock()
        self.audit = Recorder(self.clock)
        self.backend = StaticBackend(lambda user: FakeDevice(user))
        self.app = make_app(self.backend, self.clock, audit=self.audit, max_per_user=2)
        self.app.sessions.on_other_address = lambda client: api.record_session_refused(self.app, client)
        self.router = api.build_router(self.app)

    def sign_in(self, user: str, client: str, cookie: Optional[str] = None) -> str:
        """Sign in as the UI does; the new session's ``Cookie`` header value."""
        headers = {"Host": HOST, "Origin": f"http://{HOST}", "Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        body = json.dumps({"username": user, "password": "x"}).encode()
        resp = self.router.dispatch(request("POST", "/api/login", client, headers, body))
        self.assertEqual(resp.status, 200, resp.body)
        return next(v for n, v in resp.headers if n == "Set-Cookie").split(";", 1)[0]

    def sources(self) -> List[str]:
        return sorted(s.source for s in self.app.sessions.live())

    def test_the_same_user_from_a_new_address_ends_the_browsers_earlier_session_only(self) -> None:
        desk = self.sign_in("admin", self.DESK)
        laptop = self.sign_in("admin", self.LAPTOP)
        laptop_device = self.backend.opened[1]
        self.sign_in("Admin", self.MOVED, cookie=laptop)  # user names compare case-insensitively
        self.assertEqual(self.sources(), [self.DESK, self.MOVED])
        self.assertEqual(laptop_device.closed, 1)
        self.assertEqual([(r[1], r[2], r[3]) for r in self.audit.of("logout")],
                         [("admin", self.MOVED, {"reason": "new-sign-in"})])
        self.assertEqual((self.audit.of("session_refused"), self.audit.of("session_replaced")), ([], []))
        headers = {"Host": HOST, "Cookie": desk, "X-CSRF-Token": csrf_token(self.app, desk)}
        resp = self.router.dispatch(request("GET", "/api/inventory", self.DESK, headers))
        self.assertEqual(resp.status, 200, "the account's other session is untouched")

    def test_another_account_presenting_the_cookie_does_not_end_it(self) -> None:
        laptop = self.sign_in("admin", self.LAPTOP)
        self.sign_in("intruder", REPLAYER, cookie=laptop)
        self.assertEqual(self.sources(), sorted([self.LAPTOP, REPLAYER]))
        self.assertEqual(self.audit.of("logout"), [])
        self.assertEqual(self.audit.of("session_refused"),
                         [("session_refused", None, REPLAYER, {"reason": "other-address"})])

    def test_without_per_person_sessions_a_new_address_never_ends_one(self) -> None:
        self.backend.credential = "token"  # as the lab token: no session has a per-person key
        laptop = self.sign_in("lab", self.LAPTOP)
        self.sign_in("lab", self.MOVED, cookie=laptop)
        self.assertEqual(self.sources(), [self.LAPTOP, self.MOVED])
        self.assertEqual(self.audit.of("logout"), [])


class AuditBindingTests(RouterCase):
    def test_refusals_are_audited_once_per_window_without_a_user(self) -> None:
        for method, path, body in (("GET", "/api/inventory", b""), ("GET", "/api/session", b""),
                                   ("GET", "/api/sessions", b""), ("POST", "/api/logout", b"{}")):
            headers = self.headers(Origin=f"http://{HOST}", **{"Content-Type": "application/json"})
            self.send(method, path, REPLAYER, headers, body)
            self.send(method, path, REPLAYER, headers, body)
        self.assertEqual(self.audit.of("session_refused"),
                         [("session_refused", None, REPLAYER, {"reason": "other-address"})])
        self.clock.advance(REFUSAL_WINDOW_S)
        self.audit.flush()
        self.assertEqual(self.audit.of("session_refused")[1:], [
            ("session_refused", None, REPLAYER,
             {"reason": "other-address", "repeated": 7, "window_s": int(REFUSAL_WINDOW_S)}),
        ])
        for record in self.audit.records:
            self.assertNotIn(self.token, json.dumps(record))
            self.assertNotIn(self.sess.csrf, json.dumps(record))

    def test_the_operators_own_requests_and_unknown_tokens_are_not_audited_as_refused(self) -> None:
        self.send("GET", "/api/inventory", OPERATOR)
        self.send("GET", "/api/inventory", REPLAYER, self.headers(cookie=f"{H.COOKIE_PLAIN}=never-issued"))
        self.send("GET", "/api/session", REPLAYER, {"Host": HOST})
        self.assertEqual(self.audit.of("session_refused"), [])

    def test_the_daemon_wires_the_audit(self) -> None:
        app = build_app(parse_settings(""), StaticBackend(lambda user: FakeDevice(user)))
        clock = FakeClock()
        app.audit = Recorder(clock)
        assert isinstance(app.audit, Recorder)
        token, _sess = app.sessions.create(user="operator", backend="fake", device=FakeDevice(), source=OPERATOR)
        self.assertIsNone(app.sessions.get(token, client=REPLAYER))
        self.assertEqual(app.audit.of("session_refused"),
                         [("session_refused", None, REPLAYER, {"reason": "other-address"})])
        app.sessions.close_all()


class OverHttpTests(unittest.TestCase):
    """The real server takes the peer from the socket: the TCP peer address, never a header."""

    def setUp(self) -> None:
        self.clock = FakeClock()
        self.audit = Recorder(self.clock)
        self.app = make_app(StaticBackend(lambda user: FakeDevice(user)), self.clock, audit=self.audit)
        self.app.sessions.on_other_address = lambda client: api.record_session_refused(self.app, client)
        self.srv = LiveServer(self.app)
        self.addCleanup(self.srv.stop)

    def test_a_session_signed_in_elsewhere_is_refused_whatever_the_headers_claim(self) -> None:
        token, _sess = self.app.sessions.create(user="operator", backend="fake", device=FakeDevice(),
                                                source=OPERATOR)
        claims = {"X-Forwarded-For": OPERATOR, "Forwarded": f"for={OPERATOR}", "X-Real-IP": OPERATOR}
        reply = self.srv.get("/api/inventory", f"{H.COOKIE_PLAIN}={token}", headers=claims)
        self.assertEqual((reply.status, json.loads(reply.body)), (401, UNKNOWN_401))
        self.assertEqual(self.audit.of("session_refused"),
                         [("session_refused", None, "127.0.0.1", {"reason": "other-address"})])
        self.assertEqual(self.app.sessions.count(), 1)

    def test_a_session_signed_in_over_the_socket_is_bound_to_its_peer(self) -> None:
        reply, cookie = self.srv.login("operator")
        self.assertEqual(reply.status, 200, reply.body)
        self.assertEqual([s.source for s in self.app.sessions.live()], ["127.0.0.1"])
        token = cookie.split("=", 1)[1]
        self.assertIsNone(self.app.sessions.get(token, client=REPLAYER))
        self.assertEqual(self.srv.get("/api/inventory", cookie, headers={"X-Forwarded-For": REPLAYER}).status, 200)


class StructuralTests(unittest.TestCase):
    """Every session lookup the daemon makes from a request passes that request's ``client``. Leaving
    ``client`` out is already a TypeError (and a mypy error); these check what it is set to."""

    LOOKUPS = ("get", "remove", "ended")

    def is_lookup(self, node: ast.AST) -> bool:
        """A call of ``get``, ``remove`` or ``ended`` on ``<expr>.sessions``, or on anything with a
        request's cookie (``<expr>.cookie()``) as its first argument."""
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in self.LOOKUPS):
            return False
        receiver = node.func.value
        if isinstance(receiver, ast.Attribute) and receiver.attr == "sessions":
            return True
        first = node.args[0] if node.args else None
        return (isinstance(first, ast.Call) and isinstance(first.func, ast.Attribute)
                and first.func.attr == "cookie")

    def test_the_daemon_never_skips_the_check(self) -> None:
        sessions = SRC / "auth" / "sessions.py"
        for path in sorted(SRC.rglob("*.py")):
            if path == sessions:
                continue
            text = path.read_text(encoding="utf-8")
            for name in ("ANY_PEER", "AnyPeer"):
                self.assertNotIn(name, text, f"{path.relative_to(SRC)} names {name}")

    def test_every_lookup_passes_the_requests_client(self) -> None:
        found = []
        for path in sorted(SRC.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
            for node in ast.walk(tree):
                if not self.is_lookup(node):
                    continue
                assert isinstance(node, ast.Call)
                where = f"{path.relative_to(SRC)}:{node.lineno}"
                found.append(where)
                client = [k.value for k in node.keywords if k.arg == "client"]
                self.assertEqual(len(client), 1, f"{where} does not pass client=")
                value = client[0]
                self.assertTrue(isinstance(value, ast.Attribute) and value.attr == "client",
                                f"{where} passes client= something other than the request's client")
        # The guard, read admission, two in _session, _ended_of, sign-in and sign-out.
        self.assertGreaterEqual(len(found), 7, found)


if __name__ == "__main__":
    unittest.main()
