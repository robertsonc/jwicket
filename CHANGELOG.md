# Changelog

**LAB ONLY.** Every J-Wicket pre-release is for lab evaluation only and unsupported: none is
qualified for, or installable on, a production SRX ([governance](docs/governance.md)).

One section per published lab pre-release, newest first, and `Unreleased` for what is on `main`
but not yet tagged. `tools/release_record.py notes` copies the section of the tag being released,
unchanged, into its release notes, under "What changed since" the previous release record in
[`docs/releases/`](docs/releases/README.md). It refuses the release when that section is missing,
when its `Changed` or `Known limitations` part is empty, or when the release before it here is not
the newest release record on `main` ([Spec 006, section 11.6](docs/specs/006-installation.md#116-release-notes)).

How to write a section:

- The heading is the tag, with the tagged commit's date: `## v0.1.0.dev6 (2026-12-07)`. The
  version-bump pull request renames `Unreleased` to the new tag and starts a new `Unreleased`, empty
  or with only the two part headings. Once `Unreleased` has text, the tests hold it to the rules of a
  release section, both parts included.
- `### Changed` lists what changed since the previous release in the shipped files (the daemon
  bundle, the installers, the container) and in how a release is built and checked.
  Documentation and lab records are not listed.
- `### Known limitations` lists what is known to be wrong, missing or unverified in this release,
  beyond the standing list every release's notes carry. A limitation found after publication is
  added to that release's section here, marked as found later; the published notes are not
  rewritten for it.
- Write repository paths in backticks, not as relative links: the section is also shown on the
  release page, where a relative link does not resolve. Label claims verified (by a lab run or
  Juniper's documentation), inferred or unknown, as the rest of the documentation does. A device
  result is owner-verified, never certified.
- Write each paragraph and list item of a section on one line, unlike this introduction. The
  section is copied unchanged into the release notes, and the release page is taken to show every
  line break, as GitHub does in a comment (inferred), so a wrapped line would break mid-sentence
  there. `tools/release_record.py` refuses a wrapped line.

`v0.1.0.dev1` was tagged but stayed a draft and was never published, so it has no section. The
notes of `v0.1.0.dev2` to `v0.1.0.dev4` had no change list; their sections were written from the
commits between the tags, and say so.

## Unreleased

### Changed

### Known limitations

## v0.1.0.dev11 (2026-12-24)

### Changed

- **Sessions and Logs exports name the query that was applied** (#142). When the query bar held a query with an error, exports were stamped with that text although the rows still followed the last valid query, and Logs also put it in the URL. Exports and links now carry the applied query, and Logs says which query is still in force. Opening a link whose query has an error corrects the URL to what the view shows.
- **Logs: an age in the query follows the clock** (#149). `age<15m`, the 15 min, 1 h and 24 h buttons and `age>1h` are measured again at every live read, also one that returns no new line. Lines leave or enter the view, the counts, the histogram, the top values and the exports as they pass the age. Pausing stops this and resuming catches up.
- **Logs distinguishes a matching Sessions row from an open flow** (#150). The decoded CREATE panel explains when the last Sessions read is older, too close to call, or cannot be compared. A newer row with matching flow fields is a candidate because the fields and session ID can be reused. The filtered lookup no longer preselects a row or implies a match proves the original flow is open.
- **Logs announces a rotation once** (#143). When a syslog file rotates to an empty file, the view drops the expired cursor instead of sending it again and announcing another rotation on every empty poll. The rotation is marked in the stream before the first new line.
- **Address filters** (#151). Sessions no longer stops polling on a bracketed IPv6 address: `src:[2001:db8::1]` is sent to the device as `2001:db8::1`, and log and report filters use the same spelling. Unquoted addresses starting with `::` also work after a filter key, as in `src:::1`. An IPv4 part with a leading zero (`010.0.0.1`) is an inline error, and the server refuses it, and IPv6 zone IDs, on every Python version. "Filter in the browser instead" now works for a single address. In Logs, a prefix typed as free text is filtered in the browser, no longer sent to the server as literal text.
- **Sessions without an identifier** (#141). A flow the device lists without a session identifier no longer gets a made-up ID such as `node0:None`. Zone pairs counts it as missing and leaves it out of rates and totals, and the Sessions table says how many such rows it leaves out.
- **Policy exports say what the read could not show** (#148). A CSV of a scope with no security section says in its first row that the policies are not verified and why, and its JSON and CSV file names end `-no-security-section`. A policy list that was read and is empty says so. Development-server exports are labelled `FIXTURE DATA` in the CSV's first row and named `jwicket-fixture-...`. The 22 CSV columns are unchanged.
- `make reproduce` accepts interpreter paths in `PYTHONS`, such as an absolute path or the `python` of several virtual environments (#147).
- **Logs and Overview back off when the routing engine is busy** (#168). At elevated or unknown load, a log file is read at most every 10 s, reports and the security log buffer at most every 5 s, and the Overview pauses its own session list. At high load, whole log files are not read, and reports and the buffer are read at most every 15 s. The last rows stay on screen, dimmed, and reading resumes by itself. Health and session counts are never paused. How a loaded device responds is unknown.
- **Sessions rates no longer depend on the computer's wall clock.** A clock correction between two reads made the table's rates too high or too low. After the computer sleeps, Sessions and Zone pairs (#175) start a new baseline instead of showing an inflated rate.
- **Zone pairs keeps your place, and forgets it when it must** (#172). The selected pair, host, application and page now also survive a list refused because its count is unknown. They are cleared when Junos denies the configuration to the login class. Polling diagnostics ends with a Zone pairs log of the last 200 state changes, without names or addresses, for lab runs.
- **Zone pairs dates its rates** (#171). It shows the device read time of the list on screen, so rates kept between paced reads are dated on a phone too.
- **Sessions read progress** (#173). The clock no longer counts the time a read waits for a hidden or idle tab. Zone pairs and the byte and packet titles use the singular for one.
- **Sessions polling diagnostics say what CPU leaves out** (#167). The figures cover the server's request thread only. Waiting, NETCONF transport threads and other processes are not in them.
- **Policies and Objects links follow the applied query** (#185, #189). A detail link, a row filter or the address bar of Policies or Objects no longer picks up a query edit that has an error and was never applied.
- **Root policy CSVs say when the root scope is not verified** (#187, #190). A CSV of the root scope that J-Wicket cannot confirm is the root system's now says so in its first row, with the reason, including when the narrower read was used. Rows, file names, JSON and the 22 columns are unchanged.
- **Sessions exports report rows without a session identifier** (#198, #193). When the device listed rows that have no session identifier, the JSON export now carries `rows_without_id`, and the CSV title line and the export message say how many listed rows were left out. An export with none says nothing extra.
- **Resuming Sessions keeps a read that is already running** (#199, #194). Pausing and quickly resuming the same query no longer cancels the read in progress and sends a second one, which could be held as busy. Refresh and a device filter change still cancel it.
- **A device filter change no longer waits the old query's pace** (#200, #195). When a new device filter is answered busy (HTTP 429) while the old query's list still runs, Sessions retries after the server's `Retry-After` (2 s if it gives none) instead of the old query's paced interval, which could take more than a minute.
- **A second tab waits up to 25 s to join an identical session list** (#202, #170). A waiting request of the same sign-in now waits up to 25 s (`SESSION_LIST_JOIN_WAIT_S`) for an identical session list that is already running, instead of 5 s, which stays under the browser's 30 s request timeout (Spec 004 section 5.5, open question 23, Option A). Other endpoints, device-turn waits and waits for a different list stay at 5 s.
- **Pressure details stay with sessions allowed to read routing engine health** (#203, #168). Only the coarse pressure level is shown to every sign-in. Pressure reasons, since, source and routing engine CPU figures go only to a web session that passed an authorized `/api/health` routing engine CPU read within the last 60 s (`P11_STALE_S`). A pressure 429 never carries CPU figures (Spec 004 section 5.8.4, open question 15).

### Known limitations

- The changes above were checked with fixtures, synthetic replies, unit tests and a local browser. None has run on a device.
- A log line without a time zone may be stamped in the device's zone or in UTC, and J-Wicket does not read `security log utc-timestamp`. The decoded panel may have to wait until after both possible times before it can treat a Sessions read as newer than the line.
- Two tabs of one sign-in whose session reads do not overlap each read the list from the device. A model of measured read times gives 1.4 to 1.5 times the lists of one tab (inferred, not measured).
- Whether an SRX ever lists a session without a session identifier is unknown: #141 was found with a synthetic reply. Sessions exports now say how many such rows they leave out (#198).
- **Lab only.** Nothing in this release has run on a device. The eight dev10 issues (#166, #167, #168, #169, #170, #171, #172 and #175) still need SRX4100 lab runs on this build. The dev10 SRX4100 endurance run stopped in its 150-minute phase on a 97% routing engine CPU reading (record `docs/evidence/2026-12-21-srx4100-dev10/README.md`). B1, restated for the paced Auto interval (governance D33), and Q-LOAD-02 and Q-LOAD-04 remain open.
- The 25 s join wait and the pressure-detail rule were checked with unit and Node tests only. Two-window RPC counts on a device, and the behaviour of login classes that cannot read routing engine health, are unverified.

## v0.1.0.dev10 (2026-12-16)

### Changed

- **Sessions now defaults to Auto.** After each list, the browser waits three times the server's read duration rounded up to whole seconds, with a 15 s minimum. An 8.3 s read gives a 25 s wait. You can raise the minimum to 30 s or 60 s. Saved 2, 5 and 10 s choices become Auto. The Logs and Overview schedules are unchanged.
- **Sessions → Polling diagnostics** shows where the last read spent time, the gap between fresh results and the age of the displayed data. It reports p50 and p95 for up to 20 fresh reads of the current query. Sample IDs distinguish original device reads from deliveries to other tabs. RPC attempts, JSON encoding time and available request-thread CPU measurements use the existing read path.
- **Sessions responds to routing engine load.** The normal limit is 500 matches. Elevated or unknown load reduces it to 200. At high load, use a device filter with at most 100 explicit matches per node. While full lists are held, the gauge can refresh every 15 s. Full-list retries wait for both the paced interval and `Retry-After`. A failed read can update the retry delay while the last good rows remain visible.
- **Zone pairs** keeps a dated snapshot during a slow, uninterrupted read after live rates expire. Motion and rates stop until a fresh sample arrives. The view can restore drill-down selections after a temporary gap in the same context. The idle pause hides the read timer.

### Known limitations

- **Lab only.** Hardware checks for this build are pending. The dev9 SRX4100 measurements exceeded the 15-point B1 budget at the five-second default. The interval follow-up continued after zero idle triggered a mandatory stop. The estimate of 13.5 extra busy points under Auto is a projection from that follow-up. B1 still requires a five-second delay at 500 matches and remains open.
- Diagnostics have fixture coverage. RPC time includes transport and XML handling. Browser update time excludes paint. On-device overhead, load transitions, two-window RPC counts, rate accuracy and drill-down recovery still need verification. Two tabs that miss the five-second sharing window can start separate reads.
- A cached result cannot provide a fresh rate sample. A counter reset that recovers past the previous value without an observable identity or age change can understate a rate.

## v0.1.0.dev9 (2026-12-14)

### Changed

- **Zone pairs** refreshes the matrix or detail view once per successful poll (#144). If a poll starts on time but runs long, the view stops showing stale traffic and keeps the previous counters for that read for up to 30 seconds. A fresh reply can then show rates over the full elapsed time (#161).
- **Concurrent tabs** in the same web session can share the result of an identical read that completes within the five-second wait, even when the ordinary reuse window expires during the read (#160). The window for later requests stays unchanged.
- **Sessions XML parsing** groups the fields of each session and wing and reuses validated per-node counts. The device queries and 500-match limit stay unchanged.
- **Sessions no longer reads an unreadable list as every session ending.** A list reply with no `flow-session-information`, or whose `displayed-session-count` differs from the rows in the same reply (per node on a cluster), or that has neither rows nor a count, is now `failed` with reason `unreadable-list`, so the browser keeps the last rows and read time and retries; a list counting 0 with no rows is still a valid empty list, and the browser also treats an `ok` list with no rows and a positive count as unreadable (verified with synthetic replies in the HTTP and browser retention tests only).
- **Sessions: a lone `Out` wing is used once** (#138). In `src/jwicket/junos/sessions.py` a wing labelled `In` or `Out` fills only its own side; only an unlabelled wing stands in for the forward wing. A reply with only an `Out` wing now has `in: null`, its bytes and packets are counted once, no source or destination NAT is inferred, and the detail panel says the forward wing is not in the reply. Verified with synthetic replies only (parser, HTTP harness and view model tests).
- **Sessions rates** (#140). The rate column, the detail panel's rate history and the export's `rate_kind` now compare each direction's byte counter between two fresh reads: a missing counter is shown as partial or unavailable, a counter that went down as a reset, each with no rate and a new baseline, and a reused read (same `meta.read_at`) leaves rates and history unchanged; a measured zero stays live and apart from the first read's lifetime average (verified with synthetic inputs in `tests/js/sessions-rates.test.mjs`, not on a device).
- At most one session-list RPC now runs at a time for the whole daemon, across operators and views: another list waits up to 5 s, then gets the busy 429, and the slot is released on every exit; summary-only and health reads do not wait for it (Spec 004 section 5.8.3, AC-004-32; verified on synthetic fixtures). The pressure level still does not change the list cap or floors.
- **Chassis-cluster backup copies** (`query.sessionCopies`): without a device role, a session copy is inferred to be a backup only when its byte and packet counters in both directions are all present and zero beside a copy with traffic; a copy with a missing or invalid counter stays visible in Sessions and Overview and Zone pairs counts the copies as unresolved (#146). Checked with synthetic unit tests only, not on a device (inferred).

### Known limitations

- The polling changes were checked with local HTTP fixtures, Node tests and recorded data. Browser frame timing and on-device performance still need verification.
- That every Junos release, and a chassis cluster's per-node list, reports a `displayed-session-count` equal to the sessions it lists is inferred from the two recorded standalone lists (SRX4100 25.2R1-S1.4, vSRX 24.4R2-S3.5); a release that does not would see its session list fail as unreadable (Q-REL-01).
- Whether an SRX ever lists a session with only one labelled wing is unknown: #138 was found with a synthetic reply, and no recorded device reply has one.
- Whether a device ever omits one direction's session byte counters, or lowers them within one session, is unknown; the Sessions partial, unavailable and reset rate states were exercised with synthetic inputs only.
- The single session-list slot has not run on a device; its effect on two operators listing on a routing engine is unmeasured (Q-LOAD-02, Q-LOAD-04).
- The backup-copy inference for cluster sessions with missing counters is synthetic: no HA capture from a device has been recorded (unknown).

## v0.1.0.dev8 (2026-12-13)

### Changed

**The browser console (`jwicket.py`'s static files).** Every item below was checked in Chromium 140 with Playwright 1.62 against the synthetic fixture server only, never against a device. None adds a route, an RPC, a setting, browser storage or a daemon write, and the 500-session cap (governance D25) is unchanged.

- **Sessions has a Zone pairs view** (Spec 009, first part). Beside the table, a grid of source and destination zones: choose a cell, or pick the two zones, then filter by host and application and open the existing session detail. Swap changes which side started the session; replies stay with the pair that started them. Two traffic lanes show the per-session packet and byte deltas between polls (width follows throughput, pulse density packet rate), with how many rows contributed, a directional rate table, and keyboard focus and accessible labels. A partial measurement is shown apart from idle, unavailable and pending counters; sessions without a zone and unidentified applications are counted separately. It reuses the existing session poll. Screen-reader use is not verified.
- **Polling.** The read time and polling state stay visible on narrow screens. After a wait, the console checks tab visibility and inactivity again before it polls; a new session interval applies at the next poll; sessions whose state is not `Valid` are shown amber. When the server sets a higher minimum Logs interval, the effective interval is labelled, and the operator's own choice comes back when that limit drops.
- **Logs.** An unavailable log source says so beside its historical lines. A link can restore one visible line through a SHA-256 fragment bound to its source; no raw log line goes into the link and nothing is stored, but someone holding the link can test guesses about the line, and restoring needs Web Crypto. A paired close record can now show a session closed before Sessions reads it.
- **Policies.** A configuration with no `security` section gets a visibility warning, and the default policy is not inferred. Each zone pair is shown in turn with the global rules and default that apply after it (a repeated rule counted once; past 1,000 extra copies, the remaining paths link to the full order). Contributing configuration groups are shown, and text contrast is raised. `match-policies` examples use placeholders for values that are ambiguous or excluded.
- **Sessions grid work.** The grid reuses its empty row structure across scroll frames and repeated labels within a batch of rows; on 2,000 synthetic rows, median scripting time fell 11.4%, and fast full-range scrolling had more frame gaps over 25 ms (60 to 114) while one-row scrolling had fewer (36 to 7). No smoothness claim is made.
- `jwicket-install open --help` no longer mentions an `ssh -L` line: `open` has printed none since the tunnel was withdrawn (governance D27).

### Known limitations

- The console changes above have not run on a device: Q-LOAD-02 (polling on a device) and the Spec 009 device, accessibility and performance checks (AC-009-05 to 07) are open.
- The workstation installer has not run on Python 3.14, the Python of Ubuntu 26.04 (unknown). Every pin in `requirements-install.txt` has a hashed CPython 3.14 wheel for Linux x86_64 (checked with `pip download` on 2026-12-12).

## v0.1.0.dev7 (2026-12-10)

### Changed

**The daemon (`jwicket.py`):**

- **Every route needs a session unless it is public.** The router refuses any route not added as public until it finds a live session, so a route that forgets its own check answers 401 instead of being served (architecture gap 4, closed). The public routes are the page and `/static/`, `/healthz`, `/api/session`, `/api/login` and `/api/logout`.
- **A Host allowlist by default.** When `allowed_hosts` is not set, it is derived from the listen address and port, and any other `Host` gets 421. A wildcard bind (`0.0.0.0` or `::`) without `allowed_hosts` is refused at startup (architecture gap 5, closed). The installers already set `allowed_hosts`, so installed settings do not change.
- **Multinode HA when the inventory filter falls back.** When the device rejects the full configuration filter and no chassis cluster is confirmed, one more committed-configuration read asks only for the Multinode HA peer fields. A missing peer is not taken as evidence of standalone mode.
- **On-box log reports with records.** On the lab SRX4100 (Junos 25.2R1-S1.4) a populated report reply holds every record as text in one entry; J-Wicket read only the element's own text and showed an empty report with no error (verified, `docs/evidence/2026-12-08-srx4100-log-report/README.md`). It now reads every entry's text, one line per record, and turns an entry made of child elements into one `key="value"` line, for releases not yet read (Q-REL-01).
- **Report times in the device's local time.** With a configured time zone J-Wicket can convert, an age bound is sent in the device's local time and report times are read in that zone. Before, a device six hours behind UTC was asked for records six hours ahead and returned none (verified on the lab SRX4100, US/Central).
- Messages no longer point at an SSH tunnel (governance D27).
- **Cross-site and cross-port `/api/` requests are refused, and every signed-in route needs the CSRF token.** Every `/api/` request whose `Sec-Fetch-Site` header is present and is not `same-origin` or `none` gets 403 (`reason: fetch-site`) before its session is looked up, the session, sign-in and sign-out routes included; a request without the header (curl, the installers, an older browser) goes on to the session and token checks. Every route that needs a session now needs the session's `X-CSRF-Token` header, GETs included (403, `reason: csrf`), and only a request that carries it refreshes the idle clock. So a page served by another service on the same host name, on another port, can no longer read through an operator's session or keep it alive from the operator's browser (architecture gap 8, narrowed). The console sends the token on every request and, after a 403 `csrf`, reads it again once. That browsers send `Sec-Fetch-Site` and that a page cannot set it is inferred from the Fetch Metadata specification; no browser was checked.
- **A web session answers only to the address it signed in from** (owner decision, 2026-12-09; architecture gap 8, narrowed further, not closed). The address is the TCP peer's IPv4 address or IPv6 /64, an IPv4-mapped address counting as the IPv4 address, never a header, and no setting turns this off. From any other address the session's cookie, live or ended, is answered as a token J-Wicket never issued (401, `reason: unknown`; `GET /api/session` answers unauthenticated, with no CSRF token and nothing about why or when the session ended), neither refreshes nor ends the session, and is audited as `session_refused`, aggregated. A new sign-in in that browser from a new address by the same Junos user ends the earlier session; a sign-out from another address, or a sign-in there with another account, does not.
- **Bounds before sign-in.** A diagnostic log line keeps at most 256 bytes of the request line or path, counted escaped and in UTF-8 as the file writes them, so one response line is at most 335 bytes from an IPv4 client, where one request could write about 64 KB; about 12,000 requests now rotate the default 4 MB diagnostic log, where about 63 did (measured offline, not on a device). `[log] file` is refused at startup without a separate `[log] audit_file`, as are the two naming one file or one naming the other's rotated copy, so a request flood cannot rotate the audit trail away with the diagnostic log; the installers already set both. A sign-in body nested too deeply to parse is answered 400, not 500. The Content-Security-Policy adds `trusted-types 'none'`: no Trusted Types policy can be created.
- **HA says why, and a refused configuration filter falls back once.** The HA chip and the Overview badge carry a reason for every result but a recognised chassis cluster, written from what J-Wicket checked (`ha.checks`, closed sets, so no device text reaches the browser), and standalone needs positive evidence from both checks. For configured Multinode HA, J-Wicket shows this independent node only and does not check peer health or failover. It describes a two-node deployment conditionally rather than inferring the number of nodes. When Junos refuses the full configuration filter to the login class (a class that may not view `chassis`, for example), J-Wicket retries once with the minimal filter and keeps the policy inventory instead of losing all of it; the warning on that path no longer calls what it read the root system's. `meta.root_confirmed` is false, with a warning, after any fallback and when the reply does not show the root system's configuration (architecture gap 6, narrowed). No RPC was added.
- **The console says it is an unsupported lab pre-release, and which build it is.** The sign-in card shows "Lab pre-release: unsupported, not security-reviewed (gate G1 not passed)", and the rail's foot says "lab pre-release, read-only". An About J-Wicket panel, opened from the rail and from the command palette, shows that label, the version, the build (the first 16 hex characters of the bundle's payload SHA-256, which `GET /api/session` already returned), the sign-in backend, the session limits and where the documentation is, and copies the version and build for a report. It sends no request of its own. The sign-in reply now carries the build as well as the version, from the same helper as `GET /api/session` (`release_facts()` in `api.py`), so a tab that signs in again after an upgrade shows the version and build of the process that answered, never one process's version with another's build. A build the server does not report, or reports malformed, reads "Not reported" with no cause given; only the server's explicit null adds that J-Wicket is not running from a bundle.
- **First-failure messages name fixes that exist.** A sign-in as `root`, in any letter case, gets "The root account cannot sign in to J-Wicket. Sign in with your own named Junos account."; it is still the format check's 401, sent before NETCONF is opened, with no throttle budget used and the same audit record. The 421 for an unexpected `Host` reads "Open J-Wicket at the address the installer printed (unexpected Host header).", naming no allowed host or port. When J-Wicket does not answer, the console says to check that this computer reaches the management address and port over HTTPS and that the management source filter admits TCP 9443 or the installed port, and names `jwicket-install status`, where it pointed at an SSH tunnel; an offline card says this once. A sign-in 503 no longer ends "try again in a minute": one the server marks `reason: unavailable` adds "If this persists, an administrator can check that NETCONF is enabled: show configuration system services netconf.", and any other but the session cap adds "If this persists, an administrator can find the reason in the J-Wicket diagnostic log.", which names no cause.
- **The browser's 429 hold-off for `/api/sessions` is keyed by `rows`.** A 429 on the session list no longer holds back the Overview gauge's `rows=none` read until its `Retry-After`, nor the reverse; the server already throttles the two apart. Pacing is unchanged, so the Overview still sends its list read 1.6 s after its summary read.
- **Sessions shows how long a read has taken.** While a read runs, a line under the view head says what the browser is waiting for and the seconds elapsed: the browser's wait, request pacing included, since the endpoint sends no progress. The line keeps its place, so a refresh does not move the table, and a screen reader hears it once per run of reads of one set of device filters, not on every poll.
- **Sessions keeps the last good table when a reply's table is unreadable.** A 200 reply whose session table is missing, has a status the view does not know, or says `ok` without a list of rows is now treated as a failed read: the last good rows and their read time stay, the view says "J-Wicket could not read the session table in the response.", and it reads again after at least 15 s, as after a device failure. Before, such a reply was applied as a new read.
- **One CSV formula neutraliser in the browser.** The Logs and Sessions exports share `csvCell` in `format.js`, which puts `'` before a cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return, as both copies did; a test reads that set from the shipped file and checks that it neutralises at least what the server's CSV export does. A clicked Logs value holding a literal `*`, and the Policies and Sessions links built from one, are now quoted, so as free text or after a text key the filter matches only that value; an address key (`src`, `dst`, `ip`, `natsrc`, `natdst`) still reads a quoted `10.0.0.*` as a prefix.
- **Licensed under the Apache License 2.0** (owner decision, 2026-12-10). `jwicket.py` carries `SPDX-License-Identifier: Apache-2.0` and the copyright line in two comment lines after the shebang, outside the payload digest, which does not change.

**The installers (the wheel, the op script and the container):**

- **`--access tunnel` and `--backend lab-token` withdrawn** (governance D27, 2026-12-08): `--access tls` is the only mode. Both are refused with their reason before anything reaches the device. A receipt of an earlier tunnel install is still read, and `status` and `open` say how to move it to TLS.
- **No NETCONF-removal stage in an install.** Only `lab-token` installs planned it. `--remove-netconf-after` is refused with its reason; `--keep-netconf` is accepted with a note that it has no effect. The uninstall's `--remove-shared` NETCONF stage stays.
- **`gh` 2.93.0 or later for P-A and P-B.** The workstation installer reads `gh --version` once; an older `gh`, or one whose version it cannot read, counts P-A and P-B as failed ("gh older than 2.93.0") and the run goes on to P-C and P-D. P-B adds `--deny-self-hosted-runners`.
- **Rollback deltas read forward, with a direction guard.** The installers read what commit `n` changed with `get-rollback-information` `rollback=n`, `compare=n+1`. They sent the other order before, which returns the inverse, so uninstall kept `language python3`, `netconf ssh` and `allow-url-for-python` (S1, S8, S9) even when the installer had added them, and the installer's own pending bootstrap was refused as someone else's pending commit (R-PENDING) on M1's NETCONF-off path, M4 and M4U (inferred from the code). The forward order is verified on vSRX 24.4R2.21 over NETCONF (Spec 006, section 12) and was read on the lab SRX4100 (Junos 25.2R1-S1.4) through the CLI, which sends the same RPC arguments (owner-verified, `docs/evidence/2026-12-09-srx4100-rollback-direction/README.md`). The history now counts only when the installer's newest change to a J-Wicket statement agrees with the committed configuration and every newer commit is one of the installer's own whose change was read (Spec 006, section 7.9); otherwise it credits nothing, S1, S8 and S9 stay ("sources disagree"), the pending commit is not taken for the installer's bootstrap, and the run prints one line saying why. The installers never read another account's rollback delta. No RPC and no write was added.
- **Direct uninstall warns about leftover configuration containers.** Junos can retain empty containers under `system extensions`. The installer does not delete that shared hierarchy; verify exact restoration against the saved pre-install configuration.
- **The op script starts no process to read veriexec.** It reads `security.mac.veriexec.state` with `sysctlbyname` through `ctypes`, in its own process (a fixed name, a 256-byte buffer, printable ASCII only), where it ran `/sbin/sysctl` with `subprocess`. A failed or refused read still falls back to the operator's typed attestation ("read by hand"). Its build, `tools/jwicket_install/build_op.py`, refuses an embedded module with an import statement (`import` or `from ... import`) of `subprocess`, `_posixsubprocess`, `pty`, `multiprocessing`, `asyncio` or `concurrent`, at module level or inside a function. The check reads the source, so it catches that plain spelling, not a module name passed to `importlib.import_module` or `__import__`, or one built at run time. PyEZ's local `Device()`, which the op script opens, still has ncclient start the `netconf` command (verified in the junos-eznc 2.8.3 and ncclient 0.7.1 source, inferred on a device).
- **Licensed under the Apache License 2.0** (owner decision, 2026-12-10). `jwicket-install-op.py` carries the same two comment lines after the shebang, outside its modules digest, which does not change. The installer wheel carries `LICENSE` and `NOTICE` in its `.dist-info` with `License: Apache-2.0` in its metadata. The container image is labelled `org.opencontainers.image.licenses="Apache-2.0"`; its only copy of `LICENSE` and `NOTICE` is the wheel's, so an image built from `v0.1.0.dev6` or an earlier tag has none.

**Release:**

- The notes take their change list and this release's known limitations from this file, carry a standing list of known limitations, and hold a line for an Alpha Exit record that the owner fills in after publication (`tools/release_record.py alpha-exit`). Text copied into the notes unchanged must hold each paragraph and list item on one line. `tools/release_record.py record` and `fetch` refuse a `gh` older than 2.93.0.
- **`build` waits for CI's checks.** `release.yml` gains `lint` (ruff, mypy), `js` (every Node test, then `regexvm.test.mjs` and `query.test.mjs` again with `--js-regexp-modifiers`), `install-test` and `install-autospec`, which run `ci.yml`'s jobs of the same names on the tagged commit, and `build` needs all four. `attest` and `publish` also check `RELEASE-NOTES.md` against the digest `build` recorded. The run with modifier groups fails, instead of skipping, when the engine has none; CI's `js` job and the new `make test-js` run it too. CI's `ansible`, `actionlint` and `container` jobs still run only in CI (Spec 006, section 11.3).
- **The bundle build refuses process and code-loading imports.** `tools/bundle.py` refuses to build when a module it embeds imports `subprocess`, `pty`, `multiprocessing`, `asyncio`, `concurrent`, `pickle`, `marshal`, `shelve`, `runpy`, `code`, `codeop`, `imp`, `zipimport` or `builtins` (or `_posixsubprocess`, `_pickle` or `_ctypes`), names `os.system`, `os.popen` or an `os` exec, spawn or fork function, or uses `eval`, `exec`, `compile` or `__import__`. `ctypes` is allowed in `pressure.py` only and `importlib` in `app.py` only. The check reads the source, so it catches plain spellings, not a name built at run time, and it does not cover PyEZ, ncclient or paramiko.
- **The `lint` gate type-checks the test fakes.** mypy now also checks `tests/fakes_junos.py`, `tests/fakes_onbox.py`, `tests/install_support.py` and `tests/helpers.py` (`pyproject.toml`), so the release's `lint` gate checks each installer fake against the interface in `tools/jwicket_install/transport.py` that it stands in for.

### Known limitations

- No release build with these changes has run on a device. A build with the Multinode HA fallback (jwicket#83) ran on a vSRX 24.4R2.21 Multinode HA pair in a lab retest on 2026-12-08, recorded in `docs/governance.md` ("Phase 2 follow-up: Make HA detection more robust"); that record does not say how the build was made or which of the other changes it held. No other run of these changes on a device is recorded. The other device facts above come from runs of `v0.1.0.dev6`, from replies recorded on the lab SRX4100 and, for the rollback direction, from a vSRX 24.4R2.21 read that this repository does not record.
- None of the following has run on a device, as a build or from source; each is tested offline only, against fakes, fixtures and recorded replies: the rollback direction guard, the `Sec-Fetch-Site` and CSRF token checks, the session address binding, the bounds before sign-in, the HA reasons and the refused-filter fallback, the pre-release label, About panel and messages, the `rows` hold-off key, the Sessions progress line, the Sessions table kept after an unreadable reply, the CSV and Logs changes, and the op script's veriexec read. The refused-filter fallback replays a refusal with a fake device, and the rule behind `meta.root_confirmed` is inferred, pending a restricted-class device trial.
- The report reading for entries made of child elements is tested on synthetic replies only: no device has sent one (Q-REL-01).
- A hand-written settings file that binds `0.0.0.0` or `::` without `allowed_hosts` now stops J-Wicket at startup.
- A hand-written settings file with `[log] file` but no separate `[log] audit_file` now stops J-Wicket at startup, and so does one whose two log files are one file, or one the other's rotated copy. The installers set both.
- An operator whose address changes during a session (a VPN reconnect, a network move, a new lease) gets 401 `unknown` and must sign in again; until then that browser's requests are audited as `session_refused`, as a replay would be. Signing in again with another account, in another browser or with the lab token leaves the earlier session in place until its idle limit or the per-user limit ends it. Someone who holds both the cookie and that account's password can end the session from any address by signing in as that account in the cookie's browser; when every session slot is taken and that account holds fewer sessions than the per-user limit, this also frees the session's slot for that sign-in, which would otherwise be refused. That the address J-Wicket sees on a device is the operator's, or the NAT's in front of it, is inferred: no device run has recorded it.
- Architecture gap 8 is narrowed, not closed. Cookies are not isolated by port, so any other HTTPS service on J-Wicket's host name, such as J-Web on the same management address, still receives the session cookie, and a replay of it still works from the operator's own address: from behind the same NAT or the same IPv6 /64. On a device still running an earlier `--access tunnel` install every client is `127.0.0.1`, so the address binding separates no one who can open a tunnel.
- An `/api/` request whose `Sec-Fetch-Site` header is empty or holds a value J-Wicket does not know is refused (403, `reason: fetch-site`), as `same-site` and `cross-site` are, so a browser or proxy that sends such a value cannot use the console. That browsers send only the specification's values is inferred.
- After a commit that is newer than the installer's last change and is not one of its own (another account's commit, or Junos's own rollback of a stage that was not confirmed, as after a failed run with `--keep-partial`), the installers' commit history decides nothing: uninstall keeps `language python3`, `netconf ssh` and `allow-url-for-python` ("sources disagree"), and a group-layout or on-box run needs `--adopt`. On the lab SRX4100 the rollback direction was read through the CLI only; the NETCONF reply there, and any other release, are not recorded (Q-INST-01).
- M4 has not completed a real-device qualification run. The lab runbook describes what to verify; it is not a test result. The dev6 standalone alpha decision does not cover this tag.
- Whether an op script (M4, M4U) may import `ctypes` and call `sysctlbyname` under veriexec is unknown (Q-INST-05), as it was for running `/sbin/sysctl`; a refused read asks for the typed attestation. On the lab SRX4100 a process started by extension-service read `kern.cp_time` that way (owner-verified, `docs/evidence/2026-12-06-srx4100-re-load-phase0/README.md`), but it loaded the C library with `find_library("c")`: the `CDLL(None)` form the op script uses has not run on a device and is inferred to work. The read has no timeout, where `/sbin/sysctl` had 5 s; a kernel read is inferred to return at once.
- Logs click-to-filter still writes two kinds of value bare that the filter does not read back as themselves: after a key, a value starting with `:` (the IPv6 address `::1`, for example) turns the whole term into free text, and a value starting with `/` can be read as a regular expression, or refused as a malformed one.
- The release's new `lint` gate installs ruff and mypy by version, not by hash (`requirements-dev.txt` has no hashes); it runs on its own runner and ends before `build` starts.
- Sessions still polls every 5 seconds by default. On `v0.1.0.dev6`, on a standalone vSRX 24.4R2.21, that interval exceeded both log budgets (Q-LOAD-03, partial, `docs/evidence/2026-12-08-vsrx-dev6-browser-polling/README.md`). These changes were not measured; that they log the same per poll is inferred.
- `pressure.py` is shipped but not used: reads do not back off under routing-engine load yet.

## v0.1.0.dev6 (2026-12-07)

### Changed

**The daemon (`jwicket.py`):** no change. The bundle is built from the same `src/` as `v0.1.0.dev5`; only its version and its source commit differ, so its SHA-256 differs too.

**The installers (the wheel and the op script):**

- **Upgrades restart J-Wicket.** On the lab SRX4100 a commit that changes only the app's checksum leaves the old process running (verified, `docs/evidence/2026-12-07-srx4100-dev5-upgrade/README.md`). An upgrade now reads J-Wicket's process id before it changes anything, and refuses, with nothing changed, when it cannot. After the runtime stage's commit, if no new process id appears within 10 s, it sends one restart, the same as `request extension-service restart-daemonize-app` (verified on that device), and C4 then waits for the new start line. When such a stage fails and Junos has rolled it back, the previous build is restarted the same way. The restart is the installers' one new write, added under ADR 0017 amendment 1. The op-script installer (M4) does the same, but has not run on a device.
- **Uninstall checks `--evidence-dir` early.** The dry run, and `--apply` before it asks for the host name, check that the directory exists and can be written, and stop with exit 2 if not (QA sweep, finding 1).
- **Uninstall names what it keeps.** `Stays:` lines print the statement, not only its key (QA sweep, finding 6).
- **Status line:** the line every installer prints first names the container (M3) as well as the workstation installer (M1) (governance D26).

**The container (M3):** the image sets `USER` and `LOGNAME`. Without a user name for the uid the guide runs it as, paramiko's SSH-configuration lookup raised `KeyError` and every device command failed (QA sweep, finding 2). CI runs the image as an unknown uid.

### Known limitations

- Found later (governance D27, 2026-12-08): these installers still offer `--access tunnel` and `--backend lab-token`, which the owner withdrew after publication. The tunnel was refused on the lab SRX4100 (`docs/evidence/2026-11-24-srx4100-lab/README.md`). Use `--access tls`.
- Found later (`docs/evidence/2026-12-08-srx4100-log-report/README.md`): on the lab SRX4100 the on-box log report shows no records where the device has some, with no error; and age bounds are sent in UTC, which on a device in another time zone asks for the wrong window.
- Architecture gaps 4 and 5 are open in this build: each route checks the session itself, and with `allowed_hosts` unset any `Host` is accepted (the installers set it).
- When the device rejects the full inventory filter, Multinode HA settings are not read, and the snapshot says so.
- `pressure.py` is shipped but not used: reads do not back off under routing-engine load yet.
- Found later (Q-LOAD-03, `docs/evidence/2026-12-08-vsrx-dev6-browser-polling/README.md`): on a standalone vSRX 24.4R2.21, Sessions at its 5-second default added 64.8 lines a minute (21.6 of them command entries) and 7.38 KiB a minute to the log that records NETCONF commands, over both the L8 budget of 30 lines a minute and the owner's 5 KiB a minute. Logs at its 5-second default stayed within both; the Overview was not measured. No default was changed. Partial, not certified.

## v0.1.0.dev5 (2026-12-07)

### Changed

**The daemon (`jwicket.py`):**

- **Session lists:** J-Wicket lists sessions only when at most 500 match the request; above that it returns the count and asks for a narrower filter. Before, the limit was 5,000. The change followed load tests on the lab SRX4100 (governance D24 and D25).
- **`pressure.py`:** a CPU sampler for read back-off (ADR 0016). It is in the bundle, but nothing imports it yet, so it never runs.

**The installers (the wheel and the op script):**

- **Status reads:** Junos 25.2R1-S1.4 rejected the native JET status RPC (verified, `docs/evidence/2026-11-30-srx4100-dev4-status-replies/README.md`). The installers now fall back to the fixed command `show extension-service status jwicket.py`, with a 60 s timeout.
- **Uninstall check C13** fails closed: it deletes files only when two status reads 10 s apart both say J-Wicket is not running.
- **Check C4** ends at once, quoting the file, when J-Wicket writes a new `startup-refused.txt`, instead of waiting 90 s. This had not run on a device at publication.
- **Sign-in accounts:** after an install with the `netconf` backend, the summary prints example Junos statements for three sign-in accounts: read-only, a security class and super-user. The installer applies none of them.
- **`jwicket-install guide`** (new): an interactive setup, preview and optional install on a lab device. It never logs in as root or asks for the root password.
- **Windows:** `jwicket-install` refuses to run on native Windows, and points to WSL2.
- **Status line:** reworded to say that the workstation installer (M1) has run on a device (governance D26).

### Known limitations

- Found later (`docs/evidence/2026-12-07-srx4100-dev5-upgrade/README.md`): these installers cannot upgrade a running J-Wicket on the lab SRX4100. The commit that changes `jwicket.py`'s checksum does not restart it, so no new start line comes and check C4 fails safely. Fixed in `v0.1.0.dev6`.
- Found later (`docs/evidence/2026-12-07-srx4100-qa-sweep-m3/README.md`): the container (M3) built from this release runs only with `-e USER=app` added to the guide's `docker run` (finding 2), and uninstall `--apply` checks `--evidence-dir` only after the host name and `lab only` are typed (finding 1). Both fixed in `v0.1.0.dev6`.
- `pressure.py` is shipped but not used: reads do not back off under routing-engine load yet.

## v0.1.0.dev4 (2026-11-27)

### Changed

Written from the commits between the tags (`git log v0.1.0.dev3..v0.1.0.dev4`); the published notes had no change list.

**The daemon (`jwicket.py`):**

- **Session validity in its own column.** `validity` comes from `sess-state`; the State column keeps the HA state only (owner decision, 2026-11-26). That `sess-state` is the CLI's "Session State" is inferred.
- **Session wings** read `tunnel-id` when there is no `tunnel-information`, and keep fields the parser does not model in an `extra` field instead of dropping them, as the session lists recorded on the lab SRX4100 (25.2R1-S1.4) and a lab vSRX (24.4R2-S3.5) require.

**The installers:** no code change; only the version.

### Known limitations

- Found later: Junos 25.2R1-S1.4 rejects the native JET status RPC these installers use (verified, `docs/evidence/2026-11-30-srx4100-dev4-status-replies/README.md`). As the `v0.1.0.dev5` notes record, that left the published installer's runtime stage unconfirmed, and Junos rolled it back. The M1 runs of dev4 on 6 and 7 December used installers with the fix that `v0.1.0.dev5` first shipped.
- No installer had run on a device when it was published. J-Wicket had run, installed by hand, on the lab SRX4100: in its first lab run, on 24 and 25 November (`docs/evidence/2026-11-24-srx4100-lab/README.md`), and, as the released `v0.1.0.dev3`, on 26 November (`docs/evidence/2026-11-26-srx4100-dev3/README.md`). On 26 November a temporary build derived from `v0.1.0.dev3` also ran on two standalone lab vSRXs (`docs/evidence/2026-11-26-vsrx-vlab/README.md`).
- J-Wicket lists up to 5,000 matching sessions. Found later on the lab SRX4100: lists of about 1,000 rows took 21 to 31 s (governance D24).
- `--access tunnel` was refused on the lab SRX4100 (`docs/evidence/2026-11-24-srx4100-lab/README.md`), as its warning says; it was later withdrawn (governance D27).

## v0.1.0.dev3 (2026-11-25)

### Changed

Written from the commits between the tags (`git log v0.1.0.dev2..v0.1.0.dev3`); the published notes had no change list.

**The daemon (`jwicket.py`):**

- **Regular expressions in a linear-time matcher.** The browser runs a user's regular expression in a matcher whose time grows linearly with the line and the pattern (`regexvm.js`), replacing a static check that let slow patterns through (owner decision, ADR 0013). Lookaround and back-references are refused.
- **The owner's hardening patch:** admission controls for reads and connections, private log and audit outputs, a reply budget for file logs, a periodic audit of log reads, refusal of `root` and of `netconf_port` 23, and PyEZ's stored password dropped after connecting.
- **Sign-in throttle:** sources are compared as networks (an IPv6 source as its /64, an IPv4-mapped address as the IPv4 address), and the budget check and the backend slot are taken under one lock. The patch's failure budget per user name across sources was dropped before the release (owner decision): with it, anyone who knew a user name could keep that account out.
- **Connections over the cap** wait for a slot in a waiter thread, never on the accept thread.

**The installers:** no code change; only the version.

### Known limitations

- The installers' code is `v0.1.0.dev4`'s apart from the version, so they use the native JET status RPC that Junos 25.2R1-S1.4 rejects (inferred from `git diff`; only dev4's installer was run there).
- No installer had run on a device when it was published.
- J-Wicket lists up to 5,000 matching sessions (see `v0.1.0.dev4`).
- `--access tunnel` was refused on the lab SRX4100; it was later withdrawn (governance D27).

## v0.1.0.dev2 (2026-11-25)

### Changed

The first published pre-release; `v0.1.0.dev1` stayed a draft. Its notes had no change list. Between the two tags only the release workflow (its `publish` job creates the draft and uploads the assets by the release id it created) and the version changed (`git log v0.1.0.dev1..v0.1.0.dev2`). What the release contains is not listed here; its release notes describe the installers and their checks.

### Known limitations

- There is no release record for this tag in `docs/releases/` (the first is `v0.1.0.dev3`'s), so provenance source P-C is not available for it.
- The installers' code is `v0.1.0.dev4`'s apart from the version, so they use the native JET status RPC that Junos 25.2R1-S1.4 rejects (inferred from `git diff`).
- No installer had run on a device when it was published; J-Wicket itself had run only installed by hand, on the lab SRX4100, in its first lab run (`docs/evidence/2026-11-24-srx4100-lab/README.md`).
- J-Wicket lists up to 5,000 matching sessions (see `v0.1.0.dev4`).
- `--access tunnel` was refused on the lab SRX4100; it was later withdrawn (governance D27).
