# J-Wicket Phase 1 (PR 162) performance validation on vSRX and SRX4100

Run dates: 14 December 2026, 03:03 to 09:03 UTC and 20:20 to 21:47 UTC (vSRX), and 14 December 21:50 UTC to 15 December 02:20 UTC (SRX4100). A follow-up interval test ran on the SRX4100 on 15 December, 03:07 to 04:54 UTC (§13). Status: the operator's full report, filed as supporting material for the [evidence record](../README.md). Its live figures are operator-reported and haven't been independently rerun. It isn't a certification; any qualification decision is the lab owner's.

**How RE busy is summarised.** Every RE busy figure is the mean of the 5-second samples in the window, both endpoints included, with the median alongside where it helps. "Added" means the window's mean minus the same node's no-browser baseline mean. An earlier draft used medians. Medians understate load that arrives in bursts: at a 30 s interval the median moved 3.5 points while the mean moved 10.5 (§13).

## 1. Executive summary and verdict

The run had two parts:

- **vSRX:** tests A to F on dev9 (`direct1`), plus a dev8 control on `direct2` running the build before PR 162.
- **SRX4100:** the lab SRX4100, dev9 only, under a generated load of 370 to 480 UDP flows.

The SRX4100 measurements are informal B1 evidence. They used a read-only CLI sampler instead of the B1 collector (§3).

**Verdict.** The vSRX comparison found no clear load regression. On the SRX4100, dev9 exceeded the B1 device-cost budget at the five-second default. The follow-up met an abort criterion and polling continued. Neither run qualifies B1.

**Phase 1 against dev8 (vSRX, same traffic, same tests):**

- **Similar vSRX device cost in Zone pairs.** Added mean RE busy was 46.7 to 47.4 points on dev9 in A to C and 47.5 to 47.6 on dev8 in the Zone pairs tests (B8, C8). The dev8 Sessions window (A8) included about two minutes of rising load and averaged 43.4 (§4). The builds ran on separate nodes at different times.
- **Faster reads on dev9.** About 1 s faster: median 22.95 s, against 23.90 s on dev8.
- **#161, Zone pairs rates:** rates appear on dev9 and are accurate to within 0.25 %. On dev8 they never appeared ("390 of 390 awaiting a second sample").
- **#144, duplicate rendering:** PASS (live and offline).
- **#160, shared reads:** PASS live. Two windows got the same device read 21 times out of 21. The RPC count was the same as with one window: 22 list and 22 summary RPCs.
  - Adverse: the two windows got 44 HTTP 429 responses against 42 successful reads.
- **Parser speed-up:** PASS offline, 3.14× and 3.18×.

**SRX4100 against B1:**

- All timed SRX4100 lists finished within 20 s. D had no browser timings.
  - unfiltered median 8.1 to 9.2 s, maximum 15.8 s;
  - filtered median 2.3 s.
- **Device cost: FAIL (informal).** Every polling test exceeded the 15-point budget on mean RE busy:
  - +31.0 to +33.8 points for A to C (one window, unfiltered);
  - +37.6 for D (two windows);
  - +17.0 for E (device-side filter).

  With polling paused (F), the added cost was zero.
- **Two windows coincided with higher SRX4100 load (+37.6 against +33.8) and more reads.** The device log shows 49 list RPCs in D against 42 in A. Without D browser traces the number of joined requests is unknown. On the vSRX the RPC count stayed the same.
- **Attribution remains open.** The SRX4100 ran dev9 only. Similar costs on two vSRX builds cannot establish what Phase 1 changed on hardware.
- **The 500-row cap.** At 533 sessions J-Wicket refused the unfiltered list, as designed. Its count-only reads in that state added about 1 point. In the follow-up it also refused intermittently with only about 400 rows to list, most likely because its count includes invalidated sessions (defect 19, inferred).

**Follow-up interval test, SRX4100 (§13):**

- **Each unfiltered read costs the same at every interval.** About 425 to 460 point-seconds of RE time per list read at 5, 10 and 30 s; a 100-row filtered read costs about 121.
- **Added busy** was +32.4 at 5 s, +22.7 at 10 s, +10.5 at 30 s and +9.7 for the 100-row filter at 10 s. The repeat at 5 s (U5b) includes data after a mandatory stop was missed (§13).
- **While a read is in flight the RE runs about 52 to 56 points busier,** whatever the row count. Added busy is that figure times the share of time a read is in flight.
- **Where it goes at 5 s:** J-Wicket's own process 13.7 points, sshd 3.2 (NETCONF runs over SSH to the box's own loopback), mgd 3.2, and 12.3 not attributed to any sampled process.
- **A longer wait works at today's row count;** 30 s or a 100-row filter came in under 15 points. A wait of three times the last read is predicted to hold about 13.5 points at any read time (not yet tested).

**Safety:**

- The operator reported no monitored abort on vSRX or in the initial SRX4100 run ending at 02:20 UTC. The initial SRX4100 series peaked at 97 % busy.
- **Correction for the 15 December follow-up.** U5b reached 100 % RE busy at 04:43:39 UTC. That single zero-idle sample met an immediate abort criterion. Polling continued (§13).
- On the SRX4100:
  - RE busy reached 90 % or more only in single 5-second samples, never two in a row, in both runs;
  - the worst timed `show version` was 2.71 s initially and 3.47 s in the follow-up, both within the 5 s limit.
  - ping recorded 16,154 replies to 16,154 requests, and 6,332 of 6,332 in the follow-up;
  - outbound-ssh stayed established;
  - the only alarms were the two pre-existing license alarms.
- The rig was removed after each run. Both times the configuration matched the pre-test commit, and the compare against it was empty.

## 2. Hardware and software

| Item | vSRX | SRX4100 |
| --- | --- | --- |
| Devices | 2 × vSRX in containerlab on a shared lab host: `direct1` under test, `direct2` as control and later the dev8 test node | 1 × SRX4100, lab-dedicated |
| Junos | 24.4R2.21 on both | 25.2R1-S1.4 |
| J-Wicket | `0.1.0.dev9` on direct1 (contains PR 162, merge 1364909). `0.1.0.dev8` on direct2. | `0.1.0.dev9`, installed 13 December 2026 |
| Backend | NETCONF, on-box, routing instance `mgmt_junos` | NETCONF, on-box |
| Flow sessions | 455 to 466 on each node | 370 to 480 generated UDP flows plus 30 to 90 background sessions. The unfiltered table listed 425 to 460 rows. |
| Browser | Chrome on macOS: one visible tab; two visible windows for D | Same |

Offline benchmarks ran on an Apple M2 Max with Python 3.9.6 and lxml 4.9.3. Stdlib cross-checks used Python 3.12 and 3.13.

## 3. Method and deviations

### vSRX

**Traffic:**

- **UDP flows:**
  - 380 client to server, each sending 1 packet every 20 s; 100 of them go to port 9001;
  - 50 to DNS in the DMZ;
  - 20 from the DMZ to NTP on the server side.
- **TCP:** four iperf3 streams at 50 to 400 kbit/s, one of them in reverse.
- **HTTP:** a curl request every 1.5 s, to create session churn.

**Device collector** (`re_load_collector.py`, the same on both nodes for the whole run):

- RE and SPU counters every 5 s;
- process samples about every 30 s;
- a timed CLI `show version` every 60 s;
- a management ping.

The collector's own load is included in the baseline. A device-side RPC log recorded each J-Wicket NETCONF RPC.

**Browser:** an observe-only script recorded:

- every API call: start, end, status, bytes and `meta`;
- mutation records on the Zone pairs section;
- long tasks;
- JS heap and DOM node count every 10 s;
- visibility changes.

**Windows** (all UTC, each about 10 minutes):

| Window | Node, build | Time | What ran |
| --- | --- | --- | --- |
| Baseline | direct1, dev9 | 03:05 to 03:15 | No browser |
| A | direct1, dev9 | 05:27 to 05:37 | Sessions table |
| B | direct1, dev9 | 05:38 to 05:48 | Zone pairs matrix |
| C | direct1, dev9 | 05:49 to 05:59 | Zone pairs detail, with host and application drill-down and page 2 |
| E | direct1, dev9 | 06:00 to 06:10 | Device-side filter `dport 9001` |
| F | direct1, dev9 | 06:10 to 06:20 | Idle |
| Idle check | direct1, dev9 | 07:00 to 08:00 | Extra idle hour |
| D | direct1, dev9 | 20:21:42 to 20:31:45 | Two visible windows, Sessions table |
| A8 | direct2, dev8 | 21:15:38 to 21:25:42 | Sessions table |
| B8 | direct2, dev8 | 21:25:42 to 21:35:50 | Zone pairs matrix |
| C8 | direct2, dev8 | 21:36:49 to 21:47:00 | Zone pairs detail, drill-down to host, application and page 2 |

During the dev8 tests, direct1 had no browser open and served as the control.

### SRX4100

**Load:** a lab generator sent UDP flows, one packet every 20 s, from a generator to a sink on lab-only segments. A temporary policy and two address-book entries permitted them. The owner approved adding this rig for the run, about 500 sessions, and removing it afterwards.

- The rig went in with `commit confirmed 5`, checks, then confirm.
- It came out the same way.
- `show configuration | compare` against the pre-test commit is empty.

**Device sampler** (read-only, one long-lived CLI session over SSH):

- RE utilisation every 5 s;
- every 30 s: SPU, session count, process table (J-Wicket and mgd), outbound-ssh state and alarms;
- a timed `show version` every 60 s, over a separate SSH session;
- a management ping every 1 s from the workstation.

**Browser:** the same observe-only script as on the vSRX.

**Windows** (UTC; every added RE figure is relative to the baseline mean of 28.94 %, median 27 %):

| Window | Time | What ran | Generated flows |
| --- | --- | --- | --- |
| Baseline | 22:05 to 22:55 | Load on, no browser | 480 |
| Refused | 23:32:36 to 23:34:51 | Sessions table over the 500-row cap | 480 (533 sessions) |
| A | 23:36:58 to 23:47:17 | Sessions table, unfiltered, 5 s | 400 |
| B | 23:47:38 to 23:57:26 | Zone pairs matrix | 400 |
| C | 00:00:20 to 00:10:10 | Zone pairs detail: inet-sim-1 → inet-sim-2, host, application `Unidentified`, page 2 | 370 |
| E | 00:10:42 to 00:20:33 | Device-side filter `dport:9001`, 100 rows | 370 |
| F | 00:40 to 01:20 | Idle; J-Wicket paused itself at 00:25 | 370 |
| D | 02:06:50 to 02:16:50 | Two visible windows, Sessions table | 370 |

### Deviations, all disclosed

**vSRX:**

1. **Hidden tab.** Earlier attempts at A (A to A4) were void because the tab became hidden and J-Wicket paused polling. A display-sleep hold fixed this. Only A5, fully visible, is reported as A.
2. **My own 403 in B.** One 403 during B came from my own probe, which had no CSRF header. It isn't an application defect.
3. **Idle pause at the end of B.** J-Wicket's 10-minute idle pause hit at 05:48:24, right at the end of B.
4. **Late through-device canary.** It started at about 06:11, so A to E had only the management ping and the CLI canary. Afterwards it recorded 54,389 replies on each pair, with no loss, at about 0.5 ms.
5. **Heap growth in B and C is confounded.** My instrumentation buffered data during those windows; that buffer was trimmed at 05:59:40.
6. **dev8 C restarted.** My first C8 attempt clicked a table row by mistake, which applied the device filter `src:<lab-client>` and then a suggested browser filter. I cleared both and restarted C8 at 21:36:49. Only the restarted window is reported.
7. **Not run:** most of the §7 regression sweep. Browser console errors weren't captured, because console tracking started after the page loaded.
8. **No per-stage timing.** dev9 exposes none, so §8 is partly inferred.

**SRX4100:**

9. **Not the B1 collector.** `re_load_collector.py` needs PyEZ, which wasn't available on the workstation. No key available to the lab host was accepted by the SRX4100. A read-only CLI sampler (above) replaced it. Consequences:
   - RE utilisation is Junos's 5-second figure, as before;
   - process samples are 30-second snapshots and too coarse to attribute load (§6); the follow-up test attributed it from cumulative CPU time instead (§13);
   - no RPC log was configured. Afterwards it turned out the device's existing `interactive-commands` log records every NETCONF RPC (`UI_NETCONF_CMD`), and its rotated files still covered this run, so the per-window RPC counts in §4 come from there.
10. **Load lowered twice.** At 480 flows the box held 533 sessions, which is over J-Wicket's 500-row cap, so the unfiltered table refused. I lowered the generator to 400 flows before A and to 370 before C, as background sessions grew. Both changes are within the owner's approval of about 500.
11. **C first attempt void.** A scripted click hit a table row instead of the host chip and applied the device filter `src:198.51.100.100`. Two scripted waits then timed out. I cleared the filter and restarted C at 00:00:20. Only that window is reported.
12. **F wasn't attended.** The owner was away from 00:20 to about 02:00. After E I cleared the filter, so the unfiltered table polled until the tab paused itself at 00:25 and stayed paused, so 00:40 to 01:20 is a clean idle window. The device session had expired by 01:22 (HTTP 401), so the owner signed in again for D.
13. **D browser data is partial.** Dragging the second tab into its own window took both tabs out of my browser automation, so neither window's read timings are available for D. D is reported from device data only. The owner clicked both windows at about 02:12 and 02:14, so neither paused.
14. **Clock offset.** The SRX4100's clock runs 33 min 55 s ahead of UTC. Figures quoted during the run used 33 min 30 s, so window medians in this report differ from those by up to 1.5 points.
15. **No dev8 on the SRX4100.** Phase 1's before-and-after comparison is vSRX-only.
16. **Long pre-test gap.** The baseline ran with the load on; the browser sign-in came about 40 minutes after it ended. RE busy from 22:55 to 23:30 stayed at the baseline level: a mean of 27.93 % over 419 samples (figure 5).

## 4. Results compared with history

### vSRX

| Window | Read duration, median (p95 / max) | Time between completed reads, median (p95) | RE busy, mean / median (p95 / max) | Added RE busy, mean | J-Wicket CPU, median (max) | J-Wicket memory (RES), median | mgd CPU | Timed `show version`, median (max) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline | — | — | 9.3 / 9 % (10 / 10) | — | 0 % | 31 MB | 0.1 % | 0.49 s (0.71) |
| A | 22.95 s (23.71 / 23.90), n=22 | 28.0 s (28.8) | 56.8 / 57 % (59 / 60) | +47.4 | 37.7 % (46.7) | 93 MB | 1.3 % | 0.49 s (3.42) |
| B | 23.16 s (23.93 / 24.21), n=21 | 28.2 s (29.0) | 56.8 / 57 % (60 / 61) | +47.4 | 40.4 % (52.4) | 73 MB | 1.4 % | 0.63 s (1.58) |
| C | 23.12 s (24.10 / 24.19), n=21 | 28.1 s (29.1) | 56.1 / 56.5 % (59 / 60) | +46.7 | 41.2 % (50.0) | 75 MB | 1.5 % | 0.55 s (3.22) |
| D, window 1 | 3.37 s (23.73 / 23.79), n=21 | 28.5 s (max 28.9) | 55.4 / 56 % (59 / 60) | +46.1 | about 34 % + 9 % | 80 MB | — | no failures |
| D, window 2 | 23.08 s (23.67 / 23.88), n=21 | 28.5 s (max 28.9) | (same device) | | | | | |
| E | 6.32 s (7.17 / 7.30), n=53 | 11.3 s (12.2) | 50.4 / 50 % (53 / 54) | +41.1 | 29.9 % (39.9) | 93 MB | 1.2 % | 0.61 s (3.39) |
| F, last 5 min | — | — | 9.5 / 10 % | +0.2 | 0 % | 76 MB | 0 % | 0.51 s (0.72) |
| Idle check | — | — | 9.3 / 9 % (10 / 11) | 0.0 | 0 % | 68 MB | 0.1 % | 0.50 s (0.71) |

D window 1 shows a 3.37 s median because most of its reads joined a read that window 2 had already started.

The RE figures come from the collector's 5-second series: the [morning series](data/re_busy_series.json) for A to F and the idle check, and the [evening series](data/re_busy_series_evening.json) for D and the dev8 windows. Morning windows are compared with the 03:05 to 03:15 baseline (9.33 %); evening windows with the same node's 19:00 to 20:00 no-browser hour (direct1 9.26 %, direct2 9.40 %). The C median and p95 recomputed from the series are half a point and one point below the figures in the running log.

**dev8 on direct2:**

| Window | Read duration, median (p95 / max) | Time between completed reads, median | RE busy, mean / median (p95) | Added RE busy, mean | J-Wicket CPU | J-Wicket RES | Device RPCs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A8 | 23.90 s (24.98 / 25.18), n=21 | 29.0 s | 52.8 / 55 % (58) | +43.4 | 19 % + 5 % | 65 MB | 21 list + 21 summary |
| B8 | 23.87 s (24.50 / 24.50), n=20 | 28.9 s | 56.9 / 57 % (60) | +47.5 | 32 % + 9 % | 124 MB | 44 |
| C8 | 23.62 s (24.56 / 24.68), n=22 | 28.6 s | 57.0 / 57 % (60) | +47.6 | 32 % + 9 % | 73 MB | 42 |

"+" separates the two J-Wicket threads seen in the process table.

A8's lower mean isn't a difference between builds. Its window began as polling started, and the RE counter climbed from 22 % to 55 % over its first 2 minutes. dev9's A began with polling already running. Leaving out the first minute of each, A8 averages 54.4 % and dev9's A 56.7 %, and the counter was still climbing in A8's second minute. B8 and C8 match dev9's B and C within a point.

In every vSRX window, on both nodes:

- memory utilisation stayed at 65 to 68 %;
- SPU stayed at 0 to 1 %;
- the collector recorded 0 aborts;
- the management ping lost nothing.

The control node stayed at 9 to 10 % RE busy throughout.

Device RPC log:

- **A:** 22 session-list RPCs and 22 summary RPCs, one pair per read.
- **D:** 22 list and 22 summary, the same as A with one window. The two windows shared every read.
- **E:** 108 filtered RPCs and 18 unfiltered summary RPCs over 53 reads. That isn't two lists per read. A filtered read sends a filtered summary (the count the guard checks) and then a filtered list, and both have the same RPC name; the unfiltered summaries feed the page's gauge, about every 30 s. The SRX4100's log separates the two filtered kinds (80 summaries and 80 lists in its E), so the vSRX's 108 is most likely 54 of each (inferred).

Responses:

- **Size:** about 650 KB for an unfiltered read and 142.5 KB for the filtered read.
- **Status:** all 200 apart from my 403, except in D. In D, window 1 got 32 HTTP 429s and window 2 got 12, all with `Retry-After: 2`.
- **Cache metadata:** in D, `meta.joined` and `meta.reused` appeared on 15 of window 1's reads and 6 of window 2's. They never appeared with one window, as expected.

### SRX4100

| Window | Rows | Read duration, median (p95 / max) | Time between completed reads, median (max) | RE busy, mean / median (p95 / max) | Added RE busy, mean (median) | List RPCs, device log | Busy ≥ 90 %: samples, longest run | Timed `show version` (max) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (load, no browser) | — | — | — | 28.9 / 27 % (38 / 62) | — | — | 0 | 1.42 s |
| Refused (533 sessions) | 0, count only | 0.36 s, n=25 | 5.4 s | 29.9 / 29 % (34 / 41) | +1.0 (+2) | 0, with 26 count-only summaries | 0 | 1.16 s |
| A | 425 to 435 | 9.23 s (12.91 / 15.45), n=44 | 14.2 s (19.6) | 62.8 / 64 % (91 / 95) | +33.8 (+37) | 42 | 9, 1 | 1.85 s |
| B | 435 to 460 | 8.56 s (10.94 / 15.81), n=45 | 13.8 s (20.8) | 60.0 / 58 % (89 / 94) | +31.0 (+31) | 40 | 5, 1 | 2.71 s |
| C | 370 in the pair | 8.09 s (10.72 / 12.46), n=45 | 13.1 s (17.5) | 61.3 / 60.5 % (90 / 95) | +32.4 (+33.5) | 44 | 9, 1 | 2.38 s |
| D (two windows) | about 440 | not available | not available | 66.5 / 71.5 % (89 / 93) | +37.6 (+44.5) | 49 | 6, 1 | 2.45 s |
| E (`dport:9001`) | 100 | 2.31 s (3.79 / 4.38), n=78 | 7.3 s (9.4) | 45.9 / 47 % (61 / 83) | +17.0 (+20) | 80 filtered | 0 | 2.27 s |
| F (paused) | — | — | — | 27.8 / 26 % (37 / 43) | −1.1 (−1) | 0 | 0 | 1.48 s |

The RPC counts come from the device's `interactive-commands` log, read after the run (deviation 9; [counts](data/srx4100_rpc_counts.txt)). Every window had a single NETCONF session. Each unfiltered read is one summary RPC (the count the 500-session guard checks) followed by one list RPC. Each filtered read in E is a filtered summary and a filtered list, plus an unfiltered summary for the page's gauge about every 35 s: 80 + 80 + 17 RPCs for 78 browser reads. This also explains defect 6 on the vSRX: a filtered count and a filtered list share the RPC name.

**Two windows (D) against one (A).** D made 49 list reads in 600 s and A made 42 in 619 s. Multiplying added mean busy by window duration and dividing by list count gives about 460 point-seconds per read in D and about 499 in A. The higher request frequency could account for the extra load. The [fixture test](../README.md#independent-fixture-checks) shows one possible cause. A retry after a 9.23 s read can miss the reuse window and start a new read. Missing browser traces prevent confirmation for D.

Across the whole SRX4100 run:

- the available polling traces showed no HTTP errors during measured windows. D lacked browser data and the login expired after F (§3).
- outbound-ssh stayed established at every 30-second check;
- the only alarms were the two pre-existing license alarms, which clear on each commit and return about 17 s later;
- ping recorded 16,154 replies to 16,154 requests, with a maximum of 33.2 ms;
- E listed 100 rows, which matches the device's own count of port-9001 sessions.

**Compared with SRX4100 history:**

| | History | This run |
| --- | --- | --- |
| Rows | about 500 | 425 to 435 |
| Median read | 14.2 s | 9.23 s |
| Max read | 17.7 s | 15.45 s |
| Added RE busy, mean | about 12 to 13 points | about 34 points |
| Reader | emulated NETCONF reader, off the box | J-Wicket, on the box |

The history and this run differ in where the reader runs. An on-box reader's own CPU counts as RE busy; an off-box reader's didn't, though the device's sshd and mgd work counts either way. The follow-up test measured the reader's part: at 5 s, J-Wicket's own process accounted for 13.7 of the 32.4 added points (§13). That covers about 14 of the roughly 21-point gap. The rest is unexplained: the build, the guard, the row count and the read time all differ between the two runs.

![RE busy, vSRX](figures/fig1-re-busy.png)

![RE busy, SRX4100](figures/fig5-srx4100-re-busy.png)

![Read durations, vSRX](figures/fig2-read-duration.png)

![Completed-read gap, vSRX](figures/fig3-read-gap.png)

## 5. Phase 1 objectives

| Objective | Live, vSRX | Live, SRX4100 | Offline | Overall |
| --- | --- | --- | --- | --- |
| #144: one Zone pairs rebuild per accepted poll | **PASS.** Matrix: 21 rebuilds for 21 polls. Detail: 25 rebuilds for 21 polls plus 4 drill-down clicks; the clicks weren't matched one by one to rebuilds. State survived every refresh. No leaked animation callbacks. One long task (107 ms). | No long tasks. Rebuilds weren't counted. **Adverse:** the drill-down state wasn't kept (§8, defect 15). | **PASS.** pre-162: 2 per poll; dev9: 1 per poll. Repo test passes. Adverse edge case: a poll that starts late can add 1 extra write (inferred). | **PASS** on the vSRX, with a minor edge case. The SRX4100 state loss needs triage. Script, layout and paint time weren't measured, so they are NOT TESTED. |
| #160: shared reads across two windows | **PASS.** `read_at` identical in both windows for 21 of 21 reads. Device RPCs: 22 list + 22 summary, the same as one window. **Adverse:** 44 HTTP 429s against 42 successful reads. | **INCONCLUSIVE.** D had 49 list RPCs against 42 in A and 3.74 points more mean RE busy. D had no browser trace to verify sharing. | **PASS** on 9 of 9 checks: joins up to 4.9 s; one list RPC per pair; same observation; `joined` flag only on the waiter; cache lifetime not extended; timeout after 5 s gives a proper 429. dev9 avoided 429s in 3 of 8 timing cases (12 of 32 runs). The 429 "pressure" reason is unimplemented. | **PASS on the vSRX, with an adverse 429 rate.** The SRX4100 sharing rate remains unknown (defect 13). |
| #161: Zone pairs rate accuracy | **PASS** for reads over 20 s. Error ≤ 0.05 % on packet rates and ≤ 0.24 % on bit rates over 19 intervals. dev8 showed no rates at all ("390 of 390 awaiting a second sample"). | **NEEDS RECONCILIATION.** Rates shown from the first read, but high: 20.77 pps with 400 flows (expected 20.0, +3.9 %) and 20.58 pps with 370 flows (expected 18.5, +11 %). | **PASS** for the PR claim (0/31 to 31/31). **FAIL** on counter reset and churn. Rates go unavailable when a cache hit comes from another tab. | **PASS on the vSRX, with adverse findings.** The SRX4100 rates read 4 to 11 % high and need reconciling (defect 18). |
| XML parser optimisation | On-box parse time NOT TESTED | NOT TESTED | **PASS**: 3.14× / 3.18×, linear scaling, identical output, same memory peak | **PASS** offline. Real-world impact is negligible next to the read time (§7). |
| End-to-end comparison | dev9 on direct1 and dev8 on direct2 had similar added mean RE busy in B and C. The dev9 medians were 0.5 to 0.95 s shorter in A to C. | NOT TESTED (no dev8) | Same-device comparison NOT TESTED |

## 6. RE CPU and memory trends

See figures 1, 5 and 6.

**vSRX:**

- **Load while polling:** RE busy rose to about 57 % within 2 minutes of starting unfiltered polling and held flat through A, B and C (means 56.1 to 56.8 %). With the device-side filter (E) it fell to 50.4 %. Two windows (D) cost the same as one: 55.4 %.
- **Same on dev8:** dev8 on direct2 averaged 56.9 and 57.0 % in B8 and C8, and 52.8 % in A8, whose window included the climb.
- **Recovery:** after polling stopped it returned to the 9 to 10 % baseline in about 2 to 3 minutes, which reflects the counter's smoothing.
- **Where the load comes from:** mostly J-Wicket's own process (cscript). Its CPU tracks the added busy, while mgd stays at 1 to 1.5 %.
- **Memory:**
  - J-Wicket's resident memory grew from 31 MB to a peak of 130 MB during A.
  - It settled at 76 MB at the end of F and 68 MB in the later idle hour. It wasn't returned to the pre-sign-in 31 MB.
  - dev8 showed the same pattern, peaking at 124 MB in B8.
  - System memory utilisation stayed between 65 and 68 %.
  - That pattern looks like allocator retention, not a leak, but this run can't prove which.

**SRX4100:**

- **Load while polling:** mean RE busy rose from 28.9 % to 60.0 to 62.8 % during A, B and C. It was very spiky: single 5-second samples ranged from about 25 % to 95 % (figure 5).
  - With the device-side filter (E) it fell to 45.9 %.
  - With two windows (D) it rose to 66.5 %.
  - With polling paused (F) it averaged 27.8 %, the same as the no-browser baseline.
- **Recovery:** when J-Wicket paused itself at 00:25:27, RE busy dropped to the baseline within about 10 s. Unfiltered polling continued from the end of E (00:20:33) until that pause, which is the busy stretch just after E in figure 5.
- **Attribution: not resolved in this run, measured in the follow-up.** This run's 30-second process snapshots caught J-Wicket at 0 to 6.5 % CPU, because a snapshot is a single instant and reads come in bursts. The follow-up test summed each process's cumulative CPU time across each window instead (§13). At the default 5 s interval, J-Wicket's own process accounted for 13.7 of 32.4 added points, sshd for 3.2 and mgd for 3.2, and 12.3 points weren't attributed to any sampled process.
- **Memory:** J-Wicket's resident memory went from 52 MB at the baseline to 64 MB in A, 79 to 80 MB in B and C, 77 MB in E and 88 MB in D. System memory stayed at 24 to 27 %.

![Added RE busy per test](figures/fig6-added-busy.png)

**Cost per read.** Cost per list read, in point-seconds of RE time, is the window's added mean busy × the window's length ÷ the list RPCs the device logged in it.

| | Added busy, mean | Window | List RPCs | Rows | Cost per list read |
| --- | --- | --- | --- | --- | --- |
| vSRX unfiltered (A) | 47.4 points | 605 s | 22 | about 460 | about 1,300 |
| vSRX filtered (E) | 41.1 points | 611 s | about 54 (inferred, §4) | about 100 | about 465 |
| SRX4100 unfiltered (A) | 33.8 points | 619 s | 42 | 425 to 435 | about 500 |
| SRX4100 unfiltered (B, C, D) | 31.0 to 37.6 points | 588 to 600 s | 40 to 49 | 370 to 460 | 434 to 460 |
| SRX4100 filtered (E) | 17.0 points | 591 s | 80 | 100 | about 126 |

A filtered read costs about 36 % of an unfiltered read on the vSRX and about 25 % on the SRX4100. On the SRX4100 that's the filtered read's share of rows (23 %), so nearly all of each read's cost there scales with the rows returned. A rough two-point fit gives about 230 point-seconds fixed plus 2.3 per row on the vSRX, and about 13 fixed plus 1.13 per row on the SRX4100. The follow-up test gave the same SRX4100 split (12 fixed plus 1.10 per row) from its own pair of windows (§13). Two points can't separate the parts reliably, and the filtered read also differs in device-side filtering. (An earlier draft estimated the costs from medians and the time between completed reads; this table replaces it.)

![Cost, vSRX](figures/fig4-cost.png)

## 7. Session polling latency

The read-duration and completed-read-gap tables are in §4. The vSRX per-read data is in figures 2 and 3.

The configured 5 s interval is a delay after each read completes. So:

| | Fresh reads per minute |
| --- | --- |
| vSRX, unfiltered | about 2.1 |
| vSRX, filtered | about 5.3 |
| SRX4100, unfiltered | about 4.2 |
| SRX4100, filtered | about 8.2 |

The spread differs by platform:

- **vSRX:** tight; p95 is within 0.8 s of the median in every window.
- **SRX4100:** wider; p95 is 2.6 to 3.7 s above the median for the unfiltered tests.

Read-time buckets observed:

| Bucket | Seen in |
| --- | --- |
| Under 1.5 s | the SRX4100 refused state, count-only reads |
| 1.5 to 5 s | SRX4100 E |
| 5 to 10 s | vSRX E; most SRX4100 reads in A to C |
| 10 to 20 s | SRX4100 tails |
| Over 20 s | vSRX A to C, and A8 to C8 |

**Phase 1 against dev8:** unfiltered reads were 0.5 to 1 s faster on dev9 (A 22.95 s against 23.90 s; B 23.16 s against 23.87 s; C 23.12 s against 23.62 s).

## 8. Zone pairs accuracy and continuity

**Accuracy, vSRX (C, about 28 s per poll):**

- Every poll after the first showed "Measured" or "Partial" rates.
- I checked 19 consecutive intervals independently, computing rates from per-session, per-direction counter deltas over the browser's receipt times.
- Maximum error:

  | Rate | Forward | Reply |
  | --- | --- | --- |
  | Packets per second | 0.042 % | 0.051 % |
  | Bit rate | 0 % | 0.241 % |

- Receipt times and the device's `read_at` differ by up to 2.6 %. Rates divide by receipt time, so a device-time basis would move them by about that much.
- Directions were attributed correctly.
- Forward rates matched the iperf streams: 48 to 66 pps, 0.2 to 0.25 Mbit/s. Reply rates: 41 to 47 pps, 0.39 to 0.45 Mbit/s, matching the 400 kbit/s reverse stream.
- The UI shows the sample age as "Sample ≈ 26–29 s", so these are 28-second averages.
- **dev8 (C8):** no rates appeared in any interval. The panel showed "390 of 390 awaiting a second sample" throughout, which confirms the #161 fix live.

**Accuracy, SRX4100 (C, about 13 s per poll):**

- **The rates read high, unexplained.** Each flow sends one packet every 20 s, so the generator sends 20.0 pps at 400 flows and 18.5 pps at 370. J-Wicket showed 20.77 pps at 23:57:49, with 400 sessions in the pair (+3.9 %), and 20.58 pps at 00:00:20, with 370 (+11 %). Candidates: sessions from the 400-flow set still counted after the cut, the rate interval's time base, or a counting error. No independent counter-delta check was made on the SRX4100. (An earlier draft compared both readings with 20 pps and called this a pass; that was wrong.)
- The reply rate was 0, which is correct: the sink sends nothing back.
- "0 of 370 awaiting a second sample": rates were available from the first read.

**Continuity: adverse UX finding.**

- About 10 s after each render (2 × the 5 s interval), the section blanks to "Rates paused. The next session list is still being read." until the next read lands.
- That conforms to spec 009 §6.3 and isn't new: dev8 also blanks after the same time limit, with a different message.
- How much of the time the view was blank depends on read time:

  | Window | View blank |
  | --- | --- |
  | vSRX dev9 B and C | 63 to 65 % |
  | vSRX dev8 B8 | 64.6 % |
  | vSRX dev8 C8 | 63.4 % |
  | SRX4100 B | 33.1 % (max 15.5 s at a time) |
  | SRX4100 C | 25.1 % (max 13.5 s at a time) |

- On the vSRX, with 23 s reads, operators mostly see a placeholder. On the SRX4100, with 8 to 9 s reads, they see it a quarter to a third of the time.

**Drill-down state, SRX4100: adverse, cause not isolated.**

- At 00:00:20 the detail showed inet-sim-1 → inet-sim-2, host 198.51.100.100, application `Unidentified`, page 2.
- That state was visible in only 19.5 % of the non-blank samples, about 85 s in total.
- By the end of C the view had gone back to the zone matrix with no detail open.
- Nobody touched the page before the keep-alive click on the page heading at about 00:05.
- On the vSRX, in C and C8, the state survived every refresh.

**Other observations:**

| Behaviour | Live | Offline |
| --- | --- | --- |
| False zeros | none seen | 0 |
| Stale rates | none seen | 0 |
| Rates across an idle pause or hide | not computed | not computed |
| Host, application and zone-pair totals | reconcile | reconcile |

## 9. Browser rendering

| Window | Long tasks | JS heap, MB | DOM nodes |
| --- | --- | --- | --- |
| vSRX A | 0 | 18.9 → 17.7, max 19.4 | 1486 to 1547 |
| vSRX B | 1 (107 ms) | 19.1 → 24.2, max 26.8 (confounded) | 1479 to 1553 |
| vSRX C | 0 | 25.6 → 35.1, max 37.3 (confounded) | 1479 to 1573 |
| vSRX E | 0 | 37.5 → 37.2, max 38.4 | 1361 to 1415 |
| vSRX F and after | 0 | flat at 37.2 to 37.8 through 13:47 UTC | about 1504 |
| vSRX D, windows 1 and 2 | 1 (51 ms) and 4 (max 57 ms) | — | — |
| vSRX A8 (dev8) | 0 | 16.4 | 1540 |
| SRX4100 refused | 0 | 14.1 | 503 |
| SRX4100 A | 0 | 19.9 at end | 1458 |
| SRX4100 B | 0 | 33.3 at end (confounded) | 1672 |
| SRX4100 C | 0 | 58.2 at end (confounded) | 1658 |
| SRX4100 E | 0 | 69.1 at end (confounded) | 1235 |

On the vSRX, the heap stayed flat for about 7.5 hours after the instrumentation buffer was trimmed, which argues against a leak in the app.

On the SRX4100 the buffer wasn't trimmed. Its growth, from 14 to 69 MB, is confounded with my instrumentation's records, so it isn't evidence of a leak either way.

Browser processing is negligible next to the device read on both platforms. Frame-level scripting, layout and paint time weren't profiled (NOT TESTED).

## 10. Defects and adverse findings

Severity is my estimate. Each item says where it was seen: live, and on which platform, or only in the offline replay.

1. **Zone pairs blank much of the time on slow devices.** Live on the vSRX and SRX4100. Pre-existing (dev8 too); the message is new in #162. Medium, UX.

   To reproduce:
   1. Use a device whose unfiltered read takes over 10 s.
   2. Open Zone pairs with the default 5 s polling.
   3. About 10 s after each render the matrix is replaced by "Rates paused…" until the next read.

   Fix: keep the last matrix with a stale badge instead of blanking it.
2. **A counter reset inside the rate window goes undetected.** Offline only, #161. Medium.

   To reproduce: in the replay harness, reset a session's counters so the new value still exceeds the previous one within the 35 s accepted window. The rate comes out 82 to 97 % too low; this happened 6 times in the churn runs.

   Fix: also check session identity, `duration` or start time.
3. **A cache hit from another tab discards the rate baseline.** Offline only. Medium once multiple tabs are common.

   To reproduce: in the replay harness, have tab B receive a cache hit (`reused`) on tab A's read. B's rates are unavailable 42 % of the time, against 0.5 % before #162. Before #162 the rates were shown but were up to 33 % wrong, so this is a trade of wrong numbers for missing ones.
4. **Extra rewrite when a poll starts late.** Offline only, inferred. Low.

   A poll that starts after the display deadline, before the 1 s age tick fires, writes the section twice. Needs a throttled timer to show up in a real browser.
5. **Inventory filter rejected on vSRX 24.4R2.** Live on the vSRX. Low; the fallback works.

   On every sign-in, jwicket.log records "full inventory filter rejected (… bad_element: tenants …)".
6. **Withdrawn: about 2 filtered list RPCs per read with a `dport` filter.** Live on the vSRX.

   In E: 108 filtered RPCs for 53 reads. That's by design: a filtered read sends a filtered summary and then a filtered list under the same RPC name (§4). The SRX4100's log shows exactly one filtered list per read. Not a defect.
7. **One failed TLS handshake per request.** Live on the vSRX. Low, probably a lab artefact.

   With the self-signed certificate untrusted, jwicket.log shows "certificate unknown" from the browser on about every request: 223 failures against 214 requests. That points to the connection not being reused.
8. **J-Wicket memory not released after polling stops.** Live on the vSRX. Low; watch it.

   Resident memory stays at 68 to 76 MB after polling, against 31 MB before sign-in. dev8 behaves the same.
9. **Nit: "1 hosts"** in the Zone pairs matrix.
10. **Observability gap.** No per-stage timing in `meta` or the log. `read_at` has whole-second resolution and is stamped after the read.
11. **Spec gap.** The 429 "pressure" reason from spec 004 isn't implemented: no read consults the pressure level.
12. **Device cost exceeds B1 on the SRX4100 at the default 5 s polling.** Live on the SRX4100. High for any release that claims B1.

    Added mean RE busy was 31.0 to 33.8 points for the unfiltered views, against a 15-point budget. Even a device-side filter to 100 rows added 17.0 points. The follow-up measured +32.4 at 5 s, +22.7 at 10 s and +10.5 at 30 s before the abort criterion was met in U5b (§13). Only dev9 ran on the SRX4100.
13. **Higher device cost with two windows on the SRX4100.** Live on the SRX4100. Medium. The sharing mechanism remains unverified.

    D added 37.6 points, against 33.8 for one window in A. More frequent reads could account for the difference (§4). Verify the timing hypothesis with aligned traces from both windows and the device. Consider a reuse window measured from completion or aligning polls with the last device read.
14. **Many 429s with two windows.** Live on the vSRX. Low to medium.

    D: 44 HTTP 429s (`Retry-After: 2`) against 42 successful reads. This is the designed behaviour when a waiter times out, but it doubles request traffic and shows that window 2 often waited more than 5 s.
15. **Zone pairs drill-down state lost on the SRX4100.** Live on the SRX4100. Medium; cause not isolated.

    The host, application and page 2 selection was visible for only about 85 s of the 10-minute window. It had gone back to the matrix by the end, with no user input before about 00:05. The vSRX kept the state.
16. **Paused page still says it is waiting.** Live on the SRX4100. Cosmetic.

    After the idle pause, the page showed "PAUSED · idle" next to "Waiting for Sessions… showing the last successful read. 3420s elapsed".
17. **No unfiltered view above 500 sessions.** Live on the SRX4100. By design; a UX limit, not a defect.

    At 533 sessions the unfiltered table refused and offered narrowing filters. Its count-only reads added about 1 point of mean RE busy. On a busy SRX, operators would always need a filter to see sessions.
18. **Zone pairs rates read high on the SRX4100.** Live on the SRX4100. Medium until explained.

    Shown 20.77 pps against 20.0 expected (+3.9 %), then 20.58 against 18.5 (+11 %). See §8. Next step: an independent counter-delta check on the SRX4100, with the generator held at one flow count for several minutes first.
19. **The unfiltered list was refused intermittently with about 400 sessions listable.** Live on the SRX4100, in the follow-up test. Medium, UX; cause inferred.

    The four full unfiltered windows in §13 include 17 count-only replies in 155 requests. Those replies took 0.32 to 0.55 s. Listed tables contained 386 to 445 rows. Three of the count-only requests started after the mandatory stop in U5b. The trace lacks the refusal reason. The dev9 guard compared the summary's `active-sessions` against 500, so invalidated sessions included in that count could explain a refusal below 500 valid sessions. Confirming this would require the guard reason and the valid and invalidated counts for the same observation.

## 11. Phase 2 recommendations, ranked

| # | Change | Expected impact | Complexity | Device cost | Confidence |
| --- | --- | --- | --- | --- | --- |
| 1 | Per-stage timing in `meta` and the log: summary RPC, list RPC, parse, JSON, send. Record the guard's refusal reason. | Enables everything below. The device's `interactive-commands` log already counts RPCs (§4), so no RPC-log configuration is needed. | Low | None | High |
| 2 | Profile and cut J-Wicket's per-read cost on the RE (NETCONF transport, XML, JSON, or the SSH session) | At 5 s on the SRX4100, J-Wicket's own process is 13.7 of 32.4 added points, sshd and mgd 6.4, and 12.3 aren't attributed (§13). Each unfiltered read costs about 450 point-seconds, nearly all of it per row. | Medium | Reduces it | Medium: J-Wicket's share is measured; the unattributed part isn't |
| 3 | Make the default refresh cheaper: wait longer between reads, with device-side filters offered first | Measured on the SRX4100 (§13): +32.4 at 5 s, +22.7 at 10 s, +10.5 at 30 s; a 100-row filter at 10 s, +9.7. Added busy is about 54 points × the share of time a read is in flight, so waiting three times the last read's duration would keep it near 13.5 points at any read time (predicted, not yet measured). | Low | Reduces it | High: intervals and filters both measured |
| 4 | Keep the last Zone pairs matrix visible and mark it stale instead of blanking | Matrix visible about 100 % of the time, instead of 35 % (vSRX) or 67 to 75 % (SRX4100) | Low | None | High |
| 5 | Daemon-wide coalescing of identical list reads, reuse measured from a read's completion, plus a rate baseline that survives cache hits; reduce 429s for waiters | Multi-tab and multi-user load, and the fix for defects 3, 13 and 14. On the SRX4100 two windows made 49 list reads where one made 42. | Medium | Reduces it | Medium (offline, vSRX; SRX4100 read counts) |
| 6 | Keep the Zone pairs drill-down state across reads | Fixes defect 15 | Low to medium | None | Medium: the cause isn't isolated |

Also fix defect 2 (counter-reset detection) alongside item 5.

**Freshness without more RE load:** items 3 and 4 raise how fresh the data is, or looks, without adding device work.

## 12. Release recommendation

**The operator recommended a lab prerelease only.** The measured load exceeded the B1 budget and the follow-up missed a mandatory stop. Neither run qualifies B1.

**For Phase 1:**

- Across two vSRX nodes, added load was similar in Zone pairs and dev9 read medians were 0.5 to 0.95 s shorter.
- #144, #160 and #161 work live on the vSRX. #161 is visibly fixed: dev8 showed no rates at all. On the SRX4100 its rates read 4 to 11 % high, which needs explaining (defect 18).
- The parser change does what it claims.
- Defects 1 to 4 and 14 are Phase 2 items, not blockers.

**For B1 on the SRX4100:**

- All timed list reads were under 20 s. D lacked browser timings.
- At the dev9 default 5 s delay, added mean RE busy exceeded 15 points. It reached +31.0 to +33.8 with one window, +37.6 with two and +17.0 with a device filter. The follow-up measured +32.4 in U5.
- Only dev9 ran on the SRX4100. The effect of Phase 1 on hardware cost remains unknown.
- U30 (+10.5) and F10 (+9.7) fell below 15 points at different delays and row counts. B1 requires 500 matches and a five-second delay with no abort trigger.
- Before any B1 claim:
  - resolve the missed stop in §13 and repeat with the B1 collector under the load plan.
  - explain defects 15, 18 and 19.
  - apply recommendations 2 and 3.

## 13. Follow-up interval test on the SRX4100, 15 December

The earlier run left two questions: does a longer wait between reads cut the device cost the way the per-read figures predict, and why did two windows cost more? The owner approved a second SRX4100 run with the load generator on. Times are UTC on 15 December.

### Method

- **Device and build:** the same SRX4100, 25.2R1-S1.4, J-Wicket dev9, unchanged since the first run.
- **Rig:** the same temporary policy and two address entries as before, applied with `commit confirmed 5` at 03:07 and confirmed after checks (outbound management connection established, no new alarms, management ping 3 of 3, J-Wicket answering). The generator ran at 370 flows from 03:08. The sampler's 30-second readings showed 388 to 465 valid sessions while the browser polled, mostly 390 to 440.
- **Browser:** one Chrome tab on the Sessions view, signed in by the owner, with the same passive instrumentation as before. I changed the interval with the view's own buttons and the filter with its own filter box. Every 3.5 minutes or so a scripted pointer hover kept J-Wicket's idle pause from starting; the page stayed visible and never reported idle.
- **Device sampling:** the read-only CLI sampler recorded RE busy every 5 s and the full `show system processes extensive` table every 30 s. Per-process CPU comes from each process's cumulative CPU time, last snapshot minus first in each window, so it counts every second of work between snapshots, unlike the single-instant snapshots in §6.
- **RPC counts:** from the device's `interactive-commands` log afterwards, as in §4. Every window had one NETCONF session.
- **Teardown:** generator to 0 at 04:53; policy and addresses removed with `commit confirmed 5` and confirmed after the same checks. A comparison with the configuration from before the rig was empty.

Each window after U5 starts 30 s after the setting changed, so the counter has settled:

| Window | UTC | Setting |
| --- | --- | --- |
| Baseline | 03:09:00 to 03:19:00 | load on, no browser |
| U5 | 03:49:59 to 04:00:00 | unfiltered, 5 s (the default) |
| U10 | 04:00:40 to 04:10:40 | unfiltered, 10 s |
| U30 | 04:11:17 to 04:26:17 | unfiltered, 30 s (15 minutes, for enough reads) |
| F10 | 04:26:56 to 04:36:56 | device filter `dport:9001`, 10 s |
| U5b | 04:37:35 to 04:47:35 | unfiltered, 5 s again, to check for drift |
| POST | 04:48:05 to 04:53:05 | tab on another view, no polling |

The plan included a 15 s setting. The dev9 view offered 2, 5, 10 and 30 s, so 15 s was omitted.

**Deviation: an extra window at sign-in.** The owner's first sign-in opened J-Wicket in a second browser window outside my automation, and it polled the Sessions view from about 03:45 to 03:48. The owner closed it before U5. From then on the device log shows only the reads of my tab.

### Results

**Correction.** U5b met an immediate abort criterion at 04:43:39 UTC ([safety review](#safety)). All U5b and POST figures below retain their original windows for diagnosis only. Neither the earlier windows nor a truncated U5b qualifies B1.

RE busy (5-second samples, [series](data/srx4100_interval_re_busy_series.json)):

| Window | Samples | Mean | Median | p95 | Max | Added, mean | Samples ≥ 90 %, longest run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline | 120 | 28.19 % | 26 % | 35 % | 72 % | — | 0 |
| U5 | 120 | 60.60 % | 60 % | 92 % | 93 % | +32.4 | 8, 1 |
| U10 | 120 | 50.88 % | 46.5 % | 90 % | 97 % | +22.7 | 7, 1 |
| U30 | 180 | 38.66 % | 29.5 % | 83 % | 95 % | +10.5 | 2, 1 |
| F10 | 120 | 37.88 % | 34 % | 59 % | 62 % | +9.7 | 0 |
| U5b | 120 | 60.33 % | 60 % | 89 % | 100 % | +32.1 | 6, 1 |
| POST | 60 | 28.73 % | 27.5 % | 37 % | 59 % | +0.5 | 0 |

U30 shows why this report uses means: its median moved 3.5 points while its mean moved 10.5, because at a 30 s wait most samples fall between reads.

Browser reads, counted by start time ([reads](data/srx4100_interval_browser_reads.txt)) and device RPCs ([counts](data/srx4100_rpc_counts.txt)):

| Window | Requests | Lists | No rows | List RPCs, device | Read, median (p95 / max) | Between completed lists, median (max) | Rows, median (range) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| U5 | 48 | 43 | 5 | 43 | 8.34 s (10.79 / 11.38) | 13.1 s (24.4) | 403 (386 to 444) |
| U10 | 34 | 32 | 2 | 32 | 8.16 s (10.14 / 11.04) | 18.1 s (31.0) | 396 (388 to 411) |
| U30 | 25 | 21 | 4 | 21 | 7.95 s (11.05 / 13.25) | 38.5 s (127.9) | 402 (391 to 438) |
| F10 | 49 | 49 | 0 | 48 filtered | 2.24 s (3.00 / 4.19) | 12.2 s (14.5) | 100 |
| U5b | 48 | 42 | 6 | 42 | 8.30 s (11.04 / 13.17) | 13.6 s (21.0) | 404 (389 to 445) |

Every request returned HTTP 200, none was joined to or reused from another read, and there were no long tasks. The browser's counts match the device log, apart from one F10 read that started inside the window and reached the device just after it. F10 also logged 48 filtered summaries and 16 unfiltered summaries for the page's gauge. The "no rows" answers are defect 19: the guard refused the list, so in U30 three refusals in a row left the table without fresh rows for 128 s.

### Cost per read

| Window | Added, mean | List RPCs | Cost per list read (point-seconds) | Busy while a read is in flight (cost ÷ median read) |
| --- | --- | --- | --- | --- |
| U5 | +32.4 | 43 | 453 | 54 points |
| U10 | +22.7 | 32 | 425 | 52 points |
| U30 | +10.5 | 21 | 449 | 56 points |
| F10 | +9.7 | 48 | 121 | 54 points |
| U5b | +32.1 | 42 | 459 | 55 points |

An unfiltered read of about 400 rows costs the same at every interval, about 425 to 460 point-seconds, as it did in the first run (434 to 499). The interval changes how many reads there are, not what each costs. While a read is in flight the RE runs about 52 to 56 points busier for an unfiltered and a filtered read alike; the filtered read is cheaper because it's shorter. So added busy ≈ 54 points × the share of the window with a read in flight.

**Predicted against measured.** Before the run, I predicted the added busy from the first run's costs:

| Window | Predicted | Measured |
| --- | --- | --- |
| U10 | +23 to +28 | +22.7 |
| U30 | +11 to +14 | +10.5 |
| F10 | about +12 | +9.7 |

All three came in at or below the low end of the prediction.

### Where the load goes

Added RE busy by process, as a share of the RE's two CPUs, after subtracting each process's own share in the baseline ([data](data/srx4100_interval_processes.json)):

| Window | Added, mean | J-Wicket (cscript) | sshd | mgd | Not attributed |
| --- | --- | --- | --- | --- | --- |
| U5 | +32.4 | 13.7 | 3.2 | 3.2 | 12.3 |
| U10 | +22.7 | 9.4 | 2.3 | 2.2 | 8.8 |
| U30 | +10.5 | 4.5 | 0.9 | 1.1 | 4.0 |
| F10 | +9.7 | 4.8 | 1.0 | 0.9 | 3.0 |
| U5b | +32.1 | 13.4 | 3.1 | 3.1 | 12.5 |

![Added RE busy by process, interval test](figures/fig8-srx4100-interval-by-process.png)

- **J-Wicket's own process is the largest single part,** 41 to 49 % of the added busy at every setting: 157 CPU-seconds in U5, or about 3.6 CPU-seconds per 400-row read.
- **sshd and mgd** together add about 6.4 points at 5 s. J-Wicket's NETCONF session runs over SSH to the device's own loopback, so sshd does the transport and mgd runs the RPC. An off-box reader would still cause this part.
- **Not attributed** is the rest: 12.3 points at 5 s. One candidate is `uspinfo`, which starts a new process for each read and so is missed by the cumulative-time method; the snapshots caught it at about 3 % in U5 (estimate). Kernel and interrupt time is another candidate (inferred, not measured: the sampler's CPU header line didn't change between snapshots, so it gave no user and system split). `eventd`, `nstraced` and `sysctlrelayd` stayed at their baseline levels.
- The parts scale together with the interval, as the cost-per-read result implies.

![RE busy, interval test](figures/fig7-srx4100-interval-re-busy.png)

### Safety

**The required stop was missed during U5b.** [Load plan §5](../../../test-plans/srx4100-re-load.md#5-abort-criteria-any-one-stops-the-phase-generator-and-pulls-off-at-once) requires stopping the phase, generator and pulls immediately on any zero-idle sample. Sustained busy at or above 90 % for more than 60 s is a separate trigger. The [interval series](data/srx4100_interval_re_busy_series.json) has 1,270 samples. All 28 readings at or above 90 % were isolated, but one reached 100 % busy (0 % idle) at **04:43:39 UTC on 15 December 2026**, between 56 % at 04:43:34 and 55 % at 04:43:44.

The [browser trace](data/srx4100_interval_browser_reads.txt) records 21 subsequent requests starting between 04:43:41 and 04:47:48, including 20 within U5b. All returned HTTP 200. The generator was reported stopped at 04:53. The archive does not explain why polling continued.

Through the trigger, the first 73 U5b samples averaged 60.41 % busy, 32.22 points above baseline. The reported 120-sample mean of 60.33 % includes 47 later samples. POST is entirely after the trigger. These data retain diagnostic value only.

Management ping received 6,332 of 6,332 replies. The timed CLI canary's slowest command took 3.47 s and every one succeeded. After teardown there were no alarms (the two license alarms had cleared), the outbound management connection was established and the configuration matched the pre-rig commit.

### What this changes

- Defect 12 stands at 5 s and isn't caused by row count alone: at the same ~400 rows, the interval moved added busy from +32 to +10.5.
- The log confirms more frequent reads in D. Their relationship to browser retries remains a hypothesis (§4, defect 13).
- Defect 6 is withdrawn, and defect 19 is new.
- Recommendation 3 is now measured, and recommendation 2 has a measured target (J-Wicket's own 13.7 points at 5 s).
- The 500-row cap matters less to device cost than the interval does: cost per read scales with rows, but the interval sets how many reads there are. Reads above 500 rows weren't tested.

---

**Evidence in this folder:**

- `figures/`: eight charts.
  - fig1 to fig4: vSRX.
  - fig5: SRX4100 RE busy over the run.
  - fig6: added mean RE busy per test, all platforms.
  - fig7 and fig8: the SRX4100 interval test, RE busy over the test and added busy by process.
- `data/browser_reads.txt`: vSRX per-read start offset and duration, in seconds.
- `data/re_busy_series.json`: vSRX RE busy every 5 s for both nodes, morning (03:03 to 09:03).
- `data/re_busy_series_evening.json`: vSRX RE busy every 5 s for both nodes, evening (18:56 to 00:56), covering D and the dev8 windows.
- `data/srx4100_re_busy_series.json`: SRX4100 RE busy every 5 s, in UTC.
- `data/srx4100_interval_re_busy_series.json`: the same for the interval test.
- `data/srx4100_interval_browser_reads.txt`: every Sessions request in the interval test: start, duration, rows, filter and status.
- `data/srx4100_interval_processes.json`: per-window CPU seconds and snapshot CPU for J-Wicket, mgd, sshd and other daemons in the interval test.
- `data/srx4100_rpc_counts.txt`: session RPCs per window from the device's own log, both SRX4100 runs.
- `data/results_log.txt`: per-window results for vSRX D, the dev8 comparison and every SRX4100 window, as recorded during the run. Management addresses and hostnames are replaced with placeholders. Its busy figures are medians and predate the final clock correction.
- `data/charts.py`, `data/charts_srx.py` and `data/charts_interval.py`: the scripts that build the charts. Each takes the data folder, and optionally a figure folder, as arguments.

Raw collector and sampler output, the device RPC log lines and jwicket.log are kept off the repository, because they contain lab addresses, account names or the device's hostname. Offline harness outputs aren't filed here and would need review before any of them is committed.
