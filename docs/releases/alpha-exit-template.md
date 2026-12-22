# Alpha Exit record: `<tag>` on `<platform>`, Junos `<release>`

> **Template.** After a run of a written Alpha Exit plan, such as the
> [SRX4100 Alpha Exit plan](../test-plans/srx4100-alpha-exit.md), copy this file to
> `docs/releases/<tag>.alpha-exit.md` and replace every `<...>` from that run's evidence. It serves a
> fresh install or an upgrade, on a vSRX or on lab hardware: a field that does not apply says so. A
> field that the evidence cannot fill says why, and then no Alpha Exit decision is recorded. Write the
> `## Known limitations` section with each paragraph and list item on one line, and with absolute
> `https://` links or none: after publication `tools/release_record.py alpha-exit` copies it unchanged
> into the release notes, and refuses a wrapped line or a relative link
> ([Spec 006, section 11.6](../specs/006-installation.md#116-release-notes)). Check each standing
> limitation against the current documents before copying. The owner's first Alpha Exit decision, for
> `v0.1.0.dev6` on a standalone disposable vSRX running Junos `24.4R2.21` with the owner as the only
> tester ([decision record](https://github.com/robertsonc/jwicket/blob/main/docs/evidence/2026-12-09-dev6-standalone-alpha-decision.md)),
> was recorded without this template, and it authorizes no hardware SRX. A record made from this
> template, such as the one the SRX4100 plan makes for `v0.1.0.dev7`, is a separate decision that the
> dev6 decision does not cover. Delete this note in the copy.

**This record passes no gate and marks no gate or qualification matrix cell as passed.** Its results
are owner-verified ([ADR 0017](../adr/0017-sole-maintainer-interim.md)), never certified. It is the
separate release decision of [Alpha Exit](../governance.md#alpha-exit), not G1 sign-off, and it
qualifies no platform. `<tag>` stays a lab-only, unsupported pre-release
([SECURITY.md](../../SECURITY.md#supported-versions)), for the testers below on the setup below only.
Each Alpha Exit decision covers one candidate on one setup: `<each earlier Alpha Exit decision, for
another candidate or setup, linked, or "none">` covers nothing here, and this record covers nothing
there.

## Pinned to

| Field | Value |
| --- | --- |
| Tag | `<tag>` |
| Commit | `<40 hex>`: the tag's commit, and the bundle header's `source ref:` |
| Payload SHA-256 | `<64 hex>`: the bundle header's `payload sha256:`. Its first 16 hex, `<16 hex>`, are in every start line and in `build` |
| Release record | `docs/releases/<tag>.sha256sums` on `main`, merged `<YYYY-MM-DD>` |
| Plan | `<link to the plan, at the commit the owner approved>` |

## Asset digests

| File | SHA-256 | Checked by |
| --- | --- | --- |
| `jwicket.py` | `<64 hex>` | P-A (`gh release verify-asset`), P-C (`cmp` with the release record), `sha256sum -c`, and the installer's `Provenance` and `Bundle` lines |
| `jwicket-install-op.py` | `<64 hex>` | P-A, P-C, `sha256sum -c` |
| `jwicket_install-<version>-py3-none-any.whl` | `<64 hex>` | P-A, P-C, `sha256sum -c`; for M3, also `make container-context` and the image build |
| `requirements-install.txt` | `<64 hex>` | P-A, P-C, `sha256sum -c`; for M3, also `make container-context` and the image build |
| `SHA256SUMS` | `<64 hex>` | P-A; byte-identical to the release record (P-C) |

`gh release verify <tag>`: `<result>`. `gh` version: `<x.y.z>` (2.93.0 or later). Checked on
`<YYYY-MM-DD>`, before the install. Installer image, for M3: `<jwicket-install:<version>, its image ID,
and the commit its Dockerfile came from, or "not used">`.

## Platform and tested state

| Field | Value |
| --- | --- |
| Platform | `<model>`, standalone (`show chassis cluster status`: not enabled), `<number>` routing engine |
| Junos release | `<release>` |
| Serial | Masked: `SERIAL`. The record never holds the serial |
| Veriexec | `<state>` (`sysctl security.mac.veriexec.state`) |
| Management | `<for example: system management-instance, fxp0 in mgmt_junos>` |
| Central management | `<outbound-SSH clients, or none>`; with `--ack-managed` when present |
| J-Web | `<enabled on the management address J-Wicket uses (system services web-management https), or not enabled>` |
| Tested state | `<a fresh install on <the baseline the plan names>, or an upgrade from <build> with the receipt of the install that made it>`. Pre-install or pre-upgrade commit: `<rollback number, time, user, comment and clock>` |
| Baseline | `<the reference for the state before J-Wicket: its commit, or the configuration the owner named, or "J-Wicket's own lines only", with the owner's reason>` |
| Baseline differences kept | `<each difference from the baseline that remains after the removal and any clean-up, with its reason, or none>` |

## Access and authentication profile

| Field | Value |
| --- | --- |
| Access | `--access tls` on the management address, port `<port>`, routing instance `<instance, or none>` |
| Certificate | Self-signed, made by the installer; SHA-256 fingerprint `<fingerprint>`, pinned in every check. `<made by this run, or kept from <the install that made it>>` |
| Sign-in backend | `netconf`: each operator signs in with their own Junos account |
| Restricted operator | One local account in the built-in `read-only` class, with a password; named by role only (`ro`) |
| Installer and daemon account | `<the installing account, for example jwicket>`, super-user class, SSH key only |
| Install method | `<the method the owner's decision row names, for example M3 from the lab server with the image built from the attested <tag> wheel, or M1 from the released <tag> wheel>` |
| Overrides and typed answers | `<the overrides, for example --lab-hardware and --ack-managed, or none>`; the host name, and `lab only` after `--lab-hardware`, typed by the owner |

## Testers

Named by the owner: the owner, and `<each other tester the owner names, or "no one else">`. Each tester
uses `<tag>` on the setup above only.

## Evidence

Device record: `docs/evidence/<date>-<platform>-alpha-exit/README.md`. Release notes:
`https://github.com/robertsonc/jwicket/releases/tag/<tag>`. After publication,
`tools/release_record.py alpha-exit` puts this record's link and its known limitations, which link the
device record, into those notes. If the notes cannot carry them, no Alpha Exit decision is recorded
here.

One row for each thing Alpha Exit asks for, in this order, with the plan's step for it:

| Evidence | Plan step | Result | Owner-verified on | Raw file |
| --- | --- | --- | --- | --- |
| Pre-flight and baseline snapshot | `<step>` | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Artifact check before install | `<step>` | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Install or upgrade by the documented procedure, C2 to C11 (C9 retired) | `<step>` | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Recovery after a daemon restart | `<step>` | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Crash respawn (optional) | `<step>` | `<result, or not run>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Restricted operator: sign-in, allowed read, denied read, sign-out | `<step>` | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Removal or rollback, compared with the baseline | `<step>` | `<result: restored, or restored except the items named>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Clean-up of the residue the removal leaves | `<step, or none needed>` | `<result, or not run>` | `<YYYY-MM-DD>` | `<raw/...>` |
| Record and release notes | `<step>` | `<result>` | `<YYYY-MM-DD>` | n/a |

## Known limitations

These are from this run's device record, [`docs/evidence/<date>-<platform>-alpha-exit/README.md`](https://github.com/robertsonc/jwicket/blob/main/docs/evidence/<date>-<platform>-alpha-exit/README.md), and the documents linked below, and hold for `<tag>` on the setup above until a later record says otherwise.

- **Not qualified.** Gate G1 has not passed, and the internal security review (Q-SEC-01) has not run.
- **Owner-verified, never certified.** Every device result is owner-verified, never certified, and no platform is qualified.
- **The daemon runs as the installing super-user-class account** ([risk R-17](https://github.com/robertsonc/jwicket/blob/main/docs/governance.md#9-risk-register)): a compromise of J-Wicket is a compromise of the device.
- **`set system scripts language python3`** lets any unsigned Python script owned by a super-user-class account run on the routing engine, not only J-Wicket ([SECURITY.md, known gaps](https://github.com/robertsonc/jwicket/blob/main/SECURITY.md#known-gaps), 7).
- **A self-signed certificate,** checked only by its SHA-256 fingerprint.
- **`GET /api/session` is unauthenticated** ([SECURITY.md, known gaps](https://github.com/robertsonc/jwicket/blob/main/SECURITY.md#known-gaps), 10).
- **Session lists are capped.** At normal routing engine load, J-Wicket lists flow sessions only when at most 500 match the request, filtered or not (`MAX_UNFILTERED`, governance D25); above that it lists none. Elevated or unknown load lowers the cap to 200 matches. High load requires a device filter with at most 100 matches per node.
- **High availability.** The installers refuse chassis clusters, Multinode HA and dual routing engines, and J-Wicket cannot yet tell standalone from HA information a restricted operator may not read, so it may show `HA unknown` ([governance, the HA follow-up](https://github.com/robertsonc/jwicket/blob/main/docs/governance.md#phase-2-follow-up-make-ha-detection-more-robust)).
- **One sign-in budget per source address** ([architecture, gap 3](https://github.com/robertsonc/jwicket/blob/main/docs/architecture.md#15-known-gaps-in-the-current-code)): operators behind one source address share its budget of failed sign-ins.
- **J-Wicket's cookie reaches other HTTPS services on the same host name** ([architecture, gap 8](https://github.com/robertsonc/jwicket/blob/main/docs/architecture.md#15-known-gaps-in-the-current-code)): cookies are not isolated by port, so the browser sends J-Wicket's session cookie to any HTTPS service on the same host name, such as J-Web on the same management address. On this setup J-Web is `<enabled on the management address J-Wicket uses (system services web-management https), or not enabled>`.
- **Only the workstation installer (M1) and its container (M3) have run on a device.**
- **Found by this run:** `<each limitation the run found, with its plan step, or "none">`.

## Exclusions

Outside this Alpha Exit, unless a later record gives one its own evidence and the owner's explicit
approval:
- **HA:** chassis cluster, Multinode High Availability and dual routing engines. The installers refuse
  them (R-CLUSTER, R-MNHA, R-DUAL-RE), and this record did not override those refusals.
- **Writes:** J-Wicket has no configuration write, and this record claims none.
- **Other releases:** any Junos release but `<release>`, any platform but `<platform>`, and any
  J-Wicket build but `<tag>`.
- **Other topologies:** a listener anywhere but the management address, such as one in a revenue zone
  (the rest of Q-NET-01), and the SSH tunnel (governance D27).
- **Other trust profiles:** a certificate other than the installer's self-signed one, RADIUS or TACACS+
  accounts, and other login classes.
- **Other install paths:** any install method but `<method>`, and `<an upgrade, for a fresh-install
  record; a fresh install, or an upgrade from another build, for an upgrade record>`.

## Owner's decision

`<YYYY-MM-DD>`, in the owner's words: "`<the owner's words>`". Alpha Exit for `<tag>` on the setup
above: `<met or not met>`.

The owner checked each step's result against the plan's pass criteria and marked it owner-verified.
This decision is recorded here only: it is not entered in the gate log, and it marks no gate or matrix
cell as passed.
