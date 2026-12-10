# SRX4100: direction of a rollback delta, 2026-12-09

**Result: on SRX4100 25.2R1-S1.4, `get-rollback-information` with `rollback` set to `n` and
`compare` set to `n+1` returns commit `n`'s own change, with `+` for what it added. The other order
returns the inverse. Read only; nothing was committed. Recorded under the
[sole-maintainer interim](../../adr/0017-sole-maintainer-interim.md): owner-verified evidence, not
certified, and no gate counts it.**

This is device read DR-1 of the pre-release backlog. It settles, for this release, the direction
that [Spec 006, section 12](../../specs/006-installation.md#12-junos-behaviour-this-design-relies-on)
relies on and that the installers' direction guard (section 7.9) checks. The forward direction was
first observed on vSRX 24.4R2.21; that record is not in this repository.

## Setup

- **Device:** the lab SRX4100 of the [G1 reads](../2026-12-07-srx4100-g1-reads/README.md), Junos
  `25.2R1-S1.4`, standalone (`raw/context.txt`). J-Wicket `v0.1.0.dev6` was running and was not
  touched.
- **Account:** `jwicket`, super-user class, key login from the desk. No password was typed or read.
- **Clock:** the device runs about 33.6 minutes fast. Desk 16:38:38 UTC was device 11:12:14 CST
  (`raw/context.txt`).
- **Method:** the Junos CLI over SSH, read-only `show` commands, which the owner pre-approved for
  this device. `| display xml rpc` shows the RPC and arguments the CLI sends for each command. The
  same RPC was not sent over NETCONF here; that is left to the installer-reply recorder.

## The commit compared

Commit 10 in `raw/commit-history.txt` is the dev5 diagnostics stage of 2026-12-07 (18:50:20 CST,
device time), comment `jwicket 0.1.0.dev5 sha256:93ec3170a50c diagnostics lab-install`. Commit 13
had removed `language python3` just before, so commit 10 is known to have added it back, together
with the probe and self-test files.

## Results

| Command | RPC sent (`raw/rpc-arguments.xml`) | Reply (`raw/compare-both-orders.txt`, `raw/replies.xml`) |
| --- | --- | --- |
| `show system rollback 10 compare 11` | `<get-rollback-information>` with `<rollback>10</rollback>`, `<compare>11</compare>` | `+ scripts { language python3; }` under `[edit system]`, and `+` for `file jwicket_probe.py` and `file jwicket_selftest.py` under `[edit system extensions extension-service application]`: what commit 10 added |
| `show system rollback 11 compare 10` | `<rollback>11</rollback>`, `<compare>10</compare>` | The same lines with `-`: the inverse |

Both replies are a `rollback-information` element holding `load-success` and one
`configuration-output` text, the same shape on both orders.

## What this shows and does not show

- **Shows:** on this release, `rollback=n`, `compare=n+1` is the forward read the installers send
  after [PR #73](https://github.com/robertsonc/jwicket/pull/73), and it matches vSRX 24.4R2.21.
- **Does not show:** the NETCONF reply on this release (the CLI was used), any other release
  (Q-INST-01), or a delta of another account's commit, which the installers never read.

## Redaction

`raw/` was passed through the lab redaction list: the temporary load-test account's name in one
commit comment became `ACCOUNT_TEMP`. Payload checksums in commit comments and configuration are
public build digests and were kept.
