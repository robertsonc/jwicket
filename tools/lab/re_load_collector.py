"""Lab-only collector and canary for Q-LOAD-04 phase 0 on the lab SRX4100 (docs/test-plans/srx4100-re-load.md).

Runs on the desk host, never on the device, and is not part of the bundle. Over one NETCONF session as
the named lab account it reads, on a schedule of phases:

- every phase interval: ``get-route-engine-information`` (all four CPU windows, load average, memory)
  and ``get-performance-summary-information`` (data-plane CPU, flow sessions), each with its latency;
- every 30 s: ``show system processes extensive`` (the CPU and load-average header, mgd, J-Wicket and
  the top processes);
- every 60 s, the canary: a timed ``show version`` and ``show route summary`` over a separate SSH CLI
  session.

It writes one JSON object per line to ``samples.jsonl`` and stops at once, exit 3, on an abort
criterion it can see: short-window routing-engine idle 0, idle at or below 10 for more than 60 s, or a
CLI command slower than 5 s or failing, or no idle figure to check. It reads only; it sends no
configuration RPC. It stops only itself: whoever runs the generator or a browser must stop them on
that exit. ``re_load_phase2.py`` stops its own reads and generator.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

PROCESS_EVERY_S = 30.0
CANARY_EVERY_S = 60.0
CLI_ABORT_S = 5.0
BUSY_IDLE_FLOOR = 10  # idle at or below this is busy at or above 90 %
BUSY_ABORT_S = 60.0

RE_FIELDS = (
    *(
        f"cpu-{state}{suffix}"
        for suffix in ("", "1", "2", "3")
        for state in ("user", "background", "system", "interrupt", "idle")
    ),
    "load-average-one",
    "load-average-five",
    "load-average-fifteen",
    "memory-system-total-util",
)
SPU_FIELDS = ("spu-cpu-utilization", "spu-memory-utilization", "spu-current-flow-session")
PROCESS_NAMES = ("mgd", "jwicket", "python", "jlaunchd", "sshd", "netconf")


@dataclass(frozen=True)
class Phase:
    name: str
    seconds: float
    interval: float


def parse_schedule(text: str) -> List[Phase]:
    """``name:seconds:interval`` items, comma-separated; every number positive."""
    phases = []
    for item in text.split(","):
        name, seconds, interval = item.split(":")
        phase = Phase(name.strip(), float(seconds), float(interval))
        if not phase.name or phase.seconds <= 0 or phase.interval <= 0:
            raise ValueError(f"bad phase: {item!r}")
        phases.append(phase)
    return phases


def fields(element: Any, names: Sequence[str]) -> Dict[str, Optional[float]]:
    """The first element of each name under ``element``, as a number, or None when absent or not a number."""
    found: Dict[str, Optional[float]] = {}
    for name in names:
        node = element.find(f".//{name}")
        text = (node.text or "").strip() if node is not None else ""
        try:
            found[name] = float(text)
        except ValueError:
            found[name] = None
    return found


def process_lines(text: str) -> Dict[str, Any]:
    """The header (up to the column titles) and the lines naming a process of interest, from the CLI text."""
    lines = text.splitlines()
    header: List[str] = []
    for line in lines:
        if line.lstrip().startswith("PID"):
            break
        if line.strip():
            header.append(line.strip())
    picked = [line.rstrip() for line in lines if any(f" {name}" in line for name in PROCESS_NAMES)]
    top = [line.rstrip() for line in lines[len(header) : len(header) + 12]]
    return {"header": header, "picked": picked[:40], "top": top}


class Busy:
    """Tracks the abort criterion on short-window idle."""

    def __init__(self) -> None:
        self.since: Optional[float] = None

    def check(self, idle: Optional[float], now: float) -> Optional[str]:
        if idle is None:
            return None
        if idle <= 0:
            return "short-window routing-engine idle 0"
        if idle <= BUSY_IDLE_FLOOR:
            self.since = now if self.since is None else self.since
            if now - self.since > BUSY_ABORT_S:
                return (
                    f"short-window routing-engine idle at or below {BUSY_IDLE_FLOOR} "
                    f"for more than {BUSY_ABORT_S:.0f} s"
                )
        else:
            self.since = None
        return None


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def timed_cli(ssh: List[str], command: str) -> Dict[str, Any]:
    start = time.monotonic()
    try:
        done = subprocess.run([*ssh, command], capture_output=True, timeout=30, check=False)  # noqa: S603
        code: Optional[int] = done.returncode
    except subprocess.TimeoutExpired:
        code = None
    return {"command": command, "seconds": round(time.monotonic() - start, 3), "exit": code}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--key", required=True, help="SSH private key file")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--schedule", default="idle:1800:60,c5:1800:5,c1:600:1")
    args = parser.parse_args(argv)

    from jnpr.junos import Device  # PyEZ, the installer's pinned version

    phases = parse_schedule(args.schedule)
    args.out.mkdir(parents=True, exist_ok=True)
    ssh = ["ssh", "-i", args.key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", f"{args.user}@{args.host}"]
    dev = Device(host=args.host, user=args.user, ssh_private_key_file=args.key, port=830, gather_facts=False)
    dev.open()
    dev.timeout = 30
    busy = Busy()
    last_process = last_canary = float("-inf")
    with (args.out / "samples.jsonl").open("a", encoding="utf-8") as out:

        def write(record: Dict[str, Any]) -> None:
            out.write(json.dumps(record, sort_keys=True) + "\n")
            out.flush()

        write({"kind": "start", "utc": utc(), "schedule": args.schedule, "host": "LAB_MGMT_IP", "user": args.user})
        for phase in phases:
            marker = {"kind": "phase", "utc": utc(), "phase": phase.name}
            write({**marker, "seconds": phase.seconds, "interval": phase.interval})
            end = time.monotonic() + phase.seconds
            next_at = time.monotonic()
            while time.monotonic() < end:
                now = time.monotonic()
                record: Dict[str, Any] = {"kind": "sample", "utc": utc(), "phase": phase.name}
                t = time.monotonic()
                re_info = dev.rpc.get_route_engine_information()
                record["re_s"] = round(time.monotonic() - t, 4)
                record["re"] = fields(re_info, RE_FIELDS)
                t = time.monotonic()
                spu = dev.rpc.get_performance_summary_information()
                record["spu_s"] = round(time.monotonic() - t, 4)
                record["spu"] = fields(spu, SPU_FIELDS)
                write(record)
                reason = busy.check(record["re"]["cpu-idle"], now)
                if record["re"]["cpu-idle"] is None:
                    reason = "no short-window routing-engine idle in the reply"
                # An abort is written before the slower reads, which could wait on a busy device.
                if not reason and now - last_process >= PROCESS_EVERY_S:
                    last_process = now
                    t = time.monotonic()
                    reply = dev.rpc.cli("show system processes extensive", format="text")
                    text = "".join(reply.itertext()) if reply is not None else ""
                    write({"kind": "processes", "utc": utc(), "phase": phase.name,
                           "seconds": round(time.monotonic() - t, 3), **process_lines(text)})
                if not reason and now - last_canary >= CANARY_EVERY_S:
                    last_canary = now
                    for command in ("show version", "show route summary"):
                        timing = timed_cli(ssh, command)
                        write({"kind": "canary", "utc": utc(), "phase": phase.name, **timing})
                        if timing["exit"] != 0 or timing["seconds"] > CLI_ABORT_S:
                            reason = reason or f"CLI {command!r}: exit {timing['exit']}, {timing['seconds']} s"
                if reason:
                    write({"kind": "abort", "utc": utc(), "phase": phase.name, "reason": reason})
                    dev.close()
                    print(f"ABORT: {reason}", file=sys.stderr)
                    return 3
                next_at += phase.interval
                time.sleep(max(0.0, next_at - time.monotonic()))
        write({"kind": "end", "utc": utc()})
    dev.close()
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
