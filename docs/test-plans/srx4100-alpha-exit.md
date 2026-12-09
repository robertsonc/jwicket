# SRX4100 Alpha Exit run: a fresh M1 install of one candidate, restart, restricted sign-in and removal

**Status: written 2026-12-09; not approved and not run.** This is the written plan that
[ADR 0017](../adr/0017-sole-maintainer-interim.md) decision 3 requires before a hardware run, for the
[Alpha Exit](../governance.md#alpha-exit) of one candidate on the lab SRX4100. Nothing in it runs until
the [preconditions](#preconditions) hold. Results are owner-verified
([governance 2.6](../governance.md#26-interim-sole-maintainer)), never certified. Alpha Exit is a
separate release decision: this run passes no gate, marks no [matrix](../governance.md#5-qualification-matrix)
cell and promotes no published pre-release. Its record is written from the
[Alpha Exit record template](../releases/alpha-exit-template.md).

## What and why

- **Device:** the owner's lab SRX4100, Junos `25.2R1-S1.4`, standalone, with `system
  management-instance` (fxp0 in `mgmt_junos`), managed by a cloud manager over outbound SSH. It carries
  lab traffic only. Its clock runs about 33.5 minutes fast
  ([dev6 upgrade record](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/README.md)), so every time in the
  record names its clock.
- **Isolation:** J-Wicket listens only on the management address, with TLS (governance D27). The data
  plane did not reach port 9443 in the
  [Q-INST-06 runs](../evidence/2026-12-07-srx4100-installer-q-inst-06/README.md). No listener in a
  revenue zone and no public listener.
- **Starting state** (the last record, 2026-12-07): `v0.1.0.dev6`, installed fresh as dev5 by M3 from
  the lab server in the [QA sweep](../evidence/2026-12-07-srx4100-qa-sweep-m3/README.md), then upgraded
  to dev6 by M3 ([dev6 upgrade](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/README.md)). That
  install's receipt is in the QA sweep's M3 state directory on the lab server, the directory that
  [`raw/run-dev6.sh`](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/raw/run-dev6.sh) mounts as
  `/state`. No workstation on the desk holds a receipt for it.
- **Candidate:** one published `v<major>.<minor>.<patch>.dev<N>` pre-release tag, named in the owner's
  decision row and written `<tag>` below; `<version>` is the tag without its `v`. On 2026-12-09 `main`
  holds no release record for a tag later than `v0.1.0.dev6` ([release records](../releases/README.md)),
  so no candidate can be named yet.
- **Purpose:** the evidence each Alpha Exit bullet asks for, on exactly this setup: the candidate's
  files verified before install, a fresh install by the documented M1 procedure, recovery after a
  daemon restart, a restricted operator's sign-in, allowed read, denied read and sign-out over verified
  TLS, and a removal that restores the baseline. The [table at the end](#alpha-exit-bullets-and-the-steps-that-meet-them)
  maps each bullet to its steps.
- **Exact intended change:** step 0 removes dev6, J-Wicket's leftover statements and the lab accounts
  that the owner's review removes. Step 3 adds the candidate's install statements and files and nothing
  else (the plan its dry run prints). Step 4 restarts the daemon and changes no configuration. Step 6
  removes the install. Steps 1, 2, 5 and 7 change nothing on the device.
- **Restore path:** every configuration change is a `commit confirmed 5`, confirmed only after its
  checks; each step's **Rollback** line says what undoes it. The serial console is Avocent port 1 and
  needs a session the owner has signed in.
- **Cleanup window:** the day of the run. The device ends at the step 1 baseline. Reinstalling the
  candidate afterwards for the named testers is a new step 3 with a new go, outside this run.

## Preconditions

All of these hold before step 0, and the record quotes each one.

1. **The owner's dated decision row** in [governance section 2.5](../governance.md#25-decisions-pending),
   in the owner's words, naming:
   - the candidate tag;
   - the platform and Junos release: SRX4100, `25.2R1-S1.4`;
   - the access and authentication profile ([below](#access-and-authentication-profile));
   - the install method: M1 from the candidate's released wheel, as a **fresh install** after step 0,
     not an upgrade from dev6;
   - the testers: the owner, and anyone else the owner names;
   - the choice that [known risk 1](#known-risks) asks for.
2. **The candidate's release record**, `docs/releases/<tag>.sha256sums`, is on `main` (provenance
   source P-C).
3. **The owner's explicit go** in chat, naming this plan and the candidate. Each device write or
   device-state change also waits for the owner's go for that step. Each go is quoted in the record
   with its time.
4. **The owner types every password, the host name and `lab only`.** Nobody else types them, and no
   answer is piped (`--gate-from-stdin` is not used). In earlier runs Claude Code typed the gate on the
   owner's instruction; whether that counts as the operator's confirmation is still in the
   [review queue](../governance.md#26-interim-sole-maintainer), and this run does not depend on the answer.
5. **A read-only pre-flight snapshot** of the device, taken on the day of the go and attached to it: the
   step 1 reads, with dev6 still running and no pending commit, and the dry run of step 0a, which writes
   nothing to the device.
6. **The restricted operator for step 5 exists** before the pre-flight snapshot, so that it is part of
   the baseline and no commit falls between steps 0 and 1: a local account in the built-in `read-only`
   class, with a password, such as the `ro` account of the
   [sign-in matrix](../evidence/2026-12-07-srx4100-signin-matrix/README.md). A new account is the owner's
   own commit before the pre-flight snapshot, outside this plan.

### Access and authentication profile

| Item | Value |
| --- | --- |
| Access | `--access tls`: HTTPS on the management address, port 9443, in `mgmt_junos` |
| Certificate | Self-signed, made by the installer for this install, trusted only by the SHA-256 fingerprint the install prints |
| Sign-in backend | `netconf`: each operator signs in with their own Junos account, and its login class governs every read |
| Restricted operator | One local account in the built-in `read-only` class, with a password |
| Installer and daemon account | `jwicket`, super-user class, SSH key only. The daemon runs as this account ([R-17](../governance.md#9-risk-register)) |
| Overrides | `--lab-hardware` and `--ack-managed` only, as in the earlier owner-verified M1 runs ([Q-INST-06 plan](srx4100-installer-q-inst-06.md)) |
| Typed at the gate | The host name, then `lab only`, by the owner |

## Rules for every step

- **Kinds.** A step is read-only, a device write or device-state change, or off the device. A device
  write or device-state change starts only on the owner's go for that step, and names who types
  passwords, its commit comment and its rollback.
- **Throughout steps 0 to 6:** a ping from the desk to the management address once a second. Veriexec
  stays enforcing. No J-Wicket configuration write, no listener but the management address, and no
  override but the two above.
- **Reads** are made as `jwicket` with its SSH key, so no password is typed for them. Secrets, keys and
  password hashes in any configuration read are replaced by `<redacted>` before the read is filed.
- **The lab server also runs containerlab labs.** This plan does not touch them: no `containerlab`
  command, and no `docker` command but `docker image inspect` of the installer image and that image's
  own `docker run --rm`.
- **Stop at once**, let Junos roll back any unconfirmed commit, record the result and ask the owner
  before anything else, when a step's **Stop** list is met or any of these happens:
  - an alarm beyond the two license alarms (each commit clears and re-raises them);
  - the manager's outbound-SSH connection drops and does not return within 2 minutes;
  - the ping loses more than 5 in a row;
  - a refusal other than R-MODEL and R-MANAGED, or either of those without its override above;
  - any change outside the step's intended change.

## Steps

### Step 0: Return the device to its state before J-Wicket

A separate run, before the Alpha Exit run, with its own go.

- **Kind:** device write (the uninstall's confirmed stage, then one reviewed CLI commit), on the owner's
  go for step 0.
- **Passwords:** none expected. The container uses an agent holding only the QA sweep's key, and the
  CLI commit uses `jwicket`'s key; any password or key passphrase is typed by the owner. The owner types
  the host name and `lab only` at the uninstaller's prompts.
- **Commit comments:** 0a, the installer's own, `jwicket uninstall lab-install` then `jwicket uninstall
  confirmed`. 0b, `Alpha Exit step 0: remove J-Wicket residue`, then `Alpha Exit step 0: remove
  J-Wicket residue confirmed`.
- **Rollback:** each commit is `commit confirmed 5`, so Junos rolls back any commit left unconfirmed.
  0a's commit stops dev6 before its confirm, as in
  [step 6](#step-6-uninstall-and-compare-with-the-baseline): left unconfirmed, the stanzas come back,
  but whether dev6 runs again is **unverified**. After 0b is confirmed, `rollback 2` (the configuration
  before 0b's two commits) and a new `commit confirmed 5` restore the lines it deleted; when the review
  keeps every difference, 0b commits nothing and this does not apply. After 0a is confirmed,
  J-Wicket's files are gone, and the way back to dev6 is a new install, which this plan does not make.

**0a. Uninstall dev6 by M3, with the receipt that installed it.** On the lab server: check the image
with `docker image inspect jwicket-install:0.1.0.dev6` (`sha256:a2b7a92c19eb…` in the dev6 record),
start an agent that holds only the QA sweep's key for 2 hours, without `-c` (no display there;
[container guide](../../deploy/container/README.md#a-dedicated-ssh-agent-with-confirmation)), and run the
dev6 record's `docker run` with the QA sweep's state directory and the known-hosts file that holds only
the device's key:

```sh
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "<QA sweep state directory>:/state" \
  -v "<known-hosts file with only the device's key>:/home/app/.ssh/known_hosts:ro" \
  -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  jwicket-install:0.1.0.dev6 uninstall --host <mgmt> --user jwicket --lab-hardware --ack-managed
```

Then the same with `--apply` after `uninstall`, and `ssh-agent -k` right after.

If M3 cannot be used (the image or the state directory is gone, the receipt is not in it, or the lab
server cannot reach the device), record why and ask the owner. The fallback is M1 from the desk with
the released dev6 wheel. It has no receipt for this install, so it keeps the shared statements
("sources disagree"; **inferred** from `plan._owned_shared`), and 0b removes them.

**Pass (0a):**
- The dry run's only refusals are R-MODEL and R-MANAGED, each overridden, as in the
  [QA sweep's uninstall dry run](../evidence/2026-12-07-srx4100-qa-sweep-m3/raw/A2-uninstall-dry-run.txt).
- The dry run plans one stage: delete the three `jwicket*.py` application entries, then J-Wicket's
  files in `/var/db/jwicket` and `/var/db/scripts/jet`. Each `Stays:` line is recorded with its reason.
- `--apply` exits 0: the logs are fetched to the evidence directory under `/state`, the stage is
  committed, C12, C10 and C11 pass, the stage is confirmed, C13 finds no J-Wicket process, and the files
  are deleted.

**Stop (0a):**
- the dry run shows a refusal other than R-MODEL and R-MANAGED (each overridden), or a deletion
  outside J-Wicket's entries and files;
- a non-zero exit, or a failed check.

**0b. Remove the residue in one reviewed commit.**
1. Find the reference: the newest entry of `show system commit` made before the first J-Wicket change
   on this device, on 2026-11-24 ([first run](../evidence/2026-11-24-srx4100-lab/README.md)), and read
   `show configuration | compare rollback <m> | no-more` against it. The history is finite, so that
   entry may have rotated out ([Spec 006, 7.9](../specs/006-installation.md#79-uninstall-inverse-and-ownership),
   **inferred**). Then record that, and the owner names another reference (a configuration saved before
   2026-11-24, if one exists) or accepts a review against J-Wicket's own lines only: `system scripts
   language python3`, the empty `system extensions extension-service application`, any lab filter on
   port 9443, and the lab sign-in accounts and class made for J-Wicket's tests.
2. The owner reviews every difference. Each one goes in 0b or stays, with a reason. Only these stay
   without that review, because steps 3 and 5 use them: the account `jwicket` and its keys, the empty
   `/var/db/jwicket` (root made it; [install guide](../install.md#the-state-directory-once-as-root)),
   `system services netconf ssh`, which M1 needs to reach the device, and the one restricted operator
   that step 5 signs in with.
3. Every other lab sign-in account, and its class, is a difference like the rest. After the
   [QA sweep](../evidence/2026-12-07-srx4100-qa-sweep-m3/README.md) (A4) the lab sign-in accounts were
   `ACCOUNT_RO`, `ACCOUNT_ROOT`, `ACCOUNT_RW`, `ACCOUNT_RW2`, `ACCOUNT_RO2` (read-only) and
   `ACCOUNT_ROOT2` (super-user), with the class `CLASS_RW`, and the `root` account of the
   [sign-in matrix](../evidence/2026-12-07-srx4100-signin-matrix/README.md) is a super-user account with
   a password. The owner removes each account but step 5's operator in 0b, or
   keeps it with its own reason, and each one kept goes in the record's `Baseline differences kept`
   row. The sign-in matrix's three passwords are still in a plain-text env file on the lab server
   ([sign-in matrix, clean-up](../evidence/2026-12-07-srx4100-signin-matrix/README.md#clean-up)): the
   owner deletes the file or rotates those passwords, before the run or with this step.
4. In one CLI session as `jwicket`, with only the deletions the review kept (the example has the two
   J-Wicket lines, then one line for each account or class the review removes):

   ```
   configure exclusive
   run show system commit | no-more
   (stop if a commit is pending)
   delete system scripts language python3
   delete system extensions extension-service application
   delete system login user <account>
   delete system login class <class>
   show | compare | no-more
   commit confirmed 5 comment "Alpha Exit step 0: remove J-Wicket residue"
   ```

   A class is deleted only when no account that stays names it. Check with `run show configuration
   system scripts | display set | no-more`, `run show configuration system extensions | display set |
   no-more` and `run show configuration system login | display set | match class | no-more`, then
   `commit comment "Alpha Exit step 0: remove J-Wicket residue confirmed"` and `exit`. The first
   `delete` ran on this device in the QA sweep; the others have not run here.

   When the review keeps every difference, there is nothing to delete: 0b makes no commit, the record
   says so, and only the last **Pass** item below applies.

**Pass (0b):**
- `show | compare` before the commit shows only the reviewed deletions.
- The commit is confirmed after the check.
- The compare with the reference then shows only the differences recorded as staying.

**Stop (0b):**
- a commit is pending at the start;
- `show | compare` shows anything else;
- the check after the commit differs from the review.

After step 0 the device has no J-Wicket application entry, process or file, nothing answers on 9443,
and `/var/db/jwicket` is empty.

### Step 1: Baseline snapshot

- **Kind:** read-only, as `jwicket`.

Reads:
- `show system commit | no-more`. Its newest entry at step 1, whatever made it, is the **pre-install
  commit** for steps 3 and 6: normally step 0b's confirm, or step 0a's when 0b made no commit. The
  record names its time, user and comment. The rollback numbers in steps 3 and 6 count from it, and
  assume nothing else is committed from step 1 until step 6 ends; any other commit in that window moves
  them, and the record says so.
- In `display set` form: `show configuration system scripts`, `show configuration system extensions`,
  `show configuration system services`, and `show configuration system login | display set | match
  class` for the login classes in use and which account has which.
- `file list detail /var/db/scripts/jet/` and `file list detail /var/db/jwicket/`.
- `show extension-service status`.
- The veriexec state: `sysctl security.mac.veriexec.state` in `start shell`, the command the installers
  and deploy-lab.md use.
- Port 9443: an HTTPS request from the desk to `<mgmt>:9443`.
- `show version`, `show chassis cluster status`, `show chassis hardware`, `show system alarms`, `show
  system users`, and the manager's outbound-SSH connection (`show system connections`).

**Pass:**
- veriexec is `loaded active enforce`;
- no `jwicket*` entry in the configuration or in `show extension-service status`, no J-Wicket file in
  `/var/db/scripts/jet`, and `/var/db/jwicket` is empty;
- nothing answers on 9443;
- chassis cluster is not enabled, and there is one routing engine;
- no pending commit, only the two license alarms, and the manager's connection is `ESTABLISHED`;
- the restricted operator exists, in the `read-only` class.

**Stop:** any of these differs.

### Step 2: Check the artifacts before install

- **Kind:** off the device: on the desk, in a new, empty directory. The `git` lines name a separate
  checkout of the repository with `-C`, because the empty directory is not one.

```sh
gh --version
gh release download <tag> --repo <owner>/<repo> --dir . --pattern jwicket.py --pattern jwicket-install-op.py \
  --pattern 'jwicket_install-*.whl' --pattern requirements-install.txt --pattern SHA256SUMS
gh release verify <tag> --repo <owner>/<repo>
gh release verify-asset <tag> <file> --repo <owner>/<repo>
git -C <checkout> fetch origin main
git -C <checkout> show origin/main:docs/releases/<tag>.sha256sums | cmp - SHA256SUMS
sha256sum -c SHA256SUMS
sed -n 4,6p jwicket.py
```

`verify-asset` runs once for each of the five files. Then the M1 one-time set-up from these checked
files ([install guide, M1](../install.md#m1-workstation-installer-jwicket-install)) in a new virtual
environment, and:

```sh
jwicket-install fetch --release <tag> --out ./jwicket-<tag>
jwicket-install fetch --no-gh --release <tag> --out ./jwicket-<tag>-no-gh
```

The installer tries its sources in order and stops at the first that passes
([install guide](../install.md#get-a-pre-release-and-check-where-it-came-from)), so with `gh` it never
reaches P-C. The second `fetch` leaves `gh` out, so that the installer's own P-C line is recorded too.

**Pass:**
- `gh` is 2.93.0 or later ([install guide](../install.md#get-a-pre-release-and-check-where-it-came-from)).
- `gh release verify` passes, and `verify-asset` passes for the four assets and `SHA256SUMS`.
- `cmp` prints nothing: the release page's `SHA256SUMS` is byte-identical to the record on `main`.
- `sha256sum -c` reports `OK` for each of the four files.
- The bundle header names `jwicket version: <version>`, a `source ref:` that is the tag's commit, and a
  `payload sha256:`. All three go in the record.
- The first `fetch` prints one provenance line, `Provenance P-A: passed (gh release verify-asset <tag>)`.
- The second prints `Provenance P-A: skipped (gh is not installed (or --no-gh))`, then `Provenance P-C:
  passed (docs/releases/<tag>.sha256sums on main)`.
- Both print the same `Bundle <version>, SHA-256 <the jwicket.py line of SHA256SUMS>, payload <the
  header's payload sha256>.`

**Stop:** a verification fails, a `git` line fails, `cmp` prints a difference, a digest differs, the
header's version or commit is not the tag's, `gh` is older than 2.93.0, either `fetch` prints other
provenance lines than these, or the two `Bundle` lines differ. Nothing is installed from these files.

### Step 3: Install the candidate by M1

- **Kind:** device write (two confirmed stages), on the owner's go for step 3.
- **Passwords:** none expected: `jwicket`'s key, given with `--identity-file`. A password
  (`--password-prompt`) or key passphrase is typed by the owner. The owner types the host name and `lab
  only`.
- **Commit comments:** the installer's own: `jwicket <version> sha256:<first 12 hex of jwicket.py's
  SHA-256> diagnostics lab-install` and `... runtime lab-install`, each followed by its `... confirmed`.
- **Rollback:** each stage is a `commit confirmed 5`, confirmed only after its checks. A stage whose
  check fails is not confirmed: Junos rolls it back, and the revert stage removes what this run's
  confirmed stages added (exit 5). A completed install is removed by step 6.

First compare the device's SSH host key with the one the earlier records name (`SHA256:xpfD0CMrAB/…`).
Then, from the virtual environment of step 2, the dry run and the apply:

```sh
jwicket-install install --release <tag> --host <mgmt> --user jwicket --identity-file <key> --access tls --listen-address <mgmt> --lab-hardware --ack-managed
jwicket-install install --apply --release <tag> --host <mgmt> --user jwicket --identity-file <key> --access tls --listen-address <mgmt> --lab-hardware --ack-managed
```

Record each stage's checks with their results: C2, C3, C10 and C11 for diagnostics; C4 to C8, C10 and
C11 for runtime ([Spec 006, 7.6](../specs/006-installation.md#76-stages-and-checks); C9 is retired).
Record the certificate's SHA-256 fingerprint that the run prints, and the path of the receipt, not its
content.

**Pass:**
- The dry run's only provenance line is `Provenance P-A: passed (gh release verify-asset <tag>)`, as in
  step 2's first `fetch`, and its `Bundle` line equals step 2's.
- The dry run's only refusals are R-MODEL and R-MANAGED, each overridden. R-CLUSTER, R-MNHA and
  R-DUAL-RE do not appear.
- The dry run plans a fresh install and nothing else: the diagnostics stage adds the probe and
  self-test entries (and `language python3` when the baseline lacks it), the runtime stage adds
  `jwicket.py`'s entries, and the files are the staging copy, the three copies, the settings file and
  the TLS pair.
- `--apply` exits 0, with both stages confirmed after their checks. C2 reads `ok: true` with `<version>`
  and the payload.
- C4's start line reads `listening on <mgmt>:9443 tls=True backend=netconf routing_instance=mgmt_junos
  version=<version> payload=<first 16 hex of the payload>`.
- C8's `GET /api/session` answers 200 with `version` `<version>` and `build` the payload's first 16 hex,
  with the printed certificate pinned.
- `show configuration | compare rollback <n> | no-more`, with `<n>` the pre-install commit's rollback
  number (4 when nothing else was committed: two commits per stage), shows only the install's
  statements.

**Stop:**
- the dry run plans anything else, or needs another override;
- provenance fails (exit 7), the provenance line is another, or the `Bundle` line differs from step 2's;
- a check fails (exit 5), or any other non-zero exit;
- the compare shows anything beyond the install's statements.

### Step 4: Restart recovery

- **Kind:** device-state change with no configuration change, on the owner's go for step 4. It is the
  restart the installers send as the write `extension-service-daemonize-restart`, which is in the
  [review queue](../governance.md#26-interim-sole-maintainer); here it is typed at the CLI as `jwicket`.
- **Passwords:** none expected: `jwicket`'s key. Any password is typed by the owner.
- **Commit comment:** none: nothing is committed.
- **Rollback:** none needed: the configuration and the file on disk do not change. If J-Wicket does not
  come back, stop; step 6 removes the install.

1. Before: `show extension-service status jwicket.py` (the process id), and the start lines in
   `/var/db/jwicket/jwicket.log` (`file show /var/db/jwicket/jwicket.log | match "listening on"`).
2. `request extension-service restart-daemonize-app jwicket.py`.
3. After: the status twice, 30 s apart; the start lines again; `file list /var/db/jwicket/`; then, from
   the desk, `jwicket-install status --host <mgmt> --user jwicket --identity-file <key>`, which runs
   check C8.

**Pass:**
- The reply says the old process exited, then "Extension-service application restarted successfully",
  as in the [dev5 upgrade's restart test](../evidence/2026-12-07-srx4100-dev5-upgrade/README.md#restart-test-and-clean-up).
- A new process id, the same at both reads 30 s apart.
- Exactly one new start line, carrying `version=<version> payload=<first 16 hex of the payload>`.
- No `startup-refused.txt`.
- Then C8 answers 200, with the same `version` and `build` as in step 3.

**Stop:**
- the reply reports an error, or no new process id appears within 90 s (C4's window);
- no new start line, or two or more;
- a start line with another version or payload;
- `startup-refused.txt` appears;
- C8 is not 200, or names another version or build.

### Step 4b: Crash respawn (optional)

Only if the owner wants it, on an approval given for this step alone. Alpha Exit does not require it.

- **Kind:** device-state change with no configuration change, on the owner's go for step 4b. It uses a
  shell on the routing engine.
- **Passwords:** none expected: `jwicket`'s key. Any password is typed by the owner.
- **Commit comment:** none: nothing is committed.
- **Rollback:** none needed. If Junos does not start J-Wicket again, stop; step 6 removes the install.

In `start shell` as `jwicket`, the daemon's own account: `kill -9 <pid>`, with the process id from `show
extension-service status jwicket.py`. A SIGKILL stands in for a crash; after one, J-Wicket answered
again in 1.3 s on this device on 2026-11-25 ([first run](../evidence/2026-11-24-srx4100-lab/README.md)).
Then the reads of step 4, item 3.

**Pass:** as step 4, without the reply line: a new process started by Junos, exactly one new start line
with the candidate's version and payload, no `startup-refused.txt`, then C8 200 with the same version
and build.

**Stop:** as step 4.

### Step 5: A restricted operator over verified TLS

- **Kind:** read-only. J-Wicket has no write; each sign-in opens the account's own NETCONF session to the
  device's loopback, and sign-out closes it.
- **Passwords:** the restricted operator's password, typed by the owner at the tool's prompt. No file
  holds it.

1. On a host on the management network, the owner runs
   [`tools/lab/signin_matrix.py`](../../tools/lab/signin_matrix.py) from a checkout at a recorded commit:

   ```sh
   python3 tools/lab/signin_matrix.py --base https://<mgmt>:9443 --pin <fingerprint from step 3> --roles ro --user ro=<account> --out signin-matrix.jsonl
   ```

   It pins the certificate, signs in, makes the UI's six reads, signs out, and makes one read with the
   old cookie. It records each HTTP status and each panel's status, never data, names, passwords,
   cookies or tokens.
2. Afterwards, read-only as `jwicket`: J-Wicket's audit trail for the window (`file show
   /var/db/jwicket/audit.jsonl`), `show log messages | match <account>`, `show log interactive-commands
   | match <account>`, and `show system users`.

**Pass:**
- Sign-in answers 200, and `/api/session` says `authenticated: true` after it.
- The allowed read: the inventory's `device` panel (the device facts) is `ok`.
- The denied read: its `config` panel (the configuration) is `denied`, never empty or `ok`.
- Sign-out answers 200, `/api/session` then says `authenticated: false`, and the old cookie is refused
  with 401.
- The device log names that account for every RPC: `UI_LOGIN_EVENT` with class `j-read-only`, client
  mode `netconf`, from `127.0.0.1`; each J-Wicket read as `UI_NETCONF_CMD: User '<account>' used
  NETCONF client to run command ...`; `UI_CMDLINE_DENIED` for the configuration hierarchies J-Wicket
  asks for; `close-session`, then `UI_LOGOUT_EVENT`. `jwicket` runs no command while the tool runs.
- J-Wicket's audit trail has `login`, `read_inventory` and `logout` for that account.
- `show system users` lists no session of that account afterwards.
- The record holds no password, cookie or token.

**Stop:**
- the sign-in fails, or any answer is 5xx;
- `/api/session` does not say `authenticated: true` after sign-in;
- the `device` panel is not `ok`;
- a panel the class may not read shows `ok` or empty;
- sign-out does not answer 200, or `/api/session` does not say `authenticated: false` after it;
- the old cookie is accepted;
- an RPC is not attributed to that account in the device log, or a read is attributed to `jwicket`;
- the audit trail lacks `login`, `read_inventory` or `logout` for that account;
- `show system users` still lists a session of that account after sign-out;
- a password, cookie or token appears in `signin-matrix.jsonl` or in any other file of the record.

Step 6 does not start until the owner has looked at step 5's result. Its removal closes every session
and deletes J-Wicket's state on the device, which would hide a sign-out defect.

### Step 6: Uninstall and compare with the baseline

- **Kind:** device write (one confirmed stage, then file deletions), on the owner's go for step 6.
- **Passwords:** none expected: `jwicket`'s key. Any password is typed by the owner. The owner types the
  host name and `lab only`.
- **Commit comments:** the installer's own: `jwicket uninstall lab-install`, then `jwicket uninstall
  confirmed`.
- **Rollback:** the stage is a `commit confirmed 5`, but its commit stops J-Wicket before the confirm:
  on this device Junos sent J-Wicket SIGTERM 2 s after the uninstall commit
  ([2026-12-06 uninstall](../evidence/2026-11-30-srx4100-dev4-status-replies/raw/2026-12-06-uninstall/device-messages-excerpt.txt)).
  Left unconfirmed, Junos rolls the commit back and restores the stanzas; whether Junos then starts
  J-Wicket again is **unverified** ([Spec 006, 9.5](../specs/006-installation.md#95-uninstall), Q-INST-03).
  Then check `show extension-service status jwicket.py` and `jwicket-install status` (C8), and stop if
  J-Wicket is not running. Once the stage is confirmed and the files are deleted, the way back is step 3.

```sh
jwicket-install uninstall --host <mgmt> --user jwicket --identity-file <key> --lab-hardware --ack-managed --evidence-dir <dir>
jwicket-install uninstall --apply --host <mgmt> --user jwicket --identity-file <key> --lab-hardware --ack-managed --evidence-dir <dir>
```

Then the step 1 reads again, and `show configuration | compare rollback <n> | no-more`, with `<n>` the
pre-install commit's rollback number now: 6 when nothing else was committed, the install's four
commits and the uninstall's two.

**Pass:**
- The dry run plans the removal of every statement and file the install added, with no `Stays:` line
  for a statement the baseline lacked.
- `--apply` exits 0: C12, C10 and C11 pass, the stage is confirmed, C13 finds no J-Wicket process, and
  the files are deleted.
- The rollback compare against the pre-install commit is empty.
- `/var/db/scripts/jet` lists as at step 1. `/var/db/jwicket` is empty, as at step 1: root made it and
  the installers never remove it, so compared with the device before J-Wicket it is the one listing that
  differs.
- `show extension-service status` has no J-Wicket entry, nothing answers on 9443, and veriexec is still
  `loaded active enforce`.

**Stop:**
- a non-zero exit, or a failed check;
- the compare is not empty, a J-Wicket file is left, or 9443 answers.

If the uninstall keeps a statement that the baseline lacked ([known risks](#known-risks)), the removal
did not restore the baseline. Record that as the result, not as a pass, and ask the owner before any
clean-up commit.

### Step 7: The record and the release notes

- **Kind:** off the device: the repository and the release page.

1. **The device record:** `docs/evidence/<date>-srx4100-alpha-exit/README.md` with its `raw/` files,
   redacted as the earlier records are: addresses, host name, serial, administrator and account names,
   workstation and lab-server paths. No key, password, cookie or token. Each raw file's first line names
   the tag, the commit and the payload's first 16 hex.
2. **The Alpha Exit record:** `docs/releases/<tag>.alpha-exit.md`, copied from the
   [template](../releases/alpha-exit-template.md), with every field filled and the device record linked.
3. **The release notes:** the owner adds links to the device record and the Alpha Exit record, and the
   known limitations, to the published notes of `<tag>`, as the [Alpha Exit](../governance.md#alpha-exit)
   bullet asks. Whether the notes of an immutable release can still be edited is **unknown** here. If
   they cannot, step 7 stops: this plan names no other place for the links, because governance 2.6
   allows no other relaxation of Alpha Exit. Where they may go instead is then a decision row of the
   owner's in [governance 2.5](../governance.md#25-decisions-pending), outside this plan.
4. **The owner's Alpha Exit decision:** the record's decision line, in the owner's words, with the
   date. It is not entered in the gate log or the matrix.

**Pass:**
- every template field is filled from the evidence;
- each result of steps 0 to 6 links its raw file, and the owner has checked it against this plan and
  marked it owner-verified with the date;
- the published notes of `<tag>` link the device record and the Alpha Exit record, and carry the known
  limitations.

**Stop:** a field cannot be filled from the evidence, a step's result is missing, or the notes cannot
carry the links. Then no Alpha Exit decision is recorded for the candidate, and no other place for the
links is used until the owner's decision row names one.

## Known risks

1. **`language python3` may stay at removal.** The uninstaller keeps `language python3` while any other
   `*.py` file is listed in a script directory
   ([Spec 006, 7.9](../specs/006-installation.md#79-uninstall-inverse-and-ownership)). The installer's
   `other_python` check does not skip symbolic links, and every listing of `/var/db/scripts/jet` on this
   device shows Junos's own link `bps_device_monitor.py`
   ([Q-INST-06 snapshot](../evidence/2026-12-07-srx4100-installer-q-inst-06/raw/snap-3-after-uninstall.txt)).
   So an uninstall that reaches that rule would keep the statement, with "other Python scripts rely on
   it" (**inferred** from the code: no uninstall on this device has reached the rule, because each one
   kept the statement as present before the install). Step 0a's dry run, in the pre-flight snapshot,
   shows which reason applies. If it is this one, the owner chooses in the decision row:
   - remove it in step 0b: the baseline is the state before J-Wicket, the install adds the statement,
     and step 6 is expected to stop on it; or
   - keep it in the baseline: the install records it as present before, the uninstall keeps it for that
     reason, and step 6's compare can be empty, but the baseline then differs from the state before
     J-Wicket by that line.
2. **The empty `application` container.** After each earlier uninstall the line `set system extensions
   extension-service application` remained, with nothing under it
   ([Q-INST-06 snapshot](../evidence/2026-12-07-srx4100-installer-q-inst-06/raw/snap-3-after-uninstall.txt);
   the [QA sweep's diff](../evidence/2026-12-07-srx4100-qa-sweep-m3/raw/C4-config-before-after.diff),
   line 4). Whether the uninstaller's deletions leave it, or it was there before those installs, is
   **unknown**. If step 0b removes it and step 6 leaves it again, step 6's compare shows it and step 6
   stops.
3. **A new certificate.** A fresh install makes a new TLS pair, so step 5's pin is the fingerprint step 3
   prints, not an earlier one.

## Not covered

- **HA:** chassis cluster, Multinode High Availability and dual routing engines stay refused (R-CLUSTER,
  R-MNHA, R-DUAL-RE) and are not tested.
- **Writes:** J-Wicket has no configuration write. The only device changes are the installer's, step
  0b's and the restarts.
- **Other platforms and releases,** the SRX380 and any vSRX among them.
- **Other topologies:** a listener in a revenue zone (the rest of
  [Q-NET-01](../governance.md#q-net-01-reachability-through-fxp0-and-a-revenue-zone)), and the SSH
  tunnel (governance D27).
- **Other trust profiles:** a CA-issued certificate; RADIUS or TACACS+ accounts (Q-AUTH-02); the SSH-key
  case and the rest of Q-AUTH-01; other login classes (Q-AUTH-03).
- An upgrade from an earlier build, the other install methods (M2, M4 to M6), a reboot (Q-RT-04), and
  load (Q-LOAD-01 to Q-LOAD-03).

## Alpha Exit bullets and the steps that meet them

Each row is one bullet of [Alpha Exit](../governance.md#alpha-exit), in order.

| Alpha Exit bullet | Steps | Pass | Stop |
| --- | --- | --- | --- |
| 1. "Name the candidate tag and digest, one standalone SRX platform and exact Junos release, and the tested state, access and authentication setup. Verify the exact distributed artifact's signature or release attestation and digest before installation." | [Preconditions](#preconditions) 1 and 2; [step 1](#step-1-baseline-snapshot); [step 2](#step-2-check-the-artifacts-before-install); [step 3](#step-3-install-the-candidate-by-m1)'s dry run | The decision row names each item; step 1 shows a standalone SRX4100 on `25.2R1-S1.4` with veriexec enforcing; every attestation, record and digest check of step 2 passes, with the installer's P-A and P-C lines; step 3's dry run shows P-A passed and the same `Bundle` line as step 2 | An item missing from the decision row; any **Stop** of steps 1 and 2; a step 3 `Bundle` line that differs from step 2's |
| 2. "On that setup, install the candidate by its documented procedure, verify startup and recovery after a daemon restart, and verify the documented removal or rollback restores the baseline." | [Step 0](#step-0-return-the-device-to-its-state-before-j-wicket); [step 3](#step-3-install-the-candidate-by-m1); [step 4](#step-4-restart-recovery); [step 6](#step-6-uninstall-and-compare-with-the-baseline) | Step 3 exits 0 with C2 to C8, C10 and C11 passed; step 4 gives one new start line with the candidate's payload, then C8 200 with the same version and build; step 6's compare with the pre-install commit is empty | Any **Stop** of steps 0, 3, 4 and 6; a statement the uninstall keeps that the baseline lacked ([known risks](#known-risks) 1 and 2) |
| 3. "Use a restricted Junos operator to verify sign-in, an allowed read, a denied read, and sign-out over private, verified access. Keep the release read-only. Keep existing installer refusals for HA and other unsupported devices. A different release, topology, or trust profile is outside the alpha claim unless it gets its own evidence and explicit approval." | [Step 5](#step-5-a-restricted-operator-over-verified-tls); [step 3](#step-3-install-the-candidate-by-m1)'s dry run; [Not covered](#not-covered) | Step 5's **Pass** list; only R-MODEL and R-MANAGED overridden in steps 0, 3 and 6; no J-Wicket configuration write in any step; the record's exclusions name the releases, topologies and trust profiles not covered | Any **Stop** of step 5; any other override; any HA refusal shown |
| 4. "Link the device record and known limitations in the release notes (after publication, with `tools/release_record.py alpha-exit`; [Spec 006, section 11.6](../specs/006-installation.md#116-release-notes)). Record the owner's Alpha Exit decision separately; do not mark a gate or matrix cell passed based on this decision." | [Step 7](#step-7-the-record-and-the-release-notes) | The device record and the Alpha Exit record are filed; the release notes link the device record and the Alpha Exit record and carry the known limitations; the owner's dated decision line is in the record; no gate or matrix cell is marked | Any **Stop** of step 7 |
