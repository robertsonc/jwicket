# How should J-Wicket collect live sessions?

**Phase 2B · SRX4100 · Junos 25.2R1-S1.4 · research only**

Keep the guarded brief list as the source of active sessions and both directions of traffic.
First measure **explicit device-side filters** on realistic operator queries. For a user who
wants to watch just one session, investigate the single-ID RPC in an isolated lab. None of the
documented alternatives reviewed here establishes a complete five-second per-session feed on
this target. No new RPC, event subscriber, collector, device configuration or cadence ships
from this investigation.

## What the SRX4100 measurements already separate

The December 7 [first run][raw] and [repeat][repeat] contain separate clocks for the summary
and list. In the larger unfiltered windows, the **list call accounted for 97.7% and 97.4%**
of read time by median per-read share. In the same two runs, a destination-port filter returning
100 rows brought median total times down to about 2.2 s. One filtered read still took 15.46 s.
A small result does not guarantee a fast read.

| Run | Step | Returned rows | OK / attempted | Summary median (s) | List median (s) | Total median (s) | Total p95 (s) | Max (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | Low count | 18–70 | 38/38 | 0.3175 | 2.4315 | 2.7190 | 3.946 | 7.973 |
| Repeat | Low count | 19–80 | 38/38 | 0.3205 | 2.4600 | 2.7965 | 4.159 | 4.800 |
| First | Unfiltered | 505–561 | 16/16 | 0.3135 | 13.8915 | 14.2125 | 17.667 | 17.667 |
| Repeat | Unfiltered | 503–541 | 17/17 | 0.3410 | 13.6900 | 14.0490 | 17.876 | 17.876 |
| First | Filtered | 100 | 37/37 | 0.3030 | 1.8150 | 2.2010 | 12.696 | 15.460 |
| Repeat | Filtered | 100 | 40/41 | 0.3055 | 1.6820 | 2.1755 | 3.815 | 4.113 |

**Verified from historical records.** In each file, select `kind=read` and group by `step`
(`0:one`, `480:one`, `480:filtered`). Include all attempts in the denominator. For `status=ok`,
use the independent medians of `summary_s`, `list_s` and `seconds`, and the median of
`list_s / seconds`. Use the nearest rank for p95, which selects the maximum for 16 or 17 samples.
The filtered step used `dport:9001` on a rig with 480 generated sessions, not 480 matches.
The repeat had one filtered error. Separate windows, different scopes and a changing background
prevent a matched speedup claim.

[Emulated.read][driver] timed PyEZ including transport and XML handling. Its summary time
includes summary parsing. Total time includes any gauge refresh and counting the returned
elements. It excluded J-Wicket session normalization, HTTP and browser work. These [older
experiments][b1] used a 1,000-match cap. Today's 500-match guard would reject the large
unfiltered cases. They cannot qualify the new build or isolate SPU, mgd or wire time.

## Compare idle and active load offline

Run [session_cost.py](../../tools/lab/session_cost.py) from the repository root on a phase-2 JSONL
recording, or on an archived busy series with the windows named. It reads an existing file and prints aggregates. It never contacts
a device, changes polling or decides B1. Use the same generated load for all compared steps.

```sh
raw=docs/evidence/2026-12-07-srx4100-re-load-b1-500/raw
python3 tools/lab/session_cost.py "$raw/samples.jsonl" --flows 480
python3 tools/lab/session_cost.py "$raw/repeat/samples.jsonl" --flows 480
```

The comparison uses the no-read tail after the final sign-out at that generator size, up to
the next size or generator stop. It subtracts the idle **mean busy** from each sign-in
window's mean busy separately for the five-second and one-minute RE figures. Medians are
reported separately. The one-minute series can carry load from the preceding step. `over_idle_before`
uses the no-read window between the confirmed session count and the first sign-in instead, which
is one minute in the existing recordings. Inspect sample
coverage, maximum sampling gap, recovery and background load before interpreting differences.

| Verified December 7 recording | Matching range | Added points, five-second mean | Added points, one-minute mean | Distinct lists | Median completion gap (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| First full | 528–652 | 12.48 | 10.63 | 16 | 18.90 |
| First filtered | 100 | 6.16 | 5.79 | 37 | 7.18 |
| Repeat full | 521–636 | 11.01 | 9.60 | 17 | 19.02 |
| Repeat filtered | 100 | 5.60 | 5.55 | 40 | 7.15 |

The historical reader ran off the box. The filtered workload returned a smaller subset.
These differences support testing explicit filters on the actual daemon. They do not predict
a CPU reduction on the SRX4100 at a given match count.

For #169, use a single-operator recording with one query per step. The [driver]'s `--steps` run
and label them: `480:one`, `480:filtered`, `480:two` (two windows of one sign-in) and
`480:summary` (`rows=none`) at 480 generated flows. HTTP polling follows
the server's suggestion. After #176, a session list suggests three times its read duration,
rounded up to whole seconds, with a 15 s floor. A suffix such as `480:filtered:30` is a floor the
driver adds, as the browser's 30 s and 60 s choices do. It never shortens the server's
suggestion, so the driver refuses 5, 10 and 15 s for lists: those waits would not happen. The
analyzer still reads such labels. Summary, two-window and floor inputs have synthetic test coverage only.

| Field | What it measures |
| --- | --- |
| `nominal_delay_s` | Explicit setting from the step label. Unsuffixed HTTP steps return `null`, even if all suggestions agree. The unsuffixed NETCONF emulator has a fixed 5 s default unless a recorded delay contradicts it. |
| `suggested_interval_s` | Server suggestions on individual deliveries, including count-only replies when supplied. |
| `requested_delay_s` | Driver waits from `delay_s` after applying the floor and any retry rules. A step ending can shorten the final wait. Older recordings omit this field. |
| `estimated_delay_s` | Estimated time from a completion to the next start. Subtract the later request's duration from the difference between adjacent UTC completion stamps. Include errors and refusals in order. Missing durations and negative results yield no estimate for that pair. |

The last three fields give the valid count, minimum, median (`p50`) and maximum in seconds.
When the count is zero, the three statistics are `null`. For example, two reads completed
33.3 s apart with an 8.3 s second read imply a wait of about 25 s. Logging overhead, clock
adjustments and time rounding affect that estimate. Compare coverage against all requests
for suggestions and requested waits, and against adjacent pairs for estimates.

`over_idle_after` and `over_idle_before` give, for five-second busy:

| Field | What it measures |
| --- | --- |
| `added_points` | Mean busy in the step minus mean busy in that idle window. |
| `margin_points` | Two standard errors of that difference, from one-minute batch means. `null` when either window is under five minutes. It covers sampling noise only. Compare the two idle windows to see how far the background moved. |
| `point_seconds_per_observation` | Added points times the step's length, divided by distinct lists, or by summaries that reached the device. |
| `in_flight_share`, `points_in_flight` | Share of the step spent waiting for reads, and added points divided by it. |

For each window, successful delivery times include joins and cache hits. Compare attempts,
429s, refusals and timed successes. The median gap uses the first logged completion of each
distinct successful list, including any intervening failures. Emulation lists are individual
reads. For HTTP, an original and its joined copy share a sample ID. An ordinary cache hit adds
no observation. Summary-only successes count as deliveries with no list. Without valid IDs
the HTTP list count and gap are unknown. Missing CPU values yield null deltas if either side
has no valid samples. The tool rejects aborted, overlapping and direct-pull windows. Any
recorded zero short-window `cpu-idle` sample, or 60 s at or below 10, rejects the entire run under
[the load plan][plan] section 5, even if the recorder missed the abort marker. For an archived
series the same check is reported as `stop_rule`. Verify all other stop conditions
separately. Keep raw traces in the lab and review aggregates before sharing.

## What one observation costs in the archived data

Recomputed on 22 December 2026 from the dated records. No device was used. Points are means of
five-second samples over idle at the same generated load, with the tool's margin. These are lab
observations on one SRX4100 and qualify nothing.

| Recording | Observation | Rows (median) | Wait after a read | Added points | Point-seconds each | Time reading |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| [15 Dec][interval], dev9 on the box, 370 flows | Full list (U10) | 396 | 10 s | 22.7 ± 1.7 | 425 | 43% |
| Same run, 16 minutes later | `dport:9001` (F10) | 100 | 10 s | 9.7 ± 1.4 | 121 | 19% |
| [14–15 Dec][interval], dev9 on the box, 370 flows | Full list (C, pair detail) | about 370 | 5 s | 33.5 ± 1.3 | 449 | — |
| Same run, next window | `dport:9001` (E) | 100 | 5 s | 18.1 ± 1.3 | 134 | — |
| 14 Dec, 533 sessions, refused by the guard | Count only | none | about 5 s | 1.0 or 2.0 | 5 or 10 | 7% |
| [21 Dec][endurance], dev10 on the box, 100 flows, entry | Full list, Auto | 187 | Auto | 13.8 ± 2.8 | 300 | 26% |
| Same day, 60, 90 and 120 minutes | Full list, Auto | 187 to 189 | Auto | 12.1 to 13.5 | 281 to 318 | 24% |
| [7 Dec][b1], NETCONF reader off the box, two runs | Full list, no generator | about 32 | 5 s | 15.6, 15.0 | 123, 118 | 38% |
| Same runs, 480 flows | Full list | 517, 511 | 5 s | 12.5, 11.0 | 234, 202 | 74% |
| Same runs, 480 flows | `dport:9001` | 100 | 5 s | 6.2, 5.6 | 50, 42 | 40% |

What this supports:

- **A filter that returned 100 of about 400 rows cost 28 to 30% of a full list,** at the same load
  and wait, in two pairs of windows on two runs. Both used dev9.
- **Row count alone does not explain it.** Off the box, a full list of about 32 rows cost more than
  twice a filtered list of 100 in both runs. The unfiltered read appears to have a cost that does not
  depend on the rows returned (**inferred**; its cause is unknown).
- **While any list was being read on the box, busy rose by 48 to 56 points,** at 100, 187 and about
  400 rows and on both builds. Added busy therefore follows the share of time spent reading.
- **Auto held that share near a quarter,** and the dev10 runs added 12 to 14 points at about 187
  rows. That is close to the 13.5 estimated in Spec 004 section 5.5. It was not measured at 400
  or 500 rows. The long phases had no idle window at the same load: their range covers idle with the
  generator off and the entry control. Two shorter pairs on 20 December agreed (13.0 and 13.2). The
  first of them stopped at 91% busy.
- **Reading on the box cost about twice as much per full list as the off-box reader** at a similar
  size. J-Wicket's own process was 41 to 49% of the added busy on 15 December. The days and loads differ.

What it cannot support:

- A figure for summary-only monitoring. The one window lasted 135 s, too short for a margin, and its
  two baselines alone disagree by a factor of two. A count is much cheaper than a list, and that is all.
- A filter's saving when it returns most of the table. Nobody has measured one.
- Anything that qualifies. The 15 December run continued past a zero-idle stop, and its own closing
  idle window came after that stop.

```sh
data=docs/evidence/2026-12-15-session-polling/operator-report/data
python3 tools/lab/session_cost.py $data/srx4100_interval_re_busy_series.json \
  --window 2026-12-15T04:26:56/2026-12-15T04:36:56 --lists 48 --in-flight-s 113.7 \
  --baseline 2026-12-15T03:09:00/2026-12-15T03:19:00
python3 tools/lab/session_cost.py docs/evidence/2026-12-21-srx4100-dev10/measurements.txt \
  --run entry:auto --baseline-run entry:control
```

### What B1's five seconds asks for

On 2026-12-24 (governance D33), the owner restated B1 in [Governance][q02] from the retired five-second
delay to dev10's paced Auto interval (`3×` the read length, at least `15 s`). The arithmetic below is
kept as historical context for why the five-second condition could not be met at 400–500 rows.

The issue's arithmetic, +37 to +15 being 59.5% less, is right for those medians. On means the same
window is +33.8, so 55.7% less. Neither is the cut a read needs. The wait starts when a read ends, so
a shorter read also comes round sooner. With busy up 53 points while reading and a five-second wait,
15 added points allow 5 × 15 ÷ (53 − 15), about 2 s per read. The 400-row reads took a median 8.3 s,
so each would need to be about 77% shorter (**arithmetic from the figures above, not a prediction**).
The filtered 100-row reads took 2.2 to 2.3 s. The 7 December pass at five seconds used the off-box reader, so
it left out J-Wicket's own process.

## Acquisition options

The statements about syntax and field shapes below are verified against the linked documentation
or schema. Performance and applicability on the exact maintenance build remain unknown until
measured. The proposed uses are engineering judgments.

| Candidate | Evidence | Decision and limitation |
| --- | --- | --- |
| Filter before listing | [25.2R1 RPC schema][list] and [CLI reference][cli]. Brief is already the default. The level options shown have no counters-only form. [J-Wicket's planner][planner] can push supported predicates such as destination port. | **First experiment.** Verify the device chips and matching count. Keep the whole query visible. A browser filter or lower display limit leaves the original device read intact. A zone, NAT or application selector needs demonstrated semantic equivalence before broader pushdown. |
| One selected flow | [get-flow-session-by-identifier][single] accepts one mandatory identifier. This is a separate RPC, outside the current [allowlist][allow]. | **Prototype only for pinned detail.** Compare one lookup with a narrow list. Verify both directions, node, identity, start time, NAT, counter resets, expiry and ID reuse. Never fan out one request per row. A specific flow cannot discover new sessions. |
| Bounded pages | [count and start-identifier][page] exist in the 25.2R1 XML model. No snapshot guarantee or change cursor follows from those names. | **Hold under OD-01.** Test inclusion of the boundary ID, order, gaps, duplicates, node and SPU scope, churn, total RPCs and RE cost. A page can hide flows that would look falsely ended. Keep the count guard and full-list semantics until Q-REL-01 and Q-LOAD-02 settle this. |
| PyEZ XML selection | [PyEZ documents filtered SAX parsing][sax]. The current adapter returns an XML tree to the session normalizer. | **Offline experiment.** Check installed PyEZ support. Compare CPU, peak memory and deep output equality on the same replies, including cluster counts and both wings. Client-side filtering alone gives no evidence of lower device work. |
| RT_FLOW events | [Policy logging][policy] can record starts and closes. [Close records][close] can give final counts. [Policy session updates][update] use whole minutes with zero disabling them. | **Supplement snapshots.** Already available events could recover short flows between reads. Loss, rotation, policy selection and delivery delay make silence ambiguous. Do not infer live rates or a complete open-session set from the log. |
| AppTrack | [Volume updates][app] for long-lived sessions carry counters on a [minute-based interval][appint]. | **Historical context.** First qualify the decoder against actual records. Minute-scale updates cannot establish five-second counter changes. |
| JTI, gNMI or JET | The [25.2R1 SPU model][jti] groups statistics by SPU and logical system. [Feature Explorer][sensor] lists the corresponding sensor for SRX5400, 5600 and 5800. [JET][jet] documents commands and notifications. | **No verified SRX4100 per-flow stream in these sources.** Require the exact supported sensor, row identity, both directional counters, initial snapshot and resync semantics. Changing the transport of an operational command does not establish cheaper collection. |
| J-Flow / IPFIX | [SRX4100 IPv4/IPv6 IPFIX templates][export] are documented. The [services active timeout][timeout] spans 10–600 seconds in this [25.2R1 template][template]. [NAT event templates][nat] are listed from 25.4R1 for this platform. | **External comparison only.** Even a 10 s active timeout cannot promise a five-second continuous view. Validate sampling, reverse-flow correlation, lost exports and NAT fields. An external collector would change deployment and data handling. |

The [SRX4100 fixture notes][fixture] and [later populated CLOSE report][populated] show why
log availability needs a per-source check. Use only sources already available to the signed-in
operator. The file viewer can return a short tail from a whole-file RPC. It cannot be assumed
cheaper than a narrow session read. Any proposal for an additional RPC family, off-box collector
or write would need its own design and review.

## Smallest useful comparison

1. **Prove the display on fixtures.** In Sessions, expand **Polling diagnostics** and compare
   Latest, p50 and p95. Check Table, Zone pairs and detail. Switching the statistic must not send
   another request. Compare the count at the same query before and after a normal cache hit or a
   joined delivery. The [timing contract][spec] separates original work from delivery.
2. **Choose the lab path.** Under the [load plan][plan], keep management responsiveness separate
   from path health. Two existing hosts on an allowed path through the SRX can run the low-rate
   ping and small TCP canary. Establish their loss and latency baseline before polling. Keep
   canary traffic and telemetry cadence constant across windows. Stop on any section 5 condition.
   With no suitable pair, use a disposable vSRX for UI and collector checks and leave physical
   SRX4100 performance open.
3. **Compare like with like.** On an approved lab build, use one visible tab, one operator,
   one scope and the same interval setting. Record the actual waits for each query because
   the Auto, 30 s and 60 s choices can all yield longer waits after slower reads. Start
   with a matched idle baseline. Choose a stable
   subset with an existing device selector. Alternate full and narrow windows within the guard,
   comparing the overlapping rows with that same subset selected in the browser. Record query
   scope, matched and returned counts, number of successes and failures, and background load.
   Repeat each condition with at least 20 fresh reads where feasible. Keep forced load and
   alternative RPC trials out of this browser comparison.
4. **Measure observation quality.** Record p50, p95 and max of total read, slot wait, list RPC,
   normalization and receipt gaps. Compare RE busy over idle, response bytes, service refusals,
   RPCs and log growth per minute. Report missing samples and time without usable rates separately
   from measured zero. Count unique original reads within the same authorized query using the
   sample ID. A tab may consume a joined delivery once. A cache hit adds no new sample. Separate
   device clocks from monotonic client receipt times. Use a browser profile trace for layout and
   paint. The diagnostics panel measures synchronous updates only.
5. **Decide from the split.** If list time dominates, prioritize proven device selectors or
   test one pinned flow. If queue time dominates, examine concurrent operator demand. If browser
   work dominates, profile row and matrix updates before changing acquisition. A completed-read
   gap includes both the wait and the next read. Check the [earlier vSRX log budget results][logcost]
   before changing the cadence.

Under owner decision D33 (2026-12-24), B1 is restated as a one-operator test at 500 matches using
dev10's paced Auto interval (`3×` the read length, at least `15 s`), at most 15 additional percentage
points of sustained RE busy, every list within 20 seconds, and no abort. A label alone cannot verify
a wait; the [paced tests][plan] in section 9 measure that cadence, and the 500-session SRX4100
hardware rerun remains open. Historical five-second arithmetic is kept [above](#what-b1s-five-seconds-asks-for).

[raw]: ../evidence/2026-12-07-srx4100-re-load-b1-500/raw/samples.jsonl
[repeat]: ../evidence/2026-12-07-srx4100-re-load-b1-500/raw/repeat/samples.jsonl
[interval]: ../evidence/2026-12-15-session-polling/README.md
[endurance]: ../evidence/2026-12-21-srx4100-dev10/README.md
[q02]: ../governance.md#q-load-02-session-list-pull-cost
[b1]: ../evidence/2026-12-07-srx4100-re-load-b1-500/README.md
[driver]: ../../tools/lab/re_load_phase2.py
[planner]: ../../src/jwicket/static/js/query.js
[allow]: ../../src/jwicket/junos/session.py
[fixture]: ../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md
[populated]: ../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-sec-log-report-detail-session-close-populated.xml
[spec]: ../specs/004-live-sessions-and-logs.md#59-polling-diagnostics-ac-004-43-and-ac-004-44
[plan]: srx4100-re-load.md
[logcost]: ../evidence/2026-12-08-vsrx-dev6-browser-polling/README.md
[list]: https://github.com/Juniper/yang/blob/7a619c35c7d59d87fc224d96bd215aaa4e02ed25/25.2/25.2R1/native/conf-and-rpcs/junos-es/rpc/models/junos-es-rpc-security@2025-01-01.yang#L35920-L35977
[cli]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/command/show-security-flow-session.html
[single]: https://github.com/Juniper/yang/blob/7a619c35c7d59d87fc224d96bd215aaa4e02ed25/25.2/25.2R1/native/conf-and-rpcs/junos-es/rpc/models/junos-es-rpc-security@2025-01-01.yang#L36740-L36790
[page]: https://github.com/Juniper/yang/blob/7a619c35c7d59d87fc224d96bd215aaa4e02ed25/25.2/25.2R1/native/conf-and-rpcs/junos-es/rpc/models/junos-es-rpc-security@2025-01-01.yang#L36166-L36187
[sax]: https://www.juniper.net/documentation/us/en/software/junos-pyez/junos-pyez-developer/topics/task/junos-pyez-xml-parser-specifying.html
[policy]: https://www.juniper.net/documentation/us/en/software/junos/network-mgmt/topics/topic-map/monitoring-security-policies.html
[close]: https://apps.juniper.net/feature-explorer/feature/4716
[update]: https://github.com/Juniper/yang/blob/7a619c35c7d59d87fc224d96bd215aaa4e02ed25/25.2/25.2R1/native/conf-and-rpcs/junos-es/conf/models/junos-es-conf-security@2025-01-01.yang#L21432-L21454
[app]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/application-identification/topics/topic-map/security-application-tracking.html
[appint]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/statement/security-edit-session-update-interval.html
[jti]: https://github.com/Juniper/yang/blob/7a619c35c7d59d87fc224d96bd215aaa4e02ed25/25.2/25.2R1/native/jti/models/junos-spu-flow.yang#L25-L195
[sensor]: https://apps.juniper.net/feature-explorer/feature/8400
[jet]: https://www.juniper.net/documentation/us/en/software/junos/jet-api/topics/concept/jet-apis.html
[export]: https://apps.juniper.net/feature-explorer/feature/4715
[timeout]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/statement/flow-active-timeout-edit-forwarding-options.html
[template]: https://github.com/Juniper/yang/blob/7a619c35c7d59d87fc224d96bd215aaa4e02ed25/25.2/25.2R1/native/conf-and-rpcs/junos-es/conf/models/junos-es-conf-services@2025-01-01.yang#L15508-L15538
[nat]: https://apps.juniper.net/feature-explorer/feature/5935
