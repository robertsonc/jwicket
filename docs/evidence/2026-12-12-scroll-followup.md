# Sessions rendering follow-up, 12 December 2026 (Central)

UI-004-13 remains partial. On a large scroll, several new rows can show the same
policy, protocol, application, validity or pair of zones. The candidate builds each
such label once per group of newly mounted rows and clones it for duplicates. It
discards the lookup maps before the next scroll or poll. The existing keyed rows
keep their focus and live updates.

## Browser observations

Codex repeated the [original crossover](2026-12-12-scroll.md#repeat-the-check)
with Linux, Python Playwright 1.62.0 and headless Chromium 140.0.7339.0 on
13 December UTC. The baseline was `169bc9b`. The candidate applied only the change
to batch repeated labels in `src/jwicket/static/js/views/sessions.js`
(resulting blob `62501f73379f03a64cba18e659a1883ce6b5da89`).
Separate changes to panel focus were absent from both snapshots.
The browser replayed 2,000 synthetic rows. The server retained its 500-session
limit and no device was involved.

Explicit calls to `document.createElement` in the 50-jump probe fell by 20.4%.
Cloning still creates nodes internally. Full-range passes had **114** intervals
over 25 ms on the candidate and **60** on the baseline. At one row per frame
the totals were **7** and **36** respectively. The one-row case usually mounts
one new row and bypasses this optimization. The variability on this shared host
precludes claiming smoother scrolling.

Median, p95 and maximum frame callback intervals are in milliseconds. Slow counts
intervals over 25 ms per 120 intervals. Calls counts explicit element creation in
the separate jump probe.

| Series | Run | Version | Full median | p95 | Max | Slow | Row median | p95 | Max | Slow | Calls |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | Baseline | 16.7 | 50 | 66.7 | 32 | 16.7 | 33.3 | 50.1 | 8 | 41882 |
| 1 | 2 | Candidate | 16.7 | 33.3 | 133.4 | 13 | 16.7 | 16.7 | 33.4 | 2 | 33344 |
| 1 | 3 | Candidate | 16.7 | 33.4 | 50 | 31 | 16.7 | 16.8 | 33.4 | 4 | 33344 |
| 1 | 4 | Baseline | 16.7 | 33.4 | 66.8 | 13 | 16.7 | 16.8 | 50 | 3 | 41882 |
| 2 | 1 | Candidate | 16.7 | 16.8 | 133.3 | 6 | 16.7 | 16.8 | 16.8 | 0 | 33343 |
| 2 | 2 | Baseline | 16.7 | 16.8 | 33.4 | 5 | 16.7 | 33.3 | 33.4 | 13 | 41901 |
| 2 | 3 | Baseline | 16.7 | 33.3 | 150 | 10 | 16.7 | 33.4 | 83.3 | 12 | 41901 |
| 2 | 4 | Candidate | 33.2 | 33.4 | 133.3 | 64 | 16.7 | 16.8 | 50 | 1 | 33343 |

Every pass mounted at most 32 rows. All full traversals reached ARIA index 2,001.
The keyboard sequence, pinned focus, panel return to row 3, column rebuild and
refresh to Pending on row 923 matched the earlier run on both versions. No page,
console or CSP errors appeared.

## Scripting time

To measure JavaScript work separately, repeat both series with the same driver,
passing `{'timeDomain':'threadTicks'}` as the second argument to
`cdp.send('Performance.enable')`. Read `ScriptDuration` in place of
`RecalcStyleCount`, use `for step in (0, 0)` for two full passes per run, and
close the context after the two passes, skipping the keyboard and jump checks.
Multiply each difference by 1,000 for milliseconds. Each pair includes a first
pass and a repeat on the same page. This measures Chromium scripting, including
reset and settling, and excludes most layout and paint work.

| Series | Run | Version | First pass (ms) | Repeat (ms) |
| --- | ---: | --- | ---: | ---: |
| 1 | 1 | Baseline | 579.1 | 574.9 |
| 1 | 2 | Candidate | 508.0 | 418.4 |
| 1 | 3 | Candidate | 283.0 | 317.3 |
| 1 | 4 | Baseline | 346.8 | 383.8 |
| 2 | 1 | Candidate | 298.5 | 288.0 |
| 2 | 2 | Baseline | 298.6 | 367.6 |
| 2 | 3 | Baseline | 269.9 | 344.7 |
| 2 | 4 | Candidate | 327.4 | 315.6 |

Across eight full passes per version, the median scripting time fell from
357.2 ms to 316.4 ms (11.4%). The mean fell from 395.7 ms to 344.5 ms.
The ranges overlap and the gain depends on how many labels repeat. A controlled
run during live refresh is still needed before signing off on responsiveness.
