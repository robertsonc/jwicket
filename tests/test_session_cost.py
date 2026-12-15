"""Offline phase-2 acquisition comparison, including the two archived SRX4100 traces."""

from __future__ import annotations

import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "docs/evidence/2026-12-07-srx4100-re-load-b1-500/raw"
SPEC = importlib.util.spec_from_file_location("session_cost", ROOT / "tools/lab/session_cost.py")
assert SPEC is not None and SPEC.loader is not None
cost = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cost)


def trace(mode: str = "one", delay: int = 5) -> List[Dict[str, Any]]:
    step = f"480:{mode}:{delay}"

    def row(kind: str, second: int, **data: Any) -> Dict[str, Any]:
        return {"kind": kind, "utc": f"2026-12-15T00:00:{second:02}Z", **data}

    return [
        row("start", 0, emulate=False),
        row("size", 1, size=480),
        row("generator", 2, flows=480, exit=0),
        row("sign-in", 3, step=step),
        row("sample", 4, re={"cpu-idle": 50, "cpu-idle1": 65}),
        row("sample", 9, re={"cpu-idle": 30, "cpu-idle1": None}),
        row("read", 10, step=step, status=200, seconds=6, table_status="ok", sample_id="ab" * 16),
        row("sign-out", 14, step=step),
        row("sample", 19, re={"cpu-idle": 70, "cpu-idle1": 80}),
        row("end", 24),
    ]


class SessionCostTests(unittest.TestCase):
    def test_reproduce_emulated_runs_and_keep_error_denominator(self) -> None:
        for folder, expected, count, attempts, high in [
            (RAW, 12.4752, 16, 37, 17.667), (RAW / "repeat", 11.0122, 17, 41, 17.876),
        ]:
            out = io.StringIO()
            with redirect_stdout(out):
                cost.main([str(folder / "samples.jsonl"), "--flows", "480"])
            report = json.loads(out.getvalue())
            self.assertTrue(report["emulated"])
            full, filtered = report["steps"]
            self.assertEqual(full["busy_5s"]["added_points"], expected)
            self.assertEqual(full["distinct_lists"], count)
            self.assertGreater(full["min_matching"], 500)
            self.assertEqual(full["delivery_max_s"], high)
            self.assertEqual(filtered["attempts"], attempts)
            self.assertEqual(filtered["ok"], 37 if attempts == 37 else 40)
            self.assertNotIn("user", out.getvalue())

    def test_shared_reply_and_cache_are_deliveries_of_one_sample(self) -> None:
        rows = trace("filtered", 10)
        first = rows[6]
        rows[6:7] = [
            {**first, "reused": True, "joined": True}, first, {**first, "reused": True},
            {**first, "table_status": "refused"}, {**first, "status": 429},
            {**first, "sample_id": "cd" * 16, "utc": "2026-12-15T00:00:13Z"},
        ]
        report = cost.compare(rows, 480)
        step = report["steps"][0]
        self.assertEqual((step["attempts"], step["ok"], step["http_429"], step["refused"]), (6, 4, 1, 1))
        self.assertEqual((step["joined"], step["cached"], step["distinct_lists"]), (1, 1, 2))
        self.assertEqual((step["nominal_delay_s"], step["list_gap_p50_s"]), (10, 3))
        self.assertNotIn("ab" * 16, str(report))
        self.assertEqual(step["busy_5s"]["added_points"], 30)
        self.assertEqual(step["busy_1m"]["added_points"], 15)
        self.assertEqual(step["busy_1m"]["invalid"], 1)

    def test_summary_only_never_produces_a_list(self) -> None:
        for delay in (5, 10, 15, 30):
            rows = trace("summary", delay)
            rows[6].update(table_status="not-requested", summary_status="ok", sample_id=None)
            step = cost.compare(rows, 480)["steps"][0]
            self.assertEqual((step["nominal_delay_s"], step["ok"], step["distinct_lists"]), (delay, 1, 0))
            self.assertIsNone(step["list_gap_p50_s"])

    def test_missing_read_identity_timing_or_idle_is_unknown(self) -> None:
        rows = trace()
        rows[6].update(sample_id=None, seconds=float("nan"))
        rows[8].update(re={"cpu-idle": False, "cpu-idle1": 101})
        step = cost.compare(rows, 480)["steps"][0]
        self.assertIsNone(step["distinct_lists"])
        self.assertEqual(step["timed_ok"], 0)
        self.assertIsNone(step["delivery_p50_s"])
        for key in ("busy_1m", "busy_5s"):
            self.assertIsNone(step[key]["added_points"])

    def test_invalid_acquisition_and_timestamp_types(self) -> None:
        for index, invalid in [(0, {"emulate": 1}), (4, {"utc": None})]:
            rows = trace()
            rows[index].update(invalid)
            with self.assertRaises(TypeError):
                cost.compare(rows, 480)

    def test_reject_ambiguous_or_incomplete_comparisons(self) -> None:
        for index, changes in [
            (9, {"aborted": "stopped"}), (2, {"flows": 370}), (7, {"kind": "read"}),
            (6, {"emulated": True}), (1, {"size": 481}), (3, {"sessions": 4}),
            (6, {"step": "370:one"}), (8, {"kind": "pull"}), (4, {"utc": "2026-12-15T00:00:35Z"}),
        ]:
            rows = trace()
            rows[index].update(changes)
            with self.assertRaises(ValueError):
                cost.compare(rows, 480)
        for rows in (trace("four"), trace("summary"), trace("one", 1), trace()[:-1], trace() * 2):
            with self.assertRaises(ValueError):
                cost.compare(rows, 480)
