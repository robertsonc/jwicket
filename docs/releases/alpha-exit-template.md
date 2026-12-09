# Alpha Exit record: `<tag>` on `<platform>`, Junos `<release>`

> **Template.** After a run of a written Alpha Exit plan, such as the
> [SRX4100 Alpha Exit plan](../test-plans/srx4100-alpha-exit.md), copy this file to
> `docs/releases/<tag>.alpha-exit.md` and replace every `<...>` from that run's evidence. A field that
> the evidence cannot fill says why, and then no Alpha Exit decision is recorded. Delete this note in
> the copy.

**This record passes no gate and marks no gate or qualification matrix cell as passed.** Its results
are owner-verified ([ADR 0017](../adr/0017-sole-maintainer-interim.md)), never certified. It is the
separate release decision of [Alpha Exit](../governance.md#alpha-exit), not G1 sign-off, and it
qualifies no platform. `<tag>` stays a lab-only, unsupported pre-release
([SECURITY.md](../../SECURITY.md#supported-versions)), for the testers below on the setup below only.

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
| `jwicket_install-<version>-py3-none-any.whl` | `<64 hex>` | P-A, P-C, `sha256sum -c` |
| `requirements-install.txt` | `<64 hex>` | P-A, P-C, `sha256sum -c` |
| `SHA256SUMS` | `<64 hex>` | P-A; byte-identical to the release record (P-C) |

`gh release verify <tag>`: `<result>`. `gh` version: `<x.y.z>` (2.93.0 or later). Checked on
`<YYYY-MM-DD>`, before the install.

## Platform and tested state

| Field | Value |
| --- | --- |
| Platform | `<model>`, standalone (`show chassis cluster status`: not enabled), `<number>` routing engine |
| Junos release | `<release>` |
| Serial | Masked: `SERIAL`. The record never holds the serial |
| Veriexec | `<state>` (`sysctl security.mac.veriexec.state`) |
| Management | `<for example: system management-instance, fxp0 in mgmt_junos>` |
| Central management | `<outbound-SSH clients, or none>`; with `--ack-managed` when present |
| Tested state | `<fresh install after the plan's step 0, or an upgrade from <build>>`. Pre-install commit: `<rollback number, time and clock>` |
| Baseline differences kept | `<each difference from the state before J-Wicket that the baseline kept, with its reason, or none>` |

## Access and authentication profile

| Field | Value |
| --- | --- |
| Access | `--access tls` on the management address, port `<port>`, routing instance `<instance>` |
| Certificate | Self-signed, made by the installer; SHA-256 fingerprint `<fingerprint>`, pinned in every check |
| Sign-in backend | `netconf`: each operator signs in with their own Junos account |
| Restricted operator | One local account in the built-in `read-only` class, with a password; named by role only (`ro`) |
| Installer and daemon account | `jwicket`, super-user class, SSH key only |
| Install method | `<the method the owner's decision row names, for example M1 from the released <tag> wheel>` |
| Overrides and typed answers | `<--lab-hardware, --ack-managed>`; the host name and `lab only` typed by the owner |

## Testers

Named by the owner: the owner, and `<each other tester the owner names, or "no one else">`. Each tester
uses `<tag>` on the setup above only.

## Evidence

Device record: `docs/evidence/<date>-<platform>-alpha-exit/README.md`. Release notes:
`https://github.com/<owner>/<repo>/releases/tag/<tag>`, which link this record and the device record
and carry the known limitations below. If the notes cannot carry them, no Alpha Exit decision is
recorded here.

| Plan step | Result | Owner-verified on | Raw file |
| --- | --- | --- | --- |
| 0. Return to the state before J-Wicket | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 1. Baseline snapshot | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 2. Artifact check | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 3. Install, C2 to C11 (C9 retired) | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 4. Restart recovery | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 4b. Crash respawn (optional) | `<result, or not run>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 5. Restricted operator over verified TLS | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 6. Uninstall and compare with the baseline | `<result>` | `<YYYY-MM-DD>` | `<raw/...>` |
| 7. Record and release notes | `<result>` | `<YYYY-MM-DD>` | n/a |

## Known limitations

Standing ones, true of every candidate until a later record says otherwise. Check each against the
current documents before copying:
- Gate G1 has not passed, and the internal security review (Q-SEC-01) has not started.
- Every device result is owner-verified, never certified, and no platform is qualified.
- The daemon runs as the installing super-user-class account
  ([R-17](../governance.md#9-risk-register)).
- `set system scripts language python3` lets any unsigned Python script owned by a super-user-class
  account run on the routing engine ([SECURITY.md, known gaps](../../SECURITY.md#known-gaps), 7).
- The certificate is self-signed and checked only by its SHA-256 fingerprint.
- `GET /api/session` is unauthenticated ([SECURITY.md, known gaps](../../SECURITY.md#known-gaps), 10).
- An unfiltered session list stops at 500 rows (`MAX_UNFILTERED`, governance D25).
- Operators behind one source address share its sign-in failure budget
  ([architecture, gap 3](../architecture.md#15-known-gaps-in-the-current-code)).
- Only the workstation installer (M1) and its container (M3) have run on a device.

Found by this run:
- `<each limitation the run found, with its plan step, or none>`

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
  accounts, other login classes, the other install methods, and an upgrade.

## Owner's decision

`<YYYY-MM-DD>`, in the owner's words: "`<the owner's words>`". Alpha Exit for `<tag>` on the setup
above: `<met or not met>`.

The owner checked each step's result against the plan's pass criteria and marked it owner-verified.
This decision is recorded here only: it is not entered in the gate log, and it marks no gate or matrix
cell as passed.
