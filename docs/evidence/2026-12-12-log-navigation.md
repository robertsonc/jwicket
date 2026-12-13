# Log selection, clipboard and session navigation, December 12, 2026 (Central)

Chromium restored the selected log line after Back and reload. An expired or ambiguous link
selected nothing. Copy line reproduced the exact API line and Open in Sessions selected the
matching live session. These checks cover parts of [UI-004-05 and UI-004-36](../specs/004-live-sessions-and-logs.md#8-ui-requirements).
They supplement the [polling](2026-12-12-polling.md) and [Logs](2026-12-12-logs/README.md)
records. AC-004-20 remains open, including the separate review of saved queries on shared
workstations. No device qualification follows from these synthetic results.

## Setup

Run `make dev DEV_FIXTURE=tests/fixtures/branch` and sign in as `admin` on loopback. Python
Playwright 1.62.0 drove headless Chromium 140.0.7339.0 at 1440 × 980 with clipboard read and
write permissions. A second run at 390 × 844 checked same-view navigation, Escape and filtering.
DevTools specified DejaVu Sans Mono and DejaVu Sans for the fixed and standard fonts. The
[Logs view](../../src/jwicket/static/js/views/logs.js) was tested during development with Git
blobs `fa59950` and `a4d679e`. The latter includes rejection of repeated selection parameters.
No browser console errors, uncaught page errors or CSP violations were observed. This written
check does not include screenshots.

## Restoring a selection

Select the gutter of a matching row. Inspect the URL fragment, the grid row with
`aria-selected="true"`, the Follow button's pressed state and the decoded panel.

| Case | Verified outcome |
| --- | --- |
| Open `messages` with query `UI_COMMIT_COMPLETED` and select the static November 23 22:00:19 commit line | A 64-character hexadecimal `sel` appeared alongside the query and source. Local storage remained empty. Escape closed the panel and kept the row selected. |
| Switch to Sessions and use browser Back, then reload Logs | Both restored the same line with Follow off and the panel closed. Reopening the row after Back produced identical clipboard text. |
| Add the selection to the same Logs view, press Escape with the panel closed, then restore and change the filter to `NO_SUCH_MESSAGE` | Both viewport sizes showed the selected row and Follow off. Escape cleared selection and removed `sel`. A filter that hid the row also cleared selection. |
| Change the source to `interactive-commands` | The selected row and `sel` cleared. The query remained. |
| Reopen the fragment with `sel=BADTOKEN` or two identical `sel` parameters | The final run stripped invalid or repeated parameters and kept the original source and query. No row was selected. |
| In a temporary branch copy, append the final commit line in `logs/messages.log` to the same file and reopen the original link | Neither copy was automatically selected. Clicking one selected it locally without adding an ambiguous link. |
| In a separate temporary copy, set the `interactive-commands` rotation period in `live.json` to 15 s. Filter for `newsyslog` and select the turnover line | A live reset removed the highlight and selection key. Separately, reopening the 03:52:30 UTC link after the 03:52:45 turnover left the replacement line unselected. |
| For `traffic-log`, calculate the key independently for line 901 in the initial 2,000-line reply and add it to the fragment | The grid scrolled to the selected row at y = 440 CSS pixels and turned Follow off. Copy line matched the original response string. |

The independent key used SHA-256 over the UTF-8 bytes of the compact JSON array
`["file:traffic-log",null,line]`, with the exact returned string as the third element.
The digest hides the literal line from the fragment. Anyone who can guess the source and
line can check that guess. The original query text is still present in the URL.

## From a CREATE event to an active session

1. Open Sessions with `dport:22`. Use a recent `admin-to-dmz` session from the list and
   open `traffic-log` with `session:<id>` in the same tab. Counts and identifiers vary.
2. Open its CREATE event and use Copy line. For session 371640 the browser clipboard matched
   all 783 characters of `log.lines[0]`, including the original structured header. The compact
   row displayed only a summary.
3. Choose Open in Sessions. The hash contained `sel=371640` and all five flow fields. The
   returned list contained one row with the same ID, TCP from `10.10.0.20:55264` to
   `10.20.0.50:22`. The drawer title was “Session 371640”.
4. Choose Show logs for this session. The query became `session:371640` and showed the
   original 03:52:35.482 UTC CREATE.

A DENY event explained that no session was created and offered no Open in Sessions button.
With a prior Sessions read, selecting a `baseline-dns` CLOSE and choosing Show on the paired
CREATE displayed the subsequent close time. Choosing Show on CLOSE restored the original
selection key. Same flow in Sessions now opened a five-field query without selecting a
session by the old ID.

**Open observation on `a4d679e`.** In a fresh tab without a prior Sessions list, repeat
the CLOSE to CREATE navigation. The timeline showed CREATE at 03:54:41.504 and CLOSE at
03:54:44.094 for session 372651. The status below still said it could not tell whether the
session was open because Sessions had not been read. This differed from the same check
with a prior Sessions list.

**Resolved on rerun with Logs blob `e1f45e2`.** Without a prior Sessions list, session
373090 showed CREATE at 03:55:36.363 and CLOSE at 03:55:38.084. Selecting CREATE now
reported the same close time and idle timeout reason as the timeline. Returning to CLOSE
restored the original selection key. A second check of an active session, 373185, still
copied all 783 characters exactly and navigated to the matching session and back. No console
errors, uncaught exceptions or CSP violations appeared on either rerun.
