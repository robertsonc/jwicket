# Zone pair drill-down, December 12, 2026 (Central)

These checks cover parts of [Spec 009](../specs/009-zone-pairs.md#12-ui-requirements).
AC-009-05 and AC-009-06 remain open. The earlier [motion check](2026-12-12-zone-motion.md)
covers the visual scale separately.

## Method

Use the loopback development server for each fixture, with a fresh Chromium context
per account. The driver used Python Playwright 1.62.0, headless Chromium 140.0.7339.0
at 1440 × 900 on Linux and DejaVu Sans and DejaVu Sans Mono via Page.setFontFamilies.
All data were synthetic. Counts vary by fixture time.

Start on Sessions. After the initial list, observe API requests while pressing Enter on
Zone pairs, waiting 150 ms, performing the actions below and returning to Table with Enter.
No API requests occurred in those six short windows. The table returned in every case.
This does not measure read equivalence across multiple poll cycles or routing-engine load.

| Fixture and account | Observation |
| --- | --- |
| branch, admin | 138 of 138 mapped. Select trust as source, enter the first populated cell, swap and return to Matrix. The source stayed trust and focus returned to the initiating trust to dmz cell with 20 sessions. |
| branch, auditor | All 136 rows were unknown. The first row under Zone unknown explained that policy inventory was unavailable. |
| branch-edge, admin | The table retained its refusal for 952 matches with the 500-session limit. No pair totals appeared. |
| branch-edge, sessions-denied | The table retained the login-class denial. No matrix appeared. |
| cluster-lsys, admin | 98 mapped, with 98 backup copies counted separately. |
| cluster-lsys, lsys-a-admin | 97 mapped, with 97 backup copies counted separately. |

## Baselines and selection

On a separate branch admin run, open trust to dmz by keyboard. Both directions showed
Awaiting second sample for all 20 sessions on the first read. Swap showed dmz to trust.
Matrix returned focus to the initiating cell. Reopen the pair and wait for another poll.
The forward and reply lanes reported 11.062 and 143.425 pps respectively, with 0.064 and
0.804 Mbps. Selecting the first host and Unidentified narrowed the list to eight rows
with zero pending at a 5.334 s interval. Enter on the first row opened its session detail.

The [unit cases](../../tests/js/zonepairs.test.mjs) cover partial zero totals, missing counters,
idle lanes, empty selections and reused IDs. The browser checks did not exercise a screen
reader, exact 500/501 boundary, full theme matrix or device traffic.
