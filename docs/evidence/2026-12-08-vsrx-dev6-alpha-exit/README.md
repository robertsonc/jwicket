# Dev6 standalone vSRX Alpha Exit evidence

**Status:** lab evidence for owner review. This record is not an Alpha Exit decision, certification, or a formal gate pass.

- Candidate: [v0.1.0.dev6](https://github.com/robertsonc/jwicket/releases/tag/v0.1.0.dev6), commit `0e86c9da013d1fc777c2db54fbae4fbe578080d5`.
- Device: standalone disposable vSRX, Junos `24.4R2.21`, on 8 December 2026 UTC.
- Access: private management network only; HTTPS on fxp0 with the installed certificate's SHA-256 pinned. Per-operator password NETCONF via the device's local loopback, explicitly configured before the baseline. No externally published port or SSH tunnel.
- Veriexec reported `loaded active enforce`.
- Artifact: release and asset attestations verified. The daemon SHA-256 was `53f46d2a77764554834e75bdb35dbd0f36e6c35545145f6e39a17cb8779fb959`; the published M1 installer wheel SHA-256 was `5650aa5c9271f0452206018ff80d311083203f823c652b8d99a7d1b87eca5c23`. The installed daemon matched the release digest; its startup log and pinned HTTP health response reported payload prefix `de3e45d37e359dd3`.

## Lifecycle and restricted access

| Check | Outcome |
| --- | --- |
| Baseline | Before install, the device had no J-Wicket registration, daemon file, or TCP 9443 listener. The committed configuration and application-file listing were captured privately. |
| Fresh install | Released M1 preview made no changes. Apply confirmed after C4–C8 passed: new daemon and audit start, no startup refusal, stable process, pinned HTTPS returning 200 for the correct build. |
| Restricted session | Headless Chrome signed in successfully as a local Junos read-only operator. The routing-engine health read succeeded; the configuration read returned a denied panel, and the browser displayed the denial. Sign-out returned 200, cleared the Secure/HttpOnly/SameSite=Strict session cookie, and the next protected inventory read returned 401. |
| Daemon restart | A scoped SIGTERM changed the daemon PID. The same pin, restricted sign-in, allowed and denied reads, and sign-out worked again. The restart-to-completed-browser-check interval was 9 seconds, not a measurement of service downtime alone. |
| Uninstall and restoration | Released M1 uninstall removed the daemon, files, and listener, but left the Python script language and an empty extension-service hierarchy. The installer said Junos history and the workstation receipt disagreed about ownership of the language statement. A verified, narrowly scoped manual cleanup restored the exact pre-install configuration. **Uninstall alone did not restore the baseline.** |

The manual correction applied only to this disposable device after comparing against the pre-install configuration and confirming no other extension-service entries existed. The baseline already included the lab transport, users, and traffic policy. The corrective commit was confirmed only after an independent exact comparison, and both the listener and daemon files remained absent. Do not use the correction as generic cleanup on other boxes.

## Q-RT-01 runtime probe: pass on this build, not certified

The released M1 installer registered the digest-matched bundle as `jwicket_probe.py` and ran it
on-box through JET during C3. The [complete probe output](probe.json) records J-Wicket
`0.1.0.dev6`, Python `3.7.10`, OpenSSL `1.1.1zb`, and `ok` for all nine required modules.
This meets [Q-RT-01](../../governance.md#q-rt-01-runtime-probe) on standalone vSRX
`24.4R2.21` with Veriexec enforcing. It does not cover any other vSRX release or certify a gate.

## 500-session functional boundary

Two isolated endpoints held real TCP connections through the vSRX. The client added only the next connection at 500 and 501. For each request the Junos CLI counted the same matching sessions immediately before and after the J-Wicket API read. The API was read with `limit=500`, first without a filter and then with a device-side destination-port filter. No other traffic traversed the test vSRX. The first endpoint-harness attempt recorded no measurements; the following six are from the corrected harness.

| Matching sessions | Filter | Rows | Outcome | End to end |
| ---: | --- | ---: | --- | ---: |
| 499 | unfiltered | 499 | Listed | 25.686 s |
| 499 | dport=443 | 499 | Listed | 25.998 s |
| 500 | unfiltered | 500 | Listed | 26.348 s |
| 500 | dport=443 | 500 | Listed | 25.860 s |
| 501 | unfiltered | 0 | Refused: over limit | 0.376 s |
| 501 | dport=443 | 0 | Refused: over limit | 0.327 s |

The function passed: 499 and 500 were listed, and 501 returned an explicit refusal with zero rows for both queries. The successful reads exceeded the 20-second operator target in this vSRX setup. The timing is HTTP end to end (count check, RPC, parsing, serialization and transport), not the isolated NETCONF list RPC or a routing-engine resource measurement. It does not qualify Q-LOAD-02 or B1. Measure those stages separately before changing the cap.

Raw observations: [restricted operator](operator.jsonl) and [session boundary](session-boundary.jsonl). The committed artifacts omit credentials, certificate private material, management addressing, raw configuration and device logs.

## Exclusions and approval

This records one distributed, read-only candidate on one platform, release, and access profile for [Alpha Exit](../../governance.md#alpha-exit). It does not prove SSH forwarding, HA, remote AAA, a Junos upgrade, sustained-load budgets, production readiness, live configuration writes, or G1. The owner decision and named-tester approval remain separate. The four-node QA baseline and physical SRX4100 were not changed by this run.

The separate [documented rollback PR](https://github.com/robertsonc/jwicket/pull/74) records the
exact baseline comparison and limits that procedure to a disposable lab. For Alpha Exit, review
that procedure and this candidate record together. Still pending: the owner's verification and
named-tester decision, and a link to the accepted evidence and limitations in the release notes.
Do not infer an automatic uninstall pass from manual baseline restoration.
