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

**The daemon (`jwicket.py`):**

- **Every route needs a session unless it is public.** The router refuses any route not added as public until it finds a live session, so a route that forgets its own check answers 401 instead of being served (architecture gap 4, closed). The public routes are the page and `/static/`, `/healthz`, `/api/session`, `/api/login` and `/api/logout`.
- **A Host allowlist by default.** When `allowed_hosts` is not set, it is derived from the listen address and port, and any other `Host` gets 421. A wildcard bind (`0.0.0.0` or `::`) without `allowed_hosts` is refused at startup (architecture gap 5, closed). The installers already set `allowed_hosts`, so installed settings do not change.
- **Multinode HA when the inventory filter falls back.** When the device rejects the full configuration filter and no chassis cluster is confirmed, one more committed-configuration read asks only for the Multinode HA peer fields. A missing peer is not taken as evidence of standalone mode.
- **On-box log reports with records.** On the lab SRX4100 (Junos 25.2R1-S1.4) a populated report reply holds every record as text in one entry; J-Wicket read only the element's own text and showed an empty report with no error (verified, `docs/evidence/2026-12-08-srx4100-log-report/README.md`). It now reads every entry's text, one line per record, and turns an entry made of child elements into one `key="value"` line, for releases not yet read (Q-REL-01).
- **Report times in the device's local time.** With a configured time zone J-Wicket can convert, an age bound is sent in the device's local time and report times are read in that zone. Before, a device six hours behind UTC was asked for records six hours ahead and returned none (verified on the lab SRX4100, US/Central).
- Messages no longer point at an SSH tunnel (governance D27).

**The installers (the wheel, the op script and the container):**

- **`--access tunnel` and `--backend lab-token` withdrawn** (governance D27, 2026-12-08): `--access tls` is the only mode. Both are refused with their reason before anything reaches the device. A receipt of an earlier tunnel install is still read, and `status` and `open` say how to move it to TLS.
- **No NETCONF-removal stage in an install.** Only `lab-token` installs planned it. `--remove-netconf-after` is refused with its reason; `--keep-netconf` is accepted with a note that it has no effect. The uninstall's `--remove-shared` NETCONF stage stays.
- **`gh` 2.93.0 or later for P-A and P-B.** The workstation installer reads `gh --version` once; an older `gh`, or one whose version it cannot read, counts P-A and P-B as failed ("gh older than 2.93.0") and the run goes on to P-C and P-D. P-B adds `--deny-self-hosted-runners`.

**Release:** the notes take their change list and this release's known limitations from this file, carry a standing list of known limitations, and hold a line for an Alpha Exit record that the owner fills in after publication (`tools/release_record.py alpha-exit`). Text copied into the notes unchanged must hold each paragraph and list item on one line. `tools/release_record.py record` and `fetch` refuse a `gh` older than 2.93.0.

### Known limitations

- No release build with these changes has run on a device. A build with the Multinode HA fallback (jwicket#83) ran on a vSRX 24.4R2.21 Multinode HA pair in a lab retest on 2026-12-08, recorded in `docs/governance.md` ("Phase 2 follow-up: Make HA detection more robust"); that record does not say how the build was made or which of the other changes it held. No other run of these changes on a device is recorded. The other device facts above come from runs of `v0.1.0.dev6` and from replies recorded on the lab SRX4100.
- The report reading for entries made of child elements is tested on synthetic replies only: no device has sent one (Q-REL-01).
- A hand-written settings file that binds `0.0.0.0` or `::` without `allowed_hosts` now stops J-Wicket at startup.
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
