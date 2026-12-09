"""Pre-authentication bounds: what a client without a session can make J-Wicket write or do.

* The diagnostic log: request data in a line is clipped, so one request writes a line of a few
  hundred bytes, not one of up to 64 KB (a 16 KiB request line of control bytes, each escaped to
  four characters). The clip counts bytes as the UTF-8 log file holds them, so bytes 0xA0 to 0xFF,
  which are not escaped but take two bytes each, are bounded too.
* The audit trail cannot share the diagnostic log's file, which any client can rotate.
* A JSON body nested too deeply for the parser is a 400, not a 500 with a traceback at ERROR.
* The Content-Security-Policy forbids creating any Trusted Types policy.
"""

from __future__ import annotations

import io
import logging
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import List

from helpers import BRANCH, LiveServer, make_app, parse_raw_response, wait_until

from jwicket import resources
from jwicket.devserver import FixtureBackend
from jwicket.logs import (
    MAX_LOGGED_REQUEST,
    PrivateRotatingFileHandler,
    clip_request_text,
    escape_controls,
    escape_handlers,
)
from jwicket.resources import STATIC_DIR
from jwicket.settings import (
    ConfigError,
    LogSettings,
    _check_separate_log_files,
    check_log_paths,
    parse_settings,
)
from jwicket.web.http import CSP, Request, Response
from jwicket.web.server import JWicketServer, Router

# The daemon's format (logs.setup_logging).
DAEMON_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
# "A few hundred bytes": the timestamp, level, logger name, an IPv4 client, the clipped request line
# with its marker, and the status come to at most 335 bytes in UTF-8, whatever bytes the request
# line holds.
MAX_LINE_BYTES = 400
# The same from 127.0.0.1: 23 + 1 + 4 + 1 + 11 + 1 + 9 + 1 before the quoted request line, at most
# 1 + 256 + 14 + 1 for it, and 6 for " 400 -".
MAX_LOCAL_LINE_BYTES = 329
# The longest marker a request under the 16 KiB head cap can get.
MAX_MARKER = len("[+16384 bytes]")


def raw_get(port: int, path: str) -> int:
    """The status of a GET sent as raw bytes (``path`` is not quoted or checked)."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(f"GET {path} HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("ascii"))
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    return parse_raw_response(b"".join(chunks)).status


def json_request(body: bytes) -> Request:
    return Request(method="POST", path="/api/login", query={}, headers={"Content-Type": "application/json"},
                   client="192.0.2.1", tls=False, body=body)


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: List[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class CapturedLog:
    """Lines of one logger formatted and escaped as the daemon's handlers write them, and its records."""

    def __init__(self, case: unittest.TestCase, name: str, level: int = logging.INFO) -> None:
        self.stream = io.StringIO()
        handler = logging.StreamHandler(self.stream)
        handler.setFormatter(logging.Formatter(DAEMON_FORMAT))
        escape_handlers([handler])
        self.records = _Records()
        logger = logging.getLogger(name)
        before = logger.level
        logger.setLevel(level)
        logger.addHandler(handler)
        logger.addHandler(self.records)
        case.addCleanup(logger.setLevel, before)
        case.addCleanup(logger.removeHandler, handler)
        case.addCleanup(logger.removeHandler, self.records)

    def lines(self) -> List[str]:
        return self.stream.getvalue().splitlines()


class ClipRequestTextTests(unittest.TestCase):
    def test_short_text_is_unchanged(self) -> None:
        for text in ("", "GET /healthz HTTP/1.0", "a" * MAX_LOGGED_REQUEST, "\x80" * (MAX_LOGGED_REQUEST // 4),
                     "\xff" * (MAX_LOGGED_REQUEST // 2)):
            with self.subTest(length=len(text)):
                self.assertEqual(clip_request_text(text), text)

    def test_long_text_is_cut_with_the_count_of_bytes_left_out(self) -> None:
        self.assertEqual(clip_request_text("a" * 16000), "a" * 256 + "[+15744 bytes]")
        # Each 0x80 is escaped to four characters, so 64 of them fill the 256.
        self.assertEqual(clip_request_text("\x80" * 16000), "\x80" * 64 + "[+15936 bytes]")
        # 0xA0 to 0xFF are not escaped, but each takes two bytes in the UTF-8 log file.
        self.assertEqual(clip_request_text("\xff" * 16000), "\xff" * 128 + "[+15872 bytes]")
        self.assertEqual(clip_request_text("\xa0" * 16000), "\xa0" * 128 + "[+15872 bytes]")
        self.assertEqual(clip_request_text("abcdef", 4), "abcd[+2 bytes]")

    def test_an_escape_is_never_split(self) -> None:
        # 254 plain characters leave room for two more, not for half of a four-character escape.
        self.assertEqual(clip_request_text("a" * 254 + "\x1b" + "b" * 10), "a" * 254 + "[+11 bytes]")
        self.assertEqual(clip_request_text("a" * 252 + "\x1b" + "b" * 10), "a" * 252 + "\x1b[+10 bytes]")

    def test_a_character_is_never_split(self) -> None:
        # 255 plain characters leave room for one more byte, not for a two-byte character.
        self.assertEqual(clip_request_text("a" * 255 + "\xff" + "b"), "a" * 255 + "[+2 bytes]")
        self.assertEqual(clip_request_text("a" * 254 + "\xff" + "b"), "a" * 254 + "\xff[+1 bytes]")
        self.assertEqual(clip_request_text("a" * 254 + "\u2028" + "b"), "a" * 254 + "[+2 bytes]")

    def test_written_size_is_bounded_whatever_the_input(self) -> None:
        samples = ["\\" * 16000, "\x00\x7f\x9f" * 5000, "x\x85" * 8000, "\u2028" * 16000, "a\x1b[2J" * 3000,
                   "\xff" * 16000, "a\xa0\xc3" * 5000, "\U0001f600" * 4000, "\udcff" * 4000]
        for text in samples:
            with self.subTest(sample=ascii(text[:3])):
                written = escape_controls(clip_request_text(text))
                # As the UTF-8 log file writes it; a lone surrogate as standard error writes it.
                self.assertLessEqual(len(written.encode("utf-8", "backslashreplace")),
                                     MAX_LOGGED_REQUEST + MAX_MARKER)
                self.assertTrue(written.endswith(" bytes]"))


class AccessLogBoundTests(unittest.TestCase):
    """Every response writes one INFO line on ``jwicket.web``; the request line in it is clipped."""

    def setUp(self) -> None:
        resources.reset_cache()
        self.log = CapturedLog(self, "jwicket.web")
        self.srv = LiveServer(make_app(FixtureBackend(BRANCH)))
        self.addCleanup(self.srv.stop)

    def line_for(self, marker: str) -> str:
        self.assertTrue(wait_until(lambda: any(marker in line for line in self.log.lines())),
                        [line[:120] for line in self.log.lines()])
        found = [line for line in self.log.lines() if marker in line]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_a_16000_byte_request_line_of_control_bytes_writes_a_short_line(self) -> None:
        reply = parse_raw_response(self.srv.raw(b"\x80" * 16000 + b"\r\n\r\n"))
        self.assertEqual(reply.status, 400)
        line = self.line_for("[+15936 bytes]")
        self.assertLessEqual(len(line.encode("utf-8")), MAX_LINE_BYTES)
        self.assertIn('"' + "\\x80" * 64 + '[+15936 bytes]" 400 -', line)
        self.assertNotIn("\x80", line)

    def test_a_16000_byte_request_line_of_high_bytes_writes_a_short_line(self) -> None:
        # 0xFF is not escaped: the line holds U+00FF, which the UTF-8 log file writes as two bytes.
        reply = parse_raw_response(self.srv.raw(b"\xff" * 16000 + b"\r\n\r\n"))
        self.assertEqual(reply.status, 400)
        line = self.line_for("[+15872 bytes]")
        self.assertLessEqual(len(line.encode("utf-8")), MAX_LOCAL_LINE_BYTES)
        self.assertIn('"' + "\xff" * 128 + '[+15872 bytes]" 400 -', line)

    def test_a_long_path_keeps_the_status(self) -> None:
        path = "/" + "a" * 15900
        reply = parse_raw_response(self.srv.raw(
            f"GET {path} HTTP/1.0\r\nHost: {self.srv.host}\r\n\r\n".encode("ascii")))
        self.assertEqual(reply.status, 404)
        line = self.line_for("[+")
        self.assertLessEqual(len(line.encode("utf-8")), MAX_LINE_BYTES)
        self.assertIn('"GET /' + "a" * 251 + '[+', line)
        self.assertTrue(line.endswith(" bytes]\" 404 -"), line)

    def test_an_ordinary_request_line_is_logged_whole(self) -> None:
        self.assertEqual(self.srv.get("/healthz").status, 200)
        line = self.line_for("/healthz")
        self.assertIn('127.0.0.1 "GET /healthz HTTP/1.1" 200 -', line)
        self.assertNotIn("[+", line)


class DiagnosticLogFileBytesTests(unittest.TestCase):
    """What the daemon's diagnostic log file gains per hostile request, in bytes on disk."""

    REQUEST_LINES = (
        b"\x80" * 16000,  # escaped to four characters each
        b"\xff" * 16000,  # not escaped, two bytes each in UTF-8
        b"\xc3" * 16000,
        b"\xc3\xbf" * 8000,  # UTF-8 for U+00FF, read as ISO-8859-1: two characters of two bytes
        b"GET /" + b"\xff" * 15900 + b" HTTP/1.0",
        b"GET /" + b"a" * 15900 + b" HTTP/1.0",
    )

    def setUp(self) -> None:
        resources.reset_cache()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "jwicket.log"
        # The daemon's file handler (logs.setup_logging): UTF-8, the daemon's format, escaped.
        handler = PrivateRotatingFileHandler(self.path, max_bytes=10_000_000, backups=1)
        self.addCleanup(handler.close)
        handler.setFormatter(logging.Formatter(DAEMON_FORMAT))
        escape_handlers([handler])
        logger = logging.getLogger("jwicket.web")
        self.addCleanup(logger.setLevel, logger.level)
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        self.srv = LiveServer(make_app(FixtureBackend(BRANCH)))
        self.addCleanup(self.srv.stop)

    def test_each_request_adds_one_line_of_at_most_329_bytes(self) -> None:
        for request_line in self.REQUEST_LINES:
            self.srv.raw(request_line + b"\r\n\r\n")
        expected = len(self.REQUEST_LINES)
        self.assertTrue(wait_until(lambda: self.path.read_bytes().count(b"\n") >= expected))
        written = self.path.read_bytes().splitlines()
        self.assertEqual(len(written), expected, [line[:80] for line in written])
        for line in written:
            with self.subTest(line=line[:80]):
                self.assertLessEqual(len(line), MAX_LOCAL_LINE_BYTES)
                self.assertTrue(line.endswith(b" -"), line[-40:])


class ErrorLogBoundTests(unittest.TestCase):
    """The path in the unhandled-error and missing-guard lines is clipped too."""

    def setUp(self) -> None:
        def boom(req: Request, rest: str) -> Response:
            raise RuntimeError("handler failed")

        router = Router()  # no guard: protected routes are refused with an ERROR line
        router.add_prefix("GET", "/boom/", boom, public=True)
        router.add_prefix("GET", "/guarded/", lambda req, rest: Response.json(200, {}))
        self.server = JWicketServer(("127.0.0.1", 0), router, tls=None, max_connections=4, socket_timeout_s=5.0,
                                    max_body_bytes=8192)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.log = CapturedLog(self, "jwicket.web")

    def get(self, path: str) -> int:
        return raw_get(int(self.server.server_address[1]), path)

    def error_message(self, start: str) -> str:
        def found() -> List[str]:
            return [r.getMessage() for r in self.log.records.records
                    if r.levelno >= logging.ERROR and r.getMessage().startswith(start)]

        self.assertTrue(wait_until(lambda: bool(found())))
        return found()[0]

    def test_unhandled_error_line_clips_the_path(self) -> None:
        self.assertEqual(self.get("/boom/" + "b" * 15000), 500)
        message = self.error_message("unhandled error serving GET ")
        self.assertEqual(message, "unhandled error serving GET /boom/" + "b" * 250 + "[+14750 bytes]")

    def test_missing_guard_line_clips_the_path(self) -> None:
        self.assertEqual(self.get("/guarded/" + "c" * 15000), 500)
        message = self.error_message("route GET ")
        self.assertIn("/guarded/" + "c" * 247 + "[+14753 bytes]", message)
        self.assertLessEqual(len(message), 120 + MAX_LOGGED_REQUEST + MAX_MARKER)


INI_SERVER = "[server]\n[auth]\n"
LOG_DIR = "/var/db/jwicket"


def log_ini(**keys: str) -> str:
    return INI_SERVER + "[log]\n" + "".join(f"{k} = {v}\n" for k, v in keys.items())


class SeparateLogFilesTests(unittest.TestCase):
    def test_file_without_audit_file_refuses_the_start(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            parse_settings(log_ini(file=f"{LOG_DIR}/jwicket.log"))
        message = str(ctx.exception)
        self.assertIn("[log] file", message)
        self.assertIn("[log] audit_file", message)
        self.assertIn("any client", message)
        self.assertIn("rotate", message)

    def test_separate_files_load(self) -> None:
        # The installer's and the lab procedure's settings (tools/jwicket_install/plan.py, docs/deploy-lab.md).
        got = parse_settings(log_ini(file=f"{LOG_DIR}/jwicket.log", audit_file=f"{LOG_DIR}/audit.jsonl"))
        self.assertEqual(got.log.file, Path(f"{LOG_DIR}/jwicket.log"))
        self.assertEqual(got.log.audit_file, Path(f"{LOG_DIR}/audit.jsonl"))
        for keys in ({}, {"audit_file": f"{LOG_DIR}/audit.jsonl"},
                     {"file": f"{LOG_DIR}/jwicket.log", "audit_file": f"{LOG_DIR}/jwicket.log1"},
                     {"file": f"{LOG_DIR}/jwicket.log", "audit_file": f"{LOG_DIR}/jwicket.log.old"},
                     {"file": f"{LOG_DIR}/jwicket.log", "audit_file": "/var/db/other/jwicket.log"}):
            with self.subTest(keys=keys):
                parse_settings(log_ini(**keys))

    def test_one_file_or_a_rotated_copy_refuses_the_start(self) -> None:
        for diagnostic, audit in (
            ("jwicket.log", "jwicket.log"),
            ("jwicket.log", "jwicket.log.1"),
            ("jwicket.log.3", "jwicket.log"),
            ("x.log", "x.log.20"),
        ):
            for spelt in (f"{LOG_DIR}/{audit}", f"{LOG_DIR}//./{audit}"):
                with self.subTest(file=diagnostic, audit_file=spelt), self.assertRaises(ConfigError) as ctx:
                    parse_settings(log_ini(file=f"{LOG_DIR}/{diagnostic}", audit_file=spelt))
                message = str(ctx.exception)
                self.assertIn("[log] file", message)
                self.assertIn("[log] audit_file", message)
                self.assertIn("any client", message)

    def test_startup_check_compares_the_files_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            directory.chmod(0o700)
            check_log_paths(LogSettings(file=directory / "a.log", audit_file=directory / "audit.jsonl"))
            for audit in ("a.log", "a.log.2"):
                with self.subTest(audit=audit), self.assertRaises(ConfigError):
                    check_log_paths(LogSettings(file=directory / "a.log", audit_file=directory / audit))
            self.assertFalse((directory / "a.log").exists())  # still a check only: nothing created

    def test_a_directory_reached_through_a_link_is_the_same_directory(self) -> None:
        # check_log_paths follows only a link owned by root; the comparison itself resolves any link.
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real"
            real.mkdir(mode=0o700)
            alias = Path(tmp) / "alias"
            alias.symlink_to(real)
            _check_separate_log_files(real / "a.log", alias / "b.log")
            for name in ("a.log", "a.log.1"):
                with self.subTest(name=name), self.assertRaises(ConfigError):
                    _check_separate_log_files(real / "a.log", alias / name)
            (real / "a.log").touch(mode=0o600)
            (real / "b.log").touch(mode=0o600)
            _check_separate_log_files(real / "a.log", alias / "b.log")


class NestedJsonTests(unittest.TestCase):
    def test_deep_nesting_is_a_value_error(self) -> None:
        # On Python 3.7 to 3.11 these exceed the parser's recursion limit, and the first two fit in the
        # default 8 KiB body cap. Python 3.12 and later give the C parser a higher limit of its own,
        # so there they are truncated JSON (the first two) or an array, refused as not an object.
        for body in (b"[" * 8000, b'{"a":' * 1600, b"[" * 8000 + b"]" * 8000):
            with self.subTest(body=body[:8]), self.assertRaises(ValueError) as ctx:
                json_request(body).json()
            self.assertNotIsInstance(ctx.exception, RecursionError)
            if sys.version_info < (3, 12):
                self.assertIsInstance(ctx.exception.__cause__, RecursionError)

    def test_nesting_past_every_interpreters_limit_takes_the_recursion_path(self) -> None:
        # Request.json has no size cap of its own. 100,000 levels exceed the limit of every supported
        # interpreter, so this reaches the RecursionError branch on every CI leg, 3.12 and later too.
        for body in (b"[" * 100000, b'{"a":' * 100000):
            with self.subTest(body=body[:8]), self.assertRaises(ValueError) as ctx:
                json_request(body).json()
            self.assertNotIsInstance(ctx.exception, RecursionError)
            self.assertIsInstance(ctx.exception.__cause__, RecursionError)
            self.assertEqual(str(ctx.exception), "JSON body is nested too deeply")

    def test_ordinary_bodies_still_parse(self) -> None:
        self.assertEqual(json_request(b'{"username": "admin", "password": "x"}').json(),
                         {"username": "admin", "password": "x"})
        with self.assertRaises(ValueError):
            json_request(b"[[[]]]").json()  # not an object

    def test_login_with_a_deeply_nested_body_is_400_and_logs_no_error(self) -> None:
        resources.reset_cache()
        log = CapturedLog(self, "jwicket")
        app = make_app(FixtureBackend(BRANCH))
        srv = LiveServer(app)
        self.addCleanup(srv.stop)
        reply = srv.post_json("/api/login", b"[" * 8000)
        self.assertEqual(reply.status, 400, reply.body)
        self.assertEqual(reply.json(), {"error": "expected a JSON object"})
        self.assertNotIn("set-cookie", reply.headers)
        self.assertTrue(wait_until(lambda: any('"POST /api/login' in line for line in log.lines())))
        errors = [r.getMessage() for r in log.records.records if r.levelno >= logging.ERROR]
        self.assertEqual(errors, [])
        self.assertEqual(app.sessions.count(), 0)


class TrustedTypesPolicyTests(unittest.TestCase):
    def test_csp_forbids_creating_a_policy(self) -> None:
        directives = [d.strip() for d in CSP.split(";")]
        self.assertIn("require-trusted-types-for 'script'", directives)
        self.assertIn("trusted-types 'none'", directives)
        self.assertEqual(len(directives), len({d.split()[0] for d in directives}), "a directive appears twice")

    def test_served_header_carries_it(self) -> None:
        resources.reset_cache()
        srv = LiveServer(make_app(FixtureBackend(BRANCH)))
        self.addCleanup(srv.stop)
        reply = srv.get("/")
        self.assertEqual(reply.status, 200)
        self.assertIn("trusted-types 'none'", reply.headers.get("content-security-policy", ""))

    def test_the_ui_creates_no_policy(self) -> None:
        # With trusted-types 'none' a createPolicy call throws, so the UI must not need one.
        scripts = sorted(STATIC_DIR.rglob("*.js"))
        self.assertTrue(scripts)
        for path in scripts:
            text = path.read_text(encoding="utf-8")
            for api in ("trustedTypes", "createPolicy"):
                with self.subTest(file=path.name, api=api):
                    self.assertNotIn(api, text)


if __name__ == "__main__":
    unittest.main()
