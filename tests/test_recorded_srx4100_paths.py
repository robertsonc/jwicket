"""Q-REL-01: the SRX4100 25.2R1-S1.4 recorded replies through the daemon's own read paths.

test_recorded.py runs each parser on one recorded reply. Here the same files
(tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md) go through ``build_inventory``,
``api.read_snapshot`` and, on a real server signed in through a backend, ``/api/inventory``,
``/api/export``, ``/api/sessions``, ``/api/logs/sources`` and ``/api/logs``. The device session is the
daemon's ``PyEzUserSession`` over ``RecordedDevice``, which stands in for PyEZ's ``Device``: it answers
only the requests in a replay map keyed by today's requests, and records any other request, which fails
the test. For some keys the map serves a reply recorded for an earlier form of the request or for
another account; the list below names them.

This is partial Q-REL-01 evidence: one platform, one release, standalone, one SPU. The platform is not
qualified, so nothing here meets AC-001-22 or AC-004-21; SOURCE.md lists the acceptance criteria these
replies exercise and those with no recording. Where a replay goes beyond what was recorded, it says so:

* The replies were recorded on 25 November and 8 December 2026, and the configuration was committed
  again in between: the 25 November configuration replies carry a commit of 24 November, the allowed
  8 December ones a commit of 7 December (device time). The security and system parts the inventory
  reads are the same in both apart from ``system time-zone`` (verified by comparing the two full
  inventory replies). The log configuration was recorded on 25 November only, so serving it with the
  8 December ``get-log`` and report replies assumes that commit left ``system syslog`` and
  ``security log`` as they were (unknown).
* Since 8 December ``INVENTORY_FILTER`` asks only for the peer fields of ``chassis high-availability``;
  both allowed inventory replies answered earlier filters that asked for the whole of it (verified from
  the history of jwicket/junos/session.py), and the 25 November reply a filter without
  ``system time-zone`` (SOURCE.md). Neither reply has a ``chassis`` part, so that today's filter gets
  the same reply is inferred. The 25 November reply's clock panel says nothing about the device and is
  not checked. The ``read-only`` class's refusal of the full filter (``get-configuration-inventory-denied``)
  was also recorded against the earlier filter, about 14 hours before the change (verified from the
  capture's time and the commit's); ``chassis`` is among the twelve elements it refuses. That today's
  narrower ``chassis`` request is refused the same way is inferred.
* SOURCE.md records that the ``read-only`` class's software and cluster status reads were answered as the
  super-user class's were, so the super-user's files stand in for them. That class's session list was
  not recorded, so it is not replayed.
* PyEZ raises a reply of ``<rpc-error>`` elements: one ``permission denied`` as its ``PermissionError``,
  several as ``RpcError`` (``RecordedDenialThroughPyEZTests``). ``pyez_error`` builds the same exception
  name and text without PyEZ, and ``PyezErrorStandInTests`` compares the two where PyEZ is installed.
  The standalone cluster reply's ``<xnm:error>`` is returned, not raised, as PyEZ returns it.
* PyEZ also strips the namespaces from a reply and returns lxml elements. ``pyez_reply`` returns
  ElementTree elements that keep them, as test_recorded.py does. J-Wicket's readers match elements and
  attributes by local name only (jwicket/junos/xmlutil.py), so the difference does not change what
  they read.
"""

from __future__ import annotations

import csv
import io
import json
import unittest
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from xml.etree import ElementTree

from jwicket import api
from jwicket.junos import sessions as S
from jwicket.junos.errors import RpcDenied
from jwicket.junos.inventory import build_inventory
from jwicket.junos.session import (
    CONFIG_OPTIONS,
    INVENTORY_FILTER,
    INVENTORY_FILTER_MINIMAL,
    LOGS_FILTER,
    PyEzUserSession,
)
from jwicket.junos.xmlutil import local

import test_recorded as recorded
from helpers import FakeClock, LiveServer, Reply, StaticBackend, make_app
from test_recorded import DENIED, REC, inner, pyez_importable

# A request as PyEZ's ``dev.rpc`` receives it from PyEzUserSession: the method and its keywords.
Request = Tuple[str, Tuple[Tuple[str, Any], ...]]


def request(method: str, **params: Any) -> Request:
    return method, tuple(sorted(params.items()))


SOFTWARE = request("get_software_information")
CLUSTER = request("get_chassis_cluster_status")
INVENTORY = request("get_config", filter_xml=INVENTORY_FILTER)
INVENTORY_MINIMAL = request("get_config", filter_xml=INVENTORY_FILTER_MINIMAL)
LOG_CONFIG = request("get_config", filter_xml=LOGS_FILTER)
SUMMARY = request("get_flow_session_information", summary=True)
SESSION_LIST = request("get_flow_session_information")
MESSAGES = request("get_log", filename="messages")
BUFFER = request("get_security_log_information")
REPORT_ALL = request("get_sec_log_report_detail_all", count="5", descending=True)

# The reply recorded for each request, per account (SOURCE.md's tables). The recorded log reads, report
# and buffer are the requests live.py sends for the matching /api/logs queries.
SUPER_USER: Dict[Request, str] = {
    SOFTWARE: "get-software-information",
    CLUSTER: "get-chassis-cluster-status",
    INVENTORY: "get-configuration-inventory-with-time-zone",
    INVENTORY_MINIMAL: "get-configuration-inventory-minimal",
    LOG_CONFIG: "get-configuration-logs",
    SUMMARY: "get-flow-session-information-summary",
    SESSION_LIST: "get-flow-session-information",
    MESSAGES: "get-log-messages",
    BUFFER: "get-security-log-information",
    REPORT_ALL: "get-sec-log-report-detail-all",
}
READ_ONLY: Dict[Request, str] = {
    SOFTWARE: "get-software-information",  # answered as the super-user's (SOURCE.md)
    CLUSTER: "get-chassis-cluster-status",  # the same
    INVENTORY: "get-configuration-inventory-denied",
    INVENTORY_MINIMAL: "get-configuration-inventory-minimal-denied",
    LOG_CONFIG: "get-configuration-logs-denied",
    MESSAGES: "get-log-denied",
    BUFFER: "get-security-log-information-denied",
    REPORT_ALL: "get-sec-log-report-detail-all-denied",
}
# The sign-in names the HTTP tests use for an account of each class.
ACCOUNTS = {"lab-super": SUPER_USER, "lab-view": READ_ONLY}
FULL_INVENTORIES = ("get-configuration-inventory-with-time-zone", "get-configuration-inventory")
INVENTORY_REPLIES = (*FULL_INVENTORIES, "get-configuration-inventory-minimal")

# What the recorded inventory holds (identical in all three allowed inventory replies).
ROW_IDS = [
    "root|zone|inet-sim-1>internet|INET_SIM1_to_INTERNET-1",
    "root|zone|inet-sim-2>internet|INET_SIM2_to_INTERNET-1",
    "root|global|global|GLOBAL_DENY_ALL",
]
ZONES = [("infra", []), ("internet", ["ae0.999"]), ("inet-sim-1", ["ae0.1985"]), ("inet-sim-2", ["ae0.1986"])]
# Text the device's refusals carry, which must reach the diagnostic log only.
DEVICE_TEXT = ("permission denied", "bad_element")
# What a response must never carry (AC-001-13): the outbound-ssh client's secret and device id. No
# recorded reply holds either (the narrowed filter fetches neither), so on these replies the check can fail
# only if J-Wicket itself writes such a key. The replay keys on the imported INVENTORY_FILTER, so it would
# answer a widened filter too: test_session.FilterTests.test_inventory_filter_is_narrow pins the filter,
# and test_facts.py and test_http_server.py check a reply that holds a secret, on synthetic data.
SECRET_MARKS = ("$9$", "<secret>", '"secret"', "device-id", "device_id")


class PyezPermissionError(Exception):
    """Stands in for jnpr.junos.exception.PermissionError; classify() reads the class name."""


class PyezRpcError(Exception):
    """Stands in for jnpr.junos.exception.RpcError."""


PyezPermissionError.__name__ = PyezPermissionError.__qualname__ = "PermissionError"
PyezRpcError.__name__ = PyezRpcError.__qualname__ = "RpcError"


class Unrecorded(Exception):
    """A request with no recorded reply. PyEzUserSession reads it as a failed read, so ``RecordedDevice``
    also keeps it in ``unrecorded``, which each test checks."""


def rpc_errors(name: str) -> List[Tuple[Optional[str], Optional[str], Optional[str]]]:
    """(error-severity, error-message, bad-element) of each <rpc-error> in a recorded reply."""
    root = ElementTree.parse(REC / f"{name}.xml").getroot()

    def leaf(error: Any, tag: str) -> Optional[str]:
        found = next((e.text for e in error.iter() if local(e.tag) == tag), None)
        return found.strip() if found else found

    return [(leaf(e, "error-severity"), leaf(e, "error-message"), leaf(e, "bad-element"))
            for e in root if local(e.tag) == "rpc-error"]


def pyez_error(name: str) -> Exception:
    """What PyEZ 2.8.3 raises for a recorded reply of <rpc-error> elements, by class name and text:
    one ``permission denied`` as ``PermissionError`` naming the bad element, several as ``RpcError``
    naming the first bad element and carrying every message (jnpr/junos/exception.py, RpcError.__repr__)."""
    errors = rpc_errors(name)
    if len(errors) == 1 and errors[0][:2] == ("error", "permission denied"):
        bad = errors[0][2]
        return PyezPermissionError(f"PermissionError(severity: error, bad_element: {bad}, message: {bad})")
    if len(errors) > 1:
        messages = "\n".join(f"{severity}: {message}" for severity, message, _ in errors)
        return PyezRpcError(f"RpcError(severity: {errors[0][0]}, bad_element: {errors[0][2]}, message: {messages})")
    raise AssertionError(f"{name}: no PyEZ mapping is modelled for {errors}")


def pyez_reply(name: str) -> Any:
    """A recorded reply in place of what PyEZ hands J-Wicket: the element inside <rpc-reply>, or the
    exception PyEZ raises when the reply holds <rpc-error> elements. Unlike PyEZ, it keeps the reply's
    namespaces and returns ElementTree, not lxml, elements; J-Wicket's readers ignore namespaces."""
    root = ElementTree.parse(REC / f"{name}.xml").getroot()
    if any(local(k.tag) == "rpc-error" for k in root):
        raise pyez_error(name)
    return inner(name)


class RecordedDevice:
    """Stands in for PyEZ's ``Device`` behind PyEzUserSession, answering from the recorded replies."""

    def __init__(self, replies: Mapping[Request, str]) -> None:
        self.replies = dict(replies)
        self.calls: List[Request] = []
        self.unrecorded: List[Request] = []
        self.closed = 0
        self.rpc = _RecordedRpc(self)

    def answer(self, key: Request) -> Any:
        self.calls.append(key)
        name = self.replies.get(key)
        if name is None:
            self.unrecorded.append(key)
            raise Unrecorded(f"no recorded reply for {key}")
        return pyez_reply(name)

    def close(self) -> None:
        self.closed += 1


class _RecordedRpc:
    """PyEZ's ``dev.rpc``: ``get_config`` and one method per RPC, named with underscores."""

    def __init__(self, device: RecordedDevice) -> None:
        self._device = device

    def get_config(self, filter_xml: str, options: Dict[str, str]) -> Any:
        key = request("get_config", filter_xml=filter_xml)
        if options != CONFIG_OPTIONS:  # every recorded configuration read used these options
            key = request("get_config", filter_xml=filter_xml, options=tuple(sorted(options.items())))
        return self._device.answer(key)

    def __getattr__(self, method: str) -> Callable[..., Any]:
        if not method.startswith("get_"):
            raise AttributeError(method)
        return lambda **params: self._device.answer(request(method, **params))


def snapshot_text(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True)


class RecordedInventoryTests(unittest.TestCase):
    """AC-001-01 to -04 and -06 on the recorded configuration, through build_inventory. The minimal reply
    answered the fallback filter, which read_snapshot sends only after the full one is rejected or refused."""

    def roots(self) -> List[Tuple[str, Any]]:
        """(reply name, root scope inventory) of each allowed inventory reply."""
        out = []
        for name in INVENTORY_REPLIES:
            found = build_inventory(ElementTree.parse(REC / f"{name}.xml").getroot())
            self.assertEqual(list(found), ["root"], name)
            out.append((name, found["root"]))
        return out

    def test_evaluation_order_ids_and_zone_pairs(self) -> None:
        """AC-001-01: zone-pair rules in configuration order, then the global rule; ids unique."""
        for name, root in self.roots():
            with self.subTest(name=name):
                rows = root["policies"]["rows"]
                self.assertEqual([r["id"] for r in rows], ROW_IDS)
                self.assertEqual(len({r["id"] for r in rows}), len(rows))
                self.assertEqual([(r["kind"], r["seq"], r["from"], r["to"]) for r in rows],
                                 [("zone", 1, ["inet-sim-1"], ["internet"]), ("zone", 1, ["inet-sim-2"], ["internet"]),
                                  ("global", 1, [], [])])
                pairs = root["policies"]["zone_pairs"]
                self.assertEqual([(p["from"], p["to"], p["count"], p["permit"]) for p in pairs],
                                 [("inet-sim-1", "internet", 1, 1), ("inet-sim-2", "internet", 1, 1)])
                self.assertEqual(root["policies"]["global_count"], 1)

    def test_no_default_policy_with_rematch_and_pre_id(self) -> None:
        """AC-001-02: no default policy is configured; policy-rematch and a pre-ID default policy are."""
        for name, root in self.roots():
            with self.subTest(name=name):
                policies = root["policies"]
                self.assertEqual((policies["default_policy"], policies["default_policy_inactive"]), (None, None))
                self.assertEqual((policies["policy_rematch"], policies["policy_rematch_inactive"],
                                  policies["policy_rematch_extensive"]), (True, False, False))
                self.assertEqual((policies["pre_id_default_policy"], policies["pre_id_default_policy_inactive"]),
                                 (True, False))

    def test_actions_log_and_count(self) -> None:
        """AC-001-03, and the match fields: 'any' everywhere, with the dynamic application 'any'."""
        for name, root in self.roots():
            with self.subTest(name=name):
                rows = root["policies"]["rows"]
                self.assertEqual([r["action"] for r in rows], ["permit", "permit", "deny"])
                for row in rows:
                    self.assertEqual((row["log"], row["count"], row["scheduler"], row["application_services"]),
                                     ({"init": True, "close": True}, True, None, []))
                    match = row["match"]
                    self.assertEqual((match["source"], match["destination"], match["application"]),
                                     (["any"], ["any"], ["any"]))
                    self.assertEqual((match["dynamic_application"], match["application_implicit"]), (["any"], False))
                    self.assertEqual([r["kind"] for r in row["resolved"]["application"]], ["any"])

    def test_nothing_is_inactive(self) -> None:
        """AC-001-04: nothing in the recorded configuration is deactivated, and nothing reads as if it were."""
        for name, root in self.roots():
            with self.subTest(name=name):
                self.assertFalse(root["inactive"])
                self.assertIsNone(root["policies"]["ancestor_inactive"])
                for row in root["policies"]["rows"]:
                    self.assertEqual((row["inactive"], row["inactive_reason"], row["inactive_parts"]),
                                     (False, None, []))
                for zone in root["zones"]["rows"]:
                    self.assertEqual((zone["inactive"], zone["inactive_parts"]), (False, []))

    def test_nothing_dropped_silently(self) -> None:
        """AC-001-06: no unmodelled setting, and one scope warning, with a pre-ID default policy present.
        The warning is counted, not read: test_inventory.py checks its text."""
        for name, root in self.roots():
            with self.subTest(name=name):
                for row in root["policies"]["rows"]:
                    self.assertEqual((row["unmodeled"], row["group"], row["inherited"], row["comment"]),
                                     ([], None, [], None))
                zones = root["zones"]["rows"]
                self.assertEqual([(z["name"], [i["name"] for i in z["interfaces"]]) for z in zones], ZONES)
                self.assertEqual(root["zones"]["unmodeled"], [])
                for zone in zones:
                    self.assertEqual(zone["unmodeled"], [])
                    self.assertTrue(all(i["unmodeled"] == [] for i in zone["interfaces"]))
                self.assertEqual((root["address_books"]["rows"], root["applications"]["rows"]), ([], []))
                self.assertEqual((root["security_present"], root["applications_present"]), (True, False))
                self.assertEqual(len(root["warnings"]), 1)
                self.assertIs(root["policies"]["pre_id_default_policy"], True)


class ReplayCase(unittest.TestCase):
    """A replayed device session per account; every request it gets must have a recorded reply."""

    def device(self, replies: Mapping[Request, str]) -> RecordedDevice:
        dev = RecordedDevice(replies)
        self.addCleanup(lambda: self.assertEqual(dev.unrecorded, [], "requests with no recorded reply"))
        return dev


class RecordedSnapshotTests(ReplayCase):
    """read_snapshot on the recorded replies (AC-001-10 to -13), as one operator of each class."""

    def setUp(self) -> None:
        self.app = make_app(None, FakeClock(), fixture=False)
        self.app.wall_clock = lambda: 1796698579.0  # the with-time-zone reply's commit time

    def snapshot(self, dev: RecordedDevice, user: str) -> Tuple[int, Any]:
        _token, sess = self.app.sessions.create(
            user=user, backend="netconf", device=PyEzUserSession(dev, user), source="127.0.0.1")
        return api.read_snapshot(self.app, sess, "root")

    def test_super_user_snapshot(self) -> None:
        """AC-001-10 and -13 on each full inventory reply, with the device, HA and management panels."""
        for name in FULL_INVENTORIES:
            with self.subTest(name=name):
                dev = self.device({**SUPER_USER, INVENTORY: name})
                status, payload = self.snapshot(dev, "lab-super")
                self.assertEqual(status, 200)
                self.assertEqual(dev.calls, [SOFTWARE, INVENTORY, CLUSTER])
                meta = payload["meta"]
                self.assertLessEqual({"schema", "read_at", "scope", "scopes", "root_confirmed", "read_as", "source",
                                      "fixture", "generator"}, set(meta))
                self.assertEqual((meta["schema"], meta["scope"], meta["read_at"]), ("jwicket.inventory/1", "root",
                                                                                     "2026-12-08T02:56:19Z"))
                self.assertEqual([(s["id"], s["policies"], s["selectable"]) for s in meta["scopes"]],
                                 [("root", 3, True)])
                self.assertIs(meta["root_confirmed"], True)  # the reply has system settings
                self.assertEqual(meta["read_as"], {"user": "lab-super", "backend": "netconf"})
                self.assertEqual(meta["source"], {"database": "committed", "inheritance": True,
                                                  "groups_annotated": True})
                self.assertIs(meta["fixture"], False)
                device = payload["device"]
                self.assertEqual((device["status"], device["hostname"], device["model"], device["version"]),
                                 ("ok", "CRX-SRX-FW-01", "srx4100", "25.2R1-S1.4"))
                self.assertEqual(payload["config"], {"status": "ok", "filter": "full"})
                # Standalone by the cluster reply; no MNHA peer in the configuration read, which does not
                # prove there is none, so the mode stays unknown.
                ha = payload["ha"]
                self.assertEqual((ha["status"], ha["mode"]), ("ok", "unknown"))
                self.assertEqual(ha["checks"], {"cluster": "not-enabled", "mnha": "not-visible"})
                self.assertEqual((payload["management"]["status"], payload["management"]["managed"]), ("ok", True))
                if name == "get-configuration-inventory-with-time-zone":  # the other did not ask for it
                    clock = payload["clock"]
                    self.assertEqual((clock["status"], clock["configured"], clock["time_zone"]),
                                     ("ok", True, "US/Central"))
                scope = payload["scope"]
                self.assertEqual([r["id"] for r in scope["policies"]["rows"]], ROW_IDS)
                self.assertEqual(scope["warnings"], build_inventory(inner(name))["root"]["warnings"])
                text = snapshot_text(payload)
                for mark in SECRET_MARKS:
                    self.assertNotIn(mark, text)

    def test_read_only_class_is_denied_the_configuration(self) -> None:
        """AC-001-11 and -12 on the recorded refusals: the full filter is refused, the minimal retry is
        refused too, and the configuration panel is denied with no rows; the other panels keep their own
        state, and the device's text reaches the diagnostic log only."""
        dev = self.device(READ_ONLY)
        with self.assertLogs("jwicket", level="INFO") as logs:
            status, payload = self.snapshot(dev, "lab-view")
        self.assertEqual(status, 200)
        # One retry with the minimal filter, then the cluster status; no narrow MNHA read, since the
        # configuration was not read at all.
        self.assertEqual(dev.calls, [SOFTWARE, INVENTORY, INVENTORY_MINIMAL, CLUSTER])
        config = payload["config"]
        self.assertEqual((config["status"], config["message"]), ("denied", RpcDenied("x").public))
        self.assertNotIn("filter", config)
        self.assertIsNone(payload["scope"])
        self.assertEqual(payload["meta"]["scopes"], [])
        self.assertIs(payload["meta"]["root_confirmed"], False)
        self.assertEqual((payload["management"]["status"], payload["clock"]["status"]), ("denied", "denied"))
        self.assertEqual(payload["device"]["status"], "ok")
        self.assertEqual((payload["ha"]["status"], payload["ha"]["mode"]), ("ok", "unknown"))
        self.assertEqual(payload["ha"]["checks"], {"cluster": "not-enabled", "mnha": "not-read"})
        text = snapshot_text(payload)
        for device_text in DEVICE_TEXT:
            self.assertNotIn(device_text, text)
        self.assertTrue(any("permission denied" in line for line in logs.output))

    def test_read_only_class_log_reads_are_denied_when_sent(self) -> None:
        """The recorded log refusals through PyEzUserSession: each is RpcDenied. Over HTTP they are not
        sent, because the same class is refused the log configuration first (RecordedSrx4100HttpTests)."""
        session = PyEzUserSession(self.device(READ_ONLY), "lab-view")
        for rpc, params in (("get-log", {"filename": "messages"}), ("get-security-log-information", {}),
                            ("get-sec-log-report-detail-all", {"count": "5", "descending": True})):
            with self.subTest(rpc=rpc), self.assertRaises(RpcDenied):
                session.rpc(rpc, **params)
        with self.assertRaises(RpcDenied):
            session.get_configuration(LOGS_FILTER)


@unittest.skipUnless(pyez_importable(), "PyEZ is not installed (JWICKET_REQUIRE_PYEZ=1 fails instead)")
class PyezErrorStandInTests(unittest.TestCase):
    """``pyez_error`` raises what PyEZ itself raises for each recorded refusal."""

    def test_stand_in_matches_pyez(self) -> None:
        through_pyez = recorded.RecordedDenialThroughPyEZTests()
        for name in DENIED:
            with self.subTest(name=name):
                real = through_pyez.raised(name, name.startswith("get-configuration"))
                stand_in = pyez_error(name)
                self.assertEqual((type(stand_in).__name__, str(stand_in)), (type(real).__name__, str(real)))


class RecordedSrx4100HttpTests(ReplayCase):
    """The recorded replies over HTTP, signed in as each class: AC-004-02, -04 to -07, -09, -10 and -12 to
    -14 where these replies allow, and AC-001-09, -11, -13 and -16 for the inventory. Every response is
    checked for the outbound-SSH secret and device id (AC-001-13); no recorded reply holds either, so
    that check cannot fail on reply content (SECRET_MARKS)."""

    def setUp(self) -> None:
        self.clock = FakeClock()
        self.devices: Dict[str, RecordedDevice] = {}

        def open_session(user: str) -> PyEzUserSession:
            self.devices[user] = self.device(ACCOUNTS[user])
            return PyEzUserSession(self.devices[user], user)

        self.app = make_app(StaticBackend(open_session, name="netconf"), self.clock, fixture=False)
        self.srv = LiveServer(self.app)
        self.addCleanup(self.srv.stop)

    def sign_in(self, user: str) -> str:
        reply, cookie = self.srv.login(user)
        self.assertEqual(reply.status, 200, reply.body)
        return cookie

    def read(self, path: str, cookie: str, user: str) -> Tuple[Reply, List[Request]]:
        """A read after the per-operator floors, and the requests it sent to the device."""
        self.clock.advance(5)
        before = len(self.devices[user].calls)
        reply = self.srv.get(path, cookie)
        for mark in SECRET_MARKS:
            self.assertNotIn(mark.encode("utf-8"), reply.body, path)
        return reply, self.devices[user].calls[before:]

    def test_inventory_and_export(self) -> None:
        """AC-001-09 and -13, and the CSV export of the recorded rules in evaluation order."""
        cookie = self.sign_in("lab-super")
        reply, sent = self.read("/api/inventory", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, INVENTORY, CLUSTER]))
        body = reply.json()
        self.assertEqual([r["id"] for r in body["scope"]["policies"]["rows"]], ROW_IDS)
        self.assertEqual(body["config"]["status"], "ok")
        reply, sent = self.read("/api/inventory?scope=lsys:LS-1", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (404, [SOFTWARE, INVENTORY, CLUSTER]))  # no logical system
        self.assertEqual([s["id"] for s in reply.json()["scopes"]], ["root"])
        reply, sent = self.read("/api/export?format=csv", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, INVENTORY, CLUSTER]))
        self.assertRegex(reply.headers["content-disposition"],
                         r'^attachment; filename="jwicket-CRX-SRX-FW-01-root-\d{8}T\d{6}Z\.csv"$')
        # A title line and the column names, then one line per rule in evaluation order.
        title, header, *records = csv.reader(io.StringIO(reply.body.decode("utf-8")))
        self.assertTrue(title[0].startswith("# J-Wicket policy inventory"))
        named = [dict(zip(header, record)) for record in records]
        self.assertEqual([(r["kind"], r["name"], r["action"]) for r in named],
                         [("zone", "INET_SIM1_to_INTERNET-1", "permit"), ("zone", "INET_SIM2_to_INTERNET-1", "permit"),
                          ("global", "GLOBAL_DENY_ALL", "deny")])

    def test_read_only_inventory_is_denied(self) -> None:
        """AC-001-11 over HTTP: the configuration panel is denied with no rows, and there is nothing to export."""
        cookie = self.sign_in("lab-view")
        with self.assertLogs("jwicket", level="INFO"):
            reply, sent = self.read("/api/inventory", cookie, "lab-view")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, INVENTORY, INVENTORY_MINIMAL, CLUSTER]))
        body = reply.json()
        self.assertEqual(body["config"]["status"], "denied")
        self.assertIsNone(body["scope"])
        for device_text in DEVICE_TEXT:
            self.assertNotIn(device_text.encode("utf-8"), reply.body)
        with self.assertLogs("jwicket", level="INFO"):
            reply, _ = self.read("/api/export?format=csv", cookie, "lab-view")
        self.assertEqual(reply.status, 409)  # no policies to export

    def test_sessions_list(self) -> None:
        """AC-004-02 and -04: 43 active sessions, under the listing limit, so the list is read."""
        cookie = self.sign_in("lab-super")
        reply, sent = self.read("/api/sessions", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SUMMARY, SESSION_LIST]))
        body = reply.json()
        summary = body["summary"]
        self.assertEqual((summary["status"], summary["active"], summary["max"]), ("ok", 43, 10485760))
        self.assertEqual((summary["valid"], summary["invalidated"], summary["cached"]), (21, 22, False))
        self.assertEqual(body["matching"], 43)
        self.assertLessEqual(body["matching"], S.MAX_UNFILTERED)
        self.assertEqual((body["meta"]["device_filters"], body["meta"]["rows"]), ({}, "list"))
        table = body["sessions"]
        self.assertEqual((table["status"], table["returned"], table["device_count"], table["truncated"]),
                         ("ok", 25, 25, False))
        rows = table["rows"]
        self.assertEqual(len({r["id"] for r in rows}), 25)
        self.assertEqual({(r["policy"], r["policy_index"]) for r in rows},
                         {("INET_SIM1_to_INTERNET-1", "4"), ("self-traffic-policy", "1")})
        self.assertEqual({r["location"] for r in rows}, {None})  # one SPU: no location in the reply
        self.assertEqual({(r["nat"]["source"], r["nat"]["destination"]) for r in rows}, {(True, False), (False, False)})
        for row in rows:
            self.assertEqual((row["in"]["direction"], row["out"]["direction"]), ("In", "Out"))
            self.assertIsInstance(row["in"]["bytes"], int)

    def test_sessions_guards(self) -> None:
        """AC-004-05 on the recorded replies: no device request without sign-in, outside the root scope,
        or within the 1.5 s floor; the same request within the floor is answered from the read just made."""
        cookie = self.sign_in("lab-super")
        self.assertEqual(self.srv.get("/api/sessions").status, 401)
        reply, sent = self.read("/api/sessions?scope=lsys:LS-1", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (400, []))
        reply, sent = self.read("/api/sessions", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SUMMARY, SESSION_LIST]))
        again = self.srv.get("/api/sessions", cookie)
        self.assertEqual((again.status, again.json()["meta"].get("reused")), (200, True))
        refused = self.srv.get("/api/sessions?dport=443", cookie)
        self.assertEqual(refused.status, 429)
        self.assertIn("retry-after", refused.headers)
        self.assertEqual(self.devices["lab-super"].calls, [SUMMARY, SESSION_LIST])

    def test_log_sources(self) -> None:
        """AC-004-07 and -09: configured files, the structured-data flag, stream mode with its host, and
        neither a report nor a buffer source in stream mode with no report configured."""
        cookie = self.sign_in("lab-super")
        reply, sent = self.read("/api/logs/sources", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, LOG_CONFIG]))
        sources = reply.json()["sources"]
        self.assertEqual(sources["status"], "ok")
        self.assertEqual([(f["name"], f["structured_data"], f["inactive"]) for f in sources["files"]],
                         [("interactive-commands", False, False), ("messages", False, False),
                          ("sdcloud-messages", True, False)])
        self.assertNotIn("assumed", sources["files"][1])  # messages is configured, not assumed
        traffic = sources["traffic"]
        self.assertEqual((traffic["mode"], traffic["effective_mode"], traffic["report"]), ("stream", "stream", False))
        self.assertEqual([(s["host"], s["port"]) for s in traffic["streams"]],
                         [("srx.sdcloud.juniperclouds.net", "6514")])
        self.assertEqual(sources["databases"], [])
        self.assertTrue(sources["self_noise"])

    def test_messages_excerpt_tail(self) -> None:
        """AC-004-10 and -12 on the recorded excerpt: the last N lines first, nothing new on the next read
        of the same reply, a contains filter with its drop count, and a bad cursor refused unread."""
        cookie = self.sign_in("lab-super")
        reply, sent = self.read("/api/logs?file=messages&lines=5", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, LOG_CONFIG, MESSAGES]))
        log = reply.json()["log"]
        self.assertEqual((log["status"], len(log["lines"]), log["window"], log["dropped"], log["reset"]),
                         ("ok", 5, 15, 10, False))
        self.assertTrue(log["lines"][-1].endswith("error:00000006:lib(0):func(0):EVP lib."))
        reply, sent = self.read(f"/api/logs?file=messages&cursor={log['cursor']}", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [MESSAGES]))
        again = reply.json()["log"]
        self.assertEqual((again["lines"], again["reset"], again["cursor"]), ([], False, log["cursor"]))
        reply, sent = self.read("/api/logs?file=messages&lines=2&contains=sshd%5B", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [MESSAGES]))
        matched = reply.json()["log"]
        self.assertEqual((len(matched["lines"]), matched["dropped"]), (2, 3))
        self.assertTrue(all("sshd[" in line for line in matched["lines"]))
        reply, sent = self.read("/api/logs?file=messages&cursor=garbage", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (400, []))

    def test_buffer_disabled(self) -> None:
        """AC-004-14: in stream mode the device answers the buffer read with security logs disabled."""
        cookie = self.sign_in("lab-super")
        reply, sent = self.read("/api/logs?source=buffer", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, LOG_CONFIG, BUFFER]))
        body = reply.json()
        log = body["log"]
        self.assertEqual((log["status"], log["events"], log["lines"], log["disabled"]), ("ok", [], [], True))
        self.assertTrue(body["meta"]["self_noise"])

    def test_report_with_no_records(self) -> None:
        """AC-004-13: a first report read sends ``descending``; the recorded wrapper holds no records."""
        cookie = self.sign_in("lab-super")
        reply, sent = self.read("/api/logs?source=report&type=all&count=5", cookie, "lab-super")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, LOG_CONFIG, REPORT_ALL]))
        log = reply.json()["log"]
        self.assertEqual((log["status"], log["lines"], log["type"]), ("ok", [], "all"))

    def test_read_only_class_log_reads(self) -> None:
        """AC-004-06: the recorded refusal of the log configuration makes the sources and every log source
        denied with no lines, read once per cache period, and no log read is sent."""
        cookie = self.sign_in("lab-view")
        with self.assertLogs("jwicket", level="INFO"):
            reply, sent = self.read("/api/logs/sources", cookie, "lab-view")
        self.assertEqual((reply.status, sent), (200, [SOFTWARE, LOG_CONFIG]))
        sources = reply.json()["sources"]
        self.assertEqual((sources["status"], sources["message"]), ("denied", RpcDenied("x").public))
        for path in ("/api/logs?file=messages", "/api/logs?source=buffer", "/api/logs?source=report&type=all&count=5"):
            with self.subTest(path=path):
                reply, sent = self.read(path, cookie, "lab-view")
                self.assertEqual((reply.status, sent), (200, []))
                log = reply.json()["log"]
                self.assertEqual((log["status"], log["lines"]), ("denied", []))
                for device_text in DEVICE_TEXT:
                    self.assertNotIn(device_text.encode("utf-8"), reply.body)


if __name__ == "__main__":
    unittest.main()
