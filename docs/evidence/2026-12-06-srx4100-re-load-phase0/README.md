# SRX4100 routing-engine load, phase 0: baseline and collector cost, 2026-12-06

**Result: numbers recorded, owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)); nothing passes.** Phase 0 of the [routing-engine load plan](../../test-plans/srx4100-re-load.md) ran on the lab SRX4100. The 70-minute baseline ran to the end with no abort. The CPU-source probe ran twice, each time committed and removed with no net configuration change. Run 1's output was lost. Run 2 captured it: **all three on-box sources work** for a process started by extension-service: `kern.cp_time` through `ctypes`, `kern.cp_time` through `/sbin/sysctl`, and `os.getloadavg()`. The `ctypes` reading's counters are only 32 bits wide (see "The CPU-source probe").

## Setup

- Device: physical lab SRX4100, Junos `25.2R1-S1.4`, standalone, managed by Security Director Cloud. dev4 was installed and running (PID unchanged before and after), and nobody was signed in to J-Wicket. No load generator ran. Addresses, host name, serial and admin names are redacted in `raw/`.
- Collector: [`tools/lab/re_load_collector.py`](../../../tools/lab/re_load_collector.py), run from the workstation over one NETCONF session, schedule `idle:1800:60,c5:1800:5,c1:600:1`. It ran 19:35:14 to 20:45:14 UTC, exit 0.
- Canary: a ping to the management address, once a second, for the whole run (`raw/ping-mgmt.raw.txt`). Every 60 s the collector also timed `show version` and `show route summary` over a separate SSH session.
- Go: the owner approved phase 0, including the probe commit, in chat on 2026-11-30 and again on 2026-12-06. Claude Code ran every step.

## Deviations from the plan

1. **Account.** The collector and the probe step ran as the lab `jwicket` key account (class `super-user`), not a separate read-only account. This was the owner's decision.
2. **"Idle" is not empty.** During the 30-minute idle phase the collector still sampled every 60 s, with a process list every 30 s and the canary every 60 s.
3. **Canary.** It is a ping to the management address plus the two CLI timings. No traffic went through the device, because no lab load hosts exist yet.
4. **The probe ran twice.** Run 1 lost its output, so the owner approved a second run on 2026-12-06 (below).

## Baseline (`raw/samples.jsonl`)

Routing-engine figures come from `get-route-engine-information`. `cpu-idle` is the unsuffixed value and `cpu-idle1` is the `*1` window. Values are mean / median / 95th percentile / minimum.

| Phase | Samples | `cpu-idle` | `cpu-idle1` | `cpu-user` | `cpu-system` | Load average (1 min), mean |
| --- | --- | --- | --- | --- | --- | --- |
| idle, 60 s | 30 | 76.7 / 77 / 80 / 70 | 75.7 / 76 / 78 / 74 | 9.6 | 11.6 | 1.87 |
| c5, 5 s | 360 | 73.3 / 74 / 78 / 54 | 73.3 / 73 / 75 / 70 | 11.2 | 13.0 | 1.89 |
| c1, 1 s | 600 | 66.6 / 67 / 71 / 48 | 66.9 / 67 / 69 / 64 | 15.8 | 14.5 | 2.34 |

- `cpu-background` was 0 and memory utilization 43 % throughout. Data-plane CPU (`spu-cpu-utilization`) was 0 throughout, data-plane memory 42 %, and flow sessions 34 to 197.
- No abort fired. The lowest short-window idle was 48, a single sample in c1. Idle never stayed at or below 10.

## The collector's own cost

Taking the idle phase as the reference, mean routing-engine idle fell by **about 3.4 points** at one sample every 5 s and **about 10 points** at one sample every 1 s. User and system time account for the drop. One sample is two RPCs. The phases ran in a fixed order with no return to idle afterwards, so drift over the 70 minutes is mixed into these figures.

| Read | Phases | Latency, median / 95th percentile / max |
| --- | --- | --- |
| `get-route-engine-information` | all | 0.06–0.07 / 0.11 / 0.22 s |
| `get-performance-summary-information` | all | 0.34–0.35 / 0.42–0.44 / 0.77 s |
| `show system processes extensive` (`rpc.cli`, text) | all | 0.24–0.25 / 0.28–0.32 / 0.34 s |
| CLI `show version` (new SSH session each time) | all | 1.08–1.12 / 1.23–1.32 / 1.32 s, all exit 0 |
| CLI `show route summary` | all | 0.48–0.51 / 0.60–0.63 / 0.65 s, all exit 0 |
| Ping to management address | idle / c5 / c1 | 1.22 / 1.15 / 0.74 ms median; 95th percentile 12.4–12.7 ms; 0 lost of 4,174 |

So `get-route-engine-information`, the `rpc` fallback in Spec 004 5.8, costs about 0.07 s of wall time per call on this release. The data-plane summary costs five times as much.

## What `show system processes extensive` does not give

- The `CPU:` line at the top read **83.1 % idle in every one of 105 snapshots**. It looks like a figure since boot (top's first frame), not a current one. The plan's metric "CPU and load-average header of `show system processes extensive`" therefore says nothing on this release. **Inferred**: Junos documentation was not checked.
- The per-process `WCPU` figures for `mgd`, `sshd` and the Python processes were 0.00 in nearly every snapshot (mgd's highest was 5.27 %). So phase 0 does not measure "mgd CPU" from this command. Phase 2 will need another source, or a CLI form that prints a second frame.

## The CPU-source probe

### Run 1 (`raw/probe-step.raw.txt`, `probe_step.py`)

[`probe_step.py`](probe_step.py), as it ran, did the following with the owner's approval, starting 20:45:30 UTC (device log `raw/device-messages-excerpt.txt`; the device clock is about 33 minutes fast and on CST):

1. It checked that no `cpu_source_probe.py` statement was committed, then copied [`tools/lab/cpu_source_probe.py`](../../../tools/lab/cpu_source_probe.py) to `/var/db/scripts/jet/`. The file's SHA-256 is `05efa636…d9b22a`.
2. It committed `system extensions extension-service application file cpu_source_probe.py` with `username` and `checksum sha-256`, using `commit confirmed 5`. `show | compare rollback 1` shows exactly that stanza.
3. It ran `request extension-service start cpu_source_probe.py`. The call took 10.6 s, the probe's two 5 s samples, and Junos logged `UI_EXTENSION_SERVICE_SIGNALED ... (PID: 50337) exited with return: 0`.
4. It deleted the stanza and committed, which also confirmed step 2. **`show | compare rollback 2` was empty: no net change.**
5. It deleted the file. The extension-service stanza afterwards matches the one before, and dev4 still runs with the same PID.

**The probe's JSON was lost.** Over NETCONF (`rpc.cli`), `request extension-service start` returned only `Extension-service application 'cpu_source_probe.py' started with PID: 50337`; the application's standard output was not in the reply. On 2026-11-24 the same command typed in an interactive CLI printed the runtime probe's output. A clean exit tells us only that the probe did not crash, because it records failures in its JSON rather than exiting non-zero.

The probe step also had a defect: its `get-configuration` filter for `system extensions` returned the whole configuration as text. The raw file was cut down to the extension-service stanza before it was committed, and no other part of the configuration is in this record.

### Run 2 (`raw/probe-step-run2.raw.txt`, `probe_step_run2.py`)

The owner approved a second run on 2026-12-06. It started at 22:28:35 UTC; the device log is `raw/device-messages-run2-excerpt.txt`. [`probe_step_run2.py`](probe_step_run2.py) differs from run 1 in two ways:

- It reads the stanza with CLI `show configuration system extensions`, and refuses if the reply contains login or password lines.
- It types `request extension-service start` in an SSH CLI session with a terminal (`ssh -tt`).

The steps and results otherwise match run 1:

- The same file and digest, committed with `confirmed 5`.
- PID 1339, exit 0.
- The stanza deleted, with `show | compare rollback 2` empty.
- The file deleted, the stanza unchanged, and dev4 on the same PID.

The probe's output (Python 3.7.10, `cpu_count` 2, both samples 5 s apart):

| Source | Status | Read time, first / second | Busy between the two samples |
| --- | --- | --- | --- |
| `kern.cp_time` through `ctypes` `sysctlbyname` (`import ctypes` took 13 ms) | ok | 59.9 / 21.2 ms | 25.7 % |
| `kern.cp_time` through `/sbin/sysctl -n`, argument list, empty environment | ok | 8.0 / 11.7 ms | 23.3 % |
| `os.getloadavg()` | ok | 0.01 ms | n/a; 2.26, 1.82, 1.79 |

Both busy figures agree with the routing-engine RPC's idle of about 74 to 77 % in the baseline.

**The `ctypes` counters are 32 bits wide.** The idle counter read through `ctypes` was 1,867,560,255. Through `/sbin/sysctl`, a moment later, it was 6,162,528,499, which is 2³² more. The other four counters match. The reader declares `c_long × 5`, and its size check (the kernel must fill exactly `sizeof` the array) passed. So `c_long` is 4 bytes in the on-box Python, and the kernel gives that process 32-bit counters. This device has been up about 337 days, so the idle counter has wrapped once. **Inferred:** at the idle rate seen here, about 190 ticks/s, it wraps about every 260 days. The probe's `busy_share` gives no result when any counter goes backwards, so a wrap costs one sample and never gives a wrong figure. A daemon reading `ctypes` needs the same guard, or differences taken modulo 2³². `/sbin/sysctl` prints the full 64-bit values, but it starts a process, which the bundle's "no subprocess" control rules out.

## Not covered

- How the CPU sources behave under load, or across a counter wrap: run 2 is one pair of samples on a quiet routing engine.
- mgd's CPU share, and the live figure from the CPU header of the process list (above).
- The device system log during the baseline, which abort criterion 4 later compares against, and the Security Director Cloud `outbound-ssh` session: neither was recorded in phase 0.
- Traffic through the device, and any load: phases 2 to 4 wait for lab load hosts.
- Repeatability: one run, one afternoon, phases in a fixed order.
