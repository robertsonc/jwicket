"""Spec 004 endpoints: live flow sessions and logs. Read-only.

* ``GET /api/sessions?src=&dst=&sport=&dport=&proto=&app=&iface=&limit=`` (``rows=list``, the default)
* ``GET /api/sessions?rows=none``: the table-wide summary only, for gauges
* ``GET /api/logs/sources``
* ``GET /api/logs?source=file:<name>&cursor=<n:digest>&lines=&contains=&exclude=``
* ``GET /api/logs?source=report&type=<report type>&start=&stop=&count=&expression=``
* ``GET /api/logs?source=buffer&since=<YYYY-MM-DD.HH:MM:SS>``
* ``GET /api/health``: routing-engine and SPU CPU, memory, load and temperature (the Overview)

Every device read runs on the signed-in operator's own Junos session. ``/api/sessions`` and
``/api/logs`` are rate-limited per endpoint (and per log source); ``/api/logs/sources`` is bounded by
its cache, which also keeps a failed read (denied or unsupported for 60 s, any other failure for
10 s). "Live" in the browser is incremental polling: sessions are re-read with the same device-side
filters; file logs return only lines after the cursor; report and buffer reads move their start
time forward.

RPCs per poll: a sessions poll costs 2 (a summary and the list; 1 when the list is refused), plus
1 unfiltered summary for the gauge at most every 30 s when the poll is filtered. A summary-only read
costs 1 RPC, or 0 when the gauge was read in the last 5 s. A log poll costs 1,
plus the sources refresh: 1 configuration read at most every 60 s and 1 software read at most every
10 min. A health poll costs 2 (routing engine, security monitoring), at most every 5 s per operator.
Junos logs each RPC (UI_NETCONF_CMD), which is why the browser defaults to a 5 s interval for logs.
A session list's reply suggests a wait three times as long as the read took and at least 15 s
(``meta.read_s``, ``meta.suggested_interval_s``), so a slow table is read less often.
At most one session-list RPC is in flight for the whole daemon, across operators and views: another
list waits up to 5 s for that slot and is then answered the busy 429 (``api.list_slot``).
Request parameters are checked before any device read, so a malformed request costs no RPC and no
read slot. A request identical to one this session made within the read floor (another tab) gets that
read's payload (``meta.reused``) instead of a 429; see ``api.reuse_or_wait``.
"""

from __future__ import annotations

import math
import secrets
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Tuple

from jwicket.api import (
    App,
    Json,
    ListBusy,
    SessionBusy,
    _panel_error,
    _session,
    _utc,
    add_read_route,
    busy,
    device_turn,
    list_slot,
    remember,
    reuse_or_wait,
    reused_payload,
    session_lost,
    signin_required,
    throttle_read,
)
from jwicket.auth.sessions import WebSession
from jwicket.junos import facts
from jwicket.junos import health as healthmod
from jwicket.junos import logs as logmod
from jwicket.junos import sessions as sessmod
from jwicket.junos.errors import JunosError, SessionLost
from jwicket.junos.inventory import configuration_root
from jwicket.junos.session import LOGS_FILTER
from jwicket.junos.xmlutil import Element
from jwicket.web.http import Request, Response
from jwicket.web.server import Router

SESSIONS_INTERVAL_S = 1.5
LOGS_INTERVAL_S = 1.5
# Keep a periodic record of continued use without letting frequent polling consume the audit file.
LOG_AUDIT_INTERVAL_S = 60.0
MAX_LOG_AUDIT_MARKS = 128  # keep memory bounded even as configured sources come and go
_LOG_AUDIT_LOCK = threading.Lock()
HEALTH_INTERVAL_S = 5.0
HEALTH_SUGGESTED_S = 10
SUGGESTED_INTERVAL_S = 5
# Session lists are paced by their own cost (Spec 004 5.5). While a list read is running the routing
# engine runs about 54 points busier (SRX4100, 15 December 2026, measured at 100 and about 400 rows),
# so the wait after a read is at least SESSIONS_READ_PACE times as long as the read took: a read is
# then in flight about a quarter of the time, whatever the row count (inferred). SESSIONS_SUGGESTED_S is the
# floor for quick reads, refusals and fixtures.
SESSIONS_SUGGESTED_S = 15
SESSIONS_READ_PACE = 3
GAUGE_TTL_S = 30.0
SOURCES_TTL_S = 60.0
# A failed sources read other than denied/unsupported (a timeout, say) is retried sooner.
SOURCES_FAILED_TTL_S = 10.0
MODEL_TTL_S = 600.0


def _meta(app: App, sess: WebSession, **extra: Any) -> Json:
    return {
        "read_at": _utc(app.wall_clock()),
        "read_as": {"user": sess.user, "backend": sess.backend},
        "fixture": app.fixture,
        "suggested_interval_s": SUGGESTED_INTERVAL_S,
        **extra,
    }


def _cached(app: App, sess: WebSession, key: str, ttl: float) -> Tuple[bool, Any]:
    entry = sess.cache.get(key)
    if entry is not None and app.mono_clock() - entry[0] < ttl:
        return True, entry[1]
    return False, None


def _store(app: App, sess: WebSession, key: str, value: Any) -> None:
    sess.cache[key] = (app.mono_clock(), value)


# --- sessions -------------------------------------------------------------------------------------


def _elapsed_ms(app: App, started: float) -> float:
    return round(max(0.0, app.mono_clock() - started) * 1000, 3)


@contextmanager
def _timed(app: App, timings: Dict[str, float], stage: str) -> Iterator[None]:
    """Record even a failed attempt. A skipped stage has no entry, unlike a fast one."""
    started = app.mono_clock()
    try:
        yield
    finally:
        timings[stage] = _elapsed_ms(app, started)


def _list_response(app: App, payload: Json) -> Response:
    """Each delivery encodes its own JSON, including a cache hit or joined result."""
    started = app.mono_clock()
    response = Response.json(200, payload)
    response.headers.append(("Server-Timing", f"encode;dur={_elapsed_ms(app, started):.3f}"))
    return response


def _summary_reply(sess: WebSession, **kwargs: str) -> Element:
    return sess.device.rpc("get-flow-session-information", summary=True, **kwargs)


_GAUGE = "sessions-gauge"
ROWS_NONE_FILTERS = ("src", "dst", "sport", "dport", "proto", "app", "iface", "limit")


def _store_gauge(app: App, sess: WebSession, gauge: Json) -> Json:
    """The gauge as answered after a fresh read. An ok gauge is kept with the wall time it was read, so
    a later answer from the cache can say how old it is; a failed one is not kept."""
    if gauge.get("status") != "ok":
        return gauge
    stored = {**gauge, "read_at": _utc(app.wall_clock())}
    _store(app, sess, _GAUGE, stored)
    return {**stored, "cached": False}


def _cached_gauge(app: App, sess: WebSession, ttl: float) -> Optional[Json]:
    hit, found = _cached(app, sess, _GAUGE, ttl)
    if not hit:
        return None
    cached: Json = {**found, "cached": True}
    return cached


def sessions(app: App, req: Request) -> Response:
    sess = _session(app, req)
    if sess is None:
        return signin_required(app, req)
    if req.query.get("scope", "root") != "root":
        return Response.error(400, "Sessions for logical and tenant systems are not supported yet (Spec 004).")
    rows_mode = req.query.get("rows", "list")
    if rows_mode not in ("list", "none"):
        return Response.error(400, "rows must be list or none")
    if rows_mode == "none":
        if any((req.query.get(k) or "").strip() for k in ROWS_NONE_FILTERS):
            return Response.error(400, "rows=none reads the table-wide summary only; it takes no filters.")
        return _summary_only(app, sess, req)
    try:
        filters = sessmod.device_filters(req.query)
        limit = sessmod.parse_limit(req.query.get("limit"))
    except sessmod.FilterError as exc:
        return Response.error(400, str(exc))
    key = (tuple(sorted(filters.items())), limit)
    with reuse_or_wait(app, sess, "sessions", key, SESSIONS_INTERVAL_S) as (hit, refusal, joined):
        if hit is not None:
            shared = reused_payload(hit)
            if joined:
                # A waiting tab also observed this list at completion. Mark only its copy so a
                # later cache hit cannot refresh Zone pairs rates with old counters (#160, #161).
                shared["meta"]["joined"] = True
            return _list_response(app, shared)
        if refusal is not None:
            return refusal
        timings: Dict[str, float] = {}
        started = app.mono_clock()
        try:
            gauge, matching, table = _read_table(app, sess, filters, limit, timings)
            timings["read_total"] = _elapsed_ms(app, started)
        except SessionLost as err:
            return session_lost(app, sess, req, err)
        except ListBusy:
            return busy("Another session list is still running. Try again shortly.")
        except SessionBusy:
            return busy()

        # One audit line per change of filters or outcome, not one per poll (a 5 s poll would otherwise
        # rotate the audit history away within hours).
        filter_text = " ".join(f"{k}={v}" for k, v in filters.items())
        mark = f"{filter_text}|{table['status']}"
        if sess.audit_marks.get("sessions") != mark:
            sess.audit_marks["sessions"] = mark
            app.audit.record(
                "read_sessions", user=sess.user, source=req.client,
                filters=filter_text, rows=len(table.get("rows") or []), status=table["status"],
            )
        # The original read owns the ID, timings and pace. A joined delivery or cache hit reuses them all.
        read_s = round(timings["read_total"] / 1000, 3)
        payload: Json = {
            "meta": _meta(app, sess, device_filters=filters, limit=limit, min_interval_s=SESSIONS_INTERVAL_S,
                          max_listed=sessmod.MAX_UNFILTERED, rows="list", sample_id=secrets.token_hex(16),
                          timing_ms=timings, read_s=read_s, suggested_interval_s=sessions_interval_s(read_s)),
            "summary": gauge,
            "matching": matching,
            "sessions": table,
        }
        remember(app, sess, "sessions", key, started, payload)
    return _list_response(app, payload)


def sessions_interval_s(read_s: float) -> int:
    """The wait to suggest after a session list read that took ``read_s`` seconds, in whole seconds:
    ``SESSIONS_READ_PACE`` times the read, and never under ``SESSIONS_SUGGESTED_S``. The read time runs
    from the counted summary to the end of the list, including any wait for the daemon's list slot,
    so another operator's list also lengthens the wait."""
    # The millisecond allowance keeps float error from adding a second (3 x 23.0000000001 is 69).
    return max(SESSIONS_SUGGESTED_S, int(math.ceil(SESSIONS_READ_PACE * max(0.0, read_s) - 0.001)))


def _read_table(
    app: App, sess: WebSession, filters: Dict[str, str], limit: int, timings: Dict[str, float]
) -> Tuple[Json, Any, Json]:
    """(gauge, matching, sessions panel) for one list request. RPC times include PyEZ XML handling."""
    kwargs = sessmod.rpc_kwargs(filters)
    gauge: Json
    table: Json
    with device_turn(sess):
        # 1. How many sessions match: a (filtered) summary, which is cheap for the device.
        try:
            with _timed(app, timings, "summary_rpc"):
                summary_reply = _summary_reply(sess, **kwargs)
            counted = sessmod.parse_summary(summary_reply)
        except SessionLost:
            raise
        except JunosError as err:
            counted = _panel_error(err, "session summary")
        # 2. The table-wide gauge (active of max): the same reply when unfiltered, else cached.
        if not filters:
            gauge = _store_gauge(app, sess, counted)
        else:
            cached_gauge = _cached_gauge(app, sess, GAUGE_TTL_S)
            if cached_gauge is not None:
                gauge = cached_gauge
            else:
                try:
                    with _timed(app, timings, "gauge_rpc"):
                        gauge_reply = _summary_reply(sess)
                    gauge = _store_gauge(app, sess, sessmod.parse_summary(gauge_reply))
                except SessionLost:
                    raise
                except JunosError as err:
                    gauge = _panel_error(err, "session summary (gauge)")
        matching = counted.get("matching")
        if matching is None and not filters:
            matching = counted.get("active")
        # 3. Rows, only when the match count is known to be safe to pull through the routing
        # engine. The guard fails closed: no count, no list.
        refusal = _guard(counted, gauge, matching, filters)
    if refusal is not None:
        return gauge, matching, refusal
    # The list waits for the daemon's one list slot without holding this operator's device session,
    # so their health, summary and log reads are not queued behind another operator's list (#145).
    # Locks are always taken slot first, then session; no path takes them the other way round.
    waiting = app.mono_clock()
    with list_slot(app):
        timings["list_wait"] = _elapsed_ms(app, waiting)
        with device_turn(sess):
            try:
                with _timed(app, timings, "list_rpc"):
                    reply = sess.device.rpc("get-flow-session-information", **kwargs)
                with _timed(app, timings, "normalize"):
                    table = sessmod.parse_sessions(reply, limit)
            except SessionLost:
                raise
            except JunosError as err:
                table = {**_panel_error(err, "session list"), "rows": []}
    return gauge, matching, table


def _summary_only(app: App, sess: WebSession, req: Request) -> Response:
    """``rows=none``: the table-wide summary for gauges, no list. 1 RPC, or 0 when the gauge was read
    within SUGGESTED_INTERVAL_S. Its own read bucket, so it never makes a Sessions poll answer 429."""
    bucket = "sessions-summary"
    key = ()
    with reuse_or_wait(app, sess, bucket, key, SESSIONS_INTERVAL_S) as (hit, refusal, _):
        if hit is not None:
            return Response.json(200, reused_payload(hit))
        if refusal is not None:
            return refusal
        started = app.mono_clock()
        summary: Json
        cached_gauge = _cached_gauge(app, sess, SUGGESTED_INTERVAL_S)
        if cached_gauge is not None:
            summary = cached_gauge
        else:
            try:
                with device_turn(sess):
                    try:
                        summary = _store_gauge(app, sess, sessmod.parse_summary(_summary_reply(sess)))
                    except SessionLost:
                        raise
                    except JunosError as err:
                        summary = _panel_error(err, "session summary (gauge)")
            except SessionLost as err:
                return session_lost(app, sess, req, err)
            except SessionBusy:
                return busy()
        active = summary.get("active")
        mark = str(summary.get("status"))
        if sess.audit_marks.get(bucket) != mark:
            sess.audit_marks[bucket] = mark
            app.audit.record("read_sessions", user=sess.user, source=req.client, filters="summary-only", rows=0,
                             status=summary.get("status"))
        payload: Json = {
            "meta": _meta(app, sess, device_filters={}, limit=sessmod.DEFAULT_LIMIT, min_interval_s=SESSIONS_INTERVAL_S,
                          max_listed=sessmod.MAX_UNFILTERED, rows="none"),
            "summary": summary,
            "matching": active if isinstance(active, int) else None,
            "sessions": {"status": "not-requested", "rows": []},
        }
        remember(app, sess, bucket, key, started, payload)
    return Response.json(200, payload)


def _guard(counted: Json, gauge: Json, matching: Any, filters: Dict[str, str]) -> Optional[Json]:
    """The sessions panel to answer instead of listing, or None when listing is safe."""
    limit = sessmod.MAX_UNFILTERED
    filtered = bool(filters)
    if counted.get("status") in ("denied", "unsupported"):
        if filtered and gauge.get("status") == "ok":
            # The device reads the whole table but not this filtered read. Whether an invalid filter
            # value makes Junos answer "syntax error" (classified unsupported) is inferred, which is
            # why this is said only for filtered requests.
            pairs = ", ".join(f"{k}={v}" for k, v in filters.items())
            return {
                "status": "filter-rejected",
                "summary_status": counted["status"],
                "filters": dict(filters),
                "message": (
                    f"The device did not accept the filtered read ({pairs}) although it reads the whole table. "
                    "Remove the device filters, or filter in the browser instead."
                ),
                "rows": [],
            }
        # The list is the same RPC at the same privilege: it would fare no better.
        return {"status": counted["status"], "message": counted.get("message"), "rows": []}
    if isinstance(matching, int):
        if matching <= limit:
            return None
        return {
            "status": "refused",
            "reason": "over-limit",
            "max_listed": limit,
            "message": (
                f"{matching:,} sessions match. J-Wicket lists at most {limit:,} at a time, because the "
                "device sends every listed session from the data plane to the routing engine. Narrow the "
                "source, destination, port, protocol, application or interface."
            ),
            "rows": [],
        }
    # The match count is unknown. Every match is an active session, so a known active count at or
    # under the limit still makes listing safe.
    active = gauge.get("active") if filtered and gauge.get("status") == "ok" else None
    if isinstance(active, int) and active <= limit:
        return None
    extra: Json
    if counted.get("status") != "ok":
        # Transient: a timeout (kind "failed") or another failure of the counted summary.
        why = f"the session summary failed: {counted.get('message') or 'no reason given'}"
        extra = {"reason": "summary-failed", "summary_status": counted.get("status")}
    elif isinstance(active, int):
        # The filtered summary has no count and the table is too big to bound the match.
        why = f"the filtered summary had no count, and {active:,} sessions are active"
        extra = {"reason": "no-count-over-limit", "active": active}
    else:
        # The summary has no usable count and no gauge bounds it: permanent for this reply format.
        why = "the session summary had no count"
        extra = {"reason": "no-count"}
    return {
        "status": "count-unknown",
        **extra,
        "max_listed": limit,
        "message": (
            f"J-Wicket did not list sessions because it could not tell how many match ({why}). Listing "
            "sends every matching session from the data plane to the routing engine, so J-Wicket lists "
            f"only when at most {limit:,} match. Try again, or narrow the filters."
        ),
        "rows": [],
    }


# --- logs -----------------------------------------------------------------------------------------


def _model(app: App, sess: WebSession) -> Tuple[Optional[str], Optional[str]]:
    """(model, release) from get-software-information, cached for MODEL_TTL_S (a failure too)."""
    hit, found = _cached(app, sess, "model", MODEL_TTL_S)
    if not hit:
        try:
            info = facts.software(sess.device.rpc("get-software-information"))
            found = (info.get("model"), info.get("version"))
        except SessionLost:
            raise
        except JunosError:
            found = (None, None)
        _store(app, sess, "model", found)
    model, version = found
    return (model if isinstance(model, str) else None, version if isinstance(version, str) else None)


_FAILED_KEY = "log-sources-failed"


def _cached_failure(app: App, sess: WebSession) -> Optional[JunosError]:
    entry = sess.cache.get(_FAILED_KEY)
    if entry is None:
        return None
    stored_at, (cls, text, public) = entry
    ttl = SOURCES_TTL_S if cls.kind in ("denied", "unsupported") else SOURCES_FAILED_TTL_S
    if app.mono_clock() - stored_at >= ttl:
        return None
    err: JunosError = cls(text, public)
    err.from_cache = True  # type: ignore[attr-defined]  # logged when it happened, not again
    return err


def _log_sources(app: App, sess: WebSession) -> Json:
    """What the configuration says about where logs are. A success is cached for SOURCES_TTL_S; a
    failure is cached too (denied or unsupported for SOURCES_TTL_S, anything else for
    SOURCES_FAILED_TTL_S) and raised again from the cache, so a class that cannot read the log
    configuration does not send a configuration read with every request. SessionLost is never cached."""

    def from_cache() -> Optional[Json]:
        hit, found = _cached(app, sess, "log-sources", SOURCES_TTL_S)
        if hit:
            cached: Json = found
            return cached
        failure = _cached_failure(app, sess)
        if failure is not None:
            raise failure
        return None

    found = from_cache()
    if found is not None:
        return found
    with device_turn(sess):
        found = from_cache()  # another request may have read them while this one waited
        if found is not None:
            return found
        try:
            model, version = _model(app, sess)
            config = configuration_root(sess.device.get_configuration(LOGS_FILTER))
        except SessionLost:
            raise
        except JunosError as err:
            sess.cache[_FAILED_KEY] = (app.mono_clock(), (type(err), str(err), err.public))
            raise
    result = logmod.sources(config, model, version)
    _store(app, sess, "log-sources", result)
    sess.cache.pop(_FAILED_KEY, None)
    return result


def log_sources(app: App, req: Request) -> Response:
    sess = _session(app, req)
    if sess is None:
        return signin_required(app, req)
    try:
        found = _log_sources(app, sess)
    except SessionLost as err:
        return session_lost(app, sess, req, err)
    except SessionBusy:
        return busy()
    except JunosError as err:
        found = _panel_error(err, "log sources")
    return Response.json(200, {"meta": _meta(app, sess), "sources": found})


def _parse_log_request(req: Request) -> Tuple[str, Json]:
    """The source and every parameter, checked before anything is read from the device. Whether a
    ``file:<name>`` source is a configured file is checked later, against the sources read."""
    source = req.query.get("source") or f"file:{req.query.get('file', 'messages')}"
    if source.startswith("file:"):
        if not logmod.valid_file_name(source[len("file:"):]):
            raise logmod.LogQueryError("unknown log file")
        if any(key in req.query for key in ("start", "stop", "since")):
            raise logmod.LogQueryError("file logs use a cursor, not start, stop or since")
        return source, {
            "cursor": logmod.parse_cursor(req.query.get("cursor")),
            "want": logmod.parse_lines(req.query.get("lines")),
            "contains": logmod.parse_terms(req.query.get("contains"), "contains"),
            "exclude": logmod.parse_terms(req.query.get("exclude"), "exclude"),
        }
    if source == "report":
        kind = req.query.get("type", "session-all")
        if kind not in logmod.REPORT_TYPES:
            raise logmod.LogQueryError("unknown report type")
        return source, {
            "type": kind,
            "count": logmod.parse_lines(req.query.get("count")),
            "start": logmod.parse_report_time(req.query.get("start"), "start"),
            "stop": logmod.parse_report_time(req.query.get("stop"), "stop"),
            "expression": logmod.parse_expression(req.query.get("expression")),
        }
    if source == "buffer":
        return source, {"since": logmod.parse_buffer_time(req.query.get("since"))}
    raise logmod.LogQueryError("unknown log source")


def _read_file(sess: WebSession, name: str) -> List[str]:
    """The cleaned lines of ``show log <name>``: what a reused read keeps (each request tails them with
    its own cursor, line count and terms)."""
    with device_turn(sess):
        reply = sess.device.rpc("get-log", filename=name)
    return logmod.clean_file_reply(reply)


def _tail(lines: List[str], params: Json) -> Json:
    return {
        "status": "ok",
        **logmod.tail(
            lines, cursor=params["cursor"], want=params["want"], contains=params["contains"],
            exclude=params["exclude"],
        ),
    }


def _read_report(sess: WebSession, params: Json) -> Json:
    """``show security log report in-detail <type>``. Without a start time the newest records are
    wanted, so ``descending`` is sent (the detail RPCs have that leaf and no ``ascending``, which
    suggests oldest-first by default; inferred, confirmed by Q-LOG-01) and the lines are put back in
    time order. With a start time (live polls) the device's default order is kept."""
    kind = params["type"]
    rpc: Json = {"count": str(params["count"])}
    if params["start"]:
        rpc["start_time"] = params["start"]
    else:
        rpc["descending"] = True
    if params["stop"]:
        rpc["stop_time"] = params["stop"]
    if params["expression"]:
        rpc["expression"] = params["expression"]
    with device_turn(sess):
        reply = sess.device.rpc(f"get-sec-log-report-detail-{kind}", **rpc)
    lines = logmod.report_lines(reply)
    if not params["start"]:
        lines.reverse()
    return {"status": "ok", "lines": lines[-logmod.MAX_LINES:], "type": kind, "cursor": None, "reset": False}


def _read_buffer(sess: WebSession, params: Json) -> Json:
    since = params["since"]
    rpc = {"newer_than": since} if since else {}
    with device_turn(sess):
        reply = sess.device.rpc("get-security-log-information", **rpc)
    return {"status": "ok", "cursor": None, "reset": False, **logmod.buffer_events(reply)}


def _file_source(source: str, files: List[Json]) -> Optional[Json]:
    """The configured file a ``file:<name>`` source names, None for report/buffer, else an error."""
    if source.startswith("file:"):
        name = logmod.validate_file(source[len("file:"):], files)
        return next((f for f in files if f["name"] == name), None)
    if source not in ("report", "buffer"):
        raise logmod.LogQueryError("unknown log source")
    return None


def _log_key(source: str, info: Optional[Json], params: Json) -> Any:
    """What makes two log reads the same read (B-8): the file, the report query, or the buffer start."""
    if info is not None:
        return info["name"]
    if source == "report":
        return (params["type"], params["count"], params["start"], params["stop"], params["expression"])
    return params["since"]


def _record_log_read(
    app: App, sess: WebSession, req: Request, source: str, status: str, report_type: Optional[str]
) -> None:
    """Audit the first fresh read, outcome changes, and continued use of a validated source.

    A requested cursor or time window is never evidence that a previous read was audited. Keep a
    bounded number of marks (one for each validated source), not one for every request parameter.
    """
    now = app.mono_clock()
    key = f"report:{report_type}" if report_type is not None else source
    with _LOG_AUDIT_LOCK:
        previous = sess.log_audit.get(key)
        if previous is not None and previous[:2] == (req.client, status) and now - previous[2] < LOG_AUDIT_INTERVAL_S:
            return
        if previous is None and len(sess.log_audit) >= MAX_LOG_AUDIT_MARKS:
            oldest = min(sess.log_audit, key=lambda src: sess.log_audit[src][2])
            del sess.log_audit[oldest]
        sess.log_audit[key] = (req.client, status, now)
    extra = {} if report_type is None else {"report_type": report_type}
    app.audit.record("read_log", user=sess.user, source=req.client, log=source, status=status, **extra)


def log_lines(app: App, req: Request) -> Response:
    sess = _session(app, req)
    if sess is None:
        return signin_required(app, req)
    # 1. Syntax: costs nothing on the device and uses no read slot.
    try:
        source, params = _parse_log_request(req)
    except logmod.LogQueryError as exc:
        return Response.error(400, str(exc))
    # 2. Where logs are (cached, including a failure).
    try:
        found = _log_sources(app, sess)
    except SessionLost as err:
        return session_lost(app, sess, req, err)
    except SessionBusy:
        return busy()
    except JunosError as err:
        # One bucket for every source while the sources cannot be read, so the slot keys stay bounded.
        limited = throttle_read(app, sess, "logs:sources", LOGS_INTERVAL_S)
        if limited is not None:
            return limited
        empty = {**_panel_error(err, "log sources"), "lines": []}
        return Response.json(200, {"meta": _meta(app, sess, source=source), "log": empty})
    # 3. Membership: a file must be configured. Read slots are keyed only by known sources.
    try:
        info = _file_source(source, found.get("files") or [])
    except logmod.LogQueryError as exc:
        return Response.error(400, str(exc))
    meta_extra: Json = {
        "source": source, "min_interval_s": LOGS_INTERVAL_S,
        "structured_data": bool(info and info.get("structured_data")), "self_noise": logmod.SELF_NOISE,
    }
    bucket = f"logs:{source}"
    key = _log_key(source, info, params)
    stored: Optional[Json]
    # 4. The same read this session made a moment ago (another tab): answer from it, no device turn.
    body: Json
    report = next((d for d in found.get("databases") or [] if d.get("id") == "report"), None)
    try:
        with reuse_or_wait(app, sess, bucket, key, LOGS_INTERVAL_S) as (stored, refusal, _):
            if stored is not None:
                again: Json = _tail(stored["lines"], params) if "lines" in stored else stored["body"]
                meta = _meta(app, sess, **meta_extra, read_at=stored["read_at"], reused=True)
                return Response.json(200, {"meta": meta, "log": again})
            if refusal is not None:
                return refusal
            started = app.mono_clock()
            lines: Optional[List[str]] = None
            try:
                if info is not None:
                    lines = _read_file(sess, info["name"])
                    body = _tail(lines, params)
                elif source == "report" and report is not None and report.get("supported") is False:
                    # The in-detail report queries do not exist on this release: say so without asking.
                    body = {"status": "unsupported", "message": report.get("note"), "lines": []}
                elif source == "report":
                    body = _read_report(sess, params)
                else:
                    body = _read_buffer(sess, params)
            except SessionLost:
                raise
            except JunosError as err:
                lines = None
                body = {**_panel_error(err, f"log read {source}"), "lines": []}
            read_at = _utc(app.wall_clock())
            _record_log_read(app, sess, req, source, body["status"], params.get("type"))
            # A panel error is kept like any answer, so the same failure is not asked again at once.
            remember(app, sess, bucket, key, started,
                     {"read_at": read_at, "lines": lines} if lines is not None else {"read_at": read_at, "body": body})
    except SessionLost as err:
        return session_lost(app, sess, req, err)
    except SessionBusy:
        return busy()

    return Response.json(200, {"meta": _meta(app, sess, **meta_extra, read_at=read_at), "log": body})


# --- health ---------------------------------------------------------------------------------------


def health(app: App, req: Request) -> Response:
    """Routing-engine and SPU health. Each part fails on its own: a class that may not run one RPC
    still sees the other, and the panel says which part is denied."""
    sess = _session(app, req)
    if sess is None:
        return signin_required(app, req)
    limited = throttle_read(app, sess, "health", HEALTH_INTERVAL_S)
    if limited is not None:
        return limited
    parts: Json = {}
    try:
        with device_turn(sess):
            for key, rpc, parse, what in (
                ("route_engine", "get-route-engine-information", healthmod.route_engines, "routing-engine health"),
                ("spu", "get-performance-summary-information", healthmod.spus, "SPU health"),
            ):
                try:
                    parts[key] = parse(sess.device.rpc(rpc))
                except SessionLost:
                    raise
                except JunosError as err:
                    parts[key] = _panel_error(err, what)
    except SessionLost as err:
        return session_lost(app, sess, req, err)
    except SessionBusy:
        return busy()

    mark = f"{parts['route_engine']['status']}|{parts['spu']['status']}"
    if sess.audit_marks.get("health") != mark:  # one line per change of outcome, not per poll
        sess.audit_marks["health"] = mark
        app.audit.record(
            "read_health", user=sess.user, source=req.client,
            route_engine=parts["route_engine"]["status"], spu=parts["spu"]["status"],
        )
    meta = _meta(app, sess, min_interval_s=HEALTH_INTERVAL_S)
    meta["suggested_interval_s"] = HEALTH_SUGGESTED_S
    return Response.json(200, {"meta": meta, **parts})


def register(router: Router, app: App) -> None:
    add_read_route(router, "/api/sessions", app, sessions)
    add_read_route(router, "/api/logs/sources", app, log_sources)
    add_read_route(router, "/api/logs", app, log_lines)
    add_read_route(router, "/api/health", app, health)
