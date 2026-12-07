# SRX4100 installer runs toward Q-INST-06 (re-run, failure and revert, uninstall, port check)

**Status: run on 2026-12-07 with the owner's go; every step ended as expected. Record: [evidence/2026-12-07-srx4100-installer-q-inst-06](../evidence/2026-12-07-srx4100-installer-q-inst-06/README.md).** The plan below is as approved. These are the steps of [Q-INST-06](../governance.md#q-inst-06-end-to-end-per-method) that the lab SRX4100 can cover today with the workstation installer (M1) and no new accounts. They follow the [dev4 install and uninstall runs](../evidence/2026-11-30-srx4100-dev4-status-replies/README.md) of 2026-12-06. Results will be owner-verified ([ADR 0017](../adr/0017-sole-maintainer-interim.md)), never certified.

## Scope

| Step | What it shows | Device change |
| --- | --- | --- |
| 1. Idempotent re-run | Same release and options on a running install: "Nothing to change", read-only checks only (SC-14) | None expected |
| 2. `tunnel` dry run | The plan the installer renders for `--access tunnel` on this device, without applying it | None (no `--apply`) |
| 3. Uninstall | The normal uninstall, now with the status fallback sent through PyEZ `execute()` with an explicit timeout ([#53](https://github.com/robertsonc/jwicket/pull/53)) | Yes: J-Wicket's stanzas and files removed, through the installer's confirmed commits |
| 4. Induced failure and revert | Install with `--listen-address 192.0.2.10`, an address on no interface. Expected: J-Wicket cannot bind, the health check fails, the installer does not confirm, Junos rolls back after 5 minutes, and the revert stage removes what this run's earlier confirmed stages added | Yes, then rolled back and reverted; the device should end as after step 3 |
| 5. Reinstall | The normal TLS install on the management address, as on 2026-12-06 | Yes: back to dev4 running, as before step 3 |
| 6. Port 9443 from the data plane | From the lab server's containers in zones `inet-sim-1` and `inet-sim-2`, TCP 9443 to the SRX's gateway address in each zone and to its management address. Expected: no connection. From the desk on the management network: HTTPS 200 | None (connection attempts only) |

**Out of scope:**
- Sign-in, restricted reads and sign-out: no operator accounts exist.
- Upgrade: no second pre-release is tagged.
- An uninstall that finds J-Wicket still running: Junos stops the process when its stanza goes, so this path is reachable only with fakes.
- The other install methods, and any vSRX.

## Setup

- **Release:** `v0.1.0.dev4`, provenance P-A through `gh`.
- **Installer:** M1 from branch `fix/installer-group1` ([#53](https://github.com/robertsonc/jwicket/pull/53)), in the existing workstation venv (PyEZ 2.8.3, Python 3.9).
- **Account:** `jwicket`, the super-user-class key account, as on 2026-12-06.
- **Common options:** `--lab-hardware`, and `--ack-managed` for the Security Director Cloud outbound-SSH client.
- **Gate:** the installer asks for the device's host name and then `lab only`. As on 2026-12-06, Claude Code types them on the owner's instruction in chat. Each `apply.txt` says so in its first line. Whether an agent-typed gate counts as the operator's confirmation is still in the [review queue](../governance.md#26-interim-sole-maintainer).

## Checks before, between and after

**Before step 1, and after steps 3, 4 and 5:**
- commit history (`show system commit`);
- `show configuration system extensions | display set` and `show configuration system scripts | display set`;
- file listings of `/var/db/scripts/jet` and `/var/db/jwicket`;
- alarms;
- the Security Director Cloud outbound-SSH connection;
- HTTPS to J-Wicket on 9443.

**Throughout:** a ping to the management address every second.

**After step 4:** the configuration compared with the state after step 3 (`show | compare rollback N`). It must be empty, apart from what the installer reports keeping as shared.

## Stop and ask the owner

- The installer exits other than as expected, at any step but 4.
- At step 4: anything other than a failed health check, rollback and revert.
- The configuration after step 4 differs from the state after step 3.
- The Security Director Cloud connection drops and does not return within 2 minutes.
- The ping loses more than 5 in a row.
- J-Wicket does not answer after step 5.
- Any alarm beyond the two license alarms. Those clear and return on every commit.

**Rollback:** each installer commit is `commit confirmed`, so Junos rolls back on its own if a run dies. A manual `rollback` to the commit before step 3 restores the starting configuration. The serial console is Avocent port 1 and needs a session the owner has signed in.

## Evidence

The record goes to `docs/evidence/2026-12-07-srx4100-installer-q-inst-06/`, redacted as before: management address, host name, serial and admin names. Each step keeps its installer transcript and receipt, and the before and after checks.
