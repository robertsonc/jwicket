# SRX4100: upgrade from v0.1.0.dev5 to v0.1.0.dev6 with the released M3 container, 2026-12-07

**Result: passed on the first run. Owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)), not certified.** The M3 container image, built on the lab server from the attested `v0.1.0.dev6` wheel, upgraded J-Wicket on the lab SRX4100 from dev5 to dev6. It ran with the container guide's `docker run`, unmodified. The checksum commit did not restart J-Wicket, as in the [dev5 upgrade](../2026-12-07-srx4100-dev5-upgrade/README.md). The installer read the process id before any change and sent one restart. Checks C2 to C11 passed, and both stages were confirmed. This is the first run of the upgrade restart (#60, #63) and of the image's user-name fix (#65) from released code.

## Setup

- **Device:** the lab SRX4100 of the [earlier runs](../2026-12-07-srx4100-qa-sweep-m3/README.md), Junos `25.2R1-S1.4`, managed by a cloud manager over outbound SSH (`--ack-managed`). Its clock runs about 33.5 minutes fast, so device times in `raw/` are that much later than the desk's UTC times below.
- **Starting state:** `v0.1.0.dev5`, installed by M3 in the [QA sweep](../2026-12-07-srx4100-qa-sweep-m3/README.md), as process 52435. TLS on the management address, port 9443, backend `netconf`. No lab filter on 9443: it was removed in the QA sweep and not re-added (`raw/snap-0-before.txt`).
- **Release:** [v0.1.0.dev6](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev6), bundle SHA-256 `53f46d2a7776…`, payload `de3e45d37e35…`. The [release record](../../releases/v0.1.0.dev6.sha256sums) was on `main` before the run.
- **Image:** `jwicket-install:0.1.0.dev6` (`sha256:a2b7a92c19eb…`). It was built on the lab server (`LAB_SERVER_IP`, Docker Engine 29.0.4, Linux) from `make container-context TAG=v0.1.0.dev6 REPO=robertsonc/jwicket`, run on the desk at `main` `dad2ecd`. Every release file passed immutable-release attestation (P-A, `raw/C1-context.txt`). The build checked the wheel and requirements against `SHA256SUMS` and installed by hash. The image runs as `10001:10001` with `HOME`, `USER` and `LOGNAME` set (`raw/C2-build.txt`).
- **Run:** `raw/run-dev6.sh` is the guide's `docker run` with the QA sweep's state directory (it holds the M3 install receipt), a known-hosts file holding only the device's key, and an agent holding only the QA sweep's key. The agent was started for 2 hours, without `-c` (no display on the lab server), and stopped right after the run. There is **no** `-e USER=app`.
- **Command:** `install --release v0.1.0.dev6 --host LAB_MGMT_IP --user jwicket --access tls --listen-address LAB_MGMT_IP --lab-hardware --ack-managed`, then the same with `--apply`. The installer has no separate upgrade command: `install` on an installed device upgrades it.
- **Gate:** the owner approved the run in chat ("Go for it"), answering a question that named this upgrade. On that instruction Claude Code typed the host name and then `lab only` at the installer's prompts. The [review queue](../../governance.md#26-interim-sole-maintainer) still asks whether an agent-typed gate counts as the operator's confirmation.

## Results (desk UTC)

| Step | Time | Exit | Result |
| --- | --- | --- | --- |
| 1. Before | 02:19:26 | n/a | dev5 as process 52435, its checksum on all three app files, 2 minor license alarms, the manager's connection ESTABLISHED, HTTPS 200, `/api/session` `0.1.0.dev5` |
| 2. Context and image | 02:19:41 to before 02:20:55 | 0 | Context made on the desk (P-A passed), copied to the lab server, and the hashes checked there. Image built |
| 3. Dry run | 02:20:55 | 0 | Provenance P-C passed (P-A skipped: no `gh` in the image). The plan: the diagnostics stage changes the probe's and self-test's checksums, then the runtime stage changes `jwicket.py`'s, then "unless the commit restarted it: 'request extension-service restart-daemonize-app jwicket.py'". Settings file, TLS pair and state directory kept. R-MODEL and R-MANAGED overridden by `--lab-hardware` and `--ack-managed` |
| 4. Apply, diagnostics stage | 02:21:25 on | n/a | "J-Wicket runs as process 52435 (read before any change)". Committed at 20:55:19 device time. C2 (self-test, version `0.1.0.dev6`), C3, C10 and C11 passed. Confirmed at 20:55:25 |
| 4. Apply, runtime stage | to 02:22:51 | 0 | Committed at 20:55:30. "the commit did not restart J-Wicket: restarting it". The reply: "Extension-service application 'jwicket.py' with pid: 52435 exited with return: -1", then "Extension-service application restarted successfully". C4 (one new start line, `version=0.1.0.dev6 payload=de3e45d37e359dd3`), C5, C6, C7 (process 16726 at both reads), C8 (200 over HTTPS, version and build, pinned certificate), C10 and C11 passed. Confirmed at 20:56:19. The receipt in the state directory was updated |
| 5. After | 02:22:58 | n/a | `raw/snap-5-after.txt`: see below |
| 6. Alarms later | 02:24:15 | n/a | The 2 license alarms again (raised at 20:57:07 device time). J-Wicket still process 16726 |

**After the run:**
- J-Wicket is dev6, as process 16726. Its newest start line, at 02:55:42 in J-Wicket's log (device clock, UTC), names `version=0.1.0.dev6 payload=de3e45d37e359dd3`. `GET /api/session` answers `"version":"0.1.0.dev6","build":"de3e45d37e359dd3"`.
- All three app files and their `checksum sha-256` statements hold dev6's `53f46d2a…`. `jwicket-prev.py` and `jwicket-next.py` are gone from `/var/db/scripts/jet`.
- The commit history shows the four installer commits, each confirmed, by `jwicket` via NETCONF. Nothing else was committed.
- The manager's outbound-SSH connection stayed ESTABLISHED. HTTPS on 9443 answered 200.
- The certificate's SHA-256 fingerprint is the one the QA sweep's install printed: the TLS pair was kept.

## Findings

1. **The upgrade restart works from released code.** As on dev4 → dev5, the commit that changed only `jwicket.py`'s checksum left the old process running. The process id was read before any change, so the unchanged process was not mistaken for a restarted one, which was run 2's fault in the [dev5 upgrade](../2026-12-07-srx4100-dev5-upgrade/README.md). After 10 s with no new process id, the installer sent one restart, and C4 found exactly one new start line. On this device the released dev6 installer can upgrade where dev5's could not.
2. **The M3 image's user-name fix holds.** The guide's `docker run --user "$(id -u):$(id -g)"`, unmodified, read the device and committed in both runs. The QA sweep's [finding 2](../2026-12-07-srx4100-qa-sweep-m3/README.md#findings) is closed for released images.
3. **In the container, the release record is the provenance source at hand.** With no `gh` in the image, P-A is skipped, and P-C passed because the release record PR had merged before the run. Without the record, the image would need P-D (`--checkout` with `--reproduce`, so a checkout mounted into the container), which the guide does not describe. That ordering is as designed (Spec 006 section 8.9); the guide could say that an M3 run waits for the release record.
4. **The license alarms come back after a commit.** Both minor "License … is about to expire" alarms were cleared at the after snapshot, and both were raised again about a minute after the last commit (20:57:07 device time). The same happened after the QA sweep's install. They concern feature licenses, not J-Wicket's files or statements, and were active before this run.

## Not covered

- The uninstall fixes in dev6 ([#66](https://github.com/robertsonc/jwicket/pull/66): `--evidence-dir` checked before the gate, `Stays:` lines naming the statement): no uninstall was run.
- A failed upgrade's revert with the previous build restarted: every check passed, so no revert ran.
- M1 from the released dev6 wheel, M2 and M4 to M6, `--access tunnel`, and any vSRX.
- Sign-in through J-Wicket's page with the lab accounts.

## Files

`raw/` holds the redacted transcripts:
- `snap-0-before.txt`, `snap-5-after.txt`, `snap-6-alarms-later.txt`: read-only snapshots as `jwicket`.
- `C1-context.txt`, `C2-build.txt`: the context and the image build.
- `run-dev6.sh`: the `docker run`.
- `C3-dry-run.txt`, `C4-apply.txt`: the installer's output.

The following are not recorded: the receipt, the journal, keys, passwords and tokens. Public keys and password hashes in the snapshots are shown as `<redacted>`. Redactions: `SERIAL`, `LAB_HOSTNAME`, `LAB_MGMT_IP`, `LAB_MGMT_NET`, `LAB_SERVER_IP`, `LAB_SERVER`, `DEVICE_MANAGER_SRC_IP`, `MANAGER_IP`, `ADMIN_C`, `ACCOUNT_RO`, `ACCOUNT_RW`, `ACCOUNT_RW2`, `ACCOUNT_ROOT`, `CLASS_RW`, `SCRATCH` and `~`.
