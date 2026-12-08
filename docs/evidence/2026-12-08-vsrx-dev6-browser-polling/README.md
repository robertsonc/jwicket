# Q-LOAD-03: dev6 browser polling on vSRX 24.4R2.21

**Partial, not certified.** Sessions at the shipped 5-second default exceeded the owner-approved
5 KiB/min byte limit and the existing L8 30-line limit when counting total log growth. Sessions at
10 seconds met the byte limit only; at 30 seconds it met both. The Logs 5-second default met both.
Stock Overview was inconsistent across runs. A browser-only 15-second Sessions candidate met
both limits in one window. No defaults changed; other matrix rows and certification remain open.

## Build and method

- Standalone disposable vSRX, Junos 24.4R2.21, exact published and attested
  [v0.1.0.dev6](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev6), source
  `0e86c9da013d1fc777c2db54fbae4fbe578080d5`. The daemon checksum is
  `53f46d2a77764554834e75bdb35dbd0f36e6c35545145f6e39a17cb8779fb959`.
- Playwright drove Chrome 146.0.7680.80 through the actual UI over pinned HTTPS.
  One temporary Junos super-user signed in on the disposable VM; device reads used on-box NETCONF.
  No HTTP polling was synthesized. The Logs view tailed `messages`.
- Took a matched idle window with each view paused and the operator signed in. Both idle windows
  had zero growth in `interactive-commands`. Enabled `authorization info` for `messages` and
  `interactive-commands any` for `interactive-commands`; neither file had a size override.
  Verified log identity across each window; an SSH observer counted byte deltas and command
  tags from both files. No raw device logs, headers, credentials or cookies are retained here.
- Kept L8 unchanged (30 added lines/min at default); separately applied the owner's December 8
  instruction before this run: at most 5 KiB/min of total `interactive-commands` growth above idle
  for one operator with one view open. Counted all added lines conservatively for L8 and also
  report tagged command lines separately.

## Results

All 129 polling requests returned a successful view result; the single manual Policies inventory
refresh also succeeded and wrote four explicit command entries (two configuration reads, one
software-information read and one chassis-cluster-status read). Sign-out returned HTTP 200.

| View | Selected interval | OK / requests | Median browser gap | Explicit command lines/min | Added total lines/min | Added KiB/min | Window vs both limits |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Sessions | 2 s | 29/29 | 2.64 s | 46.4 | 139.2 | 15.86 | Over both |
| Sessions | 5 s | 18/18 | 5.63 s | 21.6 | 64.8 | 7.38 | Over both |
| Sessions | 10 s | 10/10 | 10.63 s | 12.0 | 36.0 | 4.10 | Over line limit |
| Sessions | 30 s | 4/4 | 30.64 s | 5.0 | 15.0 | 1.71 | Within both |
| Logs | 2 s | 34/34 | 2.25 s | 2.4 | 3.9 | 0.45 | Within both |
| Logs | 5 s | 20/20 | 5.21 s | 3.6 | 4.2 | 0.57 | Within both |
| Logs | 10 s | 10/10 | 10.25 s | 2.4 | 4.2 | 0.48 | Within both |
| Logs | 30 s | 4/4 | 30.30 s | 3.1 | 3.7 | 0.51 | Within both |

No `UI_NETCONF_CMD` entries for the test operator appeared in `messages`. On this vSRX they
appeared in `interactive-commands`. Sessions consistently recorded two command entries per
successful browser request, plus other lines that also consume log space. Logs had repeat
summaries and occasional configuration reads, so explicit command lines do not measure its RPC
count. Byte growth includes the folded rows as actually written.

At the measured Sessions default rate, a 1 MiB `interactive-commands` file would fill in about
2.3 hours from this view alone (about 4.2 hours at 10 seconds and 10 hours at 30 seconds).
These are projections, not observed rotations or retention guarantees.

## Remaining work

Repeat the 15-second Sessions candidate using the actual release candidate with normal operator
activity. Retest Overview in separate runs with controlled startup order before changing its
default. Repeat on the approved release and platform matrix before certification. The
SRX4100 was not accessed, and the four standing QA vSRXs were not changed.

Aggregate evidence: [browser.jsonl](browser.jsonl).

## Overview follow-up

A separate disposable standalone vSRX ran the same released dev6 daemon and
Junos 24.4R2.21. Chromium 146.0.7680.80 used the pinned HTTPS listener, a real
lab operator, and J-Wicket's unmodified Overview view. The operator stayed
signed in on Policies for a 90-second idle baseline, then opened Overview.
The observed window excluded the initial navigation and lasted 301 seconds by
the device clock. The operator signed out and the topology was stopped.

| Measure | Signed-in idle | Overview |
|---|---:|---:|
| Browser reads | 0 | 59 (29 Health, 19 Logs, 11 Sessions) |
| Explicit operator `UI_NETCONF_CMD` rows in `interactive-commands` | 0 | 94 (18.74/min) |
| All added `interactive-commands` lines | 0 | 178 (35.48/min) |
| All added `interactive-commands` bytes | 0 | 22,247 (4.33 KiB/min) |

All reads returned HTTP 200. The sampled panels reported 50 `ok` and nine
`not-requested` statuses; there were no repeat-summary rows or rotation in
this window. No tagged operator command was written to `messages`. Health
accounted for 58 of the 94 explicit commands (two RPCs per request). The raw
output here is the [sanitized aggregate](overview.jsonl), not device logs.

Overview met the 5 KiB/min budget but exceeded L8 when counting all added
lines conservatively. L8 would pass if counting only explicit tagged rows,
so the counts are reported separately. No defaults changed and Q-LOAD-03
remains partial. This is one build on one vSRX release, not certification.

## 15-second browser candidate

A disposable vSRX ran the same released dev6 bundle. Each browser context
took a signed-in 90-second idle sample and then about five minutes each on
Sessions and Overview, in that order. Stock ran first. The second browser
context verified the original JavaScript against the tagged source before
substituting two browser assets: Sessions exposed a 15-second option and
selected it; Overview used a 15-second Health timer instead of 10 seconds.
No device bundle or shipped default was changed. Both contexts signed out
with HTTP 200; the disposable topology was stopped.

| Window | HTTP 200 / reads | Added KiB/min | Added total lines/min | Limits met |
| --- | ---: | ---: | ---: | --- |
| Stock Sessions | 53/53 | 7.22 | 63.39 | Neither |
| Stock Overview | 39/39 | 2.77 | 22.60 | Both |
| Candidate Sessions | 19/19 | 2.60 | 22.80 | Both |
| Candidate Overview | 50/50 | 3.30 | 26.91 | Both |

The Sessions result supports trying a 15-second default in a release
candidate. Its median request gap was 15.65 seconds versus 5.62 seconds for
stock. The Overview candidate stayed under both limits here, but its
same-run stock control also did, unlike the standalone stock run above.
The candidate made 19 Health reads, equal to the control, and made more
Logs and Sessions reads (19 and 12 vs 13 and 7). This sequence does not
demonstrate that changing the Health timer reduced log volume. An HTTP 200
count includes panels that reported `not-requested` rather than `ok`; see the
[aggregate windows](polling-comparison.jsonl) for those counts.
