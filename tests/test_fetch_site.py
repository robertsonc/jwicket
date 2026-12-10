"""Requests from another site or another port of this host, and the CSRF token on every signed-in route
(architecture section 15, gap 8).

Cookies are not isolated by port, and ``SameSite=Strict`` treats another port of the same host (J-Web
on 443, say) as the same site, so the browser sends the J-Wicket cookie with that page's requests. Two
checks keep such a page from reading through the operator's session or keeping it alive:

* every ``/api/`` route, public ones included, refuses a request whose ``Sec-Fetch-Site`` is not
  ``same-origin`` or ``none`` (403, ``reason: fetch-site``) before its session is looked up;
* every signed-in route needs the session's CSRF token, GETs included (403, ``reason: csrf``), and
  only a request that carries it refreshes the idle clock.

Like ``test_route_auth.py``, the router tests walk the routes the daemon serves.
"""

from __future__ import annotations

import json
import unittest
from typing import Any, Dict, List, Optional, Tuple

from helpers import BRANCH, FakeClock, FakeDevice, LiveServer, StaticBackend, csrf_token, make_app

from jwicket import api
from jwicket.auth.sessions import ANY_PEER
from jwicket.devserver import FixtureBackend
from jwicket.logs import AuditTrail
from jwicket.web import http as H

HOST = "127.0.0.1:9443"
REFUSED_SITES = ("same-site", "cross-site", "SAME-SITE", " cross-site ", "", "nested-navigate")
ALLOWED_SITES = ("same-origin", "none", "Same-Origin", " none ", None)


class AuditRecorder(AuditTrail):
    def __init__(self) -> None:
        super().__init__(None)
        self.records: List[Tuple[str, Optional[str], str, Dict[str, Any]]] = []

    def record(self, event: str, *, user: Optional[str], source: str, **fields: Any) -> None:
        self.records.append((event, user, source, fields))


def request(method: str, path: str, headers: Optional[Dict[str, str]] = None, body: bytes = b"") -> H.Request:
    return H.Request(method=method, path=path, query={}, headers=headers or {}, client="127.0.0.1", tls=False,
                     body=body)


def body(resp: H.Response) -> Dict[str, Any]:
    data = json.loads(resp.body)
    assert isinstance(data, dict)
    return data


class RouterCase(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.audit = AuditRecorder()
        self.backend = StaticBackend(lambda user: FakeDevice(user))
        self.app = make_app(self.backend, self.clock, audit=self.audit)
        self.router = api.build_router(self.app)
        self.device = FakeDevice("operator")
        self.token, self.sess = self.app.sessions.create(
            user="operator", backend="fake", device=self.device, source="127.0.0.1")  # fmt: skip
        self.cookie = f"{H.COOKIE_PLAIN}={self.token}"

    def headers(self, site: Optional[str] = None, *, csrf: Optional[str] = "", cookie: bool = True,
                **extra: str) -> Dict[str, str]:
        """Request headers: the live cookie and its token by default; ``csrf=None`` sends no token."""
        out: Dict[str, str] = {"Host": HOST}
        if cookie:
            out["Cookie"] = self.cookie
        token = self.sess.csrf if csrf == "" else csrf
        if token is not None:
            out["X-CSRF-Token"] = token
        if site is not None:
            out["Sec-Fetch-Site"] = site
        out.update(extra)
        return out

    def api_routes(self, *, public: Optional[bool] = None) -> List[Tuple[str, str]]:
        found = []
        for method, path, prefix, is_public in self.router.routes():
            if not path.startswith("/api/") or (public is not None and is_public != public):
                continue
            found.append((method, path + "x" if prefix else path))
        return found


class FetchSiteTests(RouterCase):
    def test_every_api_route_refuses_another_site_or_port_before_any_session_lookup(self) -> None:
        looked_up: List[str] = []
        real_get, real_ended = self.app.sessions.get, self.app.sessions.ended

        def spy_get(token: Optional[str], *, touch: bool = True) -> Any:
            looked_up.append("get")
            return real_get(token, touch=touch)

        def spy_ended(token: Optional[str]) -> Any:
            looked_up.append("ended")
            return real_ended(token)

        self.app.sessions.get = spy_get  # type: ignore[method-assign]
        self.app.sessions.ended = spy_ended  # type: ignore[method-assign]
        routes = self.api_routes()
        self.assertIn(("GET", "/api/session"), routes)
        self.assertIn(("POST", "/api/login"), routes)
        self.assertIn(("GET", "/api/inventory"), routes)
        seen = self.sess.last_seen
        self.clock.advance(60)
        for method, path in routes:
            for site in REFUSED_SITES:
                with self.subTest(route=f"{method} {path}", site=site):
                    resp = self.router.dispatch(request(method, path, self.headers(site, Origin=f"http://{HOST}")))
                    self.assertEqual(resp.status, 403)
                    self.assertEqual(body(resp)["reason"], "fetch-site")
        self.assertEqual(looked_up, [])
        self.assertEqual(self.device.calls, [])
        self.assertEqual(self.sess.last_seen, seen)
        self.assertEqual(self.backend.opened, [])
        self.assertEqual(self.app.sessions.count(), 1)

    def test_same_origin_none_and_no_header_pass(self) -> None:
        guard = api.signed_in_guard(self.app)
        for site in ALLOWED_SITES:
            with self.subTest(site=site):
                self.assertIsNone(guard(request("GET", "/api/inventory", self.headers(site))))
                resp = self.router.dispatch(request("GET", "/api/session", self.headers(site)))
                self.assertEqual(resp.status, 200)
                self.assertIs(body(resp)["authenticated"], True)
                resp = self.router.dispatch(request("GET", "/api/health", self.headers(site)))
                self.assertEqual(resp.status, 200, resp.body)
                self.clock.advance(30)  # past the health read floor
        resp = self.router.dispatch(request("GET", "/api/session", {"Sec-Fetch-Site": "same-origin"}))
        self.assertEqual((resp.status, body(resp)["authenticated"]), (200, False))

    def test_sign_in_passes_from_this_origin(self) -> None:
        for site in ("same-origin", None):
            with self.subTest(site=site):
                headers = {"Host": HOST, "Origin": f"http://{HOST}", "Content-Type": "application/json"}
                if site is not None:
                    headers["Sec-Fetch-Site"] = site
                resp = self.router.dispatch(request("POST", "/api/login", headers,
                                                    json.dumps({"username": "admin", "password": "x"}).encode()))
                self.assertEqual(resp.status, 200, resp.body)

    def test_cross_site_sign_in_is_audited_as_cross_origin_and_never_reaches_junos(self) -> None:
        headers = {"Host": HOST, "Origin": f"http://{HOST}", "Content-Type": "application/json",
                   "Sec-Fetch-Site": "same-site"}
        resp = self.router.dispatch(request("POST", "/api/login", headers,
                                            json.dumps({"username": "admin", "password": "x"}).encode()))
        self.assertEqual((resp.status, body(resp)["reason"]), (403, "fetch-site"))
        self.assertFalse(any(name.lower() == "set-cookie" for name, _v in resp.headers))
        self.assertEqual(self.backend.opened, [])
        self.assertEqual(self.audit.records, [("login_refused", None, "127.0.0.1", {"reason": "cross-origin"})])

    def test_the_page_and_its_assets_are_not_checked(self) -> None:
        # A link from another site to J-Wicket's page is a cross-site navigation, and must still work.
        for path in ("/", "/healthz"):
            with self.subTest(path=path):
                resp = self.router.dispatch(request("GET", path, {"Sec-Fetch-Site": "cross-site"}))
                self.assertEqual(resp.status, 200)


class CsrfTokenTests(RouterCase):
    def test_every_signed_in_route_needs_the_token(self) -> None:
        _other_token, other = self.app.sessions.create(
            user="second", backend="fake", device=FakeDevice("second"), source="127.0.0.1")  # fmt: skip
        protected = self.api_routes(public=False)
        self.assertGreaterEqual(len(protected), 6, protected)
        seen = self.sess.last_seen
        self.clock.advance(60)
        for method, path in protected:
            for label, token in (("no token", None), ("empty", "   "), ("wrong", "not-the-token"),
                                 ("another session's", other.csrf), ("with a suffix", self.sess.csrf + "x")):
                with self.subTest(route=f"{method} {path}", token=label):
                    resp = self.router.dispatch(request(method, path, self.headers(csrf=token)))
                    self.assertEqual(resp.status, 403)
                    self.assertEqual(body(resp), {"error": "missing or wrong CSRF token", "reason": "csrf"})
        self.assertEqual(self.device.calls, [])
        self.assertEqual(self.sess.last_seen, seen, "a refused request does not refresh the idle clock")

    def test_the_session_check_comes_first(self) -> None:
        for method, path in self.api_routes(public=False):
            with self.subTest(route=f"{method} {path}"):
                no_cookie = self.router.dispatch(request(method, path, self.headers(csrf="wrong", cookie=False)))
                self.assertEqual((no_cookie.status, body(no_cookie)["reason"]), (401, "none"))
                unknown = {"Cookie": f"{H.COOKIE_PLAIN}=not-a-session", "X-CSRF-Token": self.sess.csrf}
                resp = self.router.dispatch(request(method, path, unknown))
                self.assertEqual((resp.status, body(resp)["reason"]), (401, "unknown"))
        self.app.sessions.remove(self.token, client=ANY_PEER)
        resp = self.router.dispatch(request("GET", "/api/inventory", self.headers(csrf=None)))
        self.assertEqual((resp.status, body(resp)["reason"]), (401, "signed-out"))

    def test_an_idle_session_gets_its_401_without_the_token(self) -> None:
        self.clock.advance(901)
        resp = self.router.dispatch(request("GET", "/api/sessions", self.headers(csrf=None)))
        self.assertEqual((resp.status, body(resp)["reason"]), (401, "idle"))

    def test_the_token_lets_the_read_through_and_refreshes_the_idle_clock(self) -> None:
        self.clock.advance(60)
        resp = self.router.dispatch(request("GET", "/api/inventory", self.headers()))
        self.assertEqual(resp.status, 200, resp.body)
        self.assertNotEqual(self.device.calls, [])
        self.assertEqual(self.sess.last_seen, self.clock.now)


class SessionEndpointTests(RouterCase):
    """``GET /api/session`` answers without the token, but refreshes the idle clock only with it."""

    def session(self, headers: Dict[str, str]) -> Dict[str, Any]:
        resp = self.router.dispatch(request("GET", "/api/session", headers))
        self.assertEqual(resp.status, 200)
        return body(resp)

    def test_without_the_token_it_answers_and_leaves_the_idle_clock(self) -> None:
        signed_in_at = self.sess.last_seen
        for label, token in (("no token", None), ("wrong", "not-the-token")):
            with self.subTest(token=label):
                self.clock.advance(60)
                data = self.session(self.headers(csrf=token))
                self.assertEqual((data["authenticated"], data["user"]), (True, "operator"))
                self.assertEqual(data["csrf"], self.sess.csrf)
                self.assertEqual(self.sess.last_seen, signed_in_at)

    def test_with_the_token_it_refreshes_the_idle_clock_unless_background(self) -> None:
        self.clock.advance(60)
        self.session(self.headers(**{"X-JWicket-Background": "1"}))
        self.assertNotEqual(self.sess.last_seen, self.clock.now)
        self.session(self.headers())
        self.assertEqual(self.sess.last_seen, self.clock.now)

    def test_a_page_holding_only_the_cookie_cannot_keep_the_session_alive(self) -> None:
        for _ in range(4):
            self.clock.advance(300)
            self.session(self.headers(csrf=None))
        self.clock.advance(1)  # 1201 s after sign-in, past the 900 s idle limit
        data = self.session(self.headers())
        self.assertEqual((data["authenticated"], data["ended"]["reason"]), (False, "idle"))

    def test_a_sign_out_refused_for_its_token_leaves_the_idle_clock(self) -> None:
        signed_in_at = self.sess.last_seen
        self.clock.advance(60)
        headers = self.headers(csrf=None, Origin=f"http://{HOST}", **{"Content-Type": "application/json"})
        resp = self.router.dispatch(request("POST", "/api/logout", headers, b"{}"))
        self.assertEqual((resp.status, body(resp)["reason"]), (403, "csrf"))
        self.assertEqual(self.sess.last_seen, signed_in_at)
        self.assertEqual(self.app.sessions.count(), 1)


class OverHttpTests(unittest.TestCase):
    """The same rules through the real server, whose header lookups ignore the case of the name."""

    def setUp(self) -> None:
        self.clock = FakeClock()
        self.app = make_app(FixtureBackend(BRANCH), self.clock)
        self.srv = LiveServer(self.app)
        self.addCleanup(self.srv.stop)

    def test_header_names_in_any_case(self) -> None:
        _reply, cookie = self.srv.login("admin")
        for name in ("Sec-Fetch-Site", "sec-fetch-site", "SEC-FETCH-SITE"):
            with self.subTest(name=name):
                for path in ("/api/session", "/api/health"):
                    reply = self.srv.get(path, cookie, headers={name: "same-site"})
                    self.assertEqual((reply.status, reply.json()["reason"]), (403, "fetch-site"))
        reply = self.srv.get("/api/health", cookie, csrf="", headers={"x-csrf-token": csrf_token(self.app, cookie)})
        self.assertEqual(reply.status, 200)

    def test_cookie_only_reads_are_refused_and_do_not_keep_the_session(self) -> None:
        reply, cookie = self.srv.login("admin")
        self.assertEqual(reply.status, 200)
        self.clock.advance(600)
        refused = self.srv.get("/api/inventory", cookie, csrf="")
        self.assertEqual((refused.status, refused.json()["reason"]), (403, "csrf"))
        self.assertTrue(self.srv.get("/api/session", cookie, csrf="").json()["authenticated"])
        self.clock.advance(301)  # 901 s after the sign-in, the last request that carried the token
        expired = self.srv.get("/api/inventory", cookie)
        self.assertEqual((expired.status, expired.json()["reason"]), (401, "idle"))

    def test_the_token_from_sign_in_is_the_one_reads_need(self) -> None:
        reply, cookie = self.srv.login("admin")
        token = reply.json()["csrf"]
        self.assertEqual(self.srv.get("/api/inventory", cookie, csrf=token).status, 200)
        self.assertEqual(self.srv.get("/api/session", cookie, csrf="").json()["csrf"], token)


if __name__ == "__main__":
    unittest.main()
