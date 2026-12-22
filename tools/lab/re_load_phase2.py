"""Lab-only run for Q-LOAD-04 phase 2 on the lab SRX4100 (docs/test-plans/srx4100-re-load.md): the session-table sweep.

Runs on the desk host, never on the device, and is not part of the bundle. For each table size it:

1. sets the load rig's UDP generator on load host A to the size over SSH (``srxload set N``, the
   rig's own controller, kept on that host; its first 100 flows go to port 9001, so a ``dport``
   filter matches exactly 100) and waits until the device's own count of sessions to the sink
   reaches the size;
2. runs three J-Wicket steps through its HTTPS API, each as signed-in operators polling Sessions
   with one request in flight at the server's suggested pace. A 429 retains the last pace and
   respects Retry-After. The driver records list attempts only, without browser gauge refreshes:
   one operator unfiltered; one operator filtered to destination port 9001 (a fixed 100
   matches); then four operators at once, unfiltered;
3. at 10k and 20k only, and only with ``--direct-pulls``, makes up to three direct list pulls as the
   collector account, at least 60 s apart (J-Wicket itself refuses lists above 500);
4. holds the rest of the size's ``--hold``.

Throughout, a collector thread reads ``get-route-engine-information`` and
``get-performance-summary-information`` every 5 s and the process list every 30 s; every 60 s the
canary times ``show version`` and ``show route summary`` and checks the Security Director Cloud
``outbound-ssh`` connection and the system alarm count. It stops everything at once, exit 3, on
the abort criteria it can see (plan section 5): short-window idle 0, or at or below 10 for more
than 60 s; a CLI command slower than 5 s or failing; SPU CPU more than 20 points over its first
reading; ``outbound-ssh`` gone; a new system alarm. The ping canary runs beside it.

With ``--emulate`` each operator uses NETCONF directly with a fixed five-second wait. This
models the counted summary, optional gauge and guarded list at ``MAX_UNFILTERED`` (500)
without the daemon's pressure policy, pacing or HTTP delivery. Run it with ``PYTHONPATH=src``.

In both modes ``delay_s`` is the requested delay after a response, before the step deadline
or an abort can shorten it. A server suggestion, a requested delay and an observed interval
between completions are separate measurements.

``thread_cpu_ms`` and ``encode_thread_cpu_ms`` are CPU of J-Wicket's request thread alone.
``unattributed_ms`` is each stage's elapsed time beyond that: waiting, the NETCONF transport threads
and every other process, which these records cannot tell apart. A stage without a CPU reading is in
neither. Reconcile with process counters as docs/test-plans/session-thread-cpu.md says.

Operator passwords are asked once on the terminal (``getpass``) and kept in memory only. The
device's certificate is pinned by its SHA-256. It sends no configuration RPC.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import http.client
import http.cookiejar
import json
import math
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

RE_FIELDS = (
    *(f"cpu-{s}{w}" for w in ("", "1") for s in ("user", "system", "interrupt", "idle")),
    "load-average-one",
    "memory-system-total-util",
)
SPU_FIELDS = ("spu-cpu-utilization", "spu-memory-utilization", "spu-current-flow-session")
SAMPLE_EVERY_S = 5.0
PROCESS_EVERY_S = 30.0
CANARY_EVERY_S = 60.0
CLI_ABORT_S = 5.0
IDLE_FLOOR = 10
BUSY_ABORT_S = 60.0
SPU_MARGIN = 20.0
PULL_GAP_S = 60.0
MAX_PULLS = 3
DEFAULT_WAIT_S = 15.0  # Sessions Auto fallback before a list supplies its own pace
BIG = (10000, 20000)
PROCESSES = ("mgd", "jwicket", "python", "sshd")


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def fields(element: Any, names: Sequence[str]) -> Dict[str, Optional[float]]:
    found: Dict[str, Optional[float]] = {}
    for name in names:
        node = element.find(f".//{name}")
        text = (node.text or "").strip() if node is not None else ""
        try:
            found[name] = float(text)
        except ValueError:
            found[name] = None
    return found


def valid_sessions(text: str) -> Optional[int]:
    """``Valid sessions: N`` from ``show security flow session ... summary`` text."""
    found = re.search(r"Valid sessions:\s*(\d+)", text)
    return int(found.group(1)) if found else None


def alarm_count(text: str) -> Optional[int]:
    if "No alarms currently active" in text:
        return 0
    found = re.search(r"(\d+) alarms? currently active", text)
    return int(found.group(1)) if found else None


def operator_names(spec: str) -> List[str]:
    names = [n.strip() for n in spec.split(",") if n.strip()]
    if len(names) != 4:
        raise ValueError("--operators names exactly four sign-ins (a name may repeat, at most twice)")
    if any(names.count(n) > 2 for n in names):
        raise ValueError("J-Wicket keeps at most two sessions per user; name each user at most twice")
    return names


class Busy:
    def __init__(self) -> None:
        self.since: Optional[float] = None

    def check(self, idle: Optional[float], now: float) -> Optional[str]:
        if idle is None:
            return None
        if idle <= 0:
            return "short-window routing-engine idle 0"
        if idle <= IDLE_FLOOR:
            self.since = now if self.since is None else self.since
            if now - self.since > BUSY_ABORT_S:
                return f"short-window idle at or below {IDLE_FLOOR} for more than {BUSY_ABORT_S:.0f} s"
        else:
            self.since = None
        return None


class Log:
    def __init__(self, path: Path) -> None:
        self._lock = threading.Lock()
        self._out = path.open("a", encoding="utf-8")

    def write(self, record: Dict[str, Any]) -> None:
        with self._lock:
            self._out.write(json.dumps({"utc": utc(), **record}, sort_keys=True) + "\n")
            self._out.flush()

    def close(self) -> None:
        self._out.close()


# --- J-Wicket operators ---------------------------------------------------------------------------


class PinnedContext:
    """TLS that trusts exactly one certificate, by SHA-256 of its DER form."""

    def __init__(self, fingerprint: str) -> None:
        self.fingerprint = fingerprint.replace(":", "").lower()
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.check_hostname = False
        self.context.verify_mode = ssl.CERT_NONE  # replaced by the pin, checked on every connection

    def check(self, sock: ssl.SSLSocket) -> None:
        der = sock.getpeercert(binary_form=True) or b""
        if hashlib.sha256(der).hexdigest() != self.fingerprint:
            raise ssl.SSLError("certificate does not match the pinned SHA-256")


class PinnedConnection(http.client.HTTPSConnection):
    """Checks the pin right after the handshake, before any request (or password) is sent."""

    pin: Optional[PinnedContext] = None

    def connect(self) -> None:
        super().connect()
        if self.pin is None or not isinstance(self.sock, ssl.SSLSocket):
            raise ssl.SSLError("no pinned TLS socket")
        self.pin.check(self.sock)


class PinnedHandler(urllib.request.HTTPSHandler):
    def __init__(self, pin: PinnedContext) -> None:
        super().__init__(context=pin.context)
        self.pin = pin

    def https_open(self, req: Any) -> Any:
        pin = self.pin

        class Bound(PinnedConnection):
            pass

        Bound.pin = pin
        return self.do_open(Bound, req, context=pin.context)


class Operator:
    def __init__(self, base: str, user: str, password: str, pin: PinnedContext) -> None:
        self.base, self.user, self._password = base, user, password
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(PinnedHandler(pin), urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = ""

    def _call(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310 - https, pinned
        req.add_header("Origin", self.base)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.csrf:
            req.add_header("X-CSRF-Token", self.csrf)
        timing = ""
        started = time.monotonic()
        try:
            with self.opener.open(req, timeout=60) as resp:
                raw = resp.read()
                status, retry = resp.status, resp.headers.get("Retry-After")
                timing = resp.headers.get("Server-Timing", "")
        except urllib.error.HTTPError as err:
            raw, status, retry = err.read(), err.code, err.headers.get("Retry-After")
        seconds = time.monotonic() - started
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            payload = {}
        return {"status": status, "seconds": round(seconds, 3), "bytes": len(raw), "retry_after": retry,
                "payload": payload, "encode_ms": _encode_ms(timing),
                "encode_thread_cpu_ms": _encode_ms(timing, cpu=True)}

    def sign_in(self) -> Dict[str, Any]:
        got = self._call("POST", "/api/login", {"username": self.user, "password": self._password})
        session = self._call("GET", "/api/session")
        self.csrf = str(session["payload"].get("csrf") or "")
        return {"login": got["status"], "session": session["status"]}

    def sign_out(self) -> int:
        return int(self._call("POST", "/api/logout", {})["status"])

    def sessions(self, query: str) -> Dict[str, Any]:
        return self._call("GET", "/api/sessions" + query)


def _encode_ms(header: str, *, cpu: bool = False) -> Optional[float]:
    """Only the server's own encoding duration. Never log a raw header."""
    metric = "encode-thread-cpu" if cpu else "encode"
    match = re.search(r"(?:^|,)\s*" + metric + r";dur=([0-9]+(?:\.[0-9]+)?)\s*(?:,|$)", header)
    if match:
        duration = float(match.group(1))
        if math.isfinite(duration):
            return duration
    return None


def _stages(meta: Dict[str, Any], key: str = "timing_ms") -> Dict[str, float]:
    """Keep only measured durations. A missing stage differs from zero elapsed."""
    source = meta.get(key)
    stages: Dict[str, float] = {}
    if isinstance(source, dict):
        for name in ("summary_rpc", "gauge_rpc", "list_wait", "list_rpc", "normalize", "read_total"):
            value = source.get(name)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < math.inf:
                stages[name] = value
    return stages


def _unattributed(wall: Dict[str, float], cpu: Dict[str, float]) -> Dict[str, float]:
    """Elapsed time not charged to the request thread, only for stages with both readings."""
    return {stage: round(max(0.0, wall[stage] - cpu[stage]), 3) for stage in wall if stage in cpu}


def _rpc_attempts(meta: Dict[str, Any]) -> Dict[str, int]:
    """Accept just the three original-read counts. Missing or invalid counts are unknown."""
    counts = meta.get("rpc_attempts")
    if not isinstance(counts, dict):
        return {}
    attempts: Dict[str, int] = {}
    for name in ("summary", "gauge", "list"):
        n = counts.get(name)
        if not isinstance(n, int) or isinstance(n, bool) or n not in (0, 1):
            return {}
        attempts[name] = n
    return attempts


def _mapping(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _count(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**53 else None


def _duration(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 2**53:
        return float(value)
    return None


def _known(value: Any, *choices: str) -> Optional[str]:
    return value if isinstance(value, str) and value in choices else None


def summarize(reply: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only known codes, counts and timings. The summary is the table-wide gauge, which
    can be cached on filtered reads. The matching count and the refusal cap describe the guard."""
    payload = _mapping(reply["payload"])
    meta = _mapping(payload.get("meta"))
    table = _mapping(payload.get("sessions"))
    summary = _mapping(payload.get("summary"))
    attempts = _rpc_attempts(meta)
    wall, thread_cpu = _stages(meta), _stages(meta, "thread_cpu_ms")
    new_calls = 0 if meta.get("reused") is True else sum(attempts.values())
    sample = meta.get("sample_id")
    rows = table.get("rows")
    cached = summary.get("cached")
    retry = reply.get("retry_after")
    if isinstance(retry, str) and re.fullmatch(r"[0-9]{1,10}", retry.strip()):
        retry = int(retry)
    statuses = ("ok", "denied", "unsupported", "failed")
    return {
        "sample_id": sample if isinstance(sample, str) and re.fullmatch("[0-9a-f]{32}", sample) else None,
        "rpc_attempts": attempts, "new_rpc_attempts": new_calls if attempts else None,
        "thread_cpu_ms": thread_cpu, "unattributed_ms": _unattributed(wall, thread_cpu),
        "encode_thread_cpu_ms": _duration(reply.get("encode_thread_cpu_ms")),
        "timing_ms": wall, "encode_ms": _duration(reply.get("encode_ms")),
        "joined": meta.get("joined") is True,
        "status": _count(reply["status"]), "seconds": _duration(reply["seconds"]), "bytes": _count(reply["bytes"]),
        "retry_after": _count(retry) or _count(payload.get("retry_after_s")),
        "reason": _known(payload.get("reason"), "busy", "pressure", "rate", "csrf", "fetch-site", "session-lost",
                         "idle", "absolute", "shutdown", "replaced", "signed-out", "unknown", "none"),
        "table_reason": _known(table.get("reason"), "over-limit", "summary-failed", "no-count", "no-count-over-limit"),
        "table_status": _known(table.get("status"), *statuses, "refused", "count-unknown",
                               "filter-rejected", "not-requested"),
        "rows": len(rows) if isinstance(rows, list) else 0,
        "matching": _count(payload.get("matching")),
        "max_listed": _count(table.get("max_listed", meta.get("max_listed"))),
        "summary_status": _known(summary.get("status"), *statuses),
        "summary_cached": cached if isinstance(cached, bool) else None,
        "active": _count(summary.get("active")), "valid": _count(summary.get("valid")),
        "invalidated": _count(summary.get("invalidated")), "summary_max": _count(summary.get("max")),
        "reused": meta.get("reused") is True, "read_s": _duration(meta.get("read_s")),
        "min_interval_s": _duration(meta.get("min_interval_s")),
        "suggested_interval_s": _duration(meta.get("suggested_interval_s")),
    }


def poll(op: Operator, tag: str, query: str, until: float, log: Log, stop: threading.Event) -> None:
    pace = DEFAULT_WAIT_S
    while time.monotonic() < until and not stop.is_set():
        brief = summarize(op.sessions(query))
        failed = brief["table_status"] in (None, "failed") or brief["table_reason"] == "summary-failed"
        # A failed panel can carry a new pace. Without metadata preserve the previous pace.
        if brief["status"] == 200 and (not failed or brief["suggested_interval_s"] or brief["min_interval_s"]):
            pace = max(brief["min_interval_s"] or 1.5, brief["suggested_interval_s"] or DEFAULT_WAIT_S)
        # A 429 has no list metadata. Keep the last list's pace and apply this retry's floor only once.
        wait = max(pace, brief["retry_after"] or 0)
        if brief["status"] != 429 and failed:
            wait = max(wait, DEFAULT_WAIT_S)
        if brief["table_reason"] == "no-count-over-limit":
            wait = max(wait, 30.0)  # The table-wide gauge that bounds this read is cached for 30 s.
        log.write({"kind": "read", "step": tag, "user": op.user, "delay_s": wait, **brief})
        stop.wait(max(0.0, min(wait, until - time.monotonic())))


class Emulated:
    """One operator's Sessions reads, as J-Wicket sends them, on its own NETCONF session."""

    GAUGE_TTL_S = 30.0

    def __init__(self, dev: Any, user: str) -> None:
        from jwicket.junos import sessions as sessmod  # J-Wicket's own parser and limit (PYTHONPATH=src)

        self.dev, self.user, self.sess = dev, user, sessmod
        self.gauge_at = float("-inf")

    def read(self, filters: Dict[str, str]) -> Dict[str, Any]:
        kwargs = {k.replace("-", "_"): v for k, v in filters.items()}
        out: Dict[str, Any] = {"status": "ok"}
        started = time.monotonic()
        t = time.monotonic()
        counted = self.sess.parse_summary(self.dev.rpc.get_flow_session_information(summary=True, **kwargs))
        out["summary_s"] = round(time.monotonic() - t, 3)
        if filters and time.monotonic() - self.gauge_at >= self.GAUGE_TTL_S:
            t = time.monotonic()
            self.dev.rpc.get_flow_session_information(summary=True)
            out["gauge_s"] = round(time.monotonic() - t, 3)
            self.gauge_at = time.monotonic()
        matching = counted.get("matching")
        if matching is None and not filters:
            matching = counted.get("active")
        out["matching"] = matching
        if matching is None or matching > self.sess.MAX_UNFILTERED:
            out["listed"] = False
        else:
            t = time.monotonic()
            reply = self.dev.rpc.get_flow_session_information(**kwargs)
            out["list_s"] = round(time.monotonic() - t, 3)
            out["rows"] = len(reply.findall(".//flow-session"))
            out["listed"] = True
        out["seconds"] = round(time.monotonic() - started, 3)
        return out


def poll_emulated(op: Emulated, tag: str, filters: Dict[str, str], until: float, log: Log,
                  stop: threading.Event, every: float = 5.0) -> None:
    while time.monotonic() < until and not stop.is_set():
        try:
            brief = op.read(filters)
        except Exception as exc:  # noqa: BLE001 - recorded; the browser would show the error and poll on
            brief = {"status": "error", "error": str(exc)[:200]}
        log.write({"kind": "read", "step": tag, "user": op.user, "emulated": True, "delay_s": every, **brief})
        stop.wait(max(0.0, min(every, until - time.monotonic())))


# --- the run --------------------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--host", required=True)
    ap.add_argument("--user", required=True, help="the collector's Junos account (key login)")
    ap.add_argument("--key", required=True)
    ap.add_argument("--jwicket", help="J-Wicket's base URL, https://<address>:<port>")
    ap.add_argument("--cert-sha256")
    ap.add_argument("--emulate", action="store_true", help="send J-Wicket's reads over NETCONF; no sign-in")
    ap.add_argument("--operators", default="jw-ro,jw-su,jw-ro,jw-su")
    ap.add_argument("--loadhost", required=True, help="ssh destination of load host A")
    ap.add_argument("--loadhost-key", required=True)
    ap.add_argument("--srxload", default="~/srxload/srxload", help="the rig's controller on load host A")
    ap.add_argument("--sink", default="198.51.100.200")
    ap.add_argument("--sizes", default="0,1000,2000,5000,6000,10000,20000")
    ap.add_argument("--hold", type=float, default=600.0)
    ap.add_argument("--step", type=float, default=150.0)
    ap.add_argument("--settle", type=float, default=60.0)
    ap.add_argument("--direct-pulls", action="store_true", help="allow the direct list pulls at 10k and 20k")
    ap.add_argument("--no-four", action="store_true", help="skip the four-operator step")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    names = operator_names(args.operators)
    sizes = [int(s) for s in args.sizes.split(",")]
    if not args.emulate and not (args.jwicket and args.cert_sha256):
        ap.error("--jwicket and --cert-sha256 are needed unless --emulate")

    passwords = {} if args.emulate else {
        n: getpass.getpass(f"J-Wicket password for {n}: ") for n in dict.fromkeys(names)}
    from jnpr.junos import Device  # PyEZ, the installer's pinned version

    def device() -> Any:
        dev = Device(host=args.host, user=args.user, ssh_private_key_file=args.key, port=830, gather_facts=False)
        dev.open()
        dev.timeout = 120
        return dev

    args.out.mkdir(parents=True, exist_ok=True)
    log = Log(args.out / "samples.jsonl")
    pin = PinnedContext(args.cert_sha256 or "00" * 32)
    cli = ["ssh", "-i", args.key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", f"{args.user}@{args.host}"]
    load = ["ssh", "-i", args.loadhost_key, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", args.loadhost]
    sampler, puller = device(), device()
    stop = threading.Event()
    abort: Dict[str, str] = {}
    lock = threading.Lock()

    def trip(reason: str) -> None:
        with lock:
            if "reason" not in abort:
                abort["reason"] = reason
                log.write({"kind": "abort", "reason": reason})
                print(f"ABORT: {reason}", file=sys.stderr, flush=True)
        stop.set()

    def timed(command: List[str]) -> Dict[str, Any]:
        started = time.monotonic()
        try:
            done = subprocess.run(command, capture_output=True, timeout=30, check=False)  # noqa: S603
            code: Optional[int] = done.returncode
            text = done.stdout.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            code, text = None, ""
        return {"exit": code, "seconds": round(time.monotonic() - started, 3), "text": text}

    def generator(flows: int) -> Dict[str, Any]:
        """Set the rig's generator to ``flows`` (0 stops it)."""
        result = timed([*load, f"{args.srxload} set {int(flows)}"])
        log.write({"kind": "generator", "flows": flows, "exit": result["exit"], "seconds": result["seconds"]})
        return result

    def count() -> Optional[int]:
        reply = sampler.rpc.cli(f"show security flow session destination-prefix {args.sink} summary", format="text")
        return valid_sessions("".join(reply.itertext()) if reply is not None else "")

    def collect() -> None:
        busy = Busy()
        spu_base: Optional[float] = None
        alarms_base: Optional[int] = None
        last_proc = last_canary = float("-inf")
        while not stop.is_set():
            now = time.monotonic()
            try:
                re_x = fields(sampler.rpc.get_route_engine_information(), RE_FIELDS)
                spu = fields(sampler.rpc.get_performance_summary_information(), SPU_FIELDS)
            except Exception as exc:  # noqa: BLE001 - any failure to read is an abort, recorded
                trip(f"collector read failed: {exc}")
                return
            log.write({"kind": "sample", "re": re_x, "spu": spu})
            reason = busy.check(re_x["cpu-idle"], now)
            cpu = spu["spu-cpu-utilization"]
            if cpu is not None:
                spu_base = cpu if spu_base is None else spu_base
                if cpu > spu_base + SPU_MARGIN:
                    reason = reason or f"SPU CPU {cpu} over its first reading {spu_base} by more than {SPU_MARGIN}"
            if now - last_proc >= PROCESS_EVERY_S:
                last_proc = now
                text = "".join(sampler.rpc.cli("show system processes extensive", format="text").itertext())
                picked = [ln.rstrip() for ln in text.splitlines() if any(f" {p}" in ln for p in PROCESSES)]
                log.write({"kind": "processes", "picked": picked[:40]})
            if now - last_canary >= CANARY_EVERY_S:
                last_canary = now
                for command in ("show version", "show route summary"):
                    got = timed([*cli, command])
                    log.write({"kind": "canary", "command": command, "exit": got["exit"], "seconds": got["seconds"]})
                    if got["exit"] != 0 or got["seconds"] > CLI_ABORT_S:
                        reason = reason or f"CLI {command!r}: exit {got['exit']}, {got['seconds']} s"
                conns = timed([*cli, "show system connections | match 7804 | count"])
                alarms = timed([*cli, "show system alarms"])
                established = re.search(r"Count: (\d+)", conns["text"])
                n_alarms = alarm_count(alarms["text"])
                log.write({"kind": "watch", "outbound_ssh": established.group(1) if established else None,
                           "alarms": n_alarms})
                if established is not None and established.group(1) == "0":
                    reason = reason or "Security Director Cloud outbound-ssh connection gone"
                if n_alarms is not None:
                    alarms_base = n_alarms if alarms_base is None else alarms_base
                    if n_alarms > alarms_base:
                        reason = reason or f"system alarms rose from {alarms_base} to {n_alarms}"
            if reason:
                trip(reason)
                return
            stop.wait(max(0.0, SAMPLE_EVERY_S - (time.monotonic() - now)))

    def wait(seconds: float) -> None:
        stop.wait(max(0.0, seconds))

    def operators_step(tag: str, query: str, users: List[str]) -> None:
        until_holder: List[float] = []
        threads: List[threading.Thread] = []
        if args.emulate:
            filters = {"destination-port": query.split("=", 1)[1]} if query else {}
            devs = [device() for _ in users]
            log.write({"kind": "sign-in", "step": tag, "emulated": True, "sessions": len(devs)})
            until_holder.append(time.monotonic() + args.step)
            ems = [Emulated(d, f"emulated-{i + 1}") for i, d in enumerate(devs)]
            threads = [threading.Thread(target=poll_emulated, args=(e, tag, filters, until_holder[0], log, stop),
                                        daemon=True) for e in ems]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            for d in devs:
                d.close()
            log.write({"kind": "sign-out", "step": tag, "emulated": True})
            return
        ops = [Operator(args.jwicket, u, passwords[u], pin) for u in users]
        for op in ops:
            log.write({"kind": "sign-in", "step": tag, "user": op.user, **op.sign_in()})
        until = time.monotonic() + args.step
        threads = [threading.Thread(target=poll, args=(op, tag, query, until, log, stop), daemon=True) for op in ops]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        for op in ops:
            log.write({"kind": "sign-out", "step": tag, "user": op.user, "status": op.sign_out()})

    log.write({"kind": "start", "host": "LAB_MGMT_IP", "user": args.user, "sizes": sizes, "hold": args.hold,
               "step": args.step, "operators": names, "direct_pulls": args.direct_pulls,
               "emulate": args.emulate, "no_four": args.no_four})
    watcher = threading.Thread(target=collect, name="collector", daemon=True)
    watcher.start()
    try:
        for size in sizes:
            if stop.is_set():
                break
            began = time.monotonic()
            log.write({"kind": "size", "size": size})
            started = generator(size)
            if started["exit"] != 0:
                trip(f"generator for {size} flows did not start (exit {started['exit']})")
                break
            deadline = time.monotonic() + size / 200.0 + 120.0
            n = count()
            while not stop.is_set() and (n or 0) < size * 0.98 and time.monotonic() < deadline:
                wait(10)
                n = count()
            log.write({"kind": "count", "size": size, "valid": n})
            if (n or 0) < size * 0.98:
                trip(f"only {n} sessions for a size of {size}")
                break
            wait(args.settle)
            if stop.is_set():
                break
            operators_step(f"{size}:one", "", names[:1])
            operators_step(f"{size}:filtered", "?dport=9001", names[:1])
            if not args.no_four:
                operators_step(f"{size}:four", "", names)
            log.write({"kind": "count", "size": size, "valid": count()})
            if args.direct_pulls and size in BIG:
                for k in range(MAX_PULLS):
                    if stop.is_set():
                        break
                    t = time.monotonic()
                    try:
                        reply = puller.rpc.get_flow_session_information()
                        rows = len(reply.findall(".//flow-session"))
                        log.write({"kind": "pull", "size": size, "n": k + 1, "rows": rows,
                                   "seconds": round(time.monotonic() - t, 3)})
                    except Exception as exc:  # noqa: BLE001 - recorded, and the pulls stop
                        log.write({"kind": "pull", "size": size, "n": k + 1, "error": str(exc)[:200],
                                   "seconds": round(time.monotonic() - t, 3)})
                        break
                    wait(PULL_GAP_S)
            wait(args.hold - (time.monotonic() - began))
    finally:
        stop.set()
        generator(0)
        watcher.join(timeout=60)
        log.write({"kind": "end", "aborted": abort.get("reason")})
        log.close()
        sampler.close()
        puller.close()
    print("aborted" if abort else "done")
    return 3 if abort else 0


if __name__ == "__main__":
    sys.exit(main())
