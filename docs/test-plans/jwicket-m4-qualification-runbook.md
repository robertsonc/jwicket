# J-Wicket M4 — first real-device installer qualification runbook

**Status:** proposed lab procedure; not executed, not owner-verified, not certified.\
**Runbook revision:** 0.1 · 2026-12-10\
**Scope:** Q-INST-06 (M4 only), with evidence toward Q-INST-01, -02, -03 and -05; AC-006-42 remains open.\
**Repository snapshot:** [`c3a629b0e79d0081abed882a5cdc10d5bcded709`](https://github.com/robertsonc/jwicket/tree/c3a629b0e79d0081abed882a5cdc10d5bcded709) (main, 2026-12-09 20:42:49 UTC).\
**Approval:** lab owner must approve the artifact, target, fault injection, recovery and run window before the first write. The operator personally types the lab gate. Record the disposition of D10/D15 and security review requirements; this document grants no exception.

## 1. Objective and release blocker

M4 is the local, checksum-pinned Junos op-script installer. The December 8 guide recommends it for CLI-only operators and Windows without WSL. Neither M4 nor its bootstrap has been exercised on a device. Earlier hand installs, M1 and M3 runs are useful reference evidence, not evidence that M4 works. The goal is to establish whether the unmodified, traceable M4 artifact can install and remove J-Wicket safely on a standalone lab SRX, including when the management address lives in `mgmt_junos`.

**Do not use `v0.1.0.dev6` for this qualification.** It was published 2026-12-08 at 01:46:18 UTC from `0e86c9da013d1fc777c2db54fbae4fbe578080d5`. D27 implementation [#82](https://github.com/robertsonc/jwicket/pull/82) merged at 17:05:16 UTC (`2f3259e46ba09c417bf4286d2710dd37850a54a0`), followed by [#85](https://github.com/robertsonc/jwicket/pull/85) at 17:50:34 UTC (`4e9ee0898e17eb05f37aa80454314d2ba0d91813`). GitHub's commit comparison shows #85 is 13 commits ahead of the dev6 source, not an ancestor of it. The docs-only [#89](https://github.com/robertsonc/jwicket/pull/89) merged at 19:01:37 UTC (`830108e7e10c402fcf5dad5d7f5de6c93c340c4d`). At review time dev6 was the newest published lab pre-release returned by GitHub; no published post-D27 artifact was established. **Execution is blocked at Gate A0 until one is verified.** Do not substitute a version string or an updated guide for artifact identity.

D27 permits HTTPS on a specific management IPv4 address, using the `netconf` backend and retaining `system services netconf ssh`. The default M4 port is 9443. SSH is used for the administrative CLI and optional SCP only; no SSH forwarding, no lab-token installation, no NETCONF removal during install, no op URL, no `allow-url-for-python`, no wildcard or revenue-interface bind. The daemon's own loopback NETCONF connection is distinct from the withdrawn loopback web listener. Do not enable SSH forwarding or change daemon routing to make C8 pass.

### 1.1 Qualification boundaries

| Cell | Platform/profile | Planned result |
| --- | --- | --- |
| A | Disposable standalone vSRX 24.4, actual exact release recorded; default routing instance; NETCONF initially absent if safe | Full M4 lifecycle; establish on-box C8 behavior and retained NETCONF |
| B | Separate disposable vSRX with `system management-instance`, fxp0 in `mgmt_junos`; NETCONF already present | Full M4 lifecycle; explicitly establish on-box C8 unavailable and external HTTPS/sign-in |
| C | Optional SRX4100, 25.2R1-S1.4 reference cell, owner-approved lab hardware only | Same procedure if separately authorized; type `--lab-hardware` at the op override prompt, not as a command argument, then `lab only` at the gate. Type `--ack-managed` at its prompt only if the owner separately approves the actual outbound-SSH risk |
| D | Native Windows 10/11 (OpenSSH or PuTTY) against A or B | Repeat the actual operator path, no WSL, no workstation installer or pip; browser and pinned HTTPS evidence |
| E | New post-D27 published tag B, after A or B's successful first-tag run | M4 documented uninstall/reinstall version transition, not in-place upgrade; pending if no second qualifying tag exists |

Use separate snapshots/clones rather than switching a running device between routing profiles. Record which profiles actually exist; if B cannot be provisioned or a vSRX cannot run the current NETCONF backend, mark that cell BLOCKED or FAIL with evidence. Do not replace it with a patched daemon, alternate authentication backend or unsupported profile and count it as stock M4. M4U, M1–M3, M5–M6, HA, general platform support, G1, Q-SEC-01 and Spec 008 proposals are outside this run. Q-INST-04 group layout is not exercised by M4. Direct-statement install only.

## 2. Test variables, safety and baseline

Substitute these values before copying commands. Angle brackets in Junos snippets are placeholders, not literal CLI syntax. Use an independently known device hostname, not the installer's output. Linux/macOS verifier commands use a POSIX shell; Windows commands use PowerShell. Device commands are explicitly marked operational CLI, configuration CLI or shell. A helper verifier may run on a lab workstation, but the installation itself uses only M4. Use two SSH/console sessions plus independent console recovery. Never capture passwords, private keys, tokens, cookies, SSH agent secrets, `system login` or arbitrary configuration secrets.

| Variable | Value to fill before run |
| --- | --- |
| `TAG`, `SOURCE`, `OP_SHA`, `BUNDLE_SHA`, `PAYLOAD` | A0 verified tag, full source SHA, op-file SHA-256, daemon-file SHA-256, full payload SHA-256; `BUILD` = first 16 hex of PAYLOAD |
| `U`, `IP`, `HOST` | named non-root super-user installer, canonical actual management IPv4, independently known hostname |
| `BAD_IP` | owner-approved unassigned lab IPv4 (example 192.0.2.10 only if unused/unrouted); never a live or revenue address |
| `ALLOW`, `DENY` | separate authorized source and denied management/data-plane source; record routes/filter and source IPs |
| `PORT` | 9443, fixed by M4; no alternative port flag |
| `RUN_ID` | UTC date, device alias, tag, case ID |
| `HOME` | actual Junos home of U, established in shell, not guessed |

Before any write: snapshot the disposable VM or confirm hardware console access and known-good recovery config; reserve an exclusive lab window (no orchestration/automation or other commits), verify ownership of the management network, and independently verify SSH host key. Configure/verify the management ingress allowlist **as a separate, owner-approved lab prerequisite** using the actual interface/filter/instance design; no universal Junos filter command is assumed. Permit 9443 only from designated operator sources. Capture filter, routes and intended sources; maintain SSH/console recovery. A denied path must be tested after the listener exists. A generic lack of route is not proof of ingress filter enforcement. Stop for production traffic, cluster/MNHA, two REs, unset host name, unsupported platform, pending/scheduled/prepared commit, FIPS or conflicting scripts/settings, occupied port, unexplained configuration changes, loss of management access, or inability to enforce management scope. Do not override a refusal simply to continue.

### 2.1 Read-only baseline snapshot (repeat at every checkpoint)

Operational CLI as U. Capture output and UTC timestamp in the restricted evidence store. Inspect and redact before publishing; these scoped reads may still contain identifiers. For the first run, `/var/db/jwicket` and J-Wicket's configured paths should be absent. If a prior install exists, use a clean clone, not destructive cleanup.

```text
show version | no-more
show system uptime | no-more
show chassis hardware | no-more
show chassis cluster status | no-more
show chassis routing-engine | no-more
show system alarms | no-more
show chassis alarms | no-more
show system commit | no-more
show configuration system host-name | display set | no-more
show configuration system management-instance | display set | no-more
show configuration system services netconf | display set | no-more
show configuration system services web-management | display set | no-more
show configuration system services rest | display set | no-more
show configuration system scripts | display set | no-more
show configuration system extensions | display set | no-more
show configuration interfaces fxp0 | display set | no-more
show interfaces terse | no-more
show security flow session summary | no-more
show extension-service status jwicket.py | no-more
show extension-service status jwicket.py | display xml | no-more
file list /var/db detail | no-more
file list /var/db/scripts/op detail | no-more
file list /var/db/scripts/jet detail | no-more
file list /var/db/jwicket detail | no-more
```

For B, also `show route table mgmt_junos.inet.0 | no-more`. For hardware, capture manager connection state by the owner's approved read-only command (record the actual command; do not dump credentials). Any CLI command unsupported or permission-denied is recorded verbatim; distinguish expected absence from unreadable status. Collect `show system commit` before, after each stage and after rollbacks. For exact configuration comparison, record baseline commit time/comment and use `show configuration | compare rollback <N> | no-more` after resolving N from current history. Keep full comparison private, publish only reviewed/redacted diffs. A changing rollback index is not a fixed recovery identifier.

For continuous management monitoring, from an authorized workstation run `ping <IP>` (Linux/macOS) or `ping.exe -t <IP>` (Windows); stop and save the output after the final snapshot.

Separate operator shell (not root) via CLI:

```sh
start shell sh
id
pwd
printf '%s\n' "$HOME"
sysctl security.mac.veriexec.state
openssl version
netstat -an -f inet | grep '[.:]9443[[:space:]]'
exit
```

The shell is outside Juniper support. Capture the actual output; netstat syntax/visibility on the target is a lab observation, not a guarantee. Confirm 9443 is free with CLI config, local socket inspection and external probe. Expected veriexec: `security.mac.veriexec.state: loaded active enforce` (record actual formatting). Refuse qualification if not enforcing; no `--veriexec-not-enforcing-ok`, no weakening veriexec, no disabling integrity checks. Check Gate A0's exact tagged source to identify the op reader. Builds containing [#116](https://github.com/robertsonc/jwicket/pull/116) call `sysctlbyname` through `ctypes` for the fixed `security.mac.veriexec.state` key without starting a subprocess. Older builds used a fixed `/sbin/sysctl` command with a five-second timeout. Neither reader is qualified on a device. If the tagged op cannot read the state, type the exact live output from the second session and record source `read by hand`; that proves the attestation path only. If neither works, stop. Shell `openssl` capability is distinct from op-script execution.

## 3. Gate A0 — provenance and D27 artifact containment (off device)

A maintainer/verifier runs the following from a clean workstation with Git, Python 3.9+ (for local build/tests), curl and SHA-256 tooling. Nothing in this section writes a device. Set `TAG` to an actually published, post-D27 lab pre-release; `SOURCE` must be the full peeled tag commit, also the bundle header's source ref. On Windows the operator can use the browser and PowerShell in §4, relying on the independently archived A0 record. This verifier is not a dependency of M4 on the device.

```sh
set -eu
REPO=robertsonc/jwicket
TAG='<approved-published-post-D27-tag>'
REVIEW=c3a629b0e79d0081abed882a5cdc10d5bcded709
D27_82=2f3259e46ba09c417bf4286d2710dd37850a54a0
D27_85=4e9ee0898e17eb05f37aa80454314d2ba0d91813
mkdir m4-verifier && cd m4-verifier
git clone https://github.com/robertsonc/jwicket.git src
cd src
git fetch origin main --tags
SOURCE=$(git rev-parse "refs/tags/$TAG^{commit}")
printf 'tag=%s\nsource=%s\n' "$TAG" "$SOURCE"
git merge-base --is-ancestor "$SOURCE" origin/main
git merge-base --is-ancestor "$D27_82" "$SOURCE"
git merge-base --is-ancestor "$D27_85" "$SOURCE"
git log -1 --format=fuller "$SOURCE"
git diff "$REVIEW" "$SOURCE" -- tools/jwicket_install src/jwicket docs/install.md docs/specs/006-installation.md
# Review any differences, not just ancestry. Stop if controls differ without review.
git show "$SOURCE:tools/jwicket_install/plan.py" | grep -E '^DEFAULT_ACCESS|^BACKENDS'
git show "$SOURCE:tools/jwicket_install/op_template.py" | sed -n '/def _access(/,/def _options(/p'
git show "$SOURCE:tools/jwicket_install/cli.py" | grep -nE 'ACCESS_TUNNEL_WITHDRAWN|LAB_BACKEND_WITHDRAWN|remove-netconf-after|keep-netconf'
git show "$SOURCE:tools/jwicket_install/plan.py" | grep -n 'netconf-removal'
# Inspect contexts: netconf-removal may exist for uninstall and old receipts ONLY.
# P-C from reviewed main, not the release page. Save the record's commit identity.
RECORD_REF=$(git rev-parse origin/main)
printf 'record_ref=%s\n' "$RECORD_REF"
mkdir ../assets
git show "$RECORD_REF:docs/releases/$TAG.sha256sums" > ../assets/main.sha256sums
cd ../assets
VERSION=${TAG#v}
BASE="https://github.com/$REPO/releases/download/$TAG"
for f in jwicket.py jwicket-install-op.py "jwicket_install-$VERSION-py3-none-any.whl" requirements-install.txt SHA256SUMS; do
  curl -fL --proto '=https' --proto-redir '=https' -o "$f" "$BASE/$f"
done
cmp main.sha256sums SHA256SUMS
sha256sum -c main.sha256sums # macOS: shasum -a 256 -c main.sha256sums
head -n 30 jwicket.py
head -n 30 jwicket-install-op.py
```

Stop on any failure. P-C establishes the independent trust anchor; the release-page checksum alone does not. If using P-A instead, use `gh --version` (>= 2.93.0) and verify every used file: `gh release verify-asset "$TAG" jwicket-install-op.py --repo "$REPO"`, `gh release verify-asset "$TAG" jwicket.py --repo "$REPO"`, and `gh release verify-asset "$TAG" SHA256SUMS --repo "$REPO"`; for P-B use the guide's `gh attestation verify` with signer workflow, tag, full source digest and `--deny-self-hosted-runners`. Record verifier identity, timestamps, immutable record or attestation, hashes, and the header's actual version/source/payload/features. Require `result-files` and `build-line` (D2/D3) so C2/C3 and C4/C5/C8 can identify the actual build. Hashes from the two files must agree with the op's embedded bundle hash, size, version, payload SHA and per-tag URL. The generated op script is the artifact, not the source template.

Prove the released op contains the reviewed source by deterministic reproduction (P-D corroborates P-C; no binary is executed on a device):

```sh
cd ../src
git checkout --detach "$SOURCE"
git status --porcelain  # empty before build
mkdir -p ../rebuild
python3 tools/bundle.py --out ../rebuild/jwicket.py --source-ref "$SOURCE"
PYTHONPATH=tools python3 -m jwicket_install.build_op \
  --bundle ../rebuild/jwicket.py --tag "$TAG" --repo "$REPO" \
  --out ../rebuild/jwicket-install-op.py
cmp ../rebuild/jwicket.py ../assets/jwicket.py
cmp ../rebuild/jwicket-install-op.py ../assets/jwicket-install-op.py
# With the repository's test prerequisites available, record results; do not claim CI/device evidence.
PYTHONPATH=src:tools python3 -m unittest discover -s tests -p 'test_install_op.py'
PYTHONPATH=src:tools python3 -m unittest discover -s tests -p 'test_install_plan.py'
PYTHONPATH=src:tools python3 -m unittest discover -s tests -p 'test_install_cli.py'
```

Review the actual tagged `plan.py` (`BACKENDS`, `DEFAULT_ACCESS`, plan stage construction), `op_template.py` (`_access`, `_options`, `_c8`, `_confirm_bootstrap`, `_revert`, `uninstall`), and tagged CLI guards. Assert TLS only, netconf only, no install-side removal stage, no access-mode prompt, no tunnel-based fallback. `netconf-removal` references can legitimately remain for uninstall/old receipts; a grep match is not proof of a regression. The source diff and matching rebuilt op close the gap between docs and executable. Record negative CLI unit-test coverage for obsolete switches, not device commands (M4 takes no arguments). Test failures, skipped relevant tests, or reproducibility differences block A0 until dispositioned.

**If no qualifying published tag exists:** leave A0 BLOCKED and request the normal release workflow and reviewed release-record PR. An owner-approved reproducible local build may be used for a separately labeled exploratory exercise (never as a released artifact). Pin both source and artifact hashes independently; stage the bundle locally, do not let an unpublished tag fetch from GitHub. Do not claim published-release provenance or count such a run as satisfying this runbook's release gate. Do not publish a release or create a tag as part of this runbook.

## 4. Stage the local artifacts (Unit 0)

Preferred first path: stage both verified files through legacy SCP, avoiding GitHub reachability on the device as a dependency. CLI-only remote-copy path is a separate subcase, not a fallback that changes evidence silently. Both use the same A0-approved hashes. Do not overwrite existing files; if present, compare ownership, hash, and whether any configuration references them. Stop on unexpected prior state.

From verifier/SSH client in the verified assets directory:

```sh
U='<installer-account>'; IP='<management-ipv4>'
ssh -o StrictHostKeyChecking=yes "$U@$IP"
# Exit CLI back to the workstation after verifying host identity.
scp -O -o StrictHostKeyChecking=yes jwicket-install-op.py "$U@$IP:/var/db/scripts/op/jwicket-install-op.py"
scp -O -o StrictHostKeyChecking=yes jwicket.py "$U@$IP:jwicket.py"
```

Native Windows PowerShell (download files through the approved tag; the main record is separately pinned by the verifier; no Python/WSL on Windows):

```powershell
$U = '<installer-account>'; $IP = '<management-ipv4>'
$Tag = '<approved-published-post-D27-tag>'
$RecordRef = '<A0-full-main-record-commit>'
$Base = "https://github.com/robertsonc/jwicket/releases/download/$Tag"
curl.exe -fL -o jwicket-install-op.py "$Base/jwicket-install-op.py"
curl.exe -fL -o jwicket.py "$Base/jwicket.py"
curl.exe -fL -o main.sha256sums "https://raw.githubusercontent.com/robertsonc/jwicket/$RecordRef/docs/releases/$Tag.sha256sums"
foreach ($f in @('jwicket-install-op.py','jwicket.py')) {
  $lines = @(Get-Content main.sha256sums | Where-Object { $_ -match ('^[0-9a-fA-F]{64}\s+' + [regex]::Escape($f) + '$') })
  if ($lines.Count -ne 1) { throw "Missing or ambiguous record: $f" }
  $expected = ($lines[0] -split '\s+')[0]
  $actual = (Get-FileHash -Algorithm SHA256 $f).Hash
  if ($actual -ine $expected) { throw "SHA-256 mismatch: $f" }
  Write-Output "$actual $f"
}
ssh -o StrictHostKeyChecking=yes "${U}@${IP}"
# Exit Junos CLI before continuing in PowerShell.
scp -O -o StrictHostKeyChecking=yes jwicket-install-op.py "${U}@${IP}:/var/db/scripts/op/jwicket-install-op.py"
scp -O -o StrictHostKeyChecking=yes jwicket.py "${U}@${IP}:jwicket.py"
```

Check every `curl.exe`/`scp` exit status; stop on failure. First establish verified `known_hosts` via the console fingerprint; strict checking is not a substitute for checking initial trust. Use a current Windows OpenSSH with `-O`, or PuTTY `pscp -scp` with verified saved host key; do not weaken host-key checking. The relative SCP destination landing in U's actual home is inferred in the guide; validate it with `pwd`, `$HOME` and file listing below.

CLI-only remote-copy subcase (only if the lab owner approves HTTPS egress; no `op url`):

```text
file copy https://github.com/robertsonc/jwicket/releases/download/<TAG>/jwicket-install-op.py /var/db/scripts/op/jwicket-install-op.py
file checksum sha-256 /var/db/scripts/op/jwicket-install-op.py
file list /var/db/scripts/op detail | no-more
```

Stop unless SHA equals OP_SHA from A0, not just SHA256SUMS from the release page. This measures `file copy https://` including redirects; it does not establish Junos certificate-validation semantics. For a device-pull bundle test, ensure no `jwicket.py` is in U's home; after gate the op's file-copy RPC uses its embedded per-tag URL and stages the bytes, checks BUNDLE_SHA and size. If the pull fails (exit 7), preserve evidence, verify revert, then start a new SCP-staged test; don't silently change methods within one run.

Verify in operational CLI and operator shell:

```text
file checksum sha-256 /var/db/scripts/op/jwicket-install-op.py
file list /var/db/scripts/op detail | no-more
```

```sh
start shell sh
id
ls -ld "$HOME" /var/db/scripts/op
ls -l /var/db/scripts/op/jwicket-install-op.py "$HOME/jwicket.py"
# For the home-copy path only:
chmod 644 "$HOME/jwicket.py"
exit
```

If needed and only for a verified, unconfigured, U-owned op file, set mode `chmod 644 /var/db/scripts/op/jwicket-install-op.py` in the operator shell and recheck. No root chown workaround for an unexpected installer transfer owner. For the home-copy path, in operational CLI use `file checksum sha-256 <actual-home>/jwicket.py`; expect BUNDLE_SHA. File must be regular, U-owned, not group/other-writable or symlink. Record actual owner/mode immediately after each transfer and after any permitted correction. The source reads home bytes once with `O_NOFOLLOW`/`fstat`; a mismatch or unsafe home copy must stop (exit 7), not fetch another copy. Never pin an unverified hash. No fixed `/var/tmp` staging.

## 5. Bootstrap, refusals and automatic rollback (A1–A4)

### 5.1 Standard bootstrap, run anew for each fresh case

This is the guide's exact M4 A–D sequence. Before B, check committed `language` and op stanza against baseline; never replace a foreign language or an existing op pin in the fresh path. S1 enables unsigned super-user-owned Python generally, so its window is a posture change even before the lab gate. Reserve the window; no other commits. A `commit check` can confirm a pending commit on Junos: **never run it**. Record UTC, rollback deadline and comment. CLI session stays open until the executor reports confirmation or rollback.

Unit A (operational -> configuration mode):

```text
configure exclusive
run show system commit | no-more
```

STOP for pending confirmed, requested/scheduled/prepared or unreadable state. Exit without a commit. Unit B (only two lines; OP_SHA is verified 64 hex):

```text
set system scripts language python3
set system scripts op file jwicket-install-op.py checksum sha-256 <OP_SHA>
show | compare | no-more
```

Only S1 (if absent) and S14 may be added. Junos may group the diff in braces. If anything else appears, `rollback 0` then `exit`; do not commit. Unit C, then D:

```text
commit confirmed 10 comment "jwicket-bootstrap op"
exit
```

Keep the same CLI connection open. In operational mode, within ten minutes:

```text
op jwicket-install-op.py
```

Record whether `.py` suffix works and exact console behavior. No arguments. If the command is refused or spelling does not work, let bootstrap roll back and log the gap; do not try alternative trust models. The script checks Python >= 3.7, `jcs`, on-box PyEZ, running account; it uses local `Device()` and `Config(dev, mode="exclusive")`. It must show a plan and warnings before the hostname gate. An approved veriexec prompt may precede the plan; type the exact live output, never invent it. On a fresh install it asks for the listen IPv4, not an access mode. A hardware override is typed only if appropriate and approved, followed later by the separate `lab only` gate. A rejected case never receives the correct hostname.

### 5.2 Refusal cases (before a successful install)

| ID | Initial condition and action | Expected observation |
| --- | --- | --- |
| A1 | Directory absent, op and bundle staged; run §5.1, type the real management IP when asked | R-STATEDIR; may additionally report missing certificate. No install writes or confirm; bootstrap remains pending then rolls back. Root's step printed. |
| A2 | Root-created directory exists, but mode 0750 (not 0700); no TLS pair needed for this refusal. Use same bootstrap, real IP | R-STATEDIR, no confirm/write. Reset mode only after rollback as root. Repeat with trusted mode 0700 but absent pair: TLS preflight refuses with certificate unit; wait for rollback before creating the pair. |
| A3 | Trusted state directory and valid pair from §6; run §5.1; at the hostname gate press Enter | Gate cancellation (exit 3 if exposed); no transfer/stage writes/confirm. Repeat with deliberately wrong hostname if owner requests. |
| A4 | Trusted state and valid pair, but safe deliberate home-bundle mismatch (§5.4); run bootstrap and op | Integrity refusal (exit 7 if exposed), no bootstrap confirm; no fetch fallback. Restore original verified home copy after rollback. |

For each case capture snapshots before Unit C, after `op`, and after automatic rollback. Use a second read-only session to check `show system commit | no-more`, `show configuration system scripts | display set | no-more`, `show configuration system extensions | display set | no-more`, `file list /var/db/scripts/jet detail | no-more`, `file list /var/db/jwicket detail | no-more`. Wait for actual rollback (at or before ten minutes, allow observation margin, do not confirm). `show log messages | match "UI_COMMIT_NOT_CONFIRMED|automatic rollback" | last 20` (if permitted; redact). Verify S1/S14 restored to prior state, no JET files or daemon created, no stage comment or bootstrap confirming comment. The **operator-staged** op, home copy, root-made directory and certificate, if present before this case, are not expected to be automatically removed. Do not treat these as installer leaks. CLI prompt or Unix exit status may differ; record exact observed message; if no exit status is exposed, mark it not observable. Do not start a new case while any confirmed commit is pending.

### 5.3 Foreign pending commit and op checksum (separate approved negative cases)

These are isolated optional-but-important Q-INST-03/02 evidence; do not run concurrently with the positive path. Use the clean disposable clone and a separately approved harmless lab-only change. For a same-user wrong-comment bootstrap negative, perform Unit A/B but use `commit confirmed 10 comment "m4-negative-not-bootstrap"`, then `exit` and `op jwicket-install-op.py` within the window. Expect R-PENDING and no confirm; wait for automatic rollback. For a wrong-user pending test, use another approved administrator to issue the otherwise identical confirmed bootstrap; run `op` as U. Expect R-PENDING, no confirm. Do not stage or read another user's rollback data in the installer. Record whether the platform allows the case and whether the installer can start; an inability to reach the guard is not a pass. Never manually confirm a pending commit to make the test proceed.

For a local op checksum enforcement challenge, use the known-good file and an intentionally incorrect 64-zero configured hash in Unit B instead of OP_SHA, in an isolated disposable snapshot only. Review exact diff; Unit C/D unchanged. Invoke `op jwicket-install-op.py`. Expected: Junos refuses the op (at commit or invocation) before its installer banner/logic; never run modified or untrusted bytes. Capture exact refusal and wait for rollback. Do not accept an op execution with the wrong pin. This tests local op integrity, not JET checksum enforcement; successful JET pins in A5 and a separate approved Q-INST-02 negative challenge are distinct. Do not replace an active configured JET file to force an error.

### 5.4 Corrupt home copy without touching installed paths (A4)

Only on clean disposable device with a staged home copy and no running installation. In U's shell:

```sh
start shell sh
cd "$HOME"
# First ensure jwicket.py is the verified staged file, and jwicket-m4-good.py does not exist.
mv jwicket.py jwicket-m4-good.py
cp jwicket-m4-good.py jwicket.py
printf '\n# M4 negative integrity test\n' >> jwicket.py
chmod 644 jwicket.py
exit
```

Run §5.1, observe refusal before any install writes, and wait for rollback. Then restore only the test-owned file:

```sh
start shell sh
cd "$HOME"
rm jwicket.py
mv jwicket-m4-good.py jwicket.py
exit
```

Recompute `file checksum sha-256 <actual-home>/jwicket.py` and compare BUNDLE_SHA. This intentional mismatch never runs the daemon. If the op writes/executes mismatched bytes, stop and restore snapshot after evidence preservation. Unsafe home-file permissions or symlink may be tested separately using disposable copies only; never create a planted link to unrelated data.

## 6. Root's one-time directory and operator TLS certificate

For A1 first test absence, then after automatic rollback use the approved root console/shell procedure (root credential never supplied to J-Wicket). First confirm that the path does not exist. Root shell, not CLI:

```sh
mkdir -m 700 /var/db/jwicket && chown <U> /var/db/jwicket
ls -ld /var/db/jwicket
```

For A2 only, deliberately set `chmod 750 /var/db/jwicket`, run refusal case, wait for rollback, then root `chmod 700 /var/db/jwicket`. Exit root shell. As U operational CLI, `file list /var/db detail | no-more` must show `drwx------`, owned by U, actual directory not symlink. If an existing directory is found, inspect separately and preserve it; do not blindly create/chown or follow a symlink. Installer cannot create/delete it. A super-user class account's inability to create under `/var/db` was observed on SRX4100; collect current target evidence without escalating installer privileges. No root installation.

As U (not root), on clean state with no TLS pair, generate the exact guide's pair using the actual management IPv4. On-box only; ensure no symlink or existing files first. Do not print or export the key. `openssl -addext` may differ by platform; unsupported syntax is a blocker, not a reason to omit SAN.

```sh
start shell sh
cd /var/db/jwicket
umask 077
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 90 -keyout tls.key -out tls.crt -subj /CN=<IP> -addext subjectAltName=IP:<IP>
chmod 600 tls.key
chmod 644 tls.crt
openssl x509 -in tls.crt -noout -fingerprint -sha256
openssl x509 -in tls.crt -noout -subject -issuer -dates -ext subjectAltName
ls -ld .
ls -l tls.key tls.crt
exit
```

Verify RSA 2048 (public certificate inspection if needed, `openssl x509 -in tls.crt -noout -text`), self-signed, SAN IP matches listen address, dates valid for 90 days, correct owner/modes and 0700 directory. Record the colon-separated SHA-256 **certificate fingerprint (DER)** separately from `file checksum sha-256 /var/db/jwicket/tls.crt` (PEM file bytes); these are not the same. The op reads the cert only; fingerprint must match shell and browser. The op source requires cert U-owned and not group/other-writable; the runbook requires exact 0644 for spec parity. If key is exposed or wrong mode, stop and create a new pair; do not reuse a potentially disclosed key. Never show, hash for evidence, upload or download `tls.key`. A failed/partial pair is not used. Certificate renewal is an operator action; do not regenerate during idempotency.

## 7. A5 — positive fresh install

Re-run §5.1 after A1–A4 pass and all rollback windows close. At op prompts: record veriexec; enter actual IP; review printed plan, warnings, production signs, provenance `operator-hash` tied to A0 P-C evidence, file modes and changes. Stop for unexpected overrides, new statements outside the planned set, unexpected group layout, non-management bind or receipt ambiguity. Type the independently known HOST only after reviewing plan; on approved hardware, type `lab only` personally after HOST. Record timestamps and exact prompt sequence. The op confirms only its exact pending bootstrap from same account/comment/delta, with K2 = op script running and K1/C10 re-read. Check that `jwicket-bootstrap op confirmed` is recorded and no pending bootstrap remains. **Do not manually confirm.**

Expected direct install, from Spec 006 §§7.3, 7.5, 7.6 and op source: diagnostics entries `jwicket_selftest.py` and `jwicket_probe.py` with U and BUNDLE_SHA; daemon `jwicket.py` with U, BUNDLE_SHA, `daemonize`, `respawn-on-normal-exit`. Add `system services netconf ssh` in diagnostics if absent; retain pre-existing or newly added NETCONF throughout. No JET `routing-instance` statement, no `allow-url-for-python` or forwarding config added. Files copied via staging `jwicket-next.py`; all three JET copies are regular files, 0644 U-owned, exact same BUNDLE_SHA (not links). `jwicket.ini` 0600 with TLS and `backend = netconf`; `routing_instance = mgmt_junos` only on profile B. No new lab-token file. Capture status after each completed stage if possible from separate read-only session; do not run a write or confirmation command during installer stages.

| Check | Required evidence |
| --- | --- |
| K1/K2, C10/C11 | Exact own bootstrap, readback no pending; only expected touched subtrees and history; every stage commit confirmed then confirming commit; no extra commit by another user/session |
| C2 | Fresh `selftest-result.json`, `ok: true`, exact version and full payload SHA-256; no stale file accepted |
| C3 | Fresh `probe-result.json`; Python >= 3.7; `http.server`, `json`, `hmac`, `threading`, `jnpr.junos`, `lxml`, `ncclient`, `paramiko`, `ssl` all OK; record actual module versions when present |
| C4 | Exactly one new listening line after commit: actual IP:9443, TLS true, backend netconf, expected routing instance, version and first 16 payload hex |
| C5 | Exactly one new audit start event, same version and payload identity |
| C6 | No new `startup-refused.txt` |
| C7 | Same running PID at two status reads 30 s apart; no additional start line |
| C8 | M4 default-instance on-box pinned HTTPS observation; `mgmt_junos` explicitly NOT AVAILABLE. External pinned HTTPS §8 required for both; no SSH channel |
| C10/C11 | Structural committed delta and history correct for diagnostics/runtime. Required checks pass with >= 60 s remaining in 5-minute stage windows. Missing/failed required check must not be confirmed |

C1 reserved; C9 retired; C12/C13 apply to revert/uninstall. Source uses D2 result files, so don't accept an unchecked diagnostic. Any unsupported checksum syntax or checksum mismatch is a failure; M4 has no qualifying `--no-jet-checksum` or `--accept-unchecked-diagnostics` workaround. If exit 0 but final receipt or uninstall unit failed to write, installation may still be active: treat as FAIL for qualification, preserve and recover using §11. The source's final-file write failures do not force a revert or nonzero code. Never trust the exit banner alone.

After positive run, record CLI:

```text
show system commit | no-more
show configuration system scripts | display set | no-more
show configuration system extensions | display set | no-more
show configuration system services netconf | display set | no-more
file list /var/db/scripts/jet detail | no-more
file list /var/db/scripts/op detail | no-more
file list /var/db/jwicket detail | no-more
file checksum sha-256 /var/db/scripts/jet/jwicket.py
file checksum sha-256 /var/db/scripts/jet/jwicket_selftest.py
file checksum sha-256 /var/db/scripts/jet/jwicket_probe.py
file checksum sha-256 /var/db/scripts/op/jwicket-install-op.py
file checksum sha-256 /var/db/jwicket/jwicket.ini
file checksum sha-256 /var/db/jwicket/tls.crt
file show /var/db/jwicket/jwicket.ini | match "^(bind|port|allowed_hosts|routing_instance|tls_cert|tls_key|backend) =" | no-more
file show /var/db/jwicket/selftest-result.json | no-more
file show /var/db/jwicket/probe-result.json | no-more
file show /var/db/jwicket/install-receipt.json | no-more
file show /var/db/jwicket/uninstall-cli.txt | no-more
show extension-service status jwicket.py | no-more
show extension-service status jwicket.py | display xml | no-more
```

Repeat the last two status commands after 30 seconds. Capture logs/audit in restricted evidence (redact user names and any session identifiers before export); check exact new entries and absence of refusal file. `install-receipt.json`, `uninstall-cli.txt` must exist and be 0600 U-owned; record hashes and content (review for secrets). `jwicket.ini` 0600; only read named non-secret keys, never key or token content. If any `jwicket-next.py` or `jwicket-prev.py` remains unexpectedly, fail or explain with source/receipt. Record D2 result file mode 0600 and owner. Keep diagnostics copies as intended. Explicitly record no op-created workstation receipt. If `file list`/checksum replies cannot establish owner, mode or hash, classify unknown/FAIL, not pass.

## 8. A6 — external TLS, management routing and end-to-end NETCONF

M4 stays in the default routing instance so that its own local NETCONF works; `jcs.set_routing_instance` changes process-wide state and broke local NETCONF to `127.0.0.1:830` on the reference SRX4100. `op_template._c8` therefore reports NOT AVAILABLE for a management-instance listener and does not attempt to switch routing instances. With default routing, inability to connect may also produce NOT AVAILABLE; C8 is non-required for M4 commit confirmation, and any failed check actually reported must be investigated. A confirmed install does not establish browser reachability. The runbook independently requires the equivalent of C8 after confirmation and before any login, followed by a real sign-in. If this fails, preserve evidence and explicitly uninstall/recover; do not assume a confirmed runtime commit rolls back automatically.

### 8.1 Verify certificate before sending credentials

From allowed source, open `https://<IP>:9443/` in the browser. Inspect the presented leaf certificate details before proceeding past its self-signed warning. Match SHA-256 certificate fingerprint exactly against §6 and op output; match IP SAN and valid dates. Stop on mismatch, name mismatch, wrong build or unexpected certificate; do not click through or enter credentials. Record screenshot of fingerprint and SAN/dates, no credentials. Browser UI varies; use its certificate viewer or a separate verified client if fingerprint inaccessible. Record the browser and OS. Never use `curl -k`, disable browser TLS verification globally or install a global trust root.

From allowed workstation (optional convenience, use verified SSH to copy only public certificate):

```sh
U='<installer-account>'; IP='<management-ipv4>'
scp -O -o StrictHostKeyChecking=yes "$U@$IP:/var/db/jwicket/tls.crt" ./m4-tls.crt
openssl x509 -in m4-tls.crt -noout -fingerprint -sha256 -dates -ext subjectAltName
# Verify against independently recorded §6 fingerprint before the next command.
curl --noproxy '*' --cacert m4-tls.crt --connect-timeout 5 --max-time 15 \
  -sS -D c8-headers.txt -o c8-session.json -w 'HTTP %{http_code}\n' \
  "https://$IP:9443/api/session"
```

Native Windows PowerShell can use `scp -O -o StrictHostKeyChecking=yes "${U}@${IP}:/var/db/jwicket/tls.crt" .\m4-tls.crt`, `certutil -dump .\m4-tls.crt` (inspect SHA-256 certificate fingerprint if displayed, not SHA-1) and `curl.exe --noproxy "*" --cacert m4-tls.crt --connect-timeout 5 --max-time 15 -sS -D c8-headers.txt -o c8-session.json -w "HTTP %{http_code}\n" "https://${IP}:9443/api/session"`. Browser must also show matching SHA-256. If Windows TLS backend doesn't support PEM trust, use the independent verifier below or the companion Python script on an approved jump host; keep Windows browser test separate, no WSL needed to install. Do not treat a curl trust error as success. The curl convenience test uses certificate trust and hostname verification, whereas the following verifies the exact peer fingerprint on the same connection that sends the request, matching C8's pin model. Capture both where feasible.

### 8.2 Exact independent C8 pin (mandatory)

Run the companion `jwicket-m4-c8.py` from an allowed verifier host with Python 3.7+ and network reachability to IP:9443. It uses standard library TLS, compares the leaf DER SHA-256 **before any HTTP bytes**, rejects mismatches and compares HTTP 200, JSON version and `build`. No password, cookies, SSH forwarding, or trust-on-first-use. The pin is the independently recorded §6 fingerprint, not the certificate fetched from the network. The script intentionally uses the fingerprint rather than CA/hostname verification, as C8 does; independently verify SAN and expiry in §8.1. Run the negative pin first, then valid pin:

```sh
IP='<management-ipv4>'; VERSION='<bundle-version-without-v>'; BUILD='<first-16-payload-hex>'
PIN='<colon-separated-SHA-256-from-on-box-shell>'
python3 jwicket-m4-c8.py "$IP" "$VERSION" "$BUILD" 0000000000000000000000000000000000000000000000000000000000000000
# Expected nonzero / PIN MISMATCH before request. If not, stop.
python3 jwicket-m4-c8.py "$IP" "$VERSION" "$BUILD" "$PIN"
# Expected exit 0, exact fingerprint, TLS 1.2+ and HTTP 200, version/build match.
```

On default-instance A record op C8 PASS/NOT AVAILABLE/FAIL exactly and compare to external result; NOT AVAILABLE is not an on-box pass and leaves that subcheck open. On B expected op C8 NOT AVAILABLE with the specific mgmt_junos reason, external C8 PASS. If the op actually uses SSH forwarding or moves its own routing instance, fail D27. Verify external allowed and denied source separately. On both Windows and Linux use `Test-NetConnection <IP> -Port 9443` or `nc -vz -w 5 <IP> 9443` from each designated source (verify utility options on that host). Denied management source and data-plane sources must not reach 9443 on management or revenue addresses. Record source IP, route/filter counters or logs when available, time, and result. Allowed path must work concurrently. Do not treat `Host` rejection as an ingress filter. Optional from allowed host, after valid pin and public cert trust: `curl --cacert m4-tls.crt --noproxy '*' -sS -o /dev/null -w '%{http_code}\n' -H 'Host: wrong.invalid:9443' "https://$IP:9443/api/session"` should yield 421; no credentials. Do not alter ingress policy to get a pass.

### 8.3 Sign-in verifies the backend beyond C3

C3 proves modules, not end-to-end NETCONF authentication/authorization. From the pinned browser, sign in with an approved named non-root Junos operator account (not necessarily U; use existing authorized read-only account if available). Open one supported read view (e.g. sessions summary) and compare with `show security flow session summary | no-more` run under the same permitted account; record timing and expected counter drift. Sign out. Where available, verify a restricted account's denied read is denied rather than empty success; no privilege escalation or write tests. Record successful auth, actual read, denial if tested, sign-out, corresponding sanitized audit events. Keep NETCONF SSH enabled; use no lab-token or alternate backend. If authentication fails on vSRX because local NETCONF cannot be reached, record actual 503/error and device log, mark this platform FAIL/BLOCKED; the proposed adaptive profiles (AC-006-45–50) are not a stock M4 workaround. This is an installer reachability/auth smoke test, not full Q-AUTH/G1.

## 9. A7 — idempotency and A8 — induced runtime failure

### A7 Same artifact, same address, same pair

From installed state run only `op jwicket-install-op.py`; do not run Unit A–D or re-copy configured paths. At installed prompt press Enter (not `uninstall`); at listen-address prompt use same IP/default. Expect `Nothing to change` and read-only checks; compare before/after commit history, exact config, daemon PID, JET hashes, receipt/INI/TLS PEM hashes and certificate fingerprint. Logs may grow due to normal activity, not a new start. No new commit, transfer, new key or restart; no automatic regeneration. Verify external C8 again, because on-box mgmt C8 stays unavailable. If code asks for a change gate despite an apparently identical install, inspect plan; stop rather than force rerun. Record exit 0 if exposed or actual result. Any unplanned change is FAIL.

### A8 Runtime health failure and revert

Use a clean disposable clone (or complete A9 uninstall and restore exact clean baseline first), with approved verified artifacts and correct directory, then generate an on-box lab TLS pair for BAD_IP using §6 commands, replacing IP with BAD_IP. This is a deliberately nonfunctional management-address test, never a bind to another actual interface or active host. Verify BAD_IP is assigned to no interface using `show interfaces terse | no-more`; verify no route/use that could expose it and owner approval. Do not run on production or shared traffic. Use an isolated snapshot. Record the pre-bootstrap baseline including manually created pair. Run Unit A–D then `op`; enter BAD_IP; review expected plan, type hostname personally. Expected bootstrap and diagnostics confirm, runtime commit confirmed 5 minutes, startup fails to bind (C4 and/or C6, exact result observed). The op must not confirm failed runtime; if prompted `rollback`, press Enter to test natural rollback. Allow deadline and recovery observation, no other writes or `commit check`. Record actual stage failure, timestamps, automatic rollback, revert-stage diff/commit and its checks, and exit 5 if visible. The same `rollback` prompt can be exercised on a separate run with owner approval; do not substitute immediate rollback for the deadline test.

Compare snapshots against this case's baseline: runtime and diagnostics JET entries removed, no running listener/PID, newly created files removed only when no committed path references them; the bootstrap's owned additions are reverted where history proves ownership. Daemon-written logs/audit, D2 result files and `startup-refused.txt` may be intentionally retained by M4; the manually staged op/home copy, TLS pair, state directory and conservatively retained shared statements may remain. Record exact `Stays:`/revert output and distinguish retained evidence from unexpected residue. NETCONF must not be removed as an install stage; distinguish any revert of a failed run's owned additions from the normal D27 success path. Any unexplained config difference, failure to observe rollback, exposed listener, or stray process is FAIL. Do not label a manual cleanup as a successful automatic revert. If A8 can't reach runtime (e.g. module failure), mark A8 blocked by that earlier failure, not pass. After evidence capture restore the clean snapshot or use reviewed recovery (§11); do not reuse BAD_IP's certificate for positive runs. Reinstall verified tag with correct pair and repeat A5/A6 to demonstrate recovery.

## 10. A9 — stock M4 uninstall, then separate restoration

Save evidence before removal. Op uninstall does **not** fetch evidence to a workstation automatically. Use verified SSH/SCP or CLI `file show` to capture allowed public/sanitized files: `jwicket.log`, `audit.jsonl`, `selftest-result.json`, `probe-result.json`, `startup-refused.txt` if present, `install-receipt.json`, `uninstall-cli.txt`; file lists and hashes for all installed paths except the private key/token. Keep raw restricted, redact before publishing. Never collect `tls.key`, lab-token, raw credential/cookie or unrelated secrets. Keep the named account available until daemon gone.

On a running M4 installation, operational CLI:

```text
op jwicket-install-op.py
```

At `J-Wicket is installed...`, type `uninstall`. If veriexec fallback appears first, type the actual captured state. Review removal plan, any overrides, all `Stays:` lines, and evidence warning. Type hostname, then `lab only` on approved hardware. Do not re-bootstrap or use M1's `--remove-shared`. M4 supports no options. Expect an uninstall `commit confirmed` with C12 (J-Wicket stanzas absent), C10/C11, confirm; then C13 two affirmative no-process reads 10 seconds apart (may make one fixed `extension-service-stop` if still running) before file deletions. If process state is unknown/running, exit 8 and keep files. Capture exact reply XML/status and timeline; mere command error is not proof of absence. No recursive delete.

Re-run §2.1 baseline snapshot and check from allowed workstation:

```text
show system commit | no-more
show configuration system scripts | display set | no-more
show configuration system extensions | display set | no-more
show configuration system services netconf | display set | no-more
show extension-service status jwicket.py | no-more
show extension-service status jwicket.py | display xml | no-more
file list /var/db/scripts/jet detail | no-more
file list /var/db/scripts/op detail | no-more
file list /var/db/jwicket detail | no-more
```

Repeat status after 10 seconds; external `Test-NetConnection <IP> -Port 9443` / `nc -vz -w 5 <IP> 9443` must fail from previously allowed source. SSH and original management/NETCONF remain available. Check exact named artifacts absent: JET daemon, diagnostic copies, next/prev staging; configured op stanza and op file; `jwicket.ini`, `.prev`, `tls.key`, `tls.crt`, receipt, uninstall unit, D2 files, startup refusal, logs/audit and rotated known names, old lab-token/lab-ca only if applicable. `/var/db/jwicket` itself remains. Unknown files are preserved; unrelated configuration and files unchanged. If an owner-approved harmless sentinel (e.g. `m4-operator-sentinel.txt`) was placed before install in U's directory, verify it survives and remove it only in separate cleanup. The home copy is operator-staged, not part of installer-owned deletion. Verify **all** actual state; source `_verify_removed` checks JET directory only and can print remaining files without a failing exit. Exit 0 is not sufficient, particularly given the owner-reported dev6 vSRX M1 uninstall left config behind. A stock M4 uninstall leaving an owned stanza, file, process or port is FAIL even if manual cleanup succeeds. If op file was removed and partial uninstall remains, use saved uninstall units only after inspecting current state; never blindly re-bootstrap or re-run a stale plan.

Shared state: M4 has no workstation receipt, so `language python3`, `netconf ssh`, and any pre-existing shared statements stay conservatively; this is expected. Record whether each existed before and why it was retained. No installer removal of NETCONF. To restore clean lab baseline, owner may separately remove **only** shared statements proven introduced by this run, if no other scripts/clients use them. Keep pre-existing values, filters, SSH and account. Example (only if both were absent in baseline, no other Python scripts present or configured, no NETCONF clients depend on it, and owner explicitly approves):

```text
configure exclusive
run show system commit | no-more
delete system scripts language python3
delete system services netconf ssh
show | compare | no-more
commit confirmed 5 comment "m4 lab restore shared baseline"
exit
```

Omit each delete if not independently authorized. Verify exact diff before commit. From console, verify management SSH and baseline scoped config; if correct and still within window, in CLI `configure exclusive`, `commit comment "m4 lab restore shared baseline confirmed"`, `exit`; otherwise let rollback. This is **manual restoration**, not a stock M4 test result; do not use it during install or when another pending commit exists. Keep NETCONF if baseline enabled or any dependency exists. Only after verifying process absent, clean directory and ownership, remove operator-staged home copy and optional known sentinel in U's shell (exact filenames, no glob) and root `rmdir /var/db/jwicket` if this run created it and it is empty; `rmdir` refuses nonempty. If an unconfigured staged op file remains after an aborted run, remove only that exact run-created file after checking no reference; if stock uninstall was supposed to remove it, record defect first. Use `file delete /var/db/scripts/op/jwicket-install-op.py` only after verified absence of config/process reference and owner approval. Do not delete unrelated script files or rollback history. Dedicated account removal, if desired, is a separate owner-reviewed config change after no process runs. Final snapshot and diff against original baseline; no live J-Wicket listener, no unexpected state, lab management preserved.

### A10 Version transition

Spec 006 §6.5 says re-pinning the op in place is R-PENDING (own bootstrap recognizes additions, not re-pin). Do not replace a configured op script or change its checksum in place. After successful uninstall/restore, repeat A0–A6 with a second post-D27 published tag and new verified op/bundle. Validate new payload, external C8 and sign-in; uninstall and restore. Report as **uninstall/reinstall version transition**, not in-place upgrade. If no second tag, mark BLOCKED; if AC-006-42 requires in-place upgrade for M4, owner must disposition the design limitation before claiming that AC. No matrix/gate update on the basis of one fresh install.

## 11. Stop and recovery rules

- Stop immediately for wrong device/host key/certificate/hash, non-enforcing veriexec, unexpected user/permissions, unauthorized exposure, another pending commit, unknown process state, unrelated configuration change or unsupported security check. Do not weaken controls to get a pass. Stop if continuous management pings lose >5 in a row or new unexplained alarms occur; this threshold follows the previous SRX4100 test plan as a proposed lab safeguard, not a product requirement. Restore via console/snapshot if access is lost.
- Before the gate, the manual bootstrap is the only committed change; leave it unconfirmed. Never confirm or run `commit check` to test access. Record deadlines and verify Junos rollback, not just disappearance of the prompt. A foreign commit could confirm the bootstrap; freeze other changes and report if it occurs. If session drops after confirmed commit, reconnect read-only and do not confirm from a new session. If someone else's pending commit appears, do not send a revert commit that would confirm it.
- After a failed installer stage: capture output, `startup-refused.txt` and logs before cleanup, await rollback and installer revert; verify exact prior state and process. If the executor prints recovery units, compare them with current state, verify no foreign pending changes, and apply only owner-approved scoped recovery. No blanket `rollback 1` (index may refer to another commit), no recursive removal. A snapshot restore or known-good config via console is a separate recovery action and does not cure the failed test.
- If exit 8 or unknown process status: do not delete files or account. Re-read CLI status/XML and socket state. If an actually listed PID remains after J-Wicket stanza removed, owner may approve `request extension-service stop jwicket.py` (capture response; platform syntax not yet established for M4), and if still present a verified exact PID `kill <pid>` in shell per deploy-lab; recheck twice and use saved reviewed cleanup units. Do not kill a stale/unverified PID. Escalate if ambiguity remains. Preserve original failure status.
- External C8 or sign-in failure after a successful confirm is a lab failure; uninstall explicitly (or approved restore if stock removal fails). A successful on-box commit is not end-to-end qualification. No manual TLS/NETCONF workaround counts as stock behavior.

## 12. Acceptance and evidence ledger

All rows start NOT RUN; use PASS, FAIL, BLOCKED, NOT RUN, or NOT AVAILABLE (a specific subcheck only). A PASS must cite raw/sanitized evidence and exact artifact/device. Owner review is separate from certification.

| Test | Pass criterion | Evidence | Result |
| --- | --- | --- | --- |
| A0 | Published tag from main contains #82/#85; P-C or verified attestation; both hashes and deterministic reconstruction; D2/D3; relevant source/test review | tag/commit/record, hashes, build/test logs | BLOCKED at authoring: no verified post-D27 release |
| A1/A2 | Missing/untrusted state dir and missing pair refuse before writes/confirm; root creates correct directory | refusals, before/after config/listing, rollback | NOT RUN |
| A3 | Cancel/wrong gate leaves exact bootstrap unconfirmed and auto-rolled back | op transcript, history, timestamps, diffs | NOT RUN |
| A4 | Mismatched home bundle refuses before writes and no fallback; trusted pin unchanged | hash mismatch transcript, rollback, config/listings | NOT RUN |
| A3b | Foreign pending/wrong comment rejected, local op incorrect checksum rejected, no untrusted execution | separate negative logs, rollback | NOT RUN |
| A5 | Stock install verifies exact JET pins/files, stage checks, receipt/uninstall unit; no unauthorized writes; NETCONF retained, TLS only | all transcripts, C2–C11, files, hashes | NOT RUN |
| A6a | Default-instance C8 observation (on-box pass if available), mandatory external pin negative/positive, correct version/build, allowed source succeeds | op C8, c8 helper, cert, browser | NOT RUN |
| A6b | mgmt_junos C8 NOT AVAILABLE for correct reason; external C8 PASS; no process-wide switch, no tunnel | config, op transcript, external C8 | NOT RUN |
| A6c | Denied source/data-plane 9443 unreachable and management allowed source works; real named Junos login/read/sign-out succeeds | filter/routes, source tests, sanitized audit/browser | NOT RUN |
| A7 | Same artifact/address/pair yields no config/file write or restart; pinned HTTPS still works | snapshots, commits, same PID/hashes, read-only checks | NOT RUN |
| A8 | Approved runtime health failure triggers no confirm, deadline rollback and scoped revert, no unexpected artifacts; positive reinstall works | failure and rollback logs, diffs, residue ledger | NOT RUN |
| A9 | Stock uninstall C12/C13; no J-Wicket process/listener/stanzas or owned files; shared/unknown files preserved; manual cleanup restores baseline separately | before/after, two reads, evidence, cleanup diffs | NOT RUN |
| A10 | Second post-D27 tag uninstall/reinstall version transition, independently verified; no claim of in-place upgrade | second A0, install, C8, uninstall | NOT RUN |
| Windows | Native Windows operator path repeat with host-key, release digest, browser fingerprint and login, no WSL/M1 | client version, transcript, screenshot | NOT RUN |
| CLI pull | Unit 0 HTTPS copy and embedded bundle URL pull exercised independently; bytes checked, transport outcome explicit | CLI/RPC results, hashes, redirects if observable | NOT RUN |

Record subcheck coverage (actual RPC response shapes, file-copy/file-rename behavior, transfer ownership, local op veriexec read/prompt, JET positive checksum support, bootstrap and rollback, C8 availability) against Q-INST-01/02/03/05. Q-INST-02 negative JET start/respawn enforcement, CLI session-drop/foreign confirm behavior, raw XML of every RPC, GitHub certificate-validation semantics, alternate methods and group layout remain open unless separately tested under approved procedures. A real-device op run cannot automatically yield raw internal RPC XML; use approved sanitized capture/instrumentation separately and identify that instrumented run as such, never replace stock artifact or invent payloads. Do not mark those broader Q-items passed from this ledger alone.

A first stock M4 cell may be owner-verified when A0 and all applicable mandatory rows pass with attached evidence and discrepancies dispositioned. Explicitly distinguish partial platform coverage, unavailable on-box C8 (expected for B), any unresolved negative subcase, and pending second tag. No certification, `DEVICE_STATUS`, G1 or security-review status change by this runbook. Acceptance of the whole AC-006-42 remains an owner/governance decision across methods.

Use companion `jwicket-m4-evidence-template.md` once per cell and artifact. Proposed repository location after review: `docs/test-plans/m4-first-device-q-inst-06.md`, evidence `docs/evidence/<UTC-date>-<platform>-m4-q-inst-06/`. Do not publish secrets or raw unsanitized transcripts.

## 13. Source traceability

All repository links below refer to reviewed source or the relevant merged PR. The runbook adds lab gates, independent C8, negative scenarios and recovery checks; those are proposed procedures, not observed results.

- [PR #89 — December 8 installation entry point](https://github.com/robertsonc/jwicket/pull/89) (docs only; CLI-only/native Windows recommendation and unverified status).
- [Current install.md](https://github.com/robertsonc/jwicket/blob/main/docs/install.md); [pinned M4 units and C8](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/install.md#L826-L962); [provenance](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/install.md#L455-L512); [uninstall/revert](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/install.md#L1184-L1323).
- [Spec 006 §6.5 M4](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/specs/006-installation.md#65-m4-on-box-op-script-installer-run-locally); [§7.5–7.7 files, checks, bootstrap](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/specs/006-installation.md#L684-L825); [§17–18 criteria and qualification](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/specs/006-installation.md#L1960-L2043).
- [Governance D27](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/governance.md#L276); [Q-INST-06](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/governance.md#q-inst-06-end-to-end-per-method); [D27 decision #81](https://github.com/robertsonc/jwicket/pull/81), [implementation #82](https://github.com/robertsonc/jwicket/pull/82), [NETCONF removal stage cleanup #85](https://github.com/robertsonc/jwicket/pull/85); [dev6 release](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev6), [dev6 source vs #85](https://github.com/robertsonc/jwicket/compare/0e86c9da013d1fc777c2db54fbae4fbe578080d5...4e9ee0898e17eb05f37aa80454314d2ba0d91813).
- [op_template.py — veriexec, bundle source and access](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tools/jwicket_install/op_template.py#L888-L1065); [bootstrap confirmation and files](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tools/jwicket_install/op_template.py#L1294-L1431); [C8](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tools/jwicket_install/op_template.py#L1952-L1969); [diagnostics](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tools/jwicket_install/op_template.py#L2010-L2043); [final files and uninstall](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tools/jwicket_install/op_template.py#L2384-L2625).
- [plan.py](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tools/jwicket_install/plan.py), [build_op.py](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tools/jwicket_install/build_op.py), [test_install_op.py](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/tests/test_install_op.py), [release workflow](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/.github/workflows/release.yml).
- [Prior M1 lab plan](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/test-plans/srx4100-installer-q-inst-06.md), [December 7 evidence](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/evidence/2026-12-07-srx4100-installer-q-inst-06/README.md), [December 9 alpha decision (owner-reported vSRX M1 cleanup gap)](https://github.com/robertsonc/jwicket/blob/c3a629b0e79d0081abed882a5cdc10d5bcded709/docs/evidence/2026-12-09-dev6-standalone-alpha-decision.md).
