# SRX4100 Alpha Exit run for v0.1.0.dev7: upgrade from dev6 by M3, steps 0 to 6b, 2026-12-10

**Status: steps 0 to 6b ran; step 4b (optional) did not. This record passes no gate and marks no gate
or matrix cell.** The run follows the [SRX4100 Alpha Exit plan](../../test-plans/srx4100-alpha-exit.md)
as on `main` at `5459b03`, the commit the owner's go named. Steps 0 to 5 are recorded as first filed
(#124). Step 6 removed J-Wicket by M3 and step 6b removed the temporary account `ACCOUNT_TEMP`, each on
the owner's own go given in chat: "Go for step 6" and, after step 6's result, "Go". `v0.1.0.dev7` is no
longer installed on the lab SRX4100. Results are owner-verified
([ADR 0017](../../adr/0017-sole-maintainer-interim.md)) once the owner has checked them against the
plan, never certified. No Alpha Exit decision is made or implied here: the owner decides after the run.
The [Alpha Exit record](../../releases/v0.1.0.dev7.alpha-exit.md) is not changed by this update: its
step 6 and 6b rows are filled once it settles (see [After step 6b](#after-step-6b)).

**A commit by other means during the run, explained by the owner.** At 19:20:03 device time (about
00:46:22 UTC on the desk), between step 4 and step 5 and about 18 s before step 5's tool signed in,
the owner's account `ADMIN_C` committed from a CLI session (`commit and-quit`, no comment;
`raw/step5/ic-window.txt`, first lines); the history lists it as entry 0 at 19:20:06. A read-only
`show system rollback compare 1 0` afterwards shows that it changed one thing only: the
`encrypted-password` of the restricted operator `ACCOUNT_RO` (`raw/step5/owner-commit-compare.txt`).
Asked whether it was only to set that password for step 5, the owner wrote in chat on 2026-12-11:
"Yes, because I removed the jwicket-env file earlier." Deleting that plain-text file (precondition 7)
also deleted the only copy of the account's password, so the owner set a new one before signing in.
The plan's rules allow no commit by other means from step 1 until step 6 ends; this one was not
stopped for at the time. It does not change step 5's result, and it moves step 6's rollback
numbers by one. See [Deviations](#deviations-from-the-plan), item 1, and [Step 6](#step-6-uninstall-by-m3-and-compare).

## Setup

- **Device:** the lab SRX4100, Junos `25.2R1-S1.4`, standalone (`raw/step0/12-chassis-cluster.txt`),
  one routing engine (`raw/step0/13-chassis-hardware.txt`), `system management-instance` set
  (`raw/step0/17`), veriexec `loaded active enforce` (`raw/step0/10`). Managed by a cloud manager
  over outbound SSH (`--ack-managed`). J-Web is enabled on fxp0 (`system services web-management
  https`, `raw/step0/04`), the address J-Wicket listens on.
- **Clock:** the device runs about 33.5 minutes fast. Step 4's restart was sent at 00:37:20 desk UTC
  and its start line reads 01:11:02 device UTC; step 5's sign-in was at 00:46:42 desk UTC and J-Wicket's
  audit line reads 01:20:23. Times below are desk UTC unless marked "device"; Junos's own times are
  device CST (UTC-6), so 18:56 device CST is 00:56 device UTC, about 00:22 desk UTC.
- **Candidate:** [`v0.1.0.dev7`](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev7),
  commit `19f958714d5004b5d77da0a274315b8d299fe474`, `jwicket.py` SHA-256
  `696093ae4298838cee7a6bca623440bbb64bb6e03dbf7934c2d560c04cf3aff2`, payload SHA-256
  `89ae3d36fd0953d5147acae640adfd563a5497637d84d3524c34ee9a7b3b57b7`. Its
  [release record](../../releases/v0.1.0.dev7.sha256sums) merged in #122 (`59a69e7`) at 00:18:11 (GitHub's merge time).
- **Starting state:** `v0.1.0.dev6` as process 16726, installed by M3 in the
  [dev6 upgrade](../2026-12-07-srx4100-dev6-upgrade-m3/README.md), with its receipt in the QA sweep's
  state directory on the lab server.
- **Method:** M3 from the lab server: the image `jwicket-install:0.1.0.dev7` built there from the
  attested wheel, run with the container guide's `docker run`, the QA sweep's state directory, a
  known-hosts file holding only the device's key, and an agent holding only the QA sweep's key.
  Overrides `--lab-hardware` and `--ack-managed` only.
- **Certificate:** the QA sweep's self-signed certificate, kept since, SHA-256 fingerprint
  `95:94:63:78:69:74:4F:42:EA:D7:CB:7D:7C:D3:86:14:3B:51:ED:02:DB:7A:45:A6:98:6B:38:0E:43:0D:ED:B0`
  (`raw/step0/20-tls-crt-fingerprint.txt`), pinned in every check.
- **Restricted operator:** `ACCOUNT_RO`, a local account in the built-in `read-only` class, with a
  password (`raw/step0/05`, `raw/step0/23-jwicket-lines-redacted.txt`).

## Preconditions

The owner's words in chat are quoted with obvious typos and punctuation corrected.

| # | Precondition | As held |
| --- | --- | --- |
| 1 | The owner's decision row | [Governance D28](../../governance.md#25-decisions-pending), in the owner's words: "D28: upgrade dev6 to v0.1.0.dev7 by M3 from the lab server, testers: me". Merged in #123 (`5459b03`) at 00:18:24 (GitHub's merge time). With the owner's 2026-12-09 answer, "Upgrade", it names the tag, the method (an upgrade of the running dev6 by M3 from the lab server) and the tester (the owner). The platform, release and access profile are those of the plan the row links |
| 2 | The release record on `main` | `docs/releases/v0.1.0.dev7.sha256sums`, merged in #122 at 00:18:11, before step 1 (00:18:31). Byte-identical to the release page's `SHA256SUMS` (`raw/step2/A5-cmp-record.txt`, 00:18:25) |
| 3 | The owner's go | After step 0's summary and residue list, the owner answered one question that asked to merge #122 and #123, accept the residue decisions as recommended, and give the go for step 1 and then the step 3 upgrade with the owner typing at the installer's prompts: "It is my browser session. Yes, I approve". "It is my browser session" identified the client on the lab server that was polling J-Wicket (the owner's tablet browser, through a proxy on the lab server). Given before 00:18:11, when #122 merged; the exact time is not in the saved files. The go for step 4: "Yes, run step 4 and set up step 5", after step 3 and before 00:37:19 |
| 4 | The owner types every password, the host name and `lab only` | The owner ran step 3's apply in the owner's own SSH session on the lab server and typed the host name and `lab only` (`raw/step3/C4-apply.txt`); no password was asked. The owner typed `ACCOUNT_RO`'s password at step 5's prompt. Nothing was piped to the installer |
| 5 | Step 0's snapshot, with every residue item decided | Taken 23:11 to 23:13 on 2026-12-10 (`raw/step0/`); the owner's decisions are in [Step 0](#step-0-pre-flight-snapshot) |
| 6 | The restricted operator exists before step 0 | `ACCOUNT_RO`, class `read-only`, created on 2026-12-07 (commits 26/25 of `raw/step0/01`) |
| 7 | No lab password in a plain-text file | The owner deleted the plain-text env file on the lab server and wrote "It's gone". Claude Code confirmed with `ls` only, not reading it, at 23:13:41 that it no longer exists |

## Results

| Step | Desk UTC | Result against the plan's **Pass** list | Raw files |
| --- | --- | --- | --- |
| 0. Pre-flight snapshot | 2026-12-10 23:11:24 to 23:13:05; recheck 23:18:06 | Met, with the reference absent and the owner's choice recorded (below) | `raw/step0/` |
| 1. Baseline | 2026-12-11 00:18:31 to 00:18:42 | Met | `raw/step1/` |
| 2. Artifacts and image | 2026-12-10 23:11:18 to 23:13:11; `cmp` 2026-12-11 00:18:25 | Met (see deviation 4 on its timing) | `raw/step2/` |
| 3. Upgrade by M3 | dry run 00:19:10; apply 00:22:15 to 00:23:55; reads 00:36:27 | Met | `raw/step3/` |
| 4. Restart recovery | 00:37:19 to 00:38:17 | Met, except that the status run's C8 checks the version only; the build is shown by the new start line (finding 2) | `raw/step4/` |
| 4b. Crash respawn (optional) | not run | not run | none |
| 5. Restricted operator over verified TLS | tool 00:46:40 to 00:47:04; reads 00:47:43 to 00:47:53 | Its own **Pass** list met; the run rule against commits by other means was broken just before it (deviation 1) | `raw/step5/` |
| 6. Uninstall and compare | dry run 01:47:02; apply 03:56:06 to 03:57:03; reads 03:58:00 to 03:58:20 | Met: the baseline is restored except the residue items step 0's review keeps (below) | `raw/step6/` |
| 6b. Residue clean-up | 04:01:00 to 04:01:15 | Met: one confirmed commit removed `ACCOUNT_TEMP` only | `raw/step6b/` |

A ping from the desk to the management address ran once a second from step 1 to the end of step 5:
1761 replies, `icmp_seq` 0 to 1760 with no gap, none lost (`raw/ping-summary.txt`). The desk process
was stopped after step 5. A second one ran from step 6's dry run to step 6's reads: 7829 replies,
`icmp_seq` 0 to 7828 with no gap (`raw/step6/ping-summary.txt`). The manager's outbound-SSH connection was `ESTABLISHED` at steps 0, 1 and 3
(`raw/step0/16`, `raw/step1/16`, `raw/step3/C5-device-after.txt`). Only the two license alarms were
active at steps 0, 1 and 3; after step 3's commits they were raised again at 18:58:25 device CST, as
after every earlier commit.

### Step 0: Pre-flight snapshot

- dev6 as process 16726 (`raw/step0/08`); all three application entries carry `53f46d2a7776…`
  (`raw/step0/03`); the newest start line names `version=0.1.0.dev6 payload=de3e45d37e359dd3`
  (`raw/step0/09`); `GET /api/session` from the desk, with the device's certificate as the only trust
  anchor and its fingerprint the QA sweep's, answered 200 with `"version":"0.1.0.dev6"` and
  `"build":"de3e45d37e359dd3"` (`raw/step0/21`, `raw/step0/20`).
- The receipt is in the QA sweep's state directory; the dev6 image (`sha256:a2b7a92c19eb…`, as in the
  dev6 record) ran `status`, which exited 0 with "C8 pass: 200, version 0.1.0.dev6, over HTTPS with the
  pinned certificate" (`raw/step0/30-lab-item2.txt`). It also printed "Commit history and the
  workstation receipt disagree about what this installer added.": known risk 5, because commits 2 to
  0 (the temporary account and `security log report`) are newer than dev6's.
- Veriexec `loaded active enforce`; chassis cluster not enabled; one routing engine;
  `system management-instance` set; J-Web's `web-management https` on `fxp0.0` recorded.
- No pending commit; the two license alarms only (`raw/step0/14`); the manager's connection
  `ESTABLISHED`.
- `ACCOUNT_RO` exists in the `read-only` class.
- **Reference: none survives.** `show system commit` holds entries 0 to 49, the oldest from 2026-12-06
  17:02:19 device CST; nothing from 2026-11-24 or earlier remains (`raw/step0/01`). The only older saved
  configuration is the rescue configuration of 2025-11-12, which was offered and not chosen. The owner
  accepted a review against J-Wicket's own lines only, as the plan allows. Extra read-only reads, not in
  the plan's list, give the history since 2026-12-06: `show system rollback compare` 49→0, 3→2 and 2→0
  (`raw/step0/22-*`), and the current `display set` lines that concern J-Wicket
  (`raw/step0/23-jwicket-lines-redacted.txt`).
- **Residue list and the owner's decisions** (`raw/step0/residue.md`; accepted as recommended):

  | Item | Lines | Decision |
  | --- | --- | --- |
  | R1 | `set system scripts language python3` | Keep |
  | R2 | the `system extensions extension-service application` container, to be empty after step 6 | Keep |
  | R3 | `ACCOUNT_TEMP`, the temporary Q-LOAD-03 account | Remove in step 6b |
  | R4a to R4g | the lab sign-in class `CLASS_RW` and six lab test accounts: `ACCOUNT_RO`, `ACCOUNT_ROOT`, `ACCOUNT_RW`, `ACCOUNT_RO2`, `ACCOUNT_ROOT2`, `ACCOUNT_RW2` | Keep (`ACCOUNT_RO` is step 5's operator) |
  | R5a, R5b | the account `jwicket` and its two keys; `system services netconf ssh` | Keep |
  | R6 | `set security log report`, not in the plan's expected list (commits 1/0, 2026-12-08, for J-Wicket's log-report testing) | Keep, as the owner set earlier |

  The lab filter on port 9443 that the plan lists is absent: the QA sweep removed it.

### Step 1: Baseline

Every read of step 0, item 1, again (`raw/step1/`). Compared with step 0, the only differences are
the growth of `audit.jsonl` and `jwicket.log` (the owner's browser kept polling), the uptime and load
lines, and other connections. The process (16726), digests, start lines, accounts, classes, alarms and
the manager's connection are the same. No commit since step 0, none pending. The **pre-upgrade commit**
is entry 0: 2026-12-08 11:22:33 device CST, by `jwicket` via CLI, "jwicket: confirm on-box security
log report".

### Step 2: Artifacts and image

- `gh` 2.97.0 (`raw/step2/A1-download.txt`). `gh release verify v0.1.0.dev7` passed, resolving the tag
  to `19f9587…`, and `verify-asset` passed for the four assets and `SHA256SUMS` (`raw/step2/A2-verify.txt`).
- `cmp` with the release record on `main`: identical (`raw/step2/A5-cmp-record.txt`).
- The desk has no `sha256sum` (exit 127 in `raw/step2/A3-git-sums-header.txt`); `shasum -a 256 -c`
  reported `OK` for all four files (`raw/step2/A4-sums-header.txt`).
- The bundle header: `jwicket version: 0.1.0.dev7`, `source ref: 19f958714d5004b5d77da0a274315b8d299fe474`
  (equal to `git rev-parse 'v0.1.0.dev7^{commit}'`), `payload sha256:
  89ae3d36fd0953d5147acae640adfd563a5497637d84d3524c34ee9a7b3b57b7` (`raw/step2/A4-sums-header.txt`).
  The plan's `sed -n 4,6p` prints the docstring's first line, a blank line and the version only: the
  header's three fields are lines 6 to 8 (finding 3).
- `make container-context TAG=v0.1.0.dev7`, from the checkout at the tag: "SHA256SUMS and every asset
  verified by immutable-release attestation"; `build/SHA256SUMS` equals the wheel's and
  `requirements-install.txt`'s lines of the release `SHA256SUMS` (`raw/step2/C1-context.txt`).
- On the lab server (Docker Engine 29.0.4): both build files `OK`, and `Dockerfile`, `entrypoint.py`
  and `.dockerignore` hash as in the checkout (`raw/step2/C2a-lab-checks.txt`). The build installed by
  hash and tagged `jwicket-install:0.1.0.dev7`, image ID
  `sha256:c6d396752d267826503e9b5c79278fbe9f4bacfdc75aecfa6ca47cb62b5c9562`, user `10001:10001`
  (`raw/step2/C2-build.txt`).

### Step 3: Upgrade dev6 to dev7 by M3

- **Dry run** (`raw/step3/C3-dry-run.txt`, exit 0): `Provenance P-A: skipped (gh is not installed (or
  --no-gh))`, then `Provenance P-C: passed (docs/releases/v0.1.0.dev7.sha256sums on main)`; `Bundle
  0.1.0.dev7, SHA-256 696093ae…aff2, payload 89ae3d36…57b7.`, step 2's values; host key
  `SHA256:xpfD0CMrAB/…`. The direction guard's line, as the plan predicted: "Commit history is not used
  to decide what this installer added: history entry 0 is newer than this installer's last change to a
  J-Wicket statement (entry 4) …". Refusals R-MODEL and R-MANAGED only, each overridden; no R-CLUSTER,
  R-MNHA or R-DUAL-RE. The plan: the diagnostics stage changes the probe's and self-test's checksum
  from `53f46d2a7776…` to `696093ae4298…`, the runtime stage `jwicket.py`'s, then "unless the commit
  restarted it" the restart; the files are the staging copy, the three copies replaced and
  `jwicket-prev.py` made and deleted; the settings file, the TLS pair and the directory kept. Nothing
  else.
- **Apply** (`raw/step3/C4-apply.txt`, exit 0): the owner typed `LAB_HOSTNAME` and `lab only`. "J-Wicket
  runs as process 16726 (read before any change)." Diagnostics stage committed (18:56:34 device CST),
  C2 ("ok, version 0.1.0.dev7"), C3, C10 and C11 passed, confirmed (18:56:39). Runtime stage committed
  (18:56:45); "the commit did not restart J-Wicket: restarting it"; the reply "Extension-service
  application 'jwicket.py' with pid: 16726 exited with return: -1", then "Extension-service application
  restarted successfully". C4: one new start line, `version=0.1.0.dev7 payload=89ae3d36fd0953d5`. C5,
  C6 passed. C7: process 42573 at both reads. C8: 200, version `0.1.0.dev7`, build
  `89ae3d36fd0953d5`, pinned certificate. C10, C11 passed; confirmed (18:57:35). The closing lines print
  the QA sweep's fingerprint: the TLS pair was kept. Receipt:
  `/state/ad029fffd5430090491044a42b17e2475b78f56d4b2d55bb97e456de3751f96d.json` (path only).
- **After** (`raw/step3/C5-device-after.txt`, `raw/step3/C6-api-session.txt`): the four installer commits
  are entries 0 to 3 and the pre-upgrade commit is now 4. `show configuration | compare rollback 4`
  shows exactly the three checksum changes the dry run planned. Process 42573; the three files are
  2,881,637 bytes, dated 18:56; `GET /api/session` 200 with `"version":"0.1.0.dev7"` and
  `"build":"89ae3d36fd0953d5"` over verified TLS. These reads were made before the commit of
  deviation 1.
- The owner wrote, after the apply: "It's loaded and running successfully".

### Step 4: Restart recovery

`raw/step4/restart.txt`, typed at the CLI as `jwicket` by key:
- Before: process 42573; three start lines, the newest dev7's.
- `request extension-service restart-daemonize-app jwicket.py`: "Extension-service application
  'jwicket.py' with pid: 42573 exited with return: -1", then "Extension-service application restarted
  successfully".
- After: process 51104 at 00:37:35 and at 00:38:06, 30 s apart. Exactly one new start line, 01:11:02
  device UTC, `version=0.1.0.dev7 payload=89ae3d36fd0953d5`. `/var/db/jwicket` holds no
  `startup-refused.txt`.
- Then `jwicket-install:0.1.0.dev7 status` on the lab server (`raw/step4/status.txt`, exit 0): the three
  files carry dev7's digest, "Commit history and the workstation receipt agree about what this
  installer added.", process 51104, and "C8 pass: 200, version 0.1.0.dev7, over HTTPS with the pinned
  certificate". The log lines it shows include "session for ADMIN_C ended: shutdown": the owner's
  browser session ended with the restart, as a restart ends every session.

### Step 5: A restricted operator over verified TLS

`tools/lab/signin_matrix.py` at the tag commit (`19f9587`, SHA-256
`9f7e3336b3dd643a92e765f1585314ffcfe8af4c5cb6795ffbf5cb36992027df`) was copied to the lab server as a
single file, not a checkout. The owner ran it for the `ro` role as `ACCOUNT_RO` with the pin from step 3
(the command line itself is not in the saved files), typed the password, and wrote "Done". `raw/step5/matrix.txt`:

- Sign-in: `POST /api/login` 200, then `/api/session` `authenticated: true`.
- Allowed read: `/api/inventory?scope=root` 200 with the `device` panel `ok` (also `ha` `ok`; `clock`,
  `config` and `management` `denied`).
- Denied read: the `config` panel `denied`. `/api/logs/sources` and the `messages` log were also
  `denied`; health and the session summary and list were `ok`.
- Sign-out: `POST /api/logout` 200, then `/api/session` `authenticated: false`, then the old cookie's
  read answered 401, reason `signed-out`.

Afterwards, as `jwicket` (`raw/step5/device.txt`, `raw/step5/ic-window.txt`):
- `UI_LOGIN_EVENT` for `ACCOUNT_RO`, class `j-read-only`, client mode `netconf`, from `127.0.0.1` to
  port 830; each read as `UI_NETCONF_CMD: User 'ACCOUNT_RO' used NETCONF client to run command …`;
  `UI_CMDLINE_DENIED` for `security`, `applications`, `system`, `services`, `chassis`,
  `logical-systems` and `tenants`; `close-session`, then `UI_LOGOUT_EVENT` at 19:20:45 device CST.
  `jwicket` ran no command between the sign-in (19:20:23) and the sign-out; its own reads start at
  19:21:21. The manager's account `ADMIN_B` made its usual reads and configuration backup in the same
  window; it made no commit.
- J-Wicket's audit trail has `login`, `read_inventory` (with `config` `denied`), `read_health`, two
  `read_sessions` and `logout` for `ACCOUNT_RO`.
- `show system users` afterwards lists no session of `ACCOUNT_RO`.
- `signin-matrix.jsonl` holds statuses only: no password, cookie or token.

The account still signed in with the class `j-read-only` after the commit of deviation 1. Whether
that commit changed anything else is not known from these files.

### Step 6: Uninstall by M3 and compare

Before the dry run the history was unchanged since step 5: entry 0 the owner's commit (19:20:06
device CST), 1 to 4 the upgrade, 5 the pre-upgrade commit.

- **Dry run** (`raw/step6/A1-uninstall-dry-run.txt`, exit 0), by Claude Code on the lab server with its
  own one-key agent, stopped afterwards. The direction guard's line: "Commit history is not used to
  decide what this installer added: history entry 0 is newer than this installer's last change to a
  J-Wicket statement …". Refusals R-MODEL and R-MANAGED only, each overridden. One stage, `commit
  confirmed 5`: delete the three `jwicket*.py` application entries, then the eight files in
  `/var/db/jwicket` and the three in `/var/db/scripts/jet`. Two `Stays:` lines, both expected by the
  plan: `language python3` (S1), "sources disagree" (the owner's commit is newer than the upgrade's),
  and `netconf ssh` (S8), "present before install".
- **Apply** (`raw/step6/A2-uninstall-apply.txt`, exit 0), run by the owner in the owner's own session
  with a new one-key agent, told to stop the step 3 agent (process 1915816) first and the new one after;
  no `ssh-agent` ran on the lab server afterwards (deviation 3 is closed). The owner typed `LAB_HOSTNAME` and `lab only`. The logs and the receipt were fetched to an
  evidence directory under `/state` first. The stage was committed (22:30:30 device CST); Junos's own
  `show | compare` showed only the three application entries, with dev7's checksum. C12, C10 and C11
  passed; the stage was confirmed (22:30:32). C13: no J-Wicket process at two reads 10 s apart
  ("invalid script name: jwicket.py" both times). The files were deleted. The uninstaller prints that
  it leaves `/var/db/jwicket` itself, and names what it does not remove: hand-made lab accounts and
  classes, the SSH forwarding statement if one was added, and the rollback history.
- **After** (`raw/step6/01` to `25`), as `jwicket` by key:
  - the uninstall's two commits are entries 0 and 1; the pre-upgrade commit is rollback 7, as
    deviation 1 predicted;
  - `show configuration | compare rollback 7` (`20`, and `show system rollback compare 7 0` in `23`)
    shows the removal of dev6's three application entries (the pre-upgrade state), and the owner's
    change of `ACCOUNT_RO`'s password hash (deviation 1). Nothing else;
  - `/var/db/scripts/jet` holds no J-Wicket file (`06`); `/var/db/jwicket` holds no file (`07`);
  - `show extension-service status jwicket.py` answers "invalid script name" (`08`) and `show
    extension-service status all` lists nothing (`22`);
  - 9443 refuses connections from the desk (`24`, curl exit 7) and from the lab server (`25`);
  - veriexec is `loaded active enforce` (`10`); the manager's outbound-SSH connection is `ESTABLISHED`
    (`16`); only the two license alarms, raised again after the commits (`14`).
- **Compared with the baseline** (`raw/step6/A3-diff-step0-current.txt`): the diff of step 0's saved
  configuration with the configuration after step 6 shows the `Last commit` line, `ACCOUNT_RO`'s
  password hash, and the `application` container, which held dev6's three entries at step 0 and is now
  empty (`application;`). By the plan's definition, the removal **restores the baseline except the
  items of step 0's residue list that remain**:
  - `set system scripts language python3` (R1): its `Stays:` line, "sources disagree";
  - the empty `system extensions extension-service application` container (R2): known risk 2;
  - `ACCOUNT_TEMP` (R3): the uninstaller's not-removed list (removed in step 6b);
  - the lab class and accounts (R4), `jwicket` with its keys and `netconf ssh` (R5), and `security log
    report` (R6): the not-removed list, the `netconf ssh` `Stays:` line, and the owner's decision.
  `ACCOUNT_RO`'s password hash differs because of deviation 1; the account itself is residue item R4.

### Step 6b: Remove the earlier residue

By the owner's decisions at step 0, only `ACCOUNT_TEMP` (R3) is removed: R1 and R2 are kept, and
`CLASS_RW` stays because `ACCOUNT_RW` and `ACCOUNT_RW2` still name it. So the commit has one line.

- **Preview** (`raw/step6b/01-preview.txt`): no commit pending (entry 0 the uninstall's confirm);
  `delete system login user ACCOUNT_TEMP`, then `show | compare` showed only that account's four lines;
  discarded with `rollback 0`.
- **Commit** (`raw/step6b/02-commit.txt`), in one `configure exclusive` session as `jwicket` by key:
  the same `show | compare`, then `commit confirmed 5 comment "Alpha Exit step 6b: remove earlier
  residue"` (22:34:51 device CST). The checks: `language python3` and the empty `application`
  container present, `CLASS_RW` present, `ACCOUNT_TEMP` absent.
- **Confirm** (`raw/step6b/03-confirm.txt`): an empty `show | compare`, then `commit comment "Alpha Exit
  step 6b: remove earlier residue confirmed"` (22:34:58). `show configuration | compare rollback 2`
  shows only the account's removal.
- **Compared with the baseline** (`raw/step6b/04-diff-step0-current.txt`): as after step 6, plus the
  account's removal. The differences kept are those of step 0's review, each with its reason above;
  `ACCOUNT_TEMP` is no longer one of them.

## Deviations from the plan

1. **A commit by other means between steps 4 and 5** (above). The plan's rule "No commit by other
   means from step 1 until step 6 ends" was broken, and its stop rule was not applied. Consequences for
   step 6: the pre-upgrade commit is now rollback 5, not 4, and after step 6's two commits it would be
   7, not 6; and a commit by other means newer than the upgrade's again makes the history credit
   nothing (known risk 5, which already applied because of commits 0 to 2 at step 0). It changed only
   `ACCOUNT_RO`'s password, which the owner set for step 5 after deleting the plain-text file that held
   the old one (`raw/step5/owner-commit-compare.txt`; the owner's words above).
2. **No terminal on two container runs.** Step 0's `status` (`raw/step0/item2.sh`) and step 3's dry
   run were run by Claude Code over SSH without `-it`, because the SSH channel had no terminal. Neither
   prompts. The apply, which prompts, ran with `-it` in the owner's own session.
3. **An agent left running.** The owner's one-key agent from step 3 (process 1915816, started with a
   2-hour lifetime) was not stopped right after the apply, as the rules ask; it was still running at
   the end of step 5 (`raw/step5/matrix.txt`, last line). Claude Code's own agents for step 0's
   `status` and step 4's `status` were stopped right after each (`raw/step0/30-lab-item2.txt`, "agent
   stopped"; `raw/step4/status.txt`, last line). The dry run's file does not show its agent being
   stopped.
4. **Step 2 ran early.** Its desk and lab-server parts ran at 23:11 to 23:13 on 2026-12-10, beside step
   0 and before the go, when the release record was not yet on `main` (`raw/step2/A3-git-sums-header.txt`:
   "record not yet on main"). They are off the device. The `cmp` with the record was made at 00:18:25,
   after #122 merged and before step 1. Step 3 used those files and that image.
5. **The plan's `sed -n 4,6p`** shows the docstring's first line, a blank line and the version, but
   not the source ref and payload on lines 7 and 8; `sed -n 4,8p` was run beside it
   (`raw/step2/A4-sums-header.txt`; finding 3).
6. **`shasum -a 256`** was used for `sha256sum` on the desk, which has no `sha256sum`.
7. **A secret held briefly.** Step 1's saved `system services` read held the outbound-SSH client's
   secret until it was redacted, right after the read. Step 0's copy was redacted the same way. Neither
   copy was filed unredacted.
8. **Extra read-only reads**, not in the plan: at step 0, the rollback compares and the `display set`
   extract above; at step 3, besides the compare, the process, start lines, files, alarms, the
   manager's connection and `/api/session` after the apply.
9. **A wrong host name instruction.** Claude Code first told the owner to type the management address
   at the host-name prompt. The owner asked, and typed the configured host name, `LAB_HOSTNAME`.
10. **The sign-in tool as a single file.** The plan runs `tools/lab/signin_matrix.py` "from a checkout
    at a recorded commit". Claude Code copied that one file, at the tag commit `19f9587`, to the lab
    server instead; its size there, 16,649 bytes (`raw/step5/matrix.txt`), is the size of the file at
    that commit.

11. **Step 6's rollback number** was 7, not the plan's 6, because of deviation 1, as predicted.
12. **Two read commands mistyped.** At step 6, `show extension-service status | no-more` and `show
    system rollback | no-more` were refused by the CLI as written; they were run again as `show
    extension-service status all` and `show system rollback compare 7 0` (`raw/step6/22`, `23`).
13. **Step 6b as separate SSH sessions.** The plan's CLI sequence ran in three sessions as `jwicket`
    by key: a preview discarded with `rollback 0`, then the commit with its checks, then the confirm.
    `configure exclusive` was used in each; the commit was pending between the second and third
    sessions, 9 s apart.

## Findings

1. **The upgrade restart works again on this device.** As in the dev6 upgrade, the checksum commit left
   the old process running; the installer read the process id before any change, sent one restart, and
   C4 found exactly one new start line. The TLS pair, settings file and directory were kept.
2. **`status`'s C8 does not compare the build.** It checks 200 and the version, not `build`
   (`tools/jwicket_install/health.py`, `api_session` with no expected build), while the plan's step 4
   **Pass** asks for "the same `version` and `build` as in step 3". Step 4's build is shown by the
   new start line's `payload=89ae3d36fd0953d5` instead.
3. **The plan's header line numbers.** Step 2's `sed -n 4,6p jwicket.py` should be `sed -n 6,8p` for
   the bundle header's version, source ref and payload. Fixed in the plan once steps 6 and 6b had run.
4. **No reference before J-Wicket survives** in the commit history (50 entries) on this device. Step 6
   can compare only with the pre-upgrade commit and J-Wicket's own lines.
5. **The removal restores the pre-upgrade state on this device.** The uninstall removed every J-Wicket
   statement and file it owned; with the reference absent (finding 4), the compare with the
   pre-upgrade commit and with step 0's saved configuration is the evidence.

## After step 6b

Left for the owner, none of it done or implied here:
- check each step against the plan's **Pass** list and mark it owner-verified;
- the Alpha Exit decision for `v0.1.0.dev7` on this setup;
- the step 6 and 6b rows of the [Alpha Exit record](../../releases/v0.1.0.dev7.alpha-exit.md), which
  an open pull request on that file also changes, and step 7's release notes.

On the device: `/var/db/jwicket` stays, empty; root removes it with `rmdir /var/db/jwicket` if wanted.

## Not covered

Everything in the plan's [Not covered](../../test-plans/srx4100-alpha-exit.md#not-covered) list, and
here also: step 4b (crash respawn, optional), which did not run; and step 7's release notes.

## Files

`raw/` holds the redacted files. Each file's first line names the tag, the commit and the payload's
first 16 hex.
- `raw/step0/`: the device reads (`01` to `18`, `20` to `23`), the reviewer's recheck (`24`), the lab
  server's receipt listing, image inspect and dev6 `status` (`30`), the two scripts and the residue
  list.
- `raw/step1/`: the same device reads at step 1.
- `raw/step2/`: download, attestation, record `cmp`, digests and header (`A1` to `A5`), the container
  context (`C1`), the lab-server checks (`C2a`) and the build (`C2`), with the three scripts.
- `raw/step3/`: dry run, apply (carriage returns stripped), the reads after, and `/api/session`.
- `raw/step4/`: the restart and the `status` run.
- `raw/step5/`: `signin-matrix.jsonl` with the run directory's listing, the device reads afterwards,
  and the full interactive-commands window.
- `raw/step6/`: the uninstall dry run and apply (`A1`, `A2`), the diff with step 0's saved
  configuration (`A3`), step 0's device reads again (`01` to `19`), the compare with rollback 7, the
  extension-service and rollback reads and the two 9443 checks (`20`, `22` to `25`), and a ping
  summary.
- `raw/step6b/`: the preview, the commit, the confirm and the diff with step 0's saved configuration.
- `raw/ping-summary.txt`: a summary of the desk's ping (the 1761 reply lines are not filed).

Not filed: the receipt and journal (their paths and SHA-256 only), the logs and receipt step 6
fetched to `/state`, the full configuration and the
reference-less extracts kept on the desk, `tls.crt` itself (its fingerprint is in
`raw/step0/20-tls-crt-fingerprint.txt`), keys, passwords, cookies and tokens. Withheld from filed
reads: in `system services`, four lab lines J-Wicket does not use; in `show system connections`,
every line but the manager's outbound-SSH connection. Redactions: `LAB_HOSTNAME`, `LAB_MGMT_IP`,
`LAB_MGMT_NET`, `LAB_SERVER_IP`, `LAB_SERVER`, `DESK_IP`, `DEVICE_MANAGER_SRC_IP`, `MANAGER_IP`,
`PUBLIC_IP`, `DEVICE_ID`, `SERIAL` (every serial number), `ADMIN_A`, `ADMIN_B`, `ADMIN_C`,
`ACCOUNT_RO`, `ACCOUNT_RW`, `ACCOUNT_ROOT`, `ACCOUNT_RO2`, `ACCOUNT_RW2`, `ACCOUNT_ROOT2`,
`ACCOUNT_TEMP`, `CLASS_RW`, `SCRATCH` and `~`; password hashes, public keys, the outbound-SSH secret,
the agent key's fingerprint and the hashed known-hosts entry are `<redacted>`. The manager's host
name is kept, as in the earlier SRX4100 records.
