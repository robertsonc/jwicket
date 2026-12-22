"""Compare session acquisition windows from a phase-2 samples.jsonl or an archived busy series, offline.

A phase-2 recording is read with ``--flows``. The dated series under docs/evidence have no step
markers, so their windows are given by time (``--window``, ``--baseline``) or by run and phase
(``--run``, ``--baseline-run``). Only aggregate measurements leave this program. See
docs/test-plans/session-acquisition.md for the step names and limits of the comparison. The output
cannot grant qualification.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from datetime import datetime
from pathlib import Path
from statistics import mean, median, stdev
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

Record = Dict[str, Any]
BATCH = 12  # one minute of five-second samples, so neighbouring samples of one read are not counted twice
MIN_BATCHES = 5
IDLE_FLOOR, BUSY_ABORT_S = 10, 60.0  # the load plan's section 5


def number(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < math.inf:
        return float(value)
    return None


def stamp(row: Record) -> datetime:
    raw = row.get("utc")
    if not isinstance(raw, str):
        raise TypeError("missing UTC timestamp")
    value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("missing timezone")
    return value


def idle_pct(row: Record, field: str) -> Optional[float]:
    cpu = row.get("re")
    idle = number(cpu.get(field)) if isinstance(cpu, dict) else None
    return idle if idle is not None and idle <= 100 else None


def busy_values(samples: List[Record], field: str) -> List[float]:
    return [100 - idle for idle in (idle_pct(r, field) for r in samples) if idle is not None]


def longest_run(values: Sequence[float], floor: float) -> int:
    """The most consecutive samples at or above ``floor``."""
    longest = run = 0
    for value in values:
        run = run + 1 if value >= floor else 0
        longest = max(longest, run)
    return longest


def spread(values: Sequence[float]) -> Record:
    ordered = sorted(values)
    return {
        "valid": len(values),
        "mean_pct": round(mean(values), 4) if values else None,
        "median_pct": median(values) if values else None,
        "p95_pct": ordered[math.ceil(0.95 * len(ordered)) - 1] if ordered else None,
        "max_pct": ordered[-1] if ordered else None,
        "longest_run_90": longest_run(values, 90),
    }


def busy(samples: List[Record], field: str) -> Record:
    values = busy_values(samples, field)
    return {**spread(values), "invalid": len(samples) - len(values)}


def standard_error(values: Sequence[float]) -> Optional[float]:
    """Of the mean, from one-minute batch means. Unknown for a window under five minutes."""
    batches = [mean(values[i:i + BATCH]) for i in range(0, len(values) - BATCH + 1, BATCH)]
    return stdev(batches) / math.sqrt(len(batches)) if len(batches) >= MIN_BATCHES else None


def added_cost(active: Sequence[float], baseline: Sequence[float], seconds: float,
               observations: Optional[int], in_flight_s: Optional[float]) -> Record:
    """Added mean busy over one baseline, and what each observation and each second of reading cost.

    The margin is two standard errors of sampling noise. It says nothing about background load
    that moved between the windows: compare baselines taken before and after for that."""
    if not active or not baseline:
        return {"added_points": None, "margin_points": None, "point_seconds_per_observation": None,
                "in_flight_share": None, "points_in_flight": None}
    added = mean(active) - mean(baseline)
    errors = [standard_error(active), standard_error(baseline)]
    known = [e for e in errors if e is not None]
    share = in_flight_s / seconds if in_flight_s else None
    return {
        "added_points": round(added, 4),
        "margin_points": round(2 * math.hypot(*known), 4) if len(known) == 2 else None,
        "point_seconds_per_observation": round(added * seconds / observations, 1) if observations else None,
        "in_flight_share": round(share, 4) if share is not None else None,
        "points_in_flight": round(added / share, 1) if share else None,
    }


def stop_rule(samples: Sequence[Tuple[float, float]]) -> Optional[str]:
    """The first routing-engine stop of the load plan's section 5 in (seconds, busy) samples."""
    since: Optional[float] = None
    for at, value in samples:
        if value >= 100:
            return "zero short-window RE idle meets the load plan's stop condition"
        if value < 100 - IDLE_FLOOR:
            since = None
            continue
        since = at if since is None else since
        if at - since > BUSY_ABORT_S:
            return "short-window RE busy at or above 90 for more than 60 s meets the load plan's stop condition"
    return None


def window(rows: List[Record], start: datetime, end: datetime) -> Record:
    samples = [r for r in rows if r["kind"] == "sample"]
    seconds = (end - start).total_seconds()
    if seconds <= 0:
        raise ValueError("invalid window length")
    times = [start, *(stamp(r) for r in samples), end]
    return {
        "seconds": round(seconds, 3),
        "max_sample_gap_s": max((b - a).total_seconds() for a, b in zip(times, times[1:])),
        "busy_5s": busy(samples, "cpu-idle"),
        "busy_1m": busy(samples, "cpu-idle1"),
    }


def observations(lists: List[Record]) -> Record:
    """Distinct lists, regardless of whether the original or a joined delivery arrived first."""
    seen: Set[str] = set()
    times: List[datetime] = []
    for row in lists:
        if row.get("reused") and not row.get("joined"):
            continue
        if not row.get("emulated"):
            key = row.get("sample_id")
            if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
                return {"distinct_lists": None, "list_gap_p50_s": None}
            if key in seen:
                continue
            seen.add(key)
        times.append(stamp(row))
    gaps = [(later - earlier).total_seconds() for earlier, later in zip(times, times[1:])]
    return {"distinct_lists": len(times), "list_gap_p50_s": round(median(gaps), 4) if gaps else None}


def delay_stats(values: List[float]) -> Record:
    return {
        "count": len(values),
        "min": min(values, default=None),
        "p50": round(median(values), 4) if values else None,
        "max": max(values, default=None),
    }


def pacing(reads: List[Record], suffix: Optional[str], emulated: bool) -> Record:
    """Separate the planned setting from the server, driver and recorded timing."""
    nominal = int(suffix) if suffix else None
    if emulated and nominal is None and all(number(r.get("delay_s", 5)) == 5 for r in reads):
        # The archived NETCONF emulator used a fixed five-second wait. HTTP follows the server.
        nominal = 5
    suggested = [s for s in (number(r.get("suggested_interval_s")) for r in reads) if s is not None and s > 0]
    requested = [s for s in (number(r.get("delay_s")) for r in reads) if s is not None]
    # Each UTC stamp follows a completed request. Never bridge a missing duration or
    # count the end-of-step tail as a completed wait. Keep refusals and retries in order.
    # Two windows of one sign-in interleave, so a wait is measured within one client.
    estimates = []
    clients = {r.get("client"): [q for q in reads if q.get("client") == r.get("client")] for r in reads}
    for previous, current in (pair for own in clients.values() for pair in zip(own, own[1:])):
        elapsed = (stamp(current) - stamp(previous)).total_seconds()
        duration = number(current.get("seconds"))
        if duration is not None and elapsed >= duration:
            estimates.append(round(elapsed - duration, 4))
    return {
        "nominal_delay_s": nominal,
        "suggested_interval_s": delay_stats(suggested),
        "requested_delay_s": delay_stats(requested),
        "estimated_delay_s": delay_stats(estimates),
    }


def deliveries(reads: List[Record], mode: str) -> Record:
    # A successful HTTP response can still be a refused list. A gauge cannot
    # confirm a fresh acquisition because its cache flag is absent in old traces.
    summaries = [r for r in reads if r.get("status") == 200 and r.get("table_status") == "not-requested"
                 and r.get("summary_status") == "ok"]
    lists = [r for r in reads if (r.get("status") == 200 and r.get("table_status") == "ok")
             or (r.get("emulated") and r.get("status") == "ok" and r.get("listed") is True)]
    if (mode == "summary" and lists) or (mode != "summary" and summaries):
        raise ValueError("read type disagrees with step")
    ok = summaries if mode == "summary" else lists
    durations = sorted(d for d in (number(r.get("seconds")) for r in ok) if d is not None)
    counts = [c for c in (number(r.get("matching")) for r in ok) if c is not None]
    return {
        "attempts": len(reads), "ok": len(ok),
        "http_429": sum(r.get("status") == 429 for r in reads),
        "refused": sum(r.get("table_status") == "refused" or r.get("listed") is False for r in reads),
        "joined": sum(r.get("joined") is True for r in ok),
        "cached": sum(r.get("reused") is True and not r.get("joined") for r in ok),
        "min_matching": min(counts, default=None), "max_matching": max(counts, default=None),
        **observations(lists),
        "timed_ok": len(durations),
        "delivery_p50_s": round(median(durations), 4) if durations else None,
        "delivery_p95_s": durations[math.ceil(0.95 * len(durations)) - 1] if durations else None,
        "delivery_max_s": max(durations) if durations else None,
    }


def compare(records: List[Record], flows: int) -> Record:
    """Match each single-operator window to the idle tail of that same generator size."""
    if not all(isinstance(r, dict) and "kind" in r for r in records):
        raise ValueError("expected JSON objects with kind")
    if not records or records[0]["kind"] != "start" or records[-1]["kind"] != "end":
        raise ValueError("expected a complete run")
    if any(r["kind"] in ("start", "end") for r in records[1:-1]):
        raise ValueError("expected a single run")
    emulated = records[0].get("emulate")
    if not isinstance(emulated, bool):
        raise TypeError("unknown acquisition method")
    if records[-1].get("aborted") or any(r["kind"] == "abort" for r in records):
        raise ValueError("aborted run")
    cpu = [(stamp(r).timestamp(), idle_pct(r, "cpu-idle")) for r in records if r["kind"] == "sample"]
    stopped = stop_rule([(at, 100 - idle) for at, idle in cpu if idle is not None])
    if stopped:
        raise ValueError(stopped)
    sizes = [i for i, r in enumerate(records) if r["kind"] == "size" and r.get("size") == flows]
    if len(sizes) != 1:
        raise ValueError("expected exactly one matching generator size")
    rows = records[sizes[0] + 1:]
    end = next((i for i, r in enumerate(rows) if r["kind"] in ("size", "end")), len(rows))
    rows = rows[:end + 1]
    if not rows or rows[0]["kind"] == "end":
        raise ValueError("empty size window")
    generator = [i for i, r in enumerate(rows) if r["kind"] == "generator"]
    if not generator or rows[generator[0]].get("flows") != flows or rows[generator[0]].get("exit") != 0:
        raise ValueError("unconfirmed generator setting")
    if any(r["kind"] in ("read", "sign-in") for r in rows[:generator[0]]):
        raise ValueError("data precede generator setting")
    if len(generator) > 1:
        if len(generator) > 2 or rows[generator[1]].get("flows") != 0 or rows[-1]["kind"] != "end":
            raise ValueError("generator changed during comparison")
        rows = rows[:generator[1] + 1]
    times = [stamp(r) for r in rows]
    if times != sorted(times):
        raise ValueError("timestamps must be in order")
    if any(r["kind"] == "pull" for r in rows):
        raise ValueError("direct pulls contaminate the idle window")
    steps = []
    windows: List[List[Record]] = []
    first = None
    tail = 0
    for i, row in enumerate(rows):
        if row["kind"] == "sign-in":
            if first is not None or row.get("sessions", 1) != 1:
                raise ValueError("expected one sign-in")
            first = i
        elif row["kind"] == "sign-out":
            if first is None or row.get("step") != rows[first].get("step"):
                raise ValueError("unpaired sign-out")
            step = row.get("step")
            match = re.fullmatch(rf"{flows}:(one|two|filtered|summary)(?::(5|10|15|30|60))?", str(step))
            if not match:
                raise ValueError("expected one operator and a known step")
            mode, delay = match.groups()
            active = rows[first + 1:i]
            reads = [entry for entry in active if entry["kind"] == "read"]
            if any(r.get("step") != step or r.get("emulated", False) is not emulated for r in reads):
                raise ValueError("mixed read steps or acquisition methods")
            stats = window(active, stamp(rows[first]), stamp(row))
            steps.append({"mode": mode, **pacing(reads, delay, emulated), **stats, **deliveries(reads, mode)})
            windows.append(active)
            first = None
            tail = i + 1
        elif row["kind"] == "read" and first is None:
            raise ValueError("unexpected read outside step")
    if first is not None or not steps:
        raise ValueError("missing completed steps")
    idle = window(rows[tail:-1], stamp(rows[tail - 1]), stamp(rows[-1]))
    before = settled(rows)
    rest = busy_values([r for r in rows[tail:-1] if r["kind"] == "sample"], "cpu-idle")
    for step_stats, active in zip(steps, windows):
        for key in ("busy_5s", "busy_1m"):
            active_mean, baseline = step_stats[key]["mean_pct"], idle[key]["mean_pct"]
            step_stats[key]["added_points"] = (None if active_mean is None or baseline is None
                                                else round(active_mean - baseline, 4))
        values = busy_values([r for r in active if r["kind"] == "sample"], "cpu-idle")
        # A 429 waited without reading, and a shared reply was read once.
        own = [number(r.get("seconds")) for r in active
               if r["kind"] == "read" and not r.get("reused") and r.get("status") != 429]
        in_flight = None if None in own else sum(s for s in own if s is not None)
        seen = step_stats["distinct_lists"] if step_stats["mode"] != "summary" else fresh_summaries(active)
        step_stats["over_idle_after"] = added_cost(values, rest, step_stats["seconds"], seen, in_flight)
        step_stats["over_idle_before"] = added_cost(
            values, busy_values(before, "cpu-idle"), step_stats["seconds"], seen, in_flight)
        step_stats["longest_run_50_over_idle"] = longest_run(values, mean(rest) + 50) if rest else None
    return {"flows": flows, "emulated": emulated, "idle": idle, "steps": steps,
            "idle_before": busy(before, "cpu-idle")}


def fresh_summaries(active: List[Record]) -> Optional[int]:
    """Summary-only reads that reached the device. Unknown when any reply does not say."""
    reads = [r for r in active if r["kind"] == "read" and r.get("status") == 200
             and r.get("summary_status") == "ok" and not r.get("reused")]
    if any(not isinstance(r.get("summary_cached"), bool) for r in reads):
        return None
    return sum(r["summary_cached"] is False for r in reads)


def settled(rows: List[Record]) -> List[Record]:
    """Samples between the confirmed session count and the first sign-in: the load is on, nobody reads."""
    signed = next(i for i, r in enumerate(rows) if r["kind"] == "sign-in")
    counts = [i for i, r in enumerate(rows[:signed]) if r["kind"] == "count"]
    return [r for r in rows[counts[-1]:signed] if r["kind"] == "sample"] if counts else []


# --- dated series without step markers ------------------------------------------------------------


def dated(data: Any, spec: str) -> Tuple[List[float], float]:
    """Busy values and length of ``START/END`` (ISO times, both included) in one ``[[time, busy], ...]`` list."""
    start, end = (datetime.fromisoformat(part) for part in spec.split("/"))
    values = [float(v) for t, v in data if start <= datetime.fromisoformat(t) <= end]
    seconds = (end - start).total_seconds()
    if not values or seconds <= 0:
        raise ValueError("empty window")
    return values, seconds


def compare_series(data: Any, active: str, baselines: Sequence[str], lists: Optional[int],
                   in_flight_s: Optional[float]) -> Record:
    values, seconds = dated(data, active)
    origin = datetime.fromisoformat(data[0][0])
    return {
        "stop_rule": stop_rule([((datetime.fromisoformat(t) - origin).total_seconds(), v) for t, v in data]),
        "seconds": seconds, "busy_5s": spread(values), "lists": lists,
        "baselines": [{"window": spec, "busy_5s": spread(base), **added_cost(values, base, seconds, lists, in_flight_s)}
                      for spec, base in ((s, dated(data, s)[0]) for s in baselines)],
    }


def compare_runs(rows: List[Record], active: str, baselines: Sequence[str]) -> Record:
    """The dev10 exports: ``RUN`` or ``RUN:PHASE`` selects busy samples, and the run's fresh reads count."""

    def busy_of(name: str) -> List[Record]:
        run, _, phase = name.partition(":")
        found = [r for r in rows if r.get("run") == run and r.get("kind") == "re"
                 and (not phase or r.get("phase") == phase)]
        if not found:
            raise ValueError("no samples for that run")
        return found

    samples = busy_of(active)
    values = [float(r["busy"]) for r in samples]
    # Each sample covers the five seconds before it.
    seconds = float(samples[-1]["at"]) - float(samples[0]["at"]) + 5
    run = active.partition(":")[0]
    # A refused read still occupied the device for its summary, so it counts as time in flight only.
    reads = [r for r in rows if r.get("run") == run and r.get("kind") == "read"]
    lists = sum(r.get("fresh") is True for r in reads)
    in_flight = sum(float(r["elapsed_s"]) for r in reads)
    ends = [r for r in rows if r.get("run") == run and r.get("kind") == "result"]
    bases = {name: [float(r["busy"]) for r in busy_of(name)] for name in baselines}
    return {
        "stop_rule": stop_rule([(float(r["at"]), float(r["busy"])) for r in samples]),
        "stopped_early": any(r.get("auto_duration_s") is None for r in ends),
        "seconds": round(seconds, 3), "busy_5s": spread(values), "lists": lists,
        "rows_p50": median([r["rows"] for r in reads if r.get("fresh") is True]) if lists else None,
        "baselines": [{"window": name, "busy_5s": spread(base), **added_cost(values, base, seconds, lists, in_flight)}
                      for name, base in bases.items()],
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("samples", type=Path)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--flows", type=int, help="generated flows in a single-operator phase-2 run")
    which.add_argument("--window", metavar="START/END", help="reading window in an archived busy series, ISO times")
    which.add_argument("--run", metavar="RUN[:PHASE]", help="reading window in an archived dev10 export")
    parser.add_argument("--baseline", metavar="START/END", action="append", default=[], help="with --window")
    parser.add_argument("--baseline-run", metavar="RUN[:PHASE]", action="append", default=[], help="with --run")
    parser.add_argument("--lists", type=int, help="with --window: list reads the window made")
    parser.add_argument("--in-flight-s", type=float, help="with --window: total seconds spent reading")
    args = parser.parse_args(argv)
    if (args.window and not args.baseline) or (args.run and not args.baseline_run):
        parser.error("a reading window needs at least one baseline")
    try:
        text = args.samples.read_text(encoding="utf-8")
        if args.window:
            series = json.loads(text)["srx4100"]
            result = compare_series(series, args.window, args.baseline, args.lists, args.in_flight_s)
        else:
            records = [json.loads(line) for line in text.splitlines() if line.strip()]
            result = (compare_runs(records, args.run, args.baseline_run) if args.run
                      else compare(records, args.flows))
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        parser.error("expected a complete, unambiguous single-operator trace, or a window with samples")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
