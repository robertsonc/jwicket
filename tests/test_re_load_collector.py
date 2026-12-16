"""The lab-only routing-engine load collector (tools/lab/re_load_collector.py, Q-LOAD-04 phase 0)."""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
COLLECTOR = ROOT / "tools" / "lab" / "re_load_collector.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("re_load_collector", COLLECTOR)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


class CollectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.c = load()

    def test_archived_srx4100_traces_replay_the_independent_zero_idle_stop(self) -> None:
        data = ROOT / "docs/evidence/2026-12-15-session-polling/operator-report/data"
        for name, expected in (
            ("srx4100_re_busy_series.json", []),
            ("srx4100_interval_re_busy_series.json", ["2026-12-15T04:43:39"]),
        ):
            with self.subTest(trace=name):
                samples = json.loads((data / name).read_text(encoding="utf-8"))["srx4100"]
                origin = datetime.fromisoformat(samples[0][0])
                busy = self.c.Busy()
                stops = []
                for stamp, percent in samples:
                    elapsed = (datetime.fromisoformat(stamp) - origin).total_seconds()
                    if busy.check(100 - percent, elapsed) is not None:
                        stops.append(stamp)
                self.assertEqual(stops, expected)

    def test_the_default_schedule_is_the_plans(self) -> None:
        phases = self.c.parse_schedule("idle:1800:60,c5:1800:5,c1:600:1")
        self.assertEqual([(p.name, p.seconds, p.interval) for p in phases],
                         [("idle", 1800, 60), ("c5", 1800, 5), ("c1", 600, 1)])

    def test_a_bad_schedule_is_refused(self) -> None:
        for text in ("idle:0:60", "idle:10:0", ":10:1", "idle:10"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.c.parse_schedule(text)

    def test_fields_reads_numbers_and_marks_the_rest_none(self) -> None:
        # Shape recorded on the lab SRX4100, 25.2R1-S1.4 (whitespace as PyEZ returns it).
        xml = ElementTree.fromstring(
            "<performance-summary-information><performance-summary-statistics>"
            "<spu-cpu-utilization>\n0\n</spu-cpu-utilization><spu-memory-utilization>x</spu-memory-utilization>"
            "</performance-summary-statistics></performance-summary-information>"
        )
        self.assertEqual(
            self.c.fields(xml, ("spu-cpu-utilization", "spu-memory-utilization", "spu-current-flow-session")),
            {"spu-cpu-utilization": 0.0, "spu-memory-utilization": None, "spu-current-flow-session": None},
        )

    def test_process_lines_keeps_the_header_and_named_processes(self) -> None:
        text = (
            "last pid:  5452;  load averages:  2.17,  1.94,  1.98  up 337+22:04:37    14:08:20\n"
            "CPU:  7.9% user,  0.0% nice,  7.8% system,  1.1% interrupt, 83.1% idle\n\n"
            "  PID USERNAME   PRI NICE   SIZE    RES STATE    C   TIME    WCPU COMMAND\n"
            " 5436 root         68    0   750M    50M select   1   0:00   4.39% mgd\n"
            " 1234 root         20    0    10M     1M select   1   0:00   0.00% cron\n"
        )
        found = self.c.process_lines(text)
        self.assertEqual(len(found["header"]), 2)
        self.assertEqual(found["picked"], [" 5436 root         68    0   750M    50M select   1   0:00   4.39% mgd"])

    def test_busy_aborts_on_idle_zero_and_on_a_long_busy_spell_only(self) -> None:
        busy = self.c.Busy()
        self.assertIsNone(busy.check(50.0, 0.0))
        self.assertIsNone(busy.check(10.0, 1.0))
        self.assertIsNone(busy.check(9.0, 60.0))
        self.assertIsNotNone(busy.check(8.0, 61.5))
        self.assertIsNone(self.c.Busy().check(None, 0.0))
        self.assertIn("idle 0", self.c.Busy().check(0.0, 0.0))
        recovering = self.c.Busy()
        recovering.check(5.0, 0.0)
        recovering.check(40.0, 30.0)
        self.assertIsNone(recovering.check(5.0, 70.0))


if __name__ == "__main__":
    unittest.main()
