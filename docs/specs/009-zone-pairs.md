# Spec 009 — Zone pairs and measured session traffic

| Field | Value |
| --- | --- |
| Status | **Accepted** for implementation after owner merge of #128 and go-ahead on 2026-12-12. Qualification remains open. |
| Parity priority | Beyond parity, extending [catalog N3](../catalog.md). No change to a J-Web ledger row. |
| Gate | Proposed as optional work alongside G2. Inherits the G1 read and load constraints of [Spec 004](004-live-sessions-and-logs.md). No new gate. |
| Decides scope | Project owner. Existing gate sign-offs stand. |
| Code | [Sampler](../../src/jwicket/static/js/zonepairs.js) and [pair view](../../src/jwicket/static/js/widgets/zonepairs.js). Builds on [SessionsView](../../src/jwicket/static/js/views/sessions.js) and [FlowDiagram](../../src/jwicket/static/js/widgets/flowdiagram.js). |
| Tests | [Unit tests](../../tests/js/zonepairs.test.mjs). See section 14. |
| Decisions it rests on | [0002](../adr/0002-junos-delegated-sign-in.md), [0004](../adr/0004-no-sample-data.md), [0007](../adr/0007-offline-capable-meaning.md), [0016](../adr/0016-reads-back-off-under-routing-engine-load.md). No new ADR proposed for this browser-only slice. |

## 1. Status

| Part | State | Evidence |
| --- | --- | --- |
| Session input | Existing read path | Two recorded lists confirm the counter fields, as described in section 9. |
| Pair view and animation | First implementation | Ordered matrix, host and application filters, session detail and two aggregate rate lanes. The overall topology remains deferred. |
| On a device | Not run for this feature | No paired capture, device performance claim or qualification. |

## 2. Problem

“Which hosts in Trust are reaching Untrust, which applications are they using, and how much traffic is coming back?” An operator can filter sessions today but has to relate individual rows, policies and NAT views by hand. A visual answer needs to preserve direction, show gaps in the evidence and let the operator open the underlying rows.

[Spec 004 section 2](004-live-sessions-and-logs.md#2-problem) documents the J-Web 24.4 baseline. Monitor → Logs → Session uses log records. This proposal groups currently listed flow sessions. It adds a J-Wicket workflow without claiming additional parity.

## 3. Users and jobs

| User | Job | Result |
| --- | --- | --- |
| Operator | Compare initiation in both directions | Separate Trust → Untrust and Untrust → Trust cells. Replies stay with the initiating session. |
| Investigator | Trace an unidentified flow | Host, protocol, destination, port where present, policy, NAT and the original session. |
| Restricted user | Understand gaps | Scope, freshness, explicit permission states and a usable table when only session reads succeed. |

## 4. Scope and non-scope

The implementation has three parts.

1. **Zone pairs.** Keep Table as the initial view. Add a directional matrix and source/destination selectors. A cell and the equivalent selectors produce the same list. With two zones, opening one selects its peer for talking across zones. Preserve the diagonal for observed same-zone traffic.
2. **Pair detail.** Expand source addresses into application groups, then destinations and exact session rows. Reuse session detail for policy and NAT. Preserve selection on return to the matrix. Add the overall topology as another entry point only after counts reconcile.
3. **Motion.** Use independent forward and reply counter deltas. Retain a static representation of every number and state.

Defer deny events, persistent history, packet capture, IP enrichment, new RPCs and whole-device collection above the read budget. A later replay may show observed samples and gaps from this signed-in tab only. It cannot reconstruct sessions that started and ended between polls.

## 5. Principles

The table and diagram must reconcile for the same eligible rows. Selecting a host may hide other activity, but it cannot increase that host's displayed rate or rescale the path. Every displayed rate must be traceable to counters and an interval.

## 6. Behaviour

### 6.1 Existing reads

Subscribe to the existing Sessions lifecycle. Keep its validated device filters, interval floor, pause, hidden-tab handling, read pressure protections, audit and error responses. No separate timer for data, second inventory fetch, shadow query, per-zone polling or read on hover. The drawing clock runs locally.

The current routing-engine safeguard is **500 matching sessions**. Use `meta.max_listed` and the server's actual status. Smaller limits and refusals win. A selector applied to returned rows cannot reduce a device-side match count. For a refusal, retain the summary and offer supported filters such as source prefix, destination prefix, interface or protocol. Never fan out reads to work around the guard.

### 6.2 Row lifecycle

1. In `SessionsView.apply`, consume a fresh successful, untruncated list after `markBackups(rows)`. Use the full annotated list before browser filtering, sorting and virtualisation. Validate duplicate identities before any lossy deduplication. Skip ended rows, missing identities and backup copies even when the table shows them. If multiple possible primaries remain, withhold them and count the unresolved rows separately.
2. Store one compact prior sample per eligible location-qualified `id` in memory. Include the active login, device, logical/tenant scope, HA role and device-side filter set in the sampling context. Drop absent rows. Compare start times, or if both are absent compare read time minus duration within the existing two-second tolerance. Reject decreasing age, changed endpoints, ports, protocol, interface, policy or role and uncertain continuity. A new identity starts at baseline.
3. In `recompute`, apply the same browser predicate used by the table to the sampled rows. Reuse the existing policy index and `_zones`. A concrete, non-global and unambiguous single-source, single-destination policy supplies a **policy-derived** ordered pair. Expose all other rows as **Zone unknown** with a reason. Never multiply a row across possible zones. A failed inventory prevents pair attribution. Never silently ignore an unavailable selector.
4. Index rows by ordered pair, then by `in.src` and reported application. Include raw destination, protocol and service where available. Keep the original tuple and let `SessionDetail` and `FlowDiagram` explain translation. Preserve `junos:SSL` as a reported label. A blank value, `UNKNOWN` or `junos:UNKNOWN` goes to **Unidentified** with the raw value inspectable. Port 443 alone establishes no product identity.
5. Count eligible active sessions separately from the sessions that contributed a rate. Example labels are “83 of 90 sessions mapped” and “Forward rate from 72 of 83 sessions”. Provide an accessible list for each exclusion. Preserve distinct counts for unknown zones, filtered rows, backups, unresolved copies and rows still awaiting a second sample.

Each successful list updates the matrix or detail view once after filtering and sorting.
Local filter edits, inventory updates, pause and read failures still refresh it independently.

For a temporary inventory failure, a failed read, a 429, or a list refused for its size or an unknown
count in the same context, keep the operator's navigation in memory. Hide unavailable assignments and
never project prior rows through a refusal.
When a valid inventory and a complete list are available again, revalidate the pair, apply the
selected host and application (including **Unidentified**) and clamp the page to the result size.
A missing pair of endpoints in the recovered inventory, denial (of the list, the inventory request or
the configuration read), change of reader, device, device filter or scope, or teardown clears the saved
navigation. Explicit navigation supersedes it. The selection is never in the URL (section 13): a link or
the browser's Back button keeps it while the device filters stay the same, and never brings it back
after they changed.

### 6.3 Directional measurement

For each continuous session, calculate each direction (`in` and `out`) and counter independently. Use elapsed monotonic seconds between receipt of fresh lists as the sampling interval. Display it as approximate. `meta.read_at` has whole-second precision and helps detect cached or out-of-order replies. A repeated reply does not advance the sample or extend its expiry.

```text
pps = (packets_now - packets_previous) / elapsed_seconds
bps = 8 × (bytes_now - bytes_previous) / elapsed_seconds
```

Sum valid rates **after** per-session subtraction. Subtracting group totals confuses session churn with traffic. Never use the table's lifetime average for motion. If 1,200 forward packets and 8,000 reply packets accumulated in four seconds, show 300 pps forward and 2,000 pps back on the same pair.

| Observation | Display | Action |
| --- | --- | --- |
| First read or new session | Active count, rate pending | Store counters, no pulses |
| Valid unchanged packet counter | 0 pps, idle | Keep the path, clear its pulses |
| Missing, negative, unsafe or decreasing counter | Unavailable for that metric and direction | Rebaseline it. Never clamp a reset to zero. |
| Some contributors missing | Measured subtotal and contributor count | Show the measured portion. Never describe an incomplete zero subtotal as an idle group. |
| Display expired during a timely read | Dated, static matrix or detail from the previous complete list | Remove live rates and pulses. Keep navigation and compact counters until the collection deadline |
| Timeout, failed read, pressure backoff, pause, hidden tab or expired collection | Stopped with reason and sample time | Clear motion, discard baselines, resume with a fresh baseline |
| Denied, summary-only, refused or truncated | Server state and appropriate controls | No current pair totals or live motion |
| Sign-out, context change or teardown | Remove data, paths and selection | Drop all cached samples and cancel frames |

A successful, complete empty list is the only basis for “No sessions in this scope”. If there are eligible rows with unknown attribution, the empty cell can only say “No mapped sessions”. A read failure stops animation immediately.

[Sessions](../../src/jwicket/static/js/views/sessions.js) schedules the next poll after the current reply.
After a four-second read, Auto waits 15 seconds (Spec 004 section 5.5). If the next read takes
18 seconds, the two observations are 33 seconds apart.
[Zone pairs](../../src/jwicket/static/js/zonepairs.js) uses that full elapsed time to calculate rates.

- Stop motion and remove live rates when two polling delays have elapsed since receipt.
  The delay includes the minimum set by the server. In the example, live rates expire at 30 seconds.
  Date the live list with its device read time, because paced reads can keep it on screen for over a minute.
- If one uninterrupted poll started before that deadline, allow the matrix and detail to project the
  table's last complete list with a **Stale snapshot** notice showing device read time in UTC.
  Keep local navigation available, hide rates and animation and disable opening a row as a live session.
  Hide the snapshot if inventory is unavailable or the request or context changes.
- Keep only the prior counter and identity data in the sampler during this hold. The poll must complete
  in under 30 seconds from its start, matching the browser request timeout. In this example, the snapshot
  lasts three seconds before the fresh list can supply a rate over the full 33 seconds. At timeout, remove the snapshot and discard the baseline.
- A late start, replacement, timeout or interruption breaks continuity. A duplicate timestamp or
  cache hit cannot extend either deadline. A tab waiting for a new list receives `meta.joined: true`
  on completion and can use the fresh counters once, with the same timestamp checks as the reader.
  Failure, pause, hidden tabs and pressure backoff clear the baseline.
- A browser's monotonic clock can stop while the computer sleeps, which
  [MDN documents](https://developer.mozilla.org/en-US/docs/Web/API/Performance/now#ticking_during_sleep)
  for systems other than Windows. If `meta.read_at` advanced over five seconds more than the
  receipt clock, start a new baseline. A forward step of the server's clock has the same effect, so
  rates are missing for one interval.
- With Auto pacing, steady reads finish before the rates expire, so no snapshot appears. A 23-second read
  sets a 69-second wait: rates expire at 138 seconds and the next list arrives at 92 seconds. If that read
  never answers, the collection limit removes the rates at 99 seconds. A snapshot appears only when a read
  takes longer than the wait before it, such as 23 seconds after a 15-second wait: from 30 to 38 seconds.

One interval need not match a generator's nominal rate. Compare counted packets with the sends of the
same period, over complete send cycles. In an interval of `T` seconds, the
effects below are derived and checked on
[synthetic sends](../../tests/js/zonepairs-cycles.test.mjs), not measured on a device:

| Effect | Largest effect on one interval | Over a longer run |
| --- | --- | --- |
| Send phase: `N` steady flows that each send once per cycle | The packet count differs from `N × T / cycle` by less than `N`. For 370 flows, 20 s and 13.12 s, any total from 0 to 28.2 pps | None over complete cycles |
| Receipt time: the delay from counter read to receipt changes by `d` seconds | A steady rate is shown multiplied by `1 - d / T` | Only the first and last delays remain |
| Session churn | Too low by the packets before a session's first list and after its last | Remains |
| Counter reset that recovers to or past the previous value, with the same identity and no lower age | Too low by the counter's value at the reset, and possibly 0. Never too high | The next interval is correct. The lost packets remain missing |

### 6.4 Visual encoding

Use two lanes for a selected pair. `in` moves from the initiator toward the target. `out` travels back. Reversing the selector asks which sessions began at the other end. Exact values remain in the labels, including when motion is disabled.

| Signal | Proposed mapping for the first usability test |
| --- | --- |
| Observed throughput | Stroke width in CSS pixels = `1 + min(16, 2 × log2(1 + bps / 1,000,000))` |
| Observed packet rate | Pulses per second = `min(12, 2 × sqrt(pps / 1,000))` |
| Direction | Fixed two-second crossing for each pulse, independent of rate or latency |
| Session count | Numeric badge with the contributing session list |

At 12 Mbps, an average of 1,500 counted bytes per packet gives 1,000 pps. At 100 bytes it gives 15,000 pps. The widths match and the second lane emits about 7.75 pulses per second versus 2. The scale compresses high rates, so a pulse represents activity. It carries no packet timestamp, latency or packet-size measurement.

Accumulate fractional emissions using elapsed frame time. No minimum pulse rate. Clear pulses on idle and interruption. Cap the number of rendered paths, group overflow under an expandable Other with exact totals, and keep the full list accessible. Cache static geometry between layout changes and stop requesting frames when the view is inactive or motion is disabled.

### 6.5 Export and audit

No new export or server audit category. The existing table export keeps its current meaning. Opening a pair changes local display state only. The existing request path owns audit and error handling.

## 7. Cases the design must handle

An asymmetric download can have sparse forward pulses and dense reply pulses. An unrelated session initiated from the far side belongs in the other cell. A policy name reused across zones, global policy, hidden inventory or missing mapping remains outside concrete cells. An application may remain unknown even when its zone pair is known. Prioritise current evidence over preserving a visual selection.

## 8. Failure and recovery

On failover, never bridge counters between nodes. On device-filter changes start over. Browser-only filter changes regroup valid deltas immediately. Invalidate group attribution on inventory replacement. On a failed read, clear current values or show an explicitly dated, static last observation where the existing UI permits it. Never retain another user's result.

## 9. Data sources

| Read | Options and permissions | Evidence |
| --- | --- | --- |
| `GET /api/sessions` | Existing `get-flow-session-information` summary and list, existing validated filters and permission checks | [Spec 004 section 6](004-live-sessions-and-logs.md#6-data-sources), [live.py](../../src/jwicket/live.py) |
| Existing policy index | Reuse the current scoped committed inventory and its permissions. No read initiated by the new component. | [Spec 001](001-policy-inventory.md), `SessionsView.zonesFromIndex` |

Allowlist impact is zero. [The parser](../../src/jwicket/junos/sessions.py) reads `flow-session/flow-information/direction`, `pkt-cnt` and `byte-cnt` and exposes them on the two wings. It also supplies session identity, duration, policy, application and the tuples. A local check of the [SRX4100 capture](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md) and [vSRX capture](../../tests/fixtures/recorded-vsrx-24.4R2-S3.5/SOURCE.md) found both counters on both wings of 25 and 4 rows respectively. Six of those 29 rows parsed as `junos:UNKNOWN`. Neither file provides a second sample of those sessions.

## 10. Junos semantics this feature depends on

| Claim | Status | What settles it |
| --- | --- | --- |
| Both wing counters are present in the two named captures | Verified for these captures only | Recorded files in section 9 |
| Packet increments follow client and return traffic across SNAT, DNAT and clusters | Inferred from wing data. Counter update cadence and lag are unknown. | Q-REL-01 paired reads with controlled asymmetric traffic |
| A unique policy mapping represents the actual initiating zone pair | Inferred. A committed policy can change while an older session survives. | Compare with known ingress and egress in Q-REL-01 and restrict visibility in Q-AUTH-03 |
| Every platform supplies sufficient identity and role information for HA continuity | Unknown | Q-REL-01 cluster and multi-SPU captures including failover |

## 11. Measurement limits

These are observed rates for listed sessions that survived two reads. Very short sessions, time before the first observation, final increments after a session disappears and activity during gaps can all be missed. Polling smooths bursts. The sum need not match interface counters. If a deployment needs a complete matrix above the listing budget, qualify an aggregate data source separately before promising that coverage.

## 12. UI requirements

| ID | Requirement | Status |
| --- | --- | --- |
| UI-009-01 | Table, Zone pairs and pair detail share scope, read-as, device, release, role, source, fixture banner, read time, filters and pause state. | Built, full browser acceptance pending |
| UI-009-02 | Matrix cells and selectors agree. Swap reverses initiation. Back restores selection and keyboard focus. | Built, full browser acceptance pending |
| UI-009-03 | Every group drills through to contributing rows and existing session detail. Show unmapped, unidentified and partial-rate states separately. | Built, full browser acceptance pending |
| UI-009-04 | Display direction, pps, Mbps, elapsed interval, counts, freshness and the compressed scale. Distinguish idle from unavailable. | Built, full browser acceptance pending |
| UI-009-05 | Offer equivalent keyboard and table access, AA contrast in both themes, explicit direction labels and reduced motion. No required hover. | Built, full browser acceptance pending |
| UI-009-06 | Match section 6 refusal, pressure, scope and recovery behavior. No client-side selector implies a device read was narrowed. | Built, full browser acceptance pending |

## 13. Security considerations

Keep existing sign-in, session expiry and scoped reads. Treat every label as untrusted. Use the project's DOM helpers and `textContent`, maintain strict CSP and Trusted Types, and ship no external scripts, services, fonts or network lookups. Keep device data out of URLs and persistent browser storage. Clear in-memory state on logout and teardown. Q-SEC-01 should check malicious labels, stale cross-login state and unintended requests.

## 14. Acceptance tests

Proposed fixture additions include two successive counter snapshots, reused IDs, a missing wing, unresolved policy names, same-zone traffic and a cluster role transition. Keep synthetic inputs confined to tests and the development server. The unit checks below use synthetic samples.

| ID | Criterion | Evidence required | Status |
| --- | --- | --- | --- |
| AC-009-01 | Sum of pair counts plus Zone unknown equals eligible rows. Swapping source and destination never counts replies as new sessions. | `tests/js/zonepairs.test.mjs`, ordered pairs and attribution | Met (unit) |
| AC-009-02 | Reproduce 300 and 2,000 pps at four seconds. Changing poll intervals preserves a constant rate. Reject gaps, duplicates, reuse, resets and missing fields. | Same module, counter transitions and timely reads crossing the display deadline. [Counted sends](../../tests/js/zonepairs-cycles.test.mjs) over complete cycles | Met (unit) |
| AC-009-03 | Appearing and disappearing rows cannot inflate aggregate rates. Count unresolved copies separately. Backups never contribute, including with Show backups enabled. | Same module, churn and HA | Met (unit) |
| AC-009-04 | Equal Mbps gives equal width. Increasing pps increases density until the cap. Idle, stale and reduced-motion states have no moving pulses. | Same module, 20/60/120 Hz synthetic clocks and browser checks | Not met |
| AC-009-05 | UI-009-01 through 06 pass with `branch`, `branch-edge`, `cluster-lsys`, `admin` and `auditor`. Check denied reads, 500/501 boundary, keyboard, screen reader, both themes, unsafe labels and clean console/CSP. | Browser against development server | Not met |
| AC-009-06 | Same data-read count as Table under the same scope, time and load. No frames after teardown. Respect the Spec 004 browser work budget and measure frame cost separately. | [Single-render and animation tests](../../tests/js/sessions-pairs-render.test.mjs) cover the widget in Node. Browser network, frame and routing-engine measurements remain open. | Not met |
| AC-009-07 | Verify direction, timing uncertainty, NAT, policy mapping and HA against repeated recorded replies on each claimed platform. | Q-REL-01 and Q-AUTH-03 | Not met |

## 15. Qualification needed

Use `tests/js/sessions-pairs-render.test.mjs` for synthetic slow reads,
`tests/js/sessions-pairs-slow.test.mjs` for whole paced cycles, timeouts and interruptions, and
`tests/js/sessions-pairs-navigation.test.mjs` for navigation recovery. During the browser check, record
time with a readable matrix, time with usable rates and age of the last unique observation separately.
A static snapshot contributes only to readability.

**Zone pairs log.** What reset the drill-down in SRX4100 window C
([evidence](../evidence/2026-12-15-session-polling/README.md)) is unknown. The end of the **Polling
diagnostics** panel keeps the last 200 changes in this view, in memory, one line each: a UTC time from the
browser's clock and the state of the panel, the inventory and the selection, in fixed words without zone,
host, application, session or user names. It makes no read. To repeat window C:

1. Select the pair, host, **Unidentified** and page 2, and leave the page visible and untouched for the
   window. The log records while the diagnostics panel is closed.
2. Before leaving Sessions, open **Polling diagnostics**, select the log text and copy it into the evidence.
   Leaving the view or signing out discards it.
3. Read it against the RPC log. `live` to `snapshot` or `reading` is the display expiry during a read, and
   `waiting` with no read running is the end of the collection. A line whose selection falls back to
   `matrix` ends with its cause: `operator`, `denied`, `device`, `context` (reader, scope or device filter),
   `zones` (missing from the inventory) or `reset` (new device filter, scope change or a list status that
   does not keep the selection). `rows` means a shorter list clamped the page. A log that starts
   after the selection was made means that the view itself was mounted again.

Use Q-REL-01 to capture repeated lists for a long-running controlled flow with known packet counts in both directions. Include an idle interval, unequal packet sizes, a short-lived flow, a session restart, NAT and a role change. Compare deltas against the same session's CLI counters over aligned windows, record collection latency and counter lag, and explain discrepancies before setting tolerances. The [load plan](../test-plans/srx4100-re-load.md) section 9.3 has the steps for the SRX4100 generator (not run). Q-AUTH-03 checks restricted reads. Q-LOAD-02 and Q-LOAD-04 compare read cost and backoff against Table. Q-SEC-01 covers the browser checks in section 13.

## 16. Dependencies

Reuse Specs 001 and 004. Suggested implementation boundaries are a pure `zonepairs.js` sampler and grouping module, a `widgets/zonepairs.js` renderer, and lifecycle hooks in `views/sessions.js`. Keep the current table and detail usable throughout rollout. No bundled sample data.

## 17. Open questions

| Decision | Who decides | Evidence |
| --- | --- | --- |
| Is policy-derived attribution sufficient for the first release? | Owner | Mapped fraction and mismatches in representative captures, including policy changes |
| Which thresholds for pulse saturation, path grouping and freshness feel accurate under load? | Owner and lab operator | Fixed-rate comparisons, user observation and Q-LOAD traces |
| Does a large deployment require an independent aggregate source? | Owner | Proportion of useful views refused above the current limit and a separate costed proposal |

## Sources

Reviewed 2026-12-12 at [robertsonc/jwicket b70dc38](https://github.com/robertsonc/jwicket/tree/b70dc38c1394e505f66a8b3ae643c36b364f214b). In addition to the sources linked above, see [CONTRIBUTING](../../CONTRIBUTING.md#propose-a-feature), [governance](../governance.md), the [spec template](000-template.md) and [session copy classification](../../src/jwicket/static/js/query.js).
