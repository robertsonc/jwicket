# Sessions browser check for AC-004-20, 12 December 2026 (Central)

**AC-004-20 remains open.** The refusal and both backup-copy cases worked on fixtures.
The read time and polling state were visible at both widths tested. Fast scrolling at 2,000
rows still needs review. This check covers Sessions and the shared controls used there.
The owner retains sign-off.

## Run

Codex ran Playwright with headless Chromium 140.0.7339.0 on Linux on 13 December 2026
around 02:20–02:22 UTC. The checkout started at `c7238b3` with the Sessions changes
(Git blobs `d7fd044` for sessions.js and `f6bb619` for sessions.css).
The browser used DejaVu Sans Mono as its fixed font and DejaVu Sans as its standard font via
DevTools Page.setFontFamilies because the headless environment lacked a working monospace
default. The desktop viewport was 1440 × 900. The phone used 375 × 812 with mobile and touch
emulation. There were no observed console errors, page errors or securitypolicyviolation events
(listeners registered before navigation). All data were synthetic. This written record omits the screenshots required for full acceptance.

To repeat the ordinary cases, run `make dev DEV_FIXTURE=tests/fixtures/branch` from the checkout.
Open the loopback server, sign in as admin with a nonempty fixture password and select Sessions.
Restart with each named fixture and use a fresh browser context for each user. Only the two
browser-only probes below changed responses. No SRX, bundle, release or device qualification
was involved.

## Results

IDs refer to [Spec 004, section 8](../../specs/004-live-sessions-and-logs.md#8-ui-requirements).
Partial means some part of the requirement remains unverified.

| UI-004 | Result | Observations and limits |
| --- | --- | --- |
| 01 | Partial | The combined query in 02 ran. The full grammar and inline error positions still need coverage in this run. |
| 02 | Partial | Only `dport=443` reached the sessions request for `dport:443 (src:10.10.0.0/16 OR policy:publish-web) bytes>1k`. The view labelled the port as device and `-policy:allow-web` as browser in the facet test. Colours across schemes remain unchecked. |
| 03 | Partial | Typing `pol`, Down and Enter inserted `policy:` and suggested allow-web and publish-web. Operator and interface suggestions remain unchecked. |
| 04 | Partial | Phone and desktop showed the time and LIVE. Choices were 2, 5 (default), 10 and 30 s. At 2 s two requests were 2.116 s apart. PAUSED stopped reads for 2.7 s. Resume restarted them. Hidden tabs, server minimums and 429 were outside this browser run. |
| 05 | Partial | The hash carried query, backup visibility and selection. Storage held interval, columns or facet preferences only. Explicit save and sign-out remain unchecked here. |
| 06 | Partial | Fixture banner and identity appeared, including auditor with an explicit explanation for missing zones on branch. No lab token. |
| 10 | Partial | Active/max, trend and new/ended counts updated. The cluster showed 92 and 90 active and used 92 as the headline. No truncation or nonzero failed count observed. |
| 11 | Pass | branch-edge refused 953 matches, explained the data-plane transfer and offered device filters. Clicking UDP applied `proto:udp` and listed one. Setting `src:10.20.0.10` instead listed 389. |
| 12 | Partial | branch-edge showed denied for sessions-denied and retry in 15 seconds after a summary failure for sessions-failed. log-states showed unsupported. Other count reasons, filter rejection and stale rows remain unchecked. |
| 13 | Partial | Columns → Validity showed Pending. The corresponding status dot had class warn and background rgb(161, 75, 5). See timing below. Sorting, density, holding order and all column combinations were outside this run. |
| 14 | Pass on sampled cells | Hover exposed the controls. Clicking baseline-dns then Alt-clicking the source produced `policy:baseline-dns -src:10.10.0.11`. |
| 15 | Partial | A row persisted for exactly one poll after removal (below). History lifetime and visual animation remain unchecked. |
| 16 | Pass | cluster-lsys hid 92 copies by default. Show backup copies exposed inferred zero-counter copies and node1 session 41820736, explicitly marked Backup. |
| 17 | Pass | All six top-eight groups appeared. Clicking port 443 then Alt-clicking allow-web yielded `dport:443 -policy:allow-web`, showing 6 of 77. |
| 18 | Partial | Selecting the backup opened both wings, translated addresses, counters, timeout, Backup, Valid and node1. Navigation, clipboard, extra fields and sparkline history remain unchecked. |
| 19 | Pass | Both CSV and JSON downloads reported one filtered row, branch-fw-01, admin, the read timestamp and the query from 14. |

## Browser-only probes

For the lifecycle check, Playwright intercepted three branch session replies. From the first
four rows A, B, C, D it supplied ABC, BCD, BCD, with manual refresh between reads.
ID 321752 (A) was present, then had class sx-ended and the label “ended since the last poll”,
then disappeared. ID 323058 (D) had class sx-new on the second read only.

For the stress check, the server's 500-session safety limit stayed unchanged.
Playwright cycled through a branch reply to supply 2,000 rows with distinct IDs starting at
1000000, setting the summary active, matching, returned, sessions_returned and device_count
values to 2,000 in the browser response. Polling was paused. The grid reported 2,001 rows
including its header. At most 32 data rows were mounted at a sampled frame.

Each pass sampled 120 consecutive requestAnimationFrame intervals. The first set scrollTop
to the scrollable range times frame index divided by 120, reaching row index 2,001.
The second restarted at zero and moved one 28 px row per frame.

| Scroll | Median | p95 | Max | Intervals over 25 ms |
| --- | ---: | ---: | ---: | ---: |
| Full range | 16.7 ms | 33.4 ms | 50.1 ms | 19 |
| One row per frame | 16.7 ms | 16.8 ms | 33.4 ms | 5 |

These are callback gaps on a shared host. They do not establish physical display timing,
smoothness during live refresh or support for retrieving 2,000 sessions from a device.
