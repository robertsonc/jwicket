"""Browser sessions, each bound to one device session.

* The browser holds a random token in an HttpOnly cookie; the server keeps only its SHA-256.
* Idle and absolute timeouts; a hard cap on concurrent sessions (small routing engines, and every
  session holds a NETCONF session on the device). When the cap is reached, sign-in is refused.
* A per-person limit (``max_per_user``, setting default 2): a new sign-in by the same Junos user beyond
  the limit closes that user's oldest session, so one account cannot hold every slot. The default is 2,
  not 1, so that one person in two browsers, or two engineers sharing an account, do not keep signing
  each other out. User names are compared
  case-insensitively, because RADIUS or TACACS+ may accept case variants of one name. The caller
  decides which sessions have a person behind them: the lab-token backend's sessions all carry the
  daemon account's name, so they are not limited this way. Distinct accounts can still fill the cap.
* Ending a session for any reason closes its device session.
* Idle time is counted from the last *foreground* request: ``get(token, touch=False)`` (a background
  poll) checks expiry but does not refresh ``last_seen``. That can only shorten a session, never
  lengthen it.
* Why a session ended is kept as a small tombstone (the reason and the time, keyed by the token's
  digest), so a later request with the same cookie can be told why. Tombstones are bounded
  (``max(64, 4 * max_sessions)`` entries, pruned after ``absolute_s``), hold no user name, source,
  CSRF token, token or device data, and never authenticate anything. Beside each, the store keeps a
  keyed digest of the signing-in peer (below), under a random key made with the store, to compare
  a later request's peer with; the address cannot be read back from it.
* A session is bound to the peer it signed in from (owner decision, 2026-12-09; architecture section
  15, gap 8): the TCP peer's IPv4 address, or its IPv6 /64, as ``peer.peer_key`` canonicalises them,
  never a request header. ``get``, ``remove`` and ``ended`` require the presenting request's
  ``client``; it has no default, so a call that leaves it out is an error, not an unchecked lookup.
  From another peer the token is treated as unknown: ``get`` and ``remove`` return None and leave the
  session as it is (a replayer can neither use it, refresh it nor end it), and ``ended`` returns None
  (a replayer is not told why or when the session ended). Each such presentation is reported to
  ``on_other_address`` with the presenting client. One exception: ``remove(..., user_key=...)`` for
  a new sign-in by the same Junos user (the per-person key) ends that user's earlier session from any
  peer, so an operator whose address changed and who signs in again does not leave it behind.
  ``client=ANY_PEER`` skips the check; it is for callers that hold no request (tests of the store),
  and ``tests/test_session_binding.py`` checks that the daemon never passes it. An operator whose
  address changes mid-session signs in again.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from jwicket.junos.session import DeviceSession
from jwicket.peer import peer_key

LOG = logging.getLogger("jwicket.sessions")


class SessionLimit(Exception):
    """Too many people are signed in. Carries counts and bounds only: no other user's name or source.

    ``slot_free_by_s`` is a guaranteed bound (the absolute limit cannot be extended, though another
    sign-in may take the slot first); ``slot_may_free_in_s`` is when a session would end if its user did
    nothing more (idle or absolute, whichever comes first)."""

    def __init__(self, message: str, *, open_count: int, max_sessions: int, slot_free_by_s: int,
                 slot_may_free_in_s: int) -> None:
        super().__init__(message)
        self.open_count = open_count
        self.max_sessions = max_sessions
        self.slot_free_by_s = slot_free_by_s
        self.slot_may_free_in_s = slot_may_free_in_s


# Why a session ended. Tombstones are written for the first four; "shutdown" and "new-sign-in" are
# reported to ``on_end`` only (after a shutdown the memory is gone, and a new sign-in in the same
# browser overwrites the cookie).
END_REASONS = ("replaced", "idle", "absolute", "signed-out", "session-lost", "shutdown", "new-sign-in")
_NO_TOMBSTONE = frozenset({"shutdown", "new-sign-in"})
MIN_TOMBSTONES = 64


@dataclass(frozen=True)
class Ended:
    """A tombstone: why the session behind a cookie ended, and when (wall clock). Nothing else."""

    reason: str
    at_wall: float


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AnyPeer:
    """The type of ``ANY_PEER``."""

    def __repr__(self) -> str:
        return "ANY_PEER"


# ``client=ANY_PEER`` skips the peer check, for callers that hold no request (tests of the store). It
# is a value of its own, not None, so that neither a forgotten argument nor a missing address skips it.
ANY_PEER = AnyPeer()
Peer = Union[str, AnyPeer]


@dataclass
class PendingRead:
    """A single device read and the result for its waiting tab, independent of cache lifetime."""

    started_at: float
    done: threading.Event = field(default_factory=threading.Event)
    value: Any = field(default=None, repr=False)


@dataclass
class WebSession:
    key: str
    user: str
    backend: str
    device: DeviceSession
    csrf: str
    source: str
    created: float
    last_seen: float
    # Wall-clock time of the sign-in, for display only (expiry uses the monotonic ``created``).
    created_wall: float = 0.0
    # Per-endpoint time of the last device read, for read-rate limits.
    last_read: Dict[str, float] = field(default_factory=dict)
    # Small per-session cache (for example discovered log files), keyed by name: (stored at, value).
    cache: Dict[str, Tuple[float, Any]] = field(default_factory=dict, repr=False)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    # The per-person limit's key (normalised user name), or None when the session is not limited.
    user_key: Optional[str] = None
    # Monotonic time of this session's last /api/health read whose routing-engine RPC succeeded
    # (Spec 004 open question 15, owner-decided 2026-12-24: pressure detail stays per-session).
    re_health_ok_at: Optional[float] = None
    # What was last written to the audit trail per kind of read, so repeated polls are not recorded.
    audit_marks: Dict[str, str] = field(default_factory=dict, repr=False)
    # Deduplication marks per validated log source: (last audited peer, status, monotonic time).
    log_audit: Dict[str, Tuple[str, str, float]] = field(default_factory=dict, repr=False)
    # B-8: the last read per bucket, (key, monotonic time the read began, payload), so this session's
    # other tabs asking the same thing within the read floor get it instead of a 429. One value per
    # bucket, never shared across sessions, dropped with the session.
    reuse: Dict[str, Tuple[Any, float, Any]] = field(default_factory=dict, repr=False)
    # Guard admission and handoff separately from the device lock. A waiting tab must be able to
    # join during the RPC, and different queries can overlap while waiting for a device turn.
    reuse_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    reuse_closed: bool = field(default=False, repr=False)
    inflight: Dict[Tuple[str, Any], PendingRead] = field(default_factory=dict, repr=False)
    # How many requests wait for the read in flight, per bucket (api.MAX_REUSE_WAITERS).
    reuse_waiters: Dict[str, int] = field(default_factory=dict, repr=False)


class SessionStore:
    def __init__(
        self,
        *,
        idle_s: int,
        absolute_s: int,
        max_sessions: int,
        max_per_user: int = 2,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        on_end: Optional[Callable[[WebSession, str], None]] = None,
        on_other_address: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._idle = idle_s
        self._absolute = absolute_s
        self._max = max_sessions
        self._per_user = max(1, max_per_user)
        self._clock = clock
        self._wall = wall_clock
        # Called after a session's device session is closed, outside the store lock, for every end.
        self.on_end = on_end
        # Called with the presenting client, outside the store lock, when a known token (a live
        # session's, or a tombstone's) is presented from another peer than it signed in from.
        self.on_other_address = on_other_address
        self._lock = threading.Lock()
        self._sessions: Dict[str, WebSession] = {}
        # token digest -> (tombstone, keyed digest of the peer the session signed in from)
        self._ended: OrderedDict[str, Tuple[Ended, str]] = OrderedDict()
        self._ended_cap = max(MIN_TOMBSTONES, 4 * max_sessions)
        self._mark_key = secrets.token_bytes(32)

    @property
    def idle_s(self) -> int:
        return self._idle

    @property
    def absolute_s(self) -> int:
        return self._absolute

    @property
    def max_per_user(self) -> int:
        return self._per_user

    def _expired(self, sess: WebSession, now: float) -> Optional[str]:
        """None while the session is valid, else which limit ended it: "idle" or "absolute". When both
        have passed, the one whose deadline came first."""
        idle_end = sess.last_seen + self._idle
        absolute_end = sess.created + self._absolute
        idle = now - sess.last_seen > self._idle
        absolute = now - sess.created > self._absolute
        if idle and absolute:
            return "absolute" if absolute_end < idle_end else "idle"
        if idle:
            return "idle"
        if absolute:
            return "absolute"
        return None

    # --- the peer a session is bound to ---

    @staticmethod
    def _presenting(client: object) -> Optional[str]:
        """The presenting request's address, or None for ``ANY_PEER``. Anything else (None, say) is a
        TypeError: no value but ``ANY_PEER`` skips the check. ``get``, ``remove`` and ``ended`` call it
        before looking at the token, so a wrong ``client`` is an error even when no session matches."""
        if isinstance(client, AnyPeer):
            return None
        if not isinstance(client, str):
            raise TypeError(f"client must be the request's address or ANY_PEER, not {type(client).__name__}")
        return client

    def _other_peer(self, source: str, client: Peer) -> Optional[str]:
        """``client`` when it is another peer than ``source`` (another IPv4 address or another IPv6
        /64; an IPv4-mapped IPv6 address is the IPv4 address it maps), else None. None for
        ``ANY_PEER``."""
        presenting = self._presenting(client)
        if presenting is None or peer_key(presenting) == peer_key(source):
            return None
        return presenting

    def _peer_mark(self, source: str) -> str:
        """A keyed digest of the peer, kept beside a tombstone in place of the address."""
        return hmac.new(self._mark_key, peer_key(source).encode("utf-8", "replace"), hashlib.sha256).hexdigest()

    def _other_address(self, client: str) -> None:
        """Report a known token presented from another peer (call without self._lock held)."""
        if self.on_other_address is None:
            return
        try:
            self.on_other_address(client)
        except Exception as exc:  # noqa: BLE001 - a failing hook (the audit trail) must not break the store
            LOG.warning("other-address hook failed: %r", exc)

    # --- tombstones (call with self._lock held) ---

    def _bury(self, sess: WebSession, reason: str) -> None:
        if reason in _NO_TOMBSTONE:
            return
        now = self._wall()
        self._ended.pop(sess.key, None)
        self._ended[sess.key] = (Ended(reason=reason, at_wall=now), self._peer_mark(sess.source))
        while self._ended:
            oldest_key, (oldest, _mark) = next(iter(self._ended.items()))
            if len(self._ended) > self._ended_cap or now - oldest.at_wall > self._absolute:
                del self._ended[oldest_key]
            else:
                break

    def ended(self, token: Optional[str], *, client: Peer) -> Optional[Ended]:
        """Why the session behind ``token`` ended, if this store remembers. Never authenticates. None
        also when ``client`` is another peer than the session signed in from."""
        presenting = self._presenting(client)
        if not token:
            return None
        with self._lock:
            found = self._ended.get(_digest(token))
        if found is None or self._wall() - found[0].at_wall > self._absolute:
            return None
        tombstone, mark = found
        if presenting is not None and not hmac.compare_digest(self._peer_mark(presenting), mark):
            self._other_address(presenting)
            return None
        return tombstone

    def tombstones(self) -> int:
        with self._lock:
            return len(self._ended)

    # --- sessions ---

    def _limit(self, now: float) -> SessionLimit:
        """The refusal at the cap, with bounds computed from the sessions held (lock held)."""
        open_now = list(self._sessions.values())
        free_by = min((s.created + self._absolute - now for s in open_now), default=0.0)
        may_free = min((min(s.last_seen + self._idle, s.created + self._absolute) - now for s in open_now),
                       default=0.0)
        return SessionLimit(
            f"{len(open_now)} sessions open, limit {self._max}",
            open_count=len(open_now),
            max_sessions=self._max,
            slot_free_by_s=max(0, math.ceil(free_by)),
            slot_may_free_in_s=max(0, math.ceil(may_free)),
        )

    def create(
        self,
        *,
        user: str,
        backend: str,
        device: DeviceSession,
        source: str,
        user_key: Optional[str] = None,
        replaced: Optional[List[WebSession]] = None,
    ) -> Tuple[str, WebSession]:
        """Open a session. With ``user_key``, that user's oldest sessions beyond ``max_per_user - 1``
        are closed first (and appended to ``replaced``); without it only the overall cap applies."""
        expired = self.reap()
        del expired
        now = self._clock()
        token = secrets.token_urlsafe(32)
        sess = WebSession(
            key=_digest(token),
            user=user,
            backend=backend,
            device=device,
            csrf=secrets.token_urlsafe(32),
            source=source,
            created=now,
            last_seen=now,
            created_wall=self._wall(),
            user_key=user_key,
        )
        evicted: List[WebSession] = []
        refusal: Optional[SessionLimit] = None
        with self._lock:
            if user_key is not None:
                mine = sorted((s for s in self._sessions.values() if s.user_key == user_key), key=lambda s: s.created)
                while len(mine) >= self._per_user:
                    old = mine.pop(0)
                    del self._sessions[old.key]
                    self._bury(old, "replaced")
                    evicted.append(old)
            if len(self._sessions) >= self._max:
                refusal = self._limit(now)
            else:
                self._sessions[sess.key] = sess
        for old in evicted:
            self._end(old, "replaced", "replaced by a new sign-in for the same user")
        if replaced is not None:
            replaced.extend(evicted)
        if refusal is not None:
            raise refusal
        return token, sess

    def get(self, token: Optional[str], *, client: Peer, touch: bool = True) -> Optional[WebSession]:
        """The live session for ``token``, or None. An expired session is ended here whatever ``touch``
        says; ``touch=False`` (a background request) leaves the idle clock where it was. From another
        peer than the session signed in from (``client``), None, and the session is left as it is:
        not refreshed, and not ended even when it has expired (the reaper ends it)."""
        self._presenting(client)  # a wrong client is an error whether or not the token matches
        if not token:
            return None
        key = _digest(token)
        now = self._clock()
        stale: Optional[WebSession] = None
        why: Optional[str] = None
        with self._lock:
            sess = self._sessions.get(key)
            if sess is None:
                return None
            other = self._other_peer(sess.source, client)
            if other is None:
                why = self._expired(sess, now)
                if why is not None:
                    stale = self._sessions.pop(key)
                    self._bury(stale, why)
                elif touch:
                    sess.last_seen = now
        if other is not None:
            self._other_address(other)
            return None
        if stale is not None:
            self._end(stale, why or "idle", "expired")
            return None
        return sess

    def remove(
        self, token: Optional[str], *, client: Peer, reason: str = "signed-out", user_key: Optional[str] = None
    ) -> Optional[WebSession]:
        """End the session for ``token``: "signed-out" (the default, a tombstone is kept) or
        "new-sign-in" (the browser signs in again and gets a new cookie; no tombstone). From another
        peer than the session signed in from (``client``), None, and the session stays live, unless
        ``user_key`` is the session's own per-person key: the same Junos user, whose address changed,
        signing in again in that browser. That ends the earlier session from any peer. It takes that
        account's password, which gives everything the session gives. While a slot is free, two
        sign-ins by that account would end the session anyway at the default per-person limit; when
        every slot is taken and the account holds fewer sessions than that limit, both are refused
        (``SessionLimit``) and the session survives, so only this path, with the cookie and the
        password, ends it and frees its slot for the new sign-in. Sessions without a per-person key
        (the lab token's) never match."""
        self._presenting(client)  # a wrong client is an error whether or not the token matches
        if not token:
            return None
        key = _digest(token)
        other: Optional[str] = None
        with self._lock:
            sess = self._sessions.get(key)
            if sess is not None:
                other = self._other_peer(sess.source, client)
                if other is not None and user_key is not None and sess.user_key == user_key:
                    other = None  # the same Junos user, signing in again from a new address
            if sess is not None and other is None:
                del self._sessions[key]
                self._bury(sess, reason)
        if other is not None:
            self._other_address(other)
            return None
        if sess is not None:
            self._end(sess, reason, "signed out" if reason == "signed-out" else reason)
        return sess

    def drop(self, sess: WebSession, reason: str) -> None:
        """End a session whose device session was lost. ``reason`` is for the diagnostic log; the
        tombstone and ``on_end`` reason is always "session-lost"."""
        with self._lock:
            removed = self._sessions.pop(sess.key, None)
            if removed is not None:
                self._bury(removed, "session-lost")
        if removed is not None:
            self._end(removed, "session-lost", reason)

    def reap(self) -> List[WebSession]:
        now = self._clock()
        ended: List[Tuple[WebSession, str]] = []
        with self._lock:
            for sess in list(self._sessions.values()):
                why = self._expired(sess, now)
                if why is not None:
                    del self._sessions[sess.key]
                    self._bury(sess, why)
                    ended.append((sess, why))
        for sess, why in ended:
            self._end(sess, why, "expired")
        return [sess for sess, _why in ended]

    def close_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for sess in sessions:
            self._end(sess, "shutdown", "shutdown")

    def count(self) -> int:
        with self._lock:
            return len(self._sessions)

    def live(self) -> List[WebSession]:
        """A snapshot of the signed-in sessions (expired ones included until the next reap)."""
        with self._lock:
            return list(self._sessions.values())

    def _end(self, sess: WebSession, reason: str, log_text: str) -> None:
        # Release waiting tabs without handing off data after the session ends (B-8).
        with sess.reuse_lock:
            sess.reuse_closed = True
            sess.reuse.clear()
            for read in sess.inflight.values():
                read.value = None
                read.done.set()
            sess.inflight.clear()
        self._close(sess, log_text)
        if self.on_end is None:
            return
        try:
            self.on_end(sess, reason)
        except Exception as exc:  # noqa: BLE001 - a failing hook (the audit trail) must not break the store
            LOG.warning("session end hook for %s failed: %r", sess.user, exc)

    @staticmethod
    def _close(sess: WebSession, reason: str) -> None:
        LOG.info("session for %s ended: %s", sess.user, reason)
        try:
            sess.device.close()
        except Exception as exc:  # noqa: BLE001 - a failing close must not break the caller
            LOG.warning("closing device session for %s failed: %r", sess.user, exc)
