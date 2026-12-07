# SRX4100: upgrade J-Wicket from v0.1.0.dev4 to v0.1.0.dev5 with the released M1 installer

**Status: passed on the third run, 2026-12-07** ([record](../evidence/2026-12-07-srx4100-dev5-upgrade/README.md#run-3-the-upgrade-passes)). Run 1, with the released installer, and run 2, with the restart fix only, failed safely at C4 ([run 1](../evidence/2026-12-07-srx4100-dev5-upgrade/README.md), [run 2](../evidence/2026-12-07-srx4100-dev5-upgrade/README.md#re-run-with-the-restart-fix)). Runs 2 and 3 used the installer from source, not the released wheel.
The runtime stage's checksum commit did not restart J-Wicket, check C4 failed, and Junos rolled the
stage back. The owner approved the run in chat ("Device check: install it on the srx"). Results are
owner-verified ([ADR 0017](../adr/0017-sole-maintainer-interim.md)), never certified.

## What and why

- **Device:** the lab SRX4100, Junos `25.2R1-S1.4`, J-Wicket `v0.1.0.dev4` running with TLS on the
  management address, port 9443, backend `netconf`, as reinstalled on 2026-12-07
  ([record](../evidence/2026-12-07-srx4100-installer-q-inst-06/README.md)).
- **Release:** `v0.1.0.dev5`, published by the release workflow. Its assets are checked against the
  release's own attestation (P-A) before use.
- **Installer:** the released workstation installer (M1): the dev5 wheel, installed with its
  hash-pinned requirements in a new virtual environment. This is the first run of an installer from a
  published wheel rather than from a source checkout.
- **Account:** `jwicket`, the dedicated super-user-class installer account, with its SSH key.
- **Purpose:**
  - [Q-INST-06](../governance.md#q-inst-06-end-to-end-per-method)'s "upgrade to a second
    pre-release", owner-verified, on hardware: a different bundle replaces the running one.
  - The release's new `DEVICE_STATUS` and its installer fixes on the device: the status-read
    fallback (C7), check C4's normal path, and the sign-in account printout.

## Method

1. **Before:** a read-only snapshot as `jwicket`:
   - the commit history;
   - the J-Wicket configuration subtrees;
   - the file listings of `/var/db/scripts/jet` and `/var/db/jwicket`;
   - alarms and the manager's outbound-SSH connection;
   - HTTPS to 9443.

   A once-a-second ping to the management address runs from before step 2 until after step 3.
2. **Dry run:** `jwicket-install install --release v0.1.0.dev5 --host <mgmt> --user jwicket
   --identity-file <key> --access tls --listen-address <mgmt> --lab-hardware --ack-managed`. Read the
   plan. It must change only:
   - the bundle file;
   - the checksum and arguments of J-Wicket's extension-service entry;
   - anything else the installer names as part of an upgrade.
3. **Apply:** the same command with `--apply`. On the owner's instruction, Claude Code types the host
   name and `lab only` at the installer's gate, as in the earlier runs.
4. **After:**
   - the same snapshot;
   - `show configuration | compare rollback <n>` against the owner's last commit before the run;
   - J-Wicket's start log line, which carries the version and payload SHA-256;
   - HTTPS to 9443 with the certificate pinned.

## Pass

- The dry run plans an upgrade and nothing outside it.
- The apply exits 0, and every stage is confirmed after its checks pass (C2 to C8, C10, C11).
- J-Wicket runs `0.1.0.dev5`: its start line names that version and the release's payload SHA-256.
- The configuration differs from before only by the upgrade's statements.
- Alarms stay at the two license alarms (each commit clears and re-raises them), and the manager's
  connection stays up.

## Stop

Stop, let Junos roll back any unconfirmed stage, record the result and ask the owner before anything
else if any of these happens:
- the dry run shows a refusal, or a change outside the upgrade;
- a stage fails a check;
- the apply exits non-zero;
- an alarm beyond the two license alarms appears;
- the manager's connection drops.

## Not covered

- C4's fast failure on a startup refusal: only an induced failure exercises it.
- Downgrade, uninstall of dev5, the other methods (M2 to M6), and any vSRX.
- Sign-in: J-Wicket's sign-in code is unchanged since dev4. The owner can re-run the sign-in matrix
  with the new pin if the certificate changes.

## Evidence

The record goes to `docs/evidence/2026-12-07-srx4100-dev5-upgrade/`. It is redacted as before:
addresses, host name, serial and admin names.
