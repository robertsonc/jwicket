# SRX4100 installer runs toward Q-INST-06: re-run, failure and revert, uninstall, port 9443, 2026-12-07

**Result: owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)), not certified.** On one lab SRX4100 the workstation installer (M1) ran the six steps of the [run plan](../../test-plans/srx4100-installer-q-inst-06.md). It re-ran with nothing to change, rendered a `tunnel` plan, and uninstalled. After an induced health-check failure, Junos rolled the runtime stage back and the installer reverted what the run's confirmed stage had added. It then reinstalled dev4. Every step ended as the plan expected, and the configuration ended as it was before the run. This counts toward [Q-INST-06](../../governance.md#q-inst-06-end-to-end-per-method) only as owner-verified lab evidence. It certifies nothing, passes no gate, and leaves `DEVICE_STATUS` unchanged.

## Setup

- **Device:** the physical lab SRX4100 of the [2026-12-06 runs](../2026-11-30-srx4100-dev4-status-replies/README.md), Junos `25.2R1-S1.4`, managed by a cloud manager over outbound SSH (`--ack-managed`). Its clock runs about 33 minutes fast: device times in `raw/` are about 33 minutes later than the desk's UTC times below.
- **Release:** [v0.1.0.dev4](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev4), on-box bundle SHA-256 `d70416f6d2e0…`, provenance P-A passed.
- **Installer:** M1 from branch `fix/installer-group1` at `1f51dad` ([#53](https://github.com/robertsonc/jwicket/pull/53)). That branch sends the status command through PyEZ `execute()` with a 60 s timeout. PyEZ 2.8.3, Python 3.9 on macOS.
- **Account:** `jwicket`, the dedicated non-root super-user-class installer account, with an SSH key file.
- **Options:** `--lab-hardware --ack-managed`. Steps 1, 4 and 5 add `--access tls`, and step 2 adds `--access tunnel`. The listen address is the management address, except in step 4.
- **Gate:** the owner approved the plan in chat on 2026-12-07 ("Yes", then "go for the run plan"). On that instruction Claude Code typed the host name and then `lab only` at the installer's prompts in steps 3, 4 and 5. Steps 1 and 2 asked for no gate. The driver wrote the same first line into every `apply.txt`, so in those two files it is wrong. The [review queue](../../governance.md#26-interim-sole-maintainer) still asks whether an agent-typed gate counts as the operator's confirmation.
- **Starting state:** dev4 installed and running since 2026-12-06. The owner's own commit at 13:51 device time, which added three key-only lab operator accounts, was the last commit before step 1 (`raw/snap-0-before.txt`).

## Results (desk UTC)

| Step | Time | Exit | Result |
| --- | --- | --- | --- |
| 1. Idempotent re-run | 19:19 | not captured | "Nothing to change". C6, C7 (process 95107) and C8 (200 over HTTPS with the pinned certificate) passed. No commit. The output ends "Healthy.". The driver's exit-code line was added after this step |
| 2. `tunnel` dry run | 19:19 | 0 | The plan changes only `jwicket.ini`: the listener becomes `127.0.0.1:8443`. It has no commit and no confirm window. The installer warns that SSH forwarding was refused on this release, and that a running J-Wicket keeps its old settings until it restarts. Nothing applied |
| 3. Uninstall | 19:20:00 to 19:20:31 | 0 | Stage confirmed after C12, C10 and C11. C13 passed: `invalid script name: jwicket.py` at both reads 10 s apart. Files removed. `/var/db/jwicket` left empty for root. 9443 closed |
| 4. Induced failure and revert | 19:20:52 to 19:27:23 | 5 | `--listen-address 192.0.2.10`, an address on no interface. The diagnostics stage was confirmed (C2, C3, C10, C11). In the runtime stage C4 failed: "no new start line yet (after 90 s)". The stage was not confirmed. The installer printed `startup-refused.txt` and the daemon's four "startup refused: cannot listen on 192.0.2.10:9443 in routing instance mgmt_junos: Can't assign requested address" lines. Junos rolled the stage back about 5 min 38 s after its commit (commit 2 "by root via other" in `snap-4`). The revert stage was then confirmed (C12, C10, C11): "Reverted: the device's configuration is as it was before this run." |
| 5. Reinstall | 19:28:10 to 19:29:25 | 0 | Diagnostics and runtime stages confirmed. C2 to C8, C10 and C11 passed. C7 saw the same process (94837) at both reads. C8 returned 200 over HTTPS with the pinned certificate |
| 6. Port 9443 from the data plane | about 19:31 | n/a | From containers in zones `inet-sim-1` and `inet-sim-2`, neither 9443 nor 22 on the SRX's gateway address in each zone answered. Neither did 9443 on the management address, or a ping to the gateway. ARP to the gateway did answer. From the desk on the management network, HTTPS to 9443 returned 200 |

**Configuration compares** (`raw/compare-after-steps-4-and-5.txt`):
- After step 4: `show configuration | compare rollback 6` against "jwicket uninstall confirmed", the end of step 3, was empty.
- After step 5: `compare rollback 12` against the owner's commit before the run was empty.

**Throughout:**
- A ping from the desk to the management address, once a second from before step 1 until after step 5, lost 0 of 713. Median 1.09 ms, 95th percentile 12.2 ms, maximum 135.2 ms (`raw/ping-mgmt.raw.txt`).
- The manager's outbound-SSH connection stayed ESTABLISHED at every snapshot.
- The two license alarms were present at each snapshot, except `snap-5`. That snapshot was taken just after the last commit, which clears them as every commit does. A read at 19:33 showed both back and J-Wicket still answering 200.

## Findings

1. **The status fallback through `execute()` works on the device**, for both replies the installer depends on:
   - the running reply: C7 in steps 1 and 5;
   - the not-configured reply: C13 in step 3, where PyEZ raised `invalid script name: jwicket.py` as an RPC error, as on 2026-12-06.

   [#53](https://github.com/robertsonc/jwicket/pull/53)'s change therefore holds on this release.
2. **C4 waits its full 90 s even when J-Wicket has already refused to start.** In step 4 the daemon wrote its refusal about 1 s after the runtime commit, yet C4 polled for 90 s. Check C6 already reads `startup-refused.txt`. A C4 that stops as soon as that file appears would fail the stage at once. Nothing is unsafe meanwhile: the stage is unconfirmed and Junos still rolls it back. Fixed in [#55](https://github.com/robertsonc/jwicket/pull/55) (not yet run on a device).
3. **The revert keeps two daemon-written files in `/var/db/jwicket`, and says so.** Before step 4 the directory was empty (`snap-3`). After the revert it held `jwicket.log` (604 bytes, the refusal lines) and an empty `audit.jsonl` (`snap-4`). The bundle files and `startup-refused.txt` were gone. The installer printed "Kept as evidence of this run: /var/db/jwicket/audit.jsonl, /var/db/jwicket/jwicket.log ('uninstall --apply' removes them)". That is a deliberate rule in both installers. [Spec 006, 8.8](../../specs/006-installation.md#88-failure-handling-and-the-revert-stage) did not state it: its table said the device ends "As before the install", which held for the configuration only. The first draft of this record missed the printed line and asked whether the revert should delete the files. The owner's answer was to fix it: the spec and install guide now state the rule ([#55](https://github.com/robertsonc/jwicket/pull/55)), and no device delete was added. Step 5's install then wrote into the kept files: the log grew from 604 to 855 bytes (`snap-5`).
4. **Step 6 shows that the two lab zones cannot reach 9443. It does not show why.** Both zones allow only `dhcp` (and `dhcpv6` in `inet-sim-1`) as host-inbound traffic. The SRX therefore dropped even ping and SSH to its own gateway addresses, so the zone filter alone explains the result. That J-Wicket listens only in `mgmt_junos` rests on the installer's listener statement and the desk's 200, not on this test. Separating the two would need a zone that allows more host-inbound traffic: a configuration change, so not made.

## Not covered

- **Sign-in, the restricted-operator allowed and denied reads, and sign-out.** The three lab operator accounts the owner added before the run are key-only. J-Wicket signs in with the password the operator types ([ADR 0002](../../adr/0002-junos-delegated-sign-in.md)), so these wait until the owner sets passwords on the device.
- **Upgrade:** no second pre-release is tagged.
- **`tunnel` applied:** this release refuses SSH forwarding, so step 2 was a dry run only.
- **C13 finding J-Wicket still running, or reading an unknown reply:** Junos stops the process when its stanza goes, so this path is covered by fakes only.
- **The other methods (M2 to M6), and any vSRX.**

## `raw/`

| File | What it is |
| --- | --- |
| `1-rerun-apply.txt` to `5-reinstall-apply.txt` | The installer's full output for each step, through the expect driver, with the driver's note in the first line |
| `3-uninstall-uninstall-evidence-*` | What the uninstall copied from `/var/db/jwicket` before deleting it (`--evidence-dir`): the install receipt, the audit log and the daemon log |
| `snap-0-before.txt`, `snap-3-after-uninstall.txt`, `snap-4-after-failure.txt`, `snap-5-after-reinstall.txt` | Read-only snapshots: commit history, the touched configuration subtrees, file listings of `/var/db/scripts/jet` and `/var/db/jwicket`, alarms, the manager's connection, HTTPS to 9443 |
| `compare-after-steps-4-and-5.txt` | The two `compare rollback` reads, copied from the session's command output |
| `6-data-plane-9443.txt` | Step 6's connection attempts, ARP, and the zones' host-inbound settings, copied from the session's command output |
| `ping-mgmt.raw.txt` | The timestamped ping from the desk |

**Redactions:**

| Placeholder | Stands for |
| --- | --- |
| `LAB_MGMT_IP` | The management address |
| `LAB_SERVER_IP` | The lab server's address |
| `DESK_IP` | The desk's address |
| `MANAGER_IP`, `DEVICE_MANAGER_SRC_IP` | The manager's address and the device's source address toward it |
| `SERIAL` | The device's serial number |
| `LAB_HOSTNAME` | The device's host name |
| `SRX_MAC` | The SRX's MAC address |
| `ADMIN_A`, `ADMIN_B`, `ADMIN_C` | Admin account names |
| `SCRATCH`, `~` | Workstation paths |

`192.0.2.10` and `198.51.100.0/24` are documentation ranges and are kept.
