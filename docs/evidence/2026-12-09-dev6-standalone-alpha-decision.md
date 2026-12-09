# v0.1.0.dev6 standalone read-only alpha decision

**Decision (2026-12-09 UTC):** Project owner Corey Robertson approved the
standalone lab alpha for himself only. Corey Robertson is the sole named
tester. This records that decision under [Alpha Exit](../governance.md#alpha-exit).
It is not general alpha availability, certification, a gate pass, or a
production release.

## Approved setup

- Candidate: the existing [v0.1.0.dev6 prerelease](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev6),
  commit `0e86c9da013d1fc777c2db54fbae4fbe578080d5`. The test record
  reports verification of the release attestations and artifact digests
  before installing the distributed M1 artifacts.
- SHA-256, daemon: `53f46d2a77764554834e75bdb35dbd0f36e6c35545145f6e39a17cb8779fb959`.
- SHA-256, M1 installer wheel: `5650aa5c9271f0452206018ff80d311083203f823c652b8d99a7d1b87eca5c23`.
- Standalone disposable vSRX running Junos `24.4R2.21` with Veriexec enforcing.
  Fresh M1 install on the documented lab baseline. Private management only:
  fxp0 HTTPS with the installed certificate fingerprint pinned, and a
  restricted local Junos operator using password NETCONF on device loopback.
  No public listener or SSH forwarding.

## Evidence and limits

- [Exact-artifact test record (#71)](https://github.com/robertsonc/jwicket/pull/71):
  fresh install, startup, daemon recovery, restricted sign-in, allowed read,
  denied read, and sign-out with invalidation of the old session all worked.
- [Documented rollback replay (#74)](https://github.com/robertsonc/jwicket/pull/74):
  stock uninstall removed the application and listener but left configuration
  behind. The documented manual rollback restored the exact pre-install
  baseline on the disposable test box. This is not an automatic uninstall pass.
- The 501-session refusal worked; successful 499/500-session reads took about
  26 seconds, above the 20-second target. Sustained load is not qualified.
- Unsupported outside this setup. No other testers, hardware SRX (including the
  SRX4100), HA install, remote AAA, public access, or J-Wicket configuration
  writes are authorized by this decision. No installer refusals or criteria
  are changed.

## Release record

Link the accepted test record, rollback, and this decision from the existing
dev6 release notes after the evidence is on main. The tag and distributed files
stay unchanged. Until that bookkeeping is complete, this is the scoped owner
approval, not a claim that every Alpha Exit record requirement has been filed.
No G1–G5 status or qualification-matrix cell changes.
