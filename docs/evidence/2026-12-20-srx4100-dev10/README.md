# J-Wicket dev10 evidence: SRX4100 load and CPU diagnostics

**Exploratory evidence · December 17–20, 2026 UTC · Lab-only prerelease · Not certified**

The shorter December 20 capture completed without a safety stop. At the same 100 generated flows, turning on Sessions polling raised five-second routing-engine (RE) CPU from **26% median and 43% p95** to **31% median and 80% p95**. The polling-on peak was **85%**. An earlier 100-flow run hit **91%** and stopped. The new capture narrows the performance bottleneck but does not clear the 60–240-minute endurance sequence or formal load and alpha gates.

## Build, device and method

- Test operator: The owner's Dot, on owner-authorized lab hardware. Primary capture began December 20 at 17:39:06 UTC; collection ended by 17:46:21 UTC.
- Standalone Juniper SRX4100; Junos **25.2R1-S1.4**; routing-engine environment memory and Veriexec: **3,270,995,968 bytes visible to the routing-engine OS; `security.mac.veriexec.state: loaded active enforce` (read after rollback)**.
- [J-Wicket v0.1.0.dev10](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev10), commit `3ac3e5afcf94264ad2d0e48311da91c9f9930118`; installed build ID `305cd79e7c69da3f` previously checked over pinned HTTPS. Bundle SHA-256: `7f8879dadcbd085154b4405ac43d2a62094bdb7cc40d0514e63663f46982bcc4`. The separate bundle self-test `payload_sha256` was not recovered for this package; the build ID and bundle checksum do not substitute for it.
- Approved isolated lab VLANs, not a regular client or production-path monitor. The generator held a fixed 100 synthetic UDP flows. Background device traffic remained present. The temporary policy was limited to the synthetic transit endpoints and two UDP ports; the temporary J-Wicket operator was read-only. The SRX configuration used an owner-approved 15-minute confirmed commit for each short experiment. No application code, permanent forwarding policy, or installed build changed.
- The diagnostic held traffic steady for **185.04 seconds polling off** and **184.42 seconds polling on**, with one authenticated HTTP client and ordinary Auto response pacing. The ramp and preflight are outside those windows. CPU was sampled at roughly five-second intervals. During both arms, a read-only process CPU-counter command ran roughly every 10 seconds. Its median wall time was 0.137 s off and 0.136 s on; no separate instrumentation-on/off perturbation test was run. The collector's RE safety check ran before process sampling.
- Safety boundaries: stop at five-second RE busy of 90% or more, on monitor failure, a canary over 1 ms, cumulative verified loss over 1%, or other health failures. No extra flows at the 470 high-water mark. The 401–470 qualification band and the J-Wicket 500-session application guard are separate. Session count terms below are not interchangeable.

## Observed runs and deviations

| Observation | Duration or stop | Five-second RE busy: median / p95 / peak | Sessions reads | Isolated-path canaries |
|---|---|---:|---|---:|
| Dec 18 quiet reference, no generator | 602.3 s | 25% / 38% / 53% (121 samples) | None | Not part of reference |
| Dec 19, 200 generated flows | Near five minutes; CPU guard at 90% | 29% / 85% / 87% before abort (58 samples) | 12 fresh, zero 429s; 299–376 matching | 339/339; p95 0.169 ms |
| Dec 19, 100 generated flows | 604.78 s; planned end | 31% / 75% / 87% (121 samples) | 27 fresh, zero 429s; 195–301 matching | 649/649; p95 0.158 ms |
| Dec 20, 100 generated flows, paired | Off 305.09 s; polling on roughly five minutes, stopped at 91% | Off: 25% / 39% / 41% (61); on: 34% / 72% / 86% before abort (60) | 14 fresh, zero 429s; 198–322 matching | 654/654; p95 0.167 ms |
| Dec 20, 100 generated flows, instrumented | Off 185.04 s; on 184.42 s; planned end | Off: 26% / 43% / 45% (37); on: 31% / 80% / 85% (37) | 9 fresh, zero 429s; 196–249 matching | 414/414; p95 0.176 ms, max 0.206 ms |

Earlier setup established isolated UDP forwarding (6/6 packets across both test ports) and one-way monitoring (90/90, 0.180 ms p99). A 100-flow smoke sent 226 datagrams and received all 48 canaries. A separate short observation at approximately 100 *matching* sessions used three fresh list reads (1.36–1.68 s); it is not the same load as adding 100 generated flows. Early 401–470 attempts stopped before qualification: one ramp reached 478 valid sessions; the next showed 439 Junos valid sessions but 479 J-Wicket matching sessions. The reasons for that difference are unresolved; no fixed offset was applied.

The earlier 200-flow and monitor attempts also included a 0.461 ms canary that exceeded the then-current 0.360 ms guard, a sender error after 99 verified canaries, and two apparent missing probes at the same sequence. Offline replay verified that both endpoints had captured those probes; the text parser had discarded their decoder format. The corrected monitor parses the tuple under its UDP capture filter. A missing egress record is a monitor fault, not proof of transit loss. The 1 ms and 1% limits were subsequently owner-approved, and no CPU limit was relaxed.

## Session acquisition and CPU attribution

Instrumented polling: nine fresh HTTP 200 reads with nine reported summary and nine list attempts, no extra gauge attempt, and zero HTTP 429 responses. The reported attempts are application metadata, not independently matched Junos audit records. Junos valid-session samples were 182–192 with polling off and 179–181 with polling on; app matching counts under polling were 196–249 and the returned table held 178–189 rows.

| Measurement, instrumented polling | Samples | Median | p95 | Max |
|---|---:|---:|---:|---:|
| Full HTTP request | 9 | 5.233 s | 6.291 s | 6.291 s |
| Gap between completed fresh reads | 8 | 21.139 s | 23.471 s | 23.471 s |
| List RPC wall time, including adapter/transport | 9 | 4.746 s | 5.912 s | 5.912 s |
| Summary RPC wall time | 9 | 330.922 ms | 372.047 ms | 372.047 ms |
| Normalization wall time | 9 | 116.800 ms | 185.149 ms | 185.149 ms |
| List-slot wait | 9 | 0.030 ms | 0.042 ms | 0.042 ms |
| Total original handler-thread CPU | 9 | 209.200 ms | 283.761 ms | 283.761 ms |
| List RPC stage, handler-thread CPU | 9 | 107.970 ms | 159.790 ms | 159.790 ms |
| Normalization stage, handler-thread CPU | 9 | 112.700 ms | 181.681 ms | 181.681 ms |
| Response encoding, delivery-thread CPU | 9 | 8.805 ms | 24.477 ms | 24.477 ms |

Medians are conventional; p90 and p95 in the companion statistics are nearest rank. With nine reads the p95 is the maximum. Stages and clocks have different boundaries; do not sum nested stages or their separate medians. The list RPC dominated observed request-wall time. The handler-thread CPU budget was much smaller, so optimizing response encoding or normalization alone would not remove the observed multi-second wait. This does not isolate Junos execution from adapter, transport or other process work.

The polling-on peak broke down as **44% user, 30% kernel, 11% interrupt, 0% background**. User CPU p95 rose from 16% to 47%, kernel from 25% to 28%, and interrupt from 5% to 10%. Among accepted polling-on samples, 18 estimated five-second windows overlapped Sessions reads (median **50.5% busy**; seven at or above 70%); 19 did not (median **27%**; none at or above 70%). The seven still overlapped after shifting these windows by ±1 second. This is timing correlation, not process attribution.

| Process group | CPU with polling off | CPU with polling on |
|---|---:|---:|
| `mgd` | 0.85% | 2.89% |
| `sshd` | 0.50% | 2.71% |
| `python3` | 0.51% | 0.51% |
| `eventd` | 14.23% | 13.87% |
| `nstraced` | 9.20% | 9.21% |
| `sysctlrelayd` | 7.98% | 7.98% |

Process figures are percentages of **one core**, computed from changes in cumulative user-plus-system CPU counters for matched PIDs. There were 19 control snapshots (179.99 s between first and last) and 18 polling snapshots (169.98 s). Four PIDs entered and four left the latter window; those instances are not included in boundary deltas. The `python3` grouping is not independently verified as the J-Wicket listener. Short-lived work, idle accounting, other processes, and kernel/interrupt execution are not reconciled to the appliance aggregate, and the SSH collector contributes to observed activity. The increases in `mgd` and `sshd` are measured contributors among these groups; neither explains the full spikes.

## Gates and recommendation

| Item | Status | Evidence and limitation |
|---|---|---|
| Installed dev10 and scoped lab sign-in/read/sign-out | Observed | Prior install and pinned health check; temporary operator made successful Sessions reads. Full installer, restart and uninstall qualification were not repeated here. |
| Short controlled polling and transit | Completed | Two short observations finished at 100 generated flows, another at the same target aborted. Isolated loss was zero in these measured windows. |
| 401–470 matched-session band / 500-row B1 | Not qualified | None of the completed tests ran in the required band. The [historical 500-row reference](../2026-12-07-srx4100-re-load-b1-500/README.md) was 14.2 s median, 17.7 s max and 12–13 points additional RE busy; B1 requires at most 15 additional points of sustained busy and each list within 20 seconds at the cap. Different counts and methods rule out a formal before/after or a B1 pass. |
| [Q-LOAD-01](../../governance.md#q-load-01-sustained-ui-load) | Not run as written | One HTTP client; the four-operator browser workload and resident-memory trend were not run. |
| [Q-LOAD-02](../../governance.md#q-load-02-session-list-pull-cost) | Partial observation; cap case not run | Sub-cap lists were measured. No pull at 500 matching sessions or paired at-cap budget comparison. |
| [Q-LOAD-03](../../governance.md#q-load-03-log-volume-from-polling) | Not run | No independent per-view audit/RPC log volume or default browser view matrix. |
| [Q-LOAD-04](../../governance.md#q-load-04-read-pressure-back-off) | Not run as written | The external safety abort and zero HTTP 429s under these conditions do not test the application at all pressure states. |
| Browser and Phase 1 regression checks | Not run here | No rendering, visibility changes, shared reads, or Zone pairs accuracy checks in this diagnostic. |
| 60–240-minute endurance and alpha exit | Not started / not qualified | Longer rollback windows were approved but unused. A short clean run does not clear the earlier 91% stop or stand in for the long phases. |

**Next step:** compare a narrow device-side filter with the unfiltered query at the same offered cadence and generated load, with matched instrumentation and the 90% stop retained. Verify the filter reaches Junos and count summary, optional gauge, and fresh list attempts separately from reused deliveries. Measure normal Auto behavior in a separate arm: Auto waits at least 15 seconds and can shorten its wait after a faster read, so cheaper reads may also occur more often. Report actual completed-read gaps and aggregate CPU before claiming lower sustained load. Keep dev10 lab-only and do not start long endurance on the strength of this record.

## Cleanup and evidence handling

The instrumented run signed out with HTTP 200. An independent check at **17:54:55 UTC** found no pending rollback, no matching temporary account or policy configuration, generator target zero, and zero open destination sockets. The earlier CPU-aborted runs also verified traffic stop and rollback. Endurance never started.

[measurements.txt](measurements.txt) contains one JSON object per line with sanitized timing, RE, session-count, and canary observations for four December 19–20 runs. [statistics.txt](statistics.txt) records the derived distributions and process-group results. Its distributions are presented as sample count, minimum, median, p90, p95, and maximum. Process frames and their absolute counters are excluded from this repository export; only group results are included. It also excludes full syslog, packet captures, CLI transcripts, traffic/session rows, request and response bodies, device and account identifiers, network addresses, credentials, and authorization headers. Numeric request metrics are allowlisted against Spec 004. Published sources for the method: [Spec 004](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev10/docs/specs/004-live-sessions-and-logs.md), [thread CPU plan](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev10/docs/test-plans/session-thread-cpu.md), [SRX4100 load plan](https://github.com/robertsonc/jwicket/blob/v0.1.0.dev10/docs/test-plans/srx4100-re-load.md), and [FreeBSD ps counter definitions](https://man.freebsd.org/cgi/man.cgi?query=ps&sektion=1). This record does not change the qualification matrix, owner certification status, or release scope.
