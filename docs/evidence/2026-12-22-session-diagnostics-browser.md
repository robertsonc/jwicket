# Sessions polling diagnostics in Chromium, December 22, 2026 (UTC)

**Fixture browser check, not a sign-off.** All data was synthetic and no device was contacted. The
rendered Polling diagnostics panel agreed with the replies it received and with a separate log of the
calls the fixture device received. [AC-004-43 and AC-004-44](../specs/004-live-sessions-and-logs.md#10-acceptance-tests),
Q-LOAD-01 and Q-LOAD-02 stay open for hardware.

## Method

Playwright 1.63.0 ran headless Chromium 158.0.8127.36 at 1440 × 980 on Linux against the loopback
development server (Python 3.13.18, `branch` fixture, user `admin`). The page used Git blobs `e56ba2d` for
[polling.js](../../src/jwicket/static/js/widgets/polling.js) and `ed252c6` for
[sessions.js](../../src/jwicket/static/js/views/sessions.js). The server used `eb116d5` for
[live.py](../../src/jwicket/live.py).

A launcher outside the repository wrapped the fixture device. It wrote one line for each
`get-flow-session-information` call, with its summary flag and whether it had a filter, then delayed the
reply by a chosen time. It could also raise the count above the 500-session guard, time out the list or
deny the summary. Reads came from the view's own first poll, its Refresh event and, at the end, its 15 s
timer. The driver recorded every rendered delivery and every `/api/sessions` list reply.

## Observations

| Check | Result |
| --- | --- |
| Latest, p50 and p95 | Six fresh reads with different list delays gave six timed reads. Read p50 391.35 ms and p95 992.2 ms, and the list stage's 334.42 ms and 934.42 ms (n=6), equalled the nearest rank computed from the replies. Latest equalled the last reply |
| Stage coverage | The skipped gauge showed a dash. After three filtered reads with one gauge refresh, p50 mode showed the gauge with n=1 and the list with n=3 |
| Receipt gap | 2.28 s shown against 2.282 s between replies. 15.2 s and 15.25 s on the 15 s timer |
| Two tabs, one read | Both replies had the same sample ID and the device received 2 calls. One tab showed Fresh read with 2 new RPC attempts, the other Joined read with 0. Each tab's timed reads rose by one |
| Cache hit in the second tab | 0 new attempts, no device call, timed reads unchanged and the receipt age kept running |
| Refused, failed and denied reads | 1 / 0 / 0, 1 / 0 / 1 and 1 / 0 / 0 for summary / gauge / list, matching the device log. No sample was added, and the fresh read after the refusal showed no gap |
| Pause and hidden tab | Each cleared the gap. The first read afterwards counted without one |
| Device filter | `dport:443` reset the window to one read. The device received a filtered summary and a filtered list, then an unfiltered gauge once the cached one had expired (1 / 1 / 1) |
| Whole run | 22 deliveries across both tabs showed 39 new RPC attempts in total. The device log held 21 summaries and 18 lists, also 39. Counting `rpc_attempts` once per sample ID gave 20 summaries, 1 gauge and 18 lists |

The run recorded no console error, uncaught exception or CSP violation. The diagnostics fields held no address, and
browser storage held no sample ID.

## Limits

- Hidden state was simulated by overriding `document.hidden` and dispatching `visibilitychange`. Headless
  Chromium does not hide a background tab.
- Delays were artificial, so no duration here predicts a device's. The instrumentation's cost on the
  box was not measured.
- HTTP errors after device work (a busy list slot, pressure, a lost session) carry no counts. Fixture
  tests cover them in [`test_session_rpc_counts.py`](../../tests/test_session_rpc_counts.py), not this run.
