"""Offline phase-2 acquisition comparison, including the two archived SRX4100 traces."""

from __future__ import annotations

import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
DECEMBER = ROOT / "docs/evidence/2026-12-15-session-polling/operator-report/data/srx4100_interval_re_busy_series.json"
ENDURANCE = ROOT / "docs/evidence/2026-12-21-srx4100-dev10/measurements.txt"
RAW = ROOT / "docs/evidence/2026-12-07-srx4100-re-load-b1-500/raw"
SPEC = importlib.util.spec_from_file_location("session_cost", ROOT / "tools/lab/session_cost.py")
assert SPEC is not None and SPEC.loader is not None
cost = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cost)


def trace(mode: str = "one", delay: Optional[int] = 5) -> List[Dict[str, Any]]:
    step = f"480:{mode}" if delay is None else f"480:{mode}:{delay}"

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


def run(*args: str) -> Dict[str, Any]:
    out = io.StringIO()
    with redirect_stdout(out):
        cost.main(list(args))
    report: Dict[str, Any] = json.loads(out.getvalue())
    return report


class ObservationCostTests(unittest.TestCase):
    """Added busy per observation. The archived figures are the ones session-acquisition.md quotes."""

    def test_full_and_filtered_lists_at_the_same_wait_and_load(self) -> None:
        day = "2026-12-15T"
        baselines = ["--baseline", f"{day}03:09:00/{day}03:19:00", "--baseline", f"{day}04:48:05/{day}04:53:05"]
        for start, end, lists, reading, added, each in (
            ("04:00:40", "04:10:40", "32", "258.6", (22.6833, 22.1417), (425.3, 415.2)),
            ("04:26:56", "04:36:56", "48", "113.7", (9.6833, 9.1417), (121.0, 114.3)),
        ):
            report = run(str(DECEMBER), "--window", f"{day}{start}/{day}{end}", *baselines,
                         "--lists", lists, "--in-flight-s", reading)
            self.assertEqual(tuple(b["added_points"] for b in report["baselines"]), added)
            self.assertEqual(tuple(b["point_seconds_per_observation"] for b in report["baselines"]), each)
            for b in report["baselines"]:
                self.assertLess(b["margin_points"], 2)
                self.assertTrue(48 < b["points_in_flight"] < 53)
            # The recording ran past a zero-idle sample, and every use of it has to say so.
            self.assertIn("zero", report["stop_rule"])

    def test_dev10_paced_reads_against_controls_at_the_same_load(self) -> None:
        report = run(str(ENDURANCE), "--run", "entry:auto", "--baseline-run", "entry:control")
        (base,) = report["baselines"]
        self.assertEqual((report["lists"], report["rows_p50"], base["added_points"]), (14, 186.5, 13.7705))
        self.assertEqual((base["margin_points"], base["in_flight_share"]), (2.7953, 0.2612))
        self.assertIsNone(report["stop_rule"])
        self.assertTrue(run(str(ENDURANCE), "--run", "phase-150", "--baseline-run", "idle-after-120")["stopped_early"])

    def test_an_unfiltered_list_of_few_rows_costs_more_than_a_filtered_list_of_many(self) -> None:
        for folder in (RAW, RAW / "repeat"):
            cheap = {}
            for flows in (0, 480):
                full, filtered = run(str(folder / "samples.jsonl"), "--flows", str(flows))["steps"]
                cheap[flows] = [s["over_idle_after"]["point_seconds_per_observation"] for s in (full, filtered)]
                self.assertIsNone(full["over_idle_after"]["margin_points"])  # the idle tail is under five minutes
            self.assertGreater(cheap[0][0], 2 * cheap[480][1])  # about 32 rows against 100

    def test_the_sustained_busy_stop_rejects_a_recording_without_an_abort_marker(self) -> None:
        self.assertIsNone(cost.stop_rule([(0, 90), (30, 95), (60, 90)]))
        self.assertIsNone(cost.stop_rule([(0, 90), (30, 89), (61, 90)]))
        self.assertIn("more than 60 s", cost.stop_rule([(0, 90), (30, 95), (60.1, 90)]))
        rows = trace()
        for index in (4, 5, 8):
            rows[index]["re"] = {"cpu-idle": 10, "cpu-idle1": 50}
        for index, second in ((8, 20), (9, 24)):
            rows[index]["utc"] = f"2026-12-15T00:01:{second}Z"
        with self.assertRaisesRegex(ValueError, "more than 60 s"):
            cost.compare(rows, 480)

    def test_summary_cost_counts_only_replies_known_to_have_reached_the_device(self) -> None:
        for cached, each in ((False, 330.0), (True, None), (None, None)):
            rows = trace("summary", 15)
            rows[6].update(table_status="not-requested", summary_status="ok", summary_cached=cached)
            step = cost.compare(rows, 480)["steps"][0]
            self.assertEqual(step["over_idle_after"]["point_seconds_per_observation"], each)

    def test_idle_before_the_reads_starts_at_the_confirmed_count(self) -> None:
        rows = trace()
        rows[3:3] = [
            {"kind": "sample", "utc": "2026-12-15T00:00:02.200Z", "re": {"cpu-idle": 1}},  # still ramping
            {"kind": "count", "utc": "2026-12-15T00:00:02.400Z"},
            {"kind": "sample", "utc": "2026-12-15T00:00:02.600Z", "re": {"cpu-idle": 60}},
        ]
        report = cost.compare(rows, 480)
        self.assertEqual(report["idle_before"]["mean_pct"], 40)
        self.assertEqual(report["steps"][0]["over_idle_before"]["added_points"], 20)
        self.assertEqual(report["steps"][0]["over_idle_after"]["added_points"], 30)

    def test_waits_of_two_windows_are_measured_within_each_window(self) -> None:
        rows = trace("two", None)
        first = rows[6]
        rows[6:7] = [{**first, "client": c, "seconds": 1, "sample_id": f"{i:032x}",
                      "utc": f"2026-12-15T00:00:{s:02}Z"} for i, (c, s) in enumerate([(0, 10), (1, 11), (0, 13)])]
        step = cost.compare(rows, 480)["steps"][0]
        self.assertEqual(step["estimated_delay_s"], {"count": 1, "min": 2, "p50": 2, "max": 2})
        self.assertEqual(step["distinct_lists"], 3)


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
            for step in (full, filtered):
                self.assertEqual(step["nominal_delay_s"], 5)
                self.assertEqual(step["suggested_interval_s"]["count"], 0)
                self.assertEqual(step["requested_delay_s"]["count"], 0)
                self.assertAlmostEqual(step["estimated_delay_s"]["p50"], 5, delta=0.02)
            self.assertEqual(full["busy_5s"]["added_points"], expected)
            self.assertEqual(full["distinct_lists"], count)
            self.assertGreater(full["min_matching"], 500)
            self.assertEqual(full["delivery_max_s"], high)
            self.assertEqual(filtered["attempts"], attempts)
            self.assertEqual(filtered["ok"], 37 if attempts == 37 else 40)
            self.assertNotIn("user", out.getvalue())

    def test_unsuffixed_http_tracks_pacing_and_retries_separately(self) -> None:
        rows = trace(delay=None)
        first = rows[6]
        first.update(suggested_interval_s=25, delay_s=25)
        rows[7:7] = [
            {**first, "utc": "2026-12-15T00:00:43.300Z", "seconds": 8.3, "sample_id": "cd" * 16,
             "suggested_interval_s": 15, "delay_s": 15},
            {"kind": "read", "step": "480:one", "utc": "2026-12-15T00:00:58.600Z", "seconds": 0.3,
             "status": 429, "retry_after": 30, "delay_s": 30},
            {**first, "utc": "2026-12-15T00:01:29Z", "seconds": 0.4, "table_status": "refused",
             "suggested_interval_s": 15, "delay_s": 15},
        ]
        for event, second in zip(rows[-3:], [32, 37, 42]):
            event["utc"] = f"2026-12-15T00:01:{second}Z"
        step = cost.compare(rows, 480)["steps"][0]
        self.assertIsNone(step["nominal_delay_s"])
        self.assertEqual(step["suggested_interval_s"], {"count": 3, "min": 15, "p50": 15, "max": 25})
        self.assertEqual(step["requested_delay_s"], {"count": 4, "min": 15, "p50": 20, "max": 30})
        self.assertEqual(step["estimated_delay_s"], {"count": 3, "min": 15, "p50": 25, "max": 30})
        self.assertEqual(step["list_gap_p50_s"], 33.3)

    def test_incomplete_http_steps_never_imply_a_fixed_wait(self) -> None:
        for mode in ("one", "filtered", "summary"):
            rows = trace(mode, None)
            if mode == "summary":
                rows[6].update(table_status="not-requested", summary_status="ok")
            for suggestion in (None, 5, 25, False, "missing", float("nan")):
                rows[6].update(suggested_interval_s=suggestion)
                step = cost.compare(rows, 480)["steps"][0]
                self.assertIsNone(step["nominal_delay_s"])
                expected = suggestion if suggestion in (5, 25) else None
                self.assertEqual(step["suggested_interval_s"]["p50"], expected)
                self.assertIsNone(step["requested_delay_s"]["p50"])
                self.assertIsNone(step["estimated_delay_s"]["p50"])

    def test_setting_is_independent_of_wait_and_bad_timings_are_omitted(self) -> None:
        rows = trace("filtered", 60)
        rows[6].update(suggested_interval_s=69, delay_s=69)
        rows[7:7] = [
            {**rows[6], "utc": "2026-12-15T00:00:11Z", "seconds": None},
            {**rows[6], "utc": "2026-12-15T00:00:12Z", "seconds": 2},
        ]
        step = cost.compare(rows, 480)["steps"][0]
        self.assertEqual(step["nominal_delay_s"], 60)
        self.assertEqual(step["requested_delay_s"]["min"], 69)
        self.assertEqual(step["estimated_delay_s"]["count"], 0)

    def test_zero_short_window_idle_stops_a_run_even_without_abort_marker(self) -> None:
        rows = trace()
        rows[8]["re"] = {"cpu-idle": 0, "cpu-idle1": 68}
        with self.assertRaisesRegex(ValueError, "zero short-window RE idle"):
            cost.compare(rows, 480)
        for unknown in (None, False, "0", float("nan")):
            rows[8]["re"] = {"cpu-idle": unknown, "cpu-idle1": 0}
            idle = cost.compare(rows, 480)["idle"]
            self.assertIsNone(idle["busy_5s"]["mean_pct"])
            self.assertEqual(idle["busy_1m"]["mean_pct"], 100)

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
