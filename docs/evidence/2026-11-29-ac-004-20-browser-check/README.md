# Browser check AC-004-20: Sessions and Logs, 29 November 2026

The Sessions and Logs views were checked against UI-004-01 to UI-004-42 on the development server.
This record says what the browser showed. It is not a sign-off. The owner signs off AC-004-20.

**Verdict: AC-004-20 is not met.** Two requirements fail, 14 pass only in part and 2 could not be
exercised with the fixtures. Sessions could not be checked at 2,000 rows: no fixture has that many
sessions.

## Run

| Item | Value |
| --- | --- |
| Commit | `main` at `6fd07f1` (merge of pull request 36). Working tree clean apart from an untracked `.claude/` |
| Browser | Chromium in the Claude desktop app's browser pane: `Chrome/156.0.8078.100`, user agent `Claude/6.28899.6`, macOS |
| Driver | The pane's own automation tools (navigate, click, type, screenshot, run JavaScript in the page). Nothing was installed in the repository |
| Date | 29 to 30 November 2026 (UTC), one session |
| Desktop width | 1440 × 900 emulated. Screenshots are scaled to 800 px wide by the tool |
| Phone width | 375 × 812, the pane's `mobile` preset (Android Chrome user agent, touch) |
| Server | `python3 -m jwicket.devserver --fixture <dir> --bind 127.0.0.1`, started from `/Users/crobertson/Code/.claude/launch.json` |

| Fixture | Port | Users | What it covers |
| --- | --- | --- | --- |
| `branch` | 8080 | `admin`, `auditor` | Event mode, syslog files (`messages`, `interactive-commands`, `traffic-log`), the security log buffer, standalone sessions. `auditor` is denied the configuration and log reads |
| `cluster-lsys` | 8081 | `admin`, `lsys-a-admin` | Chassis cluster (two nodes), stream mode, on-box report |
| `log-states` | 8082 | `admin` | Deactivated file, assumed `messages`, stream-event mode with four streams, report on 22.4R3, `security log disable`, `binary` format, no session table |

All three are synthetic fixtures. No device was used.

### Method notes

- **Console errors.** Read with the pane's console reader (`onlyErrors`, and a pattern search for
  "Content Security Policy", "Refused" and "TrustedHTML") on each fixture tab. A planted
  `console.error` showed up, so the reader works (verified).
- **CSP violations.** The pane's console reader does **not** show browser CSP reports. A planted
  Trusted Types violation (an `innerHTML` write) was missing from it. So each tab also carried a
  `securitypolicyviolation` listener plus `error` and `unhandledrejection` listeners, installed
  before sign-in and read on each view. The planted violation was caught by the listener (verified),
  then cleared. It is not counted below.
- **Downloads.** Export was checked by catching the `Blob` in the page. No file was written to
  disk.
- **Frame timing.** The pane was hidden for the whole run, so Chromium ran
  `requestAnimationFrame` about once a second (3 callbacks in 2 s, measured). Real frame
  deltas could not be measured. The main-thread cost of each scroll step was measured instead (see
  [The 2,000-row measurement](#the-2000-row-measurement)).
- **Hidden tab.** With the pane hidden, the page still reported `document.visibilityState` as
  `visible`, even with another tab in front. "Polling stops while the tab is hidden" could not be
  exercised.
- **State restored.** Browser storage on port 8080 was empty at the start. The keys this run created
  (saved query, columns, density, compact, interval) were removed at the end, and the seed tab was
  signed back in as `admin`. The two extra servers were stopped.

## Results per requirement

Result is Pass, Partial (some of it verified, some failed or not exercised), Fail, Not built, or
Unknown (could not be exercised with these fixtures). The spec's status column was not used as
evidence.

### Shared

| ID | Result | What the browser showed | Fixture, user | Screenshot |
| --- | --- | --- | --- | --- |
| UI-004-01 | Pass | Verified on Sessions and Policies: `OR`, `or`, `\|\|`, `AND`, `&&`, juxtaposition, `NOT`, `-`, `!`, parentheses, `:`, `>= <= > <`, `~` regex, bare text, quoted strings, `/regex/i`, `v1\|v2`, CIDR (`10.10.0.0/16`), sizes (`100k`, `1M`), durations (`30s`, `2m`, `5m`), `*` wildcards. Lookahead and back-references were refused with a column and a plain sentence. An unclosed `(` and a bad port gave inline errors with a caret and column; nothing was thrown (no page error). Not typed: `!=`, `=`, `G` sizes, `h` durations. That each query matched the right rows was spot-checked only | `branch`, `admin` | `desktop-branch-admin-sessions-parse-error-inline.jpg`, `desktop-branch-admin-sessions-pushdown-chips.jpg` |
| UI-004-02 | Partial | Sessions: `dport:443 src:10.10.0.0/16` went to the device (verified in the request: `&dport=443&src=10.10.0.0%2F16`); the OR group, `bytes>`, `-dst:` and `age<` stayed in the browser. Each term is a chip, "DEVICE" or "BROWSER", with one sentence ("Device filtered: … · Browser filtered: …"). Logs: `session:243280` and `allow-web` went to the device as `contains=` (verified). Not exercised: negated words to `exclude`, the 4-word limit, a report `expression`. Chip colours were seen in the Obsidian scheme only, not the default HPE scheme | `branch`, `admin` | `desktop-branch-admin-sessions-pushdown-chips.jpg` |
| UI-004-03 | Partial | Typing `po` offered the keys `dport` and `policy`; Down and Enter picked one; the value list then offered the ports seen (443, 22, 80, 8443, 25, 53). Saved queries and examples show on focus. Value suggestions for zones, policies, applications and interfaces were not looked at | `branch`, `admin` | `desktop-branch-admin-sessions-autocomplete-values.jpg` |
| UI-004-04 | **Fail** | Verified: default 5 s (request gaps 5,064 to 5,069 ms); 2 s gives 2,066 to 2,085 ms; choices 2, 5, 10, 30 s; pause stops requests (0 in 12 s) and the pill reads PAUSED; resume restarts them. **Fails "always visible":** (1) on Sessions the "LAST READ" time is hidden at any width up to 1280 px, and on the phone (`.sx-read { display: none }`); (2) on Logs the pill is hidden on a state card (auditor denied, report unsupported), while Sessions shows "STOPPED unsupported"; (3) on Logs at phone width the read time is only in the footer, below the fold. Unknown: the `min_interval_s` floor (the fixtures say 1.5 s, under the 2 s choice), 429 `Retry-After` (the development server never sent 429), polling while hidden (see method notes) | `branch`, `admin`, `auditor`; `log-states`; `cluster-lsys` | `phone-branch-admin-sessions.jpg`, `desktop-branch-auditor-logs-denied.jpg`, `desktop-log-states-admin-logs-report-unsupported-traffic-card.jpg` |
| UI-004-05 | Partial | Sessions: query (`q`), sort, selection (`sel=243280`, `sel=node0:248321`) and `backups=show` are in the hash. Logs: `source`, `q` and the family filter (`hide=`) are in the hash. Session storage and cookies stayed empty. `localStorage` held only preferences (interval, columns, density, compact) and, after an explicit Save, the query text `["policy:allow-web dport:443"]`; no device data (verified). Gaps: the selected log line is not in the hash; the saved query outlived sign-out and was offered to the next user (`auditor`) on the same browser, which bears on open question 14 | `branch`, `admin`, `auditor` | none |
| UI-004-06 | Partial | Every page, including sign-in, carried the "FIXTURE DATA — synthetic, not read from a device" banner. The read-as chip shows "as admin", "as auditor", "as lsys-a-admin". The `lab-token` variant was not exercised (no lab-token sign-in) | all | every screenshot |

### Sessions view

| ID | Result | What the browser showed | Fixture, user | Screenshot |
| --- | --- | --- | --- | --- |
| UI-004-10 | Partial | Gauge "142 of 524,288 maximum"; per-poll sparkline; NEW and ENDED counts; LISTED; "Device filtered: …" under the query. With device filters the gauge read "table-wide, 7 s ago". Cluster: "ACTIVE SESSIONS (LARGEST NODE)", a per-node line "node0 87 · node1 86 active", no sum. Not exercised: the "device returned N of M (limit)" note (no fixture goes over the 500 limit) and `failed` above 0 | `branch`, `cluster-lsys`, `admin` | `desktop-branch-admin-sessions-live-diff.jpg`, `desktop-cluster-lsys-admin-sessions-backup-hidden.jpg` |
| UI-004-11 | Unknown | Needs more than 5,000 matching sessions. No fixture has that many | none | none |
| UI-004-12 | Partial | `unsupported`: a card "This device does not list flow sessions here" with the server message and a link to the on-box report; no empty table; the pill says STOPPED. Not exercised: `denied`, `failed`, `count-unknown` and its three reasons, `filter-rejected`, stale rows | `log-states`, `admin` | `desktop-log-states-admin-sessions-unsupported.jpg` |
| UI-004-13 | Partial | Virtualised: 26 to 34 row elements in the page for 143 sessions. Every listed column is in the column chooser (Session ID, Policy, Zones, Proto, Source, Destination, NAT, App, In → out, Bytes, Pkts, Rate, Age, Timeout, Validity; Node on a cluster). Status dot, NAT badge (SNAT translated source, DNAT translated destination). Sorting by a header works and goes into the hash; "Hold order" adds "order held"; the density toggle changes row height from 28 to 36 px. Validity is off by default. Not exercised: the amber dot (every fixture session is `Valid`). **2,000 rows: not measurable**, see below | `branch`, `admin` | `desktop-branch-admin-sessions-all-columns.jpg`, `desktop-branch-admin-sessions-column-chooser.jpg` |
| UI-004-14 | Pass | Clicking a policy set `q=policy:allow-web`; Alt-click on an address set `q=-src:10.10.0.44`; hovering a value shows `=` and `≠` buttons | `branch`, `admin` | `desktop-branch-admin-sessions-hover-eq-neq.png` |
| UI-004-15 | Partial | New rows are highlighted; rows gone from the poll show "ended since the last poll", struck through. Nothing went to browser storage. That ended rows leave after exactly one poll was not timed (inferred from steady row counts) | `branch`, `admin` | `desktop-branch-admin-sessions-live-diff.jpg` |
| UI-004-16 | Pass | "Chassis cluster: 94 backup copies hidden (every session is listed by both nodes)" by default; "Show backup copies" toggles it, and the hash gets `backups=show`. A shown copy is labelled "backup copy (inferred: the same session on another node, with zero counters)". No fixture sends a Backup role, so only the inferred path ran | `cluster-lsys`, `admin`, `lsys-a-admin` | `desktop-cluster-lsys-admin-sessions-backup-hidden.jpg`, `desktop-cluster-lsys-admin-sessions-backup-shown.jpg` |
| UI-004-17 | Pass | Top 8 for Source, Destination, Destination port, Application, Policy, Interface, with Sessions, Bytes and Rate tabs. Click set `q=dport:443`; Alt-click set `q=-policy:allow-web` | `branch`, `admin` | `desktop-branch-admin-sessions-live-diff.jpg` |
| UI-004-18 | Partial | Flow diagram: client, ingress zone and interface, SRX with policy ("rule 2 of 3") and SNAT, egress, server; request and reply wings with translated addresses; both wings' packets and bytes; timeout left of configured; State and Validity; Location ("node0" on the cluster, "not reported (single node)" standalone); live bytes sparkline; "Open policy"; "Show logs for this session" opened Logs at `source=file:traffic-log&q=session:243280` with the one CREATE line; "Copy as CLI" text `show security flow session session-identifier 248321 node 0` and a match-policies command. Not exercised: `extra` fields (empty in every fixture), an HA state value, the copy buttons themselves (clipboard) | `branch`, `cluster-lsys`, `admin` | `desktop-branch-admin-sessions-detail-flow.jpg`, `phone-branch-admin-sessions-detail.jpg` |
| UI-004-19 | Pass | Export menu: "EXPORT 75 ROWS ON SCREEN", CSV and JSON. The CSV's first line names device, read time, user, export time, query, device filters, row count and "FIXTURE DATA". The JSON `stamp` has device, model, Junos, `read_as`, `read_at`, `exported_at`, `query`, device and browser filters, sort, rows, limit, truncation and `fixture: true`. Counts differ by one or two between the two exports because a poll ran between them | `branch`, `admin` | none |

### Logs view

| ID | Result | What the browser showed | Fixture, user | Screenshot |
| --- | --- | --- | --- | --- |
| UI-004-30 | Pass | Files with contents ("any notice, authorization info"), match ("match RT_FLOW_SESSION"), structured data and a FLOW tag; the buffer with its mode ("routing engine, event mode"); "not in the configuration (assumed default file)"; "deactivated: Junos no longer writes it; older lines may still be there"; "on-box report · needs Junos 23.1R1" with NOTE; LOGGING DISABLED on the report and the buffer | `branch`, `cluster-lsys`, `log-states`, `admin` | `desktop-log-states-admin-logs-inactive-file.jpg`, `desktop-log-states-admin-logs-report-unsupported-traffic-card.jpg` |
| UI-004-31 | Partial | `branch`: mode event "set in the configuration", on-box reporting not enabled, format "not set", the `where` sentence. `cluster-lsys`: "Traffic logs leave the device" button; stream to `192.0.2.50:514` named plainly; on-box reporting enabled; format `sd-syslog`. `log-states`: security logging disabled, a RADIUS server, a local stream file ("J-Wicket cannot read stream files yet"), a deactivated stream, `binary` format. Not exercised: a mode taken from the documented default and its basis (every fixture sets the mode), a deactivated mode or report | `branch`, `cluster-lsys`, `log-states`, `admin` | `desktop-branch-admin-logs-buffer-traffic-card.jpg`, `desktop-cluster-lsys-admin-logs-stream-mode-report.jpg`, `desktop-log-states-admin-logs-report-unsupported-traffic-card.jpg` |
| UI-004-32 | Pass | Query bar; family toggles with counts for all 11 families (empty ones folded as "+8 with no lines"); click shows only that family, Alt hides it, Shift adds or removes it (button titles; click and restore verified); Follow, Compact, Wrap, Top; lines in window 2k, 5k, 10k; pause by the pill | `branch`, `admin` | `desktop-branch-admin-logs-traffic-file.jpg` |
| UI-004-33 | Pass | SVG histogram (`hg-svg`, 271 rects) stacked by family colour. Dragging set `q=time>=2026-11-30T05:52:20 time<=2026-11-30T05:54:24` and showed the range; double-click cleared it | `branch`, `admin` | `desktop-branch-admin-logs-histogram-brush.jpg` |
| UI-004-34 | Pass | Virtualised: 13 to 28 row elements for 2,034 to 2,553 lines. Token classes seen: `pri ts host daemon tag sdid key val ip port num nat proto policy zone iface arrow str bad`. With Compact off, 24 of 24 rendered rows had `textContent` equal to the line the API returned (verified). Compact mode is a summary and is not meant to match. Token types not seen: `pid good user text` | `branch`, `admin` | `desktop-branch-admin-logs-raw-highlight-new-lines-pill.jpg` |
| UI-004-35 | Pass | Clicking a policy token set `q=policy:allow-web`; Alt-click on an address token set `q=-src:10.10.0.58`. Searching `allow-web` marked 17 visible hits (`lg-hit`) and counted "419 marked" | `branch`, `admin` | `desktop-branch-admin-logs-raw-highlight-new-lines-pill.jpg` |
| UI-004-36 | Partial | For an RT_FLOW close in structured data: one sentence ("Session 245928 closed (TCP CLIENT RST) after 24 s"), a flow diagram, a field table (32 fields with `=` and `≠`), a session timeline (CREATE and CLOSE for the same id, "Only session 245928"), "Same flow in Sessions now", "Copy line", the line as written. Not checked: an RT_FLOW line in BSD text, a generic line's key/value table, whether the Sessions link opens the right row | `branch`, `admin` | `desktop-branch-admin-logs-decoded-close-timeline.jpg` |
| UI-004-37 | Partial | Documented reasons (TCP FIN, TCP CLIENT RST, TCP SERVER RST, idle Timeout) are pills coloured by group in Compact rows, the timeline and the Reasons facet (with a group dot). A deny line has a DENY badge and "policy deny" in the deny style (`tk-bad`), not a close-reason pill. Not exercised: an undocumented reason shown verbatim (no fixture has one) | `branch`, `log-states`, `admin` | `desktop-branch-admin-logs-decoded-close-timeline.jpg`, `desktop-branch-admin-logs-histogram-brush.jpg` |
| UI-004-38 | Partial | Scrolled up, a "15 new lines" pill appeared. The API returned `dropped: 1586` and the footer said "1,583 older not read" (a poll ran between the two reads). Not exercised: `reset: true` (no fixture rotates a file) | `branch`, `admin` | `desktop-branch-admin-logs-raw-highlight-new-lines-pill.jpg` |
| UI-004-39 | Pass | Buffer: each poll sent `since=` the newest line's time (`05:59:45`, `05:59:50`, `05:59:55`, …). Report: each poll sent `start=2026-11-24T06:41:30`, the newest line's time; the line at that time came back every poll and the count stayed at 3, so it was not duplicated (verified). No duplicate rendered rows in either | `branch`, `cluster-lsys`, `admin` | `desktop-branch-admin-logs-buffer-traffic-card.jpg`, `desktop-cluster-lsys-admin-logs-stream-mode-report.jpg` |
| UI-004-40 | Unknown | No fixture log has a `UI_NETCONF_CMD` line, so the hiding, the counter and the "· show" link could not be seen. The API sends the `self_noise` text; it did not appear in the view | `branch`, `log-states`, `admin` | none |
| UI-004-41 | **Fail** | Cards seen: `denied` for `auditor`, naming the Junos `trace` permission for "show log"; `unsupported` for the report on 22.4R3 with the server's note and "Read … instead" buttons. **No card** for `inactive` (traffic-old) or `assumed` (messages): only the picker label. `disabled` on the buffer is an inline note, not a card. Not exercised: `failed`, `effective_mode: null`, a report `note` on its own, the busy card with Retry | `branch` `auditor`; `log-states` `admin` | `desktop-branch-auditor-logs-denied.jpg`, `desktop-log-states-admin-logs-inactive-file.jpg`, `desktop-log-states-admin-logs-messages-assumed.jpg` |
| UI-004-42 | Partial | Seen: live tail, highlighting, typed query with autocomplete, saved queries, NAT and session drill-down both ways. Not checked: "no export cap" for Logs (the Logs export was not run). No J-Web 24.4 was available to compare against, so "beat the baseline" is unknown | `branch`, `admin` | none |

**Counts:** 11 Pass, 14 Partial, 2 Fail, 0 Not built, 2 Unknown (29 requirements).

## Console and CSP per view

No console error and no CSP violation came from J-Wicket in any view (verified with both the console
reader and the in-page listeners). The only console lines were:

- two planted by this check (a probe `console.error` and a probe Trusted Types write), on `branch`;
- one `401 (Unauthorized)` from `POST /api/login`, a sign-in this check mistyped (`adminauditor`);
- four `net::ERR_CONNECTION_REFUSED` on the `cluster-lsys` tab after this check stopped its server.

| Fixture | User | Views | Console errors | CSP violations | Page errors |
| --- | --- | --- | --- | --- | --- |
| `branch` | `admin` | Overview, Sessions (table, detail, columns, export, facets), Logs (`traffic-log`, `messages`, `interactive-commands`, buffer), Policies; desktop and phone | 0 (probes excluded) | 0 | 0 |
| `branch` | `auditor` | Sessions, Logs (denied) | 0 | 0 | 0 |
| `cluster-lsys` | `admin` | Sessions (backups hidden and shown, detail), Logs (report); desktop and phone | 0 before the server was stopped | 0 | 0 |
| `cluster-lsys` | `lsys-a-admin` | Logs (report), Sessions | 0 | 0 | 0 |
| `log-states` | `admin` | Sessions (unsupported), Logs (traffic-old, report, buffer, messages); desktop and phone | 0 | 0 | 0 |

The page's policy was `default-src 'none'; script-src 'self'; style-src 'self'; … require-trusted-types-for 'script'`
(read from the response header).

## The 2,000-row measurement

**Sessions: not measured at 2,000 rows.** No fixture has that many sessions. `branch` listed 119 to
149, `cluster-lsys` 82 to 94 per node (174 rows with backups). `branch-edge` uses the same
`live.json` model as `branch`. No fixture was made for this check. At 143 rows, a scripted pass
over the table (201 steps) cost 2.05 ms mean, 2.8 ms p95, 8.5 ms max per step; 34 row elements
existed at any time.

**Logs: measured at 2,000 rows and more.** `branch`, `traffic-log`, with the 5k window: 2,516 to
2,553 lines held, scroll height 394,808 px. Between 13 and 28 row elements existed at any time, and
all 2,516 lines were rendered at some point during a full pass.

What was measured: the main-thread time of one scroll step. Each step sets `scrollTop`, sends the
scroll event, runs the view's queued frame callback at once, and forces style and layout. Paint and
compositing are not included. Real frame timing could not be taken (the pane was hidden; see method
notes).

| Pass | Steps | Step size | Mean | p50 | p95 | Max | Steps over 16.7 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Raw lines, wrap on, top to bottom | 301 | 1,315 px | 4.93 ms | 4.70 ms | 7.0 ms | 10.2 ms | 0 |
| Raw lines, wrap on, small steps | 300 | 60 px | 1.22 ms | 1.20 ms | 1.7 ms | 12.2 ms | 0 |
| Compact, small steps | 300 | 60 px | 1.16 ms | 1.10 ms | 1.5 ms | 8.1 ms | 0 |
| Compact, large steps | 100 | 2,000 px | 3.76 ms | 6.00 ms | 7.5 ms | 10.8 ms | 0 |

Inferred: no step came near a 16.7 ms frame, so the Logs stream is likely smooth at 2,000+ lines on
this machine. Not verified: paint time, and real frame deltas with the pane visible.

## Defects and gaps, with pointers

1. **Last read time hidden on narrower screens** (UI-004-04). `src/jwicket/static/css/sessions.css`
   lines 1840 to 1846 hide `.sx-read` at `max-width: 1280px`; `app.css` line 4369 also hides
   `.view-sub` (which holds "read hh:mm UTC") on the phone. The Logs read time is only in the
   stream footer (`.lg-foot`), below the fold on the phone.
2. **Logs hides the live pill on state cards** (UI-004-04). `src/jwicket/static/css/logs.css`
   lines 166 and 167 set `.is-blocked .live-pill` and `.is-nodata .live-pill` to `display: none`.
   The pill renders "STOPPED" (`views/logs.js` around line 4380) but is not shown. Sessions shows
   it.
3. **No state card for `inactive`, `assumed` or `disabled` log sources** (UI-004-41). They get a
   picker label (`views/logs.js` lines 1090 and 1093) or an inline note, not a card. Inferred: the
   label may be the intended design; the owner decides whether the spec or the view changes.
4. **The selected log line is not in the URL hash** (UI-004-05). The Logs hash reads `source`,
   `q`, `hide`, `self` and `type` (`views/logs.js` lines 959 to 969); there is no selection key.
5. **Saved queries and column choices are per browser, not per user** (UI-004-05, open question
   14). `jwicket.savedQueries.sessions` (`widgets/querybar.js` line 85) survived sign-out and was
   offered to `auditor`. Not a defect against the spec text; it is for the security reviewer.

Smaller observations (not counted against a requirement):

- After sign-out, the sign-in page's text held "Showing 1 of 10 policies.", a leftover screen-reader
  announcement from Policies. Inferred: the live region keeps its last text;
  `clearAnnouncements()` in `main.js` clears only pending text.
- On the phone, tapping an address in a session card filters by it rather than opening the
  session; tapping the right-hand side opens it.
- The `log-states` Logs view opens on the deactivated `traffic-old` file by default.

## Not checked, and why

| What | Why |
| --- | --- |
| Sessions at 2,000 rows | No fixture lists that many sessions. One would need a new fixture or a larger `flows_per_second`; this check changes no fixtures |
| `refused`, `count-unknown`, `denied`, `failed`, `filter-rejected` session states; the truncation note | The development server's fixtures never produce them (over 5,000 matches, over the 500 limit, or a scripted failure) |
| 429 `Retry-After`, the `min_interval_s` floor | The development server did not send 429 to three quick reads; the fixtures' floor (1.5 s) is under the smallest choice |
| Polling stops while hidden; real frame deltas | The pane was hidden for the run, and Chromium still reported the page as visible |
| Self-read hiding (UI-004-40), file rotation notice, undocumented close reasons, `extra` fields, HA state, amber validity dot | No fixture has these values |
| `lab-token` sign-in | No lab token in these fixtures |
| HPE colour scheme | Views were checked in Obsidian only (the browser profile's choice) |
| Copy buttons | They write to the clipboard; the command text was read from the page instead |
| Comparison with J-Web 24.4 | No J-Web available |
| AC-004-28 (health tile) and AC-004-36 (load levels) | Named as part of AC-004-20 in the spec but outside UI-004-01 to UI-004-42; not checked here |

## Screenshots

Desktop (1440 px, scaled to 800 px): `desktop-<fixture>-<user>-<view>-<state>.jpg`. Phone (375 px):
`phone-<fixture>-<user>-<view>-<state>.jpg`. All show fixture data.
