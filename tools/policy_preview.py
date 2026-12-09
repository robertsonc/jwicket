"""Offline prototype for the source-CIDR slice of Spec 003 §6.7.

Accept only one explicitly projected zone-pair rule list plus a proposed insertion.
Do not import this module from J-Wicket's runtime or use it to answer packet lookups.
It does not read configuration, choose a placement, or render a loadable change.
Exercise the synthetic example with:
    PYTHONPATH=src python3 -m unittest discover -s tests -p test_policy_preview.py -v
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from time import process_time
from typing import List, Optional, Sequence, Tuple

MODEL = "jwicket-local/1"
LABEL = "J-Wicket's model of Junos policy lookup (offline IPv4 source-CIDR preview only). Not the device's answer."
MAX_RULES = 10_000
MAX_PREFIXES = 512
MAX_PIECES = 256
MAX_COMPARISONS = 200_000
MAX_CPU_SECONDS = 2.0

Interval = Tuple[int, int]
_ACTIONS = frozenset(("permit", "deny", "reject"))


@dataclass(frozen=True)
class SourceRule:
    """One rule projected by the caller from the *same* zone pair, in effective order.

    A nonempty tuple of literal IPv4 CIDRs must completely describe the rule's source
    set. Use None for any unresolved or incomplete expansion or unknown source match,
    including source exclusion. Do not pass only the known members of a partially read
    union. Mark source_only True only if every other match dimension is unrestricted
    within the pair and order, schedule, and other qualifiers are known unconditionally.
    If source_only is False, the complete source set can still establish disjointness.
    """

    name: str
    source_cidrs: Optional[Tuple[str, ...]]
    action: Optional[str]
    source_only: bool
    active: bool = True


@dataclass(frozen=True)
class Decision:
    rule: Optional[str]
    action: Optional[str]
    reason: Optional[str] = None


@dataclass(frozen=True)
class Piece:
    first: str
    last: str
    before: Decision
    after: Decision


@dataclass(frozen=True)
class Preview:
    status: str
    pieces: Tuple[Piece, ...]
    rules_considered: int
    total_rules: int
    comparisons: int
    reason: Optional[str] = None
    model: str = MODEL
    label: str = LABEL


class _BudgetExceeded(Exception):
    """The available work or piece budget ran out before the answer was known."""


class _Work:
    def __init__(self) -> None:
        self.start = process_time()
        self.comparisons = 0

    def check_time(self) -> None:
        if process_time() - self.start >= MAX_CPU_SECONDS:
            raise _BudgetExceeded("CPU budget")

    def compare(self) -> None:
        self.check_time()
        if self.comparisons >= MAX_COMPARISONS:
            raise _BudgetExceeded("comparison budget")
        self.comparisons += 1


def _intervals(prefixes: Optional[Tuple[str, ...]], work: _Work) -> Optional[List[Interval]]:
    if not prefixes:
        return None
    if len(prefixes) > MAX_PREFIXES:
        raise _BudgetExceeded("source expansion limit")
    spans = []
    for prefix in prefixes:
        work.check_time()
        _, slash, bits = prefix.rpartition("/")
        if len(prefix) > 18 or not slash or not bits.isascii() or not bits.isdecimal():
            return None
        try:
            network = IPv4Network(prefix)
        except ValueError:
            return None
        spans.append((int(network.network_address), int(network.broadcast_address)))
    merged: List[Interval] = []
    for first, last in sorted(spans):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        else:
            merged.append((first, last))
    return merged


def _check_pieces(count: int, available: int) -> None:
    if count > available:
        raise _BudgetExceeded("piece limit")


def _split(
    remaining: List[Interval], sources: List[Interval], work: _Work, available: int,
) -> Tuple[List[Interval], List[Interval]]:
    """Split ordered disjoint intervals into matches and remaining space without enumerating IPs."""
    hit: List[Interval] = []
    miss: List[Interval] = []

    def add(parts: List[Interval], first: int, last: int) -> None:
        _check_pieces(len(hit) + len(miss) + 1, available)
        parts.append((first, last))

    i = 0
    for first, last in remaining:
        while first <= last and i < len(sources):
            work.compare()
            low, high = sources[i]
            if high < first:
                i += 1
            elif low > last:
                break
            else:
                if first < low:
                    add(miss, first, low - 1)
                add(hit, max(first, low), min(last, high))
                first = high + 1
                if high <= last:
                    i += 1
        if first <= last:
            add(miss, first, last)
    return hit, miss


def preview_insert(proposal: SourceRule, rules: Sequence[SourceRule], at: int) -> Preview:
    """Preview inserting a new source-only rule immediately before index at, or last at len(rules).

    Before and after each piece, return the first same-pair decider (if known).
    An earlier possible match can withhold the answer on its overlap without
    hiding disjoint pieces. No matching same-pair rule says nothing about global
    or default policy. All input ordering and projection must be explicit; this
    prototype cannot resolve address objects, zone membership, or inheritance.
    """
    total = len(rules)
    if not 0 <= at <= total:
        raise ValueError("Insertion index must be within the ordered zone pair")
    if total > MAX_RULES:
        return Preview("incomplete", (), 0, total, 0, "rule limit")

    work = _Work()
    visited = 0
    pieces: List[Tuple[int, int, Decision, Decision]] = []
    try:
        if not proposal.active or not proposal.source_only or proposal.action not in _ACTIONS:
            return Preview("unknown", (), 0, total, 0, "proposal outside modeled subset")
        remaining = _intervals(proposal.source_cidrs, work)
        if remaining is None:
            return Preview("unknown", (), 0, total, 0, "unknown proposal source")
        _check_pieces(len(remaining), MAX_PIECES)
        proposed = Decision(proposal.name, proposal.action)
        for i, rule in enumerate(rules):
            if not remaining:
                break
            work.check_time()
            visited += 1
            if not rule.active:
                continue
            sources = _intervals(rule.source_cidrs, work)
            if sources is None:
                hit, remaining = remaining, []
                before = Decision(rule.name, None, "source match unknown")
            else:
                hit, remaining = _split(remaining, sources, work, MAX_PIECES - len(pieces))
                if not rule.source_only:
                    before = Decision(rule.name, None, "other match dimensions unknown")
                elif rule.action not in _ACTIONS:
                    before = Decision(rule.name, None, "action unknown")
                else:
                    before = Decision(rule.name, rule.action)
            after = before if i < at else proposed
            pieces.extend((first, last, before, after) for first, last in hit)
        fallback = Decision(None, None, "global and default policies not modeled")
        pieces.extend((first, last, fallback, proposed) for first, last in remaining)
        result = tuple(
            Piece(str(IPv4Address(first)), str(IPv4Address(last)), before, after)
            for first, last, before, after in sorted(pieces, key=lambda p: p[0])
        )
        work.check_time()
    except _BudgetExceeded as exc:
        # Withhold pieces rather than present a partial partition as complete.
        return Preview("incomplete", (), visited, total, work.comparisons, str(exc))

    status = "unknown" if any(piece.before.reason or piece.after.reason for piece in result) else "ok"
    return Preview(status, result, visited, total, work.comparisons)
