"""The development server's fixture cases for the AC-004-20 browser re-run (synthetic data).

The browser check of 2026-11-29 (docs/evidence/2026-11-29-ac-004-20-browser-check) could not reach
some Sessions and Logs states because no fixture produced them. These tests hold the fixture data that
now does: UI_NETCONF_CMD lines for the reading user and another one (UI-004-40), a file that turns
over (UI-004-38), an undocumented close reason (UI-004-37), a session that is not Valid (UI-004-13), a
copy the device marks Backup (UI-004-16), a table too large to list unfiltered (UI-004-11) and users
whose session reads are denied or fail (UI-004-12). Everything here is fixture emulation, not device
behaviour.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
import threading
import unittest
from pathlib import Path
from typing import Any, Dict, List

from jwicket.api import App, build_router
from jwicket.auth.sessions import SessionStore
from jwicket.auth.throttle import LoginThrottle
from jwicket.devserver import FixtureBackend
from jwicket.fixtures import FixtureSession, LiveModel
from jwicket.junos import logs as L
from jwicket.junos import sessions as S
from jwicket.logs import AuditTrail
from jwicket.web.server import JWicketServer

from test_live import CLOSE_REASONS, Clock, LiveHttpBase

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BRANCH = FIXTURES / "branch"
EDGE = FIXTURES / "branch-edge"
CLUSTER = FIXTURES / "cluster-lsys"
TOOLS = Path(__file__).resolve().parent.parent / "tools"

# A multiple of 300 s: the branch fixture's interactive-commands file turned over at exactly this time.
TURNOVER = 1_795_503_600.0
# The same wall times in every test, spread over a day, so a passing count is not one lucky instant.
TIMES = (TURNOVER + 250.0, TURNOVER + 3_917.5, TURNOVER + 22_481.2, TURNOVER + 51_330.9, TURNOVER + 80_002.4)

# Recorded in interactive-commands on SRX4100 25.2R1-S1.4 (docs/evidence/2026-12-07-srx4100-g1-reads):
# "Dec  7 22:27:33  LAB_HOSTNAME mgd[62111]: UI_NETCONF_CMD: User 'jwicket' used NETCONF client to run
# command 'get-log filename=messages'". Two spaces before the host, as recorded.
NETCONF_LINE = re.compile(
    r"^[A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d  branch-fw-01 mgd\[\d+\]: UI_NETCONF_CMD: "
    r"User '([^']+)' used NETCONF client to run command '[^']+'\Z"
)


def session(directory: Path, user: str, now: float) -> FixtureSession:
    return FixtureSession(directory, user, clock=lambda: now)


def log_lines(directory: Path, user: str, now: float, name: str) -> List[str]:
    return L.clean_file_reply(session(directory, user, now).rpc("get-log", filename=name))


def spec(directory: Path) -> Dict[str, Any]:
    loaded: Dict[str, Any] = json.loads((directory / "live.json").read_text(encoding="utf-8"))
    return loaded


class SelfReadLineTests(unittest.TestCase):
    """UI-004-40: own reads (hidden and counted in the browser) and another user's (never hidden)."""

    def test_own_read_lines_carry_the_reading_user(self) -> None:
        # Two users whose Logs reads the server allows (branch's auditor is denied the log configuration,
        # so its Logs are denied); branch-edge has the same netconf_reads as branch.
        now = TIMES[0]
        for directory, user, other in ((BRANCH, "admin", "sessions-denied"), (EDGE, "sessions-denied", "admin")):
            with self.subTest(fixture=directory.name, user=user):
                lines = [ln for ln in log_lines(directory, user, now, "interactive-commands") if "UI_NETCONF_CMD" in ln]
                users = [NETCONF_LINE.match(ln).group(1) for ln in lines]  # type: ignore[union-attr]
                self.assertGreater(users.count(user), 20)  # one every 5 s
                self.assertGreater(users.count("nms-poller"), 3)  # another NETCONF client, every 30 s
                self.assertNotIn(other, users)
                self.assertEqual(set(users), {user, "nms-poller"})

    def test_own_summary_and_log_reads_follow_the_recorded_rendering(self) -> None:
        # Recorded on SRX4100 25.2R1-S1.4 (raw/interactive-commands-netconf.txt):
        # 'get-flow-session-information level=summary' and 'get-log filename=messages'. The fixture's
        # other command texts are its own choice.
        for directory in (BRANCH, EDGE):
            with self.subTest(fixture=directory.name):
                lines = [ln for ln in log_lines(directory, "admin", TIMES[0], "interactive-commands")
                         if "User 'admin' used NETCONF client" in ln]
                commands = {re.search(r"run command '([^']+)'", ln).group(1) for ln in lines}  # type: ignore[union-attr]
                self.assertIn("get-flow-session-information level=summary", commands)
                self.assertIn("get-log filename=interactive-commands", commands)
                self.assertNotIn("get-flow-session-information summary", commands)

    def test_lines_are_only_in_the_configured_file(self) -> None:
        for name in ("messages", "traffic-log"):
            with self.subTest(name=name):
                self.assertFalse([ln for ln in log_lines(BRANCH, "admin", TIMES[0], name) if "UI_NETCONF_CMD" in ln])

    def test_no_reading_user_means_no_own_lines(self) -> None:
        model = LiveModel(spec(BRANCH), clock=lambda: TIMES[0])
        text = model.log_text("interactive-commands", "")
        self.assertIn("User 'nms-poller' used NETCONF client", text)
        self.assertEqual(len(re.findall(r"User '([^']+)' used NETCONF", text)), text.count("User 'nms-poller'"))


class RotationTests(unittest.TestCase):
    """UI-004-38: interactive-commands turns over every 300 s, so a cursor from before it is a reset."""

    def test_file_starts_at_the_turnover_line(self) -> None:
        lines = log_lines(BRANCH, "admin", TURNOVER + 120.0, "interactive-commands")
        self.assertRegex(lines[0], r"^Nov 24 07:00:00 branch-fw-01 newsyslog\[\d+\]: "
                                   r"logfile turned over due to size>1024K$")
        self.assertNotIn("newsyslog", "\n".join(lines[1:]))

    def test_cursor_from_before_the_turnover_is_a_reset(self) -> None:
        before = L.tail(log_lines(BRANCH, "admin", TURNOVER + 290.0, "interactive-commands"),
                        cursor=None, want=50, contains=[], exclude=[])
        same_file = L.tail(log_lines(BRANCH, "admin", TURNOVER + 299.0, "interactive-commands"),
                           cursor=L.parse_cursor(before["cursor"]), want=50, contains=[], exclude=[])
        self.assertFalse(same_file["reset"])
        after = L.tail(log_lines(BRANCH, "admin", TURNOVER + 305.0, "interactive-commands"),
                       cursor=L.parse_cursor(before["cursor"]), want=50, contains=[], exclude=[])
        self.assertTrue(after["reset"])
        self.assertIn("logfile turned over", after["lines"][0])

    def test_other_files_do_not_rotate(self) -> None:
        for name in ("messages", "traffic-log"):
            with self.subTest(name=name):
                self.assertNotIn("logfile turned over", "\n".join(log_lines(BRANCH, "admin", TURNOVER + 120.0, name)))


class SessionCaseTests(unittest.TestCase):
    """UI-004-13, UI-004-16, UI-004-37 and UI-004-11 in the live models."""

    def test_own_stream_profiles_leave_the_other_flows_unchanged(self) -> None:
        for directory in (BRANCH, EDGE, CLUSTER):
            full = spec(directory)
            shared_only = {**full, "profiles": [p for p in full["profiles"] if "flows_per_second" not in p]}
            with self.subTest(fixture=directory.name):
                for now in TIMES[:2]:
                    old = [(f["sid"], f["src"], f["sport"], f["reason"]) for f in LiveModel(shared_only).flows(now)]
                    new = [(f["sid"], f["src"], f["sport"], f["reason"]) for f in LiveModel(full).flows(now)
                           if "flows_per_second" not in f["prof"]]
                    self.assertEqual(old, new)

    def test_branch_edge_shares_the_branch_model_apart_from_the_dense_profile(self) -> None:
        branch, edge = spec(BRANCH), spec(EDGE)
        self.assertEqual([p for p in edge["profiles"] if p["name"] != "partner-sync"], branch["profiles"])
        self.assertEqual({k: v for k, v in edge.items() if k not in ("_comment", "profiles")},
                         {k: v for k, v in branch.items() if k not in ("_comment", "profiles")})

    def test_a_session_that_is_not_valid(self) -> None:
        for now in TIMES:
            with self.subTest(now=now):
                rows = S.parse_sessions(session(BRANCH, "admin", now).rpc("get-flow-session-information"), 2000)["rows"]
                pending = [r for r in rows if r["validity"] != "Valid"]
                self.assertTrue(pending)
                self.assertEqual({r["validity"] for r in pending}, {"Pending"})
                self.assertEqual({r["policy"] for r in pending}, {"allow-web"})
                self.assertGreater(len(rows), len(pending))

    def test_an_undocumented_close_reason(self) -> None:
        reasons = set()
        for directory in sorted(FIXTURES.glob("*/live.json")):
            for profile in json.loads(directory.read_text(encoding="utf-8"))["profiles"]:
                for reason in profile.get("close_undocumented", []):
                    with self.subTest(fixture=directory.parent.name, reason=reason):
                        self.assertNotIn(reason, CLOSE_REASONS)  # the label is honest
                        self.assertNotIn(":", reason)  # "session closed <reason>: ..." stays parseable
                    reasons.add(reason)
        self.assertEqual(reasons, {"SYNTHETIC undocumented reason"})
        lines = log_lines(BRANCH, "admin", TIMES[0], "traffic-log")
        closes = [ln for ln in lines if 'reason="SYNTHETIC undocumented reason"' in ln]
        self.assertTrue(closes)
        self.assertTrue(all("RT_FLOW_SESSION_CLOSE" in ln and "session closed SYNTHETIC undocumented reason: " in ln
                            for ln in closes))

    def test_a_copy_the_device_marks_backup(self) -> None:
        for now in TIMES:
            with self.subTest(now=now):
                table = S.parse_sessions(session(CLUSTER, "admin", now).rpc("get-flow-session-information"), 2000)
                by_id: Dict[str, List[Dict[str, Any]]] = {}
                for row in table["rows"]:
                    by_id.setdefault(row["session_id"], []).append(row)
                marked = {sid: copies for sid, copies in by_id.items() if any(c["state"] for c in copies)}
                self.assertTrue(marked)
                for copies in marked.values():
                    self.assertEqual([(c["location"], c["state"]) for c in copies],
                                     [("node0", "Active"), ("node1", "Backup")])
                    self.assertEqual((copies[1]["in"]["bytes"], copies[1]["out"]["bytes"]), (0, 0))
                # The other sessions still carry no role, so the inferred path is shown as well.
                self.assertTrue([sid for sid in by_id if sid not in marked])

    def test_dense_table_is_over_the_limit_and_one_source_is_under_it(self) -> None:
        for now in TIMES:
            with self.subTest(now=now):
                dev = session(EDGE, "admin", now)
                everything = S.parse_summary(dev.rpc("get-flow-session-information", summary=True))
                self.assertGreater(everything["active"], S.MAX_UNFILTERED + 300)
                one = S.parse_summary(
                    dev.rpc("get-flow-session-information", summary=True, source_prefix="10.20.0.10/32")
                )
                # Under the limit, and near it: a long list to time the table with.
                self.assertLess(one["matching"], S.MAX_UNFILTERED)
                self.assertGreater(one["matching"], 300)
                https = S.parse_summary(dev.rpc("get-flow-session-information", summary=True, destination_port="443"))
                self.assertGreater(https["matching"], S.MAX_UNFILTERED)  # not every suggestion is narrow enough

    def test_dense_profile_writes_no_log_lines(self) -> None:
        now = TIMES[0]
        self.assertFalse([ln for ln in log_lines(EDGE, "admin", now, "traffic-log") if "dmz-updates" in ln])
        buffer = L.buffer_events(session(EDGE, "admin", now).rpc("get-security-log-information"))
        self.assertTrue(buffer["events"])
        self.assertFalse([e for e in buffer["events"] if e["policy"] == "dmz-updates"])

    def test_traffic_log_stays_within_the_reply_budget(self) -> None:
        for directory in (BRANCH, EDGE):
            model = LiveModel(spec(directory))
            for now in TIMES:
                with self.subTest(fixture=directory.name, now=now):
                    model.clock = lambda now=now: now  # type: ignore[misc]
                    self.assertLess(len(model.log_text("traffic-log", "")), L.MAX_FILE_REPLY_CHARS * 0.9)


class FixtureUsersTests(unittest.TestCase):
    def test_every_user_errors_json_names_can_sign_in(self) -> None:
        for errors in sorted(FIXTURES.glob("*/errors.json")):
            users_file = errors.parent / "users.json"
            users = json.loads(users_file.read_text(encoding="utf-8"))["users"] if users_file.is_file() else ["admin"]
            for key in json.loads(errors.read_text(encoding="utf-8")):
                user = key.split(":", 1)[0]
                if user != "*":
                    with self.subTest(fixture=errors.parent.name, key=key):
                        self.assertIn(user, users)

    def test_fixture_modules_stay_out_of_the_bundle(self) -> None:
        if str(TOOLS) not in sys.path:
            sys.path.append(str(TOOLS))
        bundle = importlib.import_module("bundle")
        self.assertIn("jwicket.fixtures", bundle.EXCLUDED_MODULES)
        self.assertIn("jwicket.devserver", bundle.EXCLUDED_MODULES)
        names = {m.name for m in bundle.collect_modules(bundle.PACKAGE_DIR)}
        self.assertTrue(names)
        self.assertFalse(names & {"jwicket.fixtures", "jwicket.devserver"})


class MovingClockHttpBase(LiveHttpBase):
    """A real server over a fixture whose wall clock the test moves (LiveHttpBase freezes it)."""

    fixture = "branch-edge"
    start = TIMES[0]

    def setUp(self) -> None:
        self.clock = Clock()
        self.wall = [self.start]
        backend = FixtureBackend(FIXTURES / self.fixture, clock=lambda: self.wall[0])
        self.app = App(
            backend=backend,  # type: ignore[arg-type]
            sessions=SessionStore(idle_s=900, absolute_s=3600, max_sessions=4, clock=self.clock),
            throttle=LoginThrottle(per_name=50, per_source=50, clock=self.clock),
            audit=AuditTrail(None),
            session_idle_s=900,
            fixture=True,
            mono_clock=self.clock,
        )
        self.server = JWicketServer(
            ("127.0.0.1", 0), build_router(self.app), tls=None, max_connections=8, socket_timeout_s=5,
            max_body_bytes=8192,
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.cookie = self.login("admin")

    def advance(self, seconds: float) -> None:
        self.clock.now += seconds
        self.wall[0] += seconds


class DenseSessionsHttpTests(MovingClockHttpBase):
    """UI-004-11 and UI-004-12 through the real /api/sessions on branch-edge."""

    def test_refused_unfiltered_and_listed_when_narrowed(self) -> None:
        status, _, data = self.get("/api/sessions")
        self.assertEqual(status, 200)
        table = data["sessions"]
        self.assertEqual((table["status"], table["reason"], table["rows"]), ("refused", "over-limit", []))
        self.assertGreater(data["matching"], S.MAX_UNFILTERED)
        self.assertIn(f"{data['matching']:,} sessions match", table["message"])
        self.advance(2)
        _, _, narrow = self.get("/api/sessions?src=10.20.0.10")
        self.assertEqual(narrow["sessions"]["status"], "ok")
        self.assertEqual(len(narrow["sessions"]["rows"]), narrow["matching"])
        self.assertGreater(narrow["matching"], 300)
        self.assertTrue(all(r["in"]["src"] == "10.20.0.10" for r in narrow["sessions"]["rows"]))

    def test_denied_and_failed_session_reads(self) -> None:
        cases = (("sessions-denied", "denied", "denied"), ("sessions-failed", "failed", "count-unknown"))
        for user, summary, listed in cases:
            with self.subTest(user=user):
                _, _, data = self.get("/api/sessions", self.login(user))
                self.assertEqual((data["summary"]["status"], data["sessions"]["status"]), (summary, listed))
                self.assertEqual(data["sessions"]["rows"], [])
                if listed == "count-unknown":
                    self.assertEqual(data["sessions"]["reason"], "summary-failed")


class RotationHttpTests(MovingClockHttpBase):
    """UI-004-38 and UI-004-40 through the real /api/logs on branch."""

    fixture = "branch"

    def test_tail_resets_after_the_turnover(self) -> None:
        self.wall[0] = TURNOVER + 280.0
        status, _, first = self.get("/api/logs?source=file:interactive-commands&lines=2000")
        self.assertEqual(status, 200)
        lines: List[str] = first["log"]["lines"]
        self.assertTrue([ln for ln in lines if "User 'admin' used NETCONF client" in ln])
        self.assertTrue([ln for ln in lines if "User 'nms-poller' used NETCONF client" in ln])
        self.assertIn("UI_NETCONF_CMD", first["meta"]["self_noise"])
        self.advance(10)  # still before the turnover at +300
        _, _, same = self.get(f"/api/logs?source=file:interactive-commands&cursor={first['log']['cursor']}")
        self.assertFalse(same["log"]["reset"])
        self.advance(20)  # past it
        _, _, rotated = self.get(f"/api/logs?source=file:interactive-commands&cursor={same['log']['cursor']}")
        self.assertTrue(rotated["log"]["reset"])
        self.assertIn("logfile turned over", rotated["log"]["lines"][0])

    def test_auditor_logs_are_denied(self) -> None:
        # Why the fixture README names admin for the branch Logs cases: errors.json denies auditor's
        # configuration read, so the log sources, and with them every file, are denied.
        auditor = self.login("auditor")
        for name in ("interactive-commands", "traffic-log"):
            with self.subTest(name=name):
                self.advance(2)
                status, _, data = self.get(f"/api/logs?source=file:{name}", auditor)
                self.assertEqual(status, 200)
                self.assertEqual((data["log"]["status"], data["log"]["lines"]), ("denied", []))


class OwnReadHttpTests(MovingClockHttpBase):
    """UI-004-40 through the real /api/logs: the own-read lines are those of the signed-in user."""

    def test_own_read_lines_follow_the_signed_in_user(self) -> None:
        for user, other in (("admin", "sessions-denied"), ("sessions-denied", "admin")):
            with self.subTest(user=user):
                self.advance(2)
                _, _, data = self.get("/api/logs?source=file:interactive-commands&lines=2000", self.login(user))
                self.assertEqual(data["log"]["status"], "ok")
                users = {m.group(1) for m in map(NETCONF_LINE.match, data["log"]["lines"]) if m}
                self.assertEqual(users, {user, "nms-poller"})
                self.assertNotIn(other, users)


if __name__ == "__main__":
    unittest.main()
