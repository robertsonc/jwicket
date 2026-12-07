# SRX4100 dev4: JET status replies and installer check C13, 2026-11-30 and 2026-12-06

**Result: owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)), not certified.** On one lab SRX4100 the fixed workstation installer uninstalled and reinstalled dev4 twice. Every health check passed, and C13 recorded Junos's own reply. This counts toward Q-INST-06 only as owner-verified lab evidence; it certifies nothing and passes no gate.

## Setup

- Device: physical lab SRX4100, Junos `25.2R1-S1.4`, managed by a cloud manager over outbound SSH (`R-MANAGED`, acknowledged with `--ack-managed`). Addresses, serial, host name and admin account names are redacted in `raw/`.
- Release: [v0.1.0.dev4](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev4), on-box bundle SHA-256 `d70416f6d2e0b5102dd34682dc0706ab6e5270ba686eadad126e690be4ef979e`, provenance P-A passed.
- Installer: workstation M1 from branch `fix/installer-c13-fail-closed`: `main` at `a0a5d20` (including PR 39) plus the C13 fix in the same change as this record. PyEZ 2.8.3, Python 3.9 on macOS.
- Account: the dedicated non-root `super-user` installer account, with an SSH key file.
- Gate: on 2026-12-06 the owner told Claude Code in chat to run the runs below and answer the lab gate. Claude Code typed the host name and then `lab only` at the installer's prompts. Each `apply.txt` says so in its first line, and the [review queue](../../governance.md#26-interim-sole-maintainer) asks whether that counts as the operator's confirmation.

## What Junos replies (2026-11-30, `raw/01-*` to `raw/04-*`)

The native `jet-application-status` RPC fails with `syntax error` on this release, so the installer reads the CLI command `show extension-service status jwicket.py` (PR 39).

| State | Reply | C13 reads it as |
| --- | --- | --- |
| Running | `<jet-script-results>` with `<name>jwicket</name>` and `<process-id>` | running |
| Configured, process exited (just stopped) | error `Application: 'jwicket' has already exited` | not running |
| Junos respawned it (3 s after a stop, `daemonize` + `respawn-on-normal-exit`) | running, new PID | running |
| Name not configured | error `invalid script name: <file>` | not running only for `jwicket.py` |
| Another app's exit (`jwicket_probe`) | `Application: 'jwicket_probe' has already exited` | unknown |

## The C13 defect and the fix

C13 is the uninstall check that J-Wicket no longer runs before its files are deleted. Before the fix, any reply without a process ID counted as "not running", so a refused read, an unparsed reply or another app's status let the uninstaller delete the files of a process that might still run. Now `health.process_state` returns running, not running or unknown. Only the three replies above count as not running, and C13 needs two such reads 10 s apart. A running process gets one stop request first. Anything unknown keeps the files and exits 8 (incomplete). The workstation and on-box installers behave the same, and C13 now prints its pass line with both replies.

## Runs on 2026-12-06 (device clock about 33 minutes fast)

| Run | `raw/` | Result |
| --- | --- | --- |
| Uninstall 1 | `2026-12-06-uninstall/` | The first attempt stopped before the device: the workstation venv had been damaged by a temp-directory cleanup (`apply-attempt1-no-pyez.txt`). Rebuilt from `requirements-install.txt` with hashes. Then exit 0: C10, C11 and C12 passed; C13 passed without a stop request; files removed; `/var/db/jwicket` left empty for root to remove |
| Install 1 | `2026-12-06-install-1/` | Preview exit 0, apply exit 0: C2 to C8, C10 and C11 passed; C7 same PID at both reads; C8 HTTPS 200 with the pinned certificate |
| Uninstall 2 | `2026-12-06-uninstall-2/` | Exit 0, with the C13 pass line: `invalid script name: jwicket.py` at both reads |
| Install 2 | `2026-12-06-install-2/` | Exit 0, all checks passed; dev4 left running |

**Junos stops J-Wicket itself on uninstall.** Removing the `jwicket.py` stanza made `jlaunchd` send signal 15 to the process, which exited normally within 2 s of the commit and was not respawned (`2026-12-06-uninstall/device-messages-excerpt.txt`). C13 therefore never had to send a stop request.

**C13's reply in the uninstall state** (file still present, stanza removed) is `invalid script name: jwicket.py`, raised by PyEZ as an RPC error. Before this run it was unknown. `tests/test_install_process_state.py` now asserts it.

## Not covered

- An uninstall where C13 finds J-Wicket still running and stops it, or reads an unknown reply: covered by fakes only.
- Sign-in, the restricted-operator allowed and denied reads, and sign-out over the new listener (deploy-lab step 6), and Q-AUTH-01, Q-TLS-01 and Q-RT-02.
- The management-network restriction on TCP 9443: unchanged from the earlier dev4 install, not re-tested.
- Any other platform or release, or the on-box op-script method on the device.
