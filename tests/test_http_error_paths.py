"""web/server.py paths no other test reaches: an HTTP/0.9 request line, a handler that raises, and a
connection whose thread cannot be started. Real JWicketServer instances on 127.0.0.1, port 0.

* ``Handler.parse_request``: Python's ``http.server`` takes ``GET /path`` with no version as HTTP/0.9
  and would answer it with a bare body, no status line and no headers (so no CSP). J-Wicket answers
  400 with the full header set instead, on every Python it supports (3.7 on the device).
* ``Handler._handle``: a route that raises gets a 500 whose body says only "internal error"; the
  traceback goes to the diagnostic log (``jwicket.web``), never to the client.
* ``JWicketServer.process_request``: when the standard library cannot hand a connection to a thread,
  the connection slot it took is given back, so failures cannot use up the cap.
"""

from __future__ import annotations

import http.client
import json
import logging
import socket
import threading
import unittest
from typing import Any, Callable, Dict, List, Tuple
from unittest import mock

from helpers import BRANCH, LiveServer, Reply, make_app, parse_raw_response

from jwicket.devserver import FixtureBackend
from jwicket.web import server
from jwicket.web.http import BASE_HEADERS, Request, Response
from jwicket.web.server import JWicketServer, Router

SECRET_DETAIL = "planted-detail-7f3a /var/db/jwicket/jwicket.ini"


def assert_full_headers(case: unittest.TestCase, reply: Reply) -> None:
    for name, value in BASE_HEADERS:  # Content-Security-Policy first among them
        case.assertEqual(reply.headers.get(name.lower()), value, name)
    case.assertEqual(reply.headers.get("server"), "jwicket")
    case.assertTrue(reply.headers.get("content-type", "").startswith("application/json"))
    case.assertEqual(reply.headers.get("content-length"), str(len(reply.body)))


def raw(port: int, data: bytes, timeout: float = 5.0) -> bytes:
    """Send ``data`` and read until the server closes the connection (b"" if it closed at once)."""
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        try:
            sock.sendall(data)
        except (BrokenPipeError, ConnectionResetError):
            return b""  # closed before the request was written
        chunks: List[bytes] = []
        while True:
            try:
                chunk = sock.recv(65536)
            except (ConnectionResetError, socket.timeout):
                break
            if not chunk:
                break
            chunks.append(chunk)
    return b"".join(chunks)


class Serving:
    """A JWicketServer over ``router`` in a daemon thread, stopped by ``close``."""

    def __init__(self, router: Router, **options: Any) -> None:
        settings: Dict[str, Any] = {"max_connections": 4, "socket_timeout_s": 5.0, "max_body_bytes": 8192}
        settings.update(options)
        self.server = JWicketServer(("127.0.0.1", 0), router, tls=None, **settings)
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()

    def get(self, path: str) -> Reply:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
            resp = conn.getresponse()
            return Reply(resp.status, resp.getheaders(), resp.read())
        finally:
            conn.close()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class Http09Tests(unittest.TestCase):
    """server.py Handler.parse_request: a request line without a version."""

    def serve(self, **options: Any) -> LiveServer:
        live = LiveServer(make_app(FixtureBackend(BRANCH)), **options)
        self.addCleanup(live.stop)
        return live

    def test_a_request_line_without_a_version_gets_a_full_400(self) -> None:
        live = self.serve()
        self.assertEqual(live.get("/healthz").status, 200)  # the route itself is fine
        for request in (b"GET /healthz\r\n\r\n", b"GET /\r\n\r\n", b"GET /api/session\r\n\r\n"):
            with self.subTest(request=request):
                data = live.raw(request)
                self.assertTrue(data.startswith(b"HTTP/1.0 400 "), data[:80])
                reply = parse_raw_response(data)
                self.assertEqual(reply.status, 400)
                assert_full_headers(self, reply)
                self.assertEqual(reply.json(), {"error": "HTTP/0.9 is not supported"})

    def test_it_is_refused_before_the_host_check_and_never_served(self) -> None:
        live = self.serve(allowed_hosts=("fw.example.test:8443",))
        reply = parse_raw_response(live.raw(b"GET /healthz\r\n\r\n"))
        self.assertEqual((reply.status, reply.json()), (400, {"error": "HTTP/0.9 is not supported"}))
        assert_full_headers(self, reply)
        # With a version and no Host header, the allowlist answers instead (test_http_server covers it).
        self.assertEqual(parse_raw_response(live.raw(b"GET /healthz HTTP/1.0\r\n\r\n")).status, 421)

    def test_other_methods_without_a_version_also_get_headers(self) -> None:
        live = self.serve()
        reply = parse_raw_response(live.raw(b"POST /api/login\r\n\r\n"))
        self.assertEqual(reply.status, 400)
        assert_full_headers(self, reply)


class HandlerErrorTests(unittest.TestCase):
    """server.py Handler._handle: an exception in a route is a 500 with no detail."""

    def serve(self, routes: Dict[str, Callable[[Request], Response]]) -> Serving:
        router = Router()  # no guard: only public routes are added
        for path, handler in routes.items():
            router.add("GET", path, handler, public=True)
        serving = Serving(router)
        self.addCleanup(serving.close)
        return serving

    def test_a_route_that_raises_gets_a_500_without_the_exception_text(self) -> None:
        def boom(_req: Request) -> Response:
            raise RuntimeError(SECRET_DETAIL)

        def bad_key(_req: Request) -> Response:
            routes: Dict[str, Response] = {}
            return routes[SECRET_DETAIL]  # KeyError, with the planted text as its message

        serving = self.serve({"/boom": boom, "/key": bad_key, "/ok": lambda _r: Response.json(200, {"ok": True})})
        for path, exc_type in (("/boom", "RuntimeError"), ("/key", "KeyError")):
            with self.subTest(path=path), self.assertLogs("jwicket.web", logging.ERROR) as logs:
                reply = serving.get(path)
            self.assertEqual(reply.status, 500)
            self.assertEqual(json.loads(reply.body), {"error": "internal error"})
            assert_full_headers(self, reply)
            sent = reply.body + "".join(f"{k}: {v}\n" for k, v in reply.header_list).encode("latin-1")
            for leaked in (SECRET_DETAIL.split()[0], "Traceback", exc_type, "boom", "server.py"):
                self.assertNotIn(leaked.encode(), sent)
            # The diagnostic log has the whole story: the request and the traceback.
            self.assertEqual(len(logs.records), 1)
            record = logs.records[0]
            self.assertEqual(record.getMessage(), f"unhandled error serving GET {path}")
            self.assertIsNotNone(record.exc_info)
            text = logs.output[0]
            self.assertIn("Traceback", text)
            self.assertIn(exc_type, text)
            self.assertIn(SECRET_DETAIL.split()[0], text)
        self.assertEqual(serving.get("/ok").status, 200)  # the server goes on serving

    def test_a_prefix_route_that_raises_is_the_same_500(self) -> None:
        router = Router()

        def boom(_req: Request, _rest: str) -> Response:
            raise ValueError(SECRET_DETAIL)

        router.add_prefix("GET", "/p/", boom, public=True)
        serving = Serving(router)
        self.addCleanup(serving.close)
        with self.assertLogs("jwicket.web", logging.ERROR) as logs:
            reply = serving.get("/p/anything")
        self.assertEqual((reply.status, json.loads(reply.body)), (500, {"error": "internal error"}))
        self.assertNotIn(b"planted", reply.body)
        self.assertIn("planted", logs.output[0])


def _external(max_connections: int) -> JWicketServer:
    """An external-bind server object that never listens (as test_admission_controls builds one)."""
    with mock.patch.object(server.ThreadingHTTPServer, "__init__", return_value=None):
        return JWicketServer(
            ("192.0.2.1", 8443), Router(), tls=None, max_connections=max_connections, socket_timeout_s=10,
            max_body_bytes=4096,
        )


def _loopback(max_connections: int) -> JWicketServer:
    with mock.patch.object(server.ThreadingHTTPServer, "__init__", return_value=None):
        return JWicketServer(
            ("127.0.0.1", 8443), Router(), tls=None, max_connections=max_connections, socket_timeout_s=10,
            max_body_bytes=4096,
        )


class ThreadStartFailureTests(unittest.TestCase):
    """server.py JWicketServer.process_request: the slot goes back when the thread cannot start."""

    FAILURE = RuntimeError("can't start new thread")

    def fail_start(self) -> Any:
        return mock.patch.object(server.ThreadingHTTPServer, "process_request", side_effect=self.FAILURE)

    def test_the_loopback_slot_is_returned(self) -> None:
        httpd = _loopback(2)
        with self.fail_start():
            for _ in range(5):  # more failures than slots
                with self.assertRaises(RuntimeError) as caught:
                    httpd.process_request(mock.Mock(), ("127.0.0.1", 40000))
                self.assertIs(caught.exception, self.FAILURE)
        # Exactly the configured slots are free again: two can be taken, a third cannot.
        self.assertTrue(httpd._slots.acquire(blocking=False))
        self.assertTrue(httpd._slots.acquire(blocking=False))
        self.assertFalse(httpd._slots.acquire(blocking=False))

    def test_the_external_peer_slot_is_returned(self) -> None:
        httpd = _external(4)
        assert httpd._peer_slots is not None
        with self.fail_start():
            for _ in range(8):
                with self.assertRaises(RuntimeError):
                    httpd.process_request(mock.Mock(), ("198.51.100.7", 40000))
        self.assertEqual(httpd._peer_slots._peers, {})
        for _ in range(3):  # three quarters of four slots for one peer, as before
            self.assertTrue(httpd._peer_slots.acquire("198.51.100.7"))
        self.assertFalse(httpd._peer_slots.acquire("198.51.100.7"))

    def test_a_live_server_keeps_serving_after_failed_thread_starts(self) -> None:
        """With one slot, a leaked slot would leave the next connection waiting CONNECTION_QUEUE_S and
        then closed without an answer."""
        live = LiveServer(make_app(FixtureBackend(BRANCH)), max_connections=1)
        self.addCleanup(live.stop)
        errors: List[Tuple[Any, ...]] = []
        live.server.handle_error = lambda request, address: errors.append(address)  # type: ignore[method-assign]
        real = server.ThreadingHTTPServer.process_request
        failures: List[BaseException] = [RuntimeError("can't start new thread"), RuntimeError("can't start new thread")]

        def flaky(this: Any, request: Any, address: Any) -> None:
            if failures:
                raise failures.pop()
            real(this, request, address)

        with mock.patch.object(server.ThreadingHTTPServer, "process_request", flaky):
            for _ in range(2):
                self.assertEqual(raw(live.port, b"GET /healthz HTTP/1.0\r\n\r\n"), b"")  # closed, no answer
            data = raw(live.port, f"GET /healthz HTTP/1.0\r\nHost: {live.host}\r\n\r\n".encode(), timeout=10)
        self.assertEqual(len(errors), 2)
        reply = parse_raw_response(data)
        self.assertEqual((reply.status, reply.json()), (200, {"status": "ok"}))


if __name__ == "__main__":
    unittest.main()
