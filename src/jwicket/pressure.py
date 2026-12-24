"""Routing-engine read pressure: the local CPU sampler and the level (Spec 004 sections 5.8.1 and 5.8.2).

The session list, log and log-sources reads consult this level (live.py, Spec 004 section 5.8.3).
Other login classes see only the coarse level; pressure reasons, since, source and figures stay
scoped to web sessions whose own /api/health read returned routing-engine CPU within P11
(open question 15, owner-decided 2026-12-24).

Sources, in order, the first that passes its start-up check is kept for the daemon's life:

1. ``cp_time``: FreeBSD ``kern.cp_time`` (user, nice, system, interrupt, idle ticks, summed over
   CPUs) through ``ctypes`` and ``sysctlbyname``. The counters are as wide as the process's C
   ``long``: on the SRX4100's 25.2R1-S1.4 Python that is 32 bits, and the idle counter wraps
   (Q-LOAD-04 phase 0, run 2). Differences are taken modulo that width, which is exact while less
   than one wrap passes between two samples (about 260 days on that device).
2. ``loadavg``: ``os.getloadavg()`` one-minute figure over ``os.cpu_count()``, capped at 100. A
   sustained figure only: no short window.

The spec's other ``cp_time`` path, running ``/sbin/sysctl``, is left out: the bundle starts no
subprocess (SECURITY.md, environment-manipulation class). The ``rpc`` fallback needs an operator's
NETCONF session, and its level would cross login classes (open question 15), so it is not built. A
device where neither local source works is at ``unknown``.

Every number marked P*n* is Spec 004's provisional default.
"""

from __future__ import annotations

import logging
import math
import os
import statistics
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

LOG = logging.getLogger("jwicket")

NORMAL, ELEVATED, HIGH, UNKNOWN = "normal", "elevated", "high", "unknown"
_RANK = {NORMAL: 0, ELEVATED: 1, HIGH: 2}

P1_SUSTAINED_ELEVATED = 70.0
P2_SHORT_ELEVATED = 85.0
P3_LATENCY_FACTOR = 3.0
P3_LATENCY_FLOOR_S = 1.0
P4_SUSTAINED_HIGH = 85.0
P5_SHORT_HIGH = 95.0
P6_SLOW_SAMPLE_S = 2.0
P7_MARGIN = 15.0
P8_CONSECUTIVE = 3
P9_DWELL_S = 60.0
P10_INTERVAL_S = 5.0
P11_STALE_S = 60.0
P12_ELEVATED_CAP = 200
P13_RETRY_S = 30
P14_FILTERED_CAP = 100
SUSTAINED_TAU_S = 60.0
LATENCY_BASELINE_N = 20
LATENCY_CONSECUTIVE = 2
FAILURES_BEFORE_HOLD = 3

CP_TIME_STATES = 5
CP_TIME_IDLE = 4

Reader = Callable[[], Optional[List[int]]]


# --- sources --------------------------------------------------------------------------------------


def ctypes_cp_time() -> Optional[Tuple[Reader, int]]:
    """A reader of ``kern.cp_time`` through ``sysctlbyname``, and the counters' width in bits; or None."""
    try:
        import ctypes
    except (ImportError, OSError):
        return None
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        sysctlbyname = libc.sysctlbyname
    except (OSError, AttributeError):
        return None
    sysctlbyname.argtypes = [
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.c_void_p,
        ctypes.c_size_t,
    ]
    sysctlbyname.restype = ctypes.c_int
    counters = ctypes.c_ulong * CP_TIME_STATES
    want = ctypes.sizeof(counters)

    def read() -> Optional[List[int]]:
        buf = counters()
        size = ctypes.c_size_t(want)
        if sysctlbyname(b"kern.cp_time", ctypes.byref(buf), ctypes.byref(size), None, 0) != 0:
            return None
        if size.value != want:  # the kernel must fill exactly the array, or the layout is not ours
            return None
        return [int(v) for v in buf]

    return read, 8 * ctypes.sizeof(ctypes.c_ulong)


def busy_between(old: List[int], new: List[int], bits: int) -> Optional[float]:
    """Busy share, 0 to 100, between two ``cp_time`` readings whose counters wrap at ``2**bits``."""
    if len(old) != CP_TIME_STATES or len(new) != CP_TIME_STATES:
        return None
    modulus = 1 << bits
    deltas = [(n - o) % modulus for o, n in zip(old, new)]
    total = sum(deltas)
    if total <= 0:
        return None
    return 100.0 * (total - deltas[CP_TIME_IDLE]) / total


def loadavg_busy() -> Optional[float]:
    try:
        one = os.getloadavg()[0]
    except (OSError, AttributeError):
        return None
    cpus = os.cpu_count() or 1
    return min(100.0, 100.0 * one / cpus)


class Sample:
    """One sampler reading. ``short`` is None on a source without a short window, or on a failure."""

    __slots__ = ("ok", "short", "sustained", "seconds")

    def __init__(self, ok: bool, short: Optional[float], sustained: Optional[float], seconds: float) -> None:
        self.ok = ok
        self.short = short
        self.sustained = sustained
        self.seconds = seconds


class CpTimeSource:
    name = "cp_time"

    def __init__(self, read: Reader, bits: int) -> None:
        self._read = read
        self._bits = bits
        self._last: Optional[List[int]] = None
        self._last_at: Optional[float] = None
        self._sustained: Optional[float] = None

    def start(self) -> bool:
        first = self._read()
        if first is None or len(first) != CP_TIME_STATES:
            return False
        self._last, self._last_at = first, None
        return True

    def take(self, now: float) -> Tuple[Optional[float], Optional[float]]:
        new = self._read()
        if new is None or self._last is None:
            return None, None
        short = busy_between(self._last, new, self._bits)
        dt = P10_INTERVAL_S if self._last_at is None else max(0.0, now - self._last_at)
        self._last, self._last_at = new, now
        if short is None:
            return None, None
        if self._sustained is None:
            self._sustained = short
        else:
            alpha = 1.0 - math.exp(-dt / SUSTAINED_TAU_S)
            self._sustained += alpha * (short - self._sustained)
        return short, self._sustained


class LoadavgSource:
    name = "loadavg"

    def __init__(self, read: Callable[[], Optional[float]] = loadavg_busy) -> None:
        self._read = read

    def start(self) -> bool:
        return self._read() is not None

    def take(self, now: float) -> Tuple[Optional[float], Optional[float]]:
        return None, self._read()


# --- the level ------------------------------------------------------------------------------------


def _utc(wall: float) -> str:
    return datetime.fromtimestamp(wall, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Pressure:
    """The daemon-wide level (5.8.1). Thread-safe; time is passed in so tests can drive it."""

    def __init__(self, source: Optional[str], now: float, wall: float) -> None:
        self._lock = threading.Lock()
        self.on_change: Optional[Callable[[str, str, List[str]], None]] = None
        self.source = source
        self.level = UNKNOWN if source is None else NORMAL
        self.reasons: List[str] = ["sample-unavailable"] if source is None else []
        self._since_mono = now
        self._since_wall = wall
        self._sampled_wall: Optional[float] = None
        self._good_at: Optional[float] = None
        self._failures = 0
        self.short: Optional[float] = None
        self.sustained: Optional[float] = None
        self._short_el = self._short_hi = 0
        self._below_el = self._below_hi = 0
        self._baseline: Dict[bool, Deque[float]] = {
            False: deque(maxlen=LATENCY_BASELINE_N),
            True: deque(maxlen=LATENCY_BASELINE_N),
        }
        self._slow_runs = 0
        self._latency_high = False

    # Inputs

    def observe(self, sample: Sample, now: float, wall: float) -> None:
        with self._lock:
            if self.source is None:
                return
            if not sample.ok:
                if sample.seconds > P6_SLOW_SAMPLE_S:
                    self._set(HIGH, ["sample-slow"], now, wall)
                self._failed(now, wall)
                return
            self._failures = 0
            self._good_at = now
            self._sampled_wall = wall
            self.short, self.sustained = sample.short, sample.sustained
            if sample.seconds > P6_SLOW_SAMPLE_S:
                self._set(HIGH, ["sample-slow"], now, wall)
                return
            self._count(sample)
            self._evaluate(now, wall)

    def summary_latency(self, seconds: float, filtered: bool, now: float, wall: float) -> None:
        """A counted-summary device turn's duration (the latency signal)."""
        with self._lock:
            window = self._baseline[filtered]
            if len(window) == LATENCY_BASELINE_N:
                limit = max(P3_LATENCY_FACTOR * statistics.median(window), P3_LATENCY_FLOOR_S)
                self._slow_runs = self._slow_runs + 1 if seconds >= limit else 0
                self._latency_high = seconds >= limit
            if self.level == NORMAL:
                window.append(seconds)
            if self._slow_runs >= LATENCY_CONSECUTIVE and _RANK.get(self.level, 1) < _RANK[ELEVATED]:
                self._set(ELEVATED, ["summary-latency"], now, wall)

    def tick(self, now: float, wall: float) -> str:
        """Read and age the level atomically. A stalled sampler becomes unknown after P11."""
        with self._lock:
            if self.source is None or self.level == UNKNOWN:
                return self.level
            last = self._good_at if self._good_at is not None else self._since_mono
            if now - last > P11_STALE_S:
                self._set(UNKNOWN, ["sample-unavailable"], now, wall)
            return self.level

    # Output

    def snapshot(self) -> Dict[str, Any]:
        """Detailed pressure metadata for a session authorized to read routing-engine CPU (no figures)."""
        with self._lock:
            return {
                "level": self.level,
                "since": _utc(self._since_wall),
                "reasons": list(self.reasons),
                "source": self.source,
            }

    def figures(self) -> Dict[str, Any]:
        with self._lock:
            found: Dict[str, Any] = {}
            if self._sampled_wall is not None:
                found["sampled_at"] = _utc(self._sampled_wall)
            if self.short is not None:
                found["re_busy"] = round(self.short)
            if self.sustained is not None:
                found["re_busy_sustained"] = round(self.sustained)
            return found

    # Internals (called with the lock held)

    def _failed(self, now: float, wall: float) -> None:
        self._failures += 1
        if self._failures == FAILURES_BEFORE_HOLD:
            LOG.warning("pressure: %s failed %d samples in a row; holding the level", self.source, self._failures)
        last = self._good_at if self._good_at is not None else self._since_mono
        if self._failures >= FAILURES_BEFORE_HOLD and now - last > P11_STALE_S:
            self._set(UNKNOWN, ["sample-unavailable"], now, wall)

    def _count(self, sample: Sample) -> None:
        short, sus = sample.short, sample.sustained
        self._short_el = self._short_el + 1 if short is not None and short >= P2_SHORT_ELEVATED else 0
        self._short_hi = self._short_hi + 1 if short is not None and short >= P5_SHORT_HIGH else 0
        low_el = P1_SUSTAINED_ELEVATED - P7_MARGIN
        low_hi = P4_SUSTAINED_HIGH - P7_MARGIN
        self._below_el = self._below_el + 1 if sus is not None and sus <= low_el else 0
        self._below_hi = self._below_hi + 1 if sus is not None and sus <= low_hi else 0

    def _entry(self) -> Tuple[str, List[str]]:
        """The highest level whose entry condition holds now, and why."""
        sus = self.sustained
        high: List[str] = []
        if sus is not None and sus >= P4_SUSTAINED_HIGH:
            high.append("sustained-cpu")
        if self._short_hi >= P8_CONSECUTIVE:
            high.append("short-cpu")
        if high:
            return HIGH, high
        elevated: List[str] = []
        if sus is not None and sus >= P1_SUSTAINED_ELEVATED:
            elevated.append("sustained-cpu")
        if self._short_el >= P8_CONSECUTIVE:
            elevated.append("short-cpu")
        if self._slow_runs >= LATENCY_CONSECUTIVE:
            elevated.append("summary-latency")
        if elevated:
            return ELEVATED, elevated
        return NORMAL, []

    def _evaluate(self, now: float, wall: float) -> None:
        target, why = self._entry()
        if self.level == UNKNOWN:
            self._set(target, why, now, wall)
            return
        if _RANK[target] > _RANK[self.level]:
            self._set(target, why, now, wall)
            return
        if target == self.level and why:
            self.reasons = why
        dwelt = now - self._since_mono >= P9_DWELL_S
        if self.level == HIGH and dwelt and self._below_hi >= P8_CONSECUTIVE:
            self._set(ELEVATED, why or self.reasons, now, wall)
        elif self.level == ELEVATED and dwelt and self._below_el >= P8_CONSECUTIVE and not self._latency_high:
            self._set(NORMAL, [], now, wall)

    def _set(self, level: str, reasons: List[str], now: float, wall: float) -> None:
        if level != self.level:
            LOG.info("pressure: %s -> %s (%s)", self.level, level, ", ".join(reasons) or "clear")
            if self.on_change is not None:
                try:
                    self.on_change(self.level, level, list(reasons))
                except Exception:  # noqa: BLE001 - a failed record must not leave the old, lower level in force
                    LOG.warning("pressure: the level change could not be recorded", exc_info=True)
            self._since_mono, self._since_wall = now, wall
            self._below_el = self._below_hi = 0
        self.level = level
        self.reasons = list(reasons)


# --- the sampler thread ---------------------------------------------------------------------------


def choose_source(
    cp_time: Optional[Tuple[Reader, int]] = None,
    loadavg: Optional[Callable[[], Optional[float]]] = None,
    probe_ctypes: bool = True,
) -> Optional[Any]:
    """The first source that passes its start-up check (5.8.2), or None."""

    def works(source: Any) -> bool:
        try:
            return bool(source.start())
        except Exception:  # noqa: BLE001 - a source that cannot start is skipped, never fatal to the daemon
            LOG.debug("pressure: %s start-up check raised", source.name, exc_info=True)
            return False

    found = cp_time if cp_time is not None else (ctypes_cp_time() if probe_ctypes else None)
    if found is not None:
        source = CpTimeSource(*found)
        if works(source):
            return source
    lavg = LoadavgSource(loadavg) if loadavg is not None else LoadavgSource()
    if works(lavg):
        return lavg
    return None


class Sampler:
    """One daemon thread, every P10; sends no RPC and starts no process."""

    def __init__(self, source: Optional[Any] = None, clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time) -> None:
        self._source = source
        self._clock = clock
        self._wall = wall
        self.pressure = Pressure(getattr(source, "name", None), clock(), wall())
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def step(self) -> None:
        now = self._clock()
        if self._source is not None:
            started = time.monotonic()
            try:
                short, sustained = self._source.take(now)
            except Exception:  # noqa: BLE001 - a sampler failure must never stop the daemon
                LOG.debug("pressure: sample raised", exc_info=True)
                short, sustained = None, None
            seconds = time.monotonic() - started
            # NaN is below every threshold, so it would read as normal.
            ok = sustained is not None and math.isfinite(sustained)
            self.pressure.observe(Sample(ok, short, sustained, seconds), now, self._wall())
        self.pressure.tick(now, self._wall())

    def start(self) -> None:
        LOG.info("pressure: source %s", getattr(self._source, "name", None) or "none (level unknown)")
        self._thread = threading.Thread(target=self._run, name="jwicket-pressure", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(P10_INTERVAL_S):
            self.step()
