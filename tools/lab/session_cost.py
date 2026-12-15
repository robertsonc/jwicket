"""Compare session acquisition windows from one phase-2 samples.jsonl file, offline.

Only aggregate measurements leave this program. See docs/test-plans/session-acquisition.md
for the step names and limits of the comparison. The output cannot grant qualification.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import Any, Dict, List, Optional, Sequence, Set

Record = Dict[str, Any]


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


def busy(samples: List[Record], field: str) -> Record:
    values = []
    for row in samples:
        cpu = row.get("re")
        idle = number(cpu.get(field)) if isinstance(cpu, dict) else None
        if idle is not None and idle <= 100:
            values.append(100 - idle)
    return {
        "valid": len(values),
        "invalid": len(samples) - len(values),
        "mean_pct": round(mean(values), 4) if values else None,
        "median_pct": median(values) if values else None,
    }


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


def deliveries(rows: List[Record], mode: str) -> Record:
    reads = [r for r in rows if r["kind"] == "read"]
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
            match = re.fullmatch(rf"{flows}:(one|filtered|summary)(?::(5|10|15|30))?", str(step))
            if not match:
                raise ValueError("expected one operator and a known step")
            mode, delay = match.groups()
            active = rows[first + 1:i]
            for entry in active:
                if entry["kind"] == "read" and (
                    entry.get("step") != step or entry.get("emulated", False) is not emulated
                ):
                    raise ValueError("mixed read steps or acquisition methods")
            stats = window(active, stamp(rows[first]), stamp(row))
            steps.append({"mode": mode, "nominal_delay_s": int(delay or 5), **stats, **deliveries(active, mode)})
            first = None
            tail = i + 1
        elif row["kind"] == "read" and first is None:
            raise ValueError("unexpected read outside step")
    if first is not None or not steps:
        raise ValueError("missing completed steps")
    idle = window(rows[tail:-1], stamp(rows[tail - 1]), stamp(rows[-1]))
    for step_stats in steps:
        for key in ("busy_5s", "busy_1m"):
            active_mean, baseline = step_stats[key]["mean_pct"], idle[key]["mean_pct"]
            step_stats[key]["added_points"] = (None if active_mean is None or baseline is None
                                                else round(active_mean - baseline, 4))
    return {"flows": flows, "emulated": emulated, "idle": idle, "steps": steps}


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("samples", type=Path)
    parser.add_argument("--flows", type=int, required=True, help="generated flows in a single-operator phase-2 run")
    args = parser.parse_args(argv)
    try:
        with args.samples.open(encoding="utf-8") as stream:
            result = compare([json.loads(line) for line in stream if line.strip()], args.flows)
    except (OSError, TypeError, ValueError, OverflowError):
        parser.error("expected a complete, unambiguous single-operator trace at the requested size")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
