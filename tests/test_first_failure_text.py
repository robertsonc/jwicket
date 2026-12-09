"""First-failure texts and the build label: what a sign-in by root, a foreign Host header, an
unreachable management service and a lost connection tell the operator, and where the UI says which
build it is and that it is an unsupported lab pre-release.

The texts change; the controls do not: root is still refused by the format check (401, no throttle
budget, audited as before), the Host allowlist still answers 421 and never names the allowed hosts,
and the 503 of an unreachable management service carries nothing new for a client without a session.
The browser half (the offline texts, the 429 hold-off keyed by ``rows``, the About panel's rows) is
in tests/js/api-holdoff.test.mjs and tests/js/about.test.mjs.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any, ClassVar, Dict, Tuple
from unittest import mock

from helpers import BRANCH, FakeClock, LiveServer, StaticBackend, make_app
from test_static import strip_js_comments

from jwicket import resources
from jwicket.auth.backends import ROOT_REFUSED, NetconfBackend, validate_username
from jwicket.auth.throttle import LoginThrottle
from jwicket.devserver import FixtureBackend
from jwicket.junos.errors import LoginRejected, LoginUnavailable, SessionLost, classify
from jwicket.logs import AuditTrail
from jwicket.resources import STATIC_DIR
from jwicket.web.http import CSP
from jwicket.web.server import HOST_REFUSED

ROOT_NAMES = ("root", "Root", "ROOT")
LABEL = "Lab pre-release: unsupported, not security-reviewed (gate G1 not passed)"


class RootSignInTextTests(unittest.TestCase):
    def test_root_in_any_case_is_refused_with_the_named_account_text(self) -> None:
        self.assertEqual(
            ROOT_REFUSED, "The root account cannot sign in to J-Wicket. Sign in with your own named Junos account."
        )
        opener = mock.Mock()
        backend = NetconfBackend(host="127.0.0.1", port=830, timeout_s=3, opener=opener)
        for name in ROOT_NAMES:
            with self.subTest(name=name):
                with self.assertRaises(LoginRejected) as caught:
                    validate_username(name)
                self.assertEqual(caught.exception.public, ROOT_REFUSED)
                self.assertEqual(caught.exception.kind, "rejected")
                with self.assertRaises(LoginRejected):
                    backend.authenticate(name, "fixture-password")
        opener.assert_not_called()

    def test_other_format_refusals_keep_the_generic_text(self) -> None:
        for name in ("bad name!", "", "root!", "-root"):
            with self.subTest(name=name):
                with self.assertRaises(LoginRejected) as caught:
                    validate_username(name)
                self.assertEqual(caught.exception.public, "Sign-in failed. Check the user name and password.")
        self.assertEqual(validate_username("rooted"), "rooted")
        self.assertEqual(validate_username("root@corp.example"), "root@corp.example")  # a realm name reaches Junos


class LiveCase(unittest.TestCase):
    server_options: ClassVar[Dict[str, Any]] = {}

    def setUp(self) -> None:
        resources.reset_cache()
        self.clock = FakeClock()
        self.app = make_app(FixtureBackend(BRANCH), self.clock)
        self.srv = LiveServer(self.app, **self.server_options)
        self.addCleanup(self.srv.stop)

    def audit_file(self) -> Tuple[Path, AuditTrail]:
        audit_dir = Path(tempfile.mkdtemp(prefix="jwicket-first-failure-"))
        self.addCleanup(shutil.rmtree, audit_dir, True)
        trail = AuditTrail(audit_dir / "audit.log")
        self.addCleanup(trail.close)
        return audit_dir / "audit.log", trail


class RootSignInHttpTests(LiveCase):
    def test_root_gets_401_with_the_text_and_uses_no_throttle_budget(self) -> None:
        self.app.throttle = LoginThrottle(per_name=1, per_source=1, clock=self.clock)
        for _ in range(3):
            for name in ROOT_NAMES:
                with self.subTest(name=name):
                    reply = self.srv.post_json("/api/login", {"username": name, "password": "fixture-password"})
                    self.assertEqual(reply.status, 401)
                    body = reply.json()
                    self.assertEqual(body["error"], ROOT_REFUSED)
                    self.assertNotIn("set-cookie", reply.headers)
        # With a budget of one failure per source, nine root refusals still leave it unspent.
        reply, cookie = self.srv.login("admin")
        self.assertEqual(reply.status, 200)
        self.assertTrue(cookie)

    def test_root_refusal_is_audited_as_a_format_refusal_without_the_name(self) -> None:
        path, trail = self.audit_file()
        self.app.audit = trail
        for name in ROOT_NAMES:
            self.assertEqual(self.srv.post_json("/api/login", {"username": name, "password": "x"}).status, 401)
        trail.flush(force=True)
        entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
        failed = [e for e in entries if e["event"] == "login_failed"]
        self.assertTrue(failed)
        for entry in failed:
            self.assertEqual((entry.get("kind"), entry.get("reason")), ("rejected", "format"))
            self.assertIsNone(entry.get("user"))
            self.assertNotIn("user_hash", entry)
        self.assertNotIn(ROOT_REFUSED, path.read_text(encoding="utf-8"))

    def test_unavailable_503_carries_no_new_field(self) -> None:
        def factory(_user: str) -> Any:
            raise LoginUnavailable("ConnectRefusedError: 127.0.0.1:830")

        self.app.backend = StaticBackend(factory)
        reply = self.srv.post_json("/api/login", {"username": "alice", "password": "x"})
        self.assertEqual(reply.status, 503)
        body = reply.json()
        self.assertEqual(set(body), {"error", "reason"}, "no refused-or-timeout detail for a client without a session")
        self.assertEqual(body["reason"], "unavailable")
        self.assertNotIn("retry-after", reply.headers)

    def test_other_device_failures_at_sign_in_are_503_without_a_reason(self) -> None:
        # The browser gives its NETCONF advice only for reason "unavailable"; these got an answer from
        # the management service, so they carry no reason and get the neutral line.
        for err in (
            classify(type("ConnectNotMasterError", (Exception,), {})("not master")),
            classify(type("ProbeError", (Exception,), {})("probe")),
            SessionLost("closed after connect"),
        ):
            def factory(_user: str, err: Exception = err) -> Any:
                raise err

            with self.subTest(kind=getattr(err, "kind", "")):
                self.app.backend = StaticBackend(factory)
                reply = self.srv.post_json("/api/login", {"username": "alice", "password": "x"})
                self.assertEqual(reply.status, 503)
                self.assertEqual(set(reply.json()), {"error"})


class HostRefusedTextTests(LiveCase):
    server_options: ClassVar[Dict[str, Any]] = {"allowed_hosts": ("fw.example.test:8443", "192.0.2.10:9443")}

    def test_421_body_says_where_to_open_j_wicket_and_never_lists_the_allowed_hosts(self) -> None:
        self.assertEqual(HOST_REFUSED, "Open J-Wicket at the address the installer printed (unexpected Host header).")
        for host in ("evil.example", "fw.example.test", "192.0.2.10", f"127.0.0.1:{self.srv.port}"):
            for path in ("/", "/healthz", "/api/session", "/static/js/main.js"):
                with self.subTest(host=host, path=path):
                    reply = self.srv.get(path, host=host)
                    self.assertEqual(reply.status, 421)
                    self.assertEqual(reply.json(), {"error": HOST_REFUSED})
                    self.assertEqual(reply.headers.get("content-security-policy"), CSP)
                    text = reply.body.decode("utf-8")
                    for allowed in ("fw.example.test", "192.0.2.10", "8443", "9443"):
                        self.assertNotIn(allowed, text)
        self.assertEqual(self.srv.get("/healthz", host="192.0.2.10:9443").status, 200)


def static_text(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


class FirstFailureStaticTests(unittest.TestCase):
    """The browser's own texts for a lost connection and an unreachable management service."""

    def test_unavailable_sign_in_advice_is_neutral(self) -> None:
        main = strip_js_comments(static_text("js/main.js"))
        advice = "If this persists, an administrator can check that NETCONF is enabled: "
        self.assertIn(advice + "show configuration system services netconf.", main)
        self.assertNotIn("try again in a minute", main)

    def test_netconf_advice_only_for_a_503_with_reason_unavailable(self) -> None:
        # login() answers 503 for every device failure but a rejected sign-in. Only LoginUnavailable
        # (the management service did not answer) carries reason "unavailable"; a `failed` or
        # `session-lost` sign-in (ConnectNotMasterError, say) got an answer, so NETCONF is not the cause.
        main = strip_js_comments(static_text("js/main.js"))
        start = main.index("function signInUnavailableText(")
        body = main[start : main.index("\n}\n", start)]
        gate = "if (d.reason === 'unavailable') {"
        self.assertEqual(body.count("NETCONF"), 1)
        branch = body[body.index(gate) : body.index("\n  }\n", body.index(gate))]
        self.assertIn("check that NETCONF is enabled", branch)
        rest = body[body.index("\n  }\n", body.index(gate)) :]
        self.assertIn("an administrator can find the reason in the J-Wicket diagnostic log.", rest)
        self.assertNotIn("try again", rest)

    def test_no_tunnel_access_advice_in_api_or_dom(self) -> None:
        for name in ("js/api.js", "js/dom.js"):
            with self.subTest(file=name):
                text = static_text(name)
                self.assertIsNone(re.search(r"tunnel", text, re.IGNORECASE))
                self.assertIn("jwicket-install status --host <device> --user <user>", text)


class BuildLabelStaticTests(unittest.TestCase):
    """The pre-release label on the sign-in card, and the About panel's two ways in."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.index = static_text("index.html")
        cls.main = strip_js_comments(static_text("js/main.js"))
        cls.about = static_text("js/about.js")
        cls.css = static_text("css/app.css")

    def test_sign_in_card_carries_the_label_as_static_markup(self) -> None:
        card = self.index[self.index.index('<div class="signin-card">'):]
        card = card[: card.index("</form>")]
        self.assertIn(f'<p id="signin-prerelease" class="prerelease">{LABEL}</p>', card)
        self.assertIn(f"export const PRERELEASE_LABEL = '{LABEL}';", self.about, "one wording in both files")
        self.assertRegex(self.css, r"(?m)^\.prerelease \{", "styled by a class: no inline style (CSP style-src 'self')")
        rule = self.css[self.css.index(".prerelease {"):]
        rule = rule[: rule.index("}")]
        self.assertNotIn("display: none", rule)

    def test_about_opens_from_the_rail_and_the_palette(self) -> None:
        self.assertIn("from './about.js'", self.main)
        self.assertIn("btn('About J-Wicket', 'info', openAbout)", self.main, "the rail's foot")
        self.assertRegex(self.main, r"id: 'action:about',[^\n]*run: openAbout", "the palette (the way on a phone)")
        body = self.main[self.main.index("function openAbout()"):]
        body = body[: body.index("\n}\n")]
        self.assertIn("aboutFacts(", body)
        self.assertNotIn("api.", body, "no request of its own: it shows what GET /api/session gave")
        self.assertNotIn(".style", body)

if __name__ == "__main__":
    unittest.main()
