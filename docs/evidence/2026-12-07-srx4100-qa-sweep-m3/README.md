# SRX4100: QA sweep: remove J-Wicket, then a fresh install of v0.1.0.dev5 from the M3 container, 2026-12-07

**Result: passed, with one workaround. Owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)), not certified.** The released dev5 uninstaller removed J-Wicket from the lab SRX4100, and one CLI commit removed the lab filter and `language python3`. The M3 container image, built on the lab server from the attested dev5 wheel, then installed dev5 afresh from the lab server. Both stages were confirmed after every check, C2 to C11, and C8 ran from inside the container. The [run plan](../../test-plans/srx4100-qa-sweep-m3.md) is followed except in three places, each recorded below:
- Part B kept the account and state directory instead of re-creating them with root ([below](#part-b-the-prerequisites-without-root)).
- The container's first dry run crashed before reading the configuration ([finding 2](#findings)). The run went on with `-e USER=app` added to the guide's `docker run`, on the owner's choice ("Work around, fix later").
- The agent key was added without `ssh-add -c` ([finding 3](#findings)).

## Setup

- **Device:** the lab SRX4100 of the [earlier runs](../2026-12-07-srx4100-dev5-upgrade/README.md), Junos `25.2R1-S1.4`, managed by a cloud manager over outbound SSH (`--ack-managed`). Its clock runs about 33.5 minutes fast, so device times in `raw/` are that much later than the desk's UTC times below.
- **Starting state:** `v0.1.0.dev5`, running after the upgrade record's run 3, TLS on the management address port 9443, a lab filter `JWICKET-9443-LAB` on `fxp0`, `language python3` (set by hand before the first install) and `netconf ssh` (`raw/A1-snap-before.txt`).
- **Release:** [v0.1.0.dev5](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev5), bundle SHA-256 `93ec3170a50c…`, payload `335c6ab81117…`.
- **Removal (Part A):** M1 from the released dev5 wheel on the desk, with the workstation receipts of the earlier runs, as `jwicket` with the desk key.
- **Install (Part C):** M3 on the lab server (`LAB_SERVER_IP`, Docker Engine 29.0.4, Linux), as the lab server's uid 1000. The image `jwicket-install:0.1.0.dev5` (`sha256:7042d870b9ea…`) was built there from `make container-context TAG=v0.1.0.dev5 REPO=robertsonc/jwicket` on the desk: every asset passed immutable-release attestation (P-A, `raw/C1-context.txt`). The base image was pulled by its pinned digest and the dependencies were installed by hash (`raw/C1-build.txt`). The `docker run` is in `raw/C2-run.sh`: the guide's flags, a private `/state`, a known-hosts file holding only the device's key, and an agent holding only a key made on the lab server for this run.
- **Command:** `install --release v0.1.0.dev5 --host LAB_MGMT_IP --user jwicket --access tls --listen-address LAB_MGMT_IP --lab-hardware --ack-managed`, then the same with `--apply`.
- **Gate:** the owner asked for the sweep in chat ("let's do a complete full QA sweep. 1. Remove all of J-Wicket and all references from the SRX 2. In a sandbox container perform a complete installer based install against the lab SRX"). On that instruction Claude Code typed the host name and `lab only` at the installers' prompts. The [review queue](../../governance.md#26-interim-sole-maintainer) still asks whether an agent-typed gate counts as the operator's confirmation.

## Results (desk UTC)

| Step | Time | Exit | Result |
| --- | --- | --- | --- |
| A1. Before | 00:02:05 | n/a | Snapshot: dev5 running, 2 license alarms, the manager's connection ESTABLISHED |
| A2. Uninstall dry run | 00:02 | 0 | One stage deletes the three app entries, then the eight files in `/var/db/jwicket` and the three in `/var/db/scripts/jet`. "Stays: S1" and "Stays: S8", both present before the first install |
| A2. Uninstall apply, attempt 1 | 00:02:58 | 2 | After the gate: "The evidence directory cannot be created", because the `--evidence-dir` given did not exist. Nothing was written to the device ([finding 1](#findings)) |
| A2. Uninstall apply | 00:03:28 | 0 | Logs fetched to the evidence directory first. Committed, C12, C10 and C11 passed, confirmed (device 18:37:03) |
| A3. Clean-up commit | 00:04 | n/a | As `jwicket` at the CLI: the `fxp0` filter input, the filter `JWICKET-9443-LAB` and `language python3` deleted. `commit confirmed 5` at 18:37:42 device time, confirmed at 18:37:52 after a check |
| A4. After removal | 00:04:53 | n/a | No app entry, filter or `language python3`. Only the accounts `jwicket`, `ACCOUNT_RO`, `ACCOUNT_ROOT`, `ACCOUNT_RW`, `ACCOUNT_RW2` and the class `CLASS_RW` name J-Wicket. The check matched names containing `jwicket`: two more lab sign-in accounts, `ACCOUNT_RO2` (read-only) and `ACCOUNT_ROOT2` (super-user), were found in `show configuration system login` after the run, and were kept. `/var/db/scripts/jet` holds no J-Wicket file, and `/var/db/jwicket` is empty. Nothing answers on 9443 |
| B1. Container key | about 00:13 | n/a | The new key added to `jwicket`: `commit confirmed 5` at 18:46:32 device time, a login with it from the lab server at 18:46:33, confirmed at 18:46:41 |
| B2. Before Part C | 00:13:41 | n/a | Snapshot and the full configuration, kept on the desk for step C4's diff |
| C1. Image | 00:05 to 00:06:24 | 0 | Context made on the desk (P-A passed), image built on the lab server, user `10001:10001` |
| C3. Dry run, attempt 1 | about 00:14 | crash | P-A skipped (no `gh` in the image), P-C passed, the host key verified, then `KeyError: 'getpwuid(): uid not found: 1000'` while opening NETCONF ([finding 2](#findings)). Nothing was read beyond the host key |
| C3. Dry run, with `-e USER=app` | about 00:15 | 0 | A fresh install in two stages. Diagnostics adds `language python3` and the probe and self-test entries; runtime adds `jwicket.py`. `netconf ssh` was already present and is kept. The posture, listener and `--lab-hardware` warnings, and R-MODEL and R-MANAGED overridden |
| C3. Apply, diagnostics | about 00:16:50 | n/a | Committed at 18:50:20 device time. C2 (self-test, version `0.1.0.dev5`), C3, C10 and C11 passed. Confirmed at 18:50:26 |
| C3. Apply, runtime | about 00:17 | 0 | Committed at 18:50:29. C4 (start line, `0.1.0.dev5`, payload `335c6ab81117a315`), C5, C6, C7 (process 52435 at both reads), C8 (200 over HTTPS with the pinned certificate, from the container) and C10 to C11 passed. Confirmed at 18:51:08. The receipt was written to `/state` |
| C4. After | 00:17:52 to 00:18:07 | n/a | See below |

**After the install (C4):**
- The configuration differs from before Part C only by the install's statements (`raw/C4-config-before-after.diff`): `language python3`, and the three app entries with dev5's checksum.
- J-Wicket runs as process 52435. Its log has one start line: `listening on LAB_MGMT_IP:9443 tls=True backend=netconf routing_instance=mgmt_junos version=0.1.0.dev5 payload=335c6ab81117a315`.
- From the desk, the served certificate's SHA-256 fingerprint is `95:94:63:78:…:0E:43:0D:ED:B0`, the one the installer printed. With that certificate as the only trust anchor, `GET /` returned 200 and `GET /api/session` returned 200 with `"authenticated":false`, `"backend":"netconf"`, `"version":"0.1.0.dev5"`, `"build":"335c6ab81117a315"`.
- J-Wicket's own log shows C8's request coming from the lab server's address, so the container's traffic left through Docker's default bridge with NAT.
- On the lab server, `/state` holds the receipt and the run's journal, mode 0600, owned by uid 1000. The agent was stopped after the run.

**Throughout:**
- A ping from the desk to the management address, once a second from before A1 to after C4, lost 0 of 962. Median 1.32 ms, 95th percentile 11.1 ms, maximum 28.4 ms (`raw/ping-mgmt.raw.txt`).
- The manager's outbound-SSH connection stayed ESTABLISHED.
- Each commit cleared the two license alarms. They were back at 18:52:07 device time after the last commit, and no other alarm was raised (`raw/C4-alarms-later.txt`).

## Part B: the prerequisites without root

The plan first deleted and re-created the account `jwicket` and `/var/db/jwicket`. The directory needs root: no super-user-class account can make or remove an entry of `/var/db` ([install guide](../../install.md#the-state-directory-once-as-root)). Claude Code does not type passwords, so the owner chose to keep both ("Skip root (Recommended)"). The account did not need root, as the owner pointed out after the run. Another super-user login, `ACCOUNT_ROOT2`, logs in from the lab server with its own key and strict host-key checking (checked at 00:30:28). It could delete `jwicket` and create it again with uid 2014, which still owns the directory. After Part A they were what the install guide's prerequisites leave behind: the account, and the state directory, empty, owned by it, mode 0700. So Part C started from the state a fresh install starts from. Root's one-time directory step and the deletion of the account were not covered.

## Findings

1. **Uninstall: a missing `--evidence-dir` is caught only after the gate.** The dry run accepted a directory that did not exist. `--apply` showed the plan and took the host name and `lab only`, then exited 2: "The evidence directory cannot be created … Nothing was written to the device". The refusal was safe, but late. The dry run, and `--apply` before its gate, should check that the directory exists and can be written.
2. **M3: the image crashes for a `--user` uid with no passwd entry.** The guide's `docker run --user "$(id -u):$(id -g)"` gives the installer a uid the image does not know. The Dockerfile sets `HOME` for that reason, but not `USER` or `LOGNAME`. PyEZ looks up the SSH configuration through paramiko, whose token expansion calls `getpass.getuser()`. That falls back to `pwd.getpwuid()` and raises `KeyError`, so every device command dies before reading the configuration. `-e USER=app` avoids it (`getpass.getuser()` reads `USER` first). The fix belongs in the image, for example `ENV USER=app` next to `HOME`, or the entry point setting it. CI's container job should run the image with a `--user` uid it does not know, because it never opens a device connection.
3. **M3 guide: `ssh-add -c` cannot work on a headless lab server.** It needs `ssh-askpass` and a display, and the lab server has neither, so every signature would be refused. This run used a dedicated agent holding only this run's key, for 2 hours, without `-c`. The guide should say what to do without a display.
4. **M3's untested parts worked on this lab server (Docker Engine 29.0.4, Linux):**
   - the entry point accepted the `/state` bind mount, owned by the caller's uid and private (its `/proc/self/mountinfo` reading was **inferred**);
   - the install ran with `--read-only`, `--cap-drop ALL`, `no-new-privileges` and `--tmpfs /tmp` (marked "Not tested here");
   - the read-only, hashed `known_hosts` and the mounted agent socket worked;
   - C8 reached the device from the default bridge network (**inferred** in the guide).
   Provenance without `gh` was P-C, the release record on `main`, as designed.
5. **Stale text after this run.** The container guide's banner still says "No installer step has run on a device" and that nothing in it has been built or run with Docker. `DEVICE_STATUS` says "The other methods have not run on any device". Both belong in the next pre-release. The released dev5's `--lab-hardware` warning still says "this installer has run on no hardware", as in the [upgrade record](../2026-12-07-srx4100-dev5-upgrade/README.md#findings)'s finding 5, but `main` already has the corrected wording.
6. **The uninstaller's "Stays" lines name spec keys, not statements.** "Stays: S1: present before install" kept `language python3`, correctly, because the workstation record shows it was set before the first install. But nothing on screen says that S1 is `language python3`, or S8 `netconf ssh`. The line should print the statement.
7. **The fresh path from a device without `language python3` works.** The diagnostics stage added it, and the self-test and probe passed in the same confirm window.

## Not covered

- Root's one-time directory step, and deleting and re-creating the account ([Part B](#part-b-the-prerequisites-without-root)).
- The M3 image without the workaround: it fails, and the fix is not written yet.
- Upgrade, uninstall and status from the container; `--access tunnel`; Podman and Docker Desktop.
- Sign-in with the kept accounts: the owner can run the sign-in matrix.
- M2 and M4 to M6, and any vSRX.

## Files

`raw/` holds the redacted transcripts, named by plan step:
- **A:** `A1-snap-before.txt`, `A2-uninstall-dry-run.txt`, `A2-uninstall-apply-attempt1.txt`, `A2-uninstall-apply.txt`, `A3-preview.txt`, `A3-commit.txt`, `A3-confirm.txt`, `A3-check.txt`, `A4-snap-after-removal.txt`.
- **B:** `B1-preview.txt`, `B1-commit.txt`, `B1-confirm.txt`, `B2-snap-before-C.txt`. Public keys are shown as `<public key>`, and the terminal's wrapped echo of the long `set` line is shortened.
- **C:** `C1-context.txt`, `C1-build.txt`, `C2-run.sh`, `C3-dry-run-attempt1.txt`, `C3-dry-run.txt`, `C3-apply.txt`, `C4-snap-after.txt`, `C4-after-reads.txt`, `C4-config-before-after.diff`, `C4-alarms-later.txt`.
- **Throughout:** `ping-mgmt.raw.txt`.

The following are not recorded: J-Wicket's logs fetched by the uninstall, the full configurations, the receipt, keys, passwords and tokens. Redactions: `SERIAL`, `LAB_HOSTNAME`, `LAB_MGMT_IP`, `LAB_MGMT_NET`, `LAB_SERVER_IP`, `LAB_SERVER`, `DESK_IP`, `DEVICE_MANAGER_SRC_IP`, `MANAGER_IP`, `ADMIN_A` to `ADMIN_C`, `ACCOUNT_RO`, `ACCOUNT_RO2`, `ACCOUNT_RW`, `ACCOUNT_RW2`, `ACCOUNT_ROOT`, `ACCOUNT_ROOT2`, `CLASS_RW`, `SCRATCH` and `~`.
