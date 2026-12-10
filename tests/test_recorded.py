"""Q-REL-01: J-Wicket's parsers on replies recorded from a lab SRX4100, Junos 25.2R1-S1.4.

The replies are whole NETCONF <rpc-reply> documents (tests/fixtures/recorded-srx4100-25.2R1-S1.4/
SOURCE.md). PyEZ hands the parsers the single element inside the reply, and so does ``inner`` here.
Live values (session counts, CPU) are checked for shape and consistency, not for one number, except
where the file is the record and the number is part of what it shows. The ``-denied`` replies were
recorded as a ``read-only`` class account (the ``view`` permission only) on 8 December 2026.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from jwicket.junos import facts, health
from jwicket.junos import logs as L
from jwicket.junos import sessions as S
from jwicket.junos.errors import RpcDenied, RpcUnsupported, classify
from jwicket.junos.inventory import configuration_root, list_scopes
from jwicket.junos.xmlutil import local

REC = Path(__file__).resolve().parent / "fixtures" / "recorded-srx4100-25.2R1-S1.4"
# Set by CI's install-autospec job, which installs PyEZ: there a missing PyEZ fails instead of skipping.
REQUIRE_PYEZ = os.environ.get("JWICKET_REQUIRE_PYEZ") == "1"


def pyez_importable() -> bool:
    """Whether PyEZ and ncclient import; with ``JWICKET_REQUIRE_PYEZ=1`` their absence is a failure."""
    try:
        import jnpr.junos  # noqa: F401
        import ncclient  # noqa: F401
    except ImportError as exc:
        if REQUIRE_PYEZ:
            raise AssertionError(f"JWICKET_REQUIRE_PYEZ=1 but PyEZ is missing: {exc}") from exc
        return False
    return True


def inner(name: str) -> Any:
    root = ElementTree.parse(REC / f"{name}.xml").getroot()
    kids = [k for k in root if isinstance(k.tag, str)]
    return kids[0] if len(kids) == 1 else root


def rpc_errors(name: str) -> list:
    """(error-tag, error-message, bad-element) of each <rpc-error> in a recorded reply."""
    root = ElementTree.parse(REC / f"{name}.xml").getroot()

    def leaf(error: Any, tag: str) -> Any:
        return next((e.text for e in error.iter() if local(e.tag) == tag), None)

    return [(leaf(e, "error-tag"), leaf(e, "error-message"), leaf(e, "bad-element"))
            for e in root if local(e.tag) == "rpc-error"]


# The read-only class's refusals, in the order the device listed them. The configuration reads are
# refused per top-level element J-Wicket asked for, not answered with those parts left out.
DENIED = {
    "get-configuration-inventory-denied": [
        "security", "applications", "logical-systems", "security", "applications", "tenants", "security",
        "applications", "system", "services", "services", "chassis"],
    "get-configuration-inventory-minimal-denied": ["security", "applications"],
    "get-configuration-logs-denied": ["system", "security"],
    "get-log-denied": ["get-log"],
    "get-security-log-information-denied": ["get-security-log-information"],
    "get-sec-log-report-detail-all-denied": ["get-sec-log-report-detail-all"],
}


class RpcError(Exception):
    """Stands in for PyEZ's RpcError, which classify() recognises by message, not by import."""


class RecordedReplyTests(unittest.TestCase):
    def test_software(self) -> None:
        got = facts.software(inner("get-software-information"))
        self.assertEqual((got["status"], got["hostname"], got["model"], got["version"]),
                         ("ok", "CRX-SRX-FW-01", "srx4100", "25.2R1-S1.4"))
        self.assertEqual(got["nodes"], [])

    def test_standalone_cluster_status_is_unsupported(self) -> None:
        reply = ElementTree.parse(REC / "get-chassis-cluster-status.xml").getroot()
        message = next(e.text for e in reply.iter() if e.tag.endswith("message"))
        self.assertEqual(message, "error: Chassis cluster is not enabled")
        self.assertIsInstance(classify(RpcError(message)), RpcUnsupported)
        # PyEZ returns this error element rather than raising: the parser must read it as standalone.
        self.assertEqual(facts.cluster(inner("get-chassis-cluster-status")), {"status": "ok", "mode": "standalone"})
        self.assertEqual(facts.cluster(reply), {"status": "ok", "mode": "standalone"})
        # The denial wording seen for a read-only class (jwicket.log on the same device).
        self.assertIsInstance(classify(RpcError("error: permission denied")), RpcDenied)

    def test_summary_splits_valid_and_invalidated(self) -> None:
        got = S.parse_summary(inner("get-flow-session-information-summary"))
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["max"], 10485760)
        self.assertEqual(got["active"], got["valid"] + got["invalidated"])
        self.assertEqual((got["active"], got["valid"], got["invalidated"]), (43, 21, 22))

    def test_session_list(self) -> None:
        got = S.parse_sessions(inner("get-flow-session-information"), S.MAX_LIMIT)
        self.assertEqual(got["status"], "ok")
        rows = got["rows"]
        self.assertEqual(len(rows), 25)
        for row in rows:
            with self.subTest(id=row["id"]):
                self.assertTrue(row["id"].isdigit())
                self.assertIn(row["in"]["proto"], ("tcp", "udp", "icmp", "icmp6", "gre", "esp"))
                self.assertIsInstance(row["in"]["bytes"], int)
                self.assertTrue(row["policy"])
                self.assertTrue(row["in"]["iface"])
                # Spec 004 section 5.2: sess-state fills validity; state reads only session-state,
                # which these rows lack, so it is None. Each wing's tunnel-id fills tunnel, with
                # tunnel-type kept in the wing's extra.
                self.assertEqual((row["status"], row["state"], row["validity"]), ("Normal", None, "Valid"))
                self.assertNotIn("sess-state", row["extra"])
                self.assertNotIn("session-state", row["extra"])
                for wing in (row["in"], row["out"]):
                    self.assertEqual((wing["tunnel"], wing["extra"]["tunnel-type"]), ("0", "None"))
                    self.assertNotIn("tunnel-id", wing["extra"])
        self.assertEqual(len({r["id"] for r in rows}), len(rows))

    def test_log_sources_stream_mode(self) -> None:
        sw = facts.software(inner("get-software-information"))
        got = L.sources(configuration_root(inner("get-configuration-logs")), sw["model"], sw["version"])
        self.assertEqual(got["status"], "ok")
        self.assertEqual(got["traffic"]["effective_mode"], "stream")
        self.assertEqual([s["host"] for s in got["traffic"]["streams"]], ["srx.sdcloud.juniperclouds.net"])
        self.assertEqual([f["name"] for f in got["files"]], ["interactive-commands", "messages", "sdcloud-messages"])

    def test_security_log_buffer_disabled(self) -> None:
        self.assertEqual(L.buffer_events(inner("get-security-log-information")),
                         {"events": [], "lines": [], "disabled": True})

    def test_inventory_and_central_management(self) -> None:
        config = configuration_root(inner("get-configuration-inventory"))
        self.assertEqual([s[0] for s in list_scopes(config)], ["root"])
        cm = facts.central_management(config)
        self.assertTrue(cm["managed"])
        self.assertEqual(cm["clients"], [{
            "client": "EMS-srx.sdcloud.juniperclouds.net", "targets": ["srx.sdcloud.juniperclouds.net:7804"],
            "services": ["netconf"], "inactive": False}])

    def test_inventory_reply_holds_no_outbound_ssh_secret(self) -> None:
        for name in ("get-configuration-inventory.xml", "get-configuration-inventory-with-time-zone.xml"):
            with self.subTest(name=name):
                text = (REC / name).read_text(encoding="utf-8")
                self.assertNotIn("<secret>", text)
                self.assertNotIn("<device-id>", text)

    def test_health(self) -> None:
        engines = health.route_engines(inner("get-route-engine-information"))["engines"]
        self.assertEqual(len(engines), 1)
        cpu = engines[0]["cpu"]
        self.assertAlmostEqual(cpu["busy"] + cpu["idle"], 100.0)
        units = health.spus(inner("get-performance-summary-information"))["units"]
        self.assertEqual([(u["fpc"], u["pic"]) for u in units], [(0, 0)])

    def test_inventory_with_time_zone(self) -> None:
        # Recorded on 8 December 2026 with the filter J-Wicket sends now, which also asks for time-zone.
        config = configuration_root(inner("get-configuration-inventory-with-time-zone"))
        self.assertEqual([s[0] for s in list_scopes(config)], ["root"])
        clock = facts.time_zone(config)
        self.assertEqual((clock["status"], clock["configured"], clock["time_zone"]), ("ok", True, "US/Central"))
        self.assertTrue(facts.central_management(config)["managed"])

    def test_minimal_inventory_has_no_system_part(self) -> None:
        # The fallback filter asks for security and applications only; with no custom applications
        # configured, only security comes back. api.py reports the time zone and central management
        # as not read for this filter, since facts alone would read the absence as "not configured".
        config = configuration_root(inner("get-configuration-inventory-minimal"))
        self.assertEqual([local(k.tag) for k in config], ["security"])
        self.assertEqual([s[0] for s in list_scopes(config)], ["root"])

    def test_get_log_file_content(self) -> None:
        # An excerpt: 15 of the 3,989 lines, cut and redacted; filesize is still the whole file's.
        reply = inner("get-log-messages")
        self.assertEqual((local(reply.tag), reply.get("filename"), reply.get("encoding")),
                         ("file-content", "messages", "text"))
        self.assertEqual(reply.get("filesize"), "426802")
        self.assertTrue(L.reply_text(reply).startswith("\n"))
        lines = L.clean_file_reply(reply)
        self.assertEqual(len(lines), 15)
        self.assertTrue(lines[0].startswith("Dec  7 12:45:00 LAB_HOSTNAME newsyslog[46442]: "))
        self.assertTrue(lines[-1].endswith("error:00000006:lib(0):func(0):EVP lib."))
        self.assertIn(": <2> Access host", lines[-1])
        got = L.tail(lines, cursor=None, want=2, contains=["sshd["], exclude=[])
        self.assertEqual(len(got["lines"]), 2)
        self.assertEqual(got["dropped"], 3)
        self.assertEqual(got["window"], 15)

    def test_report_wrapper_with_no_records(self) -> None:
        # All ten report types answered alike on this device (stream mode, no on-box report).
        reply = inner("get-sec-log-report-detail-all")
        self.assertEqual(reply.tag, "{http://xml.juniper.net/junos/25.2R0/junos-rtlogd}security-log-report-in-detail")
        self.assertEqual([local(k.tag) for k in reply], ["entry"])
        self.assertEqual(list(reply[0]), [])
        # live._read_report reads it as no lines, not as an error. The populated layout (one entry of
        # text lines, recorded 8 December 2026 with records present) is in tests/test_logs_report.py.
        self.assertEqual(L.report_lines(reply), [])

    def test_populated_report(self) -> None:
        # Read at the CLI with "| display xml": a <cli> element follows the report element.
        whole = inner("get-sec-log-report-detail-session-close-populated")
        self.assertEqual([local(k.tag) for k in whole], ["security-log-report-in-detail", "cli"])
        reply = whole[0]
        self.assertEqual([local(k.tag) for k in reply], ["entry"])
        self.assertEqual(list(reply[0]), [], "the records are text, not child elements")
        lines = L.report_lines(reply)
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(" RT_FLOW - RT_FLOW_SESSION_CLOSE [" in ln for ln in lines))

    def test_read_only_class_denials(self) -> None:
        for name, bad in DENIED.items():
            with self.subTest(name=name):
                errors = rpc_errors(name)
                self.assertEqual([e[2] for e in errors], bad)
                self.assertEqual({e[:2] for e in errors}, {("operation-failed", "permission denied")})


@unittest.skipUnless(pyez_importable(), "PyEZ is not installed (JWICKET_REQUIRE_PYEZ=1 fails instead)")
class RecordedDenialThroughPyEZTests(unittest.TestCase):
    """The recorded refusals through PyEZ's own error mapping, as the daemon receives them.

    ncclient (RaiseMode.ALL, operations/rpc.py) raises a reply's only <rpc-error> as itself, and
    several as one RPCError over the whole reply; PyEZ (Device.execute) turns the first into its
    PermissionError, whose text is only the bad element, and the second into a plain RpcError whose
    text carries the messages. classify() must read both as denied.
    """

    def raised(self, name: str, config: bool) -> BaseException:
        from jnpr.junos import Device
        from lxml import etree
        from ncclient.operations.rpc import RPCError, RPCReply
        from ncclient.xml_ import to_ele

        reply = RPCReply((REC / f"{name}.xml").read_text(encoding="utf-8"))
        reply.parse()
        exc = RPCError(to_ele(reply._raw), errs=reply.errors) if len(reply.errors) > 1 else reply.error

        class Manager:
            _device_handler = type("Handler", (), {"transform_reply": None})()

            def rpc(self, cmd: Any, filter_xml: Any = None) -> Any:
                raise exc

        dev = Device(host="192.0.2.1", user="lab", gather_facts=False)
        dev._conn = Manager()
        dev.connected = True
        try:
            if config:
                dev.rpc.get_config(filter_xml="<configuration><security/></configuration>",
                                   options={"database": "committed"})
            else:
                dev.execute(etree.XML("<get-log><filename>messages</filename></get-log>"))
        except Exception as got:  # noqa: BLE001 - the test inspects whatever PyEZ raised
            return got
        raise AssertionError("PyEZ returned instead of raising")

    def test_each_recorded_refusal_classifies_as_denied(self) -> None:
        for name in DENIED:
            config = name.startswith("get-configuration")
            with self.subTest(name=name):
                exc = self.raised(name, config)
                self.assertEqual(type(exc).__name__, "RpcError" if config else "PermissionError")
                self.assertIsInstance(classify(exc), RpcDenied)


if __name__ == "__main__":
    unittest.main()
