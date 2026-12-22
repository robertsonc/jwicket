# J-Wicket dev10: SRX4100 endurance at 100 generated flows

**Owner-authorized lab observation · December 21, 2026 UTC · Endurance incomplete · Not certified**

The 60-, 90-, and 120-minute polling phases finished. The 150-minute phase stopped about 27 minutes after phase launch on a five-second routing-engine (RE) CPU reading of **97%**, the inclusive safety cutoff. The generator stopped and the operator signed out. All **17,974 of 17,974** endurance canaries arrived, with no monitor faults; the independent rollback check passed at **15:19:20 UTC**. The 180-, 210-, and 240-minute phases did not run.

## Build and method

- Operator: the owner's Dot on the owner's standalone lab SRX4100. Entry launched at 07:10:44 UTC. Junos **25.2R1-S1.4**, RE-visible memory **3,270,995,968 bytes**, and `security.mac.veriexec.state: loaded active enforce` are from the [preceding verified device record](../2026-12-20-srx4100-dev10/README.md); memory and Veriexec were not resampled for this report.
- [v0.1.0.dev10](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev10) commit `3ac3e5afcf94264ad2d0e48311da91c9f9930118`, installed build `305cd79e7c69da3f`, bundle SHA-256 `7f8879dadcbd085154b4405ac43d2a62094bdb7cc40d0514e63663f46982bcc4`. These identities carry forward from the verified install. The separate bundle self-test `payload_sha256` was not recovered; neither the build ID nor the bundle checksum substitutes for it. No reinstall, service restart, or application modification was performed.
- The generator held 100 synthetic UDP flows on the approved isolated VLANs with background device traffic present. One temporary read-only operator used unfiltered Sessions via one HTTP client at normal Auto pacing. There was no browser workload. The 470-session high-water setting prevents adding flows; it is distinct from the 401–470 fresh-match qualification band and the application's 500-session cap. A Junos valid-session checkpoint, a J-Wicket matching count, and returned rows are distinct observations.
- Entry was a ten-minute fixed-load check that included an initial polling-off control, followed by Auto polling. Each endurance window was Auto after ramp. Each phase had its own confirmed commit, with an owner-approved rollback timer of phase duration plus five minutes. The runner verified cleanup and measured ten minutes idle before the next phase. A CPU, management, transit, or watchdog stop ends the sequence rather than advancing it.
- Safety stop was **≥97% five-second RE busy**, changed from 90% for this run only. The isolated one-way canary and cumulative verified-loss limits remained 1 ms and 1%, respectively; monitor faults are separate from transit loss. Management, alarm, and SPU checks remained active. This cutoff is a lab stop condition, not a safe sustained CPU budget or a production recommendation.

## Phase results

| Stage | Outcome / time | RE busy median / p95 / peak (samples) | Fresh lists / HTTP requests | Fresh list RPC median / p95 / max | Canary delivery / max latency |
|---|---|---|---:|---:|---:|
| Entry | Completed, 609.44 s total | Control 25 / 40 / 48% (61); Auto 30 / 79 / 89% (61) | 14 / 14 | 5.108 / 6.825 / 6.825 s | 654 / 654 · 0.411 ms |
| 60 min | Completed, 3,604.86 s Auto | 30 / 79 / 95% (721) | 151 / 155 | 5.040 / 7.183 / 10.186 s | 3,649 / 3,649 · 0.200 ms |
| 90 min | Completed, 5,404.91 s Auto | 31 / 79 / 94% (1,081) | 236 / 237 | 4.994 / 6.753 / 7.840 s | 5,449 / 5,449 · 0.378 ms |
| 120 min | Completed, 7,204.91 s Auto | 30 / 80 / 96% (1,441) | 311 / 311 | 5.023 / 6.980 / 8.229 s | 7,248 / 7,248 · 0.251 ms |
| 150 min | Stopped, ~27 min from launch (includes setup/ramp) | 30 / 79 / 95% (316 regular samples); **97% guard reading** | 70 / 70 | 5.051 / 6.418 / 6.839 s | 1,628 / 1,628 · 0.222 ms |
| 180, 210, 240 min | Not run | — | — | — | — |

The CPU guard runs before the collector emits an RE row. Its 97% observation is in the stop record, not in the 316 regular samples; the exact trigger timestamp on the request clock was not retained. Request and coarse process evidence cannot attribute that reading to a specific process or RPC. All sampled SPU gauge values were 0% at the collector's resolution; that does not establish zero SPU activity. Coarse process deltas cover matched process instances and do not identify the listener or explain the RE peak; no ending snapshot was retained for the aborted phase.

The 60-minute phase recorded one HTTP 429 and three HTTP 200 responses labeled `over-limit`. The 90-minute phase recorded one HTTP 200 response labeled `summary-failed` with an unknown count. These are separate from successful fresh lists, and the refusal labels do not establish a verified underlying session count. Median gaps between completed fresh reads in the four endurance phases were **22.59 / 22.56 / 22.67 / 22.33 seconds**. The gaps use request start plus observed elapsed wall time, not the configured wait. The fresh-list timing statistics are recomputed from the projected records, with a conventional median and nearest-rank p90/p95. RPC attempt counts are response metadata rather than independently reconciled device audit counts.

| After phase | Idle duration | RE busy median / p95 / peak (samples) |
|---|---:|---:|
| 60 min | 601.06 s | 27 / 31 / 79% (120) |
| 90 min | 601.23 s | 27 / 32 / 74% (120) |
| 120 min | 601.12 s | 26 / 30 / 76% (120) |

These recovery windows had the generator off and no test polling. They show background CPU spikes as well as much lower p95 busy. They are not paired measurements at identical offered load; subtracting them does not yield a formal B1 CPU attribution.

## Cleanup and qualification disposition

Entry cleanup was verified before 07:26:20 UTC. The 60-, 90-, and 120-minute rollbacks were verified at 08:32:07, 10:17:49, and 12:33:37 UTC, respectively. The 150-minute traffic stage ended at 13:11:09 UTC, with generator shutdown verified then and J-Wicket logout HTTP 200. The terminal check at 15:19:20 UTC separately verified generator target zero, no test destination sockets, no pending confirmed rollback, and zero configuration lines matching the temporary account and policy marker.

- **401–470 matching sessions / 500-row B1:** Not qualified. Fresh lists had 184–343 matching sessions across the endurance windows, and none were in the intended band. The [historical 500-row reference](../2026-12-07-srx4100-re-load-b1-500/README.md) has different session counts and methodology. Sub-cap latency does not establish the cap budget.
- **Q-LOAD-01:** Not run as written. Single HTTP operator, no four-operator UI workload, no resident-memory trend, and the endurance sequence stopped.
- **Q-LOAD-02:** Sub-cap latency evidence only; cap case and sustained B1 delta were not measured.
- **Q-LOAD-03 / Q-LOAD-04:** Not run as written. No per-view independent audit-rate check, or controlled pressure-state matrix. The observed refusals and external cutoff do not pass either gate.
- **Alpha exit:** No status change. Report for the owner to review; do not treat clean transit as clearance of the CPU incident or raise the cutoff from this result.

## Evidence files and redaction

[measurements.txt](measurements.txt) is a field-allowlisted JSON Lines export of the entry, each executed endurance phase, the three idle windows, and sequence and exit markers. It includes numeric RE, SPU, session-counter, HTTP, process-group, and canary data, explicit status codes, and known enum labels. The entry has separate control and Auto labels. Canary counts cover observed traffic canaries during the whole recorded phase, not just the Auto requests. SPU and canary rows lack a per-sample monotonic timestamp in the retained input; the export preserves their observed order. [statistics.txt](statistics.txt) contains recomputed distributions and counts. Checks reconciled requests, fresh lists, 429s, canary sequence uniqueness, acknowledgments, egress and receipt totals, and sign-out against the runner records.

No credentials, key material, tokens, cookies, identity or host strings, network addresses, VLAN identifiers, full CLI output, request bodies, session rows, packet payloads, or raw endpoint capture text are included. Only preset enum names and numeric fields were exported; the exact tested addresses, config and raw logs remain off-repository. See the [load test plan](../../test-plans/srx4100-re-load.md), [Spec 004](../../specs/004-live-sessions-and-logs.md), and [governance](../../governance.md#6-evidence-rules). This is a dated addendum, not an edit to merged evidence or a change to the qualification matrix.
