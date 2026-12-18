# J-Wicket @@TAG@@: LAB ONLY, pre-release, unsupported

**LAB ONLY. Pre-release. Unsupported.** J-Wicket is at its foundation stage and is not qualified for, or installable on, a production SRX: gate G1 has not passed ([governance](https://github.com/@@REPO@@/blob/main/docs/governance.md)), and neither has the security review (Q-SEC-01). Use it only on a lab device you are allowed to change: a disposable vSRX, or, with `--lab-hardware`, a physical SRX that carries only lab traffic.

> Only the workstation installer (M1) and its container (M3) have run on a device: one lab SRX4100, owner-verified, not certified. The other methods have not run on any device. Every device step stays uncertified until lab test Q-INST-06 is certified.

The line above is the installers' own status text, which every installer prints first. In `v0.1.0.dev5` it named only the workstation installer (M1); since `v0.1.0.dev6` it names its container (M3) too, after the QA sweep below ([governance D26](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/governance.md#25-decisions-pending)). Every run listed here is owner-verified only ([ADR 0017](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/adr/0017-sole-maintainer-interim.md)), never certified, and Q-INST-06 is not certified. The following runs were on one lab SRX4100 (Junos 25.2R1-S1.4, Python 3.7.10):

- J-Wicket, installed by hand, in November ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-11-24-srx4100-lab/README.md)).
- The workstation installer (M1), installing `v0.1.0.dev4`:
  - an install and an uninstall on 6 December ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-11-30-srx4100-dev4-status-replies/README.md));
  - a re-run, an induced failure and its revert, an uninstall and a reinstall on 7 December ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-07-srx4100-installer-q-inst-06/README.md)).
- The upgrade from `v0.1.0.dev4` to `v0.1.0.dev5` on 7 December ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-07-srx4100-dev5-upgrade/README.md)). The released dev5 installer failed safely at check C4: the commit that changes `jwicket.py`'s checksum does not restart J-Wicket on this device, so no new start line came. A second run, with a first fix, also failed safely at C4. A third run, from source with both upgrade fixes, passed. `v0.1.0.dev6` was the first release to ship those fixes: **the dev5 installer cannot upgrade a running J-Wicket on this device.**
- A QA sweep, also on 7 December ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-07-srx4100-qa-sweep-m3/README.md)). The released dev5 M1 uninstaller removed J-Wicket. Then the container (M3), built on a lab server from the attested dev5 wheel, installed dev5 afresh from there. That image ran only with `-e USER=app` added to its `docker run`, a fault fixed in `v0.1.0.dev6`.
- The upgrade from `v0.1.0.dev5` to `v0.1.0.dev6` by the container (M3), built on the lab server from the attested dev6 wheel and run with the guide's `docker run` unmodified, also on 7 December ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-07-srx4100-dev6-upgrade-m3/README.md)). The checksum commit did not restart J-Wicket; the installer sent one restart, checks C2 to C11 passed and both stages were confirmed.
- The upgrade from `v0.1.0.dev6` to `v0.1.0.dev7` by the container (M3) on 10 December, a daemon restart, a restricted operator's sign-in over verified TLS, and the removal by the M3 uninstaller, compared with the configuration before the upgrade ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-10-srx4100-alpha-exit/README.md)). The owner's Alpha Exit decision for `v0.1.0.dev7` does not apply to this tag.
- A fresh `v0.1.0.dev8` install by the container (M3) on 13 December, followed by the owner signing in over pinned HTTPS and confirming live reads ([evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-13-srx4100-dev8-install-m3/README.md)). This did not test a restart, sustained load or the new console views, and it does not qualify this tag.

There is no recorded run of any other method (M2, M4 to M6). On a vSRX, the published `v0.1.0.dev6` ran on a standalone vSRX 24.4R2.21 on 8 December, in a read-only browser-polling test (Q-LOAD-03, partial, not certified; [evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-08-vsrx-dev6-browser-polling/README.md)); that record does not say how it was installed. Separate [dev6 M1 evidence](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-08-vsrx-dev6-alpha-exit/README.md) records a fresh install on standalone vSRX 24.4R2.21 and a [manual baseline rollback](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-08-vsrx-dev6-documented-rollback/README.md) after stock uninstall left configuration behind. The dev6-only lab approval does not apply to this tag. [`docs/install.md`](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/install.md) labels each fact it relies on verified (by Juniper's documentation or by a lab run), inferred or unknown.

- Version: `@@VERSION@@`
- Source commit: `@@COMMIT@@`
- Built by `.github/workflows/release.yml` at that commit, and rebuilt byte for byte on Python 3.7 (the SRX's), 3.9 and 3.13 before publication.

## What changed since @@PREVIOUS_TAG@@

This is the `@@TAG@@` section of [`CHANGELOG.md`](https://github.com/@@REPO@@/blob/@@COMMIT@@/CHANGELOG.md), copied unchanged when these notes were built. A limitation found after publication is added there, not here.

@@CHANGES@@

## Known limitations

These hold for every pre-release until the documents linked here say otherwise; the section above lists this release's own.

- **Not qualified.** Gate G1 has not passed, and the internal security review (Q-SEC-01) has not run: no security reviewer is named (governance D1).
- **Owner-verified, never certified.** Every device result above was checked by the owner under the sole-maintainer interim ([ADR 0017](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/adr/0017-sole-maintainer-interim.md)). None is certified, and none counts toward a gate.
- **The daemon runs as the installing super-user-class account** ([risk R-17](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/governance.md#9-risk-register), governance D16): a compromise of J-Wicket is a compromise of the device, because that account can commit configuration. The installers refuse `root`.
- **`set system scripts language python3`.** Installing sets it when it is not already set. That lets any unsigned Python script owned by a super-user-class account run on the routing engine, not only J-Wicket: a change to the device's security posture. There is no signed package.
- **A self-signed certificate.** J-Wicket's TLS certificate is self-signed, so no certificate authority vouches for it: compare its SHA-256 fingerprint in the browser with the one the installer printed (or `openssl x509` printed, for M4) before you sign in.
- **Session lists are capped.** At normal routing engine load, J-Wicket lists flow sessions only when at most 500 match the request (`MAX_UNFILTERED` is 500, governance D25). Elevated or unknown load limits lists to 200 matches. High load requires a device filter with at most 100 matches per node. The [dev9 polling record](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/evidence/2026-12-15-session-polling/README.md) documents the previous build's load and a missed stop in the follow-up. Hardware qualification remains open.
- **High availability.** The installers refuse chassis clusters, Multinode HA and dual routing engines. In a lab retest on vSRX 24.4R2.21 on 2026-12-08, a restricted Junos operator on a Multinode HA pair saw `HA unknown`, and so did a verified standalone device: J-Wicket cannot yet tell standalone from HA information the operator may not read ([governance, the HA follow-up](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/governance.md#phase-2-follow-up-make-ha-detection-more-robust)).
- **One sign-in budget per source address** ([architecture, gap 3](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/architecture.md#15-known-gaps-in-the-current-code)). Operators who share one source address, for example behind NAT, share its budget of failed sign-ins (20 a minute by default), and a named account can be locked out from one address by failing its sign-in.
- **Only M1 and M3 have run on a device**: both on a lab SRX4100, and M1 on a standalone lab vSRX with dev6. The other methods (M2, M4 to M6) have not run on any device.

**Alpha Exit record:** none when these notes were built. If the owner records an Alpha Exit decision for this tag, this line is replaced after publication by the record's link and its known limitations.

## Assets

| Asset | SHA-256 |
| --- | --- |
| `jwicket.py` (the daemon bundle) | `@@BUNDLE_SHA256@@` |
| `jwicket-install-op.py` (the on-box op-script installer, M4) | `@@OP_SHA256@@` |
| `@@WHEEL_NAME@@` (the workstation installer, M1) | `@@WHEEL_SHA256@@` |
| `requirements-install.txt` (the installer's hash-pinned dependencies) | `@@REQUIREMENTS_SHA256@@` |

The bundle's payload SHA-256, which its header and J-Wicket's start log line carry: `@@PAYLOAD_SHA256@@`.

`SHA256SUMS` (its own SHA-256 is `@@SUMS_SHA256@@`):

```
@@SHA256SUMS@@
```

## Check where it came from before you use it

`SHA256SUMS` on this page protects against a corrupted download, **not** against a replaced release: whoever could replace the assets could replace `SHA256SUMS` with them. Check at least one source that is independent of this page (Spec 006 section 8.9), then `sha256sum -c SHA256SUMS` in the download directory. For P-A and P-B use `gh` 2.93.0 or later (`gh --version`; GitHub's token-handling advisory GHSA-8xvp-7hj6-mcj9): the workstation installer counts both as failed with an older `gh`.

1. P-A, the immutable release's attestation: `gh release verify-asset @@TAG@@ <file> --repo @@REPO@@`
2. P-B, the build-provenance attestation: `gh attestation verify <file> --repo @@REPO@@ --signer-workflow @@REPO@@/.github/workflows/release.yml --source-ref refs/tags/@@TAG@@ --source-digest <commit> --deny-self-hosted-runners`, where `<commit>` is the `source ref:` line of the bundle's header, and that commit is on `main`. Every release job runs on a GitHub-hosted runner, so an attestation made on a self-hosted one fails.
3. P-C, the release record on `main`: compare with [`docs/releases/@@TAG@@.sha256sums`](https://github.com/@@REPO@@/blob/main/docs/releases/@@TAG@@.sha256sums), added by a reviewed pull request after publication. It is byte-identical to `SHA256SUMS`.
4. P-D, a local reproduction (below).

Download by hand: `gh release download @@TAG@@ --repo @@REPO@@ --pattern jwicket.py --pattern SHA256SUMS`. Always use this tag's URLs (`https://github.com/@@REPO@@/releases/download/@@TAG@@/<file>`), never `/releases/latest`: a pre-release is never "latest".

## Reproduce (P-D)

Python 3.7 or later, from a clone of the repository:

```
git checkout @@COMMIT@@
python3 tools/bundle.py --out dist/jwicket.py --source-ref @@COMMIT@@
PYTHONPATH=tools python3 -m jwicket_install.build_op --bundle dist/jwicket.py --tag @@TAG@@ --repo @@REPO@@ --out dist/jwicket-install-op.py
python3 tools/build_wheel.py --out dist --source-date-epoch "$(git log -1 --format=%ct @@COMMIT@@)"
cp requirements-install.txt dist/
cd dist && sha256sum jwicket.py jwicket-install-op.py @@WHEEL_NAME@@ requirements-install.txt
```

The four lines must equal `SHA256SUMS` above.

## Before you install

### The state directory: one step as root, once per device

J-Wicket keeps its settings, its TLS certificate and key, its log and its audit trail in `/var/db/jwicket`, which must be a real directory (not a symbolic link) owned by the account J-Wicket runs as (`--user`, written `<user>` below), mode 700. That account cannot create it: on the lab SRX4100, a super-user-class account's `mkdir /var/db/jwicket` and `file make-directory` were both refused with `Permission denied` (verified). The installers never create it, never log in as root and never ask for the root password. Their dry run lists `/var/db` and `/var/db/jwicket` and reports R-STATEDIR while the directory is absent or not as described, and `--apply` then writes nothing. Once, in a shell on the lab device as root (outside Juniper support; how you become root is your lab's own procedure), run the command root ran on that SRX4100 (verified there), with `<user>` replaced:

```
mkdir -m 700 /var/db/jwicket && chown <user> /var/db/jwicket
```

`file list /var/db detail` should then show `jwicket` as `drwx------`, owned by `<user>`. Then run the installer again.

### How you reach J-Wicket: `--access`

`--access tls`, the only mode: J-Wicket listens with TLS on the device address your browser reaches (`--listen-address`, which defaults to `--host` when that is an IP address and is required otherwise), port 9443 unless `--daemon-port` says otherwise; a port that J-Web or the REST API is configured on is refused (R-PORT). The installer generates a self-signed RSA-2048 certificate for that address in memory, copies the key (mode 0600) and the certificate to `/var/db/jwicket` over SCP (the owner and mode they get there are unverified until lab test Q-INST-01), never writes the key to your workstation, and prints only the certificate's SHA-256 fingerprint. When the device has `system management-instance`, the settings carry `routing_instance = mgmt_junos`, as on the SRX4100 run (verified there). The health check before each confirm includes an HTTPS request to `/api/session` that trusts only that certificate.

> LAB ONLY. With --access tls the runtime commit opens a new HTTPS listener on this device's management address: the --listen-address, by default --host, which the installer does not check is the management address (an address of a revenue interface would put the listener there; in the mgmt_junos routing instance when 'system management-instance' is set). It is reachable by anything that reaches that address: J-Wicket's sign-in page becomes one more way into this device, beside SSH and NETCONF. Its certificate is self-signed; compare its SHA-256 fingerprint in the browser with the one the installer prints. J-Wicket has not passed gate G1 or a security review (Q-SEC-01). Continue only on a lab device whose management network you control.

`--access tunnel` (a loopback listener behind `ssh -L`) was withdrawn by the owner on 2026-12-08 (governance D27): SSH forwarding can be locked down, and the lab SRX4100 refused it. `--backend lab-token`, which needed that listener, was withdrawn for installs with it. The installers refuse both with their reason before anything reaches the device.

### Which devices

A vSRX by default; anything else is refused (R-MODEL). On a physical SRX that carries only lab traffic, `--lab-hardware` shows the production signs first (the central manager's `outbound-ssh` client names, the flow-session count, the committers and the last commit time, model, release and serial) and, after the host name, asks you to type `lab only`; the install record keeps that statement. A device managed over `outbound-ssh` still needs `--ack-managed`, and chassis clusters, MNHA and dual routing engines are refused.

## Install (every device step unverified)

The full procedure, every method and its verified, inferred and unknown steps are in [`docs/install.md`](https://github.com/@@REPO@@/blob/@@COMMIT@@/docs/install.md) at this commit. Every installer is a dry run by default, shows the plan's diff and the posture warning, asks you to type the lab device's host name (and, with `--lab-hardware`, `lab only`), and makes every change a `commit confirmed` that it confirms only after a health check.

### M1: workstation installer

On a workstation with Python 3.9.2 or later: the hash-pinned requirements need it (paramiko 5.1.0 and cryptography; cryptography refuses 3.9.0 and 3.9.1), although `junos-eznc` 2.8.3 itself declares 3.8. After checking provenance and `sha256sum -c SHA256SUMS`:

```
python3 -m venv ~/.local/share/jwicket-install
~/.local/share/jwicket-install/bin/pip install --require-hashes -r requirements-install.txt
~/.local/share/jwicket-install/bin/pip install --no-deps ./@@WHEEL_NAME@@
~/.local/share/jwicket-install/bin/jwicket-install install --release @@TAG@@ --host <device> --user <u>
```

The last line is the dry run: it reads the device and prints the plan. When `<device>` is a name rather than an IP address, add `--listen-address <the device address your browser reaches>`. Add `--apply` to install. Then, with `--access tls`, open `https://<listen address>:9443/` (or your `--daemon-port`) and, before you sign in, compare the certificate's SHA-256 fingerprint with the one the installer printed.

### M4: on-box op-script installer, from the Junos CLI only

> LAB ONLY. This adds 'set system scripts language python3'. That lets any unsigned Python script owned by a super-user-class account run on this device's routing engine, not only J-Wicket: a change to the device's security posture. J-Wicket is not qualified for production (gate G1 has not passed). Continue only on a disposable lab device you are allowed to change.

Check that your CLI prompt shows `<u>@<the lab device you intend>` before each unit. These units mirror the installer's M4 bootstrap (Spec 006 sections 6.5 and 7.7); `docs/install.md` has the same units. Make the state directory first ([above](#the-state-directory-one-step-as-root-once-per-device)): the op script refuses (R-STATEDIR) before its prompt while it is not right.

**Unit 0**, operational mode. Whether `file copy https://` checks the server certificate and follows GitHub's redirect on Junos OS is unknown (Q-INST-05); `scp -O` from any machine is the alternative.

```
file copy https://github.com/@@REPO@@/releases/download/@@TAG@@/jwicket-install-op.py /var/db/scripts/op/jwicket-install-op.py
file checksum sha-256 /var/db/scripts/op/jwicket-install-op.py
```

STOP unless the checksum is `@@OP_SHA256@@` **and** that value is the one for `jwicket-install-op.py` in [`docs/releases/@@TAG@@.sha256sums`](https://github.com/@@REPO@@/blob/main/docs/releases/@@TAG@@.sha256sums) on `main`, or in a verified attestation. A match with this page alone is not enough.

**The certificate, once** (`tls` is the op script's only access). The op script never makes the TLS key pair, and the key never leaves the device: make it yourself before unit A, in a shell on the device as `<u>` (not root), with your listen address (the device address your browser reaches, fxp0's on a box managed through fxp0) in place of `<address>`. This is deploy-lab's TLS unit, verified on SRX4100 25.2R1-S1.4, outside Juniper support:

```
start shell sh
cd /var/db/jwicket
umask 077
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 90 -keyout tls.key -out tls.crt -subj /CN=<address> -addext subjectAltName=IP:<address>
chmod 600 tls.key
chmod 644 tls.crt
openssl x509 -in tls.crt -noout -fingerprint -sha256
exit
```

Write down the `SHA256 Fingerprint=` line. Until both files are there, owned by `<u>`, the op script refuses `tls` before any write, and the pasted bootstrap would only roll back. The certificate is valid for 90 days: run this unit again before then and restart J-Wicket.

**Unit A**, the op bootstrap. Paste:

```
configure exclusive
run show system commit | no-more
```

STOP if the newest entry (`0`) ends with `commit confirmed, rollback in <n>mins`, or the output starts with `commit requested by` (someone's commit is pending): type `exit`. Otherwise paste the lines below, leaving out the first one when `language python3` is already set:

```
set system scripts language python3
set system scripts op file jwicket-install-op.py checksum sha-256 @@OP_SHA256@@
show | compare | no-more
```

STOP unless `show | compare` shows these statements and nothing else (the `language python3` block is absent if it was already set). Junos prints each change under the deepest level that already exists, and a new level as a braced block of `+` lines under that header, so the same statements may appear grouped that way, for example `[edit system scripts]` then `+    op {` ... `+    }` (illustrative; real samples are recorded by lab test Q-INST-01):

```
[edit system scripts]
+    language python3;
[edit system scripts op file jwicket-install-op.py checksum]
+    sha-256 @@OP_SHA256@@;
```

If it shows anything else, type `rollback 0` and `exit`. If it matches, paste:

```
commit confirmed 10 comment "jwicket-bootstrap op"
```

Wait for the commit to finish, then paste this on its own (nothing follows `commit confirmed` in one paste):

```
exit
```

Do not confirm it yourself. Keep this CLI session open: whether closing it rolls the pending commit back early is unknown (Q-INST-03). Then run `op jwicket-install-op.py` (that `op` takes the name with its `.py` suffix is inferred). The script prints the plan and the warnings, asks for the host name, and confirms the bootstrap only after a match. Enter, a wrong name or any refusal leaves the bootstrap unconfirmed, and Junos rolls it back within ten minutes. What the op script sets up (its backend, access mode and port) and every prompt it may show are in `docs/install.md` at this commit.
