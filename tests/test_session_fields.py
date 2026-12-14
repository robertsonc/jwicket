"""Spec 004 section 5.2. Synthetic lists exercise the session and wing field index."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from typing import Iterator

from jwicket.junos.sessions import parse_sessions


class CountedElement(ET.Element):
    """Count direct child scans without a timing assertion on a shared CI runner."""

    scans = 0

    def __iter__(self) -> Iterator[ET.Element]:
        self.scans += 1
        return iter(self[:])


class SessionFieldTests(unittest.TestCase):
    def test_one_field_scan_for_a_brief_session_and_each_wing(self) -> None:
        reply = ET.Element("flow-session-information")
        row = CountedElement("flow-session")
        reply.append(row)
        ET.SubElement(row, "session-identifier").text = "7"
        wings = [CountedElement("flow-information") for _ in range(2)]
        for direction, wing in zip(("In", "Out"), wings):
            row.append(wing)
            ET.SubElement(wing, "direction").text = direction
            ET.SubElement(wing, "tunnel-id").text = "0"
            ET.SubElement(wing, "byte-cnt").text = "99"

        result = parse_sessions(reply, 1)["rows"][0]
        self.assertEqual((result["in"]["bytes"], result["out"]["bytes"]), (99, 99))
        self.assertEqual([item.scans for item in (row, *wings)], [1, 1, 1])

    def test_first_named_field_and_last_nonempty_extra_across_namespaces(self) -> None:
        reply = ET.fromstring(
            '<flow-session-information xmlns="urn:test" xmlns:x="urn:other">'
            "<flow-session><x:session-identifier> 7 </x:session-identifier><session-identifier>8</session-identifier>"
            "<timeout/><x:timeout>40</x:timeout><application/><dynamic-application-name>DNS</dynamic-application-name>"
            "<x:flag>before</x:flag><flag> after </flag><flag/><container>outer<inner/></container>"
            "<x:flow-information><x:direction>In</x:direction><direction>Out</direction>"
            "<byte-cnt>bad</byte-cnt><x:byte-cnt>99</x:byte-cnt><x:mark>1</x:mark><mark>2</mark>"
            "</x:flow-information></flow-session></flow-session-information>"
        )
        reply[0].append(ET.Comment("not a field"))
        row = parse_sessions(reply, 1)["rows"][0]
        self.assertEqual((row["id"], row["timeout"], row["application"]), ("7", None, "DNS"))
        self.assertEqual(row["extra"], {"flag": "after"})
        self.assertEqual(row["in"]["extra"], {"mark": "2"})
        self.assertIsNone(row["in"]["bytes"])
        self.assertIsNone(row["out"])

    def test_tunnel_id_counts_toward_extra_budget_only_when_unused(self) -> None:
        reply = ET.fromstring(
            "<flow-session-information><flow-session>"
            "<flow-information><direction>In</direction><tunnel-id>3</tunnel-id></flow-information>"
            "<flow-information><direction>Out</direction><tunnel-id>4</tunnel-id>"
            "<tunnel-information>primary</tunnel-information></flow-information>"
            "</flow-session></flow-session-information>"
        )
        for wing in reply[0]:
            for i in range(25):
                ET.SubElement(wing, f"flag{i}").text = "x" * 201
            ET.SubElement(wing, "flag0").text = "past the cap"
            ET.SubElement(wing, "pkt-cnt").text = "100"
        row = parse_sessions(reply, 1)["rows"][0]
        for key, tunnel in (("in", "3"), ("out", "primary")):
            wing = row[key]
            self.assertEqual((wing["tunnel"], wing["packets"]), (tunnel, 100))
            self.assertEqual(len(wing["extra"]), 24)
            self.assertEqual(wing["extra"]["flag0"], "x" * 200)
        self.assertNotIn("tunnel-id", row["in"]["extra"])
        self.assertIn("flag23", row["in"]["extra"])
        self.assertEqual(row["out"]["extra"]["tunnel-id"], "4")
        self.assertNotIn("flag23", row["out"]["extra"])

    def test_node_counts_validate_all_spus_before_truncation(self) -> None:
        reply = ET.fromstring(
            "<multi-routing-engine-results>"
            "<multi-routing-engine-item><re-name>node0</re-name>"
            "<flow-session-information><flow-session/><displayed-session-count>1</displayed-session-count>"
            "</flow-session-information>"
            "<flow-session-information><flow-session/><displayed-session-count>1</displayed-session-count>"
            "</flow-session-information></multi-routing-engine-item>"
            "<multi-routing-engine-item><flow-session-information><flow-session/></flow-session-information>"
            "</multi-routing-engine-item></multi-routing-engine-results>"
        )
        got = parse_sessions(reply, 1)
        self.assertEqual((got["returned"], got["device_count"], len(got["rows"])), (3, 2, 1))
        self.assertEqual(got["nodes"], [{"node": "node0", "device_count": 2}, {"node": None, "device_count": None}])
        for invalid in ("0", "bad", ""):
            with self.subTest(invalid=invalid):
                reply[0][2][1].text = invalid
                failed = parse_sessions(reply, 1)
                self.assertEqual((failed["status"], failed["reason"]), ("failed", "unreadable-list"))
                self.assertEqual(failed["rows"], [])
