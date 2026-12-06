"""The lab-only phase-1 window run (tools/lab/re_window_phase1.py, Q-LOAD-04 phase 1)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "lab" / "re_window_phase1.py"

# Shape recorded on the lab SRX4100, 25.2R1-S1.4, 2026-12-06 (temperatures and serial trimmed).
CHASSIS = """
Routing Engine status:
    Memory utilization          24 percent
    5 sec CPU utilization:
      User                       8 percent
      Background                 0 percent
      Kernel                    11 percent
      Interrupt                  2 percent
      Idle                      78 percent
    1 min CPU utilization:
      User                       9 percent
      Background                 0 percent
      Kernel                    11 percent
      Interrupt                  2 percent
      Idle                      78 percent
    5 min CPU utilization:
      User                      10 percent
      Background                 0 percent
      Kernel                    12 percent
      Interrupt                  2 percent
      Idle                      77 percent
    15 min CPU utilization:
      User                      10 percent
      Background                 0 percent
      Kernel                    12 percent
      Interrupt                  2 percent
      Idle                      76 percent
    Model                          SRX Routing Engine
    Load averages:                 1 minute   5 minute  15 minute
                                       1.72       1.85       1.83
"""


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("re_window_phase1", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Phase1Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.m = load()

    def test_parse_chassis_reads_all_four_windows_and_the_load(self) -> None:
        found = self.m.parse_chassis(CHASSIS)
        self.assertEqual(list(found["windows"]), ["5 sec", "1 min", "5 min", "15 min"])
        self.assertEqual(found["windows"]["5 sec"],
                         {"user": 8.0, "background": 0.0, "system": 11.0, "interrupt": 2.0, "idle": 78.0})
        self.assertEqual(found["windows"]["15 min"]["idle"], 76.0)
        self.assertEqual(found["load"], [1.72, 1.85, 1.83])

    def test_parse_chassis_of_nothing_is_empty(self) -> None:
        self.assertEqual(self.m.parse_chassis(""), {"windows": {}, "load": None})

    def test_parse_cp_time_takes_five_counters_only(self) -> None:
        self.assertEqual(self.m.parse_cp_time("\n588394671 0 582432242 85186432 6162640311\n"),
                         [588394671, 0, 582432242, 85186432, 6162640311])
        self.assertIsNone(self.m.parse_cp_time("1 2 3"))
        self.assertIsNone(self.m.parse_cp_time("error: permission denied"))

    def test_busy_aborts_on_idle_zero_and_a_long_busy_spell(self) -> None:
        self.assertIn("idle 0", self.m.Busy().check(0.0, 0.0))
        busy = self.m.Busy()
        self.assertIsNone(busy.check(9.0, 0.0))
        self.assertIsNone(busy.check(9.0, 60.0))
        self.assertIsNotNone(busy.check(9.0, 60.5))


if __name__ == "__main__":
    unittest.main()
