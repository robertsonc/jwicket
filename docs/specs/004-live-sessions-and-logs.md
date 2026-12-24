# Spec 004: Live sessions and logs (read-only)

| Field | Value |
| --- | --- |
| Status | **Backend and browser engines implemented on synthetic fixtures. Sessions and Logs views built and committed, exercised by hand on the development server; browser acceptance (AC-004-20) not signed off. The session table and the `messages` syslog file were read once, live, on a lab SRX4100, Junos 25.2R1-S1.4, as a signed-in super-user ([evidence](../evidence/2026-11-24-srx4100-lab/README.md)); no reply recorded. Replies from a standalone vSRX, Junos 24.4R2-S3.5, are now recorded: a filtered session list, both summaries, and an allowed and a denied `get-log` ([recorded replies](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/SOURCE.md), [evidence](../evidence/2026-11-26-vsrx-vlab/README.md#synthetic-policy-and-log-reply-capture)). Nothing qualified.** |
| Parity priority | `P0`, with Spec 001 (the owner's binding addition to the first slices; see the [charter](../charter.md)). The J-Web rows it covers are in the [parity ledger](../parity/jweb-24.4.csv) |
| Gate | Part of G1 (foundation exit: Q-LOAD-02, Q-LOAD-03 are G1 tests); qualified at G2 with Q-LOG-01 |
| Decides scope | Project owner. G1 sign-off: the named security reviewer |
| Code | [`live.py`](../../src/jwicket/live.py), [`junos/sessions.py`](../../src/jwicket/junos/sessions.py), [`junos/logs.py`](../../src/jwicket/junos/logs.py), [`junos/session.py`](../../src/jwicket/junos/session.py) (allowlist, `LOGS_FILTER`), [`api.py`](../../src/jwicket/api.py) (401 and 429 bodies, reuse of a read just made), [`auth/sessions.py`](../../src/jwicket/auth/sessions.py) (idle clock, why a session ended), browser engines [`static/js/query.js`](../../src/jwicket/static/js/query.js) and [`static/js/logparse.js`](../../src/jwicket/static/js/logparse.js) |
| Tests | [`test_live.py`](../../tests/test_live.py), [`test_http_server.py`](../../tests/test_http_server.py) and [`test_auth.py`](../../tests/test_auth.py) (web sessions, reuse), [`tests/js/query.test.mjs`](../../tests/js/query.test.mjs), [`tests/js/logparse.test.mjs`](../../tests/js/logparse.test.mjs), corpus [`tests/fixtures/log-samples/`](../../tests/fixtures/log-samples/README.md) |
| Decisions it rests on | [ADR 0002](../adr/0002-junos-delegated-sign-in.md), [0004](../adr/0004-no-sample-data.md), [0007](../adr/0007-offline-capable-meaning.md); Spec 001 for policy and zone context. For section 5.8: [ADR 0016](../adr/0016-reads-back-off-under-routing-engine-load.md) (accepted 2026-11-29, partially implemented for Sessions in section 5.8.3) |

## 1. Status

The point: J-Wicket can show `show security flow session` output and the device's logs live, with
filters pushed to the device where Junos supports them, and it refuses to pull a session table so
large that listing it would load the routing engine. That is true **on synthetic fixtures
only**. The per-session XML element names are J-Wicket's inference; no recorded reply exists. Session lists
are now recorded on SRX4100 25.2R1-S1.4 and vSRX 24.4R2-S3.5 (both brief-style): section 7.3 marks
the element names both show as **verified**. The parser reads `state` (the HA state) from
`session-state`, which is in neither, and `validity` from `sess-state`, which both carry (5.2).

| Part | State | Evidence |
| --- | --- | --- |
| `/api/sessions`: validated device-side filters, filtered count, a guard that fails closed (with a machine-readable reason), row cap, cluster and SPU locations | Implemented | `test_live.py`: `SessionFilterTests`, `SessionParseTests`, `LiveHttpTests`, `SessionGuardTests`, `ClusterSessionsHttpTests`: pass |
| `/api/sessions?rows=none`: the table-wide summary only, for gauges (5.2) | Implemented (2026-11-25) | `SummaryOnlyTests`: pass |
| A second tab of the same web session gets a read made moments ago instead of a 429 (5.5) | Implemented (2026-11-25) | `ReuseTests`; `ReuseHttpTests` in `test_http_server.py`: pass |
| Development-server session tables: a two-node table on `cluster-lsys`, `application` matched on an emulated ALG type, protocol numbers equal to their keywords, an explicit `unsupported` where a fixture has no table | Implemented (2026-11-25); emulation choices, not device behaviour | `LiveModelTests`, `NoSessionTableHttpTests`: pass |
| `/api/logs/sources`: syslog files, security log mode, streams, on-box reporting, RE buffer, deactivated statements, a cached failure | Implemented | `LogSourceTests`, `LogSourceStateTests`, `ModeAndExpressionTests`, `LiveHttpTests`, `ReportHttpTests`, `LogSourcesFailureTests`: pass |
| `/api/logs`: parameters checked before any device read, file tail with cursor and rotation, report reads with `expression`, buffer reads | Implemented | `TailTests`, `ReportHttpTests`, `ReportReleaseTests`, `ModeAndExpressionTests`, `LogSourcesFailureTests`, `MalformedReplyTests`: pass |
| Query language and pushdown planner (`query.js`) | Implemented | `tests/js/query.test.mjs`: pass (2026-11-24) |
| Log tokeniser, parser, decoder, self-read detection (`logparse.js`) | Implemented | `tests/js/logparse.test.mjs`: pass (2026-11-24) on 46 verbatim documentation lines and the development-server corpus |
| Sessions view, Logs view, flow diagram, histogram, query bar widget | **Built and committed; exercised by hand on the development server** (AC-004-20 not signed off). The UI follow-up of 2026-11-25 built the states of section 8 marked "Built (fixtures)" | None yet: no browser acceptance check has been signed off |
| Read pressure back-off (5.8) | D22 accepted the policy. The [local sampler](../../src/jwicket/pressure.py) now gates [Sessions](../../src/jwicket/live.py). Thresholds remain provisional until Q-LOAD-04. | [Admission fixtures](../../tests/test_pressure_admission.py). No device sign-off. |
| On a device | **Read once, not checked.** On a lab SRX4100 (Junos 25.2R1-S1.4) a super-user account read the session table and the `messages` file through J-Wicket; no reply was recorded and no criterion was checked. That build predates the 2026-11-25 changes in this spec, which have run on fixtures only. Before that, the spike called `get-flow-session-information` with `summary` on one vSRX as the daemon's account. Replies from a standalone vSRX, Junos 24.4R2-S3.5, are now recorded (filtered list, both summaries, `get-log` allowed and denied) and replayed through the parsers by [`test_recorded_vsrx.py`](../../tests/test_recorded_vsrx.py); no criterion was checked in a browser | [SRX4100 lab evidence](../evidence/2026-11-24-srx4100-lab/README.md), [vSRX lab evidence](../evidence/2026-11-26-vsrx-vlab/README.md#synthetic-policy-and-log-reply-capture), [spike report](../evidence/2026-11-23-vsrx-spike/docs/J-Wicket-spike-report-and-product-plan.md) |

In parity-ledger terms the 26 rows this backend covers stay `specified` until AC-004-20 passes:
each is an operation done in the browser, and a row becomes `implemented` only when its criteria
pass, the browser check included ([ledger method, section 5](../parity/README.md#5-statuses)).

The development server's live data (`jwicket/fixtures.py`, `LiveModel`) is generated from the same
inferred element names the parser reads. Session tests therefore prove that the parser and the
fixture agree, not that either matches Junos. Q-REL-01 replaces them with recorded replies.

## 2. Problem

During an incident an operator asks: is this flow up, which policy let it through, is it NATed,
how much is it moving, and why did that other one close or get denied? The CLI answers with
`show security flow session` and `show log`, but:

- **Listing sessions is expensive for the device.** For a list request the data plane sends every
  matching session to the routing engine. A 2015 community-forum reply about an SRX3600 on
  12.1X44 quotes the title of Juniper KB28956, "[SRX] Control Plane CPU is high ("Idle 0 percent")
  after "show security flow session" command is issued"; the KB itself was not read. The CLI has no
  option to cap the number of sessions returned (section 7.4); the RPC schema's `count` leaf is
  untried (section 7.1).
- **Logs are in different places depending on configuration.** In stream mode traffic logs leave
  the box and are not stored locally unless on-box reporting or a stream file is configured; in
  event mode they go through the routing engine's syslog (section 7.7). An empty log pane that
  does not say why is a wrong answer.
- **Reading a log file returns the whole file.** `get-log` has no offset, line-count or tail
  parameter (section 7.8).

J-Web 24.4 baseline (**verified**, J-Web 24.4 guide,
[Monitor Session](https://networkingdocs.hpe.com/documentation/us/en/software/jweb-srx24.4/jweb-srx/topics/concept/j-web-security-session-log-monitoring.html),
[System Log](https://networkingdocs.hpe.com/documentation/us/en/software/jweb-srx24.4/jweb-srx/topics/concept/j-web-security-system-log-monitoring.html)):

- Monitor > Logs (Session, Threats, Web Filtering, ATP, VPN, All Events): a time picker, a manual
  Refresh icon (no live tail), Show/Hide Columns, Export to CSV limited to 100 rows, a filter bar
  with `=`, `!=`, `>=`, `<=`, AND and nested and/or with netmask search since 23.1R1, Save Filter
  and Load Filter, and a Detailed Log View. Not available on the SRX5000 line.
- Monitor > Logs > Session is built from session logs, not the live table. That it reads the
  on-box reporting database is **inferred**. In the parity inventory of the 24.4 guide, no Monitor
  page lists the live flow-session table.
- Monitor > Logs > System (from 23.2R1; SRX300 line from 23.4R2): pick a syslog file, last hour by
  default, Refresh, filter on Event and Message with `=` only.

The owner's binding requirement: log viewing with syntax highlighting, and `show security flow
session` output visible with powerful inline, live filtering. Read-only.

## 3. Users and jobs

| User | Job | What Spec 004 gives them |
| --- | --- | --- |
| Operator during an incident | "Is 10.10.3.4 reaching 198.51.100.20:443, through which policy, NATed to what?" | Session list filtered on the device by address, port, protocol, application or interface; per-session wings, NAT, policy name and index |
| Same | "How full is the session table?" | Active of maximum from the summary, on every poll |
| Same | "What just got denied, and by which policy?" | RT_FLOW_SESSION_DENY lines highlighted and decoded |
| Same | "Why did this session close, and how much did it move?" | RT_FLOW_SESSION_CLOSE decoded: reason, counters, elapsed time; session timeline from CREATE to CLOSE |
| Operator or SE | "Where are my traffic logs on this box?" | The sources card: security log mode (configured or documented default), stream hosts, on-box reporting, RE buffer, syslog files with their contents |
| Change reviewer | "Who committed what, when?" | `UI_COMMIT*` and `UI_CMDLINE_*` lines from syslog files the class can read |
| Read-only operator | "Why can't I see logs?" | An explicit `denied` state: reading syslog files needs the Junos `trace` permission |
| SE in a demo | "Show what on-box management can feel like." | Live table and tail with typed filters, highlighting and drill-down, on fixtures today |

## 4. Scope and non-scope

**In scope (implemented in the backend):**

- Root-scope flow sessions with seven device-side filters (source prefix, destination prefix,
  source port, destination port, protocol, application, interface), a filtered count, a
  table-wide gauge, a refusal threshold and a row cap; and a summary-only read for gauges.
- Log sources discovered from `system syslog file` and `security log`, plus the documented default
  mode for the model.
- Reading a syslog file with a cursor-based tail, rotation detection and substring filters.
- Reading the on-box reporting database (`show security log report in-detail <type>`, ten types)
  with time window, count and `expression`.
- Reading the routing-engine security log buffer (`show security log`) since a time.
- Browser-side query language, pushdown planning, tokenising, highlighting and decoding.

**Out of scope:**

| Not here | Why, and where it goes |
| --- | --- |
| Clearing sessions, `monitor security flow` | State-changing. `clear-flow-session*` and `monitor-security-flow-*` (file, filter, start, stop; XML API Explorer catalog) are never allowlisted. `monitor security flow` and flow traceoptions "cannot run in parallel" (**verified**, [flow session monitoring](https://networkingdocs.hpe.com/documentation/us/en/software/junos/flow-packet-processing/topics/topic-map/security-flow-session-and-error-handling.html)) |
| Sessions and logs of logical and tenant systems | `/api/sessions?scope=` other than `root` returns 400; logs take no scope. Needs the `logical-system` / `tenant` RPC options recorded (Q-REL-01). Open question 4 |
| Other session filters: `policy-id`, `zone`, `nat`, `session-state`, `node`, the `*-more-than` / `*-less-than` ranges; `extensive`, `pretty`; single-session `get-flow-session-by-identifier` | Element names and release support unrecorded (section 7.1). Open question 3 |
| `show security log report summary / in-interval / top`, `start-from` paging, the threat-specific `atp-*`, `dns`, `utm-*` sub-types | Later spec; the interval report would feed the histogram from the device |
| Binary or protobuf log files (`get-security-hpl-infile`, `get-security-stream-hpl-infile`), archived `.gz` files, `get-syslog-events` | Reply shapes and permissions unknown; not allowlisted |
| Server push (WebSocket, long poll) | Live means incremental polling; the stdlib server is HTTP/1.0, one request per connection |
| Server-side log export or retention | Export is a client-side download of what the browser holds |

## 5. Behaviour

### 5.1 Endpoints

| Request | Purpose |
| --- | --- |
| `GET /api/sessions?src=&dst=&sport=&dport=&proto=&app=&iface=&limit=&scope=root` | Filtered session list, count and gauge (`rows=list`, the default) |
| `GET /api/sessions?view=overview` | The same list, marked as the Overview's background read so that pressure can pause it first (5.8.3). The only accepted value of `view` |
| `GET /api/sessions?scope=root&rows=none` | The table-wide summary only, no list and no filters: the Overview's gauge (5.2) |
| `GET /api/logs/sources` | Where logs are on this device |
| `GET /api/logs?source=file:<name>&cursor=&lines=&contains=&exclude=` | Tail a syslog file (`file=<name>` is accepted as a short form; default `messages`) |
| `GET /api/logs?source=report&type=<t>&start=&stop=&count=&expression=` | Read the on-box reporting database |
| `GET /api/logs?source=buffer&since=` | Read the routing-engine security log buffer |
| `GET /api/health` | Routing-engine and data-plane (SPU) health for the Overview (5.7) |

Common responses:

| Status | When | Body |
| --- | --- | --- |
| 200 | Any completed read, including failed device reads | Payload with explicit states (below) |
| 400 | A parameter failed validation. Every parameter is checked before any device read, so this costs no RPC and no read slot. Only whether a `file:<name>` is configured is checked after the (cached) sources read | `{error}` saying which value or parameter failed |
| 401 | No live web session (the reasons are below); or the device session was lost during the read | `{error, reason, at?}`; also `signed_out: true` when the device session was lost during this read |
| 429 | Same operator, same endpoint (for logs: same `source`; while the sources cannot be read, one bucket for all sources) within 1.5 s, asking for something other than the read just made (an identical request gets that read, 5.5); `/api/health` within 5 s, whatever is asked | `{error: "Reading too often.", reason: "rate", retry_after_s, interval_s}` (the endpoint's floor: `1.5`, or `5.0` on `/api/health`) and `Retry-After` |
| 429 | Another read on the same operator's device session is still running after 5 s (every Spec 004 endpoint, and Spec 001's) | `{error: "Another read for your session is still running. Try again shortly.", reason: "busy", retry_after_s: 2}` and `Retry-After: 2` |

Every response's `meta` has `read_at`, `read_as {user, backend}`, `fixture` and
`suggested_interval_s` (5; 10 on `/api/health`; on a session list, three times its `read_s` and at
least 15, 5.5), plus `reused: true` when the payload is a read this web session made moments earlier
(5.5). A session list's `meta` also has `read_s`, the seconds the read took on the server
(`timing_ms.read_total` in seconds, 5.9).

**Why a 401** ([`api.signin_required`](../../src/jwicket/api.py)). Every endpoint that needs a
signed-in operator, Spec 001's included, answers a request without a live web session with a
`reason`, so the browser can say why the operator was signed out:

| `reason` | When | `error` |
| --- | --- | --- |
| `none` | No session cookie | `sign-in required` |
| `replaced` | The same Junos user signed in again elsewhere, beyond the per-user limit | `You were signed out: the same Junos user signed in again elsewhere.` |
| `idle` | No foreground request for `[auth] session_idle_s` (default 900 s) | `Your session ended after 15 min without activity.` (the configured minutes) |
| `absolute` | `[auth] session_absolute_s` passed since sign-in (default 28800 s) | `Your session reached its 8 h limit.` (whole hours, else minutes) |
| `signed-out` | Signed out in another tab or window | `You signed out in another tab or window.` |
| `session-lost` | The device session ended (later requests after the loss) | `Your device session ended. Sign in again.` |
| `unknown` | A cookie is present but J-Wicket holds no record for it (dropped from the bounded list, older than the absolute limit, or a value it never issued). After a daemon restart the cookie name changes, so the browser gets `none` | `Your J-Wicket session has ended.` |

- `at` is the UTC time the session ended, sent with every reason except `none` and `unknown`. The
  cookie is not cleared on these 401s, so every tab of the browser gets the same reason.
- What J-Wicket keeps to answer this is a bounded record per ended session, keyed by the token's
  digest: the reason and the time only, no user name, address, token or device data, and it never
  signs anyone in. It holds at most `max(64, 4 * max_sessions)` entries, each for at most the
  absolute limit, and is lost when the daemon restarts. A sign-in that replaces the browser's own
  session, and a shutdown, leave none.
- `GET /api/session` while signed out adds `ended: {reason, at}` when such a record exists.
- Idle time counts from the last foreground request that carries the session's CSRF token. A GET
  carrying `X-JWicket-Background: 1` is answered as usual but does not reset the idle clock; any
  other value, and any POST, is foreground. A request without the token never resets it
  ([architecture, gap 8](../architecture.md#15-known-gaps-in-the-current-code)). The header can
  only shorten a session, and only the sender's own (`BackgroundRequestTests` in
  `test_http_server.py`; `test_auth.py`). The browser sends it on every GET made without operator
  input since its last foreground request, so timed polls alone never keep a session alive; when
  the operator was active but no foreground request went out within 60 s, it sends one
  `GET /api/session` with the token to say so, at most once a minute. When the answer names
  another token (another tab of the browser signed in since, so the server did not count it), the
  browser takes it and sends the keep-alive once more
  ([`static/js/api.js`](../../src/jwicket/static/js/api.js)).

### 5.2 Sessions

**Parameters** (validated in [`sessions.device_filters`](../../src/jwicket/junos/sessions.py); any
other key is ignored):

| Query key | RPC parameter | Accepted value |
| --- | --- | --- |
| `src` | `source-prefix` | IPv4/IPv6 address or prefix; host bits are cleared (`10.10.3.4/16` becomes `10.10.0.0/16`); a bare address becomes /32 or /128. Brackets, a zone ID (`%eth0`) or an IPv4 part with a leading zero (`010.0.0.1`) is 400 on every Python; the browser takes brackets and a zone ID off before it sends an address, and reports a leading zero inline |
| `dst` | `destination-prefix` | Same |
| `sport`, `dport` | `source-port`, `destination-port` | 1 to 65535 (the RPC's range, 7.1). `0` is 400 "port 0 cannot be filtered on the device" |
| `proto` | `protocol` | `ah egp esp gre icmp icmp6 igmp ipip ospf pim rsvp sctp tcp udp` (the keywords the CLI reference lists, any case), or 0 to 255 |
| `app` | `application` | One of the 24 application types of the RPC (7.1): `dns ftp ignore mgcp-ca mgcp-ua ms-rpc pptp sun-rpc q931 ras realaudio rsh rtsp sccp sip sqlnet-v2 talk tftp http https smtp imap ssh telnet`, any case, sent lower-case. Anything else (`junos-https`, say) is 400 "app `<v>` is not an application type the device can filter on (for example https, ftp, dns); filter it in the browser instead." |
| `iface` | `interface` | `^[a-z][a-z0-9-]{1,9}(\d+(/\d+){0,3})?(\.\d{1,5})?$` |
| `limit` | (not sent) | Default 500, clamped to 1..2000. Rows on one node; sessions on a multi-node reply, whose both copies are kept (below) |
| `scope` | (not sent) | Only `root`; anything else is 400 |
| `rows` | (not sent) | `list` (the default) or `none` (the summary-only read below); anything else is 400 "rows must be list or none" |

**One poll at normal pressure.** The diagram uses the normal 500-match cap. Under elevated or
unknown pressure the cap is 200 and the list floor rises to 3 s. At high pressure an unfiltered list
gets a pressure 429 before any RPC. A filtered list needs an explicit count of at most 100 matches
on every node. A missing, failed or larger count also gets a pressure 429. Recheck admission after
counting and before the list RPC (5.8.3).

```mermaid
flowchart TD
    Q["GET /api/sessions with validated filters"] --> RU{"This web session read the same filters and limit at this level under 1.5 s ago, or is reading them now?"}
    RU -- yes --> RR["200 with that read's payload, meta.reused (waits at most 5 s for a read in flight)"]
    RU -- no --> T{"Throttle: 1.5 s since this operator's last sessions read?"}
    T -- no --> E429["429 reason rate, Retry-After"]
    T -- yes --> W{"Device session free within 5 s?"}
    W -- no --> B429["429 reason busy, Retry-After: 2"]
    W -- yes --> S1["RPC 1: get-flow-session-information summary + filters<br/>gives the matching count"]
    S1 --> F{"Any device-side filter?"}
    F -- no --> G1["Gauge = this summary (cache it)"]
    F -- yes --> GC{"Cached gauge younger than 30 s?"}
    GC -- yes --> G2["Gauge = cached"]
    GC -- no --> G3["Extra RPC: unfiltered summary (cache it)"]
    G1 --> D{"summary denied or unsupported?"}
    G2 --> D
    G3 --> D
    D -- yes --> FR{"filtered, and the gauge read ok?"}
    FR -- yes --> FX["sessions.status = filter-rejected, rows = [ ], no list RPC"]
    FR -- no --> DS["sessions.status = that state, rows = [ ], no list RPC"]
    D -- no --> M{"matching count known?"}
    M -- "yes, at most 500" --> L["RPC 2: get-flow-session-information + filters<br/>parse, keep the first limit rows (sessions on a multi-node reply)"]
    M -- "yes, above 500" --> R["sessions.status = refused (reason over-limit), rows = [ ]"]
    M -- no --> A{"filtered, and the gauge's active count at most 500?"}
    A -- yes --> L
    A -- no --> CU["sessions.status = count-unknown (reason summary-failed, no-count-over-limit or no-count), rows = [ ]"]
```

The matching count is the summary's `displayed-session-count` (what a filtered summary returns);
with no filters and no such element, it is the summary's `active-sessions`. Each is summed over the
SPUs of one node; on a chassis cluster the largest node's value is used, because each node holds a
copy of every session (section 7.5).

**The match guard is not the row limit.** Both are 500 by default, but they act at different points:

| | Match guard (`max_listed`) | Row limit (`limit`) |
| --- | --- | --- |
| Set by | J-Wicket; no parameter changes it | The request |
| Value | `MAX_UNFILTERED` (500) at normal pressure, 200 at elevated or unknown, 100 on every node at high | Default 500, clamped to 1..2000 |
| Applied | Before the list RPC, to the matching count, filtered or not | After the whole list is read and parsed, to its sessions |
| When exceeded | No list RPC: `refused` (at high pressure, the pressure 429) | `ok` with the first `limit` sessions and `truncated: true` |
| Protects | The routing engine | The browser |

So `limit=2000` does not make a table of 600 matches listable, and `limit=50` with 300 matches still
makes the device send all 300.

**The guard fails closed** ([`live._guard`](../../src/jwicket/live.py)). A denied or unsupported
summary gives `sessions` `{status: denied | unsupported, message, rows: []}` and no list RPC: the
list is the same RPC at the same privilege. The exception is a filtered request whose table-wide
gauge read ok: the device reads the whole table but not this filtered read, so the answer is
`filter-rejected` (below), still with no list RPC. Whether an invalid parameter value makes Junos
answer "syntax error", which J-Wicket classifies as unsupported, is **inferred**; that is why this
state is used only for filtered requests. When the match count is unknown (the summary failed, for
example by timing out, or its reply had no count), the answer is the status `count-unknown` with a
`reason`, a message saying why, and no list RPC. The one exception there is a filtered request
whose gauge active count is known and within the current cap at normal, elevated or unknown
pressure. Every match is an active session, so the match is bounded too. This closes open question 1.

`count-unknown` reasons, decided in this order:

| `reason` | When | Extra fields | What it means for the next poll |
| --- | --- | --- | --- |
| `summary-failed` | The counted summary failed in a way other than denied or unsupported, a timeout included | `summary_status`: that summary's state | Transient: the next poll may count |
| `no-count-over-limit` | Filtered; the filtered summary has no count, and the gauge's active count exceeds the current cap | `active`: the gauge's count | Changes only as the table shrinks; a narrower filter does not help |
| `no-count` | Every other case: the summary has no usable count and no gauge bounds it | none | Permanent for this reply format |

Each also carries `max_listed` and `rows: []`. `refused` carries `reason: "over-limit"` and
`max_listed`. This panel field records the cap used for the decision. `filter-rejected` carries `summary_status` (`denied` or `unsupported`), `filters`
(the same dict as `meta.device_filters`, keyed by RPC parameter name) and the message "The device did
not accept the filtered read (`<k>=<v>`, ...) although it reads the whole table. Remove the device
filters, or filter in the browser instead." The browser maps the RPC parameter names back to query
keys: `source-prefix` is `src`, `destination-prefix` `dst`, `source-port` `sport`,
`destination-port` `dport`, `protocol` `proto`, `application` `app`, `interface` `iface`.

**Response:**

```json
{
  "meta": {"read_at": "2026-11-24T06:00:00Z", "read_as": {"user": "alice", "backend": "netconf"},
           "fixture": false, "suggested_interval_s": 15, "read_s": 0.494,
           "device_filters": {"destination-port": "443"},
           "limit": 500, "min_interval_s": 1.5, "max_listed": 500, "rows": "list",
           "sample_id": "c2e46e4bf764e238b922bc2756af0d31",
           "rpc_attempts": {"summary": 1, "gauge": 0, "list": 1},
           "timing_ms": {"summary_rpc": 35.1, "list_wait": 0.012, "list_rpc": 450.5,
                         "normalize": 7.3, "read_total": 493.8}},
  "summary": {"status": "ok", "active": 1342, "max": 65536, "failed": 0, "matching": null,
              "valid": 1300, "invalidated": 42,
              "read_at": "2026-11-24T05:59:41Z", "cached": true},
  "matching": 87,
  "sessions": {"status": "ok", "rows": ["<session row>"], "returned": 87, "sessions_returned": 87,
               "truncated": false, "device_count": 87}
}
```

- `meta.max_listed` reflects the pressure level when the original reply was built (500, 200 or 100).
  It can differ from the guard's limit if the level changes during a read. `meta.rows` is `list` or `none`.
- `summary` is the table-wide gauge (`active`, `max`, `failed`, `matching` from the reply that
  produced it) or a panel error `{status, message}`. An ok gauge also has `read_at`, the time it was
  read, and `cached`: `true` when this response reused the gauge (a filtered poll within 30 s of
  the gauge's read, or a summary-only read within 5 s of it, 30 s at high pressure), `false` when this response read it. That
  answers open question 10. `active`, `max` and `matching` are the largest node's values.
  `valid` and `invalidated` are separate counts where reported, otherwise `null`. On a cluster,
  each is a per-field maximum across nodes, so their sum can differ from `active`. `failed` is
  the sum over the SPUs of one node; with more than one node it is `null`, because J-Wicket never
  combines counts across nodes and whether each node counts its own failures is **unknown**. With
  more than one node the summary also has `nodes: [{node, active, max, failed, matching}]`, each
  node's `failed` included.
- `matching` is the count used for the refusal decision, or `null`.
- `sessions.status` is `ok`, `refused`, `count-unknown` or `filter-rejected` (each with `message`
  and the fields above), `denied`, `unsupported` or `failed` (with `message`), or `not-requested`
  (the summary-only read). `rows` is always present.
- `returned` counts every `flow-session` in the reply, and `sessions_returned` the distinct session
  ids among them (the same number on one node). `device_count` is the reply's
  `displayed-session-count`, summed over one node's SPUs, of the largest node, or `null`; with more
  than one node the list also has `nodes: [{node, device_count}]`.
- A list reply J-Wicket cannot read is `{status: "failed", reason: "unreadable-list", message,
  rows: []}`, never `ok` with no rows, so the browser keeps the last good rows and read time and marks
  no session ended ([`sessions._list_counts`](../../src/jwicket/junos/sessions.py)). It is
  unreadable when the reply, or a node of it (`multi-routing-engine-item`), has no
  `flow-session-information`; when a node's `displayed-session-count`, summed over its SPUs, is not
  a number or differs from the `flow-session` elements it holds; or when a node has neither rows nor
  a count. The check is within the one list reply, never against the earlier summary, whose active
  count includes invalidated sessions and which flows may have changed since. A list with a count of
  0 and no rows is a valid empty list. Both recorded lists carry a count equal to their rows
  (**verified**: SRX4100 25.2R1-S1.4, vSRX 24.4R2-S3.5); that every release and a cluster's per-node
  list do the same is **inferred** (Q-REL-01). The browser also reads an `ok` list with no rows and
  a `device_count` above 0 as unreadable.
- On one node, `rows` holds the first `limit` rows and `truncated` is true when `returned` exceeds
  `limit`. On a reply with more than one node, `limit` counts sessions: `rows` holds both copies of
  the first `limit` session ids, in the order the ids appear on the first node (then ids only a later
  node holds), and `truncated` is true when `sessions_returned` exceeds the ids kept. The per-node
  layout of a list reply is **inferred** (7.5). The full reply is still transferred and parsed before
  the cap, so `limit` bounds the browser's work, not the device's.

**Summary-only read** (`rows=none`, [`live._summary_only`](../../src/jwicket/live.py)).
The Overview and Sessions during pressure backoff read the table-wide gauge without the list.

- Any non-empty `src`, `dst`, `sport`, `dport`, `proto`, `app`, `iface` or `limit` is 400 "rows=none
  reads the table-wide summary only; it takes no filters.", before any RPC and without using a read
  slot.
- The independent `sessions-summary` bucket has a floor of 1.5 s per operator, raised to 5 s at
  high pressure. List and gauge requests do not consume one another's rate allowance.
- A cached gauge costs no RPC when younger than 5 s (30 s at high pressure). Otherwise one
  unfiltered summary refreshes the gauge.
- At normal pressure the body is `{meta: {..., rows: "none", device_filters: {}, max_listed: 500, limit: 500,
  min_interval_s: 1.5}, summary, matching, sessions: {status: "not-requested", rows: []}}`, where
  `matching` is `summary.active` when that is a number, else `null` (a panel error, for example).

**Session row** ([`sessions._session`](../../src/jwicket/junos/sessions.py))

The parser indexes each session's immediate fields and the fields in each wing. A named field
keeps its first occurrence, including an empty first value. The parser preserves the order of
the wings. If `tunnel-information` supplies the tunnel, the parser includes the unused `tunnel-id`
in its original position among the bounded extras. The response uses the per-node counts already
checked against the complete list, even when the caller requests fewer rows.

| Key | Meaning |
| --- | --- |
| `id` | `<location>:<session-id>` when a location is known, else the session id; unique within a reply even when both cluster nodes report the same session. `null` when the row has no `session-identifier`, whatever its `location` (#141): the Sessions table cannot key such a row, so it leaves it out and a notice says how many, and Zone pairs counts it as missing (Spec 009 section 6.2) |
| `session_id`, `location` | Device session id; `node0`, `node1`, an SPU label such as `on FPC0 PIC1:`, or both |
| `status`, `state`, `validity` | Three fields, one element each ([`sessions._session`](../../src/jwicket/junos/sessions.py)); by the owner's decision of 2026-11-26 ("Yes, separate column"), State stays the HA state only and the session's validity is its own field and its own column. `status` from `status`. `state` is the HA state, from `session-state` only, else `null`: the 24.4R2 YANG describes that element as the HA state (Spec 005 DF-05), and Juniper's extensive CLI sample shows `State: Backup` beside `Session State: Valid` for one session (Spec 005, concept `session-state-status`); that `state` holds an HA role is **inferred** from those two sources. `validity` from `sess-state` only, else `null`; that it is the CLI's "Session State" is **inferred** from its name and value. Both recorded lists are brief-style and carry `status` (`Normal`) and `sess-state` (`Valid`) in every row, and no `session-state` (**verified**, [SRX4100](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-flow-session-information.xml), [vSRX](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/get-flow-session-information-filtered.xml)), so on them `state` is `null` and `validity` is `Valid` ([`test_recorded.py`](../../tests/test_recorded.py), [`test_recorded_vsrx.py`](../../tests/test_recorded_vsrx.py)). Which output styles, platforms or cluster replies carry `session-state`, and what `sess-state` values other than `Valid` mean: **unknown** (Q-REL-01). In the browser ([`views/sessions.js`](../../src/jwicket/static/js/views/sessions.js)) the status dot and the Validity column treat `Valid` (or no validity) as normal and any other value as amber; State (the HA state) never colours the dot, is named in the dot's label and shown in the detail panel beside Validity, and its HA-role check (`sessionRole` in [`query.js`](../../src/jwicket/static/js/query.js)) matches only `Active` or `Backup` in `state` and `status` and never reads `validity`. The query language has `validity` (alias `sess-state`) beside `state` (alias `status`) |
| `policy`, `policy_index` | `name/index` split on the last `/`; index `null` when absent. The documented `name/n` form (for example `pre-id-default-policy/n`) gives policy `name` and index `null`, since what `n` means is not documented; `N/A` stays whole |
| `timeout`, `configured_timeout`, `start_time`, `duration` | Integers where parseable; `start_time` raw |
| `application` | `application`, else `dynamic-application-name` |
| `in`, `out` | Wings: `{direction, src, sport, dst, dport, proto, iface, packets, bytes, tunnel, extra}`. `in` is the wing whose direction starts "In", else the first wing with neither label (legacy replies), else `null`; `out` the one starting "Out", else `null`. A labelled wing fills only its own side, so a reply with only an `Out` wing has `in: null` and is not counted twice ([`sessions._session`](../../src/jwicket/junos/sessions.py), #138; that such partial replies occur on hardware is **unknown**). `tunnel` is a string: `tunnel-information` where the wing has it, else `tunnel-id`, verbatim, else `null`. Neither recorded list carries `tunnel-information`: both carry `tunnel-id` and `tunnel-type` in every wing, and the vSRX list also `tunnel-info` in its `Out` wings (**verified**, [SRX4100](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-flow-session-information.xml), [vSRX](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/get-flow-session-information-filtered.xml)). On them `tunnel` is `"0"` where `tunnel-type` is `None`, and the redacted id on the vSRX `Out` wings, where `tunnel-type` is `IPsec` and the interface `st0.0`. That `tunnel-id` names the wing's tunnel, and that `0` means none, is **inferred** from those names and values; what `tunnel-info` holds, and how either id relates to an IPsec SA or an `st0` unit, is **unknown** (Q-REL-01). A wing's `extra` holds up to 24 scalar wing children the model does not name (first 200 characters each), the same rule as the row's `extra`: on the recorded replies `tunnel-type`, `tunnel-info`, `conn-tag`, `gateway`, `route` and the rest, and `tunnel-id` too when `tunnel-information` filled `tunnel`. Until 2026-11-26 `_wing` dropped these fields and `tunnel` read only `tunnel-information`; the two changes are additive (a new key, and a value where there was `null`). The Sessions view shows `tunnel` beside the interface unless it is `0`, as before, and does not yet render or export a wing's `extra`, which is in the API reply |
| `nat` | `{source, destination}` inferred from the wings (section 7.6) |
| `extra` | Up to 24 scalar child elements the model does not name (first 200 characters each), shown, never dropped. `session-state` and `sess-state` are both modelled, so neither is repeated here; until 2026-11-26 `sess-state` sat here, and `validity` is the additive key that replaces it |

### 5.3 Log sources

`GET /api/logs/sources` reads `get-software-information` (model and release, cached 10 minutes,
a failure too) and the configuration with `LOGS_FILTER` (`system/syslog`, `security/log`), then
caches the result for 60 s per web session. A failed read is cached per web session as well:
`denied` or `unsupported` for 60 s, any other failure for 10 s, a lost device session never. It
has no read floor of its own; the success and failure caches bound it, so a class that cannot read
the log configuration sends one configuration read per minute, not one per request. A
configuration reply with no `<configuration>` element is a failed read ("The device's reply could
not be read."), not an HTTP 500.

```json
{
  "meta": {"read_at": "...", "read_as": {"user": "alice", "backend": "netconf"}, "fixture": false, "suggested_interval_s": 5},
  "sources": {
    "status": "ok",
    "files": [
      {"id": "file:messages", "name": "messages", "contents": ["any notice", "authorization info"], "match": null, "structured_data": false, "group": null, "inactive": false},
      {"id": "file:traffic-log", "name": "traffic-log", "contents": ["any any"], "match": "RT_FLOW_SESSION", "structured_data": true, "group": null, "inactive": false}
    ],
    "traffic": {"mode": "event", "mode_inactive": null, "effective_mode": "event", "mode_basis": "set in the configuration",
                "streams": [], "report": false, "report_inactive": false, "format": null, "disabled": false,
                "where": "Traffic logs are handled by the routing engine: they are expected in the security log buffer and in any syslog file that takes them (for example one matching RT_FLOW). Inferred from the documentation; not yet confirmed on a device."},
    "databases": [{"id": "buffer", "name": "Security log buffer (routing engine)"}],
    "self_noise": "Junos logs every NETCONF request as UI_NETCONF_CMD, ..."
  }
}
```

- `files`: one per `system syslog file` whose name matches `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`;
  path-like names are dropped. A deactivated file (or a deactivated `system` or `syslog`) is still
  listed, with `inactive: true`: Junos no longer writes it, but it may still be on disk and
  readable. If none is named `messages`, a `messages` entry is added with `assumed: true`.
  `contents` is `"<facility> <severity>"`. `group` is always `null` today.
- `traffic.mode` is the configured mode, or `null` when it is unset or deactivated; a deactivated
  mode is named in `mode_inactive`. `effective_mode` and `mode_basis` fall back to the documented
  default ([`logs.default_mode`](../../src/jwicket/junos/logs.py)), by exact model name: `event` on
  vSRX (the basis also mentions the conflicting general statement); `event` on SRX100, SRX110,
  SRX210, SRX220, SRX240 and SRX650; `stream` on SRX1400, SRX3400, SRX3600, SRX4100, SRX4200,
  SRX5400, SRX5600 and SRX5800; on SRX300, SRX320, SRX340, SRX345, SRX550 and SRX550M `event`
  before 18.3R3 and in 18.4R1, 18.4R2, 19.1 and 19.2R1, `stream` otherwise; on SRX1500 `event`
  below 15.1X49-D140, `stream` otherwise. Models the reference does not name (SRX380, SRX1600,
  SRX2300, SRX4120, SRX4300, SRX4600, SRX4700 and others), and release-dependent models whose
  release is unknown, get `null` with the reason.
- `traffic.streams[]`: `{name, host, port, file, radius, format, category, inactive}`. `file` is a
  local stream file (the XML tag J-Wicket reads, `localfilename` or `name`, is unverified);
  `radius` a RADIUS destination's primary address.
- `traffic.report_inactive` is true when `security log report` is deactivated; `traffic.disabled`
  when `security log disable` is in effect.
- `traffic.where` is one sentence for the operator. Disabled: "Security logging is disabled in the
  configuration (security log disable), so the device writes no new security logs. Records written
  before it was disabled may still be readable below." Stream: "Traffic logs are streamed off the
  device to `<hosts>`", "sent to the RADIUS server(s) `<addresses>`" and "written to local stream
  file(s) `<files>` on this device (J-Wicket cannot read stream files yet)", joined with "and",
  ending "; they are not stored here." in pure stream mode without a local file (plus "On-box
  reporting keeps a local copy." when `report` is set). Stream-event: the same, ending with a full
  stop. Event: as in the example, marked inferred. Unknown: "The security log mode is not set and
  `<basis>`; check 'show security log' on the device." A deactivated mode adds "The configured mode
  `<mode>` is deactivated, so it is not in effect."
- `databases` holds `report` (with `types`) whenever `security log report` is configured and active,
  in any mode and on any model: hiding a configured database would make "not shown" look like "not
  there". Where Feature Explorer 8049 does not cover the model or the mode (anything but `stream` on
  vSRX, the SRX300 line, SRX380, SRX1500, SRX1600, SRX2300 and the SRX4000 line), it carries a
  `note` that reads may fail. Before 23.1R1 it has `supported: false` and a `note` saying the
  in-detail queries were introduced then. `buffer` is there when the effective mode is `event` or
  `stream-event`. Both carry `disabled: true` under `security log disable`.
- On failure `sources` is `{status: denied | unsupported | failed, message}`.

### 5.4 Reading logs

**Syslog file** (`source=file:<name>`; [`logs.tail`](../../src/jwicket/junos/logs.py)):

| Parameter | Rule |
| --- | --- |
| `<name>` | Must be one of `sources.files` (including the assumed `messages`) |
| `cursor` | `<count>:<12 hex digits>`, from the previous response |
| `lines` | Default 500, clamped to 1..2000 |
| `contains`, `exclude` | Newline-separated, at most 4 terms of at most 120 characters each; case-insensitive substring |

One `get-log` returns the whole file. After NETCONF decoding, J-Wicket refuses text with more than
4 Mi characters before splitting it; the panel reports that the file is too large. This limits
J-Wicket's line processing and caching, not Junos retrieval or PyEZ's NETCONF decoding. Keep on-box
log files small using the Junos logging rotation policy. For accepted replies, J-Wicket strips
control characters (keeping tab), drops leading and trailing blank lines, keeps the newest 5000
lines (`MAX_WINDOW`), then applies the cursor and substring filters in the daemon. A regular
expression from the browser never runs on the device.

```json
{"meta": {"...": "...", "source": "file:traffic-log", "min_interval_s": 1.5, "structured_data": true, "self_noise": "..."},
 "log": {"status": "ok", "lines": ["..."], "cursor": "4211:3f9a0c21b7d4", "reset": false, "dropped": 0, "window": 4211, "scanned": 12}}
```

```mermaid
stateDiagram-v2
    [*] --> FirstRead: no cursor
    FirstRead --> Following: scan whole window, return newest matching lines, issue cursor
    Following --> Following: line at cursor position has the cursor digest, return lines after it
    Following --> Searching: position moved (window slid or file rewritten)
    Searching --> Following: digest found further back, return lines after it
    Searching --> Reset: digest not in window (rotated)
    Reset --> Following: reset true, return newest matching lines of the new window
```

- `dropped` counts matching lines beyond `lines` (oldest dropped first).
- `window` is the number of lines kept; `scanned` the number examined after the cursor.
- The cursor is the line count and a SHA-256 prefix of the last line. When the window slides, the
  search finds the most recent identical line, so repeated identical lines can be skipped. Lines
  that rotated out between two polls are not recovered; `reset` says so.
- An empty file has no last line, so its `cursor` is null. The browser then drops the cursor it
  holds, and its next read sends none and starts at the file's first line. It announces a rotation
  once, and marks it in the stream before the first line shown after it.

**On-box report** (`source=report`): `type` is one of `session-all` (default), `session-close`,
`session-create`, `session-deny`, `screen`, `idp-all`, `utm-all`, `ipsec-vpn`, `threat`, `all`, and
selects RPC `get-sec-log-report-detail-<type>`. Parameters: `count` (default 500, 1..2000),
`start` and `stop` (`YYYY-MM-DDTHH:MM:SS`), `expression` (at most 256 bytes of
`A-Z a-z 0-9 _ . : / = ! < > & | ( ) -` and space). They are sent as RPC parameters
`count`, `start_time`, `stop_time`, `expression`, never as CLI text. A first read (no `start`)
also sends `descending`, so that `count` takes the newest records, and puts the lines back in time
order, oldest first; with `start` (live polls) the device's default order is kept. The detail
RPCs have a `descending` leaf ("Sorted in descending order", **verified** for
`get-sec-log-report-detail-session-all` in the 24.4R2 security RPC YANG); that the default order is
oldest first is **inferred** (Q-LOG-01). The response's `log` is `{status, lines (newest 2000),
type, cursor: null, reset: false}`. There is no cursor: the browser moves `start` to the newest
line's time and removes duplicates. `source=report` is accepted even when `sources.databases` does
not offer it; the device's answer then decides the state. When the sources say the release is
before 23.1R1 (`supported: false`), the answer is `{status: "unsupported", message, lines: []}`
without an RPC.

**RE buffer** (`source=buffer`): `since` (`YYYY-MM-DD.HH:MM:SS`) is sent as `newer_than` to
`get-security-log-information`. The response's `log` is `{status, cursor: null, reset: false,
events, lines, disabled}`: `events` are structured (`time, id, message, severity, result, user,
interface, protocol, policy, src, sport, dst, dport, process, pid`), `lines` render each as
`<time> <process>[<pid>]: <id>: <message>`, both capped at the newest 2000. `disabled` is true when
the reply carries `security-logs-disabled`.

**Explicit states for logs:**

| State | Where it shows |
| --- | --- |
| `denied`, `unsupported`, `failed` | `sources.status`, or `log.status` with `lines: []` and `message`. While the sources read fails, every `/api/logs` request answers 200 with that state (one 1.5 s bucket for all sources) |
| `reset: true` | File rotated or rewritten; the browser must say so |
| `dropped > 0` | More lines matched than were returned |
| `assumed: true` | `messages` is not in the configuration; reading it may fail |
| `disabled: true` | Security logging is disabled: in the buffer reply, in `traffic`, and on the `report` and `buffer` sources |
| `inactive: true` on a file or stream; `mode_inactive`, `report_inactive` | Deactivated in the configuration, so not in effect |
| `note` on `report`; `supported: false` | The documentation does not cover this model or mode; the release is before 23.1R1 |
| No `report` / no `buffer` in `databases` | Not configured (report), or not event or stream-event mode (buffer); `traffic.where` explains |
| `effective_mode: null` | Mode not set and the model's default is not documented |
| 400 | Unknown source, bad file name, bad cursor, `lines` or `count`, too many terms, bad report type, time or expression, bad buffer `since`: all before any device read. A well-formed file name that is not configured: after the sources read |

### 5.5 Rate limits and device cost

| Read | Minimum interval (server) | RPCs per poll |
| --- | --- | --- |
| Sessions, unfiltered | 1.5 s per operator | 2 (summary, list); 1 when refused, `count-unknown`, denied or unsupported |
| Sessions, filtered | 1.5 s per operator | 2, plus 1 unfiltered summary at most every 30 s (so up to 3); no list when `filter-rejected` |
| Sessions, summary only (`rows=none`) | 1.5 s per operator, in its own bucket | 1 unfiltered summary, or 0 when the gauge is less than 5 s old |
| Log file | 1.5 s per operator per source | 1 `get-log` (whole file), plus the sources refresh: 1 configuration read at most every 60 s and 1 software read at most every 10 min (so up to 3) |
| Report, buffer | 1.5 s per operator per source | 1, plus the sources refresh; 0 for a report on a release before 23.1R1 |
| Logs while the sources read fails | 1.5 s per operator, one bucket for all sources | 0 within the failure cache (60 s denied or unsupported, 10 s otherwise), else 1 configuration read |
| Sources | no floor; success cache 60 s, failure cache 60 s or 10 s | 1 configuration read on a cache miss, plus 1 software read at most every 10 min |
| Health (5.7) | 5 s per operator | 2 (`get-route-engine-information`, `get-performance-summary-information`); the Overview polls every 10 s (`suggested_interval_s` 10) |

**Session lists are paced by their own cost.** A session list reply's `meta.read_s` is how long the
read took on the server, from the counted summary to the end of the list, including any wait for the
daemon's list slot; its `suggested_interval_s` is three times that, rounded up to whole seconds, and
at least 15 (`live.sessions_interval_s`). On the SRX4100 the routing engine ran about 54 points
busier during list reads at 100 and about 400 rows (estimated from the 15 December 2026
[evidence](../evidence/2026-12-15-session-polling/operator-report/README.md#13-follow-up-interval-test-on-the-srx4100-15-december)),
which suggests about 13.5 extra busy points if a read occupies a quarter of each cycle.
This estimate remains unverified. The interval test crossed the zero-idle stop rule. It cannot
qualify the paced build. A joined or reused reply carries the original read's figures.

Sessions defaults to Auto. The wait starts at completion and is the largest of `suggested_interval_s`,
`meta.min_interval_s` and the selected floor (30 s or 60 s if set). Apply the rule to refused and
failed list replies too. For example, 5.667 s at the API's millisecond precision gives 17.001 s
before rounding, so the wait is 18 s. A failed panel can update the pace while the last good rows
remain visible. A 429 cannot shorten the wait, and `Retry-After` can extend it. Logs poll at
`suggested_interval_s` (5 s) by default and offer 2, 5, 10 and 30 s; they never go below
`meta.min_interval_s`. The browser polls nothing faster than `meta.min_interval_s`.
The table above covers normal pressure. Section 5.8 describes
the raised Sessions floors and the pressure 429. The Overview reads its session gauge with `rows=none` every 30 s
and the list (for top policies) every 120 s while it is shown: 3 session RPCs a minute, which is
owner decision OD-10's default (the owner may veto it; a faster gauge costs one RPC per read). The
System health tile's reads (5.7) come on top of that. Each RPC
can add a `UI_NETCONF_CMD` line on the device (7.12). Each
operator's reads are serialised on their session lock; a request that cannot have it within 5 s
gets 429 instead of queuing. No more than two authenticated device-read handlers per account may
run or wait at once, across endpoints and web sessions. The limit is below the listener capacity,
so admitted read handlers from one account cannot occupy every slot. The read floors are per web
session, so every tab and window holding the same cookie shares them.

**A read just made, for the same web session's other tabs** ([`api.reuse_or_wait`](../../src/jwicket/api.py)).
A request that asks for exactly what this web session read moments ago gets that read instead of a
429: 200, the stored payload with its own `meta.read_at`, and `meta.reused: true`. No device turn,
no read slot and no audit line (owner decision OD-06: the default, which the owner may veto, is not
to audit a reply no device read produced).

| Read | Same read when | Window |
| --- | --- | --- |
| Sessions list | the same device filters, `limit` and pressure level | 1.5 s |
| Summary only | the same pressure level (it takes no filters) | 1.5 s |
| Log file | the same file; the stored value is the file's cleaned lines, and each request runs its own tail with its own cursor, line count and terms | 1.5 s |
| Report | the same type, count, start, stop and expression | 1.5 s |
| Buffer | the same `since` | 1.5 s |

- One request per endpoint and log source can wait for an identical read already running
  in the same web session: up to 25 s (`SESSION_LIST_JOIN_WAIT_S`, open question 23 Option A,
  owner-decided 2026-12-24) for a session list, and up to 5 s (`SESSION_WAIT_S`) for other endpoints. It receives the completed result directly, with the original read time
  and `meta.reused: true`, even if the cache window elapsed during the RPC. For session lists
  the waiting tab also receives `meta.joined: true`. Only that tab's response carries this flag.
  It distinguishes a newly completed list from a later cache hit for Zone pairs. A second waiter, a
  timeout or a read that ends without a payload gets the busy 429. Ending the web session wakes
  the waiter without handing it the result. For later requests the window still starts when the
  original read began. See [`SlowListTests`](../../tests/test_live.py) for the slow-list cases and
  [`test_session_tabs.py`](../../tests/test_session_tabs.py) for a reading tab that closes, fails or signs out.
- If the waiter times out while its identical Sessions list is still pending, the busy 429 also
  carries `join_age_ms`, elapsed monotonic milliseconds since that list's admission. Other busy
  responses omit it. It carries no query, identifier or result. The 25 s session-list join wait bound (`SESSION_LIST_JOIN_WAIT_S`) and
  two-second Retry-After stay in force. Since session lists are paced (below), the browser does not
  use it.
- After a busy 429, [Sessions](../../src/jwicket/static/js/views/sessions.js) waits its paced
  interval (three times the last read, at least 15 s, or the operator's longer choice), or
  Retry-After if that is longer. Before session lists were paced, the browser polled every 5 s and
  aimed its first retry after a busy reply at the end of the list still running, estimated from the
  previous read of the same query, so that the retry joined the list instead of starting another.
  The paced rhythm retired that estimate. A [replay model](../../tests/js/sessions-join.test.mjs) of two
  tabs of one web session for an hour, on measured browser read times, shows that what it would save
  depends on the aim (percentages compare it with the paced retry):

  | Read times | Scenarios | One tab | Two tabs, paced retry | Retry 4 s before the estimated end | Retry 2.5 s before it |
  | --- | --- | --- | --- | --- | --- |
  | 21 vSRX reads of 20 to 24 s ([B series](../evidence/2026-12-15-session-polling/operator-report/data/browser_reads.txt)) | 210 | 8,240 lists | 12,359 | 11,073 (10.4 % fewer) | 12,720 (2.9 % more) |
  | 146 complete unfiltered SRX4100 reads of 5 to 13 s ([15 December interval test](../evidence/2026-12-15-session-polling/operator-report/data/srx4100_interval_browser_reads.txt)) | 1,460 | 154,290 lists | 221,092 | 220,914 (0.1 % fewer) | 234,854 (6.2 % more) |

  These figures replace the ones the estimate was retired on (12,679, 15,392 and 12,774 lists; 231,658,
  221,743 and 240,987). That model gave a tab's second busy reply in a row a 15 s wait, where the view
  keeps the last list's pace. The 4 s aim is therefore no longer worse on the vSRX times.
- A busy reply costs that tab one paced wait of staleness and no device read. Two tabs of one web
  session that do not overlap each read the table: two tabs start about 1.4 times the lists of one on
  the SRX4100 times (about 151 an hour against 106) and 1.5 times on the vSRX times (59 against 39).
  This is a model, not a measurement. Browser read times stand in for acquisition times, and Q-LOAD-02
  still needs live traces. [`TwoTabCountTests`](../../tests/test_session_tabs.py) runs the real handlers
  in virtual time at 9.23 s and 23 s and starts the same lists as the model. Open question 23 Option A (owner-decided 2026-12-24) raises the
  identical session-list join wait from 5 s to 25 s so a second tab arriving during a running list
  joins it instead of receiving a busy 429 and starting an offset read.
- A different request within the floor still gets the rate 429.
- At most one stored read per endpoint (and log source) per web session, never shared between web
  sessions (login classes differ). It is not used after its window, and it is dropped when a request
  finds it expired, or once it is 2 s old (the longest window, inventory's) at the session's next
  request, its next stored read, or the reaper within 30 s, and with the session. Panel errors are
  stored like any 200, so the same failure is not asked again within the window. Holding a payload
  this long is owner decision OD-07: the default ships it, and the owner may veto it.
- `/api/health` keeps no such read: a second tab within 5 s gets the 429.

### 5.6 Audit

- `read_sessions` when the device filters or the sessions status change, not on every poll: user,
  source address, the device filters, row count, status. A Sessions view polling with the same
  filters writes one record, plus one each time the outcome changes (for example `ok` to `refused`).
  This answers open question 9. Before, every poll wrote a record of about 165 bytes (720 an hour
  at 5 s), so a 4 MB audit file kept about 34 hours of history with one operator polling and about
  8 hours with four (review measurement with the fixture backend). `status` can be any
  `sessions.status`, `filter-rejected` included. The summary-only read writes `read_sessions` with
  `filters: "summary-only"` and `rows: 0`, once per change of the summary's state, under its own
  mark.
- A reply reused from a read just made (5.5) writes no audit line: no device read happened.
- `read_log` on a session's first fresh read of a log source or report type, on peer or outcome
  changes, and again after 60 seconds of continued reading: user, source address, log source, report
  type when applicable, and status. Client-provided cursors and time windows do not suppress it.
  File logs take a cursor, not report or buffer time bounds.
- `read_health` when the outcome of either health part changes, not on every poll: user, source
  address, `route_engine` and `spu` status.
- `session_lost` when the device session ends during a read.
- Retention: with `[log] audit_file` unset (the default) the audit trail goes to the diagnostic
  log; with it set, it is a rotated file of about 4 MB at the defaults. How long that lasts is
  unmeasured ([SECURITY.md, known gap 9](../../SECURITY.md#known-gaps)).

### 5.7 Device health (Overview)

Added 2026-11-25 at the owner's request ("no CPU, RAM, other basic monitoring charts on the main
overview page"). The Overview's System health tile shows the routing engine's CPU (busy = 100 minus
idle, with user and system), memory (the device's own percentage, and used of total MB), load
average, temperature and uptime, and the data plane's CPU and memory per SPU (the mean when there
are several, and said so), with 10-minute charts of CPU and memory. J-Wicket computes no figure the
device did not report, except busy CPU and the mean over SPUs.

- `GET /api/health` answers 200 with `route_engine` and `spu`, each `{status: ok, engines|units}`
  or an explicit state. The parts fail independently: a class allowed one RPC and denied the other
  sees the one and a `denied` card for the other.
- `engines` has one entry per routing engine: `node` (cluster `re-name`), `slot`, `mastership`,
  `status`, `model`, `cpu {user, background, system, interrupt, idle, busy}`, `memory {total_mb,
  used_mb, util, buffer_util}`, `load [1, 5, 15]`, `temperature_c`, `cpu_temperature_c`,
  `uptime_s`, `last_reboot_reason`. The per-element `cpu-user1` to `cpu-idle3` the reply also
  carries are not interpreted: what they count (cores or threads) is not documented. Any number
  that is missing or not numeric is `null`.
- `units` has one entry per SPU: `node`, `fpc`, `pic`, `cpu`, `memory`, `flow_sessions`,
  `flow_max`, `cp_sessions`, `cp_max`.
- The browser keeps the samples for 10 minutes in memory for the page (leaving the Overview and
  coming back keeps them; a reload starts again). Thresholds: 75 % and over is shown amber, 90 % and
  over red, beside the number.
- On a cluster, or with two routing engines, the tile shows the master of the first node and says
  how many there are; each node's figures are in the payload. Per-node charts are not built.

### 5.8 Read pressure: backing off when the routing engine is busy

**Amendment of 2026-11-27, revised 2026-11-29. Accepted by the owner on 2026-11-29 (governance
D22).** The owner's answers to open questions 15 to 20 of the same day are written into
this section; open question 15 still needs the security reviewer (D1). Recorded with [ADR 0016](../adr/0016-reads-back-off-under-routing-engine-load.md). Every number in
this section marked P*n* is a provisional default, chosen without device data, and stays
provisional until Q-LOAD-04 measures it on a qualified platform and the owner writes the result
here.

**Revision of 2026-11-29.** The owner asked that the SRX itself be responsible for limiting
J-Wicket, with no part played by the browser, and that a taxed device answer 429. So the daemon,
which already runs on the routing engine, now reads CPU from the operating system it runs on
instead of sending `get-route-engine-information` (5.8.2), and a gated read at `high` is answered
429 with `reason: "pressure"` instead of 200 with a `deferred` table (5.8.3). The levels,
hysteresis and degrade table are otherwise those of 2026-11-27. Section 5.8.6 adds the Junos
features that bound management-plane load without J-Wicket, and says what they do not cover.

**Implemented for Sessions, Logs and the Overview in [#168](https://github.com/robertsonc/jwicket/issues/168).**
[The daemon](../../src/jwicket/app.py) starts one local sampler after binding and signals it to stop at
shutdown. Fixture servers use normal admission unless a test supplies a level. Without a working local
source the daemon uses `unknown`. It also ages the last sample on admission in case the sampler stalls.
Successful counted summary RPCs feed the latency baseline. A level transition generates a single
`read_pressure` audit entry with previous and new levels and reason codes.

[The Sessions handler](../../src/jwicket/live.py) checks the level before acquisition, after the count
and again after waiting for the daemon list slot. At `high` it refuses unfiltered lists before the
summary and requires an explicit filtered match count at or below P14 on each node. A small active
gauge alone cannot qualify a filtered read. An allowed narrow list keeps the elevated 3 s admission floor and
the cost-based suggestion of at least 15 s. Gauge-only requests retain a separate bucket. The [1.5 s reuse window](../../src/jwicket/api.py)
remains anchored to read start and excludes reads admitted under another level. A raised floor can
therefore return a rate 429 after ordinary reuse expires.

The Overview marks its background list `view=overview`, which is refused at every level but `normal`
(the marker only ever refuses more). A whole log file is refused at `high` before the configuration
read that would check its name, and again if the level rose while it waited. Report and buffer reads
are never refused: at `high`, with no log-sources answer cached, they go out without one. An older
answer is served with its own `sources.read_at`.

The API shares only the coarse level, in the `meta` of every Spec 004 response and in pressure
refusals. The richer metadata in 5.8.4 awaits review under open question 15, and so does the RPC
sampling fallback, whose level would come from one operator's own read. P1 to P14 are constants in
the code, not settings. During a pressure hold the Sessions view shows the prior list as stale, keeps the gauge
on its own summary request and breaks the row comparison across the gap. An idle view waits for
activity to resume before starting another read. The read-progress clock leaves out the time a read
waits for a hidden or idle tab. Fixture tests cover
[session lists](../../tests/test_pressure_admission.py), [the other reads](../../tests/test_pressure_reads.py) and
[the Logs and Overview views](../../tests/js/pressure-views.test.mjs). Q-LOAD-04
still has to establish B3, B6 and real-device backoff. No device qualification changes here.

**Two layers.** Both run on the SRX; the browser only obeys what it is told.

| Layer | What | Bounds | Does not bound | Who sets it |
| --- | --- | --- | --- | --- |
| 1. Junos ceilings (5.8.6) | NETCONF connection and rate limits; an lo0 or management-interface filter with a policer for J-Wicket's port | How many NETCONF sessions and new connections, and how many packets reach the listener | What one admitted RPC costs: one NETCONF session can still ask for a 500-row list (about 14 s on an SRX4100, up to 18 s) on a busy routing engine | The device's administrator, in the device configuration. J-Wicket never writes it |
| 2. J-Wicket admission (5.8.1 to 5.8.5) | The daemon samples routing-engine CPU locally, keeps a level, and slows or refuses its own expensive reads | J-Wicket's own RPCs, by cost, before they are sent | Load from anything else on the device | J-Wicket, from its settings |

#### 5.8.1 Levels

| Level | Means | Entered when (any one) | Left when |
| --- | --- | --- | --- |
| `normal` | No sign of pressure | Start; or a step down from `elevated` | n/a |
| `elevated` | The routing engine is working hard; expensive reads slow down | From `normal`: sustained busy at or above P1 (70 %) on one sample; short-window busy at or above P2 (85 %) on P8 (3) consecutive samples; or summary latency at or above P3 (3 times its normal baseline and at least 1.0 s) on two consecutive gated reads. From `high`: the step down below | Sustained busy at or below P1 minus P7 (15 points, so 55 %) on P8 consecutive samples, latency back under P3, and at least P9 (60 s) at the level: one step down, to `normal` |
| `high` | Expensive reads would compete with the device's own work; they are refused | From `elevated` or `normal`: sustained busy at or above P4 (85 %); short-window busy at or above P5 (95 %) on P8 consecutive samples; or a sample that times out or takes longer than P6 (2 s) | Sustained busy at or below P4 minus P7 (70 %) on P8 consecutive samples and at least P9 at the level: one step down, to `elevated`, never straight to `normal` |
| `unknown` | No CPU source works on this device (5.8.2). J-Wicket reads as at `elevated` (open question 16, decided) | Every source failed its start-up check, or the fallback RPC sample is denied and no operator's sample is younger than P11 (60 s) | A good sample: the level it gives |

- **Busy** is the share of CPU time not idle, over all CPUs the daemon's operating system sees.
  **Short window** is busy over the last sampling interval (P10); **sustained window** is an
  exponentially weighted mean of the short-window samples with a 60 s time constant, computed by the
  daemon. Both come from the same source (5.8.2), so they cannot disagree about what they count.
- **Consecutive samples** are P10 apart by construction. A short-window entry needs P8 of them
  (15 s at the defaults), longer than one list pull lasts (**inferred**; Q-LOAD-04 phase 2 measures
  it), so J-Wicket's own pull cannot trip a level alone.
- **Latency baseline** is the median duration of the last 20 counted-summary device turns taken at
  `normal` (P3's baseline). It is kept daemon-wide, since the summary is the same RPC for every
  operator, and kept apart for filtered and unfiltered summaries, which cost differently. Until 20
  exist the latency signal is off. It stays a signal of its own because mgd can be saturated while
  the all-CPU average is not (**inferred**: whether mgd is bound to one CPU is unknown).
- **Which routing engine.** The local sample sees only the routing engine the daemon runs on. On
  dual routing engines or a chassis cluster, that is the node serving the page; which node that is,
  and whether the other node's load should count, is open (Q-HA-02).
- On the way up a level may jump (`normal` to `high`). On the way down a change is one step, so a
  recovery from `high` passes through `elevated` for at least P9.

#### 5.8.2 Sampling

- **One sampler thread in the daemon, every P10 (5 s).** It runs whether or not anyone is signed
  in, sends no RPC, writes no `UI_NETCONF_CMD` line and gives mgd no work. It takes the first source
  below that passes a start-up check, says which in the start-up log and in `meta.pressure.source`,
  and never changes source while running.
  1. **`cp_time`**: the FreeBSD `kern.cp_time` counters (user, nice, system, interrupt, idle ticks,
     summed over CPUs), differenced between samples. Read with `ctypes` and `sysctlbyname` when
     `ctypes` imports on the device, otherwise by running `/sbin/sysctl -n kern.cp_time` as an
     argument list, with no shell, a fixed absolute path, a P6 timeout and nothing from a request in
     the command. The output must be exactly five non-negative integers; anything else is a failed
     sample. Neither path is shown to work on a device yet: the on-box probe of 2026-11-24 did not
     test `ctypes`, and running `sysctl` from an on-box process is Q-INST-05. Q-LOAD-04 phase 0
     checks both. **Phase 0 (2026-12-06, owner-verified) found both work** on the SRX4100, and
     that through `ctypes` the counters are 32 bits wide and wrap; the build differences them modulo
     that width, and leaves the `sysctl` path out (no subprocess; governance review queue).
     [Phase 0 record](../evidence/2026-12-06-srx4100-re-load-phase0/README.md).
  2. **`loadavg`**: `os.getloadavg()`, the one-minute load average, divided by `os.cpu_count()` and
     capped at 100 %. Python's standard library, no subprocess. It counts runnable processes, not
     busy time, so it serves as the sustained window only; there is no short window, and P2 and P5
     do not apply. Whether its thresholds should differ from P1 and P4 is Q-LOAD-04's to say.
  3. **`rpc`**: the sampler of the 2026-11-27 draft, kept only for a device where neither local
     source works. At most one `get-route-engine-information` per P10 for the whole daemon, taken
     before a gated read whose newest sample is older than P10, on the requesting operator's own
     NETCONF session ([ADR 0002](../adr/0002-junos-delegated-sign-in.md)); a `/api/health` read
     refreshes it for free. Short window `cpu-idle`, sustained `cpu-idle1`: that these are the
     shortest and a one-minute window is **inferred** from the recorded reply
     ([recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-route-engine-information.xml)),
     open question 21.
- **The local figure has to match the device's own.** On the SRX4100 the routing engine's recorded
  reboot reason reads `VJUNOS reboot`, which suggests Junos runs there as a guest (**inferred**). A
  guest's counters may not include time its host takes away, and `show chassis routing-engine` may
  compute busy differently. Q-LOAD-04 phase 1 records the local figure and the CLI side by side;
  until it agrees within its budget (B6), the local source is unqualified on that platform.
- **Shared level, private figures.** The level, the time it was entered, its reason codes and the
  source are daemon-wide and reach every web session: they describe what J-Wicket is doing with its
  own reads, as the busy 429 does today. Busy figures are different: the daemon reads them outside
  any login class, so a figure reaches a web session only when that operator's own `/api/health`
  read returned routing-engine CPU within P11. A class denied `get-route-engine-information` learns
  the level, never a number. It is not nothing: the level is derived from a device figure, and
  `high` with `sustained-cpu` tells that class that sustained busy is at or above P4, and `since`
  from when. The same class can already infer the level from the 429s and the raised floors, so
  hiding the label would hide little (**inferred**). On the `rpc` source the sample is taken on
  one operator's own session, so there the level derived from one class's read reaches another
  class. Open question 15.
- **Cost bound.** `cp_time` by `ctypes` and `loadavg`: no RPC and no new process, 12 reads a minute.
  `cp_time` by `sysctl`: 12 short processes a minute. `rpc`: at most 6 RPCs a minute daemon-wide and
  0 while nobody runs a gated read. Q-LOAD-04 measures each (B3).
- **A sample that times out or takes longer than P6, after the source passed its start-up check,
  counts as `high`** (`sample-slow`): a read that cheap taking that long is the strongest sign
  available. A source that fails three samples in a row is reported in the log and the level is
  held at its last value until it recovers or P11 passes, then becomes `unknown`.

#### 5.8.3 What changes at each level

Ranked by what each read costs the routing engine against what it gives the operator. Exports are
not in the table: they are browser-side downloads of what the tab already holds
([ADR 0007](../adr/0007-offline-capable-meaning.md)) and cost the device nothing.

| Read | `normal` | `elevated` (and `unknown`) | `high` |
| --- | --- | --- | --- |
| Session list (`rows=list`) | Cap `MAX_UNFILTERED` (500), floor 1.5 s, suggested three times the read and at least 15 s (5.5); at most one list RPC in flight for the whole daemon (another waits up to 5 s, then gets the busy 429; open question 18, decided) | Cap P12 (200); floor 3 s; same pacing as at `normal`; the same single list slot | Unfiltered: **429 `pressure`**, `Retry-After` P13 (30 s), no RPC sent. With a device-side filter: the filtered counted summary runs first, and the list follows only if `matching` is at most P14 (100); otherwise **429 `pressure`** (open question 17, decided). The view polls `rows=none` meanwhile |
| Counted summary and gauge (`rows=none`) | As 5.2 | As 5.2 | Floor 5 s; the gauge's cache 30 s for summary-only reads too. Never refused for pressure |
| Overview background list (top policies, every 120 s) | As 5.5 | **429 `pressure`**; the tile says the list is paused | **429 `pressure`** |
| Log file (`get-log`, whole file) | Floor 1.5 s, suggested 5 s | Floor 10 s, suggested 15 s | **429 `pressure`**, `Retry-After` P13 |
| Report and buffer (bounded by `count` or `since`) | Floor 1.5 s | Floor 5 s | Floor 15 s. Not refused: bounded, and what an incident needs |
| Log sources (configuration read) | Cache 60 s | Cache 300 s | No read while a cached answer exists; it is served with its age. With no cached answer, **429 `pressure`** |
| Health (`/api/health`) | Floor 5 s, suggested 10 s | Unchanged | Unchanged. Never refused for pressure |

- The browser honours the list's `Retry-After` independently of gauge requests. The
  [hold-off key](../../src/jwicket/static/js/api.js) separates `rows=none` from lists on the same
  path, and a pressure refusal of `view=overview` from the Sessions view's own list
  ([tests](../../tests/js/api-holdoff.test.mjs)). The Overview still spaces its reads 1.6 s apart. Logs
  and the Overview get a held read's refusal at once, unsent, so they say "paused" rather than
  "reading".
- After a pressure 429, [Sessions](../../src/jwicket/static/js/views/sessions.js) sets a monotonic
  list deadline using the longer of the paced wait and `Retry-After`. Increasing the selected floor
  can extend that deadline. A single timer waits the shorter of 15 s and the remaining hold.
  While time remains, request only `rows=none` without filters or limit, then schedule again.
  At expiry the list takes priority. Gauge responses leave the deadline, rows, list age and
  rate baseline untouched. Repeated pressure refusals retain the latest gauge and renew the hold.
- A pressure 429 is not a failure in the view's sense: the last rows stay, dimmed, with their age,
  and the red line of 5.8.4 shows. A rate 429 inside a raised floor is unchanged: `reason: "rate"`,
  `interval_s` set to the floor in force, plus `pressure_level`.
- Floors stay per web session as today; what bounds the total is the daemon-wide single list slot,
  at every level, and the refusals at `elevated` and `high`. The owner expects two operators at
  most in practice (one SOC, one administrator; 2026-11-29); the slot still bounds the default
  `max_sessions` of four. P12 is 200 matches, two fifths of the normal cap of 500 (D25).
  Device cost need not scale with that fraction. P12 stays provisional until Q-LOAD-04 phase 4.
- A pressure refusal is audited once per level change (`read_pressure`), not per request.
- Spec 001's reads are not changed by this section (open question 19, decided: left out until
  Q-LOAD-01 shows its configuration read is heavy).

#### 5.8.4 What the API and the operator see

Every Spec 004 response's `meta` gains:

```json
"pressure": {"level": "high", "since": "2026-11-29T05:40:10Z", "reasons": ["sustained-cpu"],
             "source": "cp_time", "sampled_at": "2026-11-29T05:41:02Z",
             "re_busy": 88, "re_busy_sustained": 91}
```

A gated read refused for pressure answers HTTP 429 with header `Retry-After: 30` (P13) and:

```json
{"error": "The routing engine is very busy, so J-Wicket is not reading the session list for now.",
 "reason": "pressure", "retry_after_s": 30,
 "pressure": {"level": "high", "since": "2026-11-29T05:40:10Z", "reasons": ["sustained-cpu"],
              "source": "cp_time"}}
```

- `reasons` are any of `sustained-cpu`, `short-cpu`, `summary-latency`, `sample-slow`,
  `sample-unavailable`. `source` is `cp_time`, `loadavg` or `rpc`. Under the conservative resolution
  of open question 15 (owner-decided 2026-12-24), `since`, `reasons`, `source` and the CPU figures
  are withheld from any web session that has not completed an authorized `/api/health`
  routing-engine CPU read within P11: other login classes see only `{"level": ...}` on both 200 and
  429 responses. `sampled_at`, `re_busy` and `re_busy_sustained` are present only on 200 responses
  for such an authorized session (AC-004-34); a 429 body never carries them.
- `min_interval_s` and `suggested_interval_s` are the values in force, so the browser's existing
  rule (never faster than `min_interval_s`) applies the back-off with no new client logic.

In the browser, on Sessions, Logs and the Overview's health tile, per
[ADR 0004](../adr/0004-no-sample-data.md) and [ADR 0010](../adr/0010-usable-without-knowing-junos.md):

- On Sessions, `elevated` and `unknown` show an amber notice that explains the 200-match cap and
  whether the routing engine is busy or its load is unavailable. The paced interval still applies. On
  Logs and the health tile `elevated` is amber too and names what is slowed or paused there.
- `high`: a red line, "The routing engine is very busy, so J-Wicket has paused the full session
  list. The count and the gauge still update. Narrow the filter to 100 sessions or fewer to list
  them here." With the CLI command alongside (ADR 0010): `show security flow session summary`,
  then a narrow `show security flow session` filter. The
  last rows stay on screen, dimmed, with their age ("as of 05:40:58"), held in the tab's memory only.
  Logs says instead that log files are paused, what is still read, and `show log <file> | last 100`.
- `unknown`, on Logs and the health tile: a grey line, "J-Wicket cannot read the routing engine's load on this device, so it is
  reading less often, as if the routing engine were busy."
- The line never says J-Wicket caused the load, and the state is announced once to assistive
  technology, not on every poll.

#### 5.8.5 Failure modes

| Failure | Effect | Handling |
| --- | --- | --- |
| The local figure does not match `show chassis routing-engine` (guest counters, a different formula) | Thresholds act on the wrong number | Q-LOAD-04 phase 1 pairs them (B6); until then the source is unqualified on that platform |
| `ctypes` is missing and veriexec or the login class stops `/sbin/sysctl` | No `cp_time` | `loadavg`, then `rpc` (5.8.2); the source in use is logged and in `meta` |
| Load average lags a burst (it is a one-minute smoothed run-queue count) | `loadavg` reacts late | No short window on that source; the latency signal; Q-LOAD-04 phase 1 measures the lag |
| The sampler thread stops or hangs | The level goes stale | A sample older than P11 makes the level `unknown`, reads slow as at `elevated`, and the daemon logs it |
| A list RPC times out (`rpc_timeout_s`) | J-Wicket stops waiting and frees the list slot. The operator's NETCONF session stays open, so the device may still be building that reply when another operator's list starts | The slot counts the daemon's own calls, not work left on the device. The operator who timed out is paced by the length of that read (5.5). Whether Junos goes on after a client timeout is **unknown** (not measured in [phase 2](../evidence/2026-12-07-srx4100-re-load-phase2/README.md#not-covered)); holding the slot longer after a timeout is an owner decision |
| J-Wicket's own list pull trips the short window | The level flips every poll | P8 consecutive samples; the sustained window; P7 margin; P9 dwell; one step at a time. AC-004-37 counts level changes at a steady load |
| One saturated CPU under a low all-CPU average (mgd, **inferred**) | CPU says `normal` while mgd is slow | The latency signal |
| A sample times out | No figure | Counts as `high` (5.8.2) |
| `rpc` source only, and the sample is denied | No figure | `unknown`, read as at `elevated`, said so (open question 16, decided) |
| Load from elsewhere (another administrator, a routing event) | J-Wicket backs off for load it did not cause | Intended; the banner names the load, not a cause |
| `high` during an incident | The operator loses the full list when they need it most | Count, gauge, health and bounded log reads stay; a list filtered to at most P14 matching sessions still runs; the CLI command is shown (open question 17, decided) |
| The browser holds back `rows=none` after a pressure 429 | Count and gauge freeze for P13 | The 429 key includes `rows` (5.8.3, AC-004-39) |
| Daemon restart | Level and baseline lost | Starts `normal`; the first samples arrive within P10 |

#### 5.8.6 Junos ceilings: what the device bounds without J-Wicket

The owner's question of 2026-11-29 was whether the firewall can protect its own management plane
from J-Wicket. Partly: Junos bounds connections and packets, and the device's administrator should
set those bounds. It does not, as far as this project has found, refuse or defer an RPC that an
admitted session sends because the routing engine is busy, which is why layer 2 exists.

| Feature | Where | What it bounds | Status for J-Wicket |
| --- | --- | --- | --- |
| NETCONF `connection-limit` and `rate-limit` | `[edit system services netconf ssh]` (named in [architecture.md](../architecture.md), boundary B4) | Concurrent NETCONF sessions and new connections a minute, device-wide | Every J-Wicket operator is one NETCONF session, so these cap how many can pile on. Ranges and defaults per release: check the CLI reference; this spec quotes none |
| Ingress filter with a policer | An lo0 or management-interface input filter for J-Wicket's TCP port ([install.md](../install.md), the ingress filter before any non-loopback qualification) | Packets reaching the listener, and from where | Required before non-loopback qualification already; a policer term would also cap request rate. Whether such a filter sees the daemon's own NETCONF to a loopback address is **unknown** |
| Load-aware RPC admission in mgd | None found | n/a | This is the gap layer 2 fills. Open question 22 |
| CPU or memory limits for an on-box Python app | None found for JET applications | n/a | **Unknown**; if Junos offers one, it would cap J-Wicket's own process, not the mgd work it causes. Open question 22 |

- J-Wicket never writes these. Spec 002 check 9 refuses `system services` and filters applied to
  `lo0`, and Spec 007 never writes them. They are the administrator's, documented here and in
  install.md.
- A NETCONF connection refusal reaches the operator as a failed sign-in or a failed read, not as a
  pressure 429: J-Wicket cannot tell it apart from other refusals, and does not try.

### 5.9 Polling diagnostics (AC-004-43 and AC-004-44)

The **Polling diagnostics** disclosure in Sessions explains the last delivery and the original
device read. It is a J-Wicket operator aid within the existing Sessions view. It has no separate
parity row. Opening the panel does not initiate a read. The table, Zone pairs and detail share
the same poll. The polling schedule, query, guard, concurrency limits and audit policy stay as in
5.2 and 5.5. No additional RPC, route, setting, persistence or reporting destination is involved.
The panel ends with the Zone pairs log, described in
[Spec 009 section 15](009-zone-pairs.md#15-qualification-needed).

Every HTTP 200 session **list** payload has an opaque `meta.sample_id` for the original attempt and
a `meta.timing_ms` object. A joined response and a cache hit keep the original values. The random
ID identifies one result, conveys no authority, contains no session or device fields and is never
accepted as input. A panel failure or refusal can have an ID without a usable observation.
Summary-only requests and HTTP errors have neither field. Skipped stages are omitted. A measured
zero is valid. Durations use a monotonic clock, rounded to 0.001 ms on the server.

| Field | What is timed |
| --- | --- |
| `summary_rpc` | Matching summary call, including the table-wide summary when unfiltered |
| `gauge_rpc` | Extra unfiltered summary call only when a filtered read needs a gauge refresh |
| `list_wait` | Waiting to acquire the daemon-wide list slot, before the second device turn |
| `list_rpc` | Session list call through the device adapter, including any PyEZ XML decoding |
| `normalize` | Field extraction and conversion from the returned XML tree, including validation and the row limit |
| `read_total` | Entire table read, including both device turns as applicable, slot wait, summary parsing, guard and normalization. Excludes web-session admission, audit, encoding and delivery |

For each HTTP 200 list, `meta.rpc_attempts` identifies the original adapter calls by purpose.
Each of `summary`, `gauge` and `list` is 1 when the corresponding RPC stage ran, including
failed attempts or zero elapsed time, and 0 when skipped. Each stage calls the adapter at most
once. The filtered count and the row list have the same Junos RPC name. A cached gauge skips
the extra unfiltered count. Compare these attempts with the independent RPC log in Q-LOAD-02
to establish actual on-device execution. HTTP errors and summary-only reads omit this field.
An absent count is unknown, even when the response is an error. A list request answered 429 for a
busy list slot or for pressure, or 401 for a lost device session, can already have sent its summary,
gauge or list. Set those calls and the summary-only reads apart when reconciling with a device log.

The original counts travel with the sample ID. Keep one copy per ID when totaling observations.
The panel shows the latest counts even in percentile mode. **New RPC attempts** is zero for
both joined and cached deliveries (`meta.reused`), otherwise the sum of the original counts.
The lab HTTP driver records this as `new_rpc_attempts` alongside `rpc_attempts`. Missing or invalid
counts appear as a dash in the panel and an empty object with a null total in the driver.

The [lab driver](../../tools/lab/re_load_phase2.py) keeps the HTTP `reason` separate from
`sessions.reason` (`table_reason`). Record `matching` and the guard's `max_listed` separately from
the table-wide gauge's `active`, `summary_max`, `valid`, `invalidated` and `summary_cached`.
Cached counts can predate the decision. Missing values remain unknown. Distinguish the server's
`read_s`, `suggested_interval_s` and `min_interval_s` from the driver's planned `delay_s` and
elapsed timing. An unsuffixed HTTP step has no fixed nominal delay. These list traces cannot
establish whether the browser refreshed its gauge during a hold.

RPC timings include the adapter and transport. They cannot isolate Junos execution or XML byte
decoding. Failed attempts still have durations when the API returns a panel error. Each HTTP 200
list **delivery** separately reports `Server-Timing: encode;dur=<ms>` around JSON response creation.
This avoids a second encoding pass and measures even a reused response. Do not add nested durations.

On supported runtimes, `meta.thread_cpu_ms` uses the same stage keys to measure only the original
handler thread. Omit unavailable stages. An empty object means no CPU readings were available.
Each delivery may also carry `encode-thread-cpu` in `Server-Timing`. The panel shows the latest
read, list RPC and encoding CPU durations even in percentile mode. The lab driver retains each
available stage and the per-delivery encoding cost. See the [CPU test plan](../test-plans/session-thread-cpu.md)
for the limits of attribution. The NETCONF library receives a reply on threads of its own, so their
CPU is in no stage, `list_rpc` included. That work, waiting and other processes are **unattributed**,
never reported as zero: the panel says so, and the lab driver records each stage's elapsed time
beyond the handler's CPU as `unattributed_ms`. Other threads and processes require independent measurements.

The browser measures the final fetch attempt through response headers, then body consumption
including UTF-8 decoding, JSON parsing, and synchronous view work. Headers include time waiting
for the server. Body time can include buffering. Neither is an isolated network measurement.
The view measurement excludes subsequent layout, paint and animation. Response size comes from
`Content-Length` when present. Missing measurements remain unavailable.

Only successful new lists count toward the rolling window of 20 observations for this view and
device query. A joined read can contribute once per tab. A cache hit or repeated ID never refreshes
the receipt time. Report the timed count, nearest-rank p50 and p95 of original read totals, time
since the last fresh receipt in this tab, and elapsed time between consecutive fresh receipts.
The original read column can switch between the latest timings and p50 or p95 for each
stage, showing each stage's measured count. A skipped stage contributes no value. Delivery
figures always describe the latest response. Break the interval on pause, a hidden tab or a failed read. Reset on device query or scope change
and discard the data when the view is destroyed. No wall-clock subtraction across machines.
Spec 009 section 6.3 describes when rates expire and which static rows may remain visible.

## 6. Data sources

| Read | RPC and parameters | Permission | Status |
| --- | --- | --- | --- |
| Session list | `get-flow-session-information` with `source-prefix`, `destination-prefix`, `source-port`, `destination-port`, `protocol`, `application`, `interface` (PyEZ keywords with underscores) | `view` (**verified**, "Required Privilege Level: view", [show security flow session](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-flow-session.html)) | RPC name **verified** (`\| display xml rpc` in a [Juniper community post](https://community.networking.hpe.com/blogs/karel-hendrych/2024/02/07/using-junos-snmp-utility-mib-on-juniper-srx); XML API Explorer 25.4 catalog). CLI options **verified**. The seven parameters are input leaves of the RPC in the [24.4R2 security RPC YANG](https://raw.githubusercontent.com/Juniper/yang/master/24.4/24.4R2/native/conf-and-rpcs/junos-es/rpc/models/junos-es-rpc-security@2024-01-01.yang) (**verified**): `application` is an enumeration of 24 application types and the two ports are `uint32 range "1 .. 65535"`, where the CLI reference calls `application` a "Predefined application name" (7.1). `protocol` element **verified**. `\| display xml rpc` for each filter on a device: Q-REL-01 |
| Summary and filtered summary | Same RPC with `summary` (plus filters) | `view` | **verified** (`summary=True` in the community post and Juniper's [HealthBot rules](https://github.com/Juniper/healthbot-rules/blob/master/juniper_official/Security/srx-flow-session-summary-netconf.rule)) |
| Syslog file | `get-log` with `filename` | `trace` (**verified**, [show log](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-log.html), [trace permission](https://networkingdocs.hpe.com/documentation/us/en/software/junos/user-access/topics/concept/access-privilege-permission-bits-trace.html)) | RPC, parameter and reply `file-content` **verified** (XML API Explorer 24.4; [24.4R2 RPC YANG](https://raw.githubusercontent.com/Juniper/yang/master/24.4/24.4R2/native/conf-and-rpcs/junos-es/rpc/models/junos-es-rpc-log@2024-01-01.yang)). No offset or tail parameter in any catalogued release: **verified**. On vSRX 24.4R2-S3.5 `file-content` carried `encoding="text"` and its text began with a newline (**verified**, [recorded reply](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/get-log-allowed.xml)); a restricted class got an `rpc-error` reading "could not open 'jwicket-qrel': Permission denied" (**verified**, [recorded reply](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/get-log-denied.xml)). On SRX4100 25.2R1-S1.4 the same (**verified**, [recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-log-messages.xml)), and a `read-only` class (`view` only) was refused the RPC itself: `permission denied`, bad element `get-log` (**verified**, [recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-log-denied.xml)). CDATA, and the encoding on other releases: **unknown** (Q-REL-01) |
| On-box report | `get-sec-log-report-detail-<type>` with `count`, `start-time`, `stop-time`, `expression` | CLI pages say `view` (**verified**, [in-detail](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-log-report-in-detail.html)), but on SRX4100 25.2R1-S1.4 a `view`-only class was refused all ten RPCs (`permission denied`) and the CLI command (`permission denied: log`) (**verified**, [recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-sec-log-report-detail-all-denied.xml), [lab record](../evidence/2026-12-07-srx4100-g1-reads/README.md)); which bit grants them: **unknown** | RPC names and inputs **verified** in the [24.4R2 security RPC YANG](https://github.com/Juniper/yang/blob/master/24.4/24.4R2/native/conf-and-rpcs/junos-es/rpc/models/junos-es-rpc-security@2024-01-01.yang). CLI-to-RPC pairing **verified** on SRX4100 25.2R1-S1.4 with `\| display xml rpc`; the CLI spells `session-*`, `idp-all` and `utm-all` as two words (`in-detail session all`). The YANG has no `output`; the reply is a `security-log-report-in-detail` element (`junos-rtlogd` namespace) of `entry` elements (**verified** with no records: one empty `entry`, [recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-sec-log-report-detail-all.xml)). With records present, one `entry` holds every record as text, one RFC 5424 structured-syslog line per record (`<14>1 <time> <host> RT_FLOW - RT_FLOW_SESSION_CLOSE [key="value" ...]`, no SD-ID, `session-id` rather than `session-id-32`), separated by newlines and indented; the entry has no child elements (**verified** on SRX4100 25.2R1-S1.4, read at the CLI with `\| display xml` on 2026-12-08, [recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-sec-log-report-detail-session-close-populated.xml)). Until then J-Wicket read only the report element's own text (whitespace), so such a reply showed as no lines; [`logs.report_lines`](../../src/jwicket/junos/logs.py) now reads each entry's text, split into lines, stripped, blanks dropped (`tests/test_logs_report.py`). The layout on other releases and platforms: **unknown** (Q-REL-01). As a fallback, an `entry` made of child elements is read as one `key="value"` line in document order (local names, nested elements as `parent.child`, values escaped), which the browser parses as header-less structured data; that path is tested on synthetic fixtures only |
| RE buffer | `get-security-log-information` with `newer-than` | Listed under the `security` and `security-control` bits (**verified**, [security permission](https://networkingdocs.hpe.com/documentation/us/en/software/junos/user-access/topics/concept/access-privilege-permission-bits-security.html)); the CLI page says `view` (**verified**, [show security log](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-log.html)); a `view`-only class was refused on SRX4100 25.2R1-S1.4 (**verified**, [recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-security-log-information-denied.xml)) | RPC, inputs, output elements (`security-event`, `security-event-*`, `process/{name,pid}`, `security-logs-disabled`) **verified** in YANG |
| Log configuration | `get-configuration` committed with `LOGS_FILTER` | as configuration | `system syslog file` tree **verified**; `security log` leaves (`mode`, `report`, `stream/host`, `format`) **verified** in YANG; the XML form of `stream host` (J-Wicket reads `ipaddr`, `name` or text) **inferred** |
| Model | `get-software-information` | not recorded | as Spec 001 |
| Routing-engine health | `get-route-engine-information` (`show chassis routing-engine`), no parameters | not recorded; `view` **inferred** (a `show` command) | RPC name **verified** (`\| display xml rpc`) and reply **recorded** on SRX4100 25.2R1-S1.4 ([recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md)). Cluster wrapper (`multi-routing-engine-item`) and dual-RE `slot`/`mastership-state` **inferred**. Denied-error wording **not recorded** |
| Data-plane health | `get-performance-summary-information` (`show security monitoring`), no parameters | not recorded; `view` **inferred** | RPC name **verified** and reply **recorded** on SRX4100 25.2R1-S1.4 ([recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md)). Several SPUs per node **inferred** from the reply's repeated `performance-summary-statistics`. Denied-error wording **not recorded** |

Every RPC above except the configuration read is in `ALLOWED_RPCS`
([`session.py`](../../src/jwicket/junos/session.py)), and every entry starts with `get-`. The
configuration read is a separate method (`get_configuration`) that takes only constant filters
(`LOGS_FILTER` here); `get-configuration` is not in `ALLOWED_RPCS`. The report RPC name is the
constant prefix plus a `<type>` from `REPORT_TYPES`, chosen only after the request's value is found
in that list, and the name is checked against `ALLOWED_RPCS` before it is sent.

## 7. Junos semantics this feature depends on

Sources for this section: Juniper CLI references and topics linked inline, Juniper's 24.4R2 YANG,
the Juniper System Log Explorer, Juniper's HealthBot rules, and the corpus in
[`tests/fixtures/log-samples/juniper-docs.txt`](../../tests/fixtures/log-samples/juniper-docs.txt).

### 7.1 Session filters

- The CLI options `source-prefix`, `destination-prefix`, `source-port`, `destination-port`,
  `protocol`, `application` ("Predefined application name"), `interface` ("Name of incoming or
  outgoing interface"), and many more (`policy-id`, `zone`, `nat`, `session-state`, `node`,
  `bytes-more-than`...) exist: **verified** ([show security flow session](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-flow-session.html)).
  The release that added the range filters is **unknown**.
- `application`: the CLI reference says "Predefined application name", but in the
  [24.4R2 security RPC YANG](https://raw.githubusercontent.com/Juniper/yang/master/24.4/24.4R2/native/conf-and-rpcs/junos-es/rpc/models/junos-es-rpc-security@2024-01-01.yang)
  the RPC's `application` leaf is an enumeration of 24 application types: `dns ftp ignore mgcp-ca
  mgcp-ua ms-rpc pptp sun-rpc q931 ras realaudio rsh rtsp sccp sip sqlnet-v2 talk tftp http https
  smtp imap ssh telnet` (**verified**). The two sources conflict; what a device answers for a
  predefined application name such as `application junos-https` is **unknown** (Q-REL-01).
  J-Wicket follows the YANG: any other value is 400 before any RPC and the browser filters it
  instead. That is owner decision OD-14, shipped as its default, which the owner may veto; revisit
  if Q-REL-01 shows a release that accepts `junos-*` names.
- `source-port` and `destination-port` are `uint32 range "1 .. 65535"` in the same YANG
  (**verified**), so port 0 is refused rather than sent.
- Several filters in one request are ANDed: **inferred**. No page states it.
- There is no count, limit or page option in the CLI: **verified** by its absence from the current
  syntax block. CLI pipes (`| count`, `| last`) run after the full output is produced and do not
  reduce the transfer: **inferred**. The same YANG does have `count` and `start-identifier` input
  leaves (**verified**); what they do to the data-plane-to-routing-engine transfer, to the order, and
  on which releases is **unknown**. J-Wicket does not send them: owner decision OD-01, whose default
  is not to send them until Q-LOAD-02 and Q-REL-01 say what they do.

### 7.2 Summary and filtered summary

- Unfiltered summary: `flow-session-summary-information` with `active-sessions` and
  `max-sessions`, per node in a cluster (`multi-routing-engine-item/re-name`) and per SPU on
  multi-SPU platforms (`flow-fpc-pic-id`): **verified** (Juniper HealthBot tables).
  `failed-sessions` is **inferred** by symmetry.
- Filtered summary: a `flow-session-information` with `displayed-session-valid`, `-pending`,
  `-other` and `displayed-session-count` under `security-flow-information`: **verified** (verbatim
  `| display xml` in the community post). That is why J-Wicket can count before it lists.
- The device reports its own `max-sessions`; J-Wicket does not hard-code platform limits.

### 7.3 Per-session reply elements

J-Wicket first inferred these names from the CLI field names. Two recorded lists now show them,
both brief-style (`junos:style="brief"`): [SRX4100 25.2R1-S1.4, 25 sessions](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-flow-session-information.xml)
and [vSRX 24.4R2-S3.5, 4 sessions](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/get-flow-session-information-filtered.xml).

| Element the parser reads | Status |
| --- | --- |
| `flow-session`, `session-identifier`, `status`, `policy`, `timeout`, `configured-timeout`, `start-time`, `duration` | **verified** in every row of both recordings |
| `flow-information` (two per session) with `direction`, `source-address`, `source-port`, `destination-address`, `destination-port`, `protocol`, `interface-name`, `pkt-cnt`, `byte-cnt` | **verified** in every wing of both recordings |
| `sess-state` | **verified** in every row of both recordings (`Valid`). Fills `validity`, and only `validity` (5.2). That it is the CLI's "Session State" is **inferred**; its other values: **unknown** (Q-REL-01) |
| `session-state` | In neither recording. Fills `state`, and only `state`, when present; the 24.4R2 YANG describes it as the HA state (Spec 005 DF-05), so `state` as an HA role is **inferred**. Where it appears: **unknown** (Q-REL-01) |
| `tunnel-id`, `tunnel-type` | **verified** in every wing of both recordings. `tunnel-id` fills the wing's `tunnel` when `tunnel-information` is absent; `tunnel-type` (`None`, or `IPsec` on the vSRX `Out` wings) stays in the wing's `extra` (5.2). Their meaning: **inferred** from names and values |
| `tunnel-info` | **verified** in the four `Out` wings of the vSRX recording only; kept in the wing's `extra`. What it holds: **unknown** (Q-REL-01) |
| `tunnel-information` | In neither recording. Read first for the wing's `tunnel` when present: **unknown** (Q-REL-01) |

No Juniper page or official repository found so far shows a per-session `| display xml`. The XML
API Explorer lists two different `flow-session` definitions, so the shape varies by context: other
output styles, clusters and multi-SPU platforms are not recorded. Q-REL-01.

### 7.4 Cost of listing, and the refusal threshold

- For a list request the SPUs send every matching session to the routing engine, which can drive
  RE CPU to idle 0 percent. The source is a 2015
  [community-forum reply](https://community.networking.hpe.com/discussion/info-over-logs) about an
  SRX3600 on 12.1X44-D45, by a user with no Juniper support marking, which explains the mechanism
  and quotes the title of Juniper KB28956, "[SRX] Control Plane CPU is high ("Idle 0 percent")
  after "show security flow session" command is issued". KB28956 itself is behind the support
  portal and was not read. That this applies to current releases and platforms is **inferred**
  (Q-LOAD-02).
- The summary is cheap compared with the list: **inferred** (Juniper's own monitoring polls it).
- `MAX_UNFILTERED = 500` is J-Wicket's choice, not a Junos number. Despite its name it applies to
  the matching count with or without filters. It was 5000 until [Q-LOAD-04 phase 2](../evidence/2026-12-07-srx4100-re-load-phase2/README.md)
  (SRX4100, Junos 25.2R1-S1.4, emulated reads, one run) measured an unfiltered list of about 1,030
  rows at 21 to 31 s and about 2,050 rows at 30 to 45 s, against the 30 s default `rpc_timeout_s`.
  The owner set 1,000 and kept the timeout on 2026-12-07: a wait of a minute is too long for an
  operator. At 1,000 rows a list can still run past 30 s on that device (one of five did, at
  31.4 s); it then fails as a timeout. [B1 at the cap](../evidence/2026-12-07-srx4100-re-load-b1-at-cap/README.md) then measured lists of 944 to 979
  rows at a median 20.8 s, 8 of 11 over B1's 20 s limit, and [B1 at about 500](../evidence/2026-12-07-srx4100-re-load-b1-500/README.md) lists of
  505 to 561 rows at a median 14.2 s, max 17.7 s. The owner set 500 on 2026-12-07 (governance D25).
  Under open question 20 this is the common default for every platform.

### 7.5 Clusters, SPUs and Multinode HA

- In a chassis cluster each session appears on both nodes, `Active` on one and `Backup` on the
  other; the backup copy shows zero counters: **verified** (samples on
  [show security flow session extensive node](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-flow-session-extensive-node.html)).
  J-Wicket keeps both copies, distinguishes them by `location`, and leaves hiding backup copies to
  the browser. Which XML element carries Active/Backup is **unknown**; it lands in `extra` if it is
  a scalar. J-Wicket does not send `node primary` or `node local`, so cluster lists transfer both
  copies. The development server's `cluster-lsys` fixture serves a synthetic two-node table in that
  shape: each session on both nodes under the same id, the node1 copy with zero counters and no role
  field, except one profile whose copies carry `session-state` `Active` and `Backup` (J-Wicket's
  inferred reading of that element), so both of the browser's paths show. Whether a real XML reply
  keeps the same id on both nodes is **unknown** (the CLI sample shows it for CLI text only).
- `parse_summary` sums each count over the SPUs of one node and takes the largest node's `active`,
  `max` and `matching` (each node holds a copy of every session), and lists the nodes in `nodes`.
  `failed` is not summed across nodes: on more than one node the top-level `failed` is `null` and
  each node's figure stays in `nodes`, because whether each node counts its own failures is
  **unknown**. Before, it summed over nodes, which could double the gauge and the refusal count.
  Whether a node's count includes its backup copies is still **unknown** (Q-HA-01).
- On a multi-node list reply `limit` counts sessions and both copies of each kept session are
  returned (5.2), so hiding the backup copies in the browser does not halve what is shown.
- On multi-SPU platforms a `flow-fpc-pic-id` label (text starting "on FPC") is **verified** for the
  summary reply. J-Wicket labels only the sessions that follow such a label inside the same
  container. Juniper's HealthBot XPaths pair a summary's SPU label with a following sibling element
  instead, so a list reply laid out that way would lose the label. How per-SPU and per-node results
  are laid out in a session list is **inferred**, and Q-REL-01 records a real per-SPU list reply
  before J-Wicket relies on it.
- Four-node Multinode HA adds `HA State: Warm` and domain/node ids: **verified** in CLI samples,
  not parsed (Q-HA-03).

### 7.6 NAT, policy name and time fields

- The reverse (`Out`) wing carries the translated addresses: **verified** by sample
  ([flow session nat](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-flow-session-nat.html)).
  J-Wicket's rule, source NAT when `out.dst/dport` differs from `in.src/sport` and destination NAT
  when `out.src/sport` differs from `in.dst/dport`, is **inferred**. It needs both wings: when `in` or
  `out` is `null`, both flags are `false` and no translation is inferred.
- "Policy name: Name and ID of the policy that the first packet of the session matched", printed
  `name/id`: **verified**. Pre-ID sessions show `pre-id-default-policy/n`; a stand-alone tunnel
  session shows `Policy name: N/A`: **verified** samples.
- `Start time` is documented as an offset from system start, but newer samples look like epoch
  seconds: the meaning varies (**verified** samples, **unknown** rule). The UI derives age from
  `duration`.

### 7.7 Where traffic logs are, by security log mode

The table is J-Wicket's model, built from the statements below it; what the buffer holds in each
mode is inferred (7.10).

| Effective mode | Traffic logs on the box | J-Wicket sources |
| --- | --- | --- |
| `event` | Through the routing engine: the security log buffer, and any syslog file whose contents take them (**inferred**) | `buffer`; syslog files (for example one with `match RT_FLOW`); `report` with a `note` if configured |
| `stream` | Not on the RE. Sent to the stream hosts or a RADIUS destination. Kept locally only by on-box reporting (`security log report`) or a local stream `file` destination | `report` when configured (with a `note` on models Feature Explorer 8049 does not list, such as SRX5000); otherwise none, and `where` says so |
| `stream-event` | Both | `report` (if configured, with a `note`) and `buffer` |
| unknown | Not stated | none; `where` asks the operator to check `show security log` |

- `mode (event | stream | stream-event)`; stream-event from 20.2R1: **verified**
  ([mode statement](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/statement/security-edit-mode-security-logging.html)).
- Documented defaults: event on vSRX; stream on SRX1400, SRX1500 (from 15.1X49-D140), SRX3400,
  SRX3600, SRX4100, SRX4200, SRX5400, SRX5600, SRX5800; stream on SRX300, SRX320, SRX340, SRX345,
  SRX550, SRX550M from 18.3R3 except in 18.4R1, 18.4R2, 19.1 and 19.2R1: **verified** (same page).
  A general statement elsewhere says "The default logging mode is stream mode": **verified**, and
  contradicts the vSRX line. SRX380, SRX1600, SRX2300, SRX4120, SRX4300, SRX4600 and SRX4700 are not
  named, and J-Wicket gives them no default. J-Wicket shows the documented default with its basis
  and never presents it as configured. Q-LOG-01 records the effective behaviour per platform.
- On-box reporting needs `security log mode stream` and `security log report`: **verified**
  ([Feature Explorer 8049](https://apps.juniper.net/feature-explorer/feature/8049),
  [SRX1600 logging](https://networkingdocs.hpe.com/documentation/us/en/software/platform/srx1600-srx4120-srx4300-configuration-essentials/topics/concept/srx1600-srx4120-srx4300-logging-snmp-telemetry.html)).
  SRX5000 is not in its platform list, and J-Web's six log grids (Session, Threats, Web Filtering,
  ATP, VPN, All Events; not the System page) are not available on SRX5000: **verified**. That
  on-box reporting does not work on SRX5000 is **inferred**; J-Wicket still offers a configured
  report there, with a note (Q-LOG-01). Without an SSD the database lives in memory and is lost at reboot; cluster nodes do
  not synchronise it: **verified**
  ([system logging for a security device](https://networkingdocs.hpe.com/documentation/us/en/software/junos/network-mgmt/topics/topic-map/system-logging-for-a-security-device.html)).
  Factory default since 19.3R1 does not include it: **verified** (the same page also says the
  opposite; the release-specific sentence is taken).

```mermaid
flowchart TD
    C["security log mode (configured, else documented default for the model)"] --> E{"Mode"}
    C --> DIS{"security log disable?"}
    DIS -- yes --> DD["Say so; mark the on-box sources disabled"]
    E -- event --> EV["Offer RE buffer; RT_FLOW lines expected in syslog files that take them (inferred)"]
    E -- stream --> ST{"security log report configured and active?"}
    E -- stream-event --> SE["Offer RE buffer"]
    EV --> ST
    SE --> ST
    ST -- yes --> RP["Offer on-box report; a note unless stream mode on a Feature Explorer 8049 model; unsupported before 23.1R1"]
    ST -- no --> OFF["No report source; in stream modes, say where streams go: hosts, RADIUS, local stream files"]
    E -- unknown --> UK["Say: mode not set, default not documented, check show security log"]
```

### 7.8 System log files and `get-log`

- `<get-log><filename>name</filename></get-log>` returns the whole file in `file-content`, with no
  offset, start, line-count or tail parameter: **verified**. Pipes are not usable over NETCONF
  except `| display xml rpc`: **verified** (PyEZ `Device.cli()` docstring,
  [py-junos-eznc](https://github.com/Juniper/py-junos-eznc/blob/master/lib/jnpr/junos/device.py)).
  So each poll moves the whole file.
- It needs the `trace` permission: **verified**. Predefined classes: `operator` = clear, network,
  reset, trace, view; `read-only` = view: **verified**
  ([login classes](https://networkingdocs.hpe.com/documentation/us/en/software/junos/user-access/topics/topic-map/junos-os-login-class-overview.html)).
  A `read-only` user is expected to be denied: **inferred**. In the
  [dev3 lab trial](../evidence/2026-11-26-srx4100-dev3/README.md), a custom class with `trace` listed
  `messages` but could not read its contents, consistent with Junos's default file permissions.
  This does not establish the raw error for a predefined `read-only` user (Q-AUTH-03).
  J-Wicket never reads `/var/log` as the daemon's account.
- Whether `get-log` refuses names outside `/var/log`: **unknown**. J-Wicket only sends names from
  the configuration that pass a strict pattern.
- Default rotation is 1 MB and 10 files: **verified**
  ([system logging overview](https://networkingdocs.hpe.com/documentation/us/en/software/junos/network-mgmt/topics/topic-map/system-logging.html)).
  At defaults a poll moves at most about 1 MB; larger configured sizes move more. Q-LOAD-01.
- Line formats J-Wicket must parse in the browser: BSD default, `explicit-priority`
  (`%FACILITY-n-TAG`), `time-format year millisecond`, RFC 5424 `structured-data` with
  `<pri>` (severity = pri & 7): **verified** samples in the corpus.

### 7.9 On-box reporting and its `expression` filter

- `expression` is a leaf-list of type `jt:policy-algebra`, "Expression to handle multiple
  options": **verified** (YANG). Operators `=`, `!=`, `>=`, `<=`, `&&`, `||`, parentheses and
  netmask-aware addresses, from 23.1R1, "The total length of the expression is limited to 256
  bytes including the brackets": **verified**
  ([Feature Explorer 6853](https://apps.juniper.net/feature-explorer/feature/6853)). Example:
  `show security log report in-detail all expression ( source-address=192.0.3.2/24 && ( session-id=785 || session-id=786 ))`
  (**verified**, in-detail page).
- The accepted keys are the structured-data keys (`source-address`, `destination-port`,
  `policy-name`, `session-id`...): **inferred**. The browser planner uses `source-address`,
  `destination-address`, `source-port`, `destination-port`, `protocol-id`, `policy-name`,
  `source-zone-name`, `destination-zone-name`, `session-id`, `application`, `username`, `reason`.
- J-Wicket's character set is its own restriction, stricter than Junos's.
- Feature Explorer documents `expression` for `in-detail all` and `summary all`; another page says
  "the 'all' option does not have any filter except start-time and stop-time". Which types accept
  `expression` is **unknown** (open question 5).
- `count` is 1..65535 and `start-time` / `stop-time` are `YYYY-MM-DDTHH:MM:SS`: **verified** (YANG).
  Which records `count` returns without `start-time` (oldest or newest first) is **inferred** to be
  the oldest, so J-Wicket sends `descending` on a first read (section 5.4).
- Time zone: the records' times carry no offset and are the device's local time, although
  `security log utc-timestamp` is set; `start-time` is read in that same local time. A start of
  `11:21:00` returned records stamped `11:21:32`; a start of `17:21:00`, the same instant in UTC,
  returned none (**verified** on SRX4100 25.2R1-S1.4, zone `US/Central`, 2026-12-08,
  lab record in [jwicket#86](https://github.com/robertsonc/jwicket/pull/86)). So J-Wicket:
  - keeps sending a live poll's start as the newest record's time as written;
  - sends an `age<…` bound as the device's local wall time when the device zone is configured and
    convertible (`opts.wall` in `query.plan`), and as UTC otherwise, which is right for the Junos
    default;
  - reads report times in that zone for ages, with or without "Show times in the device zone". They
    are still shown as written, labelled as the device clock in that zone.
  Other releases: **unknown** (Q-REL-01).
- Report output is RFC 5424-style text with no SD-ID, values sometimes unquoted, addresses
  sometimes with `/len`: **verified** samples (including the device's `RT_LOG_SELF_TEST` lines with
  fake values).

### 7.10 Security log buffer

`show security log` "Display[s] security event logs": **verified**
([show security log](https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-log.html)).
`security log limit`, "Limit number of security log entries to keep in memory", defaults to
10000: **verified** (YANG). That `show security log` reads that routing-engine buffer, and that the
buffer holds traffic events only in event or stream-event mode: **inferred**. Whether stream-event
puts RT_FLOW there: **unknown** (Q-LOG-01). The operator-facing `where` text for event mode says
"expected" and "Inferred from the documentation; not yet confirmed on a device".

### 7.11 RT_FLOW fields and close reasons

- `session-id` and `session-id-32` are both used for the session id; `_LS` tags carry
  `logical-system-name`; the CLOSE template grew from 50 attributes in 22.2R1 to 57 in 24.4R1:
  **verified** (System Log Explorer). The browser parses structured data by key and BSD text only
  for its documented prefix.
- Close reasons, verbatim and separated here by semicolons (one value contains a comma): unset;
  TCP CLIENT RST; TCP SERVER RST; TCP FIN; response received; ICMP error; aged out; ALG; HA; idle
  Timeout; auth; IDP; synproxy failure; synproxy limit; parent closed; CLI; CP NACK; CP delete;
  policy delete; fwd session; multicast route change; first path reroute, session recreated;
  source NAT allocation failure; other; error create IKE pass-through template; IKE pass-through
  child session ageout; sess timeout on pending state; unknown: **verified** ([flow session monitoring](https://networkingdocs.hpe.com/documentation/us/en/software/junos/flow-packet-processing/topics/topic-map/security-flow-session-and-error-handling.html),
  Table 2). A policy deny is not a close reason; it is a separate deny event. Newer releases may
  add reasons, so the list is open-ended.
- The development server's session fixtures (`live.json` of `branch`, `branch-edge` and
  `cluster-lsys`) and the regenerated sample corpus use only these strings as close reasons, `TCP
  CLIENT RST` and `TCP SERVER RST` among them (deny lines keep their own `reason="policy deny"`);
  until 2026-11-25 they used `TCP RST`, which is not in the table
  (`LiveModelTests.test_every_fixture_close_reason_is_documented`,
  `.test_devserver_sample_holds_only_documented_close_reasons`). Which reason a fixture session gets
  is the fixture's choice, not device behaviour. One reason outside the table, `SYNTHETIC
  undocumented reason`, is kept apart in a profile's `close_undocumented` (`branch`, `branch-edge`)
  so that the browser's verbatim path shows; `test_fixture_cases.py` checks that it is not one of the
  28.
- The browser ([`logparse.closeReason`](../../src/jwicket/static/js/logparse.js)) matches the 28
  strings case-insensitively and groups them, separated here by semicolons as above: normal (TCP
  FIN; response received), reset (TCP CLIENT RST; TCP SERVER RST), timeout (idle Timeout; aged out;
  sess timeout on pending state; IKE pass-through child session ageout), error (ICMP error; ALG;
  auth; IDP; synproxy failure; synproxy limit; CP NACK; source NAT allocation failure; error create
  IKE pass-through template), admin (CLI; policy delete; HA; CP delete; fwd session; parent closed;
  multicast route change; first path reroute, session recreated) and other (other; unknown; unset).
  The grouping is J-Wicket's own
  (**inferred**), not Juniper's; it gives no description of any reason. The close-reason badge
  takes its colour from the group, and in a highlighted line only the error group is marked as bad.
  A reason not in the table is shown as written, with a muted badge, and the documented `unknown` is
  kept in facets and summaries rather than dropped as a placeholder. A deny event keeps the deny
  style and never gets a close-reason badge.
- `session-id-32` in logs is the same number as `Session ID` in the session table: **inferred**.

### 7.12 J-Wicket's own reads in the logs (`UI_NETCONF_CMD`)

- Junos logs `UI_NETCONF_CMD`, "User '`<username>`' used NETCONF client to run command
  '`<command>`'", severity info, facility LOG_AUTH: **verified**
  ([System Log Explorer](https://apps.juniper.net/syslog-explorer/)).
- So every J-Wicket RPC adds a line to any syslog file that takes authorization info:
  **inferred**. Tailing such a file at 5 s means the file always has new lines, many of them
  J-Wicket's own. The server sends `self_noise` text; the browser hides the signed-in user's own
  `UI_NETCONF_CMD` lines by default and counts them. Volume is Q-LOAD-03.

## 8. UI requirements

The Sessions and Logs views are part of UI v2. These are requirements. "Engine" means the
pure-logic module exists and is unit-tested; "open" means not yet confirmed in the view; "built
(fixtures)" means the view has it, built against the development server's fixtures, which is not a
sign-off and not qualification. The views are built and committed and have been exercised by hand
on the development server. On 2026-11-29 a browser check compared the views with UI-004-01 to
UI-004-42 on the fixtures ([record](../evidence/2026-11-29-ac-004-20-browser-check/README.md));
where a row says "2026-11-29 check: Pass", "Partial" or "Fail", that is its result there. No
requirement has been signed off against AC-004-20 yet.

**Shared**

| ID | Requirement | Status |
| --- | --- | --- |
| UI-004-01 | One query language for Sessions, Logs and Policies: `OR`/`or`/`\|\|`, `AND`/`and`/`&&` or juxtaposition, `NOT`/`not`/`-`/`!`, parentheses, `key op value` with `= != >= <= > < ~` (`~` regex, browser only), `key:value`, bare text, quoted strings, `/regex/flags` (run in J-Wicket's linear-time matcher; lookaround and back-references refused, section 9), `v1\|v2` alternatives, CIDR-aware addresses, sizes with k/M/G, durations with s/m/h, `*` wildcards. Parse errors inline with position, never thrown | Engine |
| UI-004-02 | Pushdown planner: only positive, top-level AND-ed `=`/`:` terms on device-capable keys go to the device (Sessions: `src dst sport dport proto app iface`; log files: up to 4 plain words to `contains`, negated words to `exclude`; reports: an `expression`). An address goes out in one plain spelling (no brackets or zone ID, IPv6 compressed and lower-case) while the query stays as typed. Everything else filters in the browser. Each term is a chip, "device" in the colour scheme's accent (green in the default HPE scheme) or sky "browser", and one sentence explains the split | Engine; chips built (fixtures), not signed off. 2026-11-29 check: Partial |
| UI-004-03 | Autocomplete for keys, operators and known values (zones, policies, applications, interfaces from the inventory and current data), keyboard navigable | Engine (`suggest`); widget built (fixtures), not signed off. 2026-11-29 check: Partial |
| UI-004-04 | Sessions polls on Auto (three times `read_s` rounded up, at least 15 s), with optional 30 s and 60 s floors. Logs default to 5 s with 2, 5, 10 and 30 s choices. Both honour `meta.min_interval_s`; pause and resume; polling stops while the tab is hidden; 429 `Retry-After` is honoured; a LIVE/PAUSED pill and the last read time are always visible | Shell API module; built (fixtures) in the views, not signed off. 2026-11-29 check: **Fail** (the read time and the LIVE/PAUSED pill are not always visible) |
| UI-004-05 | View, filters and selection live in the URL hash, never in storage. Saved queries (query text only) may be kept in `localStorage` after an explicit "Save query"; never device data. Query text can name addresses, policies and users, so this is open question 14 for the security reviewer | Shell (hash routing); saved queries built (fixtures), not signed off. 2026-11-29 check: Partial (a saved query outlived sign-out; open question 14) |
| UI-004-06 | Fixture banner whenever `meta.fixture` is true; read-as chip with the `lab-token` variant | Shell |

**Sessions view** (`/api/sessions`)

| ID | Requirement | Status |
| --- | --- | --- |
| UI-004-10 | Header strip: active-of-max gauge from `summary`; sessions-per-poll sparkline; new and ended since the last poll; "device returned N of M (limit)" when `truncated`; the device filters in force | Built (fixtures); not signed off. The gauge says "table-wide, N s ago" when `summary.cached` is true; on a cluster it labels the largest node's count, adds a per-node line and never shows a sum; `failed` shows when above 0 (per node on a cluster); the sparkline plots the matching count per poll; the truncation note names both copies per session on a cluster |
| UI-004-11 | `sessions.status == "refused"`: a card with the matching count, why J-Wicket refused (the data-plane-to-RE transfer), and one-click narrowing suggestions; never an empty table | Built (fixtures); not signed off. The title gives the count and `max_listed`; the suggestions are device filters only |
| UI-004-12 | `summary` or `sessions` in `denied`, `unsupported`, `failed` or `count-unknown`: a state card with the server message; never an empty table | Built (fixtures); not signed off. `count-unknown` is worded per `reason`: `summary-failed` retries in 15 s, `no-count` stops reading until a manual refresh, `no-count-over-limit` reads again in 30 s. A `failed` list and `summary-failed` keep the last good rows, dimmed and marked stale. `filter-rejected` (and a denied or unsupported filtered read) keeps the query bar and polling, and offers "Remove device filters" and "Filter in the browser instead"; denied or unsupported without device filters stops reading until a manual refresh |
| UI-004-13 | Virtualised table, smooth at 2,000 rows: status dot (amber when `validity` is reported and is not `Valid`), ID, policy (link to the policy in Spec 001's view), zones from to (from the inventory's policy-to-zone map), protocol, source ip:port, destination ip:port, NAT badge (SNAT translated source, DNAT translated destination), application, in and out interfaces, bytes each way, packets, live rate from deltas between polls (per direction, between two fresh reads with both counters; a missing, partial or lowered counter shows no rate and says which, and a reused read changes no rate or history, #140), duration, remaining timeout, validity (`validity`, its own column since 2026-11-26, owner decision; State, the HA state, is in the detail panel). Sortable, with a "hold order" toggle so rows do not jump; column chooser; density toggle | Built (fixtures); not signed off. 2026-11-29 check: Partial (the amber dot not exercised; 2,000 rows not measurable, no fixture has that many sessions) |
| UI-004-14 | Click any value to filter by it, Alt/Option-click to exclude; hover shows `=` and `≠` buttons | Built (fixtures); not signed off. 2026-11-29 check: Pass |
| UI-004-15 | Live diff keyed by `id`: new rows flash; rows gone from the latest poll stay one poll as "ended", struck through, then leave. Per-session byte history is kept in memory for this tab only | Built (fixtures); not signed off. 2026-11-29 check: Partial (that ended rows leave after exactly one poll was not timed) |
| UI-004-16 | Chassis clusters: "hide backup copies" on by default, using `location` and any state in `extra`; the count of hidden copies shown | Built (fixtures, `cluster-lsys`); not signed off. A copy is a backup when the device marks it Backup, or (**inferred**) when its byte and packet counters in both directions are all present and zero while another copy of the same session id on another node has traffic; a copy with a missing or invalid counter stays visible as a possible primary ([`query.sessionCopies`](../../src/jwicket/static/js/query.js)) |
| UI-004-17 | Facets: top 8 by source, destination, destination port, application, policy, interface over the current result; click to filter, Alt-click to exclude | Built (fixtures); not signed off. 2026-11-29 check: Pass |
| UI-004-18 | Detail panel: flow diagram client, ingress interface and zone, SRX with policy and NAT translation in both directions, egress interface and zone, server; both wings' counters; timeouts; state (HA) and validity, side by side; location; `extra` fields; live bytes sparkline; "Open policy"; "Show logs for this session" (Logs with `session:<id>` or the 5-tuple); "Copy as CLI" `show security flow session session-identifier <id>` built from a validated numeric id | Built (fixtures); not signed off. "Copy as CLI" is offered only for an id of 1 to 20 digits on node 0, node 1 or no node; the match-policies command only when both addresses are single hosts, the ports are 1 to 65535, the zone names are plain and no value holds a hidden or control character or a line break |
| UI-004-19 | Export the current filtered view as CSV or JSON in the browser, stamped with device, user, read time and the applied query. A query with an error is a draft: the bar keeps it with its error, and the rows, the exports and the URL hash stay on the last query that parsed, which the view names | Built (fixtures); not signed off. 2026-11-29 check: Pass (before the draft rule). Draft rule: [`draft-query.test.mjs`](../../tests/js/draft-query.test.mjs) |

**Logs view** (`/api/logs/sources`, `/api/logs`)

| ID | Requirement | Status |
| --- | --- | --- |
| UI-004-30 | Source picker from `sources.files` (name, contents, match, structured-data, assumed, inactive) and `sources.databases` (with `note`, `supported` and `disabled`) | Built (fixtures, `branch`, `log-states`, `cluster-lsys`); not signed off. A deactivated file, the assumed `messages`, a report `note`, a report that needs Junos 23.1R1, `logging disabled` and the buffer's mode each have their own label |
| UI-004-31 | A "Where are my traffic logs?" card from `sources.traffic`: mode, whether configured or the documented default and its basis, a deactivated mode or report, `disabled`, streams with hosts, RADIUS servers and local stream files, on-box reporting, and the `where` sentence. Off-box streaming is said plainly with the stream host | Built (fixtures, `log-states`); not signed off. It also shows the configured `security log format` verbatim, or "not set" |
| UI-004-32 | Toolbar: query bar; event family toggles with counts (Flow create, Flow close, Flow deny, Screen, IDP, VPN (KMD), Commit/CLI (UI_*), Auth (sshd/login), SNMP, Chassis, Other); Follow; wrap; pause; lines in window. An `age` term is measured from the last live read, whether or not it returned lines: lines leave or enter the view, counts, histogram and exports as they pass the age. Pause stops that and resume catches up. A `time` term, and the start or `since` sent to the device, do not move | Engine (`FAMILIES`); built (fixtures) in the view, not signed off. 2026-11-29 check: Pass; ages added later, with [Node tests](../../tests/js/logs-age.test.mjs) |
| UI-004-33 | Histogram above the stream, events per time bucket stacked by family, in SVG; brushing adds a `time` filter, double-click clears | Built (fixtures); not signed off. 2026-11-29 check: Pass |
| UI-004-34 | Virtualised monospace stream; every visible line tokenised by `logparse.tokenize` and highlighted by token type (`ts host daemon pid tag sdid key val ip port arrow proto zone policy iface nat num str bad good user text pri`); tokens concatenate back to the exact line | Engine; built (fixtures) in the view, not signed off. 2026-11-29 check: Pass |
| UI-004-35 | Click any token to filter by it, Alt to exclude; search matches marked | Built (fixtures); not signed off. 2026-11-29 check: Pass |
| UI-004-36 | Decoded panel: for RT_FLOW lines (structured data and BSD text) a one-sentence decode, the field table, and a session timeline (CREATE, CLOSE, DENY with the same session id) with a filtered Sessions lookup if no CLOSE is paired with the CREATE. If a read that began after the line has a matching row, the panel describes it as a candidate: flow fields and the session ID may be reused together. It does not claim the CREATE is still open or preselect a row. An older, too-close, or incomparable read is explained separately; generic lines as a key/value table; "Copy line" | Engine (`decode`); built (fixtures) in the view, not signed off. 2026-11-29 check: Partial |
| UI-004-37 | Close-reason badges from the verified list in 7.11; unknown reasons shown verbatim; deny events styled as denies, not as a close reason | Built (fixtures); not signed off. Badges coloured by J-Wicket's grouping (7.11), with the same badge on the session timeline and a group dot in the Reasons facet (open question 8) |
| UI-004-38 | File tail: when not following, a "N new lines" pill; `reset: true` shows a visible rotation notice; `dropped > 0` says how many matching lines were not returned | Built (fixtures); not signed off. 2026-11-29 check: Partial (`reset: true` not exercised: no fixture rotated a file then; `branch` now does, see [tests/fixtures/README.md](../../tests/fixtures/README.md#cases-for-the-ac-004-20-browser-check)) |
| UI-004-39 | Report and buffer: live by moving `start` (or `since`) to the newest line's time and removing duplicates | Built (fixtures); not signed off. 2026-11-29 check: Pass |
| UI-004-40 | The signed-in user's own `UI_NETCONF_CMD` lines hidden by default with a counter ("N of your own J-Wicket reads hidden · show") and the `self_noise` text; other users' lines are never hidden | Engine (`isSelfRead`); view open |
| UI-004-41 | Log states: `denied` says the Junos `trace` permission is needed for syslog files; `unsupported`, `failed`, `disabled`, `assumed`, `inactive`, a report `note`, `effective_mode: null` each have a card | Partly built (fixtures, `log-states` and `auditor`); not signed off. 2026-11-29 check: **Fail** (no card for `inactive` or `assumed`, only the picker label; `disabled` on the buffer is an inline note, not a card; still so in `static/js/views/logs.js`). A report on a release before 23.1R1 gets an unsupported card with the server's note; a sources read kept busy by other reads waits, then shows a busy card with Retry, never `failed` |
| UI-004-42 | Beat the J-Web 24.4 baseline: live tail, highlighting, typed query with autocomplete, no export cap, saved queries, NAT and session drill-down | Built (fixtures); not signed off. 2026-11-29 check: Partial (the Logs export not run; no J-Web 24.4 to compare against, so "beat the baseline" is unknown) |

**Accessibility and performance** (both views): keyboard everything (`/` focus query, `space`
pause, `j`/`k` move, `Enter` open, `n`/`N` next and previous match, `f` follow); `role="grid"` with
`aria-rowcount` and `aria-rowindex`; a polite live region announcing new sessions at most every
10 s; AA contrast in both themes; animations off under `prefers-reduced-motion`; main-thread work
per poll under about 8 ms for 2,000 rows on a laptop.

## 9. Security considerations

- **Read-only.** Only `get-*` RPCs are allowlisted. Clearing sessions and `monitor security flow`
  are excluded by design.
- **No injection path to the device.** Every filter value is parsed and normalised before it
  becomes an RPC parameter (addresses through `ipaddress`, ports and protocol numbers as integers,
  names through strict patterns). PyEZ sends parameters as XML elements; J-Wicket never builds CLI
  text. Browser regular expressions never reach the device; substring filters run in the daemon.
- **No file paths from requests.** A log file is read only if its name matches a strict pattern and
  is either in the device's own `system syslog file` configuration or is the assumed `messages`
  file (section 5.3) (`test_validate_file_allowlist`, `test_messages_assumed_when_not_configured`,
  `test_log_file_allowlist_and_validation`).
- **Logs are attacker-influenced text.** Hostnames, URLs in web-filter logs and user names from
  failed logins can be chosen by an attacker. Control characters are stripped server-side
  (`test_control_characters_removed`); the browser renders every token with `textContent`, builds
  filters as query text, and builds any URL only from validated values. CSP with Trusted Types
  backs this up.
- **Exposure follows Junos.** With the `netconf` backend an operator sees only what their class
  gets from `show log`, `show security log` and the reports. Logs can hold user names, source
  addresses and commands other administrators typed (`UI_CMDLINE_READ_LINE`). With the
  `lab-token` backend reads run as the daemon's account (in the spike, a super-user class), which
  is why that backend is loopback-only and labelled.
- **Protecting the routing engine.** Refusal above 500 matching sessions at normal pressure, and
  above a lower cap otherwise (sections 5.2 and 5.8.3); row cap 2,000; log
  window 5,000 lines; returned lines capped at 2,000; 1.5 s minimum per endpoint and source per
  operator, also while the log sources cannot be read; a failed sources read cached; every
  parameter checked before any device read; one RPC at a time per operator, waiting at most 5 s;
  session cap; a second tab asking for the same read moments later gets that read, not another RPC
  (section 5.5). The refusal fails closed when the count is unknown (section 5.2). The local pressure level (section 5.8, ADR 0016)
  slows Sessions reads and can refuse them with 429. Only the level reaches other login classes
  (open question 15). Sampling uses the in-process sources in section 5.8.2. Known weakness:
  `get-log` moves the whole file every poll with no size cap in J-Wicket (open question 7).
- **Audit volume.** Sessions polling writes one audit record per change of filters or outcome, not
  per poll (section 5.6).
- **Reads held for other tabs.** A read kept for the same web session's other tabs (section 5.5)
  is device data in the daemon's memory: usable for at most 2 s, dropped within about 30 s after
  that at the latest (the reaper), one per endpoint and source, never handed to another web
  session, and dropped with the session.
- **Web sessions.** Background polls cannot keep a session alive (section 5.1). The record kept to
  tell a signed-out browser why holds only the reason and the time, is bounded, and never signs
  anyone in.
- **Browser storage.** No device data in storage; per-session history lives in memory for the
  tab; exports are explicit downloads ([ADR 0007](../adr/0007-offline-capable-meaning.md)). The one
  thing kept is query text the operator saved (UI-004-05), which can still name addresses,
  policies and users on a shared workstation (open question 14).
- **Hiding is display only.** Hiding the user's own `UI_NETCONF_CMD` lines is a browser filter with
  a visible counter; it never hides another user's lines and never removes anything server-side.
- **Regex in the browser.** `~` and `/regex/` run in the operator's own tab, never on the device.
  A slow pattern can only stall that tab: it is a self-inflicted denial of service, typed into a
  filter or arriving in a crafted link, not a risk to the device or the daemon. Three things keep it
  from happening ([ADR 0013](../adr/0013-user-regexes-run-in-a-linear-time-matcher.md);
  [`regexvm.js`](../../src/jwicket/static/js/regexvm.js), [`query.js`](../../src/jwicket/static/js/query.js),
  [`views/logs.js`](../../src/jwicket/static/js/views/logs.js)):
  - **A linear-time matcher runs every user pattern.** The browser's backtracking engine never runs
    one. J-Wicket reads the pattern and runs it in its own NFA (a Pike VM), so testing one line costs
    at most (line length + 1) times the pattern's NFA states: no pattern can backtrack exponentially
    or polynomially. Which characters a literal, class, escape or `.` matches is still decided by the
    browser (each such atom is a native `^(?:atom)$` tested on one character with the flags in effect),
    so case folding under `i` and `iu`, `\p{...}` under `u`, `s`, `m` and `\b` give exactly the
    browser's answers, and a filter keeps exactly the lines the browser's own `RegExp` would. Flags
    `i`, `m`, `s` and `u` apply; `g` and `y` are dropped, because a filter only tests.
  - **It refuses what it cannot run linearly or read exactly,** with an inline error at the term in
    the UI's usual style, saying what was refused and what to write instead: lookahead and
    lookbehind, back-references (numbered and named), patterns longer than 2,048 characters, patterns
    that need more than 768 NFA states (`MAX_STATES`, which bounds one 2,048-character line to tens of
    milliseconds), more than 32 different classes and escapes, more than 16 `\p{...}`, groups nested
    more than 128 deep, and syntax it does not read exactly (it fails closed). Two places where the
    engine itself departs from the standard are refused rather than imitated: `\B` matching inside a
    surrogate pair under `u`, and V8 merging case-insensitive branches that start with letters such
    as `K` and the Kelvin sign. An invalid pattern gets the browser's own syntax error.
  - **The text is capped and Logs keeps a time budget.** A pattern runs over at most the first
    2,048 characters of each text. In Logs a refilter checks lines newest first for at most 150 ms,
    and the new lines of one read for at most 50 ms (the clock is looked at every 64 lines). When
    it stops early the lines it did not reach are not shown and not counted, and the view says so
    (a notice, a marker row, the count, the empty state and the export menu); a slow live append
    pauses live and asks the operator to change the query before resuming. This is the second line
    of defence: a pattern near the state budget costs milliseconds per line, and a window holds
    thousands of lines. Sessions, Policies and Objects filter at most a few thousand short texts and
    have no time budget; with the matcher, a filter there costs at most the number of rows times one
    line's bound.

  The static check this replaces, a heuristic that refused shapes it believed were slow, was found
  to let through, or to take seconds itself on, 97 patterns that froze a tab for 0.2 to 12 s each (an adversarial hunt).
  A terminable Web Worker would need a Trusted Types policy for `new Worker(url)`; it is not
  proposed. Owner decision OD-11, whose default was the check plus the time budget, was decided on
  2026-11-25: the linear-time matcher plus the time budget (ADR 0013).

## 10. Acceptance tests

"Met (fixtures)" means the named tests pass against synthetic fixtures; "Met (unit)" means a pure
browser module passes its unit tests. Nothing is met on a device. Test names are `Class.method`
in [`test_live.py`](../../tests/test_live.py) unless another file is named.

| ID | Criterion | Tests | Status |
| --- | --- | --- | --- |
| AC-004-01 | Filters map to RPC parameters, host bits normalised, bad values refused (400), unknown keys ignored, limit clamped, every documented protocol keyword accepted | `SessionFilterTests.test_valid_filters_map_to_rpc_parameters`, `.test_host_bits_are_normalised_not_rejected`, `.test_bad_values_are_refused`, `.test_limit`, `.test_application_is_an_alg_type_of_the_yang_enumeration`, `SessionParseTests.test_documented_protocol_keywords`, `LiveHttpTests.test_sessions_pushdown_filters`, `.test_sessions_bad_filter_is_400` | Met (fixtures). Element names: Q-REL-01 |
| AC-004-02 | Rows are listed only when the matching count is known to be at most `MAX_UNFILTERED` (or, for a filtered request with no count, when the gauge's active count is), refused above it, and allowed when a narrower filter brings it under; a summary that fails or has no count gives `count-unknown` and no list RPC; a denied or unsupported summary gives that state and no list RPC (for a filtered request whose table-wide gauge reads, as `filter-rejected` with that state in `summary_status`) | `LiveHttpTests.test_refusal_follows_the_matching_count`, `SessionGuardTests.test_summary_timeout_sends_no_list`, `.test_summary_without_a_count_sends_no_list`, `.test_filtered_summary_without_a_count_is_bounded_by_the_active_count` (these four also assert the `reason`), `.test_denied_or_unsupported_summary_is_that_state_without_a_list`, `.test_rejected_filter_is_filter_rejected`, `.test_unfiltered_or_both_failing_stays_unsupported`, `.test_known_small_count_lists` | Met (fixtures). Threshold: Q-LOAD-02 |
| AC-004-03 | A filtered read keeps the table-wide gauge | `LiveHttpTests.test_filtered_read_keeps_the_table_wide_gauge` | Met (fixtures) |
| AC-004-04 | Wings, policy name and index (the documented `/n` suffix split off), source NAT, cluster and SPU locations with distinct ids, truncation stated, counts summed over one node's SPUs and the largest node used on a cluster | `SessionParseTests.test_wings_policy_and_source_nat`, `.test_cluster_and_spu_locations_keep_ids_distinct`, `.test_limit_truncates_and_says_so`, `.test_cluster_limit_counts_sessions_and_keeps_both_copies`, `.test_cluster_ids_follow_the_first_node`, `.test_policy_without_index`, `.test_documented_n_suffix_is_split_off`, `.test_summary_sums_spus_within_one_node`, `.test_cluster_summary_uses_the_largest_node`, `.test_lone_out_wing_is_used_once`, `.test_lone_in_wing_is_used_once`, `.test_reversed_wing_order`, `.test_unlabelled_legacy_wing_is_the_forward_wing`, `.test_two_wing_nat_in_both_directions`, [`SessionFieldTests`](../../tests/test_session_fields.py) | Met (fixtures) on **inferred** element names |
| AC-004-05 | Sign-in required; 1.5 s rate limit with `Retry-After`; non-root scope refused; a read that waits more than 5 s for the operator's device session gets 429 with `Retry-After: 2` and sends no RPC | `LiveHttpTests.test_requires_sign_in`, `.test_sessions_read_and_rate_limit`, `.test_sessions_scope_other_than_root_refused`, `SessionGuardTests.test_busy_device_session_is_429_not_a_queue`, `SlowListTests` | Met (fixtures) |
| AC-004-06 | Denied reads are explicit states: the sources; log lines when the sources read is denied; the session summary and list | `LiveHttpTests.test_denied_log_read_is_an_explicit_state`, `SessionGuardTests.test_denied_or_unsupported_summary_is_that_state_without_a_list`, `LogSourcesFailureTests.test_denied_sources_are_read_once_per_ttl` | Met (fixtures) for the listed cases. [Dev3 device observation](../evidence/2026-11-26-srx4100-dev3/README.md): sources succeeded and listed `messages`, then `get-log` returned the panel's `denied` state with zero lines. The fixture test for this case (sources read, then `get-log` denied) is `RecordedVsrxHttpTests.test_listed_file_denied_after_sources_ok` in [`test_recorded_vsrx.py`](../../tests/test_recorded_vsrx.py), on the [recorded vSRX denial](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/get-log-denied.xml); no browser test. Report and buffer denial after sources succeed remain untested. Full Q-AUTH-03 remains open |
| AC-004-07 | Sources: configured files only, path-like names dropped, deactivated files listed and marked, `messages` assumed, structured-data flag, stream mode explained with its hosts, RADIUS servers and local stream files, deactivated mode, report, stream and `security log` reported as not in effect, `security log disable` reported | `LogSourceTests.test_files_and_stream_mode`, `.test_messages_assumed_when_not_configured`, `.test_validate_file_allowlist`, `LogSourceStateTests.*` (9 tests), `ReportHttpTests.test_sources_explain_stream_mode`, `LiveHttpTests.test_log_sources_and_tail` | Met (fixtures) |
| AC-004-08 | Documented default mode per exact model name and, where it depends on it, the release; `null` where undocumented or where the release is unknown | `ModeAndExpressionTests.test_default_modes`, `.test_release_parsing` | Met (unit). Effective behaviour: Q-LOG-01 |
| AC-004-09 | `report` offered whenever `security log report` is configured and active, with a `note` outside stream mode on a Feature Explorer 8049 model and `supported: false` before 23.1R1, and not offered when report is not configured or is deactivated; `buffer` in event and stream-event mode | `LogSourceStateTests.test_report_is_shown_whenever_configured_with_a_note_where_undocumented`, `.test_report_queries_need_23_1`, `.test_deactivated_mode_report_and_stream`, `LiveHttpTests.test_report_source_is_offered_only_when_configured` (branch fixture: event mode, no report), `.test_event_mode_buffer_source`, `ReportHttpTests.test_sources_explain_stream_mode` | Met (fixtures). The note cases tested are stream-event mode and unlisted models (SRX550, SRX5800); report in plain event mode is not tested on its own |
| AC-004-10 | Tail: last N on first read; only new lines after; window slide found by digest; rotation is a reset; substring filters with drop count; cursor and term validation; control characters removed; reply text shapes | `TailTests.*` (8 tests) | Met (unit) |
| AC-004-11 | Unknown sources and files, bad cursors, bad `lines`, report types, expressions and buffer times refused with 400, all except file membership before any device read and without using up a read slot | `LiveHttpTests.test_log_file_allowlist_and_validation`, `LogSourcesFailureTests.test_bad_parameters_are_400_before_any_device_read`, `.test_a_bad_request_does_not_use_up_the_read_slot` | Met (fixtures) |
| AC-004-12 | `contains` filters on the server side of the wire | `LiveHttpTests.test_log_contains_filter_pushdown` | Met (fixtures) |
| AC-004-13 | Report read; type, expression length and characters, times and count validated; a first read sends `descending` and returns the lines oldest first; on a release before 23.1R1 the answer is `unsupported` without an RPC | `ReportHttpTests.test_report_read_and_validation`, `.test_first_report_read_asks_for_the_newest_records`, `ReportReleaseTests.test_old_release_report_read_is_unsupported_without_an_rpc`, `ModeAndExpressionTests.test_expression_validation` | Met (fixtures; the populated text layout also on replies recorded on SRX4100 25.2R1-S1.4, `RecordedTextLayoutTests` in `test_logs_report.py`). Other releases' layout: Q-REL-01. Default order: Q-LOG-01 |
| AC-004-14 | Buffer events and rendered lines; `since` format enforced; `self_noise` present | `ModeAndExpressionTests.test_buffer_events_shape`, `LiveHttpTests.test_event_mode_buffer_source` | Met (fixtures) |
| AC-004-15 | Query language, typed comparisons, CIDR matching, sessions/logs/policies fields; user regular expressions run in the linear-time matcher with the browser's answers (section 9) | [`regexvm.test.mjs`](../../tests/js/regexvm.test.mjs) (differential against the engine, the 97 hunt patterns, linear time at 512 to 2,048 characters, refusals); [`query.test.mjs`](../../tests/js/query.test.mjs): the "regular expressions: ..." tests, "terms: key:value, key=value, comparisons, bare values", "CIDR-aware address matching (IPv4 and IPv6)", "sizes, durations and integer comparisons", "logs fields over parsed lines: severity order, NAT, time and age", "FIELDS cover each view with typed keys and getters", and the rest of the file | Met (unit) |
| AC-004-16 | Pushdown planner for sessions, log files and reports, with the 256-byte AND-prefix fallback | `query.test.mjs`: "sessions pushdown: positive top-level AND-ed ":"/"=" terms on device keys", "sessions pushdown keeps negations, ORs, alternatives, wildcards, ranges and bad values in the browser", "logs file pushdown: contains / exclude, at most 4 terms of 120 characters", "logs report pushdown: the J-Web expression syntax", "logs report pushdown falls back to the largest AND-prefix within 256 bytes", "time terms set report start/stop and the buffer "since", and stay in the browser", "address spellings: ..." (two tests); the server's half of the same table: `test_live.py` `AddressSpellingHttpTests` | Met (unit) |
| AC-004-17 | Every corpus line tokenises back to exactly itself | [`logparse.test.mjs`](../../tests/js/logparse.test.mjs): "every corpus line tokenises back to exactly itself", "tokenisation stays lossless on every prefix of every corpus line, and with hints" | Met (unit) on 46 documentation lines and the development-server corpus |
| AC-004-18 | RT_FLOW decoding (structured data, BSD text across releases, buffer), other families, formats | `logparse.test.mjs`: "every documented RT_FLOW line decodes with the right session id, 5-tuple, policy, zones and NAT", "every dev-server RT_FLOW line decodes correctly (structured data, BSD text and buffer)", "RT_FLOW BSD positional bodies across releases (24.4 template, NAT rule types, LSYS)", "RFC 5424: PRI severity and facility, SD-ID, no SD-ID, bracketless, no PRI", "BSD: default, explicit-priority, year and millisecond time formats, year inference", "decode: screen, IDP, commit, configuration mode, login, VPN, link" | Met (unit) |
| AC-004-19 | Own-read detection: `UI_NETCONF_CMD` lines of the signed-in user only | `logparse.test.mjs`: "isSelfRead: UI_NETCONF_CMD lines of the signed-in user only" | Met (unit); hiding in the view open |
| AC-004-20 | UI requirements UI-004-01 to UI-004-42 in a browser against the development server (`branch`: event mode, syslog files, buffer; `branch-edge`: a table too large to list unfiltered, denied and failed session reads; `cluster-lsys`: cluster, stream mode, on-box report; `auditor`; the cases listed in [tests/fixtures/README.md](../../tests/fixtures/README.md#cases-for-the-ac-004-20-browser-check)), with no console errors or CSP violations, and smooth at 2,000 rows | Browser check against the development server, by hand or driven by an external, development-only browser tool ([CONTRIBUTING, browser rules](../../CONTRIBUTING.md#browser)), screenshots at desktop and phone widths | **Not met**: the check was run on 2026-11-29 against UI-004-01 to UI-004-42 ([record](../evidence/2026-11-29-ac-004-20-browser-check/README.md)): of 29 requirements, 11 Pass, 14 Partial, 2 Fail (UI-004-04, UI-004-41) and 2 Unknown (UI-004-11, UI-004-40); no console error or CSP violation came from J-Wicket. Sessions could not be measured at 2,000 rows (no fixture has that many sessions); in Logs, at 2,516 lines and more, the main-thread time of each scroll step was measured, with no step over 16.7 ms, so smoothness there is inferred (paint and real frame timing not measured). Not signed off |
| AC-004-21 | AC-004-01 to -14 pass against recorded replies from a qualified platform, including a cluster and a multi-SPU platform | Q-REL-01 recorded fixtures | **Not met**: replies are recorded on two platforms, one release each, and neither is qualified: SRX4100 25.2R1-S1.4 (the session summary and list, the log-source configuration and the buffer, [`test_recorded.py`](../../tests/test_recorded.py)) and vSRX 24.4R2-S3.5 (a filtered list, both summaries, `get-log` allowed and denied, [`test_recorded_vsrx.py`](../../tests/test_recorded_vsrx.py)). No cluster, no multi-SPU platform, and where `session-state` appears, and so whether State shows an HA role on any reply, is open (7.3) |
| AC-004-22 | On a qualified platform, listing at `MAX_UNFILTERED` at the restated B1 paced Auto interval (`3×` the read length, at least `15 s`; owner-decided 2026-12-24, governance D33, replacing the retired `5 s` delay) meets Q-LOAD-02 | Q-LOAD-02 | **Not met** |
| AC-004-23 | A failed sources read is cached per web session (denied or unsupported 60 s, other failures 10 s); while it fails, `/api/logs` answers 200 with the state and repeats within 1.5 s get 429 | `LogSourcesFailureTests.test_denied_sources_are_read_once_per_ttl`, `.test_other_failures_are_retried_sooner` | Met (fixtures) |
| AC-004-24 | A configuration reply with no `<configuration>` is a `failed` panel on `/api/logs/sources` and `/api/logs` (and on Spec 001's endpoints), not HTTP 500 | `MalformedReplyTests.test_every_configuration_reader_reports_failed` | Met (fixtures) |
| AC-004-25 | Repeated session polls with the same filters and outcome write one `read_sessions` audit record | `SessionGuardTests.test_repeated_polls_are_audited_once` | Met (fixtures) |
| AC-004-26 | Health parsers read the replies recorded on SRX4100 25.2R1-S1.4 exactly (CPU split and busy, memory, load, temperatures, uptime; SPU CPU, memory and sessions); a cluster wrapper, two routing engines and several SPUs keep node, slot and FPC/PIC; missing or non-numeric figures are `null`; an empty reply is `failed` | [`test_health.py`](../../tests/test_health.py) `RecordedReplyTests.*`, `LayoutTests.*` | Met (recorded replies, one platform and release) |
| AC-004-27 | `/api/health` needs sign-in, allows one read per 5 s per operator with `Retry-After`, and reports each part's state on its own: one part denied leaves the other, a fixture without the replies gives `unsupported` for both, and the device's error text does not reach the browser | `HealthHttpTests.*`, `UnsupportedFixtureTests.*` in [`test_health.py`](../../tests/test_health.py) | Met (fixtures). Denied wording on a device: Q-AUTH-03 |
| AC-004-28 | The System health tile shows the figures and the two charts with a legend, a crosshair readout on hover and from the keyboard, and a table view, in every colour scheme, night and day | Browser check against the development server | Exercised by hand (HPE day, Obsidian and Nordic night); not signed off. Part of AC-004-20 |
| AC-004-29 | Pressure levels (5.8.1): each entry condition enters its level; a short-window entry needs P8 consecutive samples; leaving needs the margin P7 on P8 consecutive samples and the dwell P9; down is one step at a time; the latency signal is off until 20 baseline turns exist; on the `loadavg` source P2 and P5 never apply | `LevelTests` and `SourceTests.test_loadavg_has_no_short_window` in [`tests/test_pressure.py`](../../tests/test_pressure.py), on a fake clock and scripted samples | **Not met** (not signed off). Built and unit-tested in [`pressure.py`](../../src/jwicket/pressure.py); Sessions consults the level. P1 to P11 stay provisional until Q-LOAD-04 |
| AC-004-30 | Sampling (5.8.2): one sampler thread every P10; the first source that passes its start-up check is used and named in the log and `meta.pressure.source`; `cp_time` and `loadavg` send no RPC; `sysctl` runs as an argument list with a fixed path, no shell and a P6 timeout, and output other than five non-negative integers is a failed sample; the `rpc` fallback sends at most one `get-route-engine-information` per P10 daemon-wide, on the requesting operator's session | `PressureLifecycleTests`; `SourceTests` and `SamplerTests` (start-up check, a source that raises, the log line) | **Not met**. Local sources only, with fixture coverage. `source` is logged, not shared (open question 15). `sysctl` is left out (no subprocess) and the `rpc` fallback is not built (open question 15) |
| AC-004-31 | At `high` an unfiltered session list or a whole-file log request gets HTTP 429 with `reason: "pressure"`, a `Retry-After` of P13 and `pressure` in the body, and no RPC is sent; `rows=none`, the gauge, bounded log reads and `/api/health` are still answered | `PressureGuardTests.test_high_refuses_with_429`; `LogPressureTests` in [`tests/test_pressure_reads.py`](../../tests/test_pressure_reads.py) (whole files, the log sources, a level that rises while the read waits); `NeverRefusedTests` | **Not met** (not signed off). Built, with fixture coverage. Device validation is pending (Q-LOAD-04 phase 4) |
| AC-004-32 | At every level at most one session-list RPC is in flight for the whole daemon, and a second list request waits at most 5 s, then gets the busy 429; at `elevated` and `unknown` the list cap is P12 and the floors and suggested intervals are those of 5.8.3 | `ListSlotTests.*` in [`test_live.py`](../../tests/test_live.py) (the slot: two operators, the 5 s wait and busy 429, release after a timed-out, lost or raising list, `rows=none` and `/api/health` not held by it); [`test_list_slot.py`](../../tests/test_list_slot.py) (the same with an operator already waiting, sign-out in mid-list and during the wait, a busy device session, every read route, and the caps, floors and suggested intervals at each level while the slot is held); `PressureGuardTests` (the P12 cap and the floors); `LogPressureTests` and `OverviewListTests` in [`test_pressure_reads.py`](../../tests/test_pressure_reads.py) (log floors, sources cache, the Overview's list) | **Not met**. Every clause has fixture coverage. In flight means J-Wicket is waiting for the reply: a list that timed out may still be running on the device (5.8.5). Device validation is pending: Q-LOAD-04 phase 4 |
| AC-004-33 | A sample that times out or takes longer than P6, on a source that passed its start-up check, makes the level `high`; a sample older than P11 makes it `unknown`; on the `rpc` source a denied sample with no fresh sample elsewhere makes it `unknown`; at `unknown` reads follow the `elevated` column, and no device or `sysctl` error text reaches the browser | `LevelTests`, `SamplerTests` (a figure that is not a number, an unrecordable level change), `PressureGuardTests` and `LogPressureTests` | **Not met**. Fixture coverage for the local sources. The RPC fallback is not built (open question 15) |
| AC-004-34 | Under the conservative resolution of open question 15 (owner-decided 2026-12-24), every web session gets `meta.pressure.level` only unless its own `/api/health` read returned routing-engine CPU within P11; only such an authorized session receives `since`, `reasons`, `source` (and on 200 responses, `sampled_at`, `re_busy`, `re_busy_sustained`); a pressure 429 body never carries CPU figures, and a denied login class never learns `reasons`, `since`, `source`, or figures | `PressureSharingTests` in [`tests/test_pressure_reads.py`](../../tests/test_pressure_reads.py): denied login class sees only `level` across every endpoint and level; authorized class gets detail + figures on 200 and detail without figures on 429 within P11, and reverts to `level` only after P11 or denial | **Met (fixtures)**; Q-LOAD-04 device validation pending |
| AC-004-35 | One `read_pressure` audit record per level change (from, to, reasons), not per sample | `PressureLifecycleTests` | **Not met**. Fixture coverage only |
| AC-004-36 | The `elevated`, `high` and `unknown` lines of 5.8.4 show on Sessions, Logs and the health tile; at `high` the last rows stay dimmed with their age; the state is announced once | Browser check against the development server with a fixture that scripts the level; part of AC-004-20 | **Not met** (not signed off). Built on all three, with fixture coverage in [`pressure-views.test.mjs`](../../tests/js/pressure-views.test.mjs) and [`sessions-retention.test.mjs`](../../tests/js/sessions-retention.test.mjs). `python -m jwicket.devserver --re-busy 20,20,90,20` scripts the level for the browser check |
| AC-004-37 | On a qualified platform under generated routing-engine load (Q-LOAD-04): the local source's busy figure agrees with `show chassis routing-engine` within B6; J-Wicket reaches each level within two sampling intervals of the device crossing its threshold; its read RPCs per minute fall as 5.8.3 says; at a steady load it changes level at most twice in 10 minutes; and the sampling's own cost is within B3 (D9) | Q-LOAD-04 | **Not met** |
| AC-004-38 | Every P*n* in 5.8 (P1 to P14) is replaced by a value measured in Q-LOAD-04 (or confirmed by it) and recorded here, with the platform class and CPU source it holds for | Q-LOAD-04, Q-LOAD-02 | **Not met**: all provisional |
| AC-004-39 | After a pressure 429 on `/api/sessions?rows=list`, the browser polls unfiltered `rows=none` every 15 s while the list is held, including with 30 s, 60 s and longer Auto waits (the 429 hold-off is keyed by path, log source and `rows`), shows the `high` line, keeps the last rows dimmed with their age, and waits for both the paced deadline and `Retry-After` before listing again | The hold-off key: the `api.js` `bucket` tests in [`api-holdoff.test.mjs`](../../tests/js/api-holdoff.test.mjs) (built). The [Sessions fixture](../../tests/js/sessions-retention.test.mjs) checks the retained list, gauge, hold and recovery. | **Not met**. The rendered AC-004-36 browser check remains open. |
| AC-004-40 | `/api/health`, `rows=none` and bounded log reads are never answered 429 `pressure`, at any level | `NeverRefusedTests` in [`tests/test_pressure_reads.py`](../../tests/test_pressure_reads.py): each read at each level, with nothing cached | **Not met** (not signed off). Fixture coverage only |
| AC-004-41 | At `high` a session list with a device-side filter runs the filtered counted summary first and lists only when `matching` is at most P14; above P14 it gets the pressure 429 and no list RPC is sent | `PressureGuardTests.test_high_allows_a_narrow_list` and `.test_high_rejects_large_or_unknown_counts_before_gauge` | **Not met**. Fixture coverage only |
| AC-004-42 | A session list reply carries `read_s` and suggests three times it, rounded up, and at least 15 s, refused and shared replies included; the Sessions view waits the larger of that suggestion, the operator's 30 s or 60 s choice and `min_interval_s`, and offers no shorter choice | `ReadPaceTests.*`, `SlowListTests` (a joined reply keeps the original's figures); [`sessions.test.mjs`](../../tests/js/sessions.test.mjs) and [`sessions-retention.test.mjs`](../../tests/js/sessions-retention.test.mjs): the wait rule | Met (fixtures). The added busy it predicts (about 13.5 points) is not measured on a device |
| AC-004-43 | Each 200 list identifies one original attempt with RPC counts by purpose and monotonic stage times, omits skipped work, preserves the observation on cache/join and times encoding per delivery. RPC counts, guards and summary-only responses are unchanged. | HTTP fixture tests, including concurrent reads; [`test_session_rpc_counts.py`](../../tests/test_session_rpc_counts.py) compares the lab driver's counts with the fake device's own call log for full, filtered, refused, shared and failed reads; plus Q-LOAD-02 | Fixture checks only, device check pending |
| AC-004-44 | Sessions shows original and delivery timings, original and new RPC counts, sample count, receipt age, gap and rolling percentiles. No extra polling or stale sample promotion. Reset on device query change and break gaps on interruptions. | Node fetch and view tests, browser check and Q-LOAD-01 | Fixture checks only, including a [fixture browser check](../evidence/2026-12-22-session-diagnostics-browser.md) in Chromium. Hardware qualification pending |

## 11. Qualification needed

Definitions, methods and pass criteria are in [governance.md](../governance.md).

| Test | What it settles for Spec 004 |
| --- | --- |
| Q-REL-01 | Recorded `get-flow-session-information` replies: list (brief), summary, filtered summary, on a branch device, a cluster and a multi-SPU platform (where the SPU label sits in a list reply); `\| display xml rpc` for each filter used; `get-log` reply encoding; the `get-sec-log-report-detail-*` reply wrapper; `get-security-log-information` reply; the error each returns when denied or unsupported |
| Q-LOAD-02 | List cost at 1k, 5k and 20k sessions; whether `MAX_UNFILTERED` stands, per platform class (lowered from 5000 to 1000 and then to 500 on 2026-12-07 from Q-LOAD-04) |
| Q-LOAD-01 | Sustained polling of sessions and of `get-log` on a 1 MB and a larger file: RE CPU, memory, mgd |
| Q-LOAD-03 | `UI_NETCONF_CMD` lines per minute per open view at 2, 5, 10, 30 s |
| Q-LOAD-04 (adopted 2026-11-29, D22) | Section 5.8: whether `ctypes` and `/sbin/sysctl` work for the daemon on the device; whether the local busy figure matches `show chassis routing-engine`; what the `cpu-idle` windows measure (for the `rpc` fallback); the sampling's own cost; J-Wicket's share of routing-engine CPU per read; the values of P1 to P14; whether the levels hold without flapping; budgets B1 to B6 in governance. Plan: [SRX4100 routing-engine load test plan](../test-plans/srx4100-re-load.md) |
| Q-LOG-01 | Log source matrix per security log mode and platform: effective default mode, what lands in the buffer, report availability (including SRX5000 and event mode), which report types accept `expression`, `count` ordering with and without `descending`, time zone |
| Q-AUTH-03 | `read-only` class on `get-log` (denied, and how) while it can read the log configuration; `view`-only class on the report RPCs and on `get-security-log-information` |
| Q-AUTH-01 | Reads run as the signed-in operator, so the permission results above are the operator's |
| Q-HA-01, Q-HA-02, Q-HA-03 | Active/Backup copies and their XML; summary counts per node; which node serves the page; MNHA session fields |
| Q-HW-01 | Parsing a 2,000-row list and a 1 MB log on an SRX300-class RE |
| Q-SEC-01 | Review of filter validation, log rendering and exposure |

## 12. Open questions

| # | Question | Who decides | Settled by |
| --- | --- | --- | --- |
| 1 | **Answered in the code (2026-11-24):** when the matching count is unknown the list is refused (`count-unknown`), except for a filtered request whose active count is at most `MAX_UNFILTERED` (section 5.2). The security reviewer confirms at Q-SEC-01 | Security reviewer | `SessionGuardTests`, Q-LOAD-02 |
| 2 | Is 5,000 the right refusal threshold, the same on every platform? The documentation review suggested about 2,000 as an example. **Answered (owner, 2026-12-07):** no; 1,000, common to every platform (open question 20), from [Q-LOAD-04 phase 2](../evidence/2026-12-07-srx4100-re-load-phase2/README.md), where a list of about 2,000 rows passed the 30 s default RPC timeout. The owner kept the timeout. Then 500 (governance D25), after lists at 1,000 ran past B1's 20 s limit and lists of about 500 to 560 rows took at most 18 s ([B1 at about 500](../evidence/2026-12-07-srx4100-re-load-b1-500/README.md)) | Owner | Q-LOAD-02 |
| 3 | Add `node primary` or `node local` on clusters to halve the transfer, and more device filters (`policy-id`, `zone`, `nat`, ranges)? Each needs its `\| display xml rpc` recorded. For `policy-id`, `family` and `zone`, what they match is **unknown**; owner decision OD-03 defaults to not sending them, and the owner may veto that default. Device-side paging (`count`, `start-identifier`, 7.1) is OD-01, default not sent | Owner, then contributors | Q-REL-01, Q-HA-01, Q-LOAD-02 |
| 4 | Sessions and logs for logical and tenant systems. The RPC YANG has a `choice lsys` (logical system, root logical system as the default, tenant, all); it needs the permission model (does a root operator see a logical system's sessions, does a logical-system user see only theirs) and a recorded reply. Owner decision OD-02 defaults to keeping the 400, and the owner may veto that default | Owner | Q-REL-01, Q-AUTH-03 |
| 5 | Which report types accept `expression`? J-Wicket sends it to any of the ten types | Contributors | Q-LOG-01 |
| 6 | Report reads without `start`: J-Wicket now sends `descending` on the inference that the default is oldest first (section 5.4). Is that right? What time zone do `start-time` and `stop-time` use? **Partly answered (2026-12-08):** on SRX4100 25.2R1-S1.4, `start-time` uses the device's local time, as the records do (section 7.9). | Contributors | Q-LOG-01 |
| 7 | `get-log` moves the whole file each poll and J-Wicket does not cap the reply size. Add a cheap change check first, cap the size, or probe `get-syslog-events` (count and time filters in its schema, runtime behaviour unknown)? | Contributors, security reviewer | Q-LOAD-01, Q-REL-01 |
| 8 | The v2 design notes list "policy deny" among the close-reason badges and omit several documented reasons. "policy deny" is not a close reason (a deny is its own event). Use the verified list in 7.11. **Followed in the code (2026-11-25):** the badges know the 28 strings of 7.11 and nothing else, and a deny event never gets a close-reason badge (UI-004-37). The UI owner confirms at AC-004-20 | UI owner | This spec |
| 9 | **Answered in the code (2026-11-24):** `read_sessions` is recorded only when the filters or the outcome change (section 5.6). The security reviewer confirms at Q-SEC-01 | Security reviewer | Q-SEC-01 |
| 10 | **Answered in the code (2026-11-25):** an ok gauge carries `summary.read_at` and `summary.cached` (section 5.2), and the Sessions view shows its age ("table-wide, N s ago") when it was reused | Contributors | `LiveHttpTests.test_filtered_read_keeps_the_table_wide_gauge`, `SummaryOnlyTests.test_summary_only_read` |
| 11 | Log files configured in groups have `group: null`; archived `.gz` files are not offered | Owner | Parity ledger |
| 12 | vSRX default mode: event per the mode page, stream per the general statement. Show which on the lab vSRX | Lab owner | Q-LOG-01 |
| 13 | Single-session drill-down through `get-flow-session-by-identifier` (named in the XML API Explorer 25.4 catalog) instead of the full list | Owner | Q-REL-01 |
| 14 | Saved queries (UI-004-05) keep query text in `localStorage`, and that text can name addresses, policies and users. Acceptable on shared workstations, with Spec 001 open question 13 (query state in the URL hash)? Architecture section 11 and ADR 0007 allow it only as operator-saved query text, never device replies | Security reviewer | Q-SEC-01 |
| 15 | **Decided** (owner, 2026-11-29: "15 - A"; conservative scope **owner-decided 2026-12-24**, #168: do not share `reasons`, `since`, `source` or figures across login classes — other classes see only `{"level": ...}`, while an operator whose own `/api/health` returned routing-engine CPU within P11 sees detail and figures on 200 and detail without figures on 429): share the pressure level daemon-wide. Only the coarse level, reasons and source cross web sessions, as J-Wicket's own admission state; busy figures still follow the operator's own health read (5.8.2). **The security reviewer still has to agree.** The shared level is the first device-derived value shared across login classes. What the reviewer is asked: (a) a class denied `get-route-engine-information` learns the level, its reason code and `since`, so that busy is at or above a known threshold and from when; the same class can infer the level from the 429s and raised floors anyway; (b) on the `rpc` fallback the level is derived from one operator's own read and reaches operators of another class, which ADR 0002 does not cover. **Proposed**, for the owner and the reviewer: sections 5.8.1 to 5.8.3 may be built before the review, and AC-004-34 is not called met until the reviewer agrees; if the reviewer does not agree, the level still gates every session's reads and `reasons` and `since` are withheld from a web session that cannot read routing-engine CPU. A level kept per web session is no longer an alternative, since one local sampler and one list slot (open question 18) serve the whole daemon | Security reviewer | Q-SEC-01 |
| 16 | **Decided** (owner, 2026-11-29: "16 - B"): at `unknown` (no CPU source works, or the sampler stopped) J-Wicket reads as at `elevated` and says so: a broken guard fails closed | n/a | Q-LOAD-04 phase 0 |
| 17 | **Decided** (owner, 2026-11-29: "17 - C"): no override at `high`, but a list with a device-side filter whose counted summary is at most P14 (100) matching sessions still runs. Reason: without it the operator goes to the CLI, where `show security flow session` costs mgd as much and has no cap | n/a | Q-LOAD-04 (P14) |
| 18 | **Decided** (owner, 2026-11-29: "18 - B"): one session list in flight for the whole daemon at every level. The owner expects two operators at most in practice (one SOC, one administrator); the slot also bounds the default four | n/a | Q-LOAD-02 (B2) |
| 19 | **Decided** (owner, 2026-11-29: "19 - A"): Spec 001's reads are left out of section 5.8, to be revisited if Q-LOAD-01 shows its configuration read is heavy on a large configuration | n/a | Q-LOAD-01 |
| 20 | **Decided** (owner, 2026-11-29: "Yes", to one common default set). The values P1 to P14 are one default set for all platforms. The percentages and timings (P1 to P11, P13) do not depend on routing-engine size; the absolute caps (P12, P14 and `MAX_UNFILTERED`) do, so their common default is the value measured on the weakest qualified platform. A platform class may loosen a value only with its own Q-LOAD-04 evidence, never past J-Wicket's share in B1, B2 and B4. The values themselves stay provisional until Q-LOAD-04 measures them | Owner records the measured values (D9, D22) | Q-LOAD-04, Q-HW-01 |
| 21 | What `cpu-idle` and `cpu-idle1` to `cpu-idle3` measure in `get-route-engine-information`, on which releases. Needed only for the `rpc` fallback and to pair figures in Q-LOAD-04 | Contributors | Q-LOAD-04 phase 1, Q-REL-01 |
| 22 | Does Junos offer load-aware RPC admission in mgd, or CPU and memory limits for an on-box JET application, on the qualified releases? None was found (5.8.6). If either exists, does it replace part of layer 2, and does an lo0 filter see the daemon's NETCONF to a loopback address? | Contributors, then owner | Q-REL-01 |
| 23 | **Decided** (owner, 2026-12-24: **Option A**, built in `SESSION_LIST_JOIN_WAIT_S = 25.0`, #170): how should a second tab of one web session stop costing its own lists (section 5.5)? The [model](../../tests/js/sessions-join.test.mjs) gives lists an hour and each tab's mean age of the rows on screen, for SRX4100 and then vSRX read times. Two tabs as built: 151 and 59 lists, 22 s / 27 s and 62 s / 68 s (one tab alone: 106 and 39 lists, 18 s and 46 s). **A, recommended:** let the one waiting request wait for an identical running list for up to 25 s instead of 5 s: 106 and 45 lists, no busy reply, and both tabs as fresh as one alone. Every reply is still the list that just ended, so read times, `meta.joined`, Zone pairs rates, the refresh button and OD-07 stay as they are. The cost is one connection slot, and the second of the account's two read places, held for up to 25 s; the browser gives up at 30 s. **B:** keep the last list for its paced wait and answer an identical automatic poll from it: 106 and 39 lists, but the second tab's rows average 31 s and 53 s old, and it still gets busy replies. B holds device data for 15 to 73 s where OD-07 allows 2 s, needs a mark that makes a pressed refresh read the device, and gives Zone pairs no rates from a kept list (Spec 009, section 6.3) | Owner | #170; two windows on a device ([test plan, 9.1](../test-plans/srx4100-re-load.md#9-paced-reads-and-sizes-above-the-cap-draft-2026-12-15)) |
