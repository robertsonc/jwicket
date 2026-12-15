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

`read_total` includes the device turns, guard and nested stages. Do not sum it with
its components. `list_wait` covers waiting for the list slot. `list_rpc` can include
XML decoding in the calling thread. `normalize` starts with an existing XML tree.
Other transport threads, other processes, socket writes, browser work and time
outside the instrumented regions remain unassigned. Wall time minus handler CPU
cannot identify which component held up a read.

## Checks

1. Run the [fixture tests](../../tests/test_session_timing.py) and
   [joined-read tests](../../tests/test_live.py) from the repository root with
   `PYTHONPATH=src:tests python3 -m unittest test_session_timing test_live.SlowListTests`.
   The controlled clocks include a 125 ms list RPC with 0.05 ms CPU, a 4.125 ms
   normalization with 4 ms CPU, a zero-CPU slot wait, a measured failure, cache
   reuse, multiple deliveries and unavailable clocks.
2. For a local overhead check, alternate the base and candidate handlers using
   the same synthetic 500-row list and distinct session IDs. Freeze the wall
   timestamp, advance beyond reuse between reads and compare decoded responses
   after removing diagnostic fields. Check RPC totals, body lengths and handler
   thread CPU across repeated reads after warmup. Keep this separate from device
   performance evidence.
3. For a hardware comparison follow the [load plan](srx4100-re-load.md), including
   its baseline, path canary and stop criteria. Record CPU clock coverage on the
   actual build. For each matched observation window, account for the original
   reads and each delivery separately. Compare aggregate handler CPU seconds with
   process CPU over the same interval. Keep process and RE denominators explicit.
   Record unmeasured work, clock gaps and refused reads. A missing clock or sparse
   process sample leaves hardware attribution open.
