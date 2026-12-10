# On-box MNHA detection on two vSRXs, 2026-12-08

**Q-HA-03: partial, not certified.** The [MNHA detection fix](https://github.com/robertsonc/jwicket/pull/83)
detected configured MNHA on both nodes with a privileged reference account. The UI showed the
`MNHA` badge and said it had not checked peer health, but did not say that the page showed only
one of two independent devices. This result does not close G2.

## Build and setup

- Two disposable vSRX VMs, both running Junos `24.4R2.21`. The released dev6 baseline was installed
  while the nodes were standalone, then upgraded to a checksum-pinned local build before enabling
  MNHA. This was **not** the published dev6 artifact, a clustered install, or a physical SRX run.
- Tested merge commit: `edf7e072b5472cdca70c7e952148bc59b7c19011`. Reported version:
  `0.1.0.dev6`; payload: `9fd1d11dfe575ce8`. Daemon SHA-256:
  `eb1717d042ccad64a318a4ba75d4cbe1d8f16cb6e77e80034afa99e34344998b`.
  Both nodes still had that checksum after reboot.
- The fixture configured one peer per node, SRG0, BFD and an unencrypted inter-chassis link.
  On both nodes, the native CLI reported `Conn State: UP` and `Cold Sync Status: COMPLETE`.
  Those observations corroborate that this was a live pair; J-Wicket did not measure peer health.

## Browser results

All five certificate-pinned browser checks signed in, read fresh inventory, read Sessions
(`ok`) and signed out with HTTP 200 at each step. The restricted role used Junos's built-in
`read-only` class. Times below are the inventory read times (UTC).

| State | Node | Role | Time | Inventory filter | UI |
| --- | --- | --- | --- | --- | --- |
| Standalone control | A | Reference | 18:01:36 | Minimal | `HA unknown` |
| MNHA pair | A | Reference | 18:09:47 | Minimal | `MNHA`; peer health not checked |
| MNHA pair | B | Reference | 18:09:48 | Minimal | `MNHA`; peer health not checked |
| MNHA pair | A | Restricted | 18:10:06 | None succeeded | `HA unknown` |
| MNHA pair | B | Restricted | 18:10:06 | None succeeded | `HA unknown` |

The standalone control was independently known to be standalone. The restricted outcome does not
identify which permission or reply prevented detection. An inventory HTTP 200 is not proof that
the underlying configuration read succeeded.

The [sanitized summary](browser-and-native-summary.json) records what was captured. Individual
session fields, native audit counts and separate machine-readable native RPC output are not in
this record. The applied fixture omitted `commit peers-synchronize`; its effective state was not
separately captured, and cold session sync does not prove configuration sync. Failover, SRG1 and
encrypted ICL were not tested. Both disposable VMs were verified stopped afterward.
