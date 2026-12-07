# SRX4100: upgrade from v0.1.0.dev4 to v0.1.0.dev5 with the released M1 installer, 2026-12-07

**Result: failed safely, owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)), not certified.** The released dev5 workstation installer (M1) planned the upgrade correctly and confirmed its diagnostics stage. Its runtime stage committed the new `jwicket.py` checksum, but J-Wicket did not restart: check C4 saw no new start line in 90 s. The installer did not confirm the stage. It put the old `jwicket.py` back before the deadline, Junos rolled the commit back, and the installer exited 5. The dev4 daemon ran throughout and kept answering. The cause is a wrong assumption in [Spec 006, 9.4](../../specs/006-installation.md#94-upgrade): on this device a commit that changes only the app's checksum does not restart the app. The [run plan](../../test-plans/srx4100-dev5-upgrade.md)'s stop rule applied: this record is written, and nothing else is done on the device until the owner decides.

## Setup

- **Device:** the lab SRX4100 of the [earlier runs](../2026-12-07-srx4100-installer-q-inst-06/README.md), Junos `25.2R1-S1.4`, managed by a cloud manager over outbound SSH (`--ack-managed`). Its clock runs about 33.5 minutes fast: device times in `raw/` are about that much later than the desk's UTC times below. J-Wicket's own log writes the device clock in UTC.
- **Starting state:** `v0.1.0.dev4` running since the reinstall of 2026-12-07 (process 94837, start line at 20:02:16 in J-Wicket's log), TLS on the management address, port 9443, backend `netconf`. The owner's commit at 14:30:56 device time was the last before the run (`raw/snap-0-before.txt`).
- **Release:** [v0.1.0.dev5](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev5), on-box bundle SHA-256 `93ec3170a50c…`, payload `335c6ab81117…`. Provenance P-A passed (`gh release verify-asset`).
- **Installer:** M1 from the released dev5 wheel, installed with its hash-pinned requirements in a new virtual environment. This was the first run of an installer from a published wheel.
- **Command:** `jwicket-install install --release v0.1.0.dev5 --host LAB_MGMT_IP --user jwicket --identity-file <key> --access tls --listen-address LAB_MGMT_IP --lab-hardware --ack-managed`, then the same with `--apply`.
- **Gate:** the owner approved the run in chat ("Device check: install it on the srx"). On that instruction Claude Code typed the host name and then `lab only` at the installer's prompts. The [review queue](../../governance.md#26-interim-sole-maintainer) still asks whether an agent-typed gate counts as the operator's confirmation.

## Results (desk UTC)

| Step | Time | Exit | Result |
| --- | --- | --- | --- |
| 1. Before | 21:51:19 | n/a | Snapshot: dev4 checksums on all three app files, 2 license alarms, the manager's connection ESTABLISHED, HTTPS 200 |
| 2. Dry run | 21:51 | 0 | Plan as expected: the three new checksums (diagnostics stage, then runtime stage), the bundle staged as `jwicket-next.py`, the old `jwicket.py` backed up as `jwicket-prev.py`, and both deleted at the end. Settings file, TLS pair and state directory kept. Refusals R-MODEL and R-MANAGED, overridden by `--lab-hardware` and `--ack-managed` |
| 3. Apply, diagnostics stage | about 21:52:30 | n/a | Committed at 16:26:04 device time. C2 (self-test, version `0.1.0.dev5`), C3, C10 and C11 passed. Confirmed at 16:26:10 |
| 3. Apply, runtime stage | about 21:52:40 to 21:58 | 5 | Committed at 16:26:15. **C4 failed: "no new start line yet (after 90 s)".** Not confirmed. The installer copied `jwicket-prev.py` back onto `jwicket.py` (file time 16:27). Junos rolled the commit back at 16:31:33 to 16:31:36 (`UI_COMMIT_NOT_CONFIRMED ... automatic rollback complete`; commit 0 "by root via other") |
| 4. After | 21:58:28 and 22:02:09 | n/a | `raw/snap-3-after-failure.txt` and `raw/4-after-reads.txt`: see below |

**After the run:**
- J-Wicket is still dev4: the same process 94837, and the newest start line in its log is still dev4's from 20:02:16. HTTPS to 9443 returned 200.
- `show configuration | compare rollback 4`, against the owner's commit before the run, shows only the diagnostics stage: the `jwicket_probe.py` and `jwicket_selftest.py` checksums are dev5's. `jwicket.py`'s checksum is dev4's again and matches the restored file.
- In `/var/db/scripts/jet`: `jwicket.py` is dev4 (2,763,907 bytes); `jwicket_probe.py` and `jwicket_selftest.py` are dev5 (2,784,896 bytes), matching their committed checksums. `jwicket-next.py` (dev5) and `jwicket-prev.py` (dev4) are still there.
- In `/var/db/jwicket` the settings file, TLS pair and audit log are unchanged. Only the self-test and probe result files and `jwicket.log` were written. The certificate's SHA-256 fingerprint is still `EE:45:82:62:…`.

**Throughout:**
- A ping from the desk to the management address, once a second from about 21:51:40 (before the apply) until about 22:00:30 (after step 4), lost 0 of 530. Median 0.94 ms, 95th percentile 13.4 ms, maximum 30.7 ms (`raw/ping-mgmt.raw.txt`).
- The manager's outbound-SSH connection stayed ESTABLISHED.
- The commits cleared the two license alarms, as every commit does. At 16:32:06 device time both were back, and no other alarm was raised.

## Findings

1. **A commit that changes only the app's checksum does not restart it on this device.** The runtime commit at 16:26:15 changed one statement, `checksum sha-256` of `jwicket.py`. The device log shows no extension-service line for `jwicket.py` after it (it does show the self-test and probe that the installer started). The dev4 process 94837 ran on, and J-Wicket wrote no start line. [Spec 006, 9.4](../../specs/006-installation.md#94-upgrade) step 4 assumes the opposite: "a change to the app's statements restarts it, **verified**, spike T6". Spike T6 ran on vSRX and recorded only that "committing a change to the app's configuration restarted it" ([charter](../../charter.md)), not which statement. As built, the upgrade path cannot pass on this device. The fix must restart the app explicitly after the checksum commit, inside the confirm window, and that needs a device test first. `request extension-service restart-daemonize-app` exists from Junos 23.2R1, but its behaviour is unverified. This also answers part of [Q-INST-03](../../governance.md#q-inst-03-confirmed-commit-lifecycle-of-a-jet-app): rolling back a checksum-only runtime stage neither restarted nor stopped the running daemon.
2. **The failure path kept the service up and the device consistent.** The commit-confirmed design worked as intended. The daemon was never stopped, so J-Wicket kept answering with no gap in service. The installer restored `jwicket.py` before Junos's deadline, so after the rollback the committed checksum matches the file on disk. A later restart of the app, by a crash or a reboot, would therefore start dev4 cleanly.
3. **The confirmed diagnostics stage stays at dev5**, as [Spec 006, 9.4](../../specs/006-installation.md#94-upgrade) step 6 allows ("at worst new diagnostic copies with confirmed checksums"). The installer said so in its last line. The probe and self-test copies match their committed checksums, so the device is consistent. The revert line is misleading for an upgrade: "the revert stage removes what this run's confirmed stages added: diagnostics" is printed, but an upgrade's diagnostics stage changed statements rather than adding them, and nothing was removed.
4. **Two staging files were left behind**, about 2.7 MB each: `jwicket-next.py` (dev5) and `jwicket-prev.py` (dev4). The plan deletes them only after a confirmed runtime stage. Neither the failure path nor its output names them. A later run reuses both names, so they do no harm, but the failure path should delete them or say they remain.
5. **The `--lab-hardware` warning is stale.** It still says "this installer has run on no hardware". `DEVICE_STATUS`, printed first, says M1 has run on one SRX4100. The text belongs in the next pre-release.

## Not covered

- **The rest of the upgrade's checks:** C5 to C8 never ran, because C4 failed first. They include the status-read fallback (C7) and HTTPS with the pinned certificate (C8). So did the sign-in account printout. None of these ran with dev5.
- **C4's fast failure on a startup refusal:** dev5 never started, so there was no refusal.
- **Downgrade, uninstall of dev5, the other methods (M2 to M6), and any vSRX.**

## Device state and clean-up

Nothing was changed after the run. The device runs dev4 and is consistent. Two owner decisions are open: whether to delete the two staging files, and when to re-run the upgrade with a fixed installer.

## `raw/`

| File | What it is |
| --- | --- |
| `2-dry-run.txt`, `3-apply.txt` | The installer's full output, through the expect driver, with the driver's note in the first line |
| `snap-0-before.txt`, `snap-3-after-failure.txt` | Read-only snapshots: commit history, the touched configuration subtrees, file listings of `/var/db/scripts/jet` and `/var/db/jwicket`, alarms, the manager's connection, HTTPS to 9443 |
| `4-after-reads.txt` | The commit history, `compare rollback 4`, the app's status and process, J-Wicket's start lines, and the device log's commit and extension-service lines for the run |
| `ping-mgmt.raw.txt` | The ping from the desk (stopped after step 4, so it has no summary line) |

**Redactions:**

| Placeholder | Stands for |
| --- | --- |
| `LAB_MGMT_IP` | The management address |
| `LAB_SERVER_IP` | The lab server's address |
| `DESK_IP` | The desk's address |
| `MANAGER_IP`, `DEVICE_MANAGER_SRC_IP` | The manager's address and the device's source address toward it |
| `SERIAL` | The device's serial number |
| `LAB_HOSTNAME` | The device's host name |
| `ACCOUNT_ROOT` | A lab operator account |
| `ADMIN_A`, `ADMIN_B`, `ADMIN_C` | Admin account names |
| `SCRATCH`, `~` | Workstation paths |
