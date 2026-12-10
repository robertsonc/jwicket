# Dev6 standalone vSRX documented rollback replay

**Scope:** Owner-authorized disposable lab test, not certification or a release decision.
Tested on a separate standalone vSRX running Junos `24.4R2.21` on 8 December 2026 UTC.
No test used the four QA vSRXs or the physical SRX4100. The original [Alpha Exit
evidence PR](https://github.com/robertsonc/jwicket/pull/71) records the stock uninstall mismatch.

- Candidate: [published v0.1.0.dev6](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev6),
  source `0e86c9da013d1fc777c2db54fbae4fbe578080d5`.
- Released daemon SHA-256: `53f46d2a77764554834e75bdb35dbd0f36e6c35545145f6e39a17cb8779fb959`.
  Released M1 wheel SHA-256: `5650aa5c9271f0452206018ff80d311083203f823c652b8d99a7d1b87eca5c23`.
  Used unchanged attested assets and verified the published checksums before installation.
- Access: isolated private management network; fxp0 HTTPS with the installed certificate fingerprint
  checked, and per-operator password NETCONF to the preconfigured device loopback. No public
  listener, TLS fallback, or firewall writes through J-Wicket. Veriexec reported
  `loaded active enforce`.

| Check | Observation |
| --- | --- |
| Baseline | No J-Wicket application or listener; committed configuration captured before the install. |
| Startup | Published M1 install passed C4–C8 and confirmed. Pinned HTTPS returned 200 for the expected build. |
| Restricted browser session | The read-only operator signed in and read routing-engine health. The configuration view showed denial. Sign-out cleared the session and reuse of the protected endpoint returned 401. |
| Recovery | JET respawned the daemon after a scoped SIGTERM. The restricted browser checks passed again. Restart to completed browser round trip was 10 seconds, not a downtime measurement. |
| Stock uninstall | Confirmed removal of the service; C13 found no daemon on two reads 10 seconds apart. The listener and application files were gone. The original configuration still differed by the Python language setting and the empty application hierarchy. |
| Narrow rollback control | Deleting only the empty application left an empty parent. The verification failed, the commit was not confirmed, and Junos restored the prior post-uninstall state on timeout. |
| Documented rollback | After expiry, the exclusive candidate deleted the Python language setting and the empty installer-created extensions hierarchy, which was absent from the pre-install revision. The full configuration snapshot matched before confirmation, the listener stayed closed, and the app files stayed absent. A native Junos comparison against the original pre-install revision found no changes after confirmation. |

The [redacted browser observations](operator.jsonl) include both sign-ins and sign-outs.
The [restoration result](restoration.json) records both the snapshot and native Junos checks.
This demonstrates baseline restoration **with the separate rollback**, not uninstall alone.
The project owner's Alpha Exit decision, named testers, and release-note link remain separate.

The [documented procedure](../../install.md#verify-and-restore-a-disposable-lab-baseline)
treats full restoration as a separate check and never reloads the whole snapshot or deletes an
unrelated hierarchy. The script inventory check distinguished pre-existing image files from
configured or new dependencies. The release's ownership-comparison fix is separate:
[PR #73](https://github.com/robertsonc/jwicket/pull/73). It was not applied in this replay.
