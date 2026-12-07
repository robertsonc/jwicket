# SRX4100 routing-engine load, phase 2: one operator, 0 to 20k sessions, 2026-12-07

**Result: completed, no abort; owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)); nothing passes.** This is the second attempt at phase 2 of the [routing-engine load plan](../../test-plans/srx4100-re-load.md). [Attempt 1](../2026-12-07-srx4100-re-load-phase2-attempt1/README.md) aborted at size 0 in the four-operator step. This run went from 05:26:12 to 06:36:13 UTC and covered every planned size, from 0 to 20,000 generated sessions. It ran without the four-operator step, by the owner's choice. Three findings:

1. **Unfiltered list time grows with the table, past J-Wicket's default RPC timeout.** About 30 rows took a median 2.4 s. About 1,030 rows took 21 to 31 s. About 2,050 rows took 30 to 45 s. J-Wicket's `rpc_timeout_s` defaults to 30 s, and `MAX_UNFILTERED` is 5,000. So on this device, with default settings, an unfiltered Sessions list fails somewhere between about 1,000 and 2,000 rows, well under the cap.
2. **The full direct pull did not finish within 120 s at 10k or at 20k.** The client timed out both times, and per the runner's rule no second pull was made. Five-second idle during the pulls (mean 53 at 10k, 43.5 at 20k) was no lower than the reading without reads at the same size.
3. **The cap guard held, and filtered reads stayed cheap.** At 5k, 6k, 10k and 20k, every unfiltered read stopped at the counted summary: matching was always above 5,000, the median summary took 0.32 to 0.35 s, and no list was sent. A filtered list of 100 rows (`dport=9001`) took a median 1.65 to 2.2 s at every size.

## Setup

- **Device, release, account, rig and pre-run checks:** as in attempt 1.
- **Generator:** at 0 before the run, with 0 sink sessions. Five-second idle was 80 and 77. Two minor license alarms were the baseline.
- **Runner:** [`tools/lab/re_load_phase2.py`](../../../tools/lab/re_load_phase2.py) with `--emulate --no-four --direct-pulls`, at sizes 0, 1k, 2k, 5k, 6k, 10k and 20k, 10 minutes each. Each size:
  1. `srxload set N`.
  2. Wait for at least 98 % of N valid sessions, then 60 s to settle.
  3. One operator unfiltered for 150 s.
  4. One operator filtered to `dport=9001` for 150 s (the generator's first 100 flows).
  5. At 10k and 20k only, up to three direct full-list pulls, 60 s apart, with a 120 s client timeout. The pulls stop at the first failure.
  6. The rest of the 10 minutes with no reads.

  At the end, the generator was set back to 0.
- **Emulation, as in attempt 1:** nobody has the `jw-ro` or `jw-su` passwords. Each "operator" is a NETCONF session as the `jwicket` key account. It sends what J-Wicket's Sessions read sends, with the 5,000 guard and the 30 s gauge, and waits 5 s after each answer. This measures what J-Wicket's reads cost the device, not J-Wicket's daemon. There was no client-side timeout on these reads, so the long lists show their full time.
- **Canary:** as in attempt 1.
- **Go:** the owner approved phase 2 and the 10k/20k pulls on 2026-12-07, then "Resume without four-op" after attempt 1. Claude Code ran it.

## Deviations from the plan

1. **The reads were emulated** (see Setup).
2. **No four-operator step at any size**, by the owner's choice after attempt 1.
3. **Plan sizes versus matching counts:** the device's own 36 to 150 sessions sit on top of the generated ones. At "5k", matching was 5,037 to 5,047, so the guard refused the list there too. **No list of exactly 5,000 was measured**, so the plan's B1 criterion at 5,000 matching sessions is not covered.
4. **Only one direct pull per size:** the runner stops pulling after a failure.

## What happened

Five-second idle (`cpu-idle`, every 5 s):

| Size | No reads (end of size) | One operator, unfiltered | Filtered, 100 rows | Direct pull |
| --- | --- | --- | --- | --- |
| 0 | 72.2 (min 47) | 56.3 (min 18); 20 lists of 20–28 rows, median **2.41 s**, max 2.79 s | 69.3 (min 45); 0 rows, 0.34 s | — |
| 1k | 71.4 (min 49) | 62.0 (min 14); 5 lists of about 1,030 rows: **21.4, 22.9, 24.3, 28.8, 31.4 s** | 64.6 (min 41); median 1.66 s, max 5.11 s | — |
| 2k | 69.3 (min 47) | 60.4 (min 40); 4 lists of about 2,050 rows: **30.3, 30.3, 35.7, 44.5 s** | 63.4 (min 34); median 1.64 s, max 11.29 s | — |
| 5k | 66.7 (min 48) | 64.9 (min 45); 29 reads, summary only (matching > 5,000) | 59.3 (min 41); median 1.65 s, max 18.56 s | — |
| 6k | 65.2 (min 48) | 64.0 (min 45); 29 reads, summary only | 59.7 (min 39); median 2.16 s, max 6.08 s | — |
| 10k | 55.4 (min 37) | 58.9 (min 43); 28 reads, summary only | 53.7 (min 37); median 1.68 s, max 9.03 s | 53.0 (min 40); **timed out at 120 s** |
| 20k | 44.4 (min 33) | 49.4 (min 35); 28 reads, summary only | 44.1 (min 25); median 1.68 s, max 5.84 s | 43.5 (min 37); **timed out at 120 s** |

Notes on the table:

- "No reads" is the stretch from the last read (or pull) of that size to the next size, 17 to 47 samples.
- The counted summary took a median 0.28 to 0.38 s at every size, max 0.54 s. The gauge read took 0.31 to 0.50 s.
- **Idle without reads falls as the table grows:** from 72 at 0 to 65 at 6k, 55 at 10k and 44 at 20k. System time rose from 13 % to 27.5 % and interrupt from 2.7 % to 9.4 %.
  - The generator's packet rate grows with its flow count (20k flows is about 1,000 packets a second), so this run cannot separate table size from traffic rate.
  - Data-plane (SPU) CPU read 0 throughout, as in phase 1.
- **The canary stayed clean:**
  - `show version` took a median 1.20 s, max 2.48 s.
  - `show route summary` took a median 0.51 s, max 0.81 s.
  - The ping lost 1 of 4,245, at about 06:21:16 UTC, in the 10k filtered step. Median 0.98 ms, 95th percentile 12.0 ms, max 35.2 ms.
  - `outbound-ssh` stayed up, and the alarm count stayed at 2 (the baseline).
- **The device's `messages` log for the window** has no `KERNEL`, `chassisd`, `mgd` or `usp_ipc` errors. It has:
  - the hourly IDP scheduled signature update at about 05:23:40 and 06:23:39 UTC (the second fell during the 10k pull; no new version);
  - `jdhcpd` and `nstraced` trace-rotation lines;
  - the runner's own SSH logins.
- **Recovery:** the generator was set to 0 at 06:36:13. At 06:38 there were 36 valid sessions, and routing-engine idle read 68 (five-second) and 74 (one-minute).

## What this says (inferred, one run)

- **On this device the list read's cost is time, not just CPU.** One operator listing 1k or 2k rows kept a list in flight about 80 to 87 % of the time, yet mean idle fell only about 9 points below no reads at that size. That is under B1's 15 points, but B1 is defined at 5,000. The lowest single samples (14 at 1k) came during the lists.
- **`MAX_UNFILTERED` = 5,000 does not fit this platform at J-Wicket's defaults.** The extrapolated list time at 5,000 rows is well past 60 s, and at about 1k to 2k rows the default 30 s RPC timeout is already reached. The plan says a recorded size below 5,000 changes the cap in a pull request with this evidence. Choosing the value is the owner's decision. Raising `rpc_timeout_s` instead would keep a list in flight for a minute or more per poll.
- **The 10k and 20k full pulls** did not show the "idle 0" of the knowledge-base title within 120 s. They also did not finish, so whether the device went on building the reply after the client gave up is not known.
- **The filtered path** (counted summary, gauge, a list of about 100 rows) costs about the same at 20k as at 0.

## Not covered

- A list at exactly 5,000 matching sessions (B1 at 5,000), and four operators at any size above 0.
- J-Wicket in the loop: its timeout handling, floors, the 5,000 refusal through the API, AC-004-02. This needs the operator accounts' passwords.
- Whether the device kept working on a pull after the client timed out, and what a pull at 10k or 20k costs once it finishes.
- Separating table size from packet rate in the no-read idle.
- Repeatability: one run.

## Raw

- `raw/samples.jsonl`: every routing-engine and SPU sample, read, canary, watch, count and pull. Admin account names are replaced with `ADMIN_A` / `ADMIN_B`, and the management address with `LAB_MGMT_IP`.
- `raw/ping-mgmt.raw.txt`: the ping canary, with times in desk local time (UTC−6). The address is redacted.
- `raw/run-stdout.txt`: the runner's console output.
