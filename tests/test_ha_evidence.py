"""Restricted-operator read honesty: why HA is what it is, the refused-filter fallback, root_confirmed.

Each snapshot test pins the RPCs J-Wicket sends, in order, because Junos logs every read. A fallback
is made only after the full filter is rejected or refused. One that succeeds costs up to two extra
configuration reads: the minimal retry, then the narrow MNHA read unless a cluster reply was
recognised. A refused retry costs one. Device text never reaches the payload: it goes to the
diagnostic log only.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple
from xml.etree import ElementTree

from helpers import FakeClock, FakeDevice, make_app, xml

from jwicket import api
from jwicket.auth.sessions import WebSession
from jwicket.junos import facts
from jwicket.junos.errors import (
    RpcDenied,
    RpcFailed,
    RpcTimeout,
    RpcUnsupported,
    classify,
    classify_text,
)
from jwicket.junos.inventory import root_confirmed
from jwicket.junos.session import (
    FALLBACK_DENIED,
    FALLBACK_UNSUPPORTED,
    INVENTORY_FILTER,
    INVENTORY_FILTER_MINIMAL,
    MNHA_FILTER,
)
from jwicket.junos.xmlutil import local

REC = Path(__file__).resolve().parent / "fixtures" / "recorded-srx4100-25.2R1-S1.4"

CLUSTER_CHECKS = {"cluster", "not-enabled", "denied", "unsupported", "failed", "unrecognised"}
MNHA_CHECKS = {"configured", "deactivated", "not-visible", "denied", "unsupported", "failed", "not-read", "skipped"}

SW = xml("<software-information><host-name>fw1</host-name><product-model>srx4100</product-model>"
         "<junos-version>25.2R1-S1.4</junos-version></software-information>")
SECURITY = ("<security><policies><policy><from-zone-name>a</from-zone-name><to-zone-name>b</to-zone-name>"
            "<policy><name>p</name><match><source-address>any</source-address><destination-address>any"
            "</destination-address><application>any</application></match><then><permit/></then></policy>"
            "</policy></policies></security>")
SECURITY_ONLY = xml(f"<configuration>{SECURITY}</configuration>")
PEER = "<peer-id><name>peer-b</name><peer-ip>192.0.2.2</peer-ip></peer-id>"
MNHA_CFG = xml(f"<configuration>{SECURITY}<chassis><high-availability>{PEER}</high-availability></chassis>"
               "</configuration>")
CLUSTER_OFF = xml("<error><message>Chassis cluster is not enabled</message></error>")
MARKER = "MARKER-DEVICE-TEXT"


def recorded(name: str) -> Any:
    """The element inside a recorded <rpc-reply>, as PyEZ hands it over (as test_recorded.inner)."""
    root = ElementTree.parse(REC / f"{name}.xml").getroot()
    kids = [k for k in root if isinstance(k.tag, str)]
    return kids[0] if len(kids) == 1 else root


class RpcError(Exception):
    """Stands in for PyEZ's RpcError, which classify() recognises by message, not by import."""


def recorded_refusal(name: str) -> BaseException:
    """A recorded configuration refusal (one <rpc-error> per element), classified as the daemon would."""
    root = ElementTree.parse(REC / f"{name}.xml").getroot()
    messages = [e.text or "" for e in root.iter() if local(e.tag) == "error-message"]
    return classify(RpcError("; ".join(messages)))


class ScriptedDevice(FakeDevice):
    """Answers each configuration read by its filter: ``filters`` maps a filter to a reply or an error."""

    def __init__(self, replies: Dict[str, Any], filters: Dict[str, Any]) -> None:
        super().__init__("alice", replies)
        self.filters = filters

    def get_configuration(self, filter_xml: str) -> Any:
        self.calls.append(("get-configuration", filter_xml))
        found = self.filters.get(filter_xml)
        if isinstance(found, BaseException):
            raise found
        if found is None:
            raise AssertionError(f"unexpected configuration filter {filter_xml!r}")
        return found


def sequence(dev: FakeDevice) -> List[Tuple[str, Any]]:
    """The calls as (RPC, filter) pairs; RPC parameters are left out (none of these reads has any)."""
    return [(name, arg if name == "get-configuration" else None) for name, arg in dev.calls]


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.app = make_app(None, FakeClock())
        self.app.wall_clock = lambda: 1795500000.0

    def session(self, device: FakeDevice) -> WebSession:
        _token, sess = self.app.sessions.create(user=device.user, backend="netconf", device=device, source="127.0.0.1")
        return sess

    def read(self, dev: FakeDevice, *, logs: bool = False) -> Dict[str, Any]:
        if logs:
            with self.assertLogs("jwicket", level="INFO") as self.logged:
                status, payload = api.read_snapshot(self.app, self.session(dev), "root")
        else:
            status, payload = api.read_snapshot(self.app, self.session(dev), "root")
        self.assertEqual(status, 200)
        self.check_shape(payload)
        return payload

    def check_shape(self, payload: Dict[str, Any]) -> None:
        ha = payload["ha"]
        self.assertIn(ha["checks"]["cluster"], CLUSTER_CHECKS)
        self.assertIn(ha["checks"]["mnha"], MNHA_CHECKS)
        if ha["mode"] != "chassis-cluster":
            self.assertTrue(ha["message"])
        if ha["checks"]["mnha"] in ("denied", "unsupported", "failed"):
            self.assertEqual(ha["status"], ha["checks"]["mnha"])  # the narrow MNHA read's state, one word
        self.assertIsInstance(payload["meta"]["root_confirmed"], bool)
        if not payload["meta"]["root_confirmed"]:
            # Only the warning that doubts it may name the root system's configuration.
            for warning in payload["warnings"]:
                if "root system" in warning:
                    self.assertTrue(warning.startswith("J-Wicket cannot confirm that this is the root system's"),
                                    warning)
        text = json.dumps(payload)
        self.assertNotIn(MARKER, text)
        self.assertNotIn("192.0.2.2", text)

    def full(self, config: Any, cluster: Any) -> Tuple[Dict[str, Any], FakeDevice]:
        dev = FakeDevice("alice", {"get-software-information": SW, "get-configuration": config,
                                   "get-chassis-cluster-status": cluster})
        return self.read(dev, logs=isinstance(cluster, BaseException)), dev


class HaEvidenceTests(Base):
    """One test per evidence combination (governance section 7, HA follow-up bullets 1 and 2)."""

    def test_recorded_super_user_replay_is_unknown_not_standalone(self) -> None:
        dev = FakeDevice("alice", {
            "get-software-information": recorded("get-software-information"),
            "get-configuration": recorded("get-configuration-inventory-with-time-zone"),
            "get-chassis-cluster-status": recorded("get-chassis-cluster-status"),
        })
        payload = self.read(dev)
        self.assertEqual(payload["ha"], {
            "status": "ok", "mode": "unknown",
            "message": ("Chassis cluster is not enabled. No active Multinode HA peer is visible in the configuration "
                        "J-Wicket read: it may not be configured, or your login class may not view it."),
            "checks": {"cluster": "not-enabled", "mnha": "not-visible"},
        })
        self.assertEqual(sequence(dev), [("get-software-information", None), ("get-configuration", INVENTORY_FILTER),
                                         ("get-chassis-cluster-status", None)])
        # The reply holds the time zone and the outbound-ssh client: global parts only the root has.
        self.assertIs(payload["meta"]["root_confirmed"], True)
        self.assertFalse(any("cannot confirm" in w for w in payload["warnings"]))

    def test_configuration_denied_names_the_refusal_and_reads_no_more(self) -> None:
        """The read-only class's shape: both filters refused, one rpc-error per element."""
        dev = ScriptedDevice(
            {"get-software-information": SW, "get-chassis-cluster-status": recorded("get-chassis-cluster-status")},
            {INVENTORY_FILTER: recorded_refusal("get-configuration-inventory-denied"),
             INVENTORY_FILTER_MINIMAL: recorded_refusal("get-configuration-inventory-minimal-denied")},
        )
        payload = self.read(dev, logs=True)
        self.assertEqual(sequence(dev), [
            ("get-software-information", None), ("get-configuration", INVENTORY_FILTER),
            ("get-configuration", INVENTORY_FILTER_MINIMAL), ("get-chassis-cluster-status", None)])
        self.assertEqual(payload["config"]["status"], "denied")
        self.assertIsNone(payload["scope"])
        self.assertEqual(payload["management"]["status"], "denied")
        self.assertEqual(payload["clock"]["status"], "denied")
        self.assertEqual(payload["ha"], {
            "status": "ok", "mode": "unknown",
            "message": ("Chassis cluster is not enabled. Multinode HA settings were not read: your login class may "
                        "not view the configuration."),
            "checks": {"cluster": "not-enabled", "mnha": "not-read"},
        })
        self.assertIs(payload["meta"]["root_confirmed"], False)
        # Nothing was shown, so there is no scope to doubt and no fallback to describe.
        self.assertNotIn(FALLBACK_DENIED, payload["warnings"])
        self.assertFalse(any("cannot confirm" in w for w in payload["warnings"]))

    def test_configuration_failed_is_not_retried(self) -> None:
        payload, dev = self.full(RpcTimeout(f"late {MARKER}"), CLUSTER_OFF)
        self.assertEqual(sequence(dev), [("get-software-information", None), ("get-configuration", INVENTORY_FILTER),
                                         ("get-chassis-cluster-status", None)])
        self.assertEqual(payload["config"]["status"], "failed")
        self.assertEqual(payload["ha"]["checks"], {"cluster": "not-enabled", "mnha": "not-read"})
        self.assertEqual((payload["ha"]["status"], payload["ha"]["mode"]), ("ok", "unknown"))
        self.assertEqual(payload["ha"]["message"], "Chassis cluster is not enabled. Multinode HA settings were not "
                                                   "read: the configuration could not be read.")

    def test_cluster_denied_raised_or_in_the_body(self) -> None:
        for cluster in (RpcDenied(f"error: permission denied {MARKER}"),
                        xml(f"<error><message>error: permission denied {MARKER}</message></error>")):
            with self.subTest(cluster=cluster), self.assertLogs("jwicket.api", level="INFO") as logged:
                dev = FakeDevice("alice", {"get-software-information": SW, "get-configuration": SECURITY_ONLY,
                                           "get-chassis-cluster-status": cluster})
                payload = self.read(dev)
                self.assertEqual(payload["ha"], {
                    "status": "denied", "mode": "unknown",
                    "message": ("Chassis cluster status was not read: your login class does not allow it. No active "
                                "Multinode HA peer is visible in the configuration J-Wicket read: it may not be "
                                "configured, or your login class may not view it."),
                    "checks": {"cluster": "denied", "mnha": "not-visible"},
                })
                self.assertIn(MARKER, "\n".join(logged.output))  # the device text is kept for the lab

    def test_other_cluster_states(self) -> None:
        cases = (
            (RpcUnsupported("unknown command"), "unsupported", "unsupported",
             "Chassis cluster status was not read: the device reported the request as unsupported."),
            (RpcFailed("boom"), "failed", "failed", "Chassis cluster status could not be read."),
            (xml("<error><message>error: something new</message></error>"), "failed", "failed",
             "Chassis cluster status could not be read."),
            (xml("<rpc-reply><ok/></rpc-reply>"), "unrecognised", "ok",
             "The chassis cluster status reply was not one J-Wicket recognises."),
        )
        for cluster, check, status, text in cases:
            with self.subTest(cluster=cluster):
                logs = isinstance(cluster, BaseException) or local(cluster.tag) == "error"
                dev = FakeDevice("alice", {"get-software-information": SW, "get-configuration": SECURITY_ONLY,
                                           "get-chassis-cluster-status": cluster})
                payload = self.read(dev, logs=logs)
                self.assertEqual(payload["ha"]["checks"], {"cluster": check, "mnha": "not-visible"})
                self.assertEqual((payload["ha"]["status"], payload["ha"]["mode"]), (status, "unknown"))
                self.assertTrue(payload["ha"]["message"].startswith(text + " No active Multinode HA peer"))

    def test_mnha_configured_is_one_of_two_devices_with_peer_health_not_checked(self) -> None:
        for cluster in (CLUSTER_OFF, RpcDenied("no")):
            with self.subTest(cluster=cluster):
                payload, _dev = self.full(MNHA_CFG, cluster)
                ha = payload["ha"]
                self.assertEqual((ha["status"], ha["mode"], ha["basis"], ha["peer_health"]),
                                 ("ok", "mnha", "configuration", "not-checked"))
                self.assertEqual(ha["checks"]["mnha"], "configured")
                self.assertEqual(ha["message"], (
                    "Multinode High Availability is configured. J-Wicket shows only this independent node. "
                    "In a two-node deployment, this is one of two independent devices. "
                    "Peer health and failover were not checked."))
                # A chassis statement is a global part: the reply is the root's (inferred).
                self.assertIs(payload["meta"]["root_confirmed"], True)

    def test_cluster_reply_skips_mnha(self) -> None:
        payload, _dev = self.full(MNHA_CFG, xml("<chassis-cluster-status><cluster-id>1</cluster-id>"
                                                "</chassis-cluster-status>"))
        self.assertEqual(payload["ha"]["mode"], "chassis-cluster")
        self.assertEqual(payload["ha"]["checks"], {"cluster": "cluster", "mnha": "skipped"})


class RefusedFilterFallbackTests(Base):
    """Problem 2: a class that may not view chassis keeps its policy inventory (dev3 Trial 1)."""

    def trial1(self, mnha: Any) -> Tuple[Dict[str, Any], ScriptedDevice]:
        # `security system trace view` on SRX4100 25.2R1-S1.4: Junos refused the full filter at chassis
        # (docs/evidence/2026-11-26-srx4100-dev3). The fallback answers; the MNHA read is under chassis.
        dev = ScriptedDevice(
            {"get-software-information": SW, "get-chassis-cluster-status": recorded("get-chassis-cluster-status")},
            {INVENTORY_FILTER: RpcDenied(f"error: permission denied: chassis {MARKER}"),
             INVENTORY_FILTER_MINIMAL: SECURITY_ONLY, MNHA_FILTER: mnha},
        )
        return self.read(dev, logs=True), dev

    def test_trial1_call_sequence_and_payload(self) -> None:
        payload, dev = self.trial1(RpcDenied(f"error: permission denied: chassis {MARKER}"))
        self.assertEqual(sequence(dev), [
            ("get-software-information", None),
            ("get-configuration", INVENTORY_FILTER),
            ("get-configuration", INVENTORY_FILTER_MINIMAL),
            ("get-chassis-cluster-status", None),
            ("get-configuration", MNHA_FILTER),
        ])
        self.assertEqual(payload["config"], {"status": "ok", "filter": "minimal", "fallback": "denied"})
        self.assertEqual(len(payload["scope"]["policies"]["rows"]), 1)
        self.assertIn(FALLBACK_DENIED, payload["warnings"])
        self.assertNotIn(FALLBACK_UNSUPPORTED, payload["warnings"])
        self.assertIn("[edit chassis]", FALLBACK_DENIED)
        self.assertEqual(payload["management"], api.DENIED_MANAGEMENT)
        self.assertEqual(payload["clock"], api.DENIED_CLOCK)
        self.assertNotIn("managed", payload["management"])
        # Mode stays unknown; the cluster evidence is kept; the MNHA read's refusal is the panel state.
        self.assertEqual(payload["ha"], {
            "status": "denied", "mode": "unknown",
            "message": ("Chassis cluster is not enabled. Multinode HA settings were not read: your login class may "
                        "not view [edit chassis high-availability]."),
            "checks": {"cluster": "not-enabled", "mnha": "denied"},
        })
        self.assertIs(payload["meta"]["root_confirmed"], False)
        self.assertIn("J-Wicket cannot confirm that this is the root system's configuration: the narrower read asks "
                      "for nothing that only the root system has. If alice's login class is bound to a logical or "
                      "tenant system, this is that system's configuration, not the root.", payload["warnings"])
        self.assertEqual(payload["meta"]["scopes"][0]["id"], "root")

    def test_fallback_path_never_confirms_the_root_even_with_a_visible_peer(self) -> None:
        payload, _dev = self.trial1(MNHA_CFG)
        self.assertEqual(payload["ha"]["mode"], "mnha")
        self.assertIs(payload["meta"]["root_confirmed"], False)

    def test_fallback_mnha_failure_kinds(self) -> None:
        cases = (
            (RpcTimeout("late"), "failed", "failed", "Multinode HA settings could not be read."),
            (xml("<rpc-reply><ok/></rpc-reply>"), "failed", "failed", "Multinode HA settings could not be read."),
            (RpcUnsupported(f"syntax error {MARKER}"), "unsupported", "unsupported",
             "Multinode HA settings were not read: the device reported the request as unsupported."),
            (xml("<configuration/>"), "ok", "not-visible", "No active Multinode HA peer is visible"),
        )
        for mnha, status, check, reason in cases:
            with self.subTest(mnha=mnha):
                payload, _dev = self.trial1(mnha)
                self.assertEqual((payload["ha"]["status"], payload["ha"]["mode"]), (status, "unknown"))
                self.assertEqual(payload["ha"]["checks"], {"cluster": "not-enabled", "mnha": check})
                self.assertTrue(payload["ha"]["message"].startswith("Chassis cluster is not enabled. " + reason))

    def test_fallback_warnings_never_say_the_reply_is_the_root(self) -> None:
        """Gap 6: the fallback asks for nothing only the root system has, so no warning may say it is."""
        for fallback in (FALLBACK_DENIED, FALLBACK_UNSUPPORTED):
            with self.subTest(fallback=fallback):
                self.assertNotIn("root", fallback)
        unsupported = ScriptedDevice(
            {"get-software-information": SW, "get-chassis-cluster-status": CLUSTER_OFF},
            {INVENTORY_FILTER: RpcUnsupported("syntax error: tenants"), INVENTORY_FILTER_MINIMAL: SECURITY_ONLY,
             MNHA_FILTER: xml("<configuration/>")},
        )
        payload = self.read(unsupported, logs=True)
        self.assertEqual(payload["config"], {"status": "ok", "filter": "minimal", "fallback": "unsupported"})
        self.assertIn(FALLBACK_UNSUPPORTED, payload["warnings"])
        self.assertIs(payload["meta"]["root_confirmed"], False)  # check_shape holds every warning to it


class ClusterParserTests(unittest.TestCase):
    """facts.cluster reads in-body errors with errors.classify's narrow patterns."""

    def test_recorded_not_enabled_stays_standalone(self) -> None:
        self.assertEqual(facts.cluster(recorded("get-chassis-cluster-status")), {"status": "ok", "mode": "standalone"})

    def test_in_body_errors_are_raised_by_kind(self) -> None:
        for message, kind in (("error: permission denied", RpcDenied), ("error: syntax error", RpcUnsupported),
                              ("error: something new", RpcFailed), ("", RpcFailed)):
            with self.subTest(message=message):
                body = f"<message>{message}</message>" if message else ""
                with self.assertRaises(kind) as caught:
                    facts.cluster(xml(f"<xnm:error xmlns:xnm='urn:x'>{body}</xnm:error>"))
                self.assertIs(type(caught.exception), kind)

    def test_classify_text_matches_classify(self) -> None:
        for text in ("error: permission denied", "not authorized", "syntax error", "unknown command", "odd"):
            with self.subTest(text=text):
                self.assertIs(type(classify_text(text)), type(classify(RpcError(text))))


class RootConfirmedTests(unittest.TestCase):
    """Gap 6, narrowed: basis inferred, pending a restricted-class device trial (DW-3)."""

    def test_global_parts_or_other_systems_confirm_the_root(self) -> None:
        for extra in ("<system><time-zone>UTC</time-zone></system>",
                      "<system><services><outbound-ssh><client><name>c</name></client></outbound-ssh></services>"
                      "</system>",
                      f"<chassis><high-availability>{PEER}</high-availability></chassis>",
                      "<logical-systems><name>LS-1</name></logical-systems>",
                      "<tenants><name>T-1</name></tenants>"):
            with self.subTest(extra=extra):
                self.assertIs(root_confirmed(xml(f"<configuration>{SECURITY}{extra}</configuration>")), True)

    def test_security_only_or_empty_globals_do_not(self) -> None:
        for extra in ("", "<system/>", "<chassis/>", "<logical-systems/>", "<applications/>"):
            with self.subTest(extra=extra):
                self.assertIs(root_confirmed(xml(f"<configuration>{SECURITY}{extra}</configuration>")), False)

    def test_snapshot_warns_when_not_confirmed(self) -> None:
        app = make_app(None, FakeClock())
        dev = FakeDevice("alice", {"get-software-information": SW, "get-configuration": SECURITY_ONLY,
                                   "get-chassis-cluster-status": CLUSTER_OFF})
        _token, sess = app.sessions.create(user="alice", backend="netconf", device=dev, source="127.0.0.1")
        _status, payload = api.read_snapshot(app, sess, "root")
        self.assertIs(payload["meta"]["root_confirmed"], False)
        self.assertIn("J-Wicket cannot confirm that this is the root system's configuration: the reply has no system "
                      "or chassis settings and no logical or tenant systems. If alice's login class is bound to a "
                      "logical or tenant system, this is that system's configuration, not the root.",
                      payload["warnings"])
        self.assertEqual(payload["scope"]["id"], "root")
        self.assertEqual(payload["scope"]["label"], "Root system")


if __name__ == "__main__":
    unittest.main()
