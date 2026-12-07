"""Lab only: the sign-in matrix (Q-AUTH-01) against a running J-Wicket, one Junos account per role.

For each account in turn, in its own fresh "browser" (cookie jar):

1. ``GET /api/session`` before sign-in (which credential the form asks for);
2. ``POST /api/login``, then ``GET /api/session``;
3. every read the UI makes: the inventory, health, the sessions summary and a filtered list, the log
   sources and the ``messages`` log;
4. ``POST /api/logout`` with the CSRF token, then ``GET /api/session``, then one read with the cookie
   from before the sign-out, which must be refused (401).

Each answer is kept as its HTTP status and the status of each panel in it (ok, denied, unsupported,
error), never its data: no policy, address, session row or log line, and never the account name,
password, cookie or CSRF token. Accounts are recorded by role (``ro``, ``rw``, ``root``).

Passwords come from an env file the operator keeps (``KEY=VALUE`` lines: ``JWICKET_<ROLE>_USERNAME``
and ``JWICKET_<ROLE>_PASSWORD``, roles in upper case) or, without ``--env-file``, from a ``getpass``
prompt. They stay in memory and are sent only to J-Wicket, after its certificate matched the pinned
SHA-256. Nothing here changes the device: J-Wicket is read-only, and each sign-in opens the
account's own NETCONF session to the device's loopback, which sign-out closes.

Run it on a host on the management network, where the env file is::

    python3 signin_matrix.py --base https://<management address>:9443 --pin <SHA-256 fingerprint> \\
        --env-file ~/jwicket-env --out signin-matrix.jsonl

Exit 0 when every account signed in, signed out, and its old cookie was refused afterwards; denied
reads are results, not failures. Exit 1 otherwise, 2 on a usage error. Python 3.7 or later, standard
library only.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import http.client
import http.cookiejar
import json
import ssl
import stat
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROLES = ("ro", "rw", "root")
READS: Tuple[Tuple[str, str], ...] = (
    ("inventory", "/api/inventory?scope=root"),
    ("health", "/api/health"),
    ("sessions-summary", "/api/sessions?rows=none"),
    ("sessions-list", "/api/sessions?proto=tcp&dport=22&limit=20"),
    ("log-sources", "/api/logs/sources"),
    ("log-messages", "/api/logs?source=file:messages&lines=20"),
)
PAUSE_S = 3.0  # between reads: J-Wicket throttles a session's repeated reads
MAX_WAIT_S = 30.0  # the longest Retry-After honoured, once per read
TEXT_LIMIT = 200
PANEL_DEPTH = 3


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- pinned TLS (as tools/lab/re_load_phase2.py) ---------------------------------------------------


class PinnedContext:
    """TLS that trusts exactly one certificate, by SHA-256 of its DER form."""

    def __init__(self, fingerprint: str) -> None:
        self.fingerprint = fingerprint.replace(":", "").strip().lower()
        if len(self.fingerprint) != 64 or any(c not in "0123456789abcdef" for c in self.fingerprint):
            raise ValueError("the pin must be a SHA-256 fingerprint: 64 hex digits, colons allowed")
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


# --- one browser --------------------------------------------------------------------------------------


class Reply:
    def __init__(self, status: int, payload: Any, retry_after: Optional[str]) -> None:
        self.status = status
        self.payload = payload
        self.retry_after = retry_after


class Browser:
    """One account's browser: its own cookie jar, the CSRF token, the pinned TLS."""

    def __init__(self, base: str, pin: PinnedContext, timeout: float = 60.0) -> None:
        if not base.startswith("https://"):
            raise ValueError("--base must be https://<address>:<port>")
        self.base = base.rstrip("/")
        self.pin = pin
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(PinnedHandler(pin), urllib.request.HTTPCookieProcessor(self.jar))
        self.bare = urllib.request.build_opener(PinnedHandler(pin))  # no jar: for the stale-cookie check
        self.csrf = ""

    def cookie_header(self) -> str:
        return "; ".join(f"{c.name}={c.value}" for c in self.jar)

    def call(
        self, method: str, path: str, body: Optional[Dict[str, Any]] = None, cookie: Optional[str] = None
    ) -> Reply:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310 - https, pinned
        req.add_header("Origin", self.base)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.csrf:
            req.add_header("X-CSRF-Token", self.csrf)
        opener = self.opener
        if cookie is not None:
            req.add_header("Cookie", cookie)
            opener = self.bare
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                raw, status, retry = resp.read(), int(resp.status), resp.headers.get("Retry-After")
        except urllib.error.HTTPError as err:
            raw, status, retry = err.read(), int(err.code), err.headers.get("Retry-After")
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            payload = {}
        return Reply(status, payload, retry)


# --- what the record keeps -------------------------------------------------------------------------


def scrub(text: Any, hidden: Sequence[str]) -> str:
    """Text from J-Wicket with the account name (and, defensively, every secret) replaced."""
    out = str(text)
    for value in hidden:
        if value:
            out = out.replace(value, "<account>")
    return out[:TEXT_LIMIT]


def panel_statuses(payload: Any, prefix: str = "", depth: int = 0) -> Dict[str, str]:
    """Every ``status`` string in the answer by its path, lists counted by status; ``meta`` skipped."""
    out: Dict[str, str] = {}
    if depth > PANEL_DEPTH:
        return out
    if isinstance(payload, dict):
        status = payload.get("status")
        if prefix and isinstance(status, str):
            out[prefix] = status
        for key, value in payload.items():
            if key == "meta":
                continue
            out.update(panel_statuses(value, f"{prefix}.{key}" if prefix else str(key), depth + 1))
    elif isinstance(payload, list) and prefix:
        counts = Counter(
            str(item["status"]) for item in payload if isinstance(item, dict) and isinstance(item.get("status"), str)
        )
        if counts:
            out[prefix + "[]"] = ",".join(f"{k}:{v}" for k, v in sorted(counts.items()))
    return out


def summary(reply: Reply, hidden: Sequence[str]) -> Dict[str, Any]:
    payload = reply.payload if isinstance(reply.payload, dict) else {}
    kept: Dict[str, Any] = {"http": reply.status}
    for key in ("authenticated", "credential", "reason"):
        if key in payload:
            kept[key] = payload[key] if isinstance(payload[key], (bool, int)) else scrub(payload[key], hidden)
    for key in ("error", "message"):
        if isinstance(payload.get(key), str):
            kept[key] = scrub(payload[key], hidden)
    panels = panel_statuses(payload)
    if panels:
        kept["panels"] = panels
    warnings = payload.get("warnings")
    if isinstance(warnings, list) and warnings:
        kept["warnings"] = [scrub(w, hidden) for w in warnings]
    return kept


# --- the matrix ------------------------------------------------------------------------------------


class Record:
    def __init__(self, path: Optional[Path]) -> None:
        self.rows: List[Dict[str, Any]] = []
        self._out = path.open("a", encoding="utf-8") if path is not None else None

    def add(self, row: Dict[str, Any]) -> None:
        self.rows.append(row)
        if self._out is not None:
            self._out.write(json.dumps(row, sort_keys=True) + "\n")
            self._out.flush()
        panels = row.get("panels") or {}
        short = " ".join(f"{k}={v}" for k, v in panels.items() if v != "ok")
        extra = row.get("error") or row.get("reason") or ""
        print(f"{row['role']:5} {row['step']:17} {row['http']}  {short or 'all ok' if panels else ''} {extra}".rstrip())

    def close(self) -> None:
        if self._out is not None:
            self._out.close()


def account_run(
    browser: Browser,
    role: str,
    user: str,
    password: str,
    record: Record,
    *,
    pause: float = PAUSE_S,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """One account's steps; True when it signed in, signed out and its old cookie was refused."""

    def step(
        name: str, method: str, path: str, body: Optional[Dict[str, Any]] = None, cookie: Optional[str] = None
    ) -> Reply:
        reply = browser.call(method, path, body, cookie)
        retried = 0
        if reply.status == 429 and reply.retry_after and reply.retry_after.isdigit():
            wait = float(reply.retry_after)
            if wait <= MAX_WAIT_S:
                sleep(wait)
                reply, retried = browser.call(method, path, body, cookie), 1
        hidden = (user, password, browser.csrf, browser.cookie_header())
        row = {"time": utc(), "role": role, "step": name, "method": method, "path": path, **summary(reply, hidden)}
        if retried:
            row["retried_after_429"] = True
        record.add(row)
        return reply

    step("session-before", "GET", "/api/session")
    login = step("login", "POST", "/api/login", {"username": user, "password": password})
    if login.status != 200:
        return False
    session = step("session-after-login", "GET", "/api/session")
    browser.csrf = str((session.payload or {}).get("csrf") or "") if isinstance(session.payload, dict) else ""
    for name, path in READS:
        sleep(pause)
        step(name, "GET", path)
    old_cookie = browser.cookie_header()
    logout = step("logout", "POST", "/api/logout", {})
    browser.csrf = ""
    after = step("session-after-logout", "GET", "/api/session")
    stale = step("old-cookie-read", "GET", READS[0][1], cookie=old_cookie)
    after_auth = isinstance(after.payload, dict) and after.payload.get("authenticated") is False
    return logout.status == 200 and after_auth and stale.status == 401


# --- credentials -----------------------------------------------------------------------------------


def read_env(path: Path) -> Dict[str, str]:
    """``KEY=VALUE`` lines (``export`` and matching quotes allowed; ``#`` comments and blanks skipped)."""
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def accounts_from_env(values: Dict[str, str], roles: Sequence[str]) -> List[Tuple[str, str, str]]:
    out: List[Tuple[str, str, str]] = []
    for role in roles:
        user = values.get(f"JWICKET_{role.upper()}_USERNAME", "")
        password = values.get(f"JWICKET_{role.upper()}_PASSWORD", "")
        if not user or not password:
            raise ValueError(f"the env file has no JWICKET_{role.upper()}_USERNAME and _PASSWORD pair")
        out.append((role, user, password))
    return out


def resolve(args: argparse.Namespace, values: Dict[str, str]) -> Tuple[List[Tuple[str, str, str]], str]:
    """The accounts (role, name, password) and J-Wicket's base URL; ``values`` receives the env file."""
    roles = [r.strip().lower() for r in args.roles.split(",") if r.strip()]
    if args.env_file is not None:
        mode = args.env_file.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            print(f"warning: {args.env_file} is readable by others (mode {oct(mode & 0o777)}); use chmod 600")
        values.update(read_env(args.env_file))
        accounts = accounts_from_env(values, roles)
    else:
        names = dict(item.split("=", 1) for item in args.user if "=" in item)
        if any(r not in names for r in roles):
            raise ValueError("give --user ROLE=NAME for every role, or --env-file")
        accounts = [(r, names[r], getpass.getpass(f"Password for the {r} account: ")) for r in roles]
    host = values.get("JWICKET_SRX_HOST", "")
    base = args.base or (f"https://{host}:{args.port}" if host else "")
    if not base:
        raise ValueError("give --base, or JWICKET_SRX_HOST in the env file")
    return accounts, base


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Lab only: J-Wicket sign-in matrix (Q-AUTH-01); reads only.")
    ap.add_argument("--base", default=None, help="https://<address>:<port>; default from JWICKET_SRX_HOST and --port")
    ap.add_argument("--port", type=int, default=9443, help="with JWICKET_SRX_HOST (default 9443)")
    ap.add_argument(
        "--pin", required=True, help="J-Wicket's certificate SHA-256 fingerprint, as the installer printed it"
    )
    ap.add_argument("--env-file", type=Path, default=None, help="KEY=VALUE file with the accounts; else prompts")
    ap.add_argument("--user", action="append", default=[], metavar="ROLE=NAME", help="without --env-file")
    ap.add_argument("--roles", default=",".join(ROLES), help="comma-separated, in order (default ro,rw,root)")
    ap.add_argument("--out", type=Path, default=Path("signin-matrix.jsonl"), help="JSON lines, appended")
    ap.add_argument("--pause", type=float, default=PAUSE_S, help="seconds between reads")
    args = ap.parse_args(argv)

    values: Dict[str, str] = {}
    try:
        accounts, base = resolve(args, values)
        pin = PinnedContext(args.pin)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    record = Record(args.out)
    passed = True
    try:
        for index, (role, user, password) in enumerate(accounts):
            if index:
                time.sleep(args.pause)
            try:
                ok = account_run(Browser(base, pin), role, user, password, record, pause=args.pause)
            except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
                ok = False
                record.add(
                    {"time": utc(), "role": role, "step": "stopped", "http": 0, "error": scrub(exc, (user, password))}
                )
            passed = passed and ok
            print(f"{role:5} {'PASS' if ok else 'FAIL'}: sign-in, sign-out and the old cookie's refusal")
    finally:
        record.close()
        values.clear()
        accounts = []
    print(f"Recorded in {args.out}. It holds no password, cookie, token or account name.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
