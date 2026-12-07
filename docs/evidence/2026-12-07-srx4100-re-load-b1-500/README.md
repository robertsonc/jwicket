# SRX4100 routing-engine load: B1 at about 500 rows, 2026-12-07

**Result: B1 passes at about 500 to 560 rows on both parts, in two runs. Owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)).** The [repeat run](#repeat-run-with-the-ping-canary-1743-to-1813-utc) added the management ping the first run lacked.

Sixteen unfiltered lists of 505 to 561 rows took 9.8 to 17.7 s, median 14.2 s. None reached B1's 20 s limit ([governance, Q-LOAD-04](../../governance.md#q-load-04-read-pressure-back-off), D24 follow-up).

One operator listing at that size added about 12 to 13 points of routing-engine busy, inside B1's 15.

This is the measured size the [plan's](../../test-plans/srx4100-re-load.md) section 7 asks for before the cap comes down from 1,000. The B1 run at the 1,000 cap ([robertsonc/jwicket#49](https://github.com/robertsonc/jwicket/pull/49)) failed on time: median 20.8 s, max 28.6 s, 8 of 11 lists over 20 s.

## Setup

- **Device, release, account and rig:** as in [phase 2](../2026-12-07-srx4100-re-load-phase2/README.md). The rig policy re-added for the run at the cap (14:09:41 UTC) was still in place, so this run needed no device commit.
- **Go:** the owner, in chat on 2026-12-07: "Go for it", in answer to the proposal of a run at about 480 generated sessions.
- **Runner:** [`tools/lab/re_load_phase2.py`](../../../tools/lab/re_load_phase2.py) `--emulate --no-four --sizes 0,480 --step 300 --hold 900`. Each size had 15 minutes:
  1. settle 60 s;
  2. one operator unfiltered for 300 s;
  3. one operator filtered to `dport=9001` for 300 s;
  4. no reads for the rest.
- **Why 480:** the earlier lists put 20 s at roughly 500 to 600 rows (**inferred**). 480 generated sessions plus the device's own put matching at about 500 to 650.
- **Emulated reads:** as in phase 2. J-Wicket's Sessions read goes over NETCONF as the `jwicket` key account, with the cap and gauge rules and a 5 s wait after each answer. There is no client timeout, so every list shows its full time. The runner applied the 1,000 cap, so no read was refused.
- **Canary:** `show version`, `show route summary`, the alarm count and `outbound-ssh`, as in phase 2. **The separate management ping was not run this time** (deviation).

## The run (16:13:25 to 16:43:26 UTC, no abort)

Five-second idle (`cpu-idle`), and one-minute idle (`cpu-idle1`) means:

| Step | Time (UTC) | Samples | Five-second idle mean / median / lowest | One-minute mean | Reads |
| --- | --- | --- | --- | --- | --- |
| Size 0, settle | 16:13:25–16:14:27 | 13 | 72.4 / 75 / 50 | 73.3 | — |
| Size 0, one operator unfiltered | 16:14:27–16:19:27 | 60 | 57.3 / 56 / 22 | 58.7 | 38: lists of 18 to 70 rows, median 2.72 s, max 7.97 s |
| Size 0, filtered | 16:19:28–16:24:28 | 60 | 69.1 / 72 / 34 | 68.0 | 52: 0 rows, median 0.71 s |
| **Size 0, no reads** | 16:24:28–16:28:25 | 47 | **72.9** / 75 / 50 | 72.5 | — |
| 480, settle (includes the ramp) | 16:28:25–16:29:48 | 17 | 69.4 / 71 / 46 | 70.4 | — |
| **480, one operator unfiltered** | 16:29:48–16:34:48 | 60 | **60.0** / 64 / 16 | **60.9** | 16 lists |
| 480, filtered | 16:34:48–16:39:49 | 60 | 66.3 / 69 / 23 | 65.7 | 37: 100 rows, median 2.20 s, max 15.46 s |
| **480, no reads** | 16:39:49–16:43:26 | 43 | **72.4** / 74 / 32 | 71.5 | — |

All 480 generated sessions were valid 21 s after the generator was set (16:28:47), and still at the end of the size.

**The sixteen lists at 480** had 505 to 561 rows each, at matching counts of 528 to 652. Times in order, end to end (summary plus list):

14.9, 12.2, 15.2, 14.5, 13.9, 15.6, 13.3, 15.5, 16.4, 13.6, 16.2, 11.0, 9.8, 12.8, 10.5 and 17.7 s

So the median was 14.2 s, the maximum 17.7 s, and **none was over 20 s**. The worst list was 1.25 times the median, against 1.4 at the cap.

**B1, busy part.** With one operator listing at 480, five-second idle averaged 60.0 and one-minute idle 60.9.

| Compared with | Its idle (five-second / one-minute) | Added busy |
| --- | --- | --- |
| No-read stretch at 480 in this run | 72.4 / 71.5 | about 11 to 12 points |
| No-read stretch at size 0 in this run | 72.9 / 72.5 | about 12 to 13 points |

Both are under 15. That is more than the 8 to 9 points measured at the cap. In both runs a list was in flight for about three quarters of the five minutes. The difference is most likely run-to-run spread, not a property of the size (**inferred**; one run each).

**Canary and device:**
- `show version` took a median 1.18 s, max 2.27 s. `show route summary` took a median 0.49 s, max 1.03 s. Every canary command exited 0.
- `outbound-ssh` stayed up, and the alarm count stayed at 2, the license baseline, throughout.
- The device's `messages` log has no `KERNEL`, `chassisd`, `usp_ipc` or `UI_CHILD_EXITED` line in the window. The `uspinfo` exit seen at the end of the run at the cap did not recur.
- The generator went to 0 at 16:43:26. Afterwards the routing engine read 71 to 72 % idle on the one-minute figures, with the 480 sessions ageing out.

## What this says

- **B1 passes on the SRX4100 at about 500 to 560 rows**, on both its time limit and its busy budget, with one operator. Every list measured here, up to 561 rows and 652 matching, finished in under 18 s.
- **A cap of 500** would sit inside the measured range: any list the guard allows would be no larger than those measured. A value up to about 550 is also covered by these lists, with less margin. Choosing the value is the owner's decision. The change goes in a pull request that cites this record and the run at the cap.
- **Time, not CPU, sets the cap on this device.** Busy passed at both 500 and 1,000. The time limit failed at 1,000 and passed here.

## Not covered

- The management ping in the first run (the repeat run covers it).
- B2 (four operators at the cap): it waits for the single list slot.
- J-Wicket in the loop: this needs the `jw-ro`/`jw-su` passwords changed, or new accounts.
- Sizes between about 560 and 940 rows.
- Repeatability beyond two runs.

## Repeat run with the ping canary (17:43 to 18:13 UTC)

The owner asked for a repeat with the management ping, "rerun with ping to close the gap". It was the same runner and flags, with a ping every second from the desk for the whole run. There was no abort.

| Step | Five-second idle mean / median / lowest | One-minute mean | Reads |
| --- | --- | --- | --- |
| Size 0, one operator unfiltered | 57.4 / 54.5 / 32 | 58.7 | 38: lists of 19 to 80 rows, median 2.80 s |
| Size 0, filtered | 69.0 / 72 / 24 | 68.0 | 53: 0 rows, median 0.68 s |
| **Size 0, no reads** | **72.4** / 74 / 49 | 72.3 | — |
| **480, one operator unfiltered** | **60.5** / 63 / 35 | **61.4** | 17 lists |
| 480, filtered | 65.9 / 67 / 47 | 65.4 | 41: 40 lists of 100 rows, median 2.18 s; 1 error |
| **480, no reads** | **71.5** / 73 / 54 | 71.0 | — |

- **Time:** 17 lists of 503 to 541 rows (matching 521 to 636) took 8.7 to 17.9 s, median 14.05 s. None was over 20 s.
- **Busy:** about 11 to 12 points over the no-read stretches (five-second), about 10 to 11 (one-minute). That is inside 15 and agrees with the first run.
- **Ping:** 0 of 1,794 lost; median 1.01 ms, 95th percentile 11.5 ms, max 29.2 ms.
- **Canary:** `show version` median 1.11 s, max 1.50 s; `show route summary` max 0.65 s; alarms 2 and `outbound-ssh` up throughout.
- **One failed read.** At 18:08:38 UTC a filtered read at 480 returned an RPC error from the device: `usp_ipc_client_recv_ ... ipc_pipe_read fails! error:Connection reset by peer(54)`. The device logged `mgd: UI_CHILD_EXITED ... status 1, command '/usr/sbin/uspinfo'` at 12:42:06 device time, which is 18:08:36 UTC once the clock's 33.5 minute lead is taken off.
  - This is the third such exit in these runs, each while lists were loading the routing engine. At the 1,000 cap it broke the runner's CPU collector, and in phase 2's attempt 1 it came during the four-operator step.
  - This time it failed one session read. J-Wicket would show that poll as failed and read again at the next poll.
  - That the exits are caused by list load is **inferred**. They are rare: one failed call in about 100 reads here.
- **Cleanup:** the generator went to 0 at 18:13:52. The rig policy and address-book entries were then removed. The removal used `commit confirmed 5` at 18:14:4x UTC, then checks: ping 0 of 5 lost, `outbound-ssh` established, J-Wicket 200 on its port, idle 74, no `LAB-LOAD` lines. It was confirmed at 18:15:05. Afterwards `show | compare rollback 4`, against the state [phase 5](../2026-12-07-srx4100-re-load-phase5/README.md) left, was empty. The two license alarms cleared on the commit, as on every earlier commit.

## Raw

- `raw/repeat/`: the repeat run's samples, ping (desk local time, UTC−6) and runner output.
- `raw/samples.jsonl`: every routing-engine and SPU sample, read, canary, watch and count in the run.
- `raw/run-stdout.txt`: the runner's console output.
- Redactions: admin account names are `ADMIN_A`/`ADMIN_B`, and the management address is `LAB_MGMT_IP`.
