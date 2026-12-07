# SRX4100 routing-engine load: B1 at the 1,000 cap, 2026-12-07

**Result: B1 fails at 1,000 on its time limit, and the busy part is within budget. Owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)); one run.**

A list of 944 to 979 rows, the most J-Wicket's 1,000 cap allowed in this run, took 16.1 to 28.6 s, median 20.8 s. Eight of the eleven lists ran past B1's 20 s limit ([governance, Q-LOAD-04](../../governance.md#q-load-04-read-pressure-back-off), D24 follow-up).

One operator listing at that size added about 8 to 9 points of routing-engine busy, inside B1's 15.

By the [plan's](../../test-plans/srx4100-re-load.md) section 7 the cap should come down to the largest size that passes. No size between about 75 rows and about 950 has been measured.

## Setup

- **Device, release, account and rig:** as in [phase 2](../2026-12-07-srx4100-re-load-phase2/README.md).
- **Rig policy re-added for this run.** [Phase 5](../2026-12-07-srx4100-re-load-phase5/README.md) had removed it. It went back with the identical diff (two address-book entries, one policy), committed with `commit confirmed 5` at 14:09 UTC and confirmed at 14:09:41 after the ping, `outbound-ssh` and J-Wicket's port checked clean. It is still in place.
- **Go:** the owner, in chat on 2026-12-07: "Merge it, then run the test".
- **Runner:** [`tools/lab/re_load_phase2.py`](../../../tools/lab/re_load_phase2.py) `--emulate --no-four --sizes 0,920 --step 300 --hold 900`. Each size had 15 minutes:
  1. settle 60 s;
  2. one operator unfiltered for 300 s;
  3. one operator filtered to `dport=9001` for 300 s;
  4. no reads for the rest.
- **Why 920:** generated sessions plus the device's own 20 to 160 put the match count just under 1,000, so J-Wicket's guard would allow the list.
- **Emulated reads:** as in phase 2. J-Wicket's Sessions read goes over NETCONF as the `jwicket` key account, with the cap and gauge rules and a 5 s wait after each answer. There is no client timeout, so every list shows its full time.
- **Canary:** as in phase 2.

## Abort 1 (14:09:51 to 14:10:59 UTC, no load)

- The confirming commit cleared the two minor license alarms (Juniper AV and IDP-SIG about to expire). They came back at 14:10:34 UTC, 53 s after the commit.
- The runner had taken 0 as its baseline at 14:09:55, so its "alarms rose" check stopped the run in the size-0 settle.
- The same two alarms followed the rig's first commit (2026-12-06) and phase 5's cleanup commit, so this is the device's license re-check on commit, not load (**inferred**).
- The owner chose to rerun from the steady 2-alarm baseline.
- Raw files: `raw/abort1/`.

## The run (14:11:35 to 14:36:52 UTC)

Five-second idle (`cpu-idle`), and one-minute idle (`cpu-idle1`) means:

| Step | Time (UTC) | Samples | Five-second idle mean / median / lowest | One-minute mean | Reads |
| --- | --- | --- | --- | --- | --- |
| Size 0, settle | 14:11:35–14:12:36 | 13 | 71.2 / 74 / 48 | 69.2 | — |
| Size 0, one operator unfiltered | 14:12:36–14:17:36 | 60 | 56.6 / 54.5 / 18 | 58.2 | 38: lists of 18 to 75 rows, median 2.55 s, max 5.77 s |
| Size 0, filtered | 14:17:37–14:22:37 | 60 | 69.0 / 71 / 30 | 67.7 | 52: 0 rows, 0.35 s |
| **Size 0, no reads** | 14:22:37–14:26:35 | 47 | **72.1** / 74 / 48 | 71.7 | — |
| 920, settle (includes the ramp) | 14:26:35–14:27:58 | 17 | 67.9 / 73 / 40 | 69.5 | — |
| **920, one operator unfiltered** | 14:27:58–14:33:21 | 64 | **63.1** / 67 / 26 | **63.5** | 16 reads: 11 lists, 5 refused |
| 920, filtered | 14:33:22–14:36:50 | 41 | 64.4 / 67 / 35 | 64.7 | 29: 100 rows, median 1.57 s, max 3.63 s |

**The eleven lists at the cap** had 944 to 979 rows each, at matching counts of 963 to 996. Times in order:

19.3, 19.9, 24.4, 28.6, 20.2, 20.8, 28.3, 16.1, 21.7, 20.1 and 23.7 s

So the median was 20.8 s, the maximum 28.6 s, and **8 of 11 were over 20 s**. The other five reads were refused because the device's own traffic pushed matching to 1,036 to 1,078. Each refused read cost one summary of about 0.33 s.

**B1, busy part.** With one operator listing at the cap, five-second idle averaged 63.1 and one-minute idle 63.5.

| Compared with | Its idle | Added busy |
| --- | --- | --- |
| No-read stretch at size 0 in this run | 72.1 / 71.7 | about 9 points |
| Phase 2's no-read stretch at 1k | 71.4 | about 8 points |

The run stopped before its own no-read stretch at 920. Both figures are under 15 points.

**Abort 2** came at 14:36:52, at the end of the 920 filtered step. The runner's routing-engine and SPU collector got a malformed reply to `get-performance-summary-information` and stopped the run, as its "collector read failed" rule says. PyEZ also warned "An unknown exception occurred".

At 14:36:44 UTC the device logged `mgd: UI_CHILD_EXITED: ... status 1, command '/usr/sbin/uspinfo'`, the helper behind that RPC. The same line was logged during attempt 1's four-operator step (04:24:13 UTC). Both times a session list was loading the routing engine. That they are linked is **inferred**.

The generator went to 0 at 14:36:52, and at 14:37 five-second idle was 79. This run's own no-read stretch at 920 was not recorded.

**Canary:**
- The ping lost 0 of 1,513: median 0.89 ms, 95th percentile 13.4 ms, max 26.5 ms.
- `show version` took a median 1.17 s, max 1.68 s. `show route summary` took at most 0.93 s.
- `outbound-ssh` stayed up, and the alarm count stayed at 2.
- The `messages` log has no `KERNEL`, `chassisd` or `mgd` errors besides the `uspinfo` line.

## What this says

- **B1 at 1,000 on the SRX4100:** the busy part passes (about 8 to 9 points against 15), and the time part fails. A list at the cap takes about 20 s at the median and up to 29 s.
- **Where 20 s falls.** Fitting this run's lists to phase 2's gives about 2 s plus about 19 to 22 ms a row (**inferred**, a straight line through few points). The worst list ran about 1.4 times the median.
  - A worst case under 20 s means a median under about 14 s, which is roughly **500 to 600 rows**.
  - That is an estimate. The plan wants a measured size before the cap changes again, so the next step is a run at about 500.
- **The refused reads show the cap working near its edge.** The device's own background traffic is enough to move a table across the cap from one poll to the next. Each refusal costs one summary, and the browser then shows "too many to list".

## Not covered

- A measured size that passes B1's time limit.
- The no-read stretch at 920, lost to abort 2.
- B2 (four operators at the cap): it waits for the single list slot.
- J-Wicket in the loop: this needs the `jw-ro`/`jw-su` passwords changed, or new accounts.
- Repeatability: one run.

## Raw

- `raw/samples.jsonl`, `raw/ping-mgmt.raw.txt` and `raw/run-stdout.txt`: the run.
- `raw/abort1/`: the first attempt.
- Redactions: admin account names are `ADMIN_A`/`ADMIN_B`, the management address is `LAB_MGMT_IP`, and the scratch path is `SCRATCH`. Ping times are desk local time (UTC−6).
