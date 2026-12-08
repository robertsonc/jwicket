# SRX4100: QA sweep: remove J-Wicket, then a fresh install of v0.1.0.dev5 from the M3 container

**Status: run 2026-12-07: passed, with one workaround ([record](../evidence/2026-12-07-srx4100-qa-sweep-m3/README.md)).** The owner asked for it in chat: "let's do a complete full QA sweep.
1. Remove all of J-Wicket and all references from the SRX 2. In a sandbox container perform a
complete installer based install against the lab SRX". The scope answers were given the same day:
remove the 9443 filter, the installer account and `language python3`, and keep the lab sign-in
accounts; the released dev5 wheel; Docker on the lab server. Results are owner-verified
([ADR 0017](../adr/0017-sole-maintainer-interim.md)), never certified.

## What and why

- **Device:** the lab SRX4100, Junos `25.2R1-S1.4`, with J-Wicket `v0.1.0.dev5` running after the
  [upgrade record](../evidence/2026-12-07-srx4100-dev5-upgrade/README.md)'s run 3.
- **Purpose:**
  - **Removal, end to end:** the uninstaller on hardware, plus the clean-up steps the installers leave
    to people: accounts, the state directory, shared statements present before the install, and a
    lab filter.
  - **M3 on a device, for the first time:** the container image built from the released dev5 wheel
    ([deploy/container/README.md](../../deploy/container/README.md)), run with Docker on the lab
    server, as a fresh install on a device with no J-Wicket.
  - **The fresh path from a device without `language python3`:** the installer's diagnostics stage
    adds it.

## Method

**Part A: removal, by Claude Code from the desk, as `jwicket`.** A once-a-second ping to the
management address runs throughout.
1. A read-only snapshot, and every configuration line that names J-Wicket.
2. `jwicket-install uninstall` from the released dev5 wheel, with the workstation receipts of the
   earlier runs, as a dry run and then with `--apply`. Claude Code types the host name and `lab only`
   at its prompts on the owner's instruction, as in the earlier runs.
3. One CLI commit as `jwicket`, `commit confirmed 5`, then confirmed after a check:
   - `delete interfaces fxp0 unit 0 family inet filter input JWICKET-9443-LAB`;
   - `delete firewall family inet filter JWICKET-9443-LAB`;
   - `delete system scripts language python3`.
4. A read-only check: no J-Wicket application entry, filter or `language python3` remains. The only
   lines naming J-Wicket are the lab sign-in accounts and their class (written `ACCOUNT_*` and
   `CLASS_RW` in the record) and the installing account `jwicket`. No J-Wicket file is left in `/var/db/scripts/jet` or
   `/var/db/jwicket`.

**Part B: the install guide's prerequisites, without root.** The installers never touch accounts and
never make or remove `/var/db/jwicket` ([install guide](../install.md#the-state-directory-once-as-root)).
The plan first deleted and re-created both. The directory needs root's password, and Claude Code
does not type passwords, so the owner chose on 2026-12-07 to keep both. The account alone does not
need root: another super-user login, with its own key on the lab server, could delete it and create it
again with the same uid, which then still owns the directory. After Part A, the account `jwicket` and an
empty `/var/db/jwicket` are what the install guide's prerequisites leave, so the device is in the
state a fresh install starts from.
1. One CLI commit as `jwicket`, `commit confirmed 5`, then confirmed after a login with the new key
   from the lab server: add a new ed25519 key, made on the lab server for this run, to `jwicket`.
   The desk key stays, for the read-only snapshots.
2. Check: only the kept accounts and class name J-Wicket, and `/var/db/jwicket` is empty.

Not covered as a result: root's one-time directory step, and deleting the account.

**Part C: the M3 install, on the lab server.**
1. On the desk: `make container-context TAG=v0.1.0.dev5 REPO=robertsonc/jwicket` (P-A attestation
   check). Copy `deploy/container` to the lab server and `docker build` there. The base image is
   pulled by its pinned digest, and the dependencies from PyPI by hash.
2. On the lab server: one `ssh` to the device, comparing the host key's SHA-256 with the earlier
   records' `SHA256:xpfD0CMrAB/…`, into a known-hosts file that holds only that key; a private
   `/state` directory; an SSH agent that holds only the new key, for 2 hours. The guide's
   `ssh-add -c` is left out: it needs `ssh-askpass`, and the lab server has no display.
3. The guide's `docker run` (`--cap-drop ALL`, `no-new-privileges`, `--read-only`, `--tmpfs /tmp`,
   the `/state`, `known_hosts` and agent mounts): `install --release v0.1.0.dev5 --host <mgmt>
   --user jwicket --access tls --listen-address <mgmt> --lab-hardware --ack-managed`, a dry run, then
   `--apply`. Claude Code types the gate on the owner's instruction.
4. After: a snapshot, J-Wicket's start line, HTTPS to 9443 with the certificate pinned, and
   `GET /api/session`.

## Pass

- **Part A:** the uninstall exits 0, and the step 4 check holds.
- **Part B:** the commit is confirmed, the new key logs in from the lab server, and the step 2 check
  holds.
- **Part C:**
  - the image builds;
  - the dry run plans a fresh install that adds `language python3`;
  - the apply exits 0 with every stage confirmed after its checks;
  - J-Wicket runs `0.1.0.dev5` with the release's payload;
  - the configuration differs from before Part C only by the install's statements.
- **Throughout:** the alarms stay at the two license alarms (each commit clears and re-raises them),
  and the manager's connection stays up.

## Stop

Stop, let Junos roll back any unconfirmed commit, record the result and ask the owner before
anything else if any of these happens:
- a refusal or change outside the plan;
- a failed check;
- a non-zero exit;
- an alarm beyond the two license alarms;
- the manager's connection drops.

## Not covered

- Other methods (M1 on a workstation was covered before; M2 and M4 to M6 are not).
- Upgrade and downgrade, `--access tunnel`, and any vSRX.
- Sign-in with the kept accounts: the owner can run the sign-in matrix afterwards.

## Evidence

`docs/evidence/2026-12-07-srx4100-qa-sweep-m3/`, redacted as before: addresses, host name, serial,
admin and account names, workstation and lab-server paths. No key, password or token is recorded.
