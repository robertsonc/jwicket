# Test plan: routing-engine load on the lab SRX4100 (Q-LOAD-02 and Q-LOAD-04)

**Draft of 27 November, updated 22 December 2026.** Earlier measurements informed the cap in D25.
The paced tests in section 9 can run on the dev10 lab prerelease and have not. No step runs against the SRX4100 until its
owner gives the go for that phase, in writing, in the pull request or the lab record. Every
budget it checks against is written into [governance](../governance.md) before the run (D9); a run
without budgets records numbers and cannot pass ([governance 4.1](../governance.md#41-how-to-read-an-entry)).

What it settles:

- **Q-LOAD-02**: the cost of a session list at 1k, 2k, 5k, 10k and 20k sessions, and whether
  `MAX_UNFILTERED = 5000` stands on this platform class ([Spec 004, 7.4](../specs/004-live-sessions-and-logs.md#74-cost-of-listing-and-the-refusal-threshold)). Phase 2 answered it: the owner lowered the cap to 1,000 on
  2026-12-07 (governance D24), and to 500 the same day after the B1 runs (D25); the sizes and criteria below were written for 5,000.
- **Q-LOAD-04** (proposed): whether J-Wicket's daemon can read CPU locally on the device, whether
  that figure matches `show chassis routing-engine`, what the RPC's CPU windows measure, what a
  sample costs, and the values P1 to P14 of [Spec 004, 5.8](../specs/004-live-sessions-and-logs.md#58-read-pressure-backing-off-when-the-routing-engine-is-busy).
- Numbers toward **Q-LOAD-01** and **Q-LOAD-03**, which keep their own methods.

What it cannot settle: anything about another platform or release, a chassis cluster, a multi-SPU
list layout, or the SRX300 class (Q-HW-01). One device, one release, standalone.

## 1. The device, and why it is treated as live

| | |
| --- | --- |
| Platform | SRX4100, standalone, Junos 25.2R1-S1.4 ([evidence, 2026-11-24](../evidence/2026-11-24-srx4100-lab/README.md)) |
| Role | The owner's lab device. The 2026-11-24 record says it "carries lab traffic only and is not a production firewall" |
| Why this plan still treats it as live | It has run for months (uptime about 326 days in the [recorded reply](../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/get-route-engine-information.xml)); it is managed by Security Director Cloud over `outbound-ssh`; whatever it forwards for the owner's lab stops if the routing engine or the data plane stalls. Nothing here assumes it is disposable |
| Resting load, one reading | Routing-engine idle 78 % (unsuffixed), 76, 69, 69 (`*1` to `*3`); load average 1.80, 2.14, 2.11. One sample, time of day unknown: phase 0 measures the real baseline |

## 2. What could drop or disturb traffic

Each row is a reason to stop and ask before the phase that carries it.

| Risk | Where | Why it matters | Mitigation in this plan |
| --- | --- | --- | --- |
| **Configuration changes** for the load hosts (zones, interfaces, a permit policy, an address book) | Setup | A wrong commit can cut the owner's own traffic or management access | Prefer an existing lab-only path with no change at all. Any change is listed in full in the lab record first, committed with `commit confirmed 5`, confirmed only after the canary and management checks pass, and removed in phase 5 |
| **Session logging** on the policy the load uses (`then log session-init` / `session-close`) | Phases 2 to 4 | 20,000 sessions opening and closing can flood syslog and, in stream mode, Security Director Cloud's log feed; it adds routing-engine load the test would wrongly blame on J-Wicket | Read the policy's `then log` and `security log` mode first; use a policy that does not log, or stop and ask |
| **Source NAT** on the load path | Phases 2 to 4 | A NAT pool or port exhaustion drops other users' new sessions | Use a path with no NAT; check `show security nat source summary` before and after |
| **Screens and session limits** (`screen ids-option ... limit-session`) | Phases 2 to 4 | The load is refused, or the screen fires on other hosts | Read the zone's screens first; spread load over several source addresses |
| **Routing-engine saturation** | Phases 2 to 4 | Routing protocols, BFD, `outbound-ssh` to Security Director Cloud, the CLI and J-Web all live on the routing engine | Abort criteria (section 5); no hold above 90 % short-window busy; thresholds above 90 % are tested by lowering them in the build, not by loading the device |
| **Large list pulls at 10k and 20k** | Phase 2 | The very read the KB title warns about ("Idle 0 percent") | One pull at a time, at least 60 s apart, from a separate lab client, at most 3 pulls per size; abort criteria apply between pulls |
| **The load hosts' traffic** | Phases 2 to 4 | Shares links with the owner's traffic | Under 1,000 packets a second in total (UDP keepalives); the canary measures loss |

## 3. Setup

- **Builds.** Phases 0 to 3 need no new J-Wicket code. They run on a published lab pre-release
  (0.1.0.dev4 or later), installed by its documented procedure, unchanged ([evidence rule 2](../governance.md#6-evidence-rules)).
  Phase 0's CPU-source check is **not** a change to the bundle's probe, as this plan first said:
  the `sysctl` path runs a subprocess, and [SECURITY.md](../../SECURITY.md#threat-summary) says the
  bundle runs none, a control the owner's self-review may not weaken
  ([ADR 0017](../adr/0017-sole-maintainer-interim.md), decision 6). It is a lab-only script,
  [`tools/lab/cpu_source_probe.py`](../../tools/lab/cpu_source_probe.py), outside the bundle,
  started once by the same extension-service procedure as the runtime probe (a lab/dev
  experiment artifact, [governance 3.4](../governance.md#run-a-labdev-experiment)). It reports
  `ctypes` import, `kern.cp_time` through `sysctlbyname`, `/sbin/sysctl -n kern.cp_time` as an
  argument list (no shell, empty environment, 2 s timeout), and `os.getloadavg()`, each sampled
  twice, and the cost and scope of the [thread CPU clock](session-thread-cpu.md). Whether the
  daemon itself may run `/sbin/sysctl` (Spec 004 5.8.2) is for the security reviewer.
  Phase 4 needs [Spec 004 section 5.8](../specs/004-live-sessions-and-logs.md#58-read-pressure-backing-off-when-the-routing-engine-is-busy)
  built, with its thresholds settable, and runs on that build's own release.
- **Accounts.** The lab accounts of 2026-11-25 (`jw-ro`, `jw-op`, `jw-su`, Q-AUTH-01) for
  J-Wicket's operators; one more lab-only account, class `read-only` plus `view`, for the
  collector, so its reads are attributable and countable apart from J-Wicket's.
- **Load hosts.** Two lab hosts on lab-only segments, A behind one zone and B behind another, with
  a permit path between them and none of the risks in section 2. B runs a UDP sink.
- **Session generator.** A script on host A that opens N UDP flows to B (distinct source ports over
  several source addresses) and sends one small packet on each flow every 20 s, so the sessions
  stay up under the default UDP timeout without a configuration change. 20,000 flows is about 1,000
  packets a second. The count is checked with `show security flow session summary` before each
  measurement, not assumed. That the default UDP inactivity timeout on this release is longer than
  20 s is **inferred**; the generator's first run checks it by watching the count hold.
- **Collector** (a desk host on the lab management network): every 5 s, one
  `get-route-engine-information` and one `get-performance-summary-information` over NETCONF as the
  collector account; every 30 s, `show system processes extensive` over the CLI for mgd and the top
  processes by CPU. Its own cost is measured in phase 0 and subtracted.
- **Driver** (the same desk host): drives J-Wicket's API as signed-in operators with a fixed
  schedule (the browser's own intervals), records every response's status, `meta`, latency and
  size. Browsers are used only for the UI checks of phase 4.
- **Canary**: a continuous ping and a small TCP stream through the device on the owner's normal
  path, recording loss and latency, plus a timed `show version` and `show route summary` from a CLI
  session every 60 s.
- **Time.** An agreed window, with the owner reachable. Device clock and desk clocks recorded.

## 4. Phases

| Phase | What | J-Wicket build | Settles |
| --- | --- | --- | --- |
| 0 | **Baseline and on-box sources.** 30 min with nobody signed in to J-Wicket and the generator off; then 30 min with the collector at 5 s; then 10 min at 1 s, to see the collector's own cost. Then the lab-only CPU-source probe ([`tools/lab/cpu_source_probe.py`](../../tools/lab/cpu_source_probe.py): `ctypes`, one `kern.cp_time` read each way, `sysctlbyname` and `/sbin/sysctl -n kern.cp_time` as an argument list, plus `os.getloadavg()`), run by the same procedure as the runtime probe of 2026-11-24 | Installed, idle; the lab-only CPU-source probe | Resting routing-engine CPU and mgd; the cost of one `get-route-engine-information` (the `rpc` fallback); which local sources work for an on-box process (Spec 004 5.8.2, Q-INST-05, open question 16) |
| 1 | **Window semantics and the local figure.** With the collector at 1 s, run one 60 s burst of list pulls at the current table size, then stop. Record, side by side, the XML (`cpu-idle`, `cpu-idle1` to `-3`), the CLI text of `show chassis routing-engine`, and the CPU and load-average header of `show system processes extensive` (which reports the same kernel counters the local sampler reads, **inferred**) at the same moments | Installed, idle | What each window measures (Spec 004 open question 21); whether the local figure tracks the CLI's (B6); how far the load average lags a burst |
| 2 | **Session-table sweep.** At 0, 1k, 2k, 5k, 6k, 10k and 20k sessions, hold each 10 min. At each size: one operator on Sessions at 5 s, unfiltered and then filtered to about 100 matches; then four operators (the default `max_sessions`) at once; then, at 10k and 20k only, single direct list pulls from the collector account (J-Wicket refuses them above 5,000) | Pre-release | Q-LOAD-02: summary and list cost per size; whether 5,000 stands; that 6k is refused before any list RPC (AC-004-02 on a device); the four-operator total that the per-session floors do not bound |
| 3 | **Load without J-Wicket's lists.** Raise routing-engine busy in steps to about 50, 70 and 85 % (short window), holding each 5 min, using list pulls and configuration reads from the collector account only. Record summary-read latency from J-Wicket's gauge (`rows=none`) at each step | Pre-release | The latency signal P3: how summary latency moves with CPU; whether mgd saturates before the all-core figure says so |
| 4 | **Back-off.** Repeat phase 3's steps with section 5.8 built: once with its provisional thresholds, once with P1, P2, P4 and P5 lowered by 30 points so `high` is reached at about 55 to 65 % real busy. Four operators on Sessions, Logs and the Overview. Then hold a steady load at each level boundary for 10 min | Section 5.8 build | AC-004-37; the values for AC-004-38 |
| 5 | **Recovery and cleanup.** Generator off; watch the level step down; sign everyone out; remove any configuration added in setup and show it is gone (`show \| compare rollback`); collector off; canary 10 min clean | Either | The way down; restoration |

Phase 2's 10k and 20k direct pulls and phase 3's 85 % step are the two moments most likely to
disturb the device. Each needs its own go on the day, after phase 0 and 1 results are in.

Phase 0's probe is the one step that changes the device's configuration: like the run of
2026-11-24 it needs a `system extensions extension-service application` statement for the probe
file, committed before and deleted after, with `show | compare rollback` shown both times. It
sends no traffic and touches no data-plane state, but it is a commit on a device treated as live,
so it needs its own go. If the statement of 2026-11-24 is still committed, the probe file is
replaced and nothing is committed.

## 5. Abort criteria (any one stops the phase, generator and pulls off at once)

- Short-window routing-engine busy at or above 90 % for more than 60 s, or idle 0 on any sample.
- Any canary loss above its phase-0 level, or canary latency above twice its phase-0 99th percentile.
- A timed CLI `show version` above 5 s, or a CLI session that does not answer.
- Any routing-protocol, BFD or chassis alarm, or a `KERNEL`, `chassisd` or `mgd` error line that was
  not in phase 0's logs.
- Security Director Cloud's `outbound-ssh` session drops (seen in `show system connections` or the system log; which check is best on this release is **inferred**).
- Data-plane (SPU) CPU above its phase-0 level by more than 20 points: the test is about the routing
  engine and must not load the data plane.
- The owner says stop.

Apply the two RE checks independently on every sample. Even one 100 % busy sample means
zero idle and requires an immediate stop. Do not wait for another sample or a sustained run.
Wait for phase-0 levels after an abort, record what happened and ask before resuming.
Before reporting a pass, replay the raw series against both rules, even if the run has no abort
marker. A missed stop disqualifies the run. Retain subsequent observations only for diagnosis.

**Who enforces what.** The phase 2 driver ([`re_load_phase2.py`](../../tools/lab/re_load_phase2.py))
stops its own reads and sets the generator to 0 as soon as it sees a stop. The
[collector](../../tools/lab/re_load_collector.py) stops only itself, so a browser or a generator
beside it goes on until a person stops it. Use the driver whenever a list is being polled on the SRX4100.

| Criterion | Driver |
| --- | --- |
| Idle 0 on a sample, or idle at or below 10 for more than 60 s | Stops |
| `show version` or `show route summary` over 5 s, failing or unanswered | Stops |
| `outbound-ssh` gone, a new system alarm, or either unreadable | Stops |
| SPU CPU more than 20 points over its first reading | Stops. The first reading stands in for phase 0 |
| No CPU sample for 30 s, a missing figure, or a failed monitor | Stops |
| Section 9: one read over 30 s, or one read that holds two samples at or above 90 % busy | Stops, except with `--emulate` |
| Canary loss or latency through the device | **Not seen.** The canary's own watcher creates the `--stop-file` |
| Routing-protocol or BFD alarms, and `KERNEL`, `chassisd` or `mgd` log lines | **Not seen.** A person watches the log and creates the `--stop-file` |
| The owner says stop | Ctrl-C, or the `--stop-file` |

A read already in flight cannot be recalled, so the device may work on it for up to `rpc_timeout_s` more.
Exit 3 is an abort. Exit 4 means the generator was not confirmed off: stop it by hand.

## 6. Metrics

| Metric | Source | Phases |
| --- | --- | --- |
| Routing-engine busy, all four windows; load average | Collector, `get-route-engine-information` | All |
| mgd CPU and the top processes by CPU | Collector, `show system processes extensive` every 30 s | All |
| Data-plane CPU and session counts | Collector, `get-performance-summary-information` | All |
| Per-read latency, reply size, status, `meta` | Driver | 2 to 4 |
| RPCs per minute J-Wicket sends, by RPC | Device `UI_NETCONF_CMD` lines for the J-Wicket accounts (Q-LOAD-03) | 2 to 4 |
| J-Wicket's resident memory and CPU | `show system processes extensive`, the J-Wicket process | 2 to 4 |
| Level, level changes, `reasons`, `source`, 429 `pressure` answers | Driver (`meta.pressure`, status and `Retry-After`), audit `read_pressure` | 4 |
| CPU and load-average header of `show system processes extensive` | Collector, every 30 s (every 1 s in phase 1) | 0, 1 |
| Canary loss and latency; CLI timings | Canary | All |

### Interpreting the Sessions measurements

On instrumented builds the HTTP driver keeps the original `sample_id`, `timing_ms` stages,
`joined` and per-response `encode_ms` in its per-read summaries. Use `reused` and `joined` to
distinguish deliveries from device reads. Compare unique IDs only within the same operator and
query. Missing fields on older builds are unavailable. The NETCONF emulator has separate clocks
and omits browser and daemon work. See the [acquisition comparison](session-acquisition.md)
for the stage boundaries, historical split and a smaller browser comparison. A management ping
alone does not cover the through-device canary in section 3.

## 7. Pass and fail, per criterion

The owner accepted the values in brackets as budgets B1 to B6 on 2026-11-29 (D22); they are
written into [governance, Q-LOAD-04](../governance.md#q-load-04-read-pressure-back-off), and B1 and
B2 also into Q-LOAD-02.

| Criterion | Pass | Fail |
| --- | --- | --- |
| Q-LOAD-02 pass (governance) and AC-004-22 | At `MAX_UNFILTERED` matching sessions (500 since D25; 1,000 under D24), one operator listing at dev10's paced Auto interval (`3×` the read length, at least `15 s`; owner-decided 2026-12-24, governance D33) adds at most B1 [15 points] of sustained routing-engine busy over phase 0, every list completes within B1's 20 s, and no abort criterion fires | It adds more, or an abort fires: the cap is lowered to the largest size that passed, and Spec 004 open question 2 records it |
| `MAX_UNFILTERED` per platform class | The largest tested size that passes B1 is recorded; the cap stands if it is that size or larger | Recorded size below the cap: the cap changes in a pull request with this evidence |
| Four operators | With the daemon-wide single list slot built, four operators at `MAX_UNFILTERED` add at most B2 [30 points] | More: Spec 004 open question 18 (one list in flight daemon-wide) is answered yes |
| Refusal above the cap (AC-004-02 on a device) | At 6k J-Wicket answers `refused` and the device logs no list RPC for that request | Any list RPC logged |
| Local sources (Spec 004 5.8.2) | Phase 0 names which of `cp_time` by `ctypes`, `cp_time` by `sysctl` and `loadavg` work for an on-box process | None works: the `rpc` fallback is the design on this platform, and its cost row below applies |
| Local figure agrees (AC-004-37, part) | The local busy figure is within B6 [5 points] of `show chassis routing-engine` at every phase-1 sample, in both windows | Outside B6: that source is unqualified here; the next source is tried, or the `rpc` fallback |
| Sampling cost (AC-004-37, part) | The local sampler at 5 s adds at most B3 [0.5 point] of sustained busy; the `rpc` fallback, one `get-route-engine-information` per 10 s, at most B3 [1 point] and no measurable mgd time | More: P10 is raised, or sampling is dropped and ADR 0016 is reopened ("Would be proven wrong by") |
| Window semantics (open question 21) | Each window's behaviour in phase 1 is named and matches the CLI text | Ambiguous: section 5.8 keeps the latency signal only until Q-REL-01 records more |
| Level entry (AC-004-37, part) | Each level is reached within P8 sampling intervals plus one (20 s at the defaults) of the device crossing its threshold | Slower, or a level is missed |
| Back-off effect (AC-004-37, part) | J-Wicket's RPCs per minute at `elevated` and `high` fall as Spec 004 5.8.3's table says (within 10 %); at `high` every unfiltered list and whole-file log request is answered 429 `pressure` with `Retry-After`, no list RPC is logged except for lists filtered to at most P14 matches, and the count and gauge keep updating in the browser | Any unadmitted list RPC at `high`, a frozen gauge, or the rates do not fall |
| No flapping (AC-004-37, part) | At a steady load at each boundary, at most 2 level changes in 10 minutes | More: P7, P8 or P9 are raised and phase 4 repeats |
| J-Wicket's share at `high` | J-Wicket's own reads add at most B4 [5 points] at `high` with four operators | More: section 5.8.3's `high` column is tightened |
| Recovery | The level steps down within B5 [3 min] of load returning to phase-0 levels, one step at a time | Stuck, or straight to `normal` |
| Cleanup | Configuration equals the pre-run commit; session table back to phase-0 size; canary clean for 10 min | Anything left |
| Thresholds recorded (AC-004-38) | P1 to P14 written into Spec 004 5.8 with this platform class and CPU source, each from a measured number | Any left provisional for this class |

## 8. Evidence

The owner or the lab owner files the results under `docs/evidence/<date>-srx4100-<release>/` as
[CONTRIBUTING](../../CONTRIBUTING.md#add-a-qualification-result) says, with every deviation from
this plan. This plan is not evidence and records nothing; it does not edit existing evidence.

## 9. Paced reads, and sizes above the cap (draft, 2026-12-15)

**Sections 9.1 and 9.2 remain untested.** The December [20][dec20] and [21][dec21] runs used dev10 at 100
generated flows with another runner and its own CPU cutoffs, so they stand for neither. The
[15 December interval test](../evidence/2026-12-15-session-polling/operator-report/README.md#13-follow-up-interval-test-on-the-srx4100-15-december),
recorded 100 % busy at 04:43:39 UTC in U5b. The run continued past that mandatory stop.
[The collector replay](../../tests/test_re_load_collector.py) checks both archived series.
The observed cost of roughly 54 extra busy points during a list read is useful for planning
only. The paced build waits three times the read duration rounded up to whole seconds, with
a 15 s minimum (Spec 004 section 5.5, AC-004-42). Each part needs the owner's go on the day.

**9.1 The paced build at today's size.** Install the paced build. At about 400 rows (370 generated
flows), with the same baseline method as the interval test, run one tab on Sessions for 10 min each at
Auto, 30 s and 60 s, then 10 min at Auto with the `dport:9001` filter (100 rows), then 10 min with
two windows at Auto. It settles whether Auto keeps the added busy near the predicted 13.5 points
(inferred from the interval test) and what two windows add under the rule.

```sh
python3 tools/lab/re_load_phase2.py --host <srx> --user <collector> --key <key> \
  --jwicket https://<srx>:<port> --cert-sha256 <pin> --loadhost <host-a> --loadhost-key <key> \
  --sizes 370 --steps one,one:30,one:60,filtered,two --settle 600 --step 600 --hold 4500 \
  --stop-file <path> --out <folder>
python3 tools/lab/session_cost.py <folder>/samples.jsonl --flows 370
```

`--settle` is the ten-minute idle baseline before the reads, and what is left of `--hold` is the one after.
The driver is an HTTP client. `two` is two clients sharing one sign-in, the second starting 7 s
later. A browser adds only what it draws. If one is wanted, a person has to be ready to close it on a stop.

**9.2 Above the cap.** At 500, 750 and 1,000 rows, hold each size 10 min with one tab at Auto. The
released build refuses lists above 500 matching sessions, so this needs a lab-only build with
`MAX_UNFILTERED` raised to 1,000, never published, and a generator count above the owner's earlier
approval of about 500 flows (about 0.9 flows per listed row at the interval test's load, **inferred**).
It tests whether pacing reduces busy time and whether read duration still justifies the cap. D25 set
500 because "time set the cap", from emulated off-box reads. The cap stays 500 unless the owner decides
otherwise from these results. For 9.2 the command is the same with `--sizes 450,675,900 --steps one
--hold 2000`. Raising `MAX_UNFILTERED` alone is not enough: at `elevated` or `unknown` pressure the
cap is still P12 (200), and at `high` an unfiltered list gets a 429. A refused list measures
nothing about size, so report how many reads in each window were listed, and their `pressure_level`.

**Measure, for every window in 9.1 and 9.2:**

| Metric | How |
| --- | --- |
| Added routing-engine busy | Mean of the 5 s samples minus the same run's idle mean, before and after (`over_idle_before`, `over_idle_after`), with the margin; median, p95 and maximum alongside |
| Read time | Median, p95 and maximum per list, against B1's 20 s and the 30 s RPC timeout |
| Staleness | Record `read_s`, `suggested_interval_s`, `min_interval_s` and planned `delay_s` separately from measured completion gaps and estimated waits. Record gauge reads separately during browser pressure holds |
| Longest busy stretch | The longest run of consecutive samples at or above 90 % (`longest_run_90`), and at or above the idle mean plus 50 points (`longest_run_50_over_idle`) |
| Per-process CPU | Cumulative CPU seconds per process, last snapshot minus first, for J-Wicket's process (`cscript`), mgd and sshd; J-Wicket's resident memory. By hand from the driver's `processes` lines |
| RPCs | Summary and list RPCs per window from the device's `interactive-commands` log (`UI_NETCONF_CMD`) |
| Refusals | Record `pressure_level`. Record HTTP `reason` separately from `table_reason`, `matching` and the refusal limit `max_listed`. Keep `active`, `valid`, `invalidated` and `summary_cached` for the table-wide gauge. Cached counts may predate the refusal (operator report defect 19) |

**Stop** for any criterion in section 5, and also stop a size, without going larger, when one list
takes more than 30 s or a single read holds busy at or above 90 % for more than one sample in a row.
The driver ends the whole run on any of them, so no larger size follows.

**What the results decide.** On 2026-12-24 (governance D33), the owner restated B1 for dev10's paced
Auto interval (`3×` the read length, at least `15 s`), retiring the five-second delay while keeping
the 500-match cap, 20 s list limit and ≤15 added sustained busy points. The driver follows that
paced suggestion directly. The 500-session SRX4100 hardware rerun remains open, and these runs pass
nothing by themselves until recorded and verified ([governance 4.1](../governance.md#41-how-to-read-an-entry)).

Two execution conditions still apply to any B1 run:

- **"500 matching" is also the refusal limit.** The count moves with background sessions and includes
  invalidated ones. At 370 generated flows, 5 of 48 reads were already refused on 15 December. B1 needs a band below 500.
- **Pressure can refuse the list B1 measures.** At `elevated` only 200 matches are listed.

[What five seconds asks of a read](session-acquisition.md#what-b1s-five-seconds-asks-for) gives the arithmetic.

**9.3 Zone pairs rates over complete generator cycles (not run).** The 15 December readings,
20.77 pps at 400 flows and 20.58 pps at 370, are single intervals of about 13 s against a 20 s send
cycle. They cannot show a rate error
([operator report, section 8](../evidence/2026-12-15-session-polling/operator-report/README.md#8-zone-pairs-accuracy-and-continuity)).
This run compares counters with counted sends at one fixed flow count, then at the other. It needs the
owner's go, the section 3 setup with collector and canary, and the section 5 abort criteria.

1. Set the generator to 400 with `srxload set 400`. Wait at least 3 min. Go on only when
   `show security flow session destination-prefix <sink> summary` gives the generator's count on
   three checks 30 s apart. The rig's UDP sessions age out after
   [60 s](../evidence/2026-12-07-srx4100-re-load-phase2-attempt1/README.md).
   Do not change the count again until step 6.
2. On the generator host, record the send times: `tcpdump -i <interface> -nn -tt 'udp and dst host <sink>' > sends-400.txt`.
   Its clock and the device's need a known offset. Run `date -u +%s.%N` on the host just before and
   just after `show system uptime` on the device, and again at the end.
3. Sign in, open Sessions, choose Auto and no filter, and paste the recorder below in the browser
   console with the load policy's name. It changes no request. It keeps counters in the page's memory
   and reports no address, port or session identifier.
4. Open the generator's zone pair. Leave the tab visible for 10 min and move the pointer every few
   minutes, so that the idle pause does not start. Write down the displayed pps, Sample seconds,
   contributors and awaiting counts of at least five intervals, with their times.
5. Run `copy(JSON.stringify(zpReport()))` and save the text. Stop `tcpdump`. A reload, a pause, a
   refused list (`reason: pressure`, or more matches than the current limit) or a second tab ends the
   window: repeat it.
6. Run `srxload set 370` and repeat steps 1 to 5. Then finish with phase 5 (section 4).

```js
(policy => {
  const real = window.fetch, lists = [];
  window.fetch = async (url, init) => {
    const res = await real(url, init);
    if (String(url).startsWith('/api/sessions')) {
      res.clone().json().then(d => {
        const at = performance.now(), t = d.sessions, m = d.meta;
        if (t?.status !== 'ok' || t.truncated || (m.reused && !m.joined)) return;
        const rows = new Map(t.rows.filter(r => r.policy === policy).map(r => [r.id + '|' + r.start_time,
          [r.duration, r.in?.packets, r.in?.bytes, r.out?.packets, r.out?.bytes].map(n => n ?? NaN)]));
        lists.push({ at, read_at: m.read_at, read_s: m.read_s, rows });
      }).catch(() => {});
    }
    return res;
  };
  const compare = (a, b) => {
    const both = [...b.rows].filter(([k]) => a.rows.has(k)).map(([k, v]) => v.map((n, i) => n - a.rows.get(k)[i]));
    const add = i => both.reduce((n, d) => n + d[i], 0);
    return { from: a.read_at, to: b.read_at, read_s: b.read_s, receipt_s: (b.at - a.at) / 1000,
      device_s: add(0) / both.length, flows: b.rows.size, compared: both.length,
      gone: a.rows.size - both.length, added: b.rows.size - both.length,
      decreased: both.filter(d => d.some(n => n < 0)).length,
      unavailable: both.filter(d => d.some(n => !Number.isFinite(n))).length,
      in_packets: add(1), in_bytes: add(2), out_packets: add(3), out_bytes: add(4),
      flow_in_packets: both.map(d => d[1]) };
  };
  window.zpReport = () => ({ window: compare(lists[0], lists.at(-1)),
    intervals: lists.slice(1).map((b, i) => compare(lists[i], b)) });
})('LAB-LOAD-GEN-to-SINK');
```

`device_s` is the mean growth of the sessions' own ages. Each age is in whole seconds, so with
hundreds of sessions the mean should be finer than one second (**inferred**). A total
with a missing counter is `null`. Use only intervals where `unavailable` and `decreased` are 0. Then
separate the effects in this order:

| Question | Compare | Expected without an error |
| --- | --- | --- |
| Counter error | `window.in_packets` with the lines of `sends-*.txt` from `window.from` to `window.to`, corrected for the clock offset | Equal, apart from the sends during one list read and one second at each end |
| Session churn | `gone` and `added` in each interval | 0. Otherwise the count was not stable: repeat the window |
| Elapsed time | `receipt_s` with `device_s` in each interval, and their sums over the window | Differences follow changes in `read_s` and cancel over the window |
| Display | The pps written down with `in_packets / receipt_s` of the same interval | Equal within 0.1 %. The recorder and the page note the receipt a few milliseconds apart |
| Send phase | `in_packets` in each interval with the sends in the same interval, and with the nominal 20.0 or 18.5 pps over the window | Single intervals may differ from nominal. The window differs by at most one packet per flow |

Record any remaining difference with its size and the row it belongs to. Change the rate calculation
only if a difference remains that is not send phase or churn. Publish the report and the count of sends per
interval, not the capture.

[dec20]: ../evidence/2026-12-20-srx4100-dev10/README.md
[dec21]: ../evidence/2026-12-21-srx4100-dev10/README.md
