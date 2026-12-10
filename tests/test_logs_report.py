"""Spec 004, on-box report: reading ``get-sec-log-report-detail-<type>`` replies (``logs.report_lines``).

The text layout (one ``entry`` holding every record as text lines) was recorded on an SRX4100 on
Junos 25.2R1-S1.4 (tests/fixtures/recorded-srx4100-25.2R1-S1.4/, ``-populated`` and ``-empty``).
The child-element layout is a fallback for releases not yet read (Q-REL-01): its fixtures under
tests/fixtures/log-samples/synthetic-report-*.xml are synthetic.
"""

from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List
from unittest.mock import MagicMock
from xml.etree import ElementTree

from jwicket import live
from jwicket.junos import logs as L
from jwicket.junos.errors import RpcFailed

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REC = FIXTURES / "recorded-srx4100-25.2R1-S1.4"
SAMPLES = FIXTURES / "log-samples"


def root(path: Path) -> Any:
    return ElementTree.parse(path).getroot()


def inner(path: Path) -> Any:
    """The report element, as PyEZ hands it over (the first element inside the reply)."""
    return next(k for k in root(path) if isinstance(k.tag, str))


def element(text: str) -> Any:
    return ElementTree.fromstring(text)


class RecordedTextLayoutTests(unittest.TestCase):
    def test_populated_replies_give_one_stripped_line_per_record(self) -> None:
        for name in ("all", "session-all", "session-close"):
            with self.subTest(name=name):
                reply = inner(REC / f"get-sec-log-report-detail-{name}-populated.xml")
                # The defect this closes: the report element's own text is whitespace only.
                self.assertEqual(L.clean_lines(L.reply_text(reply)), [])
                lines = L.report_lines(reply)
                self.assertEqual(len(lines), 3)
                for line in lines:
                    head = "<14>1 2026-12-08T11:21:32 LAB_HOSTNAME RT_FLOW - RT_FLOW_SESSION_"
                    self.assertTrue(line.startswith(head))
                    self.assertEqual(line, line.strip())
                    self.assertIn(' session-id="1202633', line)
                    self.assertNotIn("session-id-32", line)
                    self.assertTrue(line.endswith('"]'))

    def test_the_whole_reply_reads_the_same_as_its_report_element(self) -> None:
        path = REC / "get-sec-log-report-detail-session-close-populated.xml"
        self.assertEqual(L.report_lines(root(path)), L.report_lines(inner(path)))
        self.assertTrue(all('reason="response received"' in ln for ln in L.report_lines(root(path))))

    def test_empty_replies_give_no_lines(self) -> None:
        empty = ("get-sec-log-report-detail-session-deny-empty.xml", "get-sec-log-report-detail-all.xml")
        for path in (REC / name for name in empty):
            with self.subTest(path=path.name):
                self.assertEqual(L.report_lines(inner(path)), [])
                self.assertEqual(L.report_lines(root(path)), [])

    def test_read_report_returns_the_lines_in_time_order(self) -> None:
        reply = inner(REC / "get-sec-log-report-detail-session-close-populated.xml")
        device = MagicMock()
        device.rpc.return_value = reply
        sess: Any = SimpleNamespace(lock=threading.Lock(), device=device)
        params = {"type": "session-close", "count": 3, "start": None, "stop": None, "expression": None}
        body = live._read_report(sess, params)
        device.rpc.assert_called_once_with("get-sec-log-report-detail-session-close", count="3", descending=True)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["lines"], list(reversed(L.report_lines(reply))))


class SyntheticLayoutTests(unittest.TestCase):
    def test_text_entries(self) -> None:
        lines = L.report_lines(inner(SAMPLES / "synthetic-report-text.xml"))
        self.assertEqual(len(lines), 2, "the empty entry gives nothing")
        self.assertIn('session-id-32="4100001"', lines[0])
        self.assertIn('session-id="4100001"', lines[1])

    def test_element_entries_give_key_value_lines_in_document_order(self) -> None:
        lines = L.report_lines(inner(SAMPLES / "synthetic-report-elements.xml"))
        self.assertEqual(lines, [
            'event-name="RT_FLOW_SESSION_CREATE" source-address="192.0.2.10" source-port="50123" '
            'destination-address="198.51.100.20" destination-port="443" protocol-id="6" '
            'policy-name="trust-to-untrust" source-zone-name="trust" destination-zone-name="untrust" '
            'session-id-32="4100001"',
            'event-name="RT_FLOW_SESSION_DENY" source-address="192.0.2.11" destination-address="203.0.113.5" '
            'policy-name="deny-all" session-id="4100002" reason="policy deny"',
            'event-name="RT_FLOW_SESSION_CLOSE" session-id-32="4100001" nat.nat-source-address="203.0.113.1" '
            'nat.nat-source-port="40001" made-up-counter="7" username=""',
        ])

    def test_same_reply_gives_the_same_lines(self) -> None:
        path = SAMPLES / "synthetic-report-elements.xml"
        self.assertEqual(L.report_lines(inner(path)), L.report_lines(inner(path)))

    def test_nested_entries_are_read_once_as_part_of_their_parent(self) -> None:
        reply = element("<r><entry><a>1</a><entry><b>2</b></entry></entry><entry>text</entry></r>")
        self.assertEqual(L.report_lines(reply), ['a="1" entry.b="2"', "text"])

    def test_a_reply_without_entries_falls_back_to_its_text(self) -> None:
        self.assertEqual(L.report_lines(element("<rpc-reply><output>\n  one\n\n two \n</output></rpc-reply>")),
                         ["one", "two"])
        self.assertEqual(L.report_lines(element("<security-log-report-in-detail/>")), [])

    def test_comments_do_not_turn_a_text_entry_into_fields(self) -> None:
        reply = element("<r><entry>first</entry></r>")
        comment = ElementTree.Comment(" c ")
        comment.tail = "\nsecond"
        reply[0].append(comment)
        self.assertEqual(L.report_lines(reply), ["first", "second"])


class HostileReplyTests(unittest.TestCase):
    def lines(self) -> List[str]:
        return L.report_lines(inner(SAMPLES / "synthetic-report-hostile.xml"))

    def test_values_are_escaped_and_nothing_is_dropped(self) -> None:
        lines = self.lines()
        self.assertEqual(lines, [
            'policy-name="=HYPERLINK(\\"http://example.invalid/\\",\\"x\\")" username="@cmd|\' /C calc\'!A0" '
            'application="<script>alert(1)</script>" reason="a \\"quoted\\" \\\\ back slash" roles="tail key\\=" '
            'hostname="bell tab" entry-text="loose text"',
            "=1+2 a text entry that starts with a formula",
        ])

    def test_lines_carry_no_controls_or_breaks(self) -> None:
        # Built in code: an XML parser refuses these characters, an element handed over need not.
        reply = ElementTree.Element("r")
        first = ElementTree.SubElement(reply, "entry")
        ElementTree.SubElement(first, "a").text = "x\x7fy\u0085z"
        ElementTree.SubElement(first, "b").text = "c\r\nd"
        ElementTree.SubElement(reply, "entry").text = "e\x1bf"
        lines = L.report_lines(reply)
        self.assertEqual(lines, ['a="xy\u0085z" b="c d"', "ef"])
        for line in self.lines() + lines:
            self.assertFalse(any(ord(c) < 0x20 or ord(c) == 0x7F for c in line), line)

    def test_markup_stays_data_in_the_json_answer(self) -> None:
        # The API answers JSON and the browser renders lines as text (never as HTML).
        self.assertEqual(json.loads(json.dumps({"lines": self.lines()}))["lines"], self.lines())
        self.assertIn("<script>", self.lines()[0], "kept verbatim as text, not interpreted or stripped")

    def test_field_lines_never_start_like_a_formula(self) -> None:
        # Keys are XML names (a letter or "_" first), so a field line cannot open a spreadsheet formula.
        # A text line is the device's own text and can; the browser's CSV export (csvCell in format.js,
        # tests/js/csv.test.mjs) prefixes such cells with "'", as for every log line.
        self.assertRegex(self.lines()[0], r"^[A-Za-z_]")
        self.assertTrue(self.lines()[1].startswith("="))

    def test_deep_nesting_does_not_crash(self) -> None:
        depth = 5000
        reply = element("<r><entry>" + "<n>" * depth + "v" + "</n>" * depth + "</entry></r>")
        lines = L.report_lines(reply)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].endswith('.n="v"'))

    def test_oversized_replies_are_refused(self) -> None:
        big = "x" * (L.MAX_FILE_REPLY_CHARS // 2)
        reply = element(f"<r><entry>{big}</entry><entry><a>{big}</a></entry></r>")
        with self.assertRaises(RpcFailed):
            L.report_lines(reply)
        with self.assertRaises(RpcFailed):
            L.report_lines(element(f"<rpc-reply><output>{big}{big}x</output></rpc-reply>"))


if __name__ == "__main__":
    unittest.main()
