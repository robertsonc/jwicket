# Measure CPU during a Sessions read

**Dev10 · #167 · Q-LOAD-02 and Q-LOAD-04 remain open.** A slow RPC can spend most
of its time waiting. Compare elapsed time with CPU charged to the HTTP handler thread
before choosing what to optimize.

## What the two clocks cover

[The Sessions handler](../../src/jwicket/live.py) records milliseconds for a list
that returns HTTP 200, including a refused or failed panel.

| Field | Scope | How to count it |
| --- | --- | --- |
| `meta.timing_ms` | Elapsed time for the original read | Once per `sample_id` within the same authorized query |
| `meta.thread_cpu_ms` | CPU consumed by the original handler thread in each measured stage | Same observation as the elapsed timings. A joined response or cache hit retains these values. |
| `Server-Timing` metrics `encode` and `encode-thread-cpu` | Elapsed and handler CPU time during JSON response creation | Once per delivery, including joins and cache hits |

The optional `time.thread_time_ns` clock excludes sleep and other threads. Durations
are rounded to 0.001 ms. An absent, failing or regressing clock leaves affected CPU
metrics absent. An empty CPU object means no stages could be timed with that clock.
A measured zero is valid. The handler never substitutes process CPU time.

| Where | Is `time.thread_time_ns` there? |
| --- | --- |
| Python | Added in 3.7 for Windows, Linux and Unix systems with `CLOCK_THREAD_CPUTIME_ID` ([documented](https://docs.python.org/3.7/library/time.html#time.thread_time)). J-Wicket treats it as optional. |
| SRX4100, Junos 25.2R1-S1.4, dev10 | Present: all nine reads of 20 December reported CPU for every stage ([evidence](../evidence/2026-12-20-srx4100-dev10/README.md#session-acquisition-and-cpu-attribution)). That the clock is per-thread there is **inferred** from its definition. Its cost per call is **unknown**. |
| Any other platform or release | **Unknown** until read on that build. |

`read_total` includes the device turns, guard and nested stages. Do not sum it with
its components. `list_wait` covers waiting for the list slot. `list_rpc` can include
XML decoding in the calling thread. ncclient receives and frames a reply on its session thread and
paramiko decrypts it on another, while the handler waits (**verified** in the source of PyEZ 2.8.3
with ncclient 0.7.1 and paramiko 3.5.1; the versions on a device are **unknown**). `list_rpc` CPU therefore leaves that
work out. `normalize` starts with an existing XML tree.
Other transport threads, other processes, socket writes, browser work and time
outside the instrumented regions remain unassigned. Wall time minus handler CPU
cannot identify which component held up a read. The lab driver records that difference per stage as
`unattributed_ms`, and leaves out a stage that lacks either reading. It is not CPU time.

## Checks

1. Run the [fixture tests](../../tests/test_session_timing.py) and
   [joined-read tests](../../tests/test_live.py) from the repository root with
   `PYTHONPATH=src:tests python3 -m unittest test_session_timing test_live.SlowListTests`.
   The controlled clocks include a 125 ms list RPC with 0.05 ms CPU, a 4.125 ms
   normalization with 4 ms CPU, a zero-CPU slot wait, a measured failure, cache
   reuse, multiple deliveries and unavailable clocks.
   [The scope tests](../../tests/test_session_cpu_scope.py) (`test_session_cpu_scope`) use the real clocks:
   a stage that sleeps, stages that burn CPU, two readers at once, a transport thread that works while
   the handler waits, and a Python that has only a process clock.
2. For a local overhead check, alternate the base and candidate handlers using
   the same synthetic 500-row list and distinct session IDs. Freeze the wall
   timestamp, advance beyond reuse between reads and compare decoded responses
   after removing diagnostic fields. Check RPC totals, body lengths and handler
   thread CPU across repeated reads after warmup. Keep this separate from device
   performance evidence.

   Measured 2026-12-22 on one shared Linux x86-64 development machine, with fixture replies and the
   clock switched on and off in alternate reads of the same 500-row list:

   | | Python 3.7.17 | Python 3.13.18 |
   | --- | ---: | ---: |
   | Clock reads per unfiltered list, encoding included (any row count) | 12 | 12 |
   | One clock read | 0.23 µs | 0.22 µs |
   | Added per read, stages timed with nothing inside them | 5.5 µs | 4.7 µs |
   | Handler CPU per read, clock off (median) | 25.7 ms | 11.2 ms |
   | Clock on minus clock off, median of pairs | 0.03 ms (368 pairs) | 0.04 ms (869 pairs) |

   The paired difference is inside the noise: on 3.13 its middle half ran from -0.07 to +0.14 ms. This
   says nothing about the cost on an SRX. For that, run
   [`cpu_source_probe.py`](../../tools/lab/cpu_source_probe.py) by the phase 0 procedure of the
   [load plan](srx4100-re-load.md#4-phases) and read `thread_clock`: 12 times `us_per_call` estimates the
   cost of the clock calls per unfiltered read. `sleep_ms` and `other_thread_ms` should be far below
   `own_work_ms`; if `other_thread_ms` is not, the clock is not per-thread and no stage CPU from that build
   can be used.
3. For a hardware comparison follow the [load plan](srx4100-re-load.md), including
   its baseline, path canary and stop criteria. Record CPU clock coverage on the
   actual build. For each matched observation window, account for the original
   reads and each delivery separately. Compare aggregate handler CPU seconds with
   process CPU over the same interval. Keep process and RE denominators explicit.
   Record unmeasured work, clock gaps and refused reads. A missing clock or sparse
   process sample leaves hardware attribution open.

## Reconcile a lab window

Use a polling window and an idle window of the same length, load and collector. All figures are
seconds of one core.

1. **Handler, H.** Add `thread_cpu_ms.read_total` once per `sample_id` and operator, and
   `encode_thread_cpu_ms` once per delivery. Leave out a read that crosses either end and say how many.
   If any read lacks CPU, H is a lower bound.
2. **Daemon process, P.** Take the cumulative CPU of the J-Wicket listener's own PID, last snapshot
   minus first. Identify the PID from the listening port, not from the name `python3`. If P is
   below H by more than the counter's resolution, the process or the window is wrong: stop there.
3. **Daemon work outside the timed stages: P − H.** Transport threads, TLS and socket writes, the
   pressure sampler, sign-in and other views. Report the sum. Do not split it or divide it by reads.
4. **System, S.** Busy share times the number of CPUs times the window, for each window. Added busy is
   the polling window's S minus the idle window's.
5. **Unattributed.** Added busy minus the same difference in P, `mgd`, `sshd` and every other process
   with both snapshots. Report it with its sign, and count processes that started or ended in the
   window. Never assign it, or P, to one request.

The 20 December record shows why step 2 comes first. Its nine reads and their encodings add to
2.15 s of handler CPU in the 184 s polling window. Its `python3` group used 0.51% of one core over 170 s,
about 0.87 s. That group therefore probably does not include the listener (**inferred**; the record
already says it was not verified), and no reconciliation can be made from it.
