"""Lab-only probe: which CPU sources can an on-box process read? (Q-LOAD-04 phase 0)

Not part of the bundle and not part of the daemon: tools/bundle.py ships only src/jwicket, and
SECURITY.md's "no subprocess" control applies to that bundle. This file is a lab/dev experiment
artifact (governance section 3.4), copied to the lab device and started once through the same
`system extensions extension-service application` procedure as the runtime probe of 2026-11-24.

It answers Spec 004 section 5.8.2's three questions, one per source, and prints one JSON object:

- ``ctypes``: does ``ctypes`` import, and does ``sysctlbyname("kern.cp_time")`` return the five
  FreeBSD CPU-state counters?
- ``sysctl``: does ``/sbin/sysctl -n kern.cp_time`` run, as a fixed argument list with no shell, an
  empty environment and a timeout, and print exactly five non-negative integers?
- ``loadavg``: does ``os.getloadavg()`` work, and what does ``os.cpu_count()`` say?

Each source is sampled twice, ``--interval`` seconds apart, so the busy share between the two
samples is reported too. Nothing here sends an RPC, writes a file, or reads anything from a
request; it takes no input but its two optional arguments.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

SYSCTL = "/sbin/sysctl"
CP_TIME = "kern.cp_time"
CPUSTATES = 5  # FreeBSD: user, nice, system, interrupt, idle
IDLE = 4
TIMEOUT_S = 2.0  # P6 in Spec 004 section 5.8


def parse_cp_time(text: str) -> Optional[List[int]]:
    """Five non-negative integers separated by whitespace, or None (a failed sample)."""
    parts = text.split()
    if len(parts) != CPUSTATES or not all(p.isdigit() for p in parts):
        return None
    return [int(p) for p in parts]


def busy_share(first: List[int], second: List[int]) -> Optional[float]:
    """Percentage of ticks not idle between two cp_time samples, or None if no ticks passed."""
    deltas = [b - a for a, b in zip(first, second)]
    total = sum(deltas)
    if total <= 0 or any(d < 0 for d in deltas):
        return None
    return round(100.0 * (total - deltas[IDLE]) / total, 2)


def read_ctypes() -> List[int]:
    """kern.cp_time through sysctlbyname; raises on any failure."""
    import ctypes
    import ctypes.util

    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    values = (ctypes.c_long * CPUSTATES)()
    size = ctypes.c_size_t(ctypes.sizeof(values))
    rc = libc.sysctlbyname(CP_TIME.encode(), ctypes.byref(values), ctypes.byref(size), None, ctypes.c_size_t(0))
    if rc != 0:
        raise OSError(ctypes.get_errno(), "sysctlbyname failed")
    if size.value != ctypes.sizeof(values):
        raise ValueError(f"unexpected size {size.value}")
    return [int(v) for v in values]


def read_sysctl() -> List[int]:
    """kern.cp_time through /sbin/sysctl; raises on any failure."""
    done = subprocess.run(  # noqa: S603 - fixed absolute path and arguments, no shell, empty environment
        [SYSCTL, "-n", CP_TIME],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        env={},
        timeout=TIMEOUT_S,
        check=False,
    )
    if done.returncode != 0:
        raise OSError(done.returncode, done.stderr.decode("utf-8", "replace").strip()[:200])
    parsed = parse_cp_time(done.stdout.decode("ascii", "replace"))
    if parsed is None:
        raise ValueError("output is not five non-negative integers")
    return parsed


def _timed(fn: Any) -> Dict[str, Any]:
    start = time.monotonic()
    try:
        value = fn()
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure, whatever it is
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300], "ms": _ms(start)}
    return {"ok": True, "value": value, "ms": _ms(start)}


def _ms(start: float) -> float:
    return round((time.monotonic() - start) * 1000.0, 2)


def _cp_time_source(reader: Any, interval: float) -> Dict[str, Any]:
    first = _timed(reader)
    if not first["ok"]:
        return {"status": "failed", "first": first}
    time.sleep(interval)
    second = _timed(reader)
    result: Dict[str, Any] = {"status": "ok" if second["ok"] else "failed", "first": first, "second": second}
    if second["ok"]:
        result["busy_percent"] = busy_share(first["value"], second["value"])
    return result


def probe(interval: float) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "probe": "cpu_source_probe",
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "interval_s": interval,
        "sources": {},
    }
    ctypes_import = _timed(lambda: __import__("ctypes").__name__)
    result["ctypes_import"] = ctypes_import
    if ctypes_import["ok"]:
        result["sources"]["ctypes"] = _cp_time_source(read_ctypes, interval)
    else:
        result["sources"]["ctypes"] = {"status": "unavailable", "first": ctypes_import}
    result["sources"]["sysctl"] = _cp_time_source(read_sysctl, interval)
    load = _timed(os.getloadavg)
    result["sources"]["loadavg"] = {
        "status": "ok" if load["ok"] else "failed",
        "sample": load,
        "cpu_count": os.cpu_count(),
    }
    return result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between the two samples (default 5)")
    args = parser.parse_args(argv)
    if not 0.1 <= args.interval <= 60.0:
        parser.error("--interval must be between 0.1 and 60 seconds")
    print(json.dumps(probe(args.interval), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
