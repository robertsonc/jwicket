"""JSON API for the browser. Read-only: nothing here can change the device.

Endpoints (all JSON unless noted):

* ``GET  /api/session``    who is signed in, which credential the sign-in form needs, the CSRF token,
  the version and the build (the bundle's payload digest)
* ``POST /api/login``      same-origin only, throttled; opens the operator's own Junos session; the
  reply repeats the version and the build (``release_facts``)
* ``POST /api/logout``     same-origin and CSRF token; closes the device session
* ``GET  /api/inventory``  ``?scope=root|lsys:<name>|tenant:<name>``; the Spec 001 snapshot
* ``GET  /api/export``     ``?scope=...&format=json|csv``; the same snapshot as a download

Every ``/api/`` request that a browser marks as coming from another site, or from another origin of
this site such as another port of the same host (``Sec-Fetch-Site`` other than ``same-origin`` or
``none``), is answered 403 with ``reason: fetch-site`` before its session is looked up
(``fetch_site_refused``). Every route that needs a session also needs the session's CSRF token in
``X-CSRF-Token``, GETs included; without it the answer is 403 with ``reason: csrf``.

A GET carrying ``X-JWicket-Background: 1`` is a background poll: it is answered as usual but does not
refresh the session's idle clock (the header can only shorten a session). Nor does a request without
the session's CSRF token. A request whose session has ended is answered 401 with a ``reason`` (see
``signin_required``). A read that would collide with the same session's identical read moments
earlier gets that read's payload (``meta.reused``) instead of a 429 (``reuse_or_wait``); nothing is
shared across sessions.

A session answers only to the peer it signed in from: the TCP peer's IPv4 address or IPv6 /64
(``Request.client``), never a header. Its cookie presented from another peer is answered as a token
J-Wicket never issued, neither refreshes nor ends the session, and is audited as ``session_refused``
(``record_session_refused``; architecture section 15, gap 8). The one exception is a new sign-in in
that browser, from a new address, by the same Junos user: it ends the earlier session.
"""

from __future__ import annotations

import csv
import hmac
import io
import logging
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from jwicket import __version__, resources
from jwicket.auth.backends import AuthBackend, validate_secret, validate_username
from jwicket.auth.sessions import Ended, PendingRead, SessionLimit, SessionStore, WebSession
from jwicket.auth.throttle import LoginThrottle, name_key
from jwicket.junos import facts
from jwicket.junos.errors import (
    JunosError,
    LoginRejected,
    LoginUnavailable,
    RpcDenied,
    RpcUnsupported,
    SessionLost,
)
from jwicket.junos.inventory import (
    SCHEMA,
    build_inventory,
    configuration_root,
    root_confirmed,
    scope_summaries,
    unselectable_warnings,
)
from jwicket.junos.xmlutil import Element, local
from jwicket.junos.session import MNHA_FILTER, DeviceSession, open_config
from jwicket.logs import AuditTrail
from jwicket.pressure import Pressure
from jwicket.web.http import Request, Response, clear_cookie, session_cookie
from jwicket.web.server import Router

Json = Dict[str, Any]
LOG = logging.getLogger("jwicket.api")
_SCOPE = re.compile(r"^(root|lsys:[A-Za-z0-9._\-]{1,63}|tenant:[A-Za-z0-9._\-]{1,63})\Z")
_FILENAME_SAFE = re.compile(r"[^A-Za-z0-9._\-]+")
MIN_READ_INTERVAL_S = 2.0
# How long a request waits for its operator's device session while another read on it runs. Each
# waiting request holds a connection slot, so it waits briefly and is then answered 429.
SESSION_WAIT_S = 5.0
# How long one waiting tab of the same web session waits to join an identical running session list
# (Spec 004 section 5.5, open question 23 Option A, owner-decided 2026-12-24). Kept under the
# browser's 30 s request timeout; other endpoints and non-identical waits keep SESSION_WAIT_S.
SESSION_LIST_JOIN_WAIT_S = 25.0
# How long a session list waits for the daemon's one list slot (Spec 004 section 5.8.3, AC-004-32).
LIST_WAIT_S = 5.0
BUSY_RETRY_S = 2
# Keep the two-tab reuse path while bounding all concurrent read routes for one account.
MAX_ACCOUNT_READS = 2
# Device error text written to the diagnostic log is cut to this length (an ncclient RpcError string
# can carry the whole rpc-error XML).
MAX_ERROR_TEXT = 500
_SHA256 = re.compile(r"^[0-9a-f]{64}\Z")
BACKGROUND_HEADER = "X-JWicket-Background"
CSRF_HEADER = "X-CSRF-Token"
# Fetch Metadata: the browser says where a request came from, and a page cannot set or change the
# header. "same-site" includes another port of the same host name (J-Web on 443, say), which
# SameSite=Strict does not tell apart. A request without the header (curl, the installer, the lab
# tools, an older browser) is let through; the session and CSRF token checks still apply to it.
FETCH_SITE_HEADER = "Sec-Fetch-Site"
FETCH_SITE_ALLOWED = frozenset({"same-origin", "none"})
# Session ends recorded as their own audit event; the others already have one (session_replaced,
# logout, session_lost).
AUDITED_ENDS = ("idle", "absolute", "shutdown")


@dataclass
class App:
    backend: AuthBackend
    sessions: SessionStore
    throttle: LoginThrottle
    audit: AuditTrail
    session_idle_s: int
    fixture: bool = False
    wall_clock: Callable[[], float] = time.time
    mono_clock: Callable[[], float] = time.monotonic
    extra_warnings: List[str] = field(default_factory=list)
    max_account_reads: int = MAX_ACCOUNT_READS
    pressure: Optional[Pressure] = None
    _active_account_reads: Dict[str, int] = field(default_factory=dict, init=False, repr=False)
    _account_reads_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    # At most one session-list RPC in flight for the whole daemon, across accounts and views.
    _list_slot: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)


# --- helpers --------------------------------------------------------------------------------------


def is_background(req: Request) -> bool:
    """A GET the browser marked as a background poll. Any other value, and any other method, is
    foreground. The header only ever skips refreshing the idle clock of the sender's own session."""
    return req.method == "GET" and (req.headers.get(BACKGROUND_HEADER) or "").strip() == "1"


def _session(app: App, req: Request) -> Optional[WebSession]:
    """The request's live session, or None. Only a foreground request that carries the session's CSRF
    token refreshes its idle clock. The guard refuses a protected route without the token, so the
    requests this leaves out are ``GET /api/session`` and a refused sign-out: a page on another
    origin that the browser sends the cookie for cannot keep a session alive through them."""
    token = req.cookie()
    sess = app.sessions.get(token, client=req.client, touch=False)
    if sess is not None and not is_background(req) and _csrf_ok(sess, req):
        sess = app.sessions.get(token, client=req.client)  # the same session, its idle clock now refreshed
    if sess is not None and sess.reuse:
        with sess.reuse_lock:
            _prune(sess, app.mono_clock())  # B-8: any request of the session drops its expired reads
    return sess


def record_session_end(app: App, sess: WebSession, reason: str) -> None:
    """The store's ``on_end`` hook: audit the ends that have no audit event of their own."""
    if reason in AUDITED_ENDS:
        app.audit.record("session_ended", user=sess.user, source=sess.source, reason=reason)


def record_session_refused(app: App, client: str) -> None:
    """The store's ``on_other_address`` hook: a session's cookie presented from another peer than the
    one it signed in from (architecture section 15, gap 8). The presenter has no session, so this is
    aggregated like every refusal of such a client, and names no user."""
    app.audit.record_refusal("session_refused", source=client, reason="other-address")


def _ended_text(app: App, reason: str) -> str:
    if reason == "replaced":
        return "You were signed out: the same Junos user signed in again elsewhere."
    if reason == "idle":
        return f"Your session ended after {app.sessions.idle_s // 60} min without activity."
    if reason == "absolute":
        limit = app.sessions.absolute_s
        span = f"{limit // 3600} h" if limit % 3600 == 0 else f"{limit // 60} min"
        return f"Your session reached its {span} limit."
    if reason == "signed-out":
        return "You signed out in another tab or window."
    if reason == "session-lost":
        return "Your device session ended. Sign in again."
    return "Your J-Wicket session has ended."


def _ended_of(app: App, req: Request) -> Optional[Ended]:
    """The cookie's tombstone, or None, also when the request comes from another peer than the
    session signed in from: a replayer is not told why or when the operator's session ended."""
    return app.sessions.ended(req.cookie(), client=req.client)


def signin_required(app: App, req: Request) -> Response:
    """The 401 for a request without a live session, saying why when J-Wicket knows. The cookie is
    left as it is, so every tab of the browser gets the same reason; the next sign-in replaces it."""
    if not req.cookie():
        return Response.error(401, "sign-in required", reason="none")
    ended = _ended_of(app, req)
    if ended is None:
        # Evicted from the bounded tombstones, the daemon restarted with the same cookie name, or the
        # cookie presented from another peer than its session signed in from (live or ended).
        return Response.error(401, _ended_text(app, "unknown"), reason="unknown")
    return Response.error(401, _ended_text(app, ended.reason), reason=ended.reason, at=_utc(ended.at_wall))


def _csrf_ok(sess: WebSession, req: Request) -> bool:
    presented = req.headers.get(CSRF_HEADER) or ""
    return hmac.compare_digest(presented.encode("utf-8"), sess.csrf.encode("utf-8"))


def csrf_refused() -> Response:
    """The 403 for a live session's request without its CSRF token, or with another one (a tab that
    still holds the token of the browser's previous session: it reads ``GET /api/session`` again)."""
    return Response.error(403, "missing or wrong CSRF token", reason="csrf")


def fetch_site_refused(req: Request) -> Optional[Response]:
    """The 403 for a request the browser says came from another site, or from another origin of this
    site such as another port of the same host: ``Sec-Fetch-Site`` present and not ``same-origin`` or
    ``none``. None to let the request through, including one without the header."""
    raw = req.headers.get(FETCH_SITE_HEADER)
    if raw is None or raw.strip().lower() in FETCH_SITE_ALLOWED:
        return None
    return Response.error(403, "request from another site or another port of this host refused", reason="fetch-site")


def _utc(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _panel_error(err: JunosError, what: str = "device read") -> Json:
    """The operator-safe panel state for a failed read. The device's own error text goes to the
    diagnostic log (INFO, truncated), never to the browser."""
    if not getattr(err, "from_cache", False):  # a cached failure was logged when it happened
        LOG.info("%s: %s: %s", what, err.kind, str(err)[:MAX_ERROR_TEXT])
    return {"status": err.kind, "message": err.public}


class SessionBusy(Exception):
    """Another read on the same operator's device session did not finish within SESSION_WAIT_S."""


@contextmanager
def device_turn(sess: WebSession) -> Iterator[None]:
    """Exclusive use of the operator's device session (one RPC at a time), waiting at most
    SESSION_WAIT_S so that queued requests do not hold connection slots for a whole RPC timeout."""
    if not sess.lock.acquire(timeout=SESSION_WAIT_S):
        raise SessionBusy(sess.user)
    try:
        yield
    finally:
        sess.lock.release()


class ListBusy(SessionBusy):
    """Another operator's session list held the daemon's one list slot for longer than LIST_WAIT_S."""


@contextmanager
def list_slot(app: App) -> Iterator[None]:
    """The daemon's one session-list slot (Spec 004 section 5.8.3): one list RPC in flight across
    every account and view. A second list waits at most LIST_WAIT_S, then gets the busy 429. The slot
    is released on every exit, a failed or timed-out RPC included. It counts this daemon's calls: after
    a timeout PyEZ leaves the NETCONF session open, and Junos may still be working on that list."""
    if not app._list_slot.acquire(timeout=LIST_WAIT_S):
        raise ListBusy()
    try:
        yield
    finally:
        app._list_slot.release()


def busy(
    error: str = "Another read for your session is still running. Try again shortly.",
    *,
    join_age_ms: Optional[int] = None,
) -> Response:
    body: Json = {"error": error, "reason": "busy", "retry_after_s": BUSY_RETRY_S}
    if join_age_ms is not None:
        body["join_age_ms"] = join_age_ms
    return Response.json(429, body, [("Retry-After", str(BUSY_RETRY_S))])


def add_read_route(router: Router, path: str, app: App, handler: Callable[[App, Request], Response]) -> None:
    """Bound live read handlers across buckets and browser sessions for one authenticated account.

    Count processing and any device-turn/reuse wait together. Do not touch the idle timer at
    admission; the handler retains normal authentication, background and validation semantics.
    """
    def admitted(req: Request) -> Response:
        sess = app.sessions.get(req.cookie(), client=req.client, touch=False)
        if sess is None:
            return handler(app, req)
        account = name_key(sess.user)
        with app._account_reads_lock:
            active = app._active_account_reads.get(account, 0)
            if active >= app.max_account_reads:
                return busy()
            app._active_account_reads[account] = active + 1
        try:
            return handler(app, req)
        finally:
            with app._account_reads_lock:
                left = app._active_account_reads[account] - 1
                if left:
                    app._active_account_reads[account] = left
                else:
                    del app._active_account_reads[account]

    router.add("GET", path, admitted)


def throttle_read(
    app: App, sess: WebSession, bucket: str, interval_s: float, *, pressure_level: Optional[str] = None
) -> Optional[Response]:
    """One device read per ``interval_s`` per endpoint per signed-in operator. The floor is per session,
    so every tab and window holding the same cookie shares it."""
    now = app.mono_clock()
    last = sess.last_read.get(bucket)
    if last is not None and now - last < interval_s:
        wait = max(1, int(interval_s - (now - last) + 0.999))
        data: Json = {"error": "Reading too often.", "reason": "rate", "retry_after_s": wait,
                      "interval_s": float(interval_s)}
        if pressure_level is not None:
            data["pressure_level"] = pressure_level
        return Response.json(429, data, [("Retry-After", str(wait))])
    sess.last_read[bucket] = now
    return None


# --- per-session reuse of a read just made (B-8) ----------------------------------------------------
# A request that would collide with the same session's own identical read gets that read's payload:
# another tab of the same browser polling the same view, say. The stored value is held for one read
# floor (2 s or less), one per bucket, on the WebSession, so it is never shared across sessions (login
# classes differ) and goes with the session. An entry past its window is dropped (OD-07): on the
# session's next request of any kind, when this session stores another read, and by the reaper every
# 30 s (``prune_reuse``), so no device data stays in memory for the life of the session.

# The longest B-8 window: the inventory floor (the sessions and logs floors are 1.5 s).
REUSE_MAX_S = MIN_READ_INTERVAL_S
# At most this many requests per session and bucket wait for the identical read in flight; more get
# a busy 429 at once, so one session cannot hold the server's connection slots with parallel copies.
MAX_REUSE_WAITERS = 1


def _drop_entry(sess: WebSession, bucket: str, entry: Tuple[Any, float, Any]) -> None:
    """Drop ``entry`` unless the bucket has been given a newer one meanwhile."""
    if sess.reuse.get(bucket) is entry:
        sess.reuse.pop(bucket, None)


def _prune(sess: WebSession, now: float) -> None:
    for bucket, entry in list(sess.reuse.items()):
        if now - entry[1] >= REUSE_MAX_S:
            _drop_entry(sess, bucket, entry)


def prune_reuse(app: App) -> None:
    """Drop every signed-in session's reuse entries that are past the longest window (the reaper)."""
    now = app.mono_clock()
    for sess in app.sessions.live():
        with sess.reuse_lock:
            _prune(sess, now)


def reuse_hit(app: App, sess: WebSession, bucket: str, key: Any, window_s: float) -> Optional[Any]:
    entry = sess.reuse.get(bucket)
    if entry is None:
        return None
    stored_key, stored_at, value = entry
    if app.mono_clock() - stored_at >= window_s:
        _drop_entry(sess, bucket, entry)  # past its window: nobody can use it any more
        return None
    if stored_key != key:
        return None
    return value


def _wait_for_read(
    app: App, sess: WebSession, bucket: str, read: PendingRead
) -> Tuple[Optional[Any], Optional[Response]]:
    """Wait for this specific read without holding the session or device lock."""
    try:
        timeout = SESSION_LIST_JOIN_WAIT_S if bucket == "sessions" else SESSION_WAIT_S
        ready = read.done.wait(timeout)
    finally:
        with sess.reuse_lock:
            left = sess.reuse_waiters[bucket] - 1
            if left:
                sess.reuse_waiters[bucket] = left
            else:
                del sess.reuse_waiters[bucket]
            value = None if sess.reuse_closed else read.value
            pending = not sess.reuse_closed and not read.done.is_set()
    if ready and value is not None:
        return value, None
    # Only an identical list still running in this web session offers a chance to rejoin.
    # No hint on teardown, completion without a result, or waits for unrelated device work.
    if not ready and pending and bucket == "sessions":
        age_ms = max(0, int((app.mono_clock() - read.started_at) * 1000))
        return None, busy(join_age_ms=age_ms)
    return None, busy()


@contextmanager
def reuse_or_wait(
    app: App, sess: WebSession, bucket: str, key: Any, window_s: float, *, reuse: bool = True,
    floor_s: Optional[float] = None, pressure_level: Optional[str] = None,
) -> Iterator[Tuple[Optional[Any], Optional[Response], bool]]:
    """Yield (reused value, refusal, joined a live read). With neither value nor refusal, read the device.

    Check the cache, join an identical read or claim a new one atomically. A waiting tab gets
    that read directly, even when the RPC outlasts the cache window. Exports only use the throttle.
    """
    token = (bucket, key)
    owner = False
    with sess.reuse_lock:
        hit = reuse_hit(app, sess, bucket, key, window_s) if reuse else None
        read = sess.inflight.get(token) if reuse else None
        refusal = None
        if sess.reuse_closed:
            refusal = busy()
        elif hit is None and read is not None:
            waiting = sess.reuse_waiters.get(bucket, 0)
            if waiting >= MAX_REUSE_WAITERS:
                refusal = busy()
            else:
                sess.reuse_waiters[bucket] = waiting + 1
        elif hit is None:
            # Raised floors must never extend the original start-based reuse window (OD-07).
            refusal = throttle_read(app, sess, bucket, floor_s or window_s, pressure_level=pressure_level)
            if refusal is None and reuse:
                read = PendingRead(started_at=sess.last_read[bucket])
                sess.inflight[token] = read
                owner = True

    if read is None or hit is not None or refusal is not None:
        yield hit, refusal, False
    elif not owner:
        value, refusal = _wait_for_read(app, sess, bucket, read)
        yield value, refusal, value is not None
    else:
        try:
            yield None, None, False
        finally:
            with sess.reuse_lock:
                sess.inflight.pop(token, None)
                read.done.set()


def remember(app: App, sess: WebSession, bucket: str, key: Any, started_at: float, value: Any) -> None:
    """Publish to an existing waiter. Keep the original start-based expiry for later requests."""
    with sess.reuse_lock:
        if sess.reuse_closed:
            return
        read = sess.inflight.get((bucket, key))
        if read is not None:
            read.value = value
        now = app.mono_clock()
        _prune(sess, now)
        if now - started_at < REUSE_MAX_S:
            sess.reuse[bucket] = (key, started_at, value)
        else:
            sess.reuse.pop(bucket, None)


def reused_payload(payload: Json) -> Json:
    """A stored 200 payload as a reused reply: its own ``meta.read_at``, plus ``meta.reused``."""
    return {**payload, "meta": {**payload.get("meta", {}), "reused": True}}


def session_lost(app: App, sess: WebSession, req: Request, err: SessionLost) -> Response:
    LOG.info("device session for %s lost: %s", sess.user, str(err)[:MAX_ERROR_TEXT])
    app.sessions.drop(sess, "device session lost")
    app.audit.record("session_lost", user=sess.user, source=req.client)
    # The same time the cookie's tombstone holds, so later 401s for this cookie say the same.
    ended = _ended_of(app, req)
    at = ended.at_wall if ended is not None else app.wall_clock()
    return Response.error(401, err.public, signed_out=True, reason="session-lost", at=_utc(at))


def bundle_payload_sha256() -> Optional[str]:
    """The payload SHA-256 of the running bundle, which tools/bundle.py's importer puts on
    ``jwicket._embedded`` (bundle change D3 of the installation spec), or None when running from src/."""
    try:
        from jwicket import _embedded as emb  # type: ignore[attr-defined]  # generated in the bundle only
    except ImportError:
        return None
    value = getattr(emb, "PAYLOAD_SHA256", None)
    return value if isinstance(value, str) and _SHA256.match(value) else None


# --- session endpoints ----------------------------------------------------------------------------


def session_facts(app: App, sess: WebSession) -> Json:
    """What the browser needs to word session limits honestly (B-6)."""
    absolute = app.sessions.absolute_s
    return {
        "absolute_timeout_s": absolute,
        "signed_in_at": _utc(sess.created_wall),
        "ends_by": _utc(sess.created_wall + absolute),
        "max_sessions_per_user": app.sessions.max_per_user,
    }


def release_facts() -> Json:
    """The version and build of this process, as ``GET /api/session`` and the sign-in reply both give
    them. ``build`` is the first 16 hex characters of the bundle's payload digest (it lets an installer
    tell which build is listening), or None from src/. The sign-in reply carries them too, so a tab that
    signs in again after an upgrade shows this process's version and build, never one process's
    version with another's build."""
    payload = bundle_payload_sha256()
    return {"version": __version__, "build": payload[:16] if payload else None}


def get_session(app: App, req: Request) -> Response:
    sess = _session(app, req)
    base: Json = {
        "credential": app.backend.credential,
        "backend": app.backend.name,
        "fixture": app.fixture,
        **release_facts(),
    }
    if sess is None:
        out: Json = {"authenticated": False, **base}
        ended = _ended_of(app, req)
        if ended is not None:
            out["ended"] = {"reason": ended.reason, "at": _utc(ended.at_wall)}
        return Response.json(200, out)
    return Response.json(
        200,
        {
            "authenticated": True,
            "user": sess.user,
            "csrf": sess.csrf,
            "idle_timeout_s": app.session_idle_s,
            **session_facts(app, sess),
            **base,
            "backend": sess.backend,
        },
    )


def _throttled(wait: float, message: str, reason: str) -> Response:
    seconds = max(1, int(wait + 0.999))
    return Response.json(
        429, {"error": message, "reason": reason, "retry_after_s": seconds}, [("Retry-After", str(seconds))]
    )


def _session_limit(app: App, refusal: SessionLimit) -> Response:
    """The 503 at the session cap: counts and bounds only, no other user's name or source, and no
    Retry-After (an automatic retry would not help)."""
    return Response.json(
        503,
        {
            "error": "Too many people are signed in to J-Wicket on this device. Try again later.",
            "reason": "session-limit",
            "sessions": {"open": refusal.open_count, "max": refusal.max_sessions},
            "slot_free_by": _utc(app.wall_clock() + refusal.slot_free_by_s),
            "slot_free_by_s": refusal.slot_free_by_s,
            "slot_may_free_in_s": refusal.slot_may_free_in_s,
        },
    )


def audit_cross_origin_login(app: App, req: Request) -> None:
    """A sign-in from another origin: refused by its ``Origin`` header, or earlier by its
    ``Sec-Fetch-Site`` (``build_router``). Aggregated, as every refusal of a client without a session."""
    app.audit.record_refusal("login_refused", source=req.client, reason="cross-origin")


def login(app: App, req: Request) -> Response:
    """Sign-in. Refusals of a client that has no session are aggregated in the audit trail; only a
    sign-in that reaches the backend and fails uses up the throttle (see auth/throttle.py)."""
    if not req.same_origin():
        audit_cross_origin_login(app, req)
        return Response.error(403, "cross-origin sign-in refused")
    try:
        body = req.json()
    except (ValueError, UnicodeDecodeError):
        return Response.error(400, "expected a JSON object")
    username = str(body.get("username") or "")
    secret = str(body.get("password") or body.get("token") or "")
    per_person = app.backend.credential == "password"
    # Format checks first: a request Junos would never see costs no throttle budget and is not
    # recorded name by name (the commonest malformed user name is a password typed into it).
    try:
        if per_person:
            validate_username(username)
        validate_secret(secret)
    except LoginRejected as err:
        app.audit.record_refusal("login_failed", source=req.client, kind=err.kind, reason="format")
        return Response.error(401, err.public)
    throttle_name = username if per_person else ""
    wait, admitted = app.throttle.begin_for(req.client, throttle_name)
    if wait is not None:
        app.audit.record_refusal("login_throttled", source=req.client, reason="failures")
        return _throttled(wait, "Too many failed sign-in attempts. Wait and try again.", "login-failures")
    if not admitted:
        app.audit.record_refusal("login_throttled", source=req.client, reason="busy")
        return _throttled(BUSY_RETRY_S, "Other sign-ins are being checked. Try again in a moment.", "login-busy")
    try:
        try:
            device = app.backend.authenticate(username, secret)
        except JunosError as err:
            if not isinstance(err, LoginUnavailable):
                app.throttle.failed(req.client, throttle_name)
            status = 401 if isinstance(err, LoginRejected) else 503
            LOG.info("sign-in from %s refused: %s: %s", req.client, err.kind, str(err)[:MAX_ERROR_TEXT])
            app.audit.record(
                "login_failed", user=None, source=req.client, kind=err.kind,
                user_hash=app.audit.pseudonym(name_key(username)) if per_person else None,
            )
            if isinstance(err, LoginUnavailable):
                return Response.error(status, err.public, reason="unavailable")
            return Response.error(status, err.public)
        app.throttle.succeeded(req.client, throttle_name)
    finally:
        app.throttle.end_for(throttle_name)
    # Only now, with Junos having accepted the credentials, is this browser's current session ended (a
    # failed sign-in leaves it alive). From another peer than it signed in from, only when the same
    # Junos user signs in again (the operator's address changed): a stolen cookie and another account
    # cannot sign the operator out, and the earlier session does not linger and push the account's
    # other session out at the per-person limit. A fresh sign-in always gets a fresh token: no fixation.
    user_key = name_key(device.user) if per_person else None
    old = app.sessions.remove(req.cookie(), client=req.client, reason="new-sign-in", user_key=user_key)
    if old is not None:
        app.audit.record("logout", user=old.user, source=req.client, reason="new-sign-in")
    replaced: List[WebSession] = []
    try:
        token, sess = app.sessions.create(
            user=device.user, backend=app.backend.name, device=device, source=req.client,
            user_key=user_key, replaced=replaced,
        )
    except SessionLimit as refusal:
        device.close()
        app.audit.record("login_refused", user=device.user, source=req.client, reason="session-limit")
        return _session_limit(app, refusal)
    for gone in replaced:
        app.audit.record("session_replaced", user=gone.user, source=gone.source, by=req.client)
    app.audit.record("login", user=sess.user, source=req.client, backend=sess.backend)
    return Response.json(
        200,
        {
            "authenticated": True,
            "user": sess.user,
            "csrf": sess.csrf,
            "backend": sess.backend,
            "credential": app.backend.credential,
            "idle_timeout_s": app.session_idle_s,
            **session_facts(app, sess),
            "fixture": app.fixture,
            **release_facts(),
        },
        [("Set-Cookie", session_cookie(req.cookie_name, token, tls=req.tls))],
    )


def logout(app: App, req: Request) -> Response:
    if not req.same_origin():
        return Response.error(403, "cross-origin request refused")
    sess = _session(app, req)
    clear = [("Set-Cookie", clear_cookie(req.cookie_name, tls=req.tls))]
    if sess is None:
        return Response.json(200, {"authenticated": False}, clear)
    if not _csrf_ok(sess, req):
        return csrf_refused()
    app.sessions.remove(req.cookie(), client=req.client)
    app.audit.record("logout", user=sess.user, source=req.client)
    return Response.json(200, {"authenticated": False}, clear)


# --- the read path --------------------------------------------------------------------------------


MINIMAL_MANAGEMENT = {
    "status": "unsupported",
    "message": "Central management was not read: the device rejected the configuration filter that includes it.",
}
MINIMAL_CLOCK = {
    "status": "unsupported",
    "message": "The time zone was not read: the device rejected the configuration filter that includes it.",
}
# After Junos refused the full filter to the login class (session.open_config, fallback "denied").
DENIED_MANAGEMENT = {
    "status": "denied",
    "message": ("Central management was not read: Junos refused the configuration read that includes it. Your "
                "login class may not view [edit system] or [edit chassis]."),
}
DENIED_CLOCK = {
    "status": "denied",
    "message": ("The time zone was not read: Junos refused the configuration read that includes it. Your login "
                "class may not view [edit system] or [edit chassis]."),
}

# What J-Wicket checked to decide the HA mode (``ha.checks``), each a closed set, so that the UI can say
# why without device text. ``cluster``, the get-chassis-cluster-status read: "cluster" (a recognised
# cluster reply), "not-enabled" (the standalone error), "denied", "unsupported", "failed", or
# "unrecognised" (an answer that is neither). ``mnha``, the Multinode HA peer settings in the committed
# configuration: "configured" (an active peer is visible), "deactivated", "not-visible" (read, with no
# active peer in it: not configured, incomplete, or hidden from the login class), "denied",
# "unsupported" or "failed" (the narrow MNHA read; the HA status is then the same word), "not-read"
# (the configuration read did not succeed), or "skipped" (a recognised cluster reply is authoritative).
_CLUSTER_MODE_CHECK = {"chassis-cluster": "cluster", "standalone": "not-enabled"}
_CLUSTER_TEXT = {
    "not-enabled": "Chassis cluster is not enabled.",
    "denied": "Chassis cluster status was not read: your login class does not allow it.",
    "unsupported": "Chassis cluster status was not read: the device reported the request as unsupported.",
    "failed": "Chassis cluster status could not be read.",
    "unrecognised": "The chassis cluster status reply was not one J-Wicket recognises.",
}
_MNHA_TEXT = {
    "deactivated": "Multinode HA is deactivated in the configuration.",
    "not-visible": ("No active Multinode HA peer is visible in the configuration J-Wicket read: it may not be "
                    "configured, or your login class may not view it."),
    "denied": "Multinode HA settings were not read: your login class may not view [edit chassis high-availability].",
    "unsupported": "Multinode HA settings were not read: the device reported the request as unsupported.",
    "failed": "Multinode HA settings could not be read.",
}
MNHA_NOT_READ_DENIED = "Multinode HA settings were not read: your login class may not view the configuration."
MNHA_NOT_READ = "Multinode HA settings were not read: the configuration could not be read."
MNHA_CONFIGURED = (
    "Multinode High Availability is configured. J-Wicket shows only this independent node. "
    "In a two-node deployment, this is one of two independent devices. Peer health and failover were not checked."
)


def _ha_reason(cluster: str, mnha: str, config_status: Json) -> str:
    """The operator-safe reason for an HA result, from the checks alone (device text is only logged)."""
    if mnha == "not-read":
        mnha_text = MNHA_NOT_READ_DENIED if config_status.get("status") == "denied" else MNHA_NOT_READ
    else:
        mnha_text = _MNHA_TEXT.get(mnha, "")
    return " ".join(t for t in (_CLUSTER_TEXT.get(cluster, ""), mnha_text) if t)


def _read_ha(device: DeviceSession, config: Optional[Element], minimal: bool, config_status: Json) -> Json:
    """One operational cluster read; at most one narrow MNHA read after inventory fallback.

    ``config`` is the inventory configuration (None when that read did not succeed, ``config_status``
    says why); ``minimal`` means it holds no chassis settings, so the MNHA peer fields are read apart.
    """
    try:
        cluster = facts.cluster(device.rpc("get-chassis-cluster-status"))
        cluster_check = _CLUSTER_MODE_CHECK.get(str(cluster.get("mode")), "unrecognised")
    except SessionLost:
        raise
    except RpcUnsupported as err:
        if "chassis cluster is not enabled" in str(err).lower():
            cluster, cluster_check = facts.standalone(), "not-enabled"
        else:
            cluster, cluster_check = {**_panel_error(err, "chassis cluster status"), "mode": "unknown"}, "unsupported"
    except JunosError as err:
        cluster = {**_panel_error(err, "chassis cluster status"), "mode": "unknown"}
        cluster_check = "denied" if isinstance(err, RpcDenied) else "failed"

    if cluster_check == "cluster":
        return {**cluster, "checks": {"cluster": "cluster", "mnha": "skipped"}}
    if minimal:
        try:
            config = configuration_root(device.get_configuration(MNHA_FILTER))
        except SessionLost:
            raise
        except JunosError as err:
            # The cluster evidence is kept, but the mode stays unknown: never standalone without both.
            # The status is the check itself, so the panel state, the check and the reason agree.
            mnha_check = ("denied" if isinstance(err, RpcDenied) else
                          "unsupported" if isinstance(err, RpcUnsupported) else "failed")
            return {**_panel_error(err, "Multinode HA configuration"), "status": mnha_check, "mode": "unknown",
                    "message": _ha_reason(cluster_check, mnha_check, config_status),
                    "checks": {"cluster": cluster_check, "mnha": mnha_check}}

    configured = facts.mnha_peer_configured(config)
    if configured is True:
        return {"status": "ok", "mode": "mnha", "basis": "configuration", "peer_health": "not-checked",
                "message": MNHA_CONFIGURED, "checks": {"cluster": cluster_check, "mnha": "configured"}}
    mnha_check = "deactivated" if configured is False else "not-read" if config is None else "not-visible"
    checks = {"cluster": cluster_check, "mnha": mnha_check}
    message = _ha_reason(cluster_check, mnha_check, config_status)
    if cluster_check == "not-enabled" and mnha_check == "deactivated":
        # Positive evidence for both: the standalone error and an explicitly deactivated MNHA.
        return {**facts.standalone(), "message": message, "checks": checks}
    return {"status": cluster.get("status", "failed"), "mode": "unknown", "message": message, "checks": checks}


def _root_scope_warning(user: str, minimal: bool) -> str:
    why = ("the narrower read asks for nothing that only the root system has" if minimal else
           "the reply has no system or chassis settings and no logical or tenant systems")
    return (
        f"J-Wicket cannot confirm that this is the root system's configuration: {why}. If {user}'s "
        "login class is bound to a logical or tenant system, this is that system's configuration, not the "
        "root."
    )


def read_snapshot(app: App, sess: WebSession, scope: str) -> Tuple[int, Json]:
    """One consistent read for one operator: device facts, HA, central management, inventory."""
    warnings: List[str] = list(app.extra_warnings)
    read_at = app.wall_clock()
    device: Json
    management: Json = {"status": "failed", "message": "Not read."}
    config_status: Json
    clock: Json
    inventories: Dict[str, Json] = {}
    config_root = None
    root_ok = False
    used: Dict[str, str] = {}

    with device_turn(sess):
        try:
            device = facts.software(sess.device.rpc("get-software-information"))
        except SessionLost:
            raise
        except JunosError as err:
            device = _panel_error(err, "software information")
        try:
            config_root = configuration_root(open_config(sess.device, warnings, report=used))
            config_status = {"status": "ok", "filter": used.get("filter", "full")}
            if "fallback" in used:
                config_status["fallback"] = used["fallback"]
        except SessionLost:
            raise
        except JunosError as err:
            config_status = _panel_error(err, "inventory configuration read")
        minimal = config_status.get("filter") == "minimal"
        ha = _read_ha(sess.device, config_root, minimal, config_status)

    if config_root is None:
        # Central management and the time zone are read from the configuration, so they share its
        # fate. J-Wicket never assumes UTC when the configuration was not read.
        management = dict(config_status)
        clock = dict(config_status)
    else:
        inventories = build_inventory(config_root)
        if minimal:
            # The minimal filter has no system or chassis part: not read is not "not configured".
            denied = config_status.get("fallback") == "denied"
            management = dict(DENIED_MANAGEMENT if denied else MINIMAL_MANAGEMENT)
            clock = dict(DENIED_CLOCK if denied else MINIMAL_CLOCK)
        else:
            management = facts.central_management(config_root)
            clock = facts.time_zone(config_root)
        if not any(local(c.tag) == "security" for c in config_root):
            # Junos may leave out what a login class cannot view rather than refuse the read, so an
            # empty inventory must not be presented as "nothing is configured". J-Wicket reads only
            # security policies, zones and address books, so other security settings do not count.
            warnings.append(
                "The configuration J-Wicket read has no security section (policies, zones or address books). "
                f"Either nothing is configured, or {sess.user}'s login class cannot view it (Junos may leave "
                "it out rather than refuse)."
            )
        # The top of the reply is labelled "Root system" either way; the scope id stays "root".
        root_ok = not minimal and root_confirmed(config_root)
        if not root_ok:
            warnings.append(_root_scope_warning(sess.user, minimal))
        warnings.extend(unselectable_warnings(inventories))

    if config_root is not None and scope not in inventories:
        return 404, {"error": "unknown scope", "scopes": scope_summaries(inventories)}

    payload: Json = {
        "meta": {
            "schema": SCHEMA,
            "read_at": _utc(read_at),
            "scope": scope,
            "scopes": scope_summaries(inventories),
            # Whether the reply shows it is the root system's configuration (inventory.root_confirmed).
            "root_confirmed": root_ok,
            "read_as": {"user": sess.user, "backend": sess.backend},
            "source": {"database": "committed", "inheritance": True, "groups_annotated": True},
            "fixture": app.fixture,
            "generator": f"jwicket {__version__}",
        },
        "device": device,
        "ha": ha,
        "management": management,
        "config": config_status,
        "clock": clock,
        "scope": inventories.get(scope),
        "warnings": warnings,
    }
    return 200, payload


def _read_guarded(
    app: App, req: Request, bucket: str = "inventory", *, reuse: bool = True
) -> Tuple[Optional[WebSession], Response, Optional[Json]]:
    """A snapshot read with its guards. The payload is returned only for a read made by this request
    (so the caller audits it); a reply reused from this session's identical read (``reuse``) is not."""
    sess = _session(app, req)
    if sess is None:
        return None, signin_required(app, req), None
    scope = req.query.get("scope", "root")
    if not _SCOPE.match(scope):
        return sess, Response.error(400, "bad scope"), None
    try:
        with reuse_or_wait(app, sess, bucket, scope, MIN_READ_INTERVAL_S, reuse=reuse) as (hit, refusal, _):
            if hit is not None:
                return sess, Response.json(200, reused_payload(hit)), None
            if refusal is not None:
                return sess, refusal, None
            started = app.mono_clock()
            status, payload = read_snapshot(app, sess, scope)
            if reuse and status == 200:
                remember(app, sess, bucket, scope, started, payload)
    except SessionLost as err:
        return None, session_lost(app, sess, req, err), None
    except SessionBusy:
        return sess, busy(), None
    if status != 200:
        return sess, Response.json(status, payload), None
    return sess, Response.json(200, payload), payload


def inventory(app: App, req: Request) -> Response:
    sess, resp, payload = _read_guarded(app, req)
    if sess is not None and payload is not None:
        scope_inv = payload.get("scope") or {}
        count = len(((scope_inv.get("policies") or {}).get("rows")) or [])
        app.audit.record("read_inventory", user=sess.user, source=req.client, scope=req.query.get("scope", "root"),
                         policies=count, config=payload["config"]["status"])
    return resp


_CSV_COLUMNS = (
    "scope", "kind", "seq", "from", "to", "name", "action", "source", "destination", "application",
    "inactive", "group", "inherited", "log_init", "log_close", "count", "scheduler", "description",
    "application_implicit", "dynamic_application", "comment", "pair_comment",
)


def _csv_cell(value: Any) -> str:
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    text = "" if value is None else str(value)
    # Spreadsheet formula injection: neutralise cells a spreadsheet would evaluate.
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        text = "'" + text
    return text


def _csv_comment(row: Json) -> str:
    """The rule's comment, then each comment inside it (``before <statement>: <text>`` or ``at the end:
    <text>``), joined by `` | ``. Written exactly as on the device (owner decision OD-08)."""
    parts: List[str] = []
    if row.get("comment"):
        parts.append(str(row["comment"]))
    for note in row.get("part_comments") or []:
        before = note.get("before")
        parts.append(f"before {before}: {note.get('text')}" if before else f"at the end: {note.get('text')}")
    return " | ".join(parts)


def _security_missing(payload: Json) -> bool:
    """The scope was read but has no security section: no evidence that it has no policies."""
    return (payload.get("scope") or {}).get("security_present") is False


def _csv_title(payload: Json, empty: bool) -> str:
    """The CSV's first row. A reader away from the device has only this file, so it says when the data is
    synthetic, and whether an empty list was read as empty or could not be verified."""
    meta = payload["meta"]
    host = (payload.get("device") or {}).get("hostname") or "unknown"
    missing = _security_missing(payload)
    root_unverified = meta["scope"] == "root" and meta.get("root_confirmed") is False
    fixture = bool(meta.get("fixture"))
    title = "# J-Wicket policy inventory"
    if fixture:
        title += ", FIXTURE DATA (synthetic, not read from a device)"
    if missing:
        title += ", POLICIES NOT VERIFIED"
    if root_unverified:
        title += ", ROOT SCOPE NOT VERIFIED"
    title += (
        f", read {meta['read_at']} from the {'fixture' if fixture else 'committed'} configuration of {host} as "
        f"{meta['read_as']['user']}; scope {meta['scope']}"
    )
    if root_unverified:
        minimal = (payload.get("config") or {}).get("filter") == "minimal"
        title += "; " + _root_scope_warning(meta["read_as"]["user"], minimal)
    if missing:
        title += (
            "; no security section in the configuration J-Wicket could read: this scope may have no security "
            "configuration, or the Junos login class may hide it, so this file is not evidence that there are no "
            "policies"
        )
    elif empty and (payload.get("scope") or {}).get("security_present"):
        title += "; the security section was read and has no policies"
    return title


def _to_csv(payload: Json) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    rows = ((payload.get("scope") or {}).get("policies") or {}).get("rows") or []
    writer.writerow([_csv_cell(_csv_title(payload, not rows))])
    writer.writerow(_CSV_COLUMNS)
    for row in rows:
        match = row["match"]
        writer.writerow([
            _csv_cell(v)
            for v in (
                row["scope"], row["kind"], row["seq"], row["from"], row["to"], row["name"], row["action"],
                match["source"], match["destination"], match["application"],
                row["inactive_reason"] or "", row["group"], row["inherited"], row["log"]["init"],
                row["log"]["close"], row["count"], row["scheduler"], row["description"],
                "true" if match.get("application_implicit") else "false",
                match.get("dynamic_application") or [],
                _csv_comment(row),
                row.get("pair_comment"),
            )
        ])
    return out.getvalue().encode("utf-8")


def export(app: App, req: Request) -> Response:
    fmt = req.query.get("format", "json")
    if fmt not in ("json", "csv"):
        return Response.error(400, "format must be json or csv")
    # Its own read bucket: an export right after loading the page is the normal sequence. Never
    # answered from a stored read: an export promises a fresh read.
    sess, resp, payload = _read_guarded(app, req, bucket="export", reuse=False)
    if sess is None or payload is None:
        return resp
    config = payload.get("config") or {}
    config_state = str(config.get("status") or "failed")
    scope_id = payload["meta"]["scope"]
    if fmt == "csv" and (config_state != "ok" or payload.get("scope") is None):
        app.audit.record("export", user=sess.user, source=req.client, scope=scope_id, format=fmt, status=config_state)
        return Response.json(
            409,
            {
                "error": (
                    f"The configuration was not read ({config_state}: {config.get('message') or 'no reason given'}), "
                    "so there are no policies to export as CSV."
                ),
                "config": {"status": config_state, "message": config.get("message")},
            },
        )
    host = _FILENAME_SAFE.sub("_", str((payload.get("device") or {}).get("hostname") or "device"))[:40]
    scope = _FILENAME_SAFE.sub("_", scope_id)
    stamp = payload["meta"]["read_at"].replace(":", "").replace("-", "")
    # The file name says what the title says: synthetic data, and a read that is no evidence of the policies.
    # Its longest form must stay within what the browser accepts (filenameOf in static/js/api.js).
    source = "fixture-" if payload["meta"]["fixture"] else ""
    if config_state != "ok":
        state = f"-config-{_FILENAME_SAFE.sub('_', config_state)}"
    else:
        state = "-no-security-section" if _security_missing(payload) else ""
    filename = f"jwicket-{source}{host}-{scope}-{stamp}{state}.{fmt}"
    app.audit.record("export", user=sess.user, source=req.client, scope=scope_id, format=fmt, status=config_state)
    disposition = ("Content-Disposition", f'attachment; filename="{filename}"')
    if fmt == "csv":
        return Response(200, _to_csv(payload), "text/csv; charset=utf-8", [disposition])
    resp.headers.append(disposition)
    return resp


# --- static and health ----------------------------------------------------------------------------


def serve_asset(name: str) -> Response:
    found = resources.asset(name)
    if found is None:
        return Response.error(404, "not found")
    body, ctype, etag = found
    return Response(200, body, ctype, [("ETag", f'"{etag}"')])


def healthz(_req: Request) -> Response:
    return Response.json(200, {"status": "ok"})


def signed_in_guard(app: App) -> Callable[[Request], Optional[Response]]:
    """The router's default check for every route not added as public, in this order: a request from
    another site or another port of this host, the 403 (``fetch_site_refused``, before any session
    lookup); no live session, the 401; no CSRF token or another one, the 403 (``csrf_refused``). So a
    request without a cookie still gets its 401 and reason. It leaves the idle clock alone
    (``touch=False``); the handler's own check refreshes it as usual."""

    def guard(req: Request) -> Optional[Response]:
        refused = fetch_site_refused(req)
        if refused is not None:
            return refused
        sess = app.sessions.get(req.cookie(), client=req.client, touch=False)
        if sess is None:
            return signin_required(app, req)
        if not _csrf_ok(sess, req):
            return csrf_refused()
        return None

    return guard


def from_this_origin(handler: Callable[[Request], Response],
                     on_refused: Optional[Callable[[Request], None]] = None) -> Callable[[Request], Response]:
    """A public ``/api/`` route's handler behind the ``Sec-Fetch-Site`` check that the guard makes
    for every other route (the router does not call the guard for public routes)."""

    def checked(req: Request) -> Response:
        refused = fetch_site_refused(req)
        if refused is None:
            return handler(req)
        if on_refused is not None:
            on_refused(req)
        return refused

    return checked


def build_router(app: App) -> Router:
    """Every route needs a signed-in session unless added with ``public=True`` (architecture section
    15, gap 4). The public ones are the page and its assets, the health probe, and the three session
    endpoints, which answer without a session by design; those three still refuse a request from
    another site or another port of this host (architecture section 15, gap 8)."""
    router = Router(guard=signed_in_guard(app))
    router.add("GET", "/", lambda _r: serve_asset("index.html"), public=True)
    router.add_prefix("GET", "/static/", lambda _r, rest: serve_asset(rest), public=True)
    router.add("GET", "/healthz", healthz, public=True)
    router.add("GET", "/api/session", from_this_origin(lambda r: get_session(app, r)), public=True)
    sign_in = from_this_origin(lambda r: login(app, r), lambda r: audit_cross_origin_login(app, r))
    router.add("POST", "/api/login", sign_in, public=True)
    router.add("POST", "/api/logout", from_this_origin(lambda r: logout(app, r)), public=True)
    add_read_route(router, "/api/inventory", app, inventory)
    add_read_route(router, "/api/export", app, export)
    from jwicket import live  # live imports helpers from this module, so import it late

    live.register(router, app)
    return router


# Re-exported for tests that want to assert error mapping without reaching into junos.errors.
__all__ = [
    "App", "RpcDenied", "build_router", "bundle_payload_sha256", "read_snapshot", "record_session_refused",
    "signed_in_guard", "signin_required",
]
