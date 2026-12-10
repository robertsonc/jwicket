# SRX4100: read-only state, HA and authorization replies, host keys and PKI, 2026-12-09

**Result: dev6 is still installed and running, and since its install on 2026-12-07 the
configuration has changed only by the temporary Q-LOAD-03 account and `security log report`. For a
super-user-class account, the high-availability read answers "not configured" with an explicit
error, and `show cli authorization` has an RPC that reports the caller's class and permission bits.
The SSH host-key fingerprints can be read from the Junos CLI. J-Web is configured on the address
J-Wicket listens on. The PKI reads do not show where certificate keys are kept. Read only; nothing
was committed.
Recorded under the [sole-maintainer interim](../../adr/0017-sole-maintainer-interim.md):
owner-verified evidence, not certified, and no gate counts it.**

These are device reads DR-2 (with DR-1's commit list of the same day) and DR-9 of the pre-release
backlog, and parts of DR-3 (its configuration, file-list, extension-service and version reads; not
its `| display xml rpc` reads or a fresh commit list), DR-6 (the super-user half) and DR-7 (without
the directory listing); [What this shows and does not show](#what-this-shows-and-does-not-show)
says what each leaves open. The two replies J-Wicket does not send are also kept as fixtures in
[`tests/fixtures/recorded-srx4100-25.2R1-S1.4/`](../../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md)
(the 9 December section), which `tests/test_recorded_ha_signals.py` reads.

## Setup

- **Device:** the lab SRX4100 of the [G1 reads](../2026-12-07-srx4100-g1-reads/README.md) and
  [DR-1](../2026-12-09-srx4100-rollback-direction/README.md), Junos `25.2R1-S1.4`
  (`raw/01-version.txt`), standalone (`raw/04-cluster-status.txt`: "Chassis cluster is not
  enabled"). J-Wicket `v0.1.0.dev6` was running and was not touched.
- **Account:** `jwicket`, super-user class (`raw/22-cli-authorization.txt`), key login from the
  desk. No password was typed or read.
- **Clock:** the device runs about 33.6 minutes fast, as DR-1 measured at 16:38:38 UTC. Here the
  uptime read shows device time 11:48:40 CST (`raw/03-uptime.txt`), and the desk's capture file for
  that output was last written at 17:15:04 UTC (`raw/desk-times.txt`, read with `stat` after the
  run). All 29 capture files were last written between 17:15:03 and 17:15:17 UTC. Times below are
  device time (CST) unless marked.
- **Method:** the Junos CLI over SSH: 29 read-only `show`, `file list` and `file show` commands
  (`raw/commands.txt`), which the owner pre-approved for this device, one output per file in
  `raw/`. `| display xml rpc` shows the RPC the CLI sends for a command. Fingerprints were computed
  on the desk from the captured public keys.

## Results

### State (DR-2, and part of DR-3)

| Read | Result |
| --- | --- |
| `show system uptime` (`raw/03`) | Up 340 days. "Last configured: 2026-12-08 11:22:33 CST by jwicket": commit 0 of the [commit history DR-1 read](../2026-12-09-srx4100-rollback-direction/raw/commit-history.txt), the confirm of `security log report`. No commit since |
| `show system rollback 0 compare 3` (`raw/29`) | In the direction DR-1 settled: what commits 2 to 0 added on top of commit 3 (dev6 runtime confirmed). Only two things: the temporary account `ACCOUNT_TEMP` (full name "Temporary Q-LOAD-03 account, remove after the run", class `CLASS_RW`, no `authentication` statement in the delta) and `+ report;` under `[edit security log]` |
| `system scripts` (`raw/05`) | `language python3` only. No op script is configured |
| `system extensions` (`raw/06`) | `jwicket.py` (`daemonize`, `respawn-on-normal-exit`, `username jwicket`), `jwicket_probe.py` and `jwicket_selftest.py` (`username jwicket`), each with `checksum sha-256 53f46d2a77764554834e75bdb35dbd0f36e6c35545145f6e39a17cb8779fb959`, the dev6 bundle digest in [`v0.1.0.dev6.sha256sums`](../../releases/v0.1.0.dev6.sha256sums). The files' own digests were not read here (no `file checksum`) |
| `show extension-service status jwicket.py` and `all` (`raw/10`, `raw/11`) | One application, `jwicket`, process 16726: the same process as in the [2026-12-08 record](../2026-12-08-srx4100-log-report/README.md) |
| `system services` (`raw/07`) | NETCONF over SSH, SSH, J-Web (`web-management https` on `fxp0.0`, below) and the outbound-SSH client of the cloud manager. Also `dns`, and lab settings J-Wicket does not use, withheld from the public record (the file says which kinds) |
| `system management-instance` (`raw/08`) | Set, so `fxp0` is in `mgmt_junos`, as in the [lab record](../2026-11-24-srx4100-lab/README.md) |
| `system login`, class lines only (`raw/09`) | `jwicket` is `super-user`. The two `read-only`-class accounts (`ACCOUNT_RO`, `ACCOUNT_RO2`) and the class `CLASS_RW` (`configure`, `security-control`, `view`, `view-configuration`) remain. `ACCOUNT_TEMP` is in `CLASS_RW` |
| `file list /var/db/jwicket detail` (`raw/12`) | Eight files, all owned by `jwicket`, group `wheel`: `audit.jsonl`, `install-receipt.json`, `jwicket.ini`, `jwicket.log`, `probe-result.json`, `selftest-result.json` and `tls.key` with mode `0600`; `tls.crt` with `0644`. The listing does not show the directory's own mode |
| `file list /var/db/scripts/jet detail` (`raw/13`) | `jwicket.py`, `jwicket_probe.py` and `jwicket_selftest.py`, 2,784,896 bytes each, owner `jwicket`, group `wheel`, mode `0644`, dated Dec 7 20:55. The other entries, all owned by `root`, are links into `/packages/mnt/` and the directory `server-extension/`. No `jwicket-prev.py` or `jwicket-next.py` |
| `file list /var/db/scripts/op detail` (`raw/14`) | All owned by `root`: nine links into `/packages/mnt/`, the directories `component/` and `services_op/`, and one plain file, `GEOIPUpdate.py` (Sep 24 2025), which is not a package link; where it comes from is **unknown**. No J-Wicket file: M4's `jwicket-install-op.py` ([Spec 006, section 6.5](../../specs/006-installation.md#65-m4-on-box-op-script-installer-run-locally)) is not there, as expected for a device M4 has never run on |
| `show version`, `show chassis hardware` (`raw/01`, `raw/02`) | `srx4100`, `25.2R1-S1.4`. Serial numbers masked |

### HA and CLI authorization (DR-6, the super-user half)

| Command | RPC sent (`\| display xml rpc`) | Reply (`\| display xml`) |
| --- | --- | --- |
| `show chassis high-availability information` | `<get-chassis-high-availability-information>`, no arguments (`raw/20`) | An `xnm:error` from `jsrpd`: "error: chassis high-availability mode not configured" (`raw/21`). The text form adds a full stop (`raw/19`) |
| `show cli authorization` | `<get-authorization-information>`, no arguments (`raw/23`) | `authorization-information`: `user` `jwicket`, `user-class` `super-user`, 44 `user-permission-entry` elements (the 44 bits the text form lists, in the same order), and `allow-command`, `deny-command`, `allow-config` and `deny-config`, each `none` (`raw/24`, `raw/22`) |

The high-availability command has an RPC, so DR-6's fallback, `show chassis high-availability
peer-info`, was not needed and was not read.

- **"Not configured" versus "not permitted":** for a super-user-class account the HA read says
  "not configured" in so many words, from the same daemon that answers the cluster read. Whether a
  `read-only`-class account gets the same reply or a permission error is **unknown**: that half
  needs the read-only account, whose password the owner types.
- **J-Wicket's present reading:** its error patterns read this message as `failed`, not
  `unsupported` or `denied`, and `facts.cluster`, given the error as a reply body, does not take it
  for "cluster not enabled" (`tests/test_recorded_ha_signals.py`). Whether NETCONF returns this
  error in the reply body, as it does for the cluster read, or as an `rpc-error` that PyEZ raises is
  **unknown**: only the CLI form was read. A change that sends this RPC needs its own reading of the
  reply, as the cluster read has for "not enabled".
- **The caller's permissions:** `get-authorization-information` reports the caller's class, each
  permission bit (the super-user class as its bits plus `all-control`, not as `all`) and the four
  allow and deny expressions. It names no logical or tenant system for this account. Whether it
  names one for an account bound to a logical or tenant system is **unknown**; how it answers the
  `read-only` class was not read.
- **Neither RPC is in `ALLOWED_RPCS`.** Nothing was allowlisted. Adding either is a
  [reviewed change](../../../CONTRIBUTING.md#device-access-and-the-rpc-allowlist), which also needs
  the reply the RPC returns when denied; this record does not have it.

### SSH host keys (DR-9)

`file list /etc/ssh/` (`raw/15`) shows key pairs named `ssh_host_ed25519_key`,
`ssh_host_ecdsa_key`, `ssh_host_rsa_key`, `ssh_host_ec_p384_key`, `ssh_host_ec_p521_key` and
`ssh_host_key`. `file show` read the first three public keys (`raw/16` to `raw/18`); no private
key file was read. `ssh-keygen -lf -` on the desk gives (`raw/host-key-fingerprints.txt`):

| Key | Fingerprint (SHA-256) |
| --- | --- |
| ED25519, 256 bits | `SHA256:xpfD0CMrAB/QGHSFVdPHH+XgvHJ+UAMmq9w645ympwY` |
| ECDSA (nistp256), 256 bits | `SHA256:Mo/hTm6HJwzegtAWK1B5EbF1YTyxxSQTQCh/KWFN9dk` |
| RSA, 2048 bits | `SHA256:N7eO4TqJ1ekKgJvWS98D5499GmBjl5YLXcQ5b9S1y3U` |

The ED25519 fingerprint is the one the workstation installer printed as verified against its
known-hosts files on port 22 in earlier runs on this device, for example
[`C3-apply.txt`](../2026-12-07-srx4100-qa-sweep-m3/raw/C3-apply.txt) of the QA sweep. The ECDSA
and RSA fingerprints have no earlier record to compare with. Each key's comment is `root@`, with no
host name.

So the Junos CLI can show a host key with no provider UI: `file show
/etc/ssh/ssh_host_ed25519_key.pub`, then `ssh-keygen -lf -` on the workstation. A read made over
the SSH connection whose key is in question proves nothing about that key: on a connection to an
impostor, the impostor answers the read. It counts as an out-of-band check only from the console or
from a session whose host key was already verified another way (**inferred**).

### J-Web on J-Wicket's address

`system services web-management` (`raw/28`): `https system-generated-certificate`, `https interface
fxp0.0` and `session session-limit 255`. J-Wicket listens on the management address on `fxp0`,
port 9443 ([lab record](../2026-11-24-srx4100-lab/README.md),
[dev6 upgrade record](../2026-12-07-srx4100-dev6-upgrade-m3/README.md)). J-Web's HTTPS service is
therefore configured on the same management address, which is the case of
[architecture, section 15, gap 8](../../architecture.md#15-known-gaps-in-the-current-code): a browser
that reaches both under the same host name sends J-Wicket's `Secure` cookie to J-Web as well. No
port is set, so J-Web uses the Junos default (**inferred**). Whether J-Web was answering was not
checked: no network probe was made.

### PKI (DR-7)

| Certificate | Kind | Validity (UTC) | Key, signature | Source |
| --- | --- | --- | --- | --- |
| `sd_cloud_local` | Local | 2025-12-12 22:27 to 2027-01-11 23:27 | RSA 2048, `sha256WithRSAEncryption` | `raw/25` (excerpt) |
| `aamw-srx-cert` | Local | 2025-12-15 21:04 to 2038-01-18 15:00 | RSA 2048, `sha1WithRSAEncryption` | `raw/25` (excerpt) |
| `aamw-ca`, `sd_cloud_ca`, `aamw-secintel-ca`, `aamw-cloud-ca` | CA | 2015 to 2045, or 2021 to 2031 for `sd_cloud_ca` | RSA 2048 | `raw/26` |

`show configuration security pki` (`raw/27`) holds the four CA profiles only. From the names and
the CA profiles, `sd_cloud_local` is the cloud manager's enrolment (CA profile `sd_cloud_ca`) and
`aamw-srx-cert` the threat-prevention enrolment (CA profile `aamw-ca`) (**inferred**). The
local-certificate detail has no line that names where a key is kept. The CA brief prints
"Keypair Location: Keypair generated locally" for each CA certificate, which names no path, owner
or mode.

**Conclusion for DR-7:** these reads show which certificates exist, not where their keys are or who
can read them. No read here names a key file, its owner or its mode, and `file list` of the PKI
directories (expected under `/var/db/certs/common/`, unverified) was not run. The reads ran as
`jwicket`, the daemon's account, but through the CLI's login class, which says nothing about what
the daemon's process can open. Whether that account could read a PKI-held key in a form
`load_cert_chain` accepts stays **unknown**, as
[Spec 008, section 8.4](../../specs/008-tls-and-certificates.md#84-the-junos-pki-local-certificate-store)
says. J-Wicket's own `tls.key` (`raw/12`, mode `0600`, owner `jwicket`) is not a PKI key.

## What this shows and does not show

- **Shows:** dev6 is installed and running as before (process 16726, the dev6 digest in all three
  checksum statements), `language python3` and `management-instance` are set, `/var/db/scripts/op`
  holds no J-Wicket file, and the configuration differs from the dev6 runtime commit only by the
  temporary account and `security log report`. The read-only accounts remain. For the super-user
  class: the HA RPC's "not configured" error and the authorization RPC's reply. The host keys'
  fingerprints. J-Web on `fxp0`. The local certificates' identifiers, dates and algorithms.
- **Does not show:** the `read-only` class's answers to either RPC (DR-6, the owner types that
  password), DR-6's NETCONF read with J-Wicket's `MNHA_FILTER`, a `read-only`-class cluster read kept
  as a file, a fresh `show system commit` (DR-1's list of the same day stands in, tied to this run by
  the uptime read), the `| display xml rpc` reads for the M4 op script's RPCs and the desk part of
  DR-3 (`make op-script` digest, test plan), the PKI directories' listing (DR-7), whether the
  ECDSA and RSA keys match what an SSH client saw before, and anything over NETCONF.

## Left on the device

The temporary Q-LOAD-03 account `ACCOUNT_TEMP` is still configured, in class `CLASS_RW`. Its full
name says to remove it after the run. Removing it is a configuration change, so it was not made
here; it is the owner's to make.

## Redaction

`raw/` was passed through the lab redaction list: the host name became `LAB_HOSTNAME`, the chassis
serial `SERIAL`, and every account name other than `jwicket` an `ACCOUNT_` or `ADMIN_` placeholder,
with the class `CLASS_RW`. By hand: the other serial numbers in the hardware inventory (midplane,
four transceivers, two power supplies) became `SERIAL`; the outbound-SSH client's `device-id`
became `DEVICE_ID` and its `secret` (an encoded `$9$` value) `SECRET_REDACTED`; four lines of
`raw/07` (an SSH login option, a legacy remote-login service and DHCP server groups, lab settings
J-Wicket does not use) were withheld, as the file's header says; the local-certificate detail was
cut to the excerpt in `raw/25`, which says what was removed (serial numbers, subjects naming the
device's cloud identity, public keys and fingerprints among it). Kept:
the host public keys and their fingerprints (public by design), Junos package and part numbers,
the vendor CA certificates and their URLs, and the release digest. No private key was read. The
files were then checked by hand for lab addresses, host names, serial numbers, other account names,
desk paths, private keys and certificate subjects or serials; none remains.
