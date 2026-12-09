"""Every route needs a signed-in session unless it is added as public (architecture section 15, gap 4).

These tests walk the router that the daemon serves instead of listing the protected paths by hand, so
a route added later is covered without anyone remembering to add it here.
"""

from __future__ import annotations

import json
import unittest
from typing import Dict, List, Optional, Tuple

from helpers import BRANCH, make_app

from jwicket import api
from jwicket.devserver import FixtureBackend
from jwicket.web import http as H
from jwicket.web.server import Router

# The only routes that answer without a session. Adding one is a security decision: change this set
# in the same commit, so the review sees it.
PUBLIC = {
    ("GET", "/", False),
    ("GET", "/static/", True),
    ("GET", "/healthz", False),
    ("GET", "/api/session", False),
    ("POST", "/api/login", False),
    ("POST", "/api/logout", False),
}


def request(method: str, path: str, headers: Optional[Dict[str, str]] = None) -> H.Request:
    return H.Request(method=method, path=path, query={}, headers=headers or {}, client="127.0.0.1", tls=False)


def body(resp: H.Response) -> Dict[str, object]:
    return json.loads(resp.body)


class DaemonRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = make_app(FixtureBackend(BRANCH))
        self.router = api.build_router(self.app)

    def routes(self) -> List[Tuple[str, str, bool, bool]]:
        return self.router.routes()

    def test_public_routes_are_exactly_the_known_set(self) -> None:
        public = {(m, p, prefix) for (m, p, prefix, pub) in self.routes() if pub}
        self.assertEqual(public, PUBLIC)

    def test_there_are_protected_routes(self) -> None:
        protected = [r for r in self.routes() if not r[3]]
        self.assertGreaterEqual(len(protected), 6, protected)

    def test_every_protected_route_refuses_without_a_cookie(self) -> None:
        for method, path, prefix, public in self.routes():
            if public:
                continue
            target = path + "x" if prefix else path
            with self.subTest(route=f"{method} {target}"):
                resp = self.router.dispatch(request(method, target))
                self.assertEqual(resp.status, 401)
                self.assertEqual(body(resp).get("reason"), "none")

    def test_every_protected_route_refuses_an_unknown_cookie(self) -> None:
        cookie = f"{H.COOKIE_PLAIN}=not-a-session"
        for method, path, prefix, public in self.routes():
            if public:
                continue
            target = path + "x" if prefix else path
            with self.subTest(route=f"{method} {target}"):
                resp = self.router.dispatch(request(method, target, {"Cookie": cookie}))
                self.assertEqual(resp.status, 401)
                self.assertEqual(body(resp).get("reason"), "unknown")

    def test_a_new_route_without_its_own_check_is_still_refused(self) -> None:
        ran: List[str] = []

        def forgetful(_req: H.Request) -> H.Response:
            ran.append("ran")
            return H.Response.json(200, {"secret": True})

        self.router.add("GET", "/api/new-read", forgetful)
        resp = self.router.dispatch(request("GET", "/api/new-read"))
        self.assertEqual(resp.status, 401)
        self.assertEqual(ran, [])

    def test_public_routes_answer_without_a_cookie(self) -> None:
        self.assertEqual(self.router.dispatch(request("GET", "/healthz")).status, 200)
        resp = self.router.dispatch(request("GET", "/api/session"))
        self.assertEqual(resp.status, 200)
        self.assertIs(body(resp).get("authenticated"), False)


class GuardTests(unittest.TestCase):
    def test_router_without_a_guard_refuses_protected_routes(self) -> None:
        router = Router()
        ran: List[str] = []
        router.add("GET", "/p", lambda _r: ran.append("p") or H.Response.json(200, {}))
        router.add_prefix("GET", "/pre/", lambda _r, _rest: ran.append("pre") or H.Response.json(200, {}))
        with self.assertLogs("jwicket.web", level="ERROR"):
            self.assertEqual(router.dispatch(request("GET", "/p")).status, 500)
            self.assertEqual(router.dispatch(request("GET", "/pre/x")).status, 500)
        self.assertEqual(ran, [])

    def test_guard_lets_through_or_answers(self) -> None:
        allow = {"yes": True}
        router = Router(guard=lambda _r: None if allow["yes"] else H.Response.error(401, "no"))
        router.add("GET", "/p", lambda _r: H.Response.json(200, {"ok": 1}))
        self.assertEqual(router.dispatch(request("GET", "/p")).status, 200)
        allow["yes"] = False
        self.assertEqual(router.dispatch(request("GET", "/p")).status, 401)

    def test_guard_is_not_called_for_public_routes_or_unknown_paths(self) -> None:
        calls: List[str] = []

        def guard(req: H.Request) -> Optional[H.Response]:
            calls.append(req.path)
            return H.Response.error(401, "no")

        router = Router(guard=guard)
        router.add("GET", "/open", lambda _r: H.Response.json(200, {}), public=True)
        router.add("POST", "/closed", lambda _r: H.Response.json(200, {}))
        self.assertEqual(router.dispatch(request("GET", "/open")).status, 200)
        self.assertEqual(router.dispatch(request("GET", "/nowhere")).status, 404)
        self.assertEqual(router.dispatch(request("GET", "/closed")).status, 405)
        self.assertEqual(calls, [])

    def test_guard_leaves_the_idle_clock_alone(self) -> None:
        app = make_app(FixtureBackend(BRANCH))
        seen: List[bool] = []
        real_get = app.sessions.get

        def spy(token: Optional[str], *, client: Optional[str] = None, touch: bool = True) -> object:
            seen.append(touch)
            return real_get(token, client=client, touch=touch)

        app.sessions.get = spy  # type: ignore[method-assign]
        api.signed_in_guard(app)(request("GET", "/api/health", {"Cookie": f"{H.COOKIE_PLAIN}=x"}))
        self.assertEqual(seen, [False])


if __name__ == "__main__":
    unittest.main()
