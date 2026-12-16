# J-Wicket Phase 1 session polling on vSRX and SRX4100

**14–15 December 2026 UTC · dev9 · lab observations for owner review**

Keep dev9 available for lab evaluation. Leave [B1 and Q-LOAD-02](../../governance.md#q-load-04-read-pressure-back-off) open.
On the SRX4100, the default Sessions table added **+33.83 percentage points of mean routing-engine (RE) busy**
at just 425–435 rows, and **+17.00** with a 100-row filter, both above the 15-point budget. (Medians gave +37 and +20.)
The longest recorded unfiltered read took 15.81 s. The extra load warrants investigation even though all 134 measured
unfiltered reads in A–C completed within 20 s. Window D has no browser timings.

**The 15 December SRX4100 follow-up met an abort criterion at 04:43:39 UTC.** During U5b the sampler
recorded 100% RE busy (0% idle). Polling continued. The [interval results](operator-report/README.md#13-follow-up-interval-test-on-the-srx4100-15-december)
remain useful for diagnosis only. U5 at the 5 s delay added 32.4 points. Longer waits added
22.7 at 10 s and 10.5 at 30 s. The 100-row filter added 9.7 at 10 s. During U5,
J-Wicket's process accounted for 13.7 points, sshd and mgd for 6.4, and 12.3 were unattributed.

The vSRX comparison found similar RE busy on both builds. On dev9, Zone pairs showed rates through long reads
that left dev8 waiting for a second sample. The builds ran on separate virtual appliances at different times.
The SRX4100 ran only dev9, so the effect of [PR 162](https://github.com/robertsonc/jwicket/pull/162) on its CPU use is unknown.

## Evidence and decision boundaries

This record distinguishes lab observations, independent calculations from archived samples and synthetic
fixture experiments. The [operator's report](operator-report/README.md) includes eight charts and sanitized
data. Where interpretations differ, this review uses the corrected UTC series and the flow count at each
observation. The [running log](operator-report/data/results_log.txt) predates the final clock correction.
The raw process and RPC logs and original offline harness outputs remain outside this record. No device
run was repeated for this review. The 15 December interval run is a separate follow-up, reported by the operator
with its own sanitized series, request timings, RPC counts and per-process CPU. There is no certification or acceptance status change.

| Question | Evidence | Decision |
| --- | --- | --- |
| [#144](https://github.com/robertsonc/jwicket/issues/144) duplicate rendering | vSRX matrix 21 rebuilds for 21 accepted polls. Detail 25 rebuilds for 21 polls and four interactions. The interactions were not individually correlated. Offline two rebuilds became one. | Supported for vSRX matrix. Count expiry writes separately. No SRX4100 rebuild counts or frame profile. |
| [#160](https://github.com/robertsonc/jwicket/issues/160) shared reads | 21 matched observations in both vSRX windows, 21 joined deliveries. 44 refusals among 86 attempts. | Live handoff confirmed on vSRX. Retry cost remains open. On the SRX4100 two windows made 49 list RPCs against one window's 42, so sharing was partial. |
| [#161](https://github.com/robertsonc/jwicket/issues/161) long reads | vSRX dev8 showed no rates. dev9 matched the independent browser-delta calculation within 0.25% over 19 intervals. SRX4100 showed rates. | Long-read continuity supported. SRX4100 generator accuracy needs reconciliation. |
| XML normalization | Operator reports 3.14× and 3.18× offline, equal output in 4,452 cases. | Supported offline. No measurement of on-box contribution. |
| Release comparison | Median vSRX reads were 0.95, 0.71 and 0.50 s shorter in A, B and C respectively on dev9. | No material load regression evident across those nodes. A same-device crossover remains open. |
| B1 | A–C added 31.04–33.83 points of mean RE busy versus 15 budgeted. All timed SRX4100 lists finished within 20 s. U5b reached zero idle. | Neither run qualifies B1 at 500 matches. The follow-up missed a mandatory stop. |

B1 specifies one operator, 500 matching sessions, a five-second delay after completion, at most 15 additional
points of sustained RE busy, each list within 20 s and no abort. It names no statistic. The operator's report
now uses **means of five-second samples**, with medians alongside, against an earlier baseline under a different
generator count. The means below use that same baseline. The [December 7 record](../2026-12-07-srx4100-re-load-b1-500/README.md)
used means of five-second and one-minute counters and an off-box emulated reader. Its 505–561 rows, 14.2 s median,
17.7 s maximum and roughly 12–13 added points were recorded under the earlier guard. Those differences prevent a
causal comparison. Two windows in one login do not exercise B2's four operators.

## Setup and collection

| Item | vSRX | SRX4100 |
| --- | --- | --- |
| Run UTC | Dec 14 03:03–09:03 and 20:20–21:47 | Dec 14 21:50 to Dec 15 02:20, then Dec 15 03:07–04:54 |
| Platform | Two containerlab appliances, shared host, 24.4R2.21 | Dedicated lab device, 25.2R1-S1.4 |
| Build | Node 1 dev9, node 2 dev8. The other node stayed idle. | dev9 only |
| Reader | On-box NETCONF in management routing instance | On-box NETCONF |
| Traffic | 455–466 sessions. 380 UDP client flows including 100 to port 9001, 50 DNS and 20 NTP flows, four iperf3 streams at 50–400 kbit/s including one reverse, HTTP every 1.5 s | 480, 400 then 370 generated UDP flows, one packet per flow every 20 s plus 30–90 background sessions |
| Device observations | [Collector](../../../tools/lab/re_load_collector.py) on both nodes. RE and SPU every 5 s, process samples about every 30 s, timed CLI every minute, management ping and RPC log | Persistent read-only CLI sampler. RE every 5 s, SPU, counts, processes, alarms and outbound management connection every 30 s, separate timed CLI every minute, management ping every second. No RPC log was configured; RPCs were counted afterwards from the device's existing `interactive-commands` log. |

Chrome on macOS used one visible tab except for D. A passive script recorded request timings, status, sizes,
metadata, visibility, long tasks and Zone pairs mutations, plus heap and DOM samples every 10 s. Console logging
started after load. Most of the broader regression sweep and frame profiling remain untested. The builds are
[dev8](https://github.com/robertsonc/jwicket/tree/v0.1.0.dev8) and
[dev9](https://github.com/robertsonc/jwicket/tree/v0.1.0.dev9). The latter includes changes beyond PR 162,
including the [daemon-wide list slot](https://github.com/robertsonc/jwicket/pull/157).

## SRX4100 results

Times use UTC, crossing midnight after B. The device clock was 33 min 55 s fast. Correcting the earlier 33 min 30 s
offset changed window medians by up to 1.5 points. A dash indicates an unavailable or inapplicable measurement.

| Window and UTC | Generated | Rows or scope | Reads | Duration median / p95 / max (s) | Completion gap median / max (s) | RE median / p95 / max (%) | Added points, mean (median) | List RPCs | Samples ≥90% | CLI max (s) |
| --- | ---: | --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: |
| Baseline 22:05–22:55 | 480 | No browser | — | — | — | 27 / 38 / 62 | — | — | 0 | 1.42 |
| Refused 23:32:36–23:34:51 | 480 | 533 total, no rows | 25 | 0.36 / — / — | 5.4 / — | 29 / 34 / 41 | +0.99 (+2) | 0 | 0 | 1.16 |
| A table 23:36:58–23:47:17 | 400 | 425–435 | 44 | 9.23 / 12.91 / 15.45 | 14.2 / 19.6 | 64 / 91 / 95 | +33.83 (+37) | 42 | 9 | 1.85 |
| B matrix 23:47:38–23:57:26 | 400 | 435–460 | 45 | 8.56 / 10.94 / 15.81 | 13.8 / 20.8 | 58 / 89 / 94 | +31.04 (+31) | 40 | 5 | 2.71 |
| C detail 00:00:20–00:10:10 | 370 | 370 in selected pair | 45 | 8.09 / 10.72 / 12.46 | 13.1 / 17.5 | 60.5 / 90 / 95 | +32.36 (+33.5) | 44 | 9 | 2.38 |
| E destination port 9001 00:10:42–00:20:33 | 370 | 100 | 78 | 2.31 / 3.79 / 4.38 | 7.3 / 9.4 | 47 / 61 / 83 | +17.00 (+20) | 80 filtered | 0 | 2.27 |
| F idle 00:40–01:20 | 370 | Paused | — | — | — | 26 / 37 / 43 | −1.10 (−1) | — | 0 | 1.48 |
| D two windows 02:06:50–02:16:50 | 370 | About 440 | — | — | — | 71.5 / 89 / 93 | +37.57 (+44.5) | 49 | 6 | 2.45 |

List RPCs are counted from the device's `interactive-commands` log, which records each NETCONF RPC
([counts](operator-report/data/srx4100_rpc_counts.txt)). Each window had one NETCONF session.

### Independent SRX4100 load calculation

For each UTC window above, include both endpoints of the [corrected series](operator-report/data/srx4100_re_busy_series.json).
Compute the arithmetic mean of the recorded busy percentages and subtract the unrounded baseline mean.
Each sample has equal weight. No values were interpolated. The largest interval inside any window was 6 s.
The series reproduces the medians, maxima and counts at or above 90%. The reported RE p95 values also
reproduce using the zero-based sorted index `floor(0.95 × (n − 1))`.

| Window | Samples | Mean busy | Change from baseline, points |
| --- | ---: | ---: | ---: |
| Baseline | 598 | 28.94% | — |
| Refused | 27 | 29.93% | +0.99 |
| A | 123 | 62.76% | +33.83 |
| B | 118 | 59.97% | +31.04 |
| C | 118 | 61.30% | +32.36 |
| E | 118 | 45.94% | +17.00 |
| F | 479 | 27.84% | −1.10 |
| D | 120 | 66.51% | +37.57 |

A–C exceed the budget by 16.04–18.83 points on these means. E exceeds it by 2.00 points. D exceeds A by
3.74 points on means and 7.5 on medians. The device log accounts for that: D made 49 list RPCs against A's 42,
and added busy × window length ÷ list RPCs gives about 460 and 499 point-seconds per read. The second window
added reads, not cost per read. The workloads and times still differ. These samples cannot reconstruct the separate one-minute counter. Across
all 3,197 samples, 36 reached 90% or more, with no two consecutive. The maximum was 97% at 00:23:34,
after E and before the automatic pause. A 50 s gap between 01:21:46 and 01:22:36 lies outside the windows.

The collector prerequisites were unavailable on the workstation, so the CLI sampler replaced it. The baseline
ended about 40 minutes before sign-in. The mean for 22:55–23:30 was 27.93% across 419 samples. The generator was
reduced twice as background sessions grew. The first C attempt accidentally applied a source filter and was
discarded. In E, 100 returned rows matched the device count. The 533-session refusal demonstrates the count guard.
The count-only window added 0.99 points on means and 2 points on medians.

After E, unfiltered polling continued until the automatic idle pause at 00:25:27. Busy returned to baseline
within about 10 s. F was unattended. The login expired and the operator signed in again for D. Moving the tabs
to separate windows interrupted browser collection. The operator interacted with both around 02:12 and 02:14.
The other active windows had no reported browser errors. D has no HTTP status, read duration or handoff data.

Process snapshots every 30 s caught J-Wicket at 0–6.5% CPU, which cannot attribute bursty load. The
follow-up differenced each process's cumulative CPU time across each window instead. Over the RE's two CPUs,
after each process's baseline share:

| 15 December window | Added mean busy | J-Wicket (cscript) | sshd | mgd | Not attributed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unfiltered, 5 s | +32.4 | 13.7 | 3.2 | 3.2 | 12.3 |
| Unfiltered, 10 s | +22.7 | 9.4 | 2.3 | 2.2 | 8.8 |
| Unfiltered, 30 s | +10.5 | 4.5 | 0.9 | 1.1 | 4.0 |
| `dport:9001`, 10 s | +9.7 | 4.8 | 1.0 | 0.9 | 3.0 |

Per-read `uspinfo` processes are missed by the differencing; snapshots put them near 3% at 5 s, an estimate.
Kernel and interrupt time was not measured. See the [process data](operator-report/data/srx4100_interval_processes.json).

Resident memory in MB was 52 at baseline, 64 in A, 79–80 in B/C, 77 in E and 88 in D. System memory stayed
at 24–27%. Browser heap rose from 14.1 to 69.1 MB while instrumentation retained records. There were no
recorded long tasks in the measured windows. The heap series cannot establish a leak.

## vSRX results

All windows occurred on December 14 UTC. Duration and completion gaps include delivered responses.
A short wait for a joined result does not measure device acquisition time.

| Window and UTC | Reads | Duration median / p95 / max (s) | Gap median (s) | RE median / p95 / max (%) | J-Wicket CPU median (%) | RES median (MB) | mgd (%) | CLI median / max (s) |
| --- | ---: | --- | ---: | --- | --- | ---: | ---: | --- |
| Baseline 03:05–03:15 | — | — | — | 9 / 10 / 10 | 0 | 31 | 0.1 | 0.49 / 0.71 |
| A table 05:27–05:37 | 22 | 22.95 / 23.71 / 23.90 | 28.0 | 57 / 59 / 60 | 37.7 | 93 | 1.3 | 0.49 / 3.42 |
| B matrix 05:38–05:48 | 21 | 23.16 / 23.93 / 24.21 | 28.2 | 57 / 60 / 61 | 40.4 | 73 | 1.4 | 0.63 / 1.58 |
| C detail 05:49–05:59 | 21 | 23.12 / 24.10 / 24.19 | 28.1 | 57 / 60 / 60 | 41.2 | 75 | 1.5 | 0.55 / 3.22 |
| E destination port 9001 06:00–06:10 | 53 | 6.32 / 7.17 / 7.30 | 11.3 | 50 / 53 / 54 | 29.9 | 93 | 1.2 | 0.61 / 3.39 |
| F idle 06:10–06:20, last 5 min | — | — | — | 10 / — / — | 0 | 76 | 0 | 0.51 / 0.72 |
| Idle 07:00–08:00 | — | — | — | 9 / 10 / 11 | 0 | 68 | 0.1 | 0.50 / 0.71 |
| D window 1 20:21:42–20:31:45 | 21 | 3.37 / 23.73 / 23.79 | 28.5 | 56 / 59 / 60 | ~34 + 9 | 80 | — | No failures |
| D window 2, same device | 21 | 23.08 / 23.67 / 23.88 | 28.5 | Same | — | — | — | — |
| A8 table 21:15:38–21:25:42 | 21 | 23.90 / 24.98 / 25.18 | 29.0 | 55 / 58 / — | 19 + 5 | 65 | — | — |
| B8 matrix 21:25:42–21:35:50 | 20 | 23.87 / 24.50 / 24.50 | 28.9 | 57 / 60 / — | 32 + 9 | 124 | — | — |
| C8 detail 21:36:49–21:47:00 | 22 | 23.62 / 24.56 / 24.68 | 28.6 | 57 / 60 / — | 32 + 9 | 73 | — | — |

The [morning RE series](operator-report/data/re_busy_series.json) has 4,320 samples on each node.
Using the exact windows in [the chart script](operator-report/data/charts.py), the active node averaged
56.75%, 56.76%, 56.07% and 50.44% in A, B, C and E against 9.33% at baseline: +47.42, +47.43, +46.74
and +41.11 points. (A is 56.78% if its end sample is left out; the operator's report includes both endpoints
everywhere.) The control means were 9.37–9.62%. The [117 archived timings](operator-report/data/browser_reads.txt) reproduce the four read
counts and maxima. The median of the rounded A durations is 22.955 s. Differencing consecutive sums
of start offset and duration gives median gaps of 28.01, 28.18, 28.14 and 11.345 s.

The [evening RE series](operator-report/data/re_busy_series_evening.json) covers D and the dev8 windows,
compared with each node's own 19:00–20:00 no-browser hour (direct1 9.26%, direct2 9.40%). D averaged
55.35% (+46.09) with the control node at 9.36%. On dev8, A8, B8 and C8 averaged 52.84%, 56.92% and 56.98%
(+43.44, +47.52, +47.58). A8's window began as polling started and includes the counter's two-minute climb
from 22%; without its first minute it averages 54.36%. B8 and C8 match dev9's B and C within a point.

Separate thread readings are shown with a plus sign. The control node stayed at 9–10% busy during the comparisons.
The active node recovered over about 2–3 minutes. J-Wicket process CPU tracked much of the added load while mgd was
near 1–1.5%. System memory stayed at 65–68%. Peak resident memory reached 130 MB in A, then settled at 68–76 MB
versus 31 MB before sign-in. Repeated signed-in idle cycles are needed to separate retained allocations from growth.

Earlier A attempts went hidden and paused. Only the visible fifth attempt counts. B included a 403 from the
observer's probe and an idle pause at 05:48:24. C8 was restarted after clearing an accidental filter. B and C
heap growth was confounded by observer buffering. After trimming at 05:59:40 the operator reported 37.2–37.8 MB
through 13:47 UTC, an extended browser check beyond the morning device run. One 107 ms long task occurred in B.
D recorded one 51 ms task in window 1 and four up to 57 ms in window 2.

## Request accounting and timing

- A and D each logged 22 summary and 22 list calls. In D, 21 paired completions shared a read timestamp.
  Windows 1 and 2 had 15 and 6 joined responses, respectively, and 32 and 12 HTTP 429 responses.
  That is 44 / (42 + 44) = **51.2%** of attempts refused, with a two-second Retry-After. The extra RPC pair
  relative to 21 completed observations needs a window-boundary check. The log alone cannot assign it.
- E's log was described as 108 filtered calls and 18 summaries for 53 reads. The [read path](../../../src/jwicket/live.py)
  uses the same RPC name for a filtered count and a filtered list, with a separate unfiltered gauge cached for
  30 s. The dev9 fixture at an 11.3 s cadence produced 53 counts, 53 lists and 18 gauges. At 54 reads it produced
  54 + 54 + 18. Classify the actual calls by summary flag and filters and reconcile the two extra calls before
  alleging duplicate lists. The SRX4100 log does classify them: its E had 80 filtered summaries, 80 filtered
  lists and 17 unfiltered summaries against 78 timed browser reads, so one list per filtered summary. Its own
  two-call difference is not reconciled. Unfiltered and filtered payloads were about 650 KB and 142.5 KB.
- The post-completion delay yielded 2.1 and 5.3 fresh reads/min on vSRX A and E and 4.2 and 8.2 on SRX4100 A
  and E. Dividing added mean busy × window length by logged list RPCs gives about 1,300 and 465 point-seconds
  per read on vSRX A and E (E's 54 lists inferred from 108 calls) and about 499 and 126 on SRX4100 A and E:
  E/A ratios of 36% and 25%. On 15 December an unfiltered SRX4100 read cost 425–459 at 5, 10 and 30 s and a
  filtered read 121. Two-point fits suggest about 13 point-seconds fixed plus 1.1 per row on the SRX4100. Those
  fits are rough; the process CPU seconds are in the table above.
- Reaching +15 from A at unchanged cadence would require about **55.7%** less added busy on means or **59.5%** on medians.
  Changing the default interval alone would leave the five-second B1 test outstanding. The follow-up measured
  +10.5 at a 30 s wait at about 400 rows.

### Independent fixture checks

Tests used tagged dev9 source and synthetic inputs. Local loopback HTTP clients followed the Sessions delay,
including the larger of five seconds and Retry-After after a 429. The second client started about 20 ms later
in the same web session with identical query and limit. The table counts list starts in the first 28 seconds,
including reads that finished later. Timer scheduling can alter outcomes near a boundary.

| Artificial list delay | One client, start offsets (s) | Two clients, start offsets (s) |
| --- | --- | --- |
| 23 s | 0.006 | 0.014 |
| 9.23 s | 0.025, 14.268 | 0.014, 10.034, 24.254 |

With 23 s reads, the second client timed out twice, then joined at about 20 s. With 9.23 s reads its first retry
arrived around 10 s, after the original had finished and outside the 1.5 s start-based reuse window. This can
increase device reads despite the single list slot. It is a **hypothesis** for SRX4100 D. See
[server handoff](../../../src/jwicket/api.py) and [browser scheduling](../../../src/jwicket/static/js/views/sessions.js).

A separate 23 s experiment sent one immediate duplicate and another at +20 s. All four revisions returned a
busy 429 after five seconds for the early request. The late request returned 429 on dev8 and 728ad4f (PR 162's
parent), then 200 with matching data and original timestamp on 1364909 and dev9. Only the waiter received both
joined and reused flags. Each experiment used one count and one list. The operator's offline replay separately
reported 9/9 handoff checks and avoided 429s in 12/32 trials across three of eight timing cases.

## Rates, visibility and navigation

**vSRX.** Independent deltas for 19 intervals used browser receipt times. Maximum forward/reply errors were
0.042% / 0.051% for packets and 0% / 0.241% for bits. Receipt and whole-second device intervals differed by up
to 2.6%. Forward traffic was 48–66 pps and 0.20–0.25 Mbit/s, reply 41–47 pps and 0.39–0.45 Mbit/s. Partial
coverage included 382/383 sessions. Dev8 C8 remained at 390/390 awaiting another sample. No false zeros or
stale rates were reported during active observation. Rates across interruption were withheld.

**SRX4100.** The [operator's timestamped observations](operator-report/README.md#8-zone-pairs-accuracy-and-continuity)
span a generator change. At 23:57:49 the pair had 400 sessions and showed 20.77 pps against a nominal
400 / 20 = 20.0 pps (+3.85%). At 00:00:20 C had 370 and showed 20.58 pps against **370 / 20 = 18.5 pps**
(+11.24%). A 13 s interval covers part of a 20 s send cycle. Compare actual transmitted packets and aligned
counter deltas over multiple cycles at a stable flow count before deciding accuracy. Reply traffic was zero
as expected. The first visible rate may have inherited a prior observation. A cold fixture began with all
370 rows pending.

| View | Time blank | Longest reported blank |
| --- | ---: | ---: |
| vSRX dev9 B and C | 63–65% | — |
| vSRX dev8 B8 / C8 | 64.6% / 63.4% | — |
| SRX4100 B | 33.1% | 15.5 s |
| SRX4100 C | 25.1% | 13.5 s |

[Spec 009 §6.3](../../specs/009-zone-pairs.md#63-directional-measurement) expires displayed traffic at twice the delay.
With dev9's five-second default, any completion gap over 10 s can blank the view. A timely request may retain compact
counters for under 30 s from request start. Track static availability, live rate coverage and observation age
separately. Keeping a dated static view visible would improve continuity without changing data freshness.

**Detail loss.** Only 19.5% of nonblank C samples on the SRX4100 retained the selected pair, host,
Unidentified application and page 2, about 85 seconds. Both vSRX builds retained the selection. A synthetic
370-row [widget](../../../src/jwicket/static/js/widgets/zonepairs.js) with a 13.1 s gap preserved it through
45 normal refreshes including display expiry. A temporary same-scope inventory error cleared the pair and
filters. A refused list followed by success also reverted to the matrix. Neither trigger is confirmed on
hardware. Capture inventory state, session panel status and selection transitions together.

## Remaining observations

| Draft finding | Interpretation and next check |
| --- | --- |
| 2. Counter reset and churn | Six synthetic resets reportedly understated rates by 82–97%. [Continuity checks](../../../src/jwicket/static/js/zonepairs.js) already compare identity, tuple, policy, role, age and start time or estimated start. Fixture checks rejected changed identity, lower age and lower counters. A reset followed by recovery above the prior value can be indistinguishable from normal growth without a separate discontinuity signal. |
| 3. Cache hits | The operator's synthetic replay reported 42% unavailable rates against 0.5% previously, with older results up to 33% wrong. Ordinary reused responses cannot create fresh observations. Joined deliveries can contribute once. A 23 s acquisition outlasts the ordinary reuse window. |
| 4. Late poll | An extra render before an age tick is inferred from replay. Recheck with throttled timers. |
| 5. Inventory compatibility | vSRX rejected the tenants element. The fallback worked. |
| 7. TLS | The report counted 223 certificate errors and 214 requests. [HTTP/1.0 closes each connection](../../../src/jwicket/web/server.py) by design. Failed handshakes cannot be paired to successful requests by these totals. |
| 9 and 16. Labels | Singular host count is incorrect. A simulated idle Sessions page reproduced 3,420 s elapsed with **zero** network sends. The [API](../../../src/jwicket/static/js/api.js) waits for activity after the view starts its timer. |
| 10 and 11. Diagnostics and pressure | dev9 has no stage timing and does not apply the pressure level to reads. [PR 164](https://github.com/robertsonc/jwicket/pull/164) adds timing and observation identity for further testing. |
| Offline parser | The operator used Python 3.9.6 and lxml 4.9.3 on an M2 Max, plus stdlib checks on 3.12 and 3.13. Faster normalization of already parsed XML cannot establish how much CPU the transport or XML decoding consumed. |

## Safety and follow-up

**Initial runs.** The operator reported no monitored abort on vSRX or during the initial SRX4100 run
ending at 02:20 UTC. vSRX SPU stayed at 0–1%, the worst timed CLI was 3.42 s and management
ping had no loss. The through-device canary began about 06:11, after the morning polling windows, and later
recorded 54,389 replies per pair without loss. On the SRX4100, busy ≥90% appeared only as isolated samples.
The worst timed CLI was 2.71 s. Management ping received 16,154/16,154 replies, maximum 33.2 ms. The outbound
management connection remained established at checks and only the two prior license alarms were reported.
The operator reported removing the temporary policy and two address entries with confirmed commits and an
empty comparison to the pre-run configuration.

**Follow-up correction, 15 December.** The [interval series](operator-report/data/srx4100_interval_re_busy_series.json)
contains one zero-idle sample in 1,270 observations. At 04:43:39 UTC, RE busy reached 100% between
samples of 56% and 55%. [Load plan §5](../../test-plans/srx4100-re-load.md#5-abort-criteria-any-one-stops-the-phase-generator-and-pulls-off-at-once)
requires stopping the generator and pulls on **any** zero-idle sample, independently of the 60 s rule
for sustained busy. The [browser trace](operator-report/data/srx4100_interval_browser_reads.txt) records
21 further request starts from 04:43:41 through 04:47:48. The operator reported stopping the generator
at 04:53. The archive does not establish why polling continued. The U5b and POST figures include
activity after the required stop. No portion of the follow-up qualifies B1.

The operator reported the same teardown, management ping 6,332/6,332, a worst timed CLI of 3.47 s and
no alarms afterwards. Management ping cannot establish forwarding-path safety.

1. Instrument original reads and deliveries separately and record the guard's refusal reason. The device log
   now gives RPC counts, and the follow-up measured process CPU seconds. Repeat D with both windows recorded
   and count distinct observations per authorized query.
2. Follow the [load plan](../../test-plans/srx4100-re-load.md) with matched baselines, a path canary from the
   start, aligned clocks and the actual cap. Include five-second and one-minute means, medians, maxima, refusals
   and every list duration. The follow-up compared 5, 10 and 30 s on dev9, which offered no 15 s setting.
   Keep the five-second B1 condition separate from Auto pacing. Explain the 17 count-only responses in
   155 unfiltered follow-up requests with about 400 rows listable.
3. Apply pressure backoff and evaluate selective acquisition. Preserve authorization boundaries between logins.
   Verify static display expiry, selection recovery, idle behavior and counters across interruption.
4. If attributing a change to Phase 1, alternate builds on the same device and workload. For strict PR attribution
   compare the merge with its parent. Record generator counts over the same intervals as device and browser samples.

No release, cap, polling default, acceptance criterion or historical evidence was changed by this record.

The subsequent [pacing change](https://github.com/robertsonc/jwicket/pull/176) and
[dev10 implementation](https://github.com/robertsonc/jwicket/pull/174) have fixture coverage.
The dev9 observations here cannot qualify those changes on hardware.
