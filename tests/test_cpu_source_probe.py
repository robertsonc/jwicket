"""The lab-only CPU source probe (tools/lab/cpu_source_probe.py, Q-LOAD-04 phase 0)."""

from __future__ import annotations

import importlib.util
import subprocess
import time
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
PROBE = ROOT / "tools" / "lab" / "cpu_source_probe.py"


def load_probe() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cpu_source_probe", PROBE)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ParseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.p = load_probe()

    def test_five_non_negative_integers(self) -> None:
        self.assertEqual(self.p.parse_cp_time("10 0 5 1 84\n"), [10, 0, 5, 1, 84])

    def test_anything_else_is_a_failed_sample(self) -> None:
        for text in ("", "1 2 3 4", "1 2 3 4 5 6", "1 2 -3 4 5", "1 2 x 4 5", "1.0 2 3 4 5"):
            with self.subTest(text=text):
                self.assertIsNone(self.p.parse_cp_time(text))

    def test_busy_share(self) -> None:
        self.assertEqual(self.p.busy_share([0, 0, 0, 0, 0], [10, 0, 10, 0, 80]), 20.0)

    def test_busy_share_without_ticks_or_with_a_counter_going_back(self) -> None:
        self.assertIsNone(self.p.busy_share([1, 1, 1, 1, 1], [1, 1, 1, 1, 1]))
        self.assertIsNone(self.p.busy_share([5, 0, 0, 0, 5], [4, 0, 0, 0, 9]))


class SysctlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.p = load_probe()

    def test_fixed_argument_list_no_shell_empty_environment_timeout(self) -> None:
        done = subprocess.CompletedProcess(args=[], returncode=0, stdout=b"1 2 3 4 5\n", stderr=b"")
        with mock.patch.object(self.p.subprocess, "run", return_value=done) as run:
            self.assertEqual(self.p.read_sysctl(), [1, 2, 3, 4, 5])
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["/sbin/sysctl", "-n", "kern.cp_time"])
        self.assertEqual(kwargs["env"], {})
        self.assertEqual(kwargs["timeout"], 2.0)
        self.assertNotIn("shell", kwargs)

    def test_bad_output_fails(self) -> None:
        done = subprocess.CompletedProcess(args=[], returncode=0, stdout=b"kern.cp_time: 1 2 3 4 5", stderr=b"")
        with mock.patch.object(self.p.subprocess, "run", return_value=done), self.assertRaises(ValueError):
            self.p.read_sysctl()


class ProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.p = load_probe()

    def test_every_source_is_reported_and_failures_do_not_raise(self) -> None:
        with mock.patch.object(self.p, "read_sysctl", side_effect=OSError(1, "denied")), mock.patch.object(
            self.p, "read_ctypes", side_effect=OSError(2, "no such sysctl")
        ):
            result = self.p.probe(0.1)
        self.assertEqual(set(result["sources"]), {"ctypes", "sysctl", "loadavg"})
        self.assertEqual(result["sources"]["sysctl"]["status"], "failed")
        self.assertEqual(result["sources"]["ctypes"]["status"], "failed")

    def test_two_good_samples_give_a_busy_share(self) -> None:
        samples = iter([[0, 0, 0, 0, 0], [5, 0, 5, 0, 90]])
        with mock.patch.object(self.p, "read_sysctl", side_effect=lambda: next(samples)):
            result = self.p.probe(0.1)
        self.assertEqual(result["sources"]["sysctl"]["busy_percent"], 10.0)

    @unittest.skipUnless(hasattr(time, "thread_time_ns"), "this Python has no thread CPU clock")
    def test_the_thread_clock_charges_neither_a_sleep_nor_another_thread(self) -> None:
        got = self.p.read_thread_clock()
        self.assertGreater(got["us_per_call"], 0)
        self.assertGreater(got["own_work_ms"], 0)
        # The same work in both, so a busy machine cannot bring a process clock under half.
        self.assertLess(got["other_thread_ms"], got["own_work_ms"] / 2)
        self.assertLess(got["sleep_ms"], self.p.SLEEP_S * 1000 / 2)

    def test_a_missing_or_failing_thread_clock_is_reported(self) -> None:
        for error in (AttributeError("no thread_time_ns"), OSError(22, "Invalid argument")):
            with mock.patch.object(self.p, "read_thread_clock", side_effect=error):
                got = self.p.probe(0.1)["thread_clock"]
            self.assertFalse(got["ok"])
            self.assertIn(type(error).__name__, got["error"])

    def test_not_in_the_bundle(self) -> None:
        bundle = (ROOT / "tools" / "bundle.py").read_text(encoding="utf-8")
        self.assertNotIn("cpu_source_probe", bundle)
        self.assertFalse((ROOT / "src" / "jwicket" / "cpu_source_probe.py").exists())


if __name__ == "__main__":
    unittest.main()
