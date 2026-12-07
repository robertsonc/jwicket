# SRX4100 routing-engine load, phase 2, attempt 1: aborted at size 0, 2026-12-07

**Result: aborted by the plan's first criterion; owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)); nothing passes.** Phase 2 of the [routing-engine load plan](../../test-plans/srx4100-re-load.md) started at 04:18:10 UTC and stopped itself at 04:25:20 UTC, in the first table size (0 generated sessions, 19 to 129 of the device's own). **Four operators reading Sessions unfiltered at the browser's 5 s interval took five-second routing-engine idle from about 70 to 0 within a minute.** One operator alone took it from 75 to a mean of 58. No session was generated before the abort.

## Setup

- Device, release and account: as in [phase 0](../2026-12-06-srx4100-re-load-phase0/README.md). dev4 installed and running, nobody signed in to J-Wicket.
- Load rig: the rig on load host A (a generator in zone `inet-sim-1`, a UDP sink in `inet-sim-2`, permit policy `LAB-LOAD-GEN-to-SINK` with no logging), built 2026-12-07 by another session with the owner's go. Before this run, that session held 1,000 sessions from 03:46:32 UTC and found that a 20 s keepalive holds them past the 60 s UDP timeout. The owner told this run to take over; the generator was set to 0 at 04:03:11 and the device showed 0 sessions to the sink at 04:17:59.
- Pre-run checks (read-only): no source NAT on the generator-to-sink path; no screens on either zone; the load policy does not log; Security Director Cloud `outbound-ssh` established; two minor alarms (Juniper AV and IDP-SIG licenses about to expire), raised about 03:38:30 UTC, after the rig's policy commit, taken as this run's baseline.
- Runner: [`tools/lab/re_load_phase2.py`](../../../tools/lab/re_load_phase2.py) `--emulate --direct-pulls`, the plan's sizes 0, 1k, 2k, 5k, 6k, 10k and 20k, 10 min each. At each size, after 60 s to settle: one operator unfiltered for 150 s, one operator filtered to `dport=9001` for 150 s, four operators unfiltered for 150 s.
- Canary: a ping to the management address every second, and every 60 s a timed `show version`, `show route summary`, the `outbound-ssh` connection and the alarm count.
- Go: the owner approved phase 2 and the 10k and 20k direct pulls in chat on 2026-12-07. Claude Code ran it.

## Deviations from the plan

1. **No J-Wicket sign-in: the reads were emulated.** Nobody has the passwords of the lab operator accounts (`jw-ro`, `jw-su`). The owner chose to emulate. Each "operator" was its own NETCONF session as the `jwicket` key account, sending what J-Wicket's Sessions read sends ([`live._read_table`](../../../src/jwicket/live.py)): the counted summary, the table-wide gauge at most every 30 s when filtered, then the list only when the count is at most 5,000, parsed with J-Wicket's own `parse_summary`. It waited 5 s after each answer, as the browser does with one poll in flight. So this measures the device's cost of J-Wicket's reads, not J-Wicket's daemon, its floors or its API. The run's start line names `jw-ro` and `jw-su`; that is the default setting, unused in this mode.
2. **Account and canary:** as in phases 0 and 1 (the `jwicket` key account for every read; a ping to the management address, no traffic through the device).

## What happened

Five-second idle (`cpu-idle`) from `get-route-engine-information` every 5 s:

| Step | Time (UTC) | Samples | Idle mean / median / lowest | Reads |
| --- | --- | --- | --- | --- |
| Settle, no reads | 04:18:20–04:19:11 | 11 | 75.2 / 75 / 73 | — |
| One operator, unfiltered | 04:19:11–04:21:42 | 30 | 57.8 / 55 / 30 | 19: summary median 0.32 s; list of 21 to 35 rows, median **2.47 s**, max 9.59 s |
| One operator, `dport=9001` | 04:21:43–04:24:13 | 30 | 68.0 / 71 / 40 | 26: summary 0.32 s; list of 0 rows 0.35 s |
| Four operators, unfiltered | 04:24:16–04:25:20 | 13 | **22.0 / 19 / 0** | 26: list median **5.13 s**, max 8.76 s; one read failed |

- Four operators: idle 1, 1, 3 and 4 in four of the 13 samples, then 0 at 04:25:20, which aborted the run at once (plan section 5, "idle 0 on any sample"). One-minute idle fell to 24. User time rose to 62 % and interrupt to 18 %.
- The canary's `show version` took 4.61 s at 04:25:16, against 1.05 to 1.41 s before; the abort limit is 5 s. `show route summary` stayed at or below 0.59 s. The ping lost 0 of 609, with median 1.15 ms, 95th percentile 14.4 ms and max 24.3 ms.
- One read in the four-operator step failed with an error from the device: `usp_ipc_client_recv_ 1277: ipc_pipe_read fails! error:Connection reset by peer(54)`. It is not in the device's `messages` log. The other 25 answered.
- Data-plane CPU stayed 0 throughout; the `outbound-ssh` connection stayed up; the alarm count stayed 2.
- The device's `messages` log for the window has no `KERNEL`, `chassisd` or `mgd` errors. It shows an IDP scheduled signature update at about 04:23:39 to 04:23:49 UTC (no new version), half a minute before the four-operator step, and `nstraced` trace-rotation lines that run all through the log since 5 December.
- Recovery: at 04:25:47 UTC five-second idle was back at 79 (one-minute 55).

## What this says (inferred, one short run)

- **The list read is the cost, and it does not depend on table size here.** A list of about 30 rows took a median 2.5 s, as in [phase 1](../2026-12-06-srx4100-re-load-phase1/README.md) (2.6 s). A list of 0 rows took 0.35 s. The summary costs about 0.3 s whatever the filter.
- **J-Wicket's default allows enough readers to saturate this routing engine with an almost empty table.** Four operators is the default `max_sessions`. Each operator's cycle was about 10 s (a read of about 5.5 s under contention, then the 5 s wait), about half of it in the list, so about two lists were in flight at any moment; on a routing engine with two CPUs that took idle to 0. J-Wicket's per-operator floors do not bound the total; that is the daemon-wide single list slot of [ADR 0016](../../adr/0016-reads-back-off-under-routing-engine-load.md) (one session list in flight for the whole daemon, at every level), accepted and not built.
- Not shown: whether J-Wicket's own daemon, reading over loopback NETCONF, costs the same as these remote sessions; and whether the IDP update added to the load.

## Not covered

- Every size above 0, the direct pulls at 10k and 20k, and the filtered and four-operator steps at any real table size: the run stopped before them.
- J-Wicket in the loop (sign-in, floors, the 5,000 refusal through the API, AC-004-02): needs the operator accounts' passwords.
- Repeatability: one run.
