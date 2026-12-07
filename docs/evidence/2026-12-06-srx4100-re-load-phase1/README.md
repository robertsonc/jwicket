# SRX4100 routing-engine load, phase 1: window semantics and the local figure, 2026-12-06

**Result: numbers recorded, owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)); nothing passes.** Phase 1 of the [routing-engine load plan](../../test-plans/srx4100-re-load.md) ran on the lab SRX4100 22:40:02 to 23:00:02 UTC with no abort. It names what each of the RPC's CPU windows is, shows how each one responds to a 60 s burst of list pulls, and compares a local `kern.cp_time` figure with the CLI. **A plain average over the window's nominal length does not stay within B6 (5 points) of the CLI at every sample, in either the 5-second or the 1-minute window.**

## Setup

- Device, release and account: as in [phase 0](../2026-12-06-srx4100-re-load-phase0/README.md). dev4 was installed and running, and nobody was signed in to J-Wicket. There was no load generator; the flow table held 18 to 35 sessions.
- Run: [`tools/lab/re_window_phase1.py`](../../../tools/lab/re_window_phase1.py) with the defaults: 180 s quiet, a 60 s burst, then 960 s after. Every second it read three things over one NETCONF session, in this order, about 0.4 s in total:
  - `get-route-engine-information` (median 0.069 s);
  - CLI `show chassis routing-engine` as text (0.173 s);
  - `sysctl -n kern.cp_time` through `request-shell-execute` (0.148 s).
- Burst: `get-flow-session-information` back to back over a second NETCONF session, one pull at a time. It ran from 22:43:02.6 to 22:44:07.1 UTC (64.5 s, because the last pull overran) and made 22 pulls.
- Canary: a ping to the management address every second, and a timed `show version` and `show route summary` every 60 s.
- Go: the owner approved phase 1 in chat on 2026-12-06. Claude Code ran it. It made no configuration change.
- Analysis: [`analyze.py`](analyze.py), run on `raw/samples.jsonl`.

## Deviations from the plan

1. **The local figure.** The plan names the CPU line of `show system processes extensive` as the local figure. Phase 0 showed that this line never changes on this release. This run reads `kern.cp_time` instead, the counters a local sampler would difference. It reads them as 64-bit values through `/sbin/sysctl`, run by `request-shell-execute` from the desk; a `ctypes` sampler on the box would see the same counters truncated to 32 bits (phase 0, run 2). Only the run's 1 s spacing limits the local figure's time resolution.
2. **Account and canary:** as in phase 0 (the `jwicket` key account; no traffic through the device).
3. **The "quiet" level includes the run's own reads**, three each second. Five-second idle was 67 before the burst, against 77 in phase 0's idle phase.

## What each window is

**Fact, 1,200 samples.** Each XML field matches the CLI block with the same window, read about 0.1 s later:

| XML field | CLI block | Identical in |
| --- | --- | --- |
| `cpu-idle` (no suffix) | `5 sec CPU utilization` | 1,166 of 1,200 (the rest within 15 points: the window moved between the two reads) |
| `cpu-idle1` | `1 min CPU utilization` | 1,184 of 1,200 (the rest within 2) |
| `cpu-idle2` | `5 min CPU utilization` | 1,200 |
| `cpu-idle3` | `15 min CPU utilization` | 1,200 |

**How each window behaves**, from fitting the local 1 s busy series to the CLI. The fits are **inferred**; the drops are measured. "Busy" is 100 minus idle.

| Window | Drop in idle during the burst | Best plain average | Best exponential fit | What it behaves like |
| --- | --- | --- | --- | --- |
| 5 sec | 67 → 17, lowest at +7 s; back within 2 points at +72 s | 6 s, ending 2 s before the read: 94 % of samples within 5 points, worst 18 | — | An average of about 5 to 6 s, about 2 s old when read |
| 1 min | 67 → 32, lowest at +57 s; back at +137 s | 60 s: 97 % within 5, worst 9.7 | τ 30 s: 99.5 % within 5, worst 6.8 | Exponential, time constant about 30 s |
| 5 min | 71 → 55 at +62 s; not back by the end | 300 s: 95 % within 5, worst 5.9 | τ 120 s: all within 5, worst 1.7 | Exponential, time constant about 2 min |
| 15 min | 73 → 66 at +62 s; not back by the end | 900 s: all within 5, worst 3.4, but 2.3 points high on average | τ 180 s (longest that fits a 16-minute tail) | Much faster than its name: a 60 s burst moved it 7 points, which implies a time constant of about 5 min, not 15 |

For the slow windows: a burst about 37 points above the quiet level for 60 s would move a 15-minute plain average by about 2.5 points. The 15-minute window moved 7.2. The 5-minute window's 15.6-point drop fits a time constant of about 120 s. So the 5- and 15-minute windows react more like 2- and 5-minute decays than their names suggest. **Inferred**: these come from fits on one burst, and Junos documentation was not checked.

## The local figure against the CLI (B6, 5 points, AC-004-37 part)

| Window | Local figure | Samples within 5 points | Worst difference |
| --- | --- | --- | --- |
| 5 sec | `cp_time` difference over the last 5 s | 1,020 of 1,195 (85 %) | 30.9 |
| 5 sec | over 6 s, ending 2 s earlier (best plain average) | 1,119 of 1,192 (94 %) | 18.0 |
| 1 min | over the last 60 s | 1,118 of 1,152 (97 %) | 9.7 |
| 1 min | exponential, τ 30 s | 1,105 of 1,110 (99.5 %) | 6.8 |

The plan's criterion is "within B6 at every phase-1 sample, in both windows". No local figure tried here meets it. Most 5-second misses (145 of 175) came in the quiet time, as short spikes the 1 s read spacing and the CLI's 2 s lag catch at different moments. The 1-minute misses come just after the burst starts and for about 30 s after it ends, where a 60 s plain average turns faster than the CLI does. Under ADR 0017 this record passes nothing, and whether B6 or the local figure's definition should change is a decision for review, not for this record.

## Load average and the burst

| Load average | Before the burst (mean) | Peak after the burst start | Back within 10 % of before |
| --- | --- | --- | --- |
| 1 minute | 2.57 | 3.74 at +0 s (already high as the burst began) | +127 s |
| 5 minute | 2.01 | 2.68 at +117 s | +667 s |
| 15 minute | 1.88 | 2.27 at +407 s | +898 s |

The load average counts runnable processes, not CPU share. Its 5- and 15-minute figures peaked 2 and 7 minutes after a 1-minute burst, so they lag far behind the CPU windows. The 1-minute figure was noisy before the burst.

## The burst itself, and the canary

- 22 list pulls of 18 to 35 sessions, median **2.61 s** each, max 7.28 s. One pull after another took five-second idle from 67 to 17. The local 1 s busy figure averaged 70 % during the burst, with a peak of 89 %. Idle never reached 10, so no abort fired. This is the cost of the list read at a very small table size, and it bears on Q-LOAD-02 and phase 2's limit of one pull a minute.
- CLI `show version` stayed at or below 1.31 s and `show route summary` at or below 0.61 s, all exit 0. The ping lost 0 of 1,195, with median 0.74 ms, 95th percentile 12.4 ms and max 24.7 ms.

## Not covered

- More than one burst, any other burst shape, or a larger table. The window fits rest on one 60 s step and a 16-minute tail, too short to pin the 15-minute window.
- A `ctypes` sampler running on the box. The local figure here is the same counters read from the desk once a second.
- Junos documentation of how the windows are computed.
- Traffic through the device, and anything with J-Wicket's own reads: phases 2 to 4.
