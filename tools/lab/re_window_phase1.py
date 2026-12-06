"""Lab-only run for Q-LOAD-04 phase 1 on the lab SRX4100 (docs/test-plans/srx4100-re-load.md): window semantics.

Runs on the desk host, never on the device, and is not part of the bundle. It reads, once a second
over one NETCONF session as the named lab account, and records side by side:

- ``get-route-engine-information``: ``cpu-*`` with no suffix and with ``1`` to ``3``, and the load averages;
- the CLI text of ``show chassis routing-engine`` (its "5 sec", "1 min", "5 min" and "15 min" blocks);
- ``kern.cp_time`` through ``request-shell-execute`` (``sysctl -n kern.cp_time``): the full 64-bit
  counters, which a local sampler would difference. Phase 0 showed the CPU line of
  ``show system processes extensive`` never changes on this release, so it is not used.

After a quiet lead-in it runs one burst: ``get-flow-session-information`` back to back over a
second NETCONF session, one pull at a time, for the burst length, then stops and keeps sampling so
the slow windows can be watched coming down. Every 60 s the canary times ``show version`` and
``show route summary`` over SSH. It stops at once, exit 3, on the abort criteria it can see:
5-second idle 0, idle at or below 10 for more than 60 s, or a CLI command slower than 5 s or
failing. It sends no configuration RPC.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

CANARY_EVERY_S = 60.0
CLI_ABORT_S = 5.0
BUSY_IDLE_FLOOR = 10
BUSY_ABORT_S = 60.0
STATES = ("user", "background", "system", "interrupt", "idle")
XML_FIELDS = (
    *(f"cpu-{s}{w}" for w in ("", "1", "2", "3") for s in STATES),
    "load-average-one",
    "load-average-five",
    "load-average-fifteen",
)
CLI_STATE = {"User": "user", "Background": "background", "Kernel": "system", "Interrupt": "interrupt", "Idle": "idle"}


def xml_fields(element: Any) -> Dict[str, Optional[float]]:
    found: Dict[str, Optional[float]] = {}
    for name in XML_FIELDS:
        node = element.find(f".//{name}")
        text = (node.text or "").strip() if node is not None else ""
        try:
            found[name] = float(text)
        except ValueError:
            found[name] = None
    return found


def parse_chassis(text: str) -> Dict[str, Any]:
    """The four CPU blocks and the load averages from ``show chassis routing-engine`` text."""
    windows: Dict[str, Dict[str, float]] = {}
    current: Optional[str] = None
    lines = text.splitlines()
    load: Optional[List[float]] = None
    for i, line in enumerate(lines):
        block = re.match(r"\s*(\d+ (?:sec|min)) CPU utilization:", line)
        if block:
            current = block.group(1)
            windows[current] = {}
            continue
        state = re.match(r"\s*(User|Background|Kernel|Interrupt|Idle)\s+(\d+) percent", line)
        if state and current is not None:
            windows[current][CLI_STATE[state.group(1)]] = float(state.group(2))
            continue
        current = None
        if line.strip().startswith("Load averages:") and i + 1 < len(lines):
            parts = lines[i + 1].split()
            if len(parts) == 3:
                load = [float(p) for p in parts]
    return {"windows": windows, "load": load}


def parse_cp_time(text: str) -> Optional[List[int]]:
    parts = text.split()
    if len(parts) != len(STATES) or not all(p.isdigit() for p in parts):
        return None
    return [int(p) for p in parts]


class Busy:
    """The abort criterion on 5-second idle."""

    def __init__(self) -> None:
        self.since: Optional[float] = None

    def check(self, idle: Optional[float], now: float) -> Optional[str]:
        if idle is None:
            return None
        if idle <= 0:
            return "5-second routing-engine idle 0"
        if idle <= BUSY_IDLE_FLOOR:
            self.since = now if self.since is None else self.since
            if now - self.since > BUSY_ABORT_S:
                return f"5-second routing-engine idle at or below {BUSY_IDLE_FLOOR} for more than {BUSY_ABORT_S:.0f} s"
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
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--key", required=True, help="SSH private key file")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--lead", type=float, default=180.0, help="quiet seconds before the burst")
    parser.add_argument("--burst", type=float, default=60.0, help="burst seconds")
    parser.add_argument("--tail", type=float, default=960.0, help="seconds after the burst")
    args = parser.parse_args(argv)

    from jnpr.junos import Device  # PyEZ, the installer's pinned version

    def device() -> Any:
        dev = Device(host=args.host, user=args.user, ssh_private_key_file=args.key, port=830, gather_facts=False)
        dev.open()
        dev.timeout = 60
        return dev

    args.out.mkdir(parents=True, exist_ok=True)
    ssh = ["ssh", "-i", args.key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", f"{args.user}@{args.host}"]
    dev, puller = device(), device()
    lock = threading.Lock()
    stop = threading.Event()
    out = (args.out / "samples.jsonl").open("a", encoding="utf-8")

    def write(record: Dict[str, Any]) -> None:
        with lock:
            out.write(json.dumps(record, sort_keys=True) + "\n")
            out.flush()

    def burst(until: float) -> None:
        write({"kind": "burst-start", "utc": utc()})
        n = 0
        while time.monotonic() < until and not stop.is_set():
            t = time.monotonic()
            reply = puller.rpc.get_flow_session_information()
            n += 1
            write({"kind": "pull", "utc": utc(), "n": n, "seconds": round(time.monotonic() - t, 3),
                   "sessions": len(reply.findall(".//flow-session"))})
        write({"kind": "burst-end", "utc": utc(), "pulls": n})

    start = time.monotonic()
    burst_at = start + args.lead
    burst_end = burst_at + args.burst
    end = burst_end + args.tail
    write({"kind": "start", "utc": utc(), "host": "LAB_MGMT_IP", "user": args.user,
           "lead": args.lead, "burst": args.burst, "tail": args.tail})
    busy = Busy()
    worker: Optional[threading.Thread] = None
    last_canary = float("-inf")
    next_at = start
    code = 0
    while time.monotonic() < end:
        now = time.monotonic()
        if worker is None and now >= burst_at:
            worker = threading.Thread(target=burst, args=(burst_end,), daemon=True)
            worker.start()
        record: Dict[str, Any] = {"kind": "sample", "utc": utc(), "t": round(now - start, 3),
                                  "burst": burst_at <= now < burst_end}
        t = time.monotonic()
        record["xml"] = xml_fields(dev.rpc.get_route_engine_information())
        record["xml_s"] = round(time.monotonic() - t, 4)
        t = time.monotonic()
        reply = dev.rpc.cli("show chassis routing-engine", format="text")
        record["cli"] = parse_chassis("".join(reply.itertext()) if reply is not None else "")
        record["cli_s"] = round(time.monotonic() - t, 4)
        t = time.monotonic()
        shell = dev.rpc.request_shell_execute(command="sysctl -n kern.cp_time")
        record["cp_time"] = parse_cp_time("".join(shell.itertext()) if shell is not None else "")
        record["cp_time_s"] = round(time.monotonic() - t, 4)
        write(record)
        reason = busy.check(record["xml"]["cpu-idle"], now)
        if now - last_canary >= CANARY_EVERY_S:
            last_canary = now
            for command in ("show version", "show route summary"):
                timing = timed_cli(ssh, command)
                write({"kind": "canary", "utc": utc(), **timing})
                if timing["exit"] != 0 or timing["seconds"] > CLI_ABORT_S:
                    reason = reason or f"CLI {command!r}: exit {timing['exit']}, {timing['seconds']} s"
        if reason:
            write({"kind": "abort", "utc": utc(), "reason": reason})
            print(f"ABORT: {reason}", file=sys.stderr)
            code = 3
            break
        next_at += 1.0
        time.sleep(max(0.0, next_at - time.monotonic()))
    stop.set()
    if worker is not None:
        worker.join(timeout=120)
    if code == 0:
        write({"kind": "end", "utc": utc()})
    out.close()
    dev.close()
    puller.close()
    print("done" if code == 0 else "aborted")
    return code


if __name__ == "__main__":
    sys.exit(main())
