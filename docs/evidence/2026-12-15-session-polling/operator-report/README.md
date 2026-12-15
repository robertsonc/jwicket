# J-Wicket Phase 1 (PR 162) performance validation on vSRX and SRX4100

Run dates: 14 December 2026, 03:03 to 09:03 UTC and 20:20 to 21:47 UTC (vSRX), and 14 December 21:50 UTC to 15 December 02:20 UTC (SRX4100). Status: the operator's full report, filed as supporting material for the [evidence record](../README.md). Its live figures are operator-reported and haven't been independently rerun. It isn't a certification; any qualification decision is the lab owner's.

## 1. Executive summary and verdict

The run had two parts:

- **vSRX:** tests A to F on dev9 (`direct1`), plus a dev8 control on `direct2` running the build before PR 162.
- **SRX4100:** the lab SRX4100, dev9 only, under a generated load of 370 to 480 UDP flows.

The SRX4100 measurements are informal B1 evidence. They used a read-only CLI sampler instead of the B1 collector (§3).

**Verdict: Phase 1 shows no regression, but J-Wicket at its default settings doesn't meet the B1 device-cost budget on the SRX4100.**

**Phase 1 against dev8 (vSRX, same traffic, same tests):**

- **Device cost unchanged.** Added RE busy was 46 to 48 points on both builds.
- **Faster reads on dev9.** About 1 s faster: median 22.95 s, against 23.90 s on dev8.
- **#161, Zone pairs rates:** rates appear on dev9 and are accurate to within 0.25 %. On dev8 they never appeared ("390 of 390 awaiting a second sample").
- **#144, duplicate rendering:** PASS (live and offline).
- **#160, shared reads:** PASS live. Two windows got the same device read 21 times out of 21. The RPC count was the same as with one window: 22 list and 22 summary RPCs.
  - Adverse: the two windows got 44 HTTP 429 responses against 42 successful reads.
- **Parser speed-up:** PASS offline, 3.14× and 3.18×.

**SRX4100 against B1:**

- **Read time: PASS (informal).** Every list read finished within 20 s:
  - unfiltered median 8.1 to 9.2 s, maximum 15.8 s;
  - filtered median 2.3 s.
- **Device cost: FAIL (informal).** Every polling test exceeded the 15-point budget:
  - +31 to +37 points for A to C (one window, unfiltered);
  - +44.5 for D (two windows);
  - +20 for E (device-side filter).

  With polling paused (F), the added cost was zero.
- **Two windows cost more on the SRX4100 (+44.5) than one (+37).** That contradicts the vSRX, where the second window added nothing. There was no RPC log on the SRX4100, so the cause is open.
- **The SRX4100's cost isn't caused by Phase 1.** Its live cost (+37 for A) is lower than on either vSRX build (+46 to +48). The vSRX shows dev8 and dev9 at the same cost.
- **The 500-row cap.** At 533 sessions J-Wicket refused the unfiltered list, as designed. Its count-only reads in that state cost nothing measurable on the device.

**Safety:**

- No abort criterion fired on either platform.
- On the SRX4100:
  - RE busy reached 90 % or more only in single 5-second samples, never two in a row;
  - the worst timed `show version` was 2.71 s, against the 5 s limit;
  - ping recorded 16,154 replies to 16,154 requests;
  - outbound-ssh stayed established;
  - the only alarms were the two pre-existing license alarms.
- The rig was removed afterwards. The configuration now equals the pre-test commit, and the compare against it is empty.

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

**Windows** (UTC; every RE figure is relative to the baseline median of 27 %):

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
   - process samples are 30-second snapshots and too coarse to attribute load (§6);
   - there was no device-side RPC log, so RPC counts per read are unknown.
10. **Load lowered twice.** At 480 flows the box held 533 sessions, which is over J-Wicket's 500-row cap, so the unfiltered table refused. I lowered the generator to 400 flows before A and to 370 before C, as background sessions grew. Both changes are within the owner's approval of about 500.
11. **C first attempt void.** A scripted click hit a table row instead of the host chip and applied the device filter `src:198.51.100.100`. Two scripted waits then timed out. I cleared the filter and restarted C at 00:00:20. Only that window is reported.
12. **F wasn't attended.** The owner was away from 00:20 to about 02:00. After E I cleared the filter, so the unfiltered table polled until the tab paused itself at 00:25 and stayed paused, so 00:40 to 01:20 is a clean idle window. The device session had expired by 01:22 (HTTP 401), so the owner signed in again for D.
13. **D browser data is partial.** Dragging the second tab into its own window took both tabs out of my browser automation, so neither window's read timings are available for D. D is reported from device data only. The owner clicked both windows at about 02:12 and 02:14, so neither paused.
14. **Clock offset.** The SRX4100's clock runs 33 min 55 s ahead of UTC. Figures quoted during the run used 33 min 30 s, so window medians in this report differ from those by up to 1.5 points.
15. **No dev8 on the SRX4100.** Phase 1's before-and-after comparison is vSRX-only.
16. **Long pre-test gap.** The baseline ran with the load on; the browser sign-in came about 40 minutes after it ended. RE busy from 22:55 to 23:30 stayed at the baseline level (figure 5).

## 4. Results compared with history

### vSRX

| Window | Read duration, median (p95 / max) | Time between completed reads, median (p95) | RE busy, median (p95 / max) | J-Wicket CPU, median (max) | J-Wicket memory (RES), median | mgd CPU | Timed `show version`, median (max) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline | — | — | 9 % (10 / 10) | 0 % | 31 MB | 0.1 % | 0.49 s (0.71) |
| A | 22.95 s (23.71 / 23.90), n=22 | 28.0 s (28.8) | 57 % (59 / 60) | 37.7 % (46.7) | 93 MB | 1.3 % | 0.49 s (3.42) |
| B | 23.16 s (23.93 / 24.21), n=21 | 28.2 s (29.0) | 57 % (60 / 61) | 40.4 % (52.4) | 73 MB | 1.4 % | 0.63 s (1.58) |
| C | 23.12 s (24.10 / 24.19), n=21 | 28.1 s (29.1) | 57 % (60 / 60) | 41.2 % (50.0) | 75 MB | 1.5 % | 0.55 s (3.22) |
| D, window 1 | 3.37 s (23.73 / 23.79), n=21 | 28.5 s (max 28.9) | 56 % (59 / 60) | about 34 % + 9 % | 80 MB | — | no failures |
| D, window 2 | 23.08 s (23.67 / 23.88), n=21 | 28.5 s (max 28.9) | (same device) | | | | |
| E | 6.32 s (7.17 / 7.30), n=53 | 11.3 s (12.2) | 50 % (53 / 54) | 29.9 % (39.9) | 93 MB | 1.2 % | 0.61 s (3.39) |
| F, last 5 min | — | — | 10 % | 0 % | 76 MB | 0 % | 0.51 s (0.72) |
| Idle check | — | — | 9 % (10 / 11) | 0 % | 68 MB | 0.1 % | 0.50 s (0.71) |

D window 1 shows a 3.37 s median because most of its reads joined a read that window 2 had already started.

**dev8 on direct2:**

| Window | Read duration, median (p95 / max) | Time between completed reads, median | RE busy, median (p95) | J-Wicket CPU | J-Wicket RES | Device RPCs |
| --- | --- | --- | --- | --- | --- | --- |
| A8 | 23.90 s (24.98 / 25.18), n=21 | 29.0 s | 55 % (58) | 19 % + 5 % | 65 MB | 21 list + 21 summary |
| B8 | 23.87 s (24.50 / 24.50), n=20 | 28.9 s | 57 % (60) | 32 % + 9 % | 124 MB | 44 |
| C8 | 23.62 s (24.56 / 24.68), n=22 | 28.6 s | 57 % (60) | 32 % + 9 % | 73 MB | 42 |

"+" separates the two J-Wicket threads seen in the process table.

In every vSRX window, on both nodes:

- memory utilisation stayed at 65 to 68 %;
- SPU stayed at 0 to 1 %;
- the collector recorded 0 aborts;
- the management ping lost nothing.

The control node stayed at 9 to 10 % RE busy throughout.

Device RPC log:

- **A:** 22 session-list RPCs and 22 summary RPCs, one pair per read.
- **D:** 22 list and 22 summary, the same as A with one window. The two windows shared every read.
- **E:** 108 filtered list RPCs and 18 summary RPCs over 53 reads. That's about 2 list RPCs per read; the cause wasn't investigated.

Responses:

- **Size:** about 650 KB for an unfiltered read and 142.5 KB for the filtered read.
- **Status:** all 200 apart from my 403, except in D. In D, window 1 got 32 HTTP 429s and window 2 got 12, all with `Retry-After: 2`.
- **Cache metadata:** in D, `meta.joined` and `meta.reused` appeared on 15 of window 1's reads and 6 of window 2's. They never appeared with one window, as expected.

### SRX4100

| Window | Rows | Read duration, median (p95 / max) | Time between completed reads, median (max) | RE busy, median (p95 / max) | Added RE busy | Busy ≥ 90 %: samples, longest run | Timed `show version` (max) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (load, no browser) | — | — | — | 27 % (38 / 62) | — | 0 | 1.42 s |
| Refused (533 sessions) | 0, count only | 0.36 s, n=25 | 5.4 s | 29 % (34 / 41) | +2 | 0 | 1.16 s |
| A | 425 to 435 | 9.23 s (12.91 / 15.45), n=44 | 14.2 s (19.6) | 64 % (91 / 95) | +37 | 9, 1 | 1.85 s |
| B | 435 to 460 | 8.56 s (10.94 / 15.81), n=45 | 13.8 s (20.8) | 58 % (89 / 94) | +31 | 5, 1 | 2.71 s |
| C | 370 in the pair | 8.09 s (10.72 / 12.46), n=45 | 13.1 s (17.5) | 60.5 % (90 / 95) | +33.5 | 9, 1 | 2.38 s |
| D (two windows) | about 440 | not available | not available | 71.5 % (89 / 93) | +44.5 | 6, 1 | 2.45 s |
| E (`dport:9001`) | 100 | 2.31 s (3.79 / 4.38), n=78 | 7.3 s (9.4) | 47 % (61 / 83) | +20 | 0 | 2.27 s |
| F (paused) | — | — | — | 26 % (37 / 43) | −1 | 0 | 1.48 s |

Across the whole SRX4100 run:

- the browser got no HTTP errors;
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
| Added RE busy | about 12 to 13 points | about 37 points |
| Reader | emulated NETCONF reader, off the box | J-Wicket, on the box |

The history and this run differ in where the reader runs. An on-box reader's own CPU counts as RE busy; an off-box reader's didn't. That alone may explain much of the gap, but this run can't apportion it (§6).

![RE busy, vSRX](figures/fig1-re-busy.png)

![RE busy, SRX4100](figures/fig5-srx4100-re-busy.png)

![Read durations, vSRX](figures/fig2-read-duration.png)

![Completed-read gap, vSRX](figures/fig3-read-gap.png)

## 5. Phase 1 objectives

| Objective | Live, vSRX | Live, SRX4100 | Offline | Overall |
| --- | --- | --- | --- | --- |
| #144: one Zone pairs rebuild per accepted poll | **PASS.** Matrix: 21 rebuilds for 21 polls. Detail: 25 rebuilds for 21 polls plus 4 drill-down clicks; the clicks weren't matched one by one to rebuilds. State survived every refresh. No leaked animation callbacks. One long task (107 ms). | No long tasks. Rebuilds weren't counted. **Adverse:** the drill-down state wasn't kept (§8, defect 15). | **PASS.** pre-162: 2 per poll; dev9: 1 per poll. Repo test passes. Adverse edge case: a poll that starts late can add 1 extra write (inferred). | **PASS** on the vSRX, with a minor edge case. The SRX4100 state loss needs triage. Script, layout and paint time weren't measured, so they are NOT TESTED. |
| #160: shared reads across two windows | **PASS.** `read_at` identical in both windows for 21 of 21 reads. Device RPCs: 22 list + 22 summary, the same as one window. **Adverse:** 44 HTTP 429s against 42 successful reads. | **INCONCLUSIVE.** Two windows added 7.5 points of RE busy over one (+44.5 against +37). No RPC log, so sharing couldn't be checked on the device. | **PASS** on 9 of 9 checks: joins up to 4.9 s; one list RPC per pair; same observation; `joined` flag only on the waiter; cache lifetime not extended; timeout after 5 s gives a proper 429. dev9 avoided 429s in 3 of 8 timing cases (12 of 32 runs). The 429 "pressure" reason is unimplemented. | **PASS on the vSRX, with an adverse 429 rate.** The SRX4100 cost needs an RPC log to explain. |
| #161: Zone pairs rate accuracy | **PASS** for reads over 20 s. Error ≤ 0.05 % on packet rates and ≤ 0.24 % on bit rates over 19 intervals. dev8 showed no rates at all ("390 of 390 awaiting a second sample"). | **NEEDS RECONCILIATION.** Rates shown from the first read, but high: 20.77 pps with 400 flows (expected 20.0, +3.9 %) and 20.58 pps with 370 flows (expected 18.5, +11 %). | **PASS** for the PR claim (0/31 to 31/31). **FAIL** on counter reset and churn. Rates go unavailable when a cache hit comes from another tab. | **PASS on the vSRX, with adverse findings.** The SRX4100 rates read 4 to 11 % high and need reconciling (defect 18). |
| XML parser optimisation | On-box parse time NOT TESTED | NOT TESTED | **PASS**: 3.14× / 3.18×, linear scaling, identical output, same memory peak | **PASS** offline. Real-world impact is negligible next to the read time (§7). |
| End-to-end before and after on the same device | **PASS, no regression.** dev9 against dev8 with the same traffic: added RE busy the same (46 to 48 points on both); reads about 1 s faster on dev9. | NOT TESTED (no dev8) | — | **PASS on the vSRX** |

## 6. RE CPU and memory trends

See figures 1, 5 and 6.

**vSRX:**

- **Load while polling:** RE busy rose to about 57 % within a minute of starting unfiltered polling and held flat through A, B and C. With the device-side filter (E) it fell to 50 %. Two windows (D) cost the same as one: 56 %.
- **Same on dev8:** dev8 on direct2 held 55 to 57 % in A8 to C8.
- **Recovery:** after polling stopped it returned to the 9 to 10 % baseline in about 2 to 3 minutes, which reflects the counter's smoothing.
- **Where the load comes from:** mostly J-Wicket's own process (cscript). Its CPU tracks the added busy, while mgd stays at 1 to 1.5 %.
- **Memory:**
  - J-Wicket's resident memory grew from 31 MB to a peak of 130 MB during A.
  - It settled at 76 MB at the end of F and 68 MB in the later idle hour. It wasn't returned to the pre-sign-in 31 MB.
  - dev8 showed the same pattern, peaking at 124 MB in B8.
  - System memory utilisation stayed between 65 and 68 %.
  - That pattern looks like allocator retention, not a leak, but this run can't prove which.

**SRX4100:**

- **Load while polling:** RE busy jumped from 27 % to 58 to 64 % during A, B and C. It was very spiky: single 5-second samples ranged from about 25 % to 95 % (figure 5).
  - With the device-side filter (E) it fell to 47 %.
  - With two windows (D) it rose to 71.5 %.
  - With polling paused (F) it stayed at 26 %, the same as the no-browser baseline.
- **Recovery:** when J-Wicket paused itself at 00:25:27, RE busy dropped to the baseline within about 10 s. Unfiltered polling continued from the end of E (00:20:33) until that pause, which is the busy stretch just after E in figure 5.
- **Attribution not resolved.** The sampler's 30-second process snapshots caught J-Wicket at 0 to 6.5 % CPU, which can't explain 31 to 45 points of added busy. Snapshots that far apart miss bursts. J-Wicket, mgd and the SSH or NETCONF sessions behind each read all remain candidates.
- **Memory:** J-Wicket's resident memory went from 52 MB at the baseline to 64 MB in A, 79 to 80 MB in B and C, 77 MB in E and 88 MB in D. System memory stayed at 24 to 27 %.

![Added RE busy per test](figures/fig6-added-busy.png)

**Cost per read:**

| | Added busy | Time between reads | Rows |
| --- | --- | --- | --- |
| vSRX unfiltered (A) | about 48 points | 28 s | all |
| vSRX filtered (E) | about 41 points | 11.3 s | 22 % of the rows |
| SRX4100 unfiltered (A) | about 37 points | 14.2 s | all |
| SRX4100 filtered (E) | about 20 points | 7.3 s | 23 % of the rows |

On both platforms a filtered read costs about a third of an unfiltered read in RE time: about 35 % on the vSRX and about 28 % on the SRX4100. That is only a little more than its share of rows (22 to 23 %), so most of each read's cost scales with the rows returned. A rough two-point fit, taking cost per read as added busy × time between reads, gives about 215 point-seconds fixed plus 2.5 per row on the vSRX, and about 30 fixed plus 1.15 per row on the SRX4100. Two points can't separate the parts reliably, and the filtered read also differs in device-side filtering. (An earlier draft said most of the cost was fixed; that was wrong.)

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
6. **About 2 filtered list RPCs per read with a `dport` filter.** Live on the vSRX. Unexplained, needs triage.

   In E: 108 list RPCs for 53 reads. It may be by design, for example one RPC per direction; check against the code.
7. **One failed TLS handshake per request.** Live on the vSRX. Low, probably a lab artefact.

   With the self-signed certificate untrusted, jwicket.log shows "certificate unknown" from the browser on about every request: 223 failures against 214 requests. That points to the connection not being reused.
8. **J-Wicket memory not released after polling stops.** Live on the vSRX. Low; watch it.

   Resident memory stays at 68 to 76 MB after polling, against 31 MB before sign-in. dev8 behaves the same.
9. **Nit: "1 hosts"** in the Zone pairs matrix.
10. **Observability gap.** No per-stage timing in `meta` or the log. `read_at` has whole-second resolution and is stamped after the read.
11. **Spec gap.** The 429 "pressure" reason from spec 004 isn't implemented: no read consults the pressure level.
12. **Device cost exceeds B1 on the SRX4100 at the default 5 s polling.** Live on the SRX4100. High for any release that claims B1.

    Added RE busy was 31 to 37 points for the unfiltered views, against a 15-point budget. Even a device-side filter to 100 rows added 20 points. Not caused by Phase 1, which matches dev8's cost on the vSRX.
13. **Two windows add device cost on the SRX4100.** Live on the SRX4100. Medium; unexplained.

    D added 44.5 points, against 37 for one window in A. On the vSRX the device RPC log proved the reads were shared and the cost didn't change. The SRX4100 had no RPC log. Next step: repeat D with device-side RPC logging.
14. **Many 429s with two windows.** Live on the vSRX. Low to medium.

    D: 44 HTTP 429s (`Retry-After: 2`) against 42 successful reads. This is the designed behaviour when a waiter times out, but it doubles request traffic and shows that window 2 often waited more than 5 s.
15. **Zone pairs drill-down state lost on the SRX4100.** Live on the SRX4100. Medium; cause not isolated.

    The host, application and page 2 selection was visible for only about 85 s of the 10-minute window. It had gone back to the matrix by the end, with no user input before about 00:05. The vSRX kept the state.
16. **Paused page still says it is waiting.** Live on the SRX4100. Cosmetic.

    After the idle pause, the page showed "PAUSED · idle" next to "Waiting for Sessions… showing the last successful read. 3420s elapsed".
17. **No unfiltered view above 500 sessions.** Live on the SRX4100. By design; a UX limit, not a defect.

    At 533 sessions the unfiltered table refused and offered narrowing filters. Its count-only reads cost nothing measurable on the device. On a busy SRX, operators would always need a filter to see sessions.
18. **Zone pairs rates read high on the SRX4100.** Live on the SRX4100. Medium until explained.

    Shown 20.77 pps against 20.0 expected (+3.9 %), then 20.58 against 18.5 (+11 %). See §8. Next step: an independent counter-delta check on the SRX4100, with the generator held at one flow count for several minutes first.

## 11. Phase 2 recommendations, ranked

| # | Change | Expected impact | Complexity | Device cost | Confidence |
| --- | --- | --- | --- | --- | --- |
| 1 | Per-stage timing in `meta` and the log: summary RPC, list RPC, parse, JSON, send. Add a device-side RPC count. | Enables everything below. The on-box cost is unexplained on both platforms. | Low | None | High |
| 2 | Profile and cut J-Wicket's per-read cost on the RE (NETCONF transport, XML, JSON, or the SSH session) | Largest lever on RE busy; needed for B1 on the SRX4100 | Medium | Reduces it | Medium: the sink isn't identified |
| 3 | Make the default refresh cheaper: a longer default interval, or summary-only refresh between full lists, with device-side filters offered first | Brings the SRX4100 toward the 15-point budget. E already cut added busy from 37 to 20 points and gave 2.3 s reads. | Low to medium | Reduces it | High for filters (measured); longer intervals NOT TESTED |
| 4 | Keep the last Zone pairs matrix visible and mark it stale instead of blanking | Matrix visible about 100 % of the time, instead of 35 % (vSRX) or 67 to 75 % (SRX4100) | Low | None | High |
| 5 | Daemon-wide coalescing of identical list reads, plus a rate baseline that survives cache hits; explain the SRX4100 two-window cost and reduce 429s for waiters | Multi-tab and multi-user load, and the fix for defects 3, 13 and 14 | Medium | Reduces it | Medium (offline, vSRX) |
| 6 | Keep the Zone pairs drill-down state across reads | Fixes defect 15 | Low to medium | None | Medium: the cause isn't isolated |

Also fix defect 2 (counter-reset detection) alongside item 5.

**Freshness without more RE load:** items 3 and 4 raise how fresh the data is, or looks, without adding device work.

## 12. Release recommendation

**Phase 1 itself is fit for a lab prerelease; J-Wicket as a whole isn't B1-compliant on the SRX4100.** Whether to release, and with what claims, is the owner's decision.

**For Phase 1:**

- Against dev8 on the vSRX, with the same traffic, dev9 adds no device cost and reads about 1 s faster.
- #144, #160 and #161 work live on the vSRX. #161 is visibly fixed: dev8 showed no rates at all. On the SRX4100 its rates read 4 to 11 % high, which needs explaining (defect 18).
- The parser change does what it claims.
- Defects 1 to 4 and 14 are Phase 2 items, not blockers.

**For B1 on the SRX4100:**

- Read time passes informally: every list was under 20 s.
- Device cost fails at the default 5 s polling: +31 to +37 points with one window, +44.5 with two, +20 with a device filter, against a budget of 15.
- That cost was there before Phase 1, so it isn't a reason to hold Phase 1. It is a reason not to describe the current build as meeting B1.
- Before any B1 claim:
  - repeat this run with the B1 collector and a device-side RPC log;
  - explain defects 13, 15 and 18;
  - apply recommendations 2 and 3.

---

**Evidence in this folder:**

- `figures/`: six charts.
  - fig1 to fig4: vSRX.
  - fig5: SRX4100 RE busy over the run.
  - fig6: added RE busy per test, all platforms.
- `data/browser_reads.txt`: vSRX per-read start offset and duration, in seconds.
- `data/re_busy_series.json`: vSRX RE busy every 5 s for both nodes.
- `data/srx4100_re_busy_series.json`: SRX4100 RE busy every 5 s, in UTC.
- `data/results_log.txt`: per-window results for vSRX D, the dev8 comparison and every SRX4100 window, as recorded during the run. Management addresses and hostnames are replaced with placeholders.
- `data/charts.py` and `data/charts_srx.py`: the scripts that build the charts.

Raw collector and sampler output, the vSRX device RPC logs and jwicket.log are kept off the repository, because they contain lab addresses. Offline harness outputs aren't filed here and would need review before any of them is committed.
