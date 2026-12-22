"""Spec 004: live flow sessions (``show security flow session``), read-only.

The session table is the largest thing on an SRX that an operator wants to look at: tens of
thousands of entries on a branch box, millions on a data-centre box. Three rules follow.

1. Filters go to the device. Every filter that ``get-flow-session-information`` understands is
   validated here and sent as an RPC parameter, so mgd and flowd do the narrowing. The browser
   filters further, but only over what the device returned, and the UI says which is which.
2. Unbounded pulls are refused. Before fetching rows, a (filtered) session summary is read; if
   more sessions match the request, filtered or not, than ``MAX_UNFILTERED``, J-Wicket returns the
   count and asks for a narrower filter instead of pulling the table. It also lists nothing when it
   cannot tell how many match (the summary failed, or its reply had no count) unless the active
   session count bounds the match below the limit: the guard fails closed.
3. Rows are capped (``limit``) after parsing and the response says how many were dropped.

On a chassis cluster every session is held by both nodes (Active on one, Backup on the other), and
each node reports its own counts, so counts are summed over the SPUs of one node and the largest
node's figure is used, never the sum over nodes. Failed-session counts are not combined at all on a
cluster: whether each node counts its own failures is unknown, so the summary's ``failed`` is null
and each node's figure stays in ``nodes``. Both copies of a session are still returned as rows (with
their node) so the browser can tell Active from Backup, and on a multi-node reply ``limit`` counts
sessions, not rows: both copies of the first ``limit`` session ids are kept.

Reply element names follow J-Wicket's reading of the documentation and are confirmed per release by
qualification Q-REL-01. The per-session list XML is inferred from the CLI output; how per-SPU
groupings on high-end SRX and per-node results on chassis clusters are laid out in it is also
inferred, and is checked by Q-REL-01 before J-Wicket relies on it. The parser is tolerant: it finds
``flow-session`` elements at any depth and records the node and SPU label it found them under (an
SPU label applies to the sessions that follow it inside the same container).
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from jwicket.junos.xmlutil import Element, kids, local, text, text_of

Json = Dict[str, Any]

# Above this many matching sessions, J-Wicket refuses to pull rows and asks for a narrower filter.
# The device sends every matching session from the SPUs to the routing engine for a list request,
# so this protects the control plane; the count itself is cheap (filtered summary). Source for the
# mechanism: a 2015 community-forum reply (https://community.networking.hpe.com/discussion/info-over-logs)
# by a user with no Juniper support marking, quoting the title of KB28956; the KB itself was not read.
# 500 is J-Wicket's own choice, not a Junos number (Spec 004 section 7.4). It was 5000 until Q-LOAD-04
# phase 2 (docs/evidence/2026-12-07-srx4100-re-load-phase2): on an SRX4100 a list of about 1,000 rows
# took 21 to 31 s and about 2,000 rows 30 to 45 s, against the 30 s default rpc_timeout_s. The owner
# set 1,000 and kept the timeout (2026-12-07, governance D24). Lists at 1,000 then ran past B1's 20 s
# limit (docs/evidence/2026-12-07-srx4100-re-load-b1-at-cap) while lists of about 500 to 560 rows took
# at most 18 s (docs/evidence/2026-12-07-srx4100-re-load-b1-500), so the owner set 500 (D25).
MAX_UNFILTERED = 500
DEFAULT_LIMIT = 500
MAX_LIMIT = 2000

# The protocol keywords "show security flow session protocol" documents (CLI reference,
# show-security-flow-session.html), besides a protocol number 0..255.
PROTOCOLS = (
    "ah", "egp", "esp", "gre", "icmp", "icmp6", "igmp", "ipip", "ospf", "pim", "rsvp", "sctp", "tcp", "udp",
)
# The values of the ``application`` leaf of ``rpc get-flow-session-information`` in the Juniper 24.4R2
# YANG (verified: junos-es-rpc-security@2024-01-01.yang in github.com/Juniper/yang, 24.4/24.4R2):
# application-protocol types ("Application protocol name" in the YANG), not application names such as
# junos-https. The CLI reference says "Predefined application name" instead;
# what a device answers for a value such as junos-https is unknown (owner decision OD-14: follow the
# YANG), so any other value is refused here and filtered in the browser.
APPLICATIONS = (
    "dns", "ftp", "ignore", "mgcp-ca", "mgcp-ua", "ms-rpc", "pptp", "sun-rpc", "q931", "ras", "realaudio", "rsh",
    "rtsp", "sccp", "sip", "sqlnet-v2", "talk", "tftp", "http", "https", "smtp", "imap", "ssh", "telnet",
)
_IFACE = re.compile(r"^[a-z][a-z0-9\-]{1,9}(\d+(/\d+){0,3})?(\.\d{1,5})?\Z")


class FilterError(ValueError):
    """A filter value failed validation. The message names the filter."""


# An IPv4 part such as "010". Python's ipaddress refuses every one from 3.8.12 and 3.9.5, but 3.7 (the
# SRX's own) takes "001" to "007", so the refusal must not depend on the interpreter. The same holds for
# IPv6 zone IDs, which only 3.9 and later take.
_PADDED_OCTET = re.compile(r"(?:^|[.:/])0[0-9]+(?=\.)|\.0[0-9]")


# Request parameter -> (RPC parameter, validator)
def _prefix(value: str) -> str:
    if "%" in value:
        raise FilterError(f"{value!r} is not an IP address or prefix: a zone ID cannot be filtered on the device")
    if _PADDED_OCTET.search(value):
        raise FilterError(f"{value!r} is not an IP address or prefix: an IPv4 part has a leading zero")
    try:
        return str(ipaddress.ip_network(value, strict=False))
    except ValueError as exc:
        raise FilterError(f"{value!r} is not an IP address or prefix") from exc


def _port(value: str) -> str:
    # The RPC's source-port and destination-port leaves are uint32 range "1 .. 65535" (24.4R2 YANG,
    # verified), so port 0 is refused rather than sent.
    if not value.isdigit() or not 0 <= int(value) <= 65535:
        raise FilterError(f"{value!r} is not a port number")
    if int(value) == 0:
        raise FilterError("port 0 cannot be filtered on the device")
    return str(int(value))


def _protocol(value: str) -> str:
    low = value.lower()
    if low in PROTOCOLS:
        return low
    if low.isdigit() and 0 <= int(low) <= 255:
        return str(int(low))
    raise FilterError(f"{value!r} is not a protocol name or number")


def _application(value: str) -> str:
    low = value.lower()
    if low not in APPLICATIONS:
        raise FilterError(
            f"app {value} is not an application type the device can filter on (for example https, ftp, dns); "
            "filter it in the browser instead."
        )
    return low


def _interface(value: str) -> str:
    if not _IFACE.match(value):
        raise FilterError(f"{value!r} is not an interface name")
    return value


PUSHDOWN: Dict[str, Tuple[str, Any]] = {
    "src": ("source-prefix", _prefix),
    "dst": ("destination-prefix", _prefix),
    "sport": ("source-port", _port),
    "dport": ("destination-port", _port),
    "proto": ("protocol", _protocol),
    "app": ("application", _application),
    "iface": ("interface", _interface),
}


def device_filters(query: Dict[str, str]) -> Dict[str, str]:
    """Validated device-side filters, keyed by RPC parameter name. Unknown keys are ignored."""
    out: Dict[str, str] = {}
    for key, (rpc_param, validate) in PUSHDOWN.items():
        raw = (query.get(key) or "").strip()
        if raw:
            out[rpc_param] = validate(raw)
    return out


def rpc_kwargs(filters: Dict[str, str]) -> Dict[str, str]:
    """PyEZ keyword arguments: RPC parameter names with hyphens as underscores."""
    return {k.replace("-", "_"): v for k, v in filters.items()}


def parse_limit(raw: Optional[str]) -> int:
    if not raw:
        return DEFAULT_LIMIT
    if not raw.isdigit():
        raise FilterError(f"limit {raw!r} is not a number")
    return max(1, min(MAX_LIMIT, int(raw)))


# --- parsing --------------------------------------------------------------------------------------


def _int(value: Optional[str]) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


# The wing children ``_wing`` names. ``tunnel-id`` is not here: it is left out of a wing's ``extra``
# only when it filled ``tunnel`` (see ``_wing``), so nothing the device sent is dropped.
_KNOWN_WING_TAGS = {
    "direction", "source-address", "source-port", "destination-address", "destination-port", "protocol",
    "interface-name", "pkt-cnt", "byte-cnt", "tunnel-information",
}
_WING_WITH_ID = _KNOWN_WING_TAGS | {"tunnel-id"}


def _fields(
    node: Element, known: Set[str], wings: Optional[List[Json]] = None
) -> Tuple[Dict[str, Optional[str]], Dict[str, str]]:
    """Index the immediate children once instead of scanning the XML again for each field.

    Named fields keep their first occurrence, even when empty, just like xmlutil.text. Unmodelled
    scalars keep the last nonempty value until the 24-field budget is full. Only named fields and
    bounded extras enter the dictionaries. Wings are repeated children, so preserve their order.
    """
    fields: Dict[str, Optional[str]] = {}
    extra: Dict[str, str] = {}
    for child in node:
        tag = local(child.tag)
        if tag == "flow-information" and wings is not None:
            wings.append(_wing(child))
        elif tag in known:
            if tag not in fields:
                fields[tag] = text_of(child)
        elif tag and len(extra) < 24 and not len(child):
            value = text_of(child)
            if value is not None:
                extra[tag] = value[:200]
    return fields, extra


def _wing(node: Element) -> Json:
    # ``tunnel`` reads ``tunnel-information`` where a reply has it; neither recorded list does
    # (SRX4100 25.2R1-S1.4 and vSRX 24.4R2-S3.5, both brief-style). Both carry ``tunnel-id`` and
    # ``tunnel-type`` in every wing, and the vSRX list also ``tunnel-info`` in its Out wings, so
    # ``tunnel`` falls back to ``tunnel-id``, verbatim ("0" on the recorded wings without a tunnel).
    # Treating that id as the wing's tunnel is inferred (Spec 004 sections 5.2 and 7.3). The other
    # unmodelled scalars, ``tunnel-type`` and ``tunnel-info`` among them, go to the wing's ``extra``.
    fields, extra = _fields(node, _WING_WITH_ID)
    tunnel = fields.get("tunnel-information")
    if tunnel is None and fields.get("tunnel-id") is not None:
        tunnel = fields["tunnel-id"]
    elif "tunnel-id" in fields:
        # In the unusual case of an unused id, preserve its original position among capped extras.
        _, extra = _fields(node, _KNOWN_WING_TAGS)
    return {
        "direction": fields.get("direction"),
        "src": fields.get("source-address"),
        "sport": _int(fields.get("source-port")),
        "dst": fields.get("destination-address"),
        "dport": _int(fields.get("destination-port")),
        "proto": fields.get("protocol"),
        "iface": fields.get("interface-name"),
        "packets": _int(fields.get("pkt-cnt")),
        "bytes": _int(fields.get("byte-cnt")),
        "tunnel": tunnel,
        "extra": extra,
    }


def _split_policy(value: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    # Session output shows "policy-name/policy-index" (for example "allow-web/5"). The CLI reference
    # also shows "pre-id-default-policy/n": the suffix "n" is split off and its index left unknown,
    # since its meaning is not documented. "N/A" stays whole.
    if not value:
        return None, None
    name, sep, index = value.rpartition("/")
    if sep and name and index.isdigit():
        return name, index
    if sep and name and index == "n":
        return name, None
    return value, None


# The session children ``_session`` names, so they are not repeated in ``extra``.
_KNOWN_SESSION_TAGS = {
    "session-identifier", "status", "session-state", "sess-state", "policy", "timeout",
    "configured-timeout", "start-time", "duration", "application", "dynamic-application-name",
    "flow-information",
}


def _session(node: Element, location: Optional[str]) -> Json:
    wings: List[Json] = []
    fields, extra = _fields(node, _KNOWN_SESSION_TAGS, wings)

    # A wing labelled In or Out fills only that side, once. Only an unlabelled wing (legacy replies)
    # may stand in for the forward wing, so a lone Out wing is never also read as ``in``: the forward
    # wing is then unavailable (``None``) and NAT is not inferred (#138).
    def labelled(prefix: str) -> Optional[Json]:
        return next((w for w in wings if (w["direction"] or "").lower().startswith(prefix)), None)

    unlabelled = [w for w in wings if not (w["direction"] or "").lower().startswith(("in", "out"))]
    inbound = labelled("in") or (unlabelled[0] if unlabelled else None)
    outbound = labelled("out")
    policy, policy_index = _split_policy(fields.get("policy"))
    nat = {"source": False, "destination": False}
    if inbound and outbound:
        # The reverse wing of an un-NATed session mirrors the forward wing exactly.
        nat["source"] = outbound["dst"] != inbound["src"] or outbound["dport"] != inbound["sport"]
        nat["destination"] = outbound["src"] != inbound["dst"] or outbound["sport"] != inbound["dport"]
    sid = fields.get("session-identifier")
    # Two elements, two fields (owner decision 2026-11-26, Spec 004 section 5.2). ``state`` is the HA
    # state and reads ``session-state`` only: the 24.4R2 YANG describes it so (Spec 005 DF-05), and
    # neither recorded list has it, so ``state`` is None there. ``validity`` reads ``sess-state``,
    # ``Valid`` in every row of both brief-style lists (SRX4100 25.2R1-S1.4, vSRX 24.4R2-S3.5); that it
    # is the CLI's "Session State" is inferred, and its other values are unknown (Q-REL-01).
    # Without a session-identifier there is no row id, whatever the location: a location-qualified
    # placeholder would pass for a real identity in the browser (#141). ``location`` still says where.
    return {
        "id": f"{location}:{sid}" if location and sid is not None else sid,
        "session_id": sid,
        "location": location,
        "status": fields.get("status"),
        "state": fields.get("session-state"),
        "validity": fields.get("sess-state"),
        "policy": policy,
        "policy_index": policy_index,
        "timeout": _int(fields.get("timeout")),
        "configured_timeout": _int(fields.get("configured-timeout")),
        "start_time": fields.get("start-time"),
        "duration": _int(fields.get("duration")),
        "application": fields.get("application") or fields.get("dynamic-application-name"),
        "in": inbound,
        "out": outbound,
        "nat": nat,
        "extra": extra,
    }


def _location_of(path: List[Element]) -> Optional[str]:
    parts: List[str] = []
    for element in path:
        tag = local(element.tag)
        if tag == "multi-routing-engine-item":
            node_name = text(element, "re-name")
            if node_name:
                parts.append(node_name)
    return "/".join(parts) or None


def _flow_sessions(reply: Element) -> List[Tuple[Element, Optional[str], int]]:
    """Every ``flow-session`` in document order, with its location and the index of the
    ``multi-routing-engine-item`` it sits in (0 when there is none)."""
    found: List[Tuple[Element, Optional[str], int]] = []
    items: List[Element] = []

    def walk(node: Element, path: List[Element], item: int) -> None:
        # A "flow-fpc-pic-id" label applies to the sessions that follow it inside the same
        # container only; a new container (another node, another SPU group) starts unlabelled.
        spu: Optional[str] = None
        for child in kids(node):
            tag = local(child.tag)
            if tag == "flow-fpc-pic-id":
                spu = text_of(child)
            elif tag == "flow-session":
                loc = _location_of(path)
                if spu:
                    loc = f"{loc} {spu}" if loc else spu
                found.append((child, loc, item))
            else:
                inner = item
                if tag == "multi-routing-engine-item":
                    items.append(child)
                    inner = len(items) - 1
                walk(child, [*path, child], inner)

    walk(reply, [reply], 0)
    return found


def _list_counts(reply: Element) -> Tuple[List[Json], Optional[str]]:
    """Validate the list and return the counts for the response, or a reason to withhold it.

    Checked within this one reply only, never against the earlier summary (its active count includes
    invalidated sessions, and flows change between the two RPCs). Each node (each
    ``multi-routing-engine-item``, or the whole reply when there is none) must hold a
    ``flow-session-information``; where it reports ``displayed-session-count`` (summed over its
    SPUs), that count must equal the ``flow-session`` elements it holds; and a node with no rows must
    report a count, so that an empty list is one the device said is empty. Both recorded lists carry
    a count equal to their rows (SRX4100 25.2R1-S1.4, vSRX 24.4R2-S3.5); that every release and a
    cluster's per-node layout do the same is inferred (Q-REL-01).
    """
    if not any(local(e.tag) == "flow-session-information" for e in reply.iter()):
        return [], "no flow-session-information"
    items = [e for e in reply.iter() if local(e.tag) == "multi-routing-engine-item"]
    scopes = [(text(item, "re-name"), item) for item in items] if items else [(None, reply)]
    nodes: List[Json] = []
    for node, scope in scopes:
        name = (node or "a node") if items else "the reply"
        has_list = False
        rows = 0
        counts: List[Optional[int]] = []
        for element in scope.iter():
            tag = local(element.tag)
            if tag == "flow-session-information":
                has_list = True
            elif tag == "flow-session":
                rows += 1
            elif tag == "displayed-session-count":
                counts.append(_int(text_of(element)))
        if not has_list:
            return [], f"no flow-session-information for {name}"
        if any(c is None for c in counts):
            return [], f"a session count that is not a number for {name}"
        if not counts and rows == 0:
            return [], f"no sessions and no session count for {name}"
        count = sum(c for c in counts if c is not None) if counts else None
        if count is not None and count != rows:
            return [], f"{name} counts {count} sessions but lists {rows}"
        nodes.append({"node": node, "device_count": count})
    return nodes, None


def parse_sessions(reply: Element, limit: int) -> Json:
    """The listed sessions, capped at ``limit``.

    One node: the first ``limit`` rows. More than one node (a chassis cluster reply): ``limit``
    counts sessions, so both copies of the first ``limit`` distinct session ids are kept, in the order
    the ids appear on the first node (then any id only another node holds). ``returned`` counts rows
    (both copies); ``sessions_returned`` counts distinct session ids. The CLI sample of ``show
    security flow session extensive node all`` shows the same Session ID on both nodes, Active and
    Backup, with zero counters on the backup (verified for CLI text); how an XML list reply lays out
    the per-node results is not recorded (Q-REL-01, inferred). A row without a session id counts as a
    session of its own.
    """
    per_node, problem = _list_counts(reply)
    if problem is not None:
        # Never an empty success: the browser would mark every listed session ended (issue #137).
        return {
            "status": "failed",
            "reason": "unreadable-list",
            "message": f"J-Wicket could not read the session list the device returned ({problem}).",
            "rows": [],
        }
    found = _flow_sessions(reply)
    total = len(found)
    if len(per_node) > 1:
        keys: List[Any] = [
            text(node, "session-identifier") or ("no-id", index) for index, (node, _loc, _item) in enumerate(found)
        ]
        order: List[Any] = []
        seen: Set[Any] = set()
        # The first node's ids first, then ids that appear only on later nodes.
        first_node = [key for (_node, _loc, item), key in zip(found, keys) if item == 0]
        for key in first_node + keys:
            if key not in seen:
                seen.add(key)
                order.append(key)
        kept = set(order[:limit])
        rows = [_session(node, loc) for (node, loc, _item), key in zip(found, keys) if key in kept]
        sessions_returned = len(order)
        truncated = sessions_returned > len(kept)
    else:
        rows = [_session(node, loc) for node, loc, _item in found[:limit]]
        # Each row of a one-node reply is one session.
        sessions_returned = total
        truncated = total > len(rows)
    counts = [n["device_count"] for n in per_node if n["device_count"] is not None]
    out: Json = {
        "status": "ok",
        "rows": rows,
        "returned": total,
        "sessions_returned": sessions_returned,
        "truncated": truncated,
        # Sessions on the device that matched: the largest node's count, since a cluster's nodes
        # each hold a copy of every session.
        "device_count": max(counts) if counts else None,
    }
    if len(per_node) > 1:
        out["nodes"] = per_node
    return out


def _per_node(reply: Element, tags: Tuple[str, ...]) -> List[Json]:
    """For each node (``multi-routing-engine-item``, or the whole reply when there is none), each tag's
    integer values summed over the node's SPUs; None where the node has no such value."""
    items = [e for e in reply.iter() if local(e.tag) == "multi-routing-engine-item"]
    scopes = [(text(item, "re-name"), item) for item in items] if items else [(None, reply)]
    nodes: List[Json] = []
    for name, scope in scopes:
        entry: Json = {"node": name}
        for tag in tags:
            values = [v for v in (_int(text_of(e)) for e in scope.iter() if local(e.tag) == tag) if v is not None]
            entry[tag] = sum(values) if values else None
        nodes.append(entry)
    return nodes


def parse_summary(reply: Element) -> Json:
    """Active, maximum and failed sessions, summed over the SPUs of one node. On a reply with more than
    one node (a chassis cluster) the largest node's active, maximum and matching counts are used (each
    node holds a copy of every session), ``failed`` is null because J-Wicket never sums counts across
    nodes and whether each node counts its own failures is unknown, and ``nodes`` lists each node's
    figures, failed included. ``valid`` and ``invalidated`` split ``active`` where Junos reports them."""
    tags = ("active-sessions", "max-sessions", "failed-sessions", "displayed-session-count",
            "active-session-valid", "active-session-invalidated")
    per_node = _per_node(reply, tags)

    def largest(tag: str) -> Optional[int]:
        values = [n[tag] for n in per_node if n[tag] is not None]
        return max(values) if values else None

    failed = [n["failed-sessions"] for n in per_node if n["failed-sessions"] is not None]
    out: Json = {
        "status": "ok",
        "active": largest("active-sessions"),
        "max": largest("max-sessions"),
        # One node: the sum over its SPUs. More than one node: not combined (see the docstring).
        "failed": (sum(failed) if failed else None) if len(per_node) <= 1 else None,
        # A summary request carrying filters reports how many sessions match them.
        "matching": largest("displayed-session-count"),
        # "active" counts invalidated sessions too (recorded on SRX4100 25.2R1-S1.4: 63 active = 37
        # valid + 26 invalidated, with 37 listed), so the list can be shorter than "active".
        "valid": largest("active-session-valid"),
        "invalidated": largest("active-session-invalidated"),
    }
    if len(per_node) > 1:
        out["nodes"] = [
            {
                "node": n["node"],
                "active": n["active-sessions"],
                "max": n["max-sessions"],
                "failed": n["failed-sessions"],
                "matching": n["displayed-session-count"],
            }
            for n in per_node
        ]
    return out
