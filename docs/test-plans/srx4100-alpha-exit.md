# SRX4100 Alpha Exit run: an M3 upgrade of one candidate from dev6, restart, restricted sign-in and removal

**Status: written 2026-12-09, and rewritten the same day for the owner's choice of an upgrade; not
approved and not run.** This is the written plan that
[ADR 0017](../adr/0017-sole-maintainer-interim.md) decision 3 requires before a hardware run, for the
[Alpha Exit](../governance.md#alpha-exit) of one candidate on the lab SRX4100. Nothing in it runs until
the [preconditions](#preconditions) hold. Results are owner-verified
([governance 2.6](../governance.md#26-interim-sole-maintainer)), never certified. Alpha Exit is a
separate release decision: this run passes no gate, marks no [matrix](../governance.md#5-qualification-matrix)
cell and promotes no published pre-release. Its record is written from the
[Alpha Exit record template](../releases/alpha-exit-template.md).

**Separate from the dev6 decision.** On 2026-12-09 the owner recorded a scoped Alpha Exit decision for
`v0.1.0.dev6` on a standalone disposable vSRX running Junos `24.4R2.21`, with the owner as the only
tester ([dev6 decision](https://github.com/robertsonc/jwicket/blob/main/docs/evidence/2026-12-09-dev6-standalone-alpha-decision.md),
PR #95). That decision authorizes no hardware SRX, the SRX4100 included. This plan is for a separate,
later candidate, `v0.1.0.dev7`, upgraded from dev6 on the lab SRX4100: the dev6 decision covers
neither this run nor its result, and this run needs its own decision row and its own record.

## What and why

- **Device:** the owner's lab SRX4100, Junos `25.2R1-S1.4`, standalone, with `system
  management-instance` (fxp0 in `mgmt_junos`), managed by a cloud manager over outbound SSH. It carries
  lab traffic only. Its clock runs about 33.5 minutes fast
  ([dev6 upgrade record](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/README.md)), so every time in the
  record names its clock. J-Web is enabled on fxp0 (`system services web-management https`), on the
  management address J-Wicket uses ([known risk 4](#known-risks)).
- **Isolation:** J-Wicket listens only on the management address, with TLS (governance D27). The data
  plane did not reach port 9443 in the
  [Q-INST-06 runs](../evidence/2026-12-07-srx4100-installer-q-inst-06/README.md). No listener in a
  revenue zone and no public listener.
- **Starting state** (verified by read-only reads on 2026-12-09; [step 0](#step-0-pre-flight-snapshot)
  reads it again and files it):
  - `v0.1.0.dev6` is installed and running as process 16726, the process the
    [dev6 upgrade](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/README.md) started. Its application
    entries carry dev6's `jwicket.py` SHA-256, `53f46d2a7776…`; its payload is `de3e45d37e35…`.
  - `system scripts language python3` and `system management-instance` are set; chassis cluster is not
    enabled.
  - A temporary account left from a Q-LOAD-03 run still exists, written `ACCOUNT_TEMP` in the record.
  - J-Web is enabled on fxp0, as above.
- **How dev6 got there:** dev5 was installed fresh by M3 from the lab server in the
  [QA sweep](../evidence/2026-12-07-srx4100-qa-sweep-m3/README.md), whose diagnostics stage added
  `language python3`, then upgraded to dev6 by M3. That install's receipt is in the QA sweep's M3 state
  directory on the lab server, the directory that
  [`raw/run-dev6.sh`](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/raw/run-dev6.sh) mounts as
  `/state`. No workstation on the desk holds a receipt for it.
- **Candidate:** `v0.1.0.dev7`, the tag the owner's choice below was asked for, to be named again in the
  owner's decision row; it is written `<tag>` below, and `<version>` is the tag without its `v`. On
  2026-12-09 `main` holds no release record for a tag later than `v0.1.0.dev6`
  ([release records](../releases/README.md)), so [precondition 2](#preconditions) does not hold yet.
- **The owner's choice:** asked "Fresh install (remove dev6 first) or upgrade?" for `v0.1.0.dev7` on this
  setup, the owner answered, on 2026-12-09: "Upgrade". The tested state is therefore an upgrade of the
  running dev6, by the method that holds its receipt: M3 from the lab server, as in the dev6 upgrade.
  The proposal the owner answered named M1. An M1 upgrade from the desk would have no receipt, so the
  commit history alone would decide which application entries are J-Wicket's, and after the CLI commits
  made since dev6's install it can fail the direction guard, which refuses with R-FOREIGN unless
  `--adopt` ([Spec 006, 7.9](../specs/006-installation.md#79-uninstall-inverse-and-ownership)). On 2026-12-10 the owner's
  decision row ([D28](../governance.md#25-decisions-pending)) named M3 from the lab server, the tag
  `v0.1.0.dev7` and the owner as the tester.
- **Purpose:** the evidence each Alpha Exit bullet asks for, on exactly this setup: the candidate's
  files verified before install, an upgrade from dev6 by the documented M3 procedure, recovery after a
  daemon restart, a restricted operator's sign-in, allowed read, denied read and sign-out over verified
  TLS, and a removal compared with the state before J-Wicket. The
  [table at the end](#alpha-exit-bullets-and-the-steps-that-meet-them) maps each bullet to its steps.
- **Exact intended change:** steps 0, 1 and 5 only read, and steps 2 and 7 are off the device. Step 3
  changes dev6's statements and files to the candidate's, exactly as its dry run prints, and restarts
  J-Wicket once if its commit does not. Step 4 (and the optional 4b) restarts the daemon and changes no
  configuration. Step 6 removes the install. Step 6b deletes the earlier residue that step 0's review
  removes: `language python3` when the uninstall keeps it, the empty `system extensions
  extension-service application` container, `ACCOUNT_TEMP`, and any lab account or class the review
  names. Nothing else.
- **Restore path:** every configuration change is a `commit confirmed 5`, confirmed only after its
  checks; each step's **Rollback** line says what undoes it. The serial console is Avocent port 1 and
  needs a session the owner has signed in.
- **Cleanup window:** the day of the run. The device ends without J-Wicket, with step 6b made or its
  residue recorded. Installing the candidate again afterwards for the named testers is a fresh install,
  a state this run does not test: it needs a new go, outside this run.

## Preconditions

All of these hold before step 1, and the record quotes each one.

1. **The owner's dated decision row** in [governance section 2.5](../governance.md#25-decisions-pending),
   in the owner's words, naming:
   - the candidate tag;
   - the platform and Junos release: SRX4100, `25.2R1-S1.4`;
   - the access and authentication profile ([below](#access-and-authentication-profile));
   - the install method: M3 from the lab server, as an **upgrade** of the running dev6 with the state
     directory that holds its receipt, not a fresh install (the owner's answer of 2026-12-09,
     "Upgrade");
   - the testers: the owner, and anyone else the owner names.
2. **The candidate's release record**, `docs/releases/<tag>.sha256sums`, is on `main` (provenance
   source P-C, which the image's installer uses: it has no `gh`).
3. **The owner's explicit go** in chat, naming this plan and the candidate, given after reading step 0's
   snapshot. Each device write or device-state change also waits for the owner's go for that step. Each
   go is quoted in the record with its time.
4. **The owner types every password, the host name and `lab only`.** Nobody else types them, and no
   answer is piped (`--gate-from-stdin` is not used); the container's `-it` gives the installer's prompts
   a terminal on the lab server, and the owner types in it. In earlier runs Claude Code typed the gate
   on the owner's instruction; whether that counts as the operator's confirmation is still in the
   [review queue](../governance.md#26-interim-sole-maintainer), and this run does not depend on the
   answer.
5. **Step 0's read-only pre-flight snapshot**, taken on the day of the go and attached to it, with every
   item of its residue list decided by the owner.
6. **The restricted operator for step 5 exists** before step 0, so that it is part of the snapshot and
   no commit falls between steps 0 and 1: a local account in the built-in `read-only` class, with a
   password, such as the `ro` account of the
   [sign-in matrix](../evidence/2026-12-07-srx4100-signin-matrix/README.md). A new account is the owner's
   own commit before step 0, outside this plan.
7. **No lab password in a plain-text file.** The sign-in matrix's three passwords are still in a
   plain-text env file on the lab server
   ([sign-in matrix, clean-up](../evidence/2026-12-07-srx4100-signin-matrix/README.md#clean-up)): the
   owner deletes the file or rotates those passwords before step 1.

### Access and authentication profile

| Item | Value |
| --- | --- |
| Access | `--access tls`: HTTPS on the management address, port 9443, in `mgmt_junos` |
| Certificate | Self-signed, made by the installer for the QA sweep's install and kept by each upgrade since; trusted only by its SHA-256 fingerprint, `95:94:63:78:…:0E:43:0D:ED:B0` ([known risk 3](#known-risks)) |
| Sign-in backend | `netconf`: each operator signs in with their own Junos account, and its login class governs every read |
| Restricted operator | One local account in the built-in `read-only` class, with a password |
| Installer and daemon account | `jwicket`, super-user class, SSH key only: the QA sweep's key, in an agent on the lab server, for M3. The daemon runs as this account ([R-17](../governance.md#9-risk-register)) |
| Install method | M3 from the lab server: the candidate's image, built there from its attested wheel, run with the QA sweep's state directory, which holds the dev6 install's receipt |
| Overrides | `--lab-hardware` and `--ack-managed` only, as in the earlier owner-verified M1 and M3 runs ([QA sweep](../evidence/2026-12-07-srx4100-qa-sweep-m3/README.md), [dev6 upgrade](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/README.md)) |
| Typed at the gate | The host name, then `lab only`, by the owner |
| J-Web | Enabled on fxp0 (`system services web-management https`), on the same management address; this run does not change it |

## Rules for every step

- **Kinds.** A step is read-only, a device write or device-state change, or off the device. A device
  write or device-state change starts only on the owner's go for that step, and names who types
  passwords, its commit comment and its rollback.
- **Throughout steps 1 to 6b:** a ping from the desk to the management address once a second. Veriexec
  stays enforcing. No J-Wicket configuration write, no listener but the management address, and no
  override but the two above.
- **Reads** are made as `jwicket` with an SSH key, so no password is typed for them. Secrets, keys and
  password hashes in any configuration read are replaced by `<redacted>` before the read is filed.
- **M3 commands** run on the lab server with an agent that holds only the QA sweep's key, started for 2
  hours without `-c` (no display there;
  [container guide](../../deploy/container/README.md#a-dedicated-ssh-agent-with-confirmation)) just
  before the command and stopped with `ssh-agent -k` right after, and with the known-hosts file that
  holds only the device's key.
- **The lab server also runs containerlab labs.** This plan does not touch them: no `containerlab`
  command, and no `docker` command but `docker image inspect` and `docker build` of the installer image
  and that image's own `docker run --rm`.
- **No commit by other means from step 1 until step 6 ends.** One would move the rollback numbers of
  steps 3 and 6, and make step 6's history credit nothing ([known risk 5](#known-risks)). Junos's own
  rollback of an unconfirmed stage is such a commit; the record says so if one happens.
- **Stop at once**, let Junos roll back any unconfirmed commit, record the result and ask the owner
  before anything else, when a step's **Stop** list is met or any of these happens:
  - an alarm beyond the two license alarms (each commit clears and re-raises them);
  - the manager's outbound-SSH connection drops and does not return within 2 minutes;
  - the ping loses more than 5 in a row;
  - a refusal other than R-MODEL and R-MANAGED, or either of those without its override above;
  - any change outside the step's intended change.

## Steps

### Step 0: Pre-flight snapshot

- **Kind:** read-only: device reads as `jwicket`, the installer's read-only `status` and listings on the
  lab server, and the owner's review on the desk. Taken on the day of the go and attached to it. Nothing
  in it writes to the device.

1. **The device reads.** Step 1 makes them again.
   - `show system commit | no-more`.
   - In `display set` form: `show configuration system scripts`, `show configuration system extensions`,
     `show configuration system services`, and `show configuration system login | display set | match
     class` for the login classes in use and which account has which.
   - `file list detail /var/db/scripts/jet/` and `file list detail /var/db/jwicket/`.
   - `show extension-service status jwicket.py`, and the start lines in `/var/db/jwicket/jwicket.log`
     (`file show /var/db/jwicket/jwicket.log | match "listening on"`).
   - The veriexec state: `sysctl security.mac.veriexec.state` in `start shell`, the command the
     installers and deploy-lab.md use.
   - From the desk, `GET https://<mgmt>:9443/api/session` with the QA sweep's certificate as the only
     trust anchor.
   - `show version`, `show chassis cluster status`, `show chassis hardware`, `show system alarms`, `show
     system users`, and the manager's outbound-SSH connection (`show system connections`).
2. **The receipt.** On the lab server: `ls -l` of the QA sweep's state directory, which holds the receipt
   that the dev6 upgrade updated (`/state/<64 hex>.json` in its
   [apply transcript](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/raw/C4-apply.txt)); `docker image
   inspect jwicket-install:0.1.0.dev6` (`sha256:a2b7a92c19eb…` in the dev6 record); then the installer's
   read-only `status` through that image, which reads the receipt and runs check C8 with the
   certificate it records:

   ```sh
   docker run --rm -it \
     --user "$(id -u):$(id -g)" \
     --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
     -v "<QA sweep state directory>:/state" \
     -v "<known-hosts file with only the device's key>:/home/app/.ssh/known_hosts:ro" \
     -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
     jwicket-install:0.1.0.dev6 status --host <mgmt> --user jwicket
   ```

3. **The reference: the state before J-Wicket.** The newest entry of `show system commit` made before
   the first J-Wicket change on this device, on 2026-11-24
   ([first run](../evidence/2026-11-24-srx4100-lab/README.md)): its rollback number `<m>`, time, user and
   comment, and its configuration, `show system rollback <m> | no-more`, saved on the desk. That copy
   holds secrets: it stays off the repository, and only redacted diffs made from it are filed. Saving it
   now keeps step 6's compare possible after the run's eight commits move the entry towards the end of
   the history. The history is finite, so that entry may have rotated out already
   ([Spec 006, 7.9](../specs/006-installation.md#79-uninstall-inverse-and-ownership), **inferred**). If it
   has, record that, and the owner names another reference (a configuration saved before 2026-11-24, if
   one exists) or accepts a review against J-Wicket's own lines only: `system scripts language python3`,
   the `system extensions extension-service application` container, any lab filter on port 9443, and
   the lab sign-in accounts and class made for J-Wicket's tests.
4. **The residue list.** On the desk, `diff` the reference with `show configuration | no-more`, saved
   the same way. Every difference but dev6's three `jwicket*.py` application entries is an item; the
   expected ones are:
   - `set system scripts language python3`: J-Wicket's by the receipt (the QA sweep's M3 install added
     it), and expected to stay at step 6 ([known risk 1](#known-risks));
   - the `system extensions extension-service application` container, expected to stay empty at step 6
     ([known risk 2](#known-risks));
   - `ACCOUNT_TEMP`, the temporary account from the Q-LOAD-03 run;
   - the lab sign-in accounts and class made for J-Wicket's tests. After the
     [QA sweep](../evidence/2026-12-07-srx4100-qa-sweep-m3/README.md) (A4) they were `ACCOUNT_RO`,
     `ACCOUNT_ROOT`, `ACCOUNT_RW`, `ACCOUNT_RW2`, `ACCOUNT_RO2` (read-only) and `ACCOUNT_ROOT2`
     (super-user), with the class `CLASS_RW`, and the `root` account of the
     [sign-in matrix](../evidence/2026-12-07-srx4100-signin-matrix/README.md) is a super-user account
     with a password;
   - the account `jwicket` and its keys, and `system services netconf ssh` if the reference lacks it;
     the uninstaller removes neither (`netconf ssh` was present before the QA sweep's install).

   The owner decides each item, in writing, before the go: removed in [step 6b](#step-6b-remove-the-earlier-residue-in-one-reviewed-commit),
   or kept, with its reason, in the record's `Baseline differences kept` row. Step 5's restricted
   operator stays until step 5 is done; 6b may remove it.

**Pass:**
- dev6 runs as at the starting state: `show extension-service status jwicket.py` names process 16726,
  the application entries carry `53f46d2a7776…`, the newest start line names `version=0.1.0.dev6
  payload=de3e45d37e359dd3`, and `/api/session` answers 200 with `version` `0.1.0.dev6` over HTTPS with
  the QA sweep's certificate pinned;
- the receipt is in the QA sweep's state directory, and the dev6 image's `status` exits 0 with C8
  passed;
- veriexec is `loaded active enforce`; chassis cluster is not enabled, and there is one routing engine;
  `system management-instance` is set; J-Web's `system services web-management https` is recorded;
- no pending commit, only the two license alarms, and the manager's connection is `ESTABLISHED`;
- the restricted operator exists, in the `read-only` class;
- the reference is named, or its absence and the owner's choice are recorded, and every item of the
  residue list has the owner's decision.

**Stop:** any of these differs. The receipt missing, or a `status` that cannot read it, means M3 with
the receipt cannot be used: record why and ask the owner. This plan names no other method, because the
receipt is what makes the run an upgrade of this install.

### Step 1: Baseline snapshot

- **Kind:** read-only, as `jwicket`, at the start of the run, after the owner's go.

The device reads of step 0, item 1, again. The newest entry of `show system commit` at step 1, whatever
made it, is the **pre-upgrade commit** for steps 3 and 6; the record names its time, user and comment.
The rollback numbers in steps 3 and 6 count from it, and assume nothing else is committed from step 1
until step 6 ends; any other commit in that window moves them, and the record says so.

**Pass:**
- every read is as at step 0: the same process id, digests, start line, accounts and classes, the two
  license alarms and the manager's connection `ESTABLISHED`;
- no commit since step 0, and none pending.

**Stop:** any of these differs.

### Step 2: Check the artifacts and build the image

- **Kind:** off the device: on the desk, in a new, empty directory, then on the lab server. The `git`
  and `make` lines name a separate checkout of the repository with `-C`, because the empty directory is
  not one.

On the desk:

```sh
gh --version
gh release download <tag> --repo robertsonc/jwicket --dir . --pattern jwicket.py --pattern jwicket-install-op.py \
  --pattern 'jwicket_install-*.whl' --pattern requirements-install.txt --pattern SHA256SUMS
gh release verify <tag> --repo robertsonc/jwicket
gh release verify-asset <tag> <file> --repo robertsonc/jwicket
git -C <checkout> fetch --tags origin main
git -C <checkout> show origin/main:docs/releases/<tag>.sha256sums | cmp - SHA256SUMS
git -C <checkout> rev-parse '<tag>^{commit}'
sha256sum -c SHA256SUMS
sed -n 6,8p jwicket.py
```

`verify-asset` runs once for each of the five files. Then the container context, from the checkout at
the tag's commit, so that the image's `Dockerfile` and entry point are the candidate's
([container guide, build](../../deploy/container/README.md#build)):

```sh
git -C <checkout> checkout --detach <tag>
make -C <checkout> container-context TAG=<tag> REPO=robertsonc/jwicket
```

Copy the checkout's `deploy/container` directory (`Dockerfile`, `entrypoint.py`, `.dockerignore` and
`build/`) to the lab server, as for the dev6 image. There, in the copy:

```sh
(cd build && sha256sum -c SHA256SUMS)
sha256sum Dockerfile entrypoint.py .dockerignore
docker build --tag jwicket-install:<version> .
docker image inspect --format '{{.Id}}' jwicket-install:<version>
```

**Pass:**
- `gh` is 2.93.0 or later ([install guide](../install.md#get-a-pre-release-and-check-where-it-came-from)).
- `gh release verify` passes, and `verify-asset` passes for the four assets and `SHA256SUMS`.
- `cmp` prints nothing: the release page's `SHA256SUMS` is byte-identical to the record on `main`.
- `sha256sum -c` reports `OK` for each of the four files.
- The bundle header names `jwicket version: <version>`, a `source ref:` equal to the tag's commit that
  `rev-parse` prints, and a `payload sha256:`. All three go in the record.
- `make container-context` reports `SHA256SUMS` and every asset verified by immutable-release
  attestation, as the dev6 record's
  [`raw/C1-context.txt`](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/raw/C1-context.txt) does, and
  the two lines of its `build/SHA256SUMS` equal the wheel's and `requirements-install.txt`'s lines of
  `SHA256SUMS`.
- On the lab server, `sha256sum -c` reports `OK` for both files, the three context files hash as in
  the checkout, the build ends with the image tagged `jwicket-install:<version>`, and its image ID goes
  in the record.

**Stop:** a verification fails, a `git` or `make` line fails, `cmp` prints a difference, a digest
differs, the header's version or commit is not the tag's, `gh` is older than 2.93.0, or the build
fails. Nothing is installed from these files.

### Step 3: Upgrade dev6 to the candidate by M3

- **Kind:** device write (two confirmed stages and, unless the runtime commit restarts J-Wicket, the
  installer's one restart), on the owner's go for step 3.
- **Passwords:** none expected: the agent with the QA sweep's key ([rules](#rules-for-every-step)). Any
  password or key passphrase is typed by the owner. The owner types the host name and `lab only` at the
  installer's prompts.
- **Commit comments:** the installer's own: `jwicket <version> sha256:<first 12 hex of jwicket.py's
  SHA-256> diagnostics lab-install` and `... runtime lab-install`, each followed by its `... confirmed`.
- **Rollback:** each stage is a `commit confirmed 5`, confirmed only after its checks. A stage whose
  check fails is not confirmed (exit 5): the installer copies the old bytes back before the deadline,
  Junos rolls the stage back, and when the new build was started the installer restarts dev6 and looks
  for its start line ([Spec 006, 9.4](../specs/006-installation.md#94-upgrade), item 5; a failed
  upgrade's revert has not run on this device). A completed upgrade is removed by step 6; this plan
  makes no way back to dev6.

On the lab server, with the dev6 record's `docker run` and the candidate's image, the dry run and the
apply:

```sh
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "<QA sweep state directory>:/state" \
  -v "<known-hosts file with only the device's key>:/home/app/.ssh/known_hosts:ro" \
  -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  jwicket-install:<version> install --release <tag> --host <mgmt> --user jwicket --access tls --listen-address <mgmt> --lab-hardware --ack-managed
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "<QA sweep state directory>:/state" \
  -v "<known-hosts file with only the device's key>:/home/app/.ssh/known_hosts:ro" \
  -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  jwicket-install:<version> install --apply --release <tag> --host <mgmt> --user jwicket --access tls --listen-address <mgmt> --lab-hardware --ack-managed
```

Record each stage's checks with their results: C2, C3, C10 and C11 for diagnostics; C4 to C8, C10 and
C11 for runtime ([Spec 006, 7.6](../specs/006-installation.md#76-stages-and-checks); C9 is retired).
Record the certificate's SHA-256 fingerprint that the run prints, and the path of the receipt, not its
content.

When step 0's history shows a commit by other means newer than the dev6 upgrade's commits (the
temporary account's, if it was made after them), the dry run is expected to print the direction
guard's line, `Commit history is not used to decide what this installer added: <why>. Shared statements
stay, and no pending commit is taken for this installer's bootstrap.` The workstation receipt alone then
says which `jwicket*.py` application entries are J-Wicket's, and the shared statements stay: expected,
per the direction guard in [PR #73](https://github.com/robertsonc/jwicket/pull/73).

**Pass:**
- The dry run's provenance lines are `Provenance P-A: skipped (gh is not installed (or --no-gh))`, then
  `Provenance P-C: passed (docs/releases/<tag>.sha256sums on main)`, as in the dev6 record's
  [dry run](../evidence/2026-12-07-srx4100-dev6-upgrade-m3/raw/C3-dry-run.txt): the image has no `gh`.
- Its `Bundle` line reads `Bundle <version>, SHA-256 <the jwicket.py line of SHA256SUMS>, payload <the
  header's payload sha256>.`, with step 2's values, and its host-key line names `SHA256:xpfD0CMrAB/…`,
  as the earlier records do.
- The dry run's only refusals are R-MODEL and R-MANAGED, each overridden. R-CLUSTER, R-MNHA and
  R-DUAL-RE do not appear.
- The dry run plans an upgrade from dev6 and nothing else: the diagnostics stage changes the probe's
  and self-test's `checksum sha-256` from `53f46d2a7776…` to the candidate's, the runtime stage changes
  `jwicket.py`'s, then "unless the commit restarted it" the restart; the files are the staging copy, the
  three copies replaced, and `jwicket-prev.py` made and deleted; the settings file, the TLS pair and
  the state directory are kept, as in the dev6 dry run. A new settings file or TLS pair passes only
  when the dry run says why (Spec 006, [9.4](../specs/006-installation.md#94-upgrade) item 1 and
  [7.5](../specs/006-installation.md#75-files-the-directory-and-the-daemons-account)) and the owner
  accepts it before `--apply`.
- `--apply` exits 0, having read dev6's process id before any change, with both stages confirmed after
  their checks. C2 reads `ok: true` with `<version>` and the payload.
- C4 finds exactly one new start line, from the commit or from the installer's one restart:
  `listening on <mgmt>:9443 tls=True backend=netconf routing_instance=mgmt_junos version=<version>
  payload=<first 16 hex of the payload>`. C7 reads the same new process id twice.
- C8's `GET /api/session` answers 200 with `version` `<version>` and `build` the payload's first 16 hex,
  with the certificate pinned. The closing lines print the fingerprint: the QA sweep's, when the TLS
  pair was kept.
- `show configuration | compare rollback <n> | no-more`, with `<n>` the pre-upgrade commit's rollback
  number (4 when nothing else was committed: two commits per stage), shows exactly the change the dry
  run planned.

**Stop:**
- the dry run plans anything else, treats the install as foreign or fresh, or needs another override;
- provenance fails (exit 7), the provenance lines are others, or the `Bundle` line names another digest
  or payload than step 2's;
- a check fails (exit 5), or any other non-zero exit;
- the compare shows anything beyond the planned change.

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
3. After: the status twice, 30 s apart; the start lines again; `file list /var/db/jwicket/`; then, on
   the lab server, step 3's `docker run` with `jwicket-install:<version> status --host <mgmt> --user
   jwicket` in place of the install, which runs check C8 with the certificate the receipt records.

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

### Step 6: Uninstall by M3 and compare with the state before J-Wicket

- **Kind:** device write (one confirmed stage, then file deletions), on the owner's go for step 6.
- **Passwords:** none expected: the agent with the QA sweep's key, as in step 3. Any password or key
  passphrase is typed by the owner. The owner types the host name and `lab only`.
- **Commit comments:** the installer's own: `jwicket uninstall lab-install`, then `jwicket uninstall
  confirmed`.
- **Rollback:** the stage is a `commit confirmed 5`, but its commit stops J-Wicket before the confirm:
  on this device Junos sent J-Wicket SIGTERM 2 s after the uninstall commit
  ([2026-12-06 uninstall](../evidence/2026-11-30-srx4100-dev4-status-replies/raw/2026-12-06-uninstall/device-messages-excerpt.txt)).
  Left unconfirmed, Junos rolls the commit back and restores the stanzas; whether Junos then starts
  J-Wicket again is **unverified** ([Spec 006, 9.5](../specs/006-installation.md#95-uninstall), Q-INST-03).
  Then check `show extension-service status jwicket.py` and the `status` of step 4 (C8), and stop if
  J-Wicket is not running. Once the stage is confirmed and the files are deleted, the way back is a new
  install, which this plan does not make.

On the lab server, with the same method and receipt as step 3, the dry run and the apply. The logs and
the receipt are fetched to an evidence directory under `/state`:

```sh
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "<QA sweep state directory>:/state" \
  -v "<known-hosts file with only the device's key>:/home/app/.ssh/known_hosts:ro" \
  -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  jwicket-install:<version> uninstall --host <mgmt> --user jwicket --lab-hardware --ack-managed
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -v "<QA sweep state directory>:/state" \
  -v "<known-hosts file with only the device's key>:/home/app/.ssh/known_hosts:ro" \
  -v "$SSH_AUTH_SOCK:/ssh-agent" -e SSH_AUTH_SOCK=/ssh-agent \
  jwicket-install:<version> uninstall --apply --host <mgmt> --user jwicket --lab-hardware --ack-managed
```

Then the device reads of step 0, item 1; `show configuration | compare rollback <n> | no-more`, with
`<n>` the pre-upgrade commit's rollback number now (6 when nothing else was committed: the upgrade's
four commits and the uninstall's two); and, on the desk, the `diff` of step 0's reference copy with
`show configuration | no-more`, saved the same way.

**What counts as restored.** The baseline is the state before J-Wicket, the reference of step 0. The
removal restores it when, after step 6:
- the configuration holds no J-Wicket statement: no `jwicket*.py` application entry and no J-Wicket op
  script;
- `/var/db/scripts/jet` holds no J-Wicket file, `/var/db/jwicket` is empty (root made it and the
  installers never remove it, so it is the one listing that differs from the device before J-Wicket),
  no J-Wicket process runs, and nothing answers on 9443;
- the diff with the reference shows only items of step 0's residue list, and no statement that the
  upgrade added.

The record states the result in those terms: restored except the items of step 0's residue list that
remain, each named with what keeps it (its `Stays:` line; the uninstaller's `NOT_REMOVED_BY_TOOL`
list, which holds hand-made lab accounts and classes,
[Spec 006, 7.9](../specs/006-installation.md#79-uninstall-inverse-and-ownership); or, for the empty
`application` container, [known risk 2](#known-risks)); and, after step 6b, restored except the
differences step 0's review keeps, each with its reason.

**Pass:**
- The dry run's only refusals are R-MODEL and R-MANAGED, each overridden, as in the
  [QA sweep's uninstall dry run](../evidence/2026-12-07-srx4100-qa-sweep-m3/raw/A2-uninstall-dry-run.txt).
- The dry run plans one stage: delete the three `jwicket*.py` application entries, then J-Wicket's
  files in `/var/db/jwicket` and `/var/db/scripts/jet`. Each `Stays:` line is recorded with its reason.
  The expected ones: `netconf ssh` (S8), present before the QA sweep's install; and `language python3`
  (S1), when it stays, with "other Python scripts rely on it" ([known risk 1](#known-risks)) or, after
  a commit by other means newer than the upgrade's, "sources disagree" (expected, per the direction
  guard in [PR #73](https://github.com/robertsonc/jwicket/pull/73)).
- `--apply` exits 0: the logs are fetched to the evidence directory under `/state`, the stage is
  committed, C12, C10 and C11 pass, the stage is confirmed, C13 finds no J-Wicket process, and the files
  are deleted.
- The compare with the pre-upgrade commit shows only the removal of the three application entries and,
  when the uninstall removed it, of `language python3`.
- `show extension-service status` has no J-Wicket entry, nothing answers on 9443, and veriexec is still
  `loaded active enforce`.
- The removal restores the baseline, as defined above.

**Stop:**
- a non-zero exit, or a failed check;
- a `Stays:` line other than the expected ones;
- the compare with the pre-upgrade commit shows anything else, a J-Wicket file is left, or 9443
  answers;
- the diff with the reference shows a difference outside step 0's residue list. The removal did not
  restore the baseline: record that as the result, not as a pass, and ask the owner before step 6b.

### Step 6b: Remove the earlier residue in one reviewed commit

- **Kind:** device write (one CLI commit), on the owner's go for step 6b, a go separate from step 6's
  and given after the owner has looked at step 6's result. When step 6 leaves none of the residue that
  step 0's review removes, 6b makes no commit, the record says so, and only the last **Pass** item below
  applies.
- **Passwords:** none expected: `jwicket`'s key at the CLI. Any password is typed by the owner.
- **Commit comments:** `Alpha Exit step 6b: remove earlier residue`, then `Alpha Exit step 6b: remove
  earlier residue confirmed`.
- **Rollback:** the commit is `commit confirmed 5`, so Junos rolls it back if it is left unconfirmed.
  After it is confirmed, `rollback 2` (the configuration before 6b's two commits) and a new `commit
  confirmed 5` restore the lines it deleted.

In one CLI session as `jwicket`, with only the deletions step 0's review removes and step 6 left (the
example has the three expected items, then a line for each lab account or class the review removes):

```
configure exclusive
run show system commit | no-more
(stop if a commit is pending)
delete system scripts language python3
delete system extensions extension-service application
delete system login user <ACCOUNT_TEMP>
delete system login user <account>
delete system login class <class>
show | compare | no-more
commit confirmed 5 comment "Alpha Exit step 6b: remove earlier residue"
```

The `application` line goes in only when the container holds nothing; a class only when no account that
stays names it. Check with `run show configuration system scripts | display set | no-more`, `run show
configuration system extensions | display set | no-more` and `run show configuration system login |
display set | match class | no-more`, then `commit comment "Alpha Exit step 6b: remove earlier residue
confirmed"` and `exit`. Then, on the desk, the `diff` of step 0's reference copy with `show
configuration | no-more` again. `delete system scripts language python3` ran on this device in the QA
sweep (A3); the other lines have not run here.

**Pass:**
- `show | compare` before the commit shows only the reviewed deletions.
- The commit is confirmed after the check.
- The diff with the reference then shows only the differences step 0's review keeps, each with its
  reason in the record's `Baseline differences kept` row.

**Stop:**
- a commit is pending at the start;
- `show | compare` shows anything else;
- the check after the commit differs from the review.

### Step 7: The record and the release notes

- **Kind:** off the device: the repository and the release page.

1. **The device record:** `docs/evidence/<date>-srx4100-alpha-exit/README.md` with its `raw/` files,
   redacted as the earlier records are: addresses, host name, serial, administrator and account names
   (`ACCOUNT_TEMP` among them), workstation and lab-server paths. No key, password, cookie or token.
   Each raw file's first line names the tag, the commit and the payload's first 16 hex.
2. **The Alpha Exit record:** `docs/releases/<tag>.alpha-exit.md`, copied from the
   [template](../releases/alpha-exit-template.md), with every field filled and the device record linked.
   Its `## Known limitations` section holds each item on one line, with absolute `https://` links or
   none, because step 7.3 copies it unchanged into the release notes.
3. **The release notes,** after both records are on `main` by a reviewed pull request: not by hand, but
   with `tools/release_record.py alpha-exit`
   ([Spec 006, section 11.6](../specs/006-installation.md#116-release-notes)), in the checkout of step 2,
   back on `main` and fetched:

   ```sh
   gh release view <tag> --repo robertsonc/jwicket --json body --jq .body > notes.md
   python3 tools/release_record.py alpha-exit --tag <tag> --repo robertsonc/jwicket --notes notes.md --record docs/releases/<tag>.alpha-exit.md --record-commit <commit> --out notes-alpha.md
   ```

   `<commit>` is a commit on `main` that holds the record. The tool checks with local `git` that the
   commit is on `origin/main` and holds the record, that the record names the tag and has a `## Known
   limitations` section with each item on one line and no relative link, and that the notes are the
   tag's and hold their Alpha Exit line once. It writes the notes with that line replaced by the
   record's link, pinned to the commit, and its known limitations, which link the device record, then
   prints the `gh release edit` command. It runs no `gh`: the owner reads `notes-alpha.md` and runs that
   command. That the notes of an immutable release can still be edited is **inferred** (Spec 006,
   section 11.6), and the owner confirms it under governance D14 before relying on this step. If they
   cannot be edited, step 7 stops: this plan names no other place for the links, because governance 2.6
   allows no other relaxation of Alpha Exit. Where they may go instead is then a decision row of the
   owner's in [governance 2.5](../governance.md#25-decisions-pending), outside this plan.
4. **The owner's Alpha Exit decision:** the record's decision line, in the owner's words, with the
   date. It is not entered in the gate log or the matrix, and it says that the dev6 decision does not
   cover it.

**Pass:**
- every template field is filled from the evidence;
- each result of steps 0 to 6b links its raw file, and the owner has checked it against this plan and
  marked it owner-verified with the date;
- `alpha-exit` accepts the record and the notes, and the published notes of `<tag>` then link the Alpha
  Exit record and, through its known limitations, the device record, and carry those limitations.

**Stop:** a field cannot be filled from the evidence, a step's result is missing, `alpha-exit` refuses
the record or the notes, or the notes cannot carry the links. Then no Alpha Exit decision is recorded for
the candidate, and no other place for the links is used until the owner's decision row names one.

## Known risks

1. **`language python3` may stay at removal.** The QA sweep's M3 install added it, so the receipt counts
   it as J-Wicket's. The uninstaller still keeps it while any other `*.py` file is listed in a script
   directory ([Spec 006, 7.9](../specs/006-installation.md#79-uninstall-inverse-and-ownership)). The
   installer's `other_python` check does not skip symbolic links, and every listing of
   `/var/db/scripts/jet` on this device shows Junos's own link `bps_device_monitor.py`
   ([Q-INST-06 snapshot](../evidence/2026-12-07-srx4100-installer-q-inst-06/raw/snap-3-after-uninstall.txt)).
   So step 6 is expected to keep the statement, with "other Python scripts rely on it" (**inferred** from
   the code: no uninstall on this device has reached the rule, because each earlier one kept the
   statement as present before its install). The QA sweep calls it set by hand before the first
   install; whether the state before J-Wicket had it, step 0's reference shows. When it lacked it, step
   0's residue list names it, and step 6b removes it, as the QA sweep's A3 commit did.
2. **The empty `application` container.** After each earlier uninstall the line `set system extensions
   extension-service application` remained, with nothing under it
   ([Q-INST-06 snapshot](../evidence/2026-12-07-srx4100-installer-q-inst-06/raw/snap-3-after-uninstall.txt);
   the [QA sweep's diff](../evidence/2026-12-07-srx4100-qa-sweep-m3/raw/C4-config-before-after.diff),
   line 4). Whether the uninstaller's deletions leave it, or it was there before those installs, is
   **unknown**; whether it was there before J-Wicket, step 0's reference shows. When it was not, step
   0's residue list names it, and step 6b removes it when it holds nothing.
3. **The certificate is kept.** An upgrade keeps the TLS pair only when the receipt names the same
   listen address, both files keep their owner and mode, `tls.crt` still matches the receipt, and its
   notAfter is more than 14 days away
   ([Spec 006, 7.5](../specs/006-installation.md#75-files-the-directory-and-the-daemons-account)). The
   QA sweep's certificate, made on 2026-12-07 for 90 days, is expected to be kept, so step 5's pin is
   the fingerprint step 3 prints, expected to be the QA sweep's. A new pair is allowed only as step 3's
   **Pass** list says.
4. **J-Web on the same address receives J-Wicket's cookie.** Cookies are not isolated by port
   ([architecture, gap 8](../architecture.md#15-known-gaps-in-the-current-code)): under TLS, where the
   cookie is `Secure`, a browser signed in to J-Wicket sends its cookie to any HTTPS service on the same
   host name, and J-Web answers on this management address. This run uses no browser (step 5's tool
   sends the cookie only to J-Wicket) and does not test what J-Web does with the cookie. The record lists
   it under its known limitations, for the testers.
5. **Commits by other means and the history.** When a commit by anyone but the installer is newer than
   the installer's own, the history credits nothing, and the shared statements S1, S8 and S9 stay with
   "sources disagree" whatever the receipt says: expected, per the direction guard in
   [PR #73](https://github.com/robertsonc/jwicket/pull/73). At step 3 that is the temporary account's
   commit, if it came after the dev6 upgrade; the workstation receipt then decides alone which
   application entries are J-Wicket's. At step 6 it would be any
   commit between steps 3 and 6, Junos's own rollback of an unconfirmed stage included. Either way the
   statements concerned are in step 0's residue list.

## Not covered

- **HA:** chassis cluster, Multinode High Availability and dual routing engines stay refused (R-CLUSTER,
  R-MNHA, R-DUAL-RE) and are not tested.
- **Writes:** J-Wicket has no configuration write. The only device changes are the installer's, step
  6b's and the restarts.
- **Other platforms and releases,** the SRX380 and any vSRX among them. The owner's dev6 decision for a
  standalone vSRX is a separate decision, for another candidate and setup.
- **Other topologies:** a listener in a revenue zone (the rest of
  [Q-NET-01](../governance.md#q-net-01-reachability-through-fxp0-and-a-revenue-zone)), and the SSH
  tunnel (governance D27).
- **Other trust profiles:** a CA-issued certificate; RADIUS or TACACS+ accounts (Q-AUTH-02); the SSH-key
  case and the rest of Q-AUTH-01; other login classes (Q-AUTH-03).
- **J-Web:** this run neither uses nor changes it, and does not test what it does with J-Wicket's
  cookie.
- A fresh install (the owner chose an upgrade), an upgrade from any build but dev6, a failed upgrade's
  revert, the other install methods (M1, M2, M4 to M6), a reboot (Q-RT-04), and load (Q-LOAD-01 to
  Q-LOAD-03).

## Alpha Exit bullets and the steps that meet them

Each row is one bullet of [Alpha Exit](../governance.md#alpha-exit), in order.

| Alpha Exit bullet | Steps | Pass | Stop |
| --- | --- | --- | --- |
| 1. "Name the candidate tag and digest, one standalone SRX platform and exact Junos release, and the tested state, access and authentication setup. Verify the exact distributed artifact's signature or release attestation and digest before installation." | [Preconditions](#preconditions) 1 and 2; [step 0](#step-0-pre-flight-snapshot); [step 1](#step-1-baseline-snapshot); [step 2](#step-2-check-the-artifacts-and-build-the-image); [step 3](#step-3-upgrade-dev6-to-the-candidate-by-m3)'s dry run | The decision row names each item, the upgrade from dev6 by M3 among them; steps 0 and 1 show a standalone SRX4100 on `25.2R1-S1.4` with veriexec enforcing and dev6 running from the receipted M3 install; every attestation, record and digest check of step 2 passes, and so does the container context's; step 3's dry run shows P-C passed and a `Bundle` line with step 2's digest and payload | An item missing from the decision row; any **Stop** of steps 0 to 2; a step 3 `Bundle` line that differs from step 2's values |
| 2. "On that setup, install the candidate by its documented procedure, verify startup and recovery after a daemon restart, and verify the documented removal or rollback restores the baseline." | [Step 3](#step-3-upgrade-dev6-to-the-candidate-by-m3); [step 4](#step-4-restart-recovery); [step 6](#step-6-uninstall-by-m3-and-compare-with-the-state-before-j-wicket); [step 6b](#step-6b-remove-the-earlier-residue-in-one-reviewed-commit) | Step 3 exits 0 with C2 to C8, C10 and C11 passed and only the planned change; step 4 gives one new start line with the candidate's payload, then C8 200 with the same version and build; step 6 exits 0, and its diff with the state before J-Wicket shows only step 0's residue list; after step 6b, only the differences the owner's review keeps, each with its reason | Any **Stop** of steps 3, 4, 6 and 6b; a difference from the state before J-Wicket outside step 0's residue list ([known risks](#known-risks) 1 and 2) |
| 3. "Use a restricted Junos operator to verify sign-in, an allowed read, a denied read, and sign-out over private, verified access. Keep the release read-only. Keep existing installer refusals for HA and other unsupported devices. A different release, topology, or trust profile is outside the alpha claim unless it gets its own evidence and explicit approval." | [Step 5](#step-5-a-restricted-operator-over-verified-tls); [step 3](#step-3-upgrade-dev6-to-the-candidate-by-m3)'s dry run; [Not covered](#not-covered) | Step 5's **Pass** list; only R-MODEL and R-MANAGED overridden in steps 3 and 6; no J-Wicket configuration write in any step; the record's exclusions name the releases, topologies and trust profiles not covered | Any **Stop** of step 5; any other override; any HA refusal shown |
| 4. "Link the device record and known limitations in the release notes (after publication, with `tools/release_record.py alpha-exit`; [Spec 006, section 11.6](../specs/006-installation.md#116-release-notes)). Record the owner's Alpha Exit decision separately; do not mark a gate or matrix cell passed based on this decision." | [Step 7](#step-7-the-record-and-the-release-notes) | The device record and the Alpha Exit record are on `main`; `tools/release_record.py alpha-exit` accepts the record, and the published notes link the Alpha Exit record and, through its known limitations, the device record, and carry those limitations; the owner's dated decision line is in the record; no gate or matrix cell is marked | Any **Stop** of step 7 |
