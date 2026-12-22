"""Spec 004 sections 5.8.1 and 5.8.2: the local CPU sampler and the pressure level."""

from __future__ import annotations

import unittest
from typing import List, Optional

from jwicket import pressure as p

W = 1_764_000_000.0  # any wall time; only its formatting is checked


def ok(short: Optional[float], sustained: Optional[float], seconds: float = 0.01) -> p.Sample:
    return p.Sample(True, short, sustained, seconds)


def bad() -> p.Sample:
    return p.Sample(False, None, None, 0.01)


class Clocked:
    """A Pressure fed one sample every P10."""

    def __init__(self, source: Optional[str] = "cp_time") -> None:
        self.t = 0.0
        self.p = p.Pressure(source, self.t, W)

    def feed(self, *samples: p.Sample) -> str:
        for sample in samples:
            self.t += p.P10_INTERVAL_S
            self.p.observe(sample, self.t, W + self.t)
        return self.p.level


class BusyBetweenTests(unittest.TestCase):
    def test_share_of_non_idle_ticks(self) -> None:
        self.assertAlmostEqual(p.busy_between([0, 0, 0, 0, 0], [10, 0, 10, 5, 75], 64), 25.0)

    def test_a_32_bit_idle_counter_that_wraps_still_gives_the_right_share(self) -> None:
        # Phase 0, run 2: the on-box idle counter is 32 bits and has wrapped once.
        old = [588394671, 0, 582432242, 85186432, (1 << 32) - 100]
        new = [588394671 + 50, 0, 582432242 + 40, 85186432 + 10, 200]  # idle moved 300 across the wrap
        self.assertAlmostEqual(p.busy_between(old, new, 32), 25.0)

    def test_no_ticks_or_wrong_length_is_no_figure(self) -> None:
        self.assertIsNone(p.busy_between([1, 2, 3, 4, 5], [1, 2, 3, 4, 5], 64))
        self.assertIsNone(p.busy_between([1, 2, 3], [1, 2, 3], 64))


class SourceTests(unittest.TestCase):
    def test_cp_time_source_gives_short_and_a_60_s_sustained_mean(self) -> None:
        readings: List[List[int]] = [[0, 0, 0, 0, 0], [50, 0, 0, 0, 50], [100, 0, 0, 0, 50]]
        src = p.CpTimeSource(lambda: readings.pop(0), 64)
        self.assertTrue(src.start())
        self.assertEqual(src.take(5.0), (50.0, 50.0))
        short, sustained = src.take(10.0)
        self.assertEqual(short, 100.0)
        assert sustained is not None
        self.assertAlmostEqual(sustained, 50.0 + (1 - 2.718281828 ** (-5 / 60)) * 50.0, places=4)

    def test_choose_prefers_cp_time_then_loadavg_then_none(self) -> None:
        reading = [[1, 0, 1, 0, 8]]
        chosen = p.choose_source(cp_time=(lambda: reading[0], 32), loadavg=lambda: 10.0)
        self.assertEqual(getattr(chosen, "name", None), "cp_time")
        chosen = p.choose_source(cp_time=(lambda: None, 32), loadavg=lambda: 10.0)
        self.assertEqual(getattr(chosen, "name", None), "loadavg")
        self.assertIsNone(p.choose_source(cp_time=(lambda: None, 32), loadavg=lambda: None))

    def test_a_source_that_raises_or_answers_nothing_at_start_up_is_passed_over(self) -> None:
        def broken() -> None:
            raise OSError("sysctl")

        for reader in (broken, lambda: None, lambda: [1, 2, 3, 4]):
            chosen = p.choose_source(cp_time=(reader, 32), loadavg=lambda: 10.0)  # type: ignore[arg-type]
            self.assertEqual(getattr(chosen, "name", None), "loadavg")
            self.assertIsNone(p.choose_source(cp_time=(reader, 32), loadavg=broken))  # type: ignore[arg-type]

    def test_loadavg_has_no_short_window(self) -> None:
        self.assertEqual(p.LoadavgSource(lambda: 40.0).take(0.0), (None, 40.0))


class LevelTests(unittest.TestCase):
    def test_starts_normal_and_unknown_without_a_source(self) -> None:
        self.assertEqual(Clocked().p.level, p.NORMAL)
        none = Clocked(None).p.snapshot()
        self.assertEqual((none["level"], none["reasons"], none["source"]), (p.UNKNOWN, ["sample-unavailable"], None))

    def test_sustained_enters_elevated_on_one_sample_and_high_on_one(self) -> None:
        c = Clocked()
        self.assertEqual(c.feed(ok(50, 70)), p.ELEVATED)
        self.assertEqual(c.p.reasons, ["sustained-cpu"])
        self.assertEqual(c.feed(ok(50, 85)), p.HIGH)

    def test_short_window_needs_three_consecutive_samples(self) -> None:
        c = Clocked()
        self.assertEqual(c.feed(ok(90, 40), ok(90, 40)), p.NORMAL)
        self.assertEqual(c.feed(ok(50, 40), ok(90, 40), ok(90, 40)), p.NORMAL)  # the run was broken
        self.assertEqual(c.feed(ok(90, 40)), p.ELEVATED)
        self.assertEqual(c.p.reasons, ["short-cpu"])

    def test_one_list_pull_alone_never_trips_a_level(self) -> None:
        # Phase 1: one pull took 2.6 s, so it spans at most one 5 s sample.
        c = Clocked()
        for _ in range(20):
            self.assertEqual(c.feed(ok(99, 40), ok(30, 40), ok(30, 40)), p.NORMAL)

    def test_a_slow_sample_is_high(self) -> None:
        c = Clocked()
        self.assertEqual(c.feed(ok(10, 10, seconds=2.5)), p.HIGH)
        self.assertEqual(c.p.reasons, ["sample-slow"])

    def test_down_one_step_at_a_time_after_the_dwell_and_the_margin(self) -> None:
        c = Clocked()
        c.feed(ok(90, 90))
        self.assertEqual(c.p.level, p.HIGH)
        # 71 is below 85 but not at or below 85 - 15: no step down however long.
        self.assertEqual(c.feed(*[ok(50, 71)] * 20), p.HIGH)
        # At or below 70 three times, but the dwell is already met: one step, never straight to normal.
        self.assertEqual(c.feed(ok(10, 10), ok(10, 10), ok(10, 10)), p.ELEVATED)
        # The dwell restarts at elevated: 60 s more before normal.
        self.assertEqual(c.feed(*[ok(10, 10)] * 11), p.ELEVATED)
        self.assertEqual(c.feed(ok(10, 10)), p.NORMAL)

    def test_a_jump_up_is_allowed(self) -> None:
        self.assertEqual(Clocked().feed(ok(99, 99)), p.HIGH)

    def test_failures_hold_then_unknown_then_a_good_sample_recovers(self) -> None:
        c = Clocked()
        c.feed(ok(50, 75))
        self.assertEqual(c.feed(*[bad()] * 12), p.ELEVATED)  # held: 60 s since the last good sample
        self.assertEqual(c.feed(bad()), p.UNKNOWN)
        self.assertEqual(c.p.reasons, ["sample-unavailable"])
        self.assertEqual(c.feed(ok(10, 20)), p.NORMAL)

    def test_a_stalled_sampler_goes_unknown_on_tick(self) -> None:
        c = Clocked()
        c.feed(ok(10, 10))
        c.p.tick(c.t + 60.0, W)
        self.assertEqual(c.p.level, p.NORMAL)
        c.p.tick(c.t + 60.5, W)
        self.assertEqual(c.p.level, p.UNKNOWN)

    def test_summary_latency_enters_elevated_and_blocks_the_step_down(self) -> None:
        c = Clocked()
        for _ in range(20):
            c.p.summary_latency(0.2, False, c.t, W)
        c.p.summary_latency(0.9, False, c.t, W)  # 3 x 0.2 = 0.6, but the floor is 1.0 s
        c.p.summary_latency(1.2, False, c.t, W)
        self.assertEqual(c.p.level, p.NORMAL)  # one slow turn is not two
        c.p.summary_latency(1.2, False, c.t, W)
        self.assertEqual((c.p.level, c.p.reasons), (p.ELEVATED, ["summary-latency"]))
        self.assertEqual(c.feed(*[ok(10, 10)] * 13), p.ELEVATED)  # latency still high
        c.p.summary_latency(0.2, False, c.t, W)
        self.assertEqual(c.feed(ok(10, 10)), p.NORMAL)

    def test_filtered_and_unfiltered_baselines_are_kept_apart(self) -> None:
        c = Clocked()
        for _ in range(20):
            c.p.summary_latency(2.0, True, c.t, W)
        c.p.summary_latency(2.0, False, c.t, W)
        c.p.summary_latency(2.0, False, c.t, W)
        self.assertEqual(c.p.level, p.NORMAL)  # no unfiltered baseline yet: the signal is off

    def test_snapshot_has_no_figures_and_figures_are_separate(self) -> None:
        c = Clocked()
        c.feed(ok(88.4, 91.6))
        self.assertEqual(set(c.p.snapshot()), {"level", "since", "reasons", "source"})
        self.assertEqual(c.p.figures()["re_busy"], 88)
        self.assertEqual(c.p.figures()["re_busy_sustained"], 92)
        self.assertRegex(c.p.snapshot()["since"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


class SamplerTests(unittest.TestCase):
    def test_step_feeds_the_level_and_survives_a_raising_source(self) -> None:
        t = [0.0]

        class Boom:
            name = "cp_time"

            def take(self, now: float) -> None:
                raise RuntimeError("no")

        s = p.Sampler(Boom(), clock=lambda: t[0], wall=lambda: W)
        for _ in range(3):
            t[0] += 5.0
            s.step()
        self.assertEqual(s.pressure.level, p.NORMAL)
        t[0] += 60.0
        s.step()
        self.assertEqual(s.pressure.level, p.UNKNOWN)

    def test_a_figure_that_is_not_a_number_is_a_failed_sample(self) -> None:
        """NaN is under every threshold, so taken as a figure it would read as normal for ever."""
        t = [0.0]
        s = p.Sampler(p.LoadavgSource(lambda: float("nan")), clock=lambda: t[0], wall=lambda: W)
        for _ in range(13):
            t[0] += 5.0
            s.step()
        self.assertEqual(s.pressure.level, p.UNKNOWN)

    def test_a_level_change_that_cannot_be_recorded_still_takes_effect(self) -> None:
        s = p.Sampler(p.LoadavgSource(lambda: 90.0), clock=lambda: 0.0, wall=lambda: W)

        def broken(*_: object) -> None:
            raise OSError("audit file")

        s.pressure.on_change = broken
        with self.assertLogs("jwicket", "WARNING"):
            s.step()
        self.assertEqual(s.pressure.level, p.HIGH)

    def test_the_source_in_use_is_named_in_the_log(self) -> None:
        for source, words in ((p.LoadavgSource(lambda: 1.0), "source loadavg"), (None, "none (level unknown)")):
            s = p.Sampler(source)
            with self.assertLogs("jwicket", "INFO") as logged:
                s.start()
            s.stop()
            self.assertIn(words, logged.output[0])

    def test_no_source_is_unknown_and_step_is_harmless(self) -> None:
        s = p.Sampler(None)
        s.step()
        self.assertEqual(s.pressure.level, p.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
