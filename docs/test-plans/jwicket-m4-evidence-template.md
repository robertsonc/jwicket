# M4 first-device evidence record — <RUN_ID>

**Status:** NOT RUN / BLOCKED (edit only from attached observations)  
**Disposition:** proposed / owner-reviewed / owner-verified (not certified)  
**Runbook:** `jwicket-m4-qualification-runbook.md`, revision 0.1  
**Scope:** Q-INST-06 M4 cell only; no G1, Q-SEC-01 or cross-method qualification claim.

## 1. Authorization and lab cell

| Field | Record |
| --- | --- |
| Run ID, UTC start/end | |
| Operator, verifier, lab owner | |
| Owner approval reference/date | |
| D10/D15 disposition, security-review requirement | |
| Cell A/B/C/D/E, transfer (home copy or pull) | |
| Device alias, model, Junos release/build, standalone status | |
| Python, PyEZ, OpenSSL versions | |
| Management-instance present? Interface, routing table | |
| IP/port (redacted in public copy), independently known hostname alias | |
| Installer account alias/class, non-root effective UID | |
| SSH host-key algorithm/fingerprint, independent verification source | |
| Allowed/denied source aliases, ingress filter proof | |
| Console and snapshot recovery reference | |
| Pre-run NETCONF and Python language state | |
| Pending/scheduled/prepared commit status | |
| Veriexec actual output and source (op script read / read by hand) | |
| Hardware `--lab-hardware` / `lab only`, overrides and reasons | |
| Windows build/client/browser (if applicable) | |

## 2. Artifact gate A0

| Field | Observed value / evidence path |
| --- | --- |
| Published tag and publication UTC | |
| Peeled tag commit, on-main ancestry result | |
| #82 ancestor `2f3259e46ba09c417bf4286d2710dd37850a54a0` | |
| #85 ancestor `4e9ee0898e17eb05f37aa80454314d2ba0d91813` | |
| Source review ref and delta review | |
| Independent P-C record commit / path or P-A/P-B attestation | |
| `SHA256SUMS` independent match | |
| Op SHA-256 / size, local and device | |
| Daemon file SHA-256 / size, local and device | |
| Header source ref, version, payload SHA-256, features D2/D3 | |
| Op embedded bundle hash/size/version/payload/URL | |
| Byte-for-byte reproduced daemon/op (commands and outputs) | |
| Relevant unit-test outcomes / skipped tests | |
| D27 semantic review: TLS only, netconf only, no install removal stage | |
| Artifact gate PASS/FAIL/BLOCKED and approver | |

Do not use dev6 for this post-D27 run. Do not record a local exploration as a published release. If A0 fails, no device writes.

## 3. Evidence index

Keep raw evidence in restricted lab storage. Only reviewed, sanitized copies enter repository; never include key, password, token, cookie, secret configuration, private identifiers or unrelated commit deltas. Hash the sanitized set for reproducibility; record redaction method and reviewer. Use this proposed layout (rename IDs as needed):

```text
README.md                         # completed record and verdict
artifact/
  tag-source.txt
  release-record.sha256sums
  release-sha256sums.txt
  artifact-checks.txt
  source-review.txt
  build-reproduction.txt
  unit-tests.txt
raw-redacted/
  00-baseline.txt
  01-a1-missing-dir-op.txt
  02-a1-rollback.txt
  03-a2-untrusted-dir-op.txt
  04-a2-rollback.txt
  05-a3-cancel-op.txt
  06-a3-rollback.txt
  07-a4-bundle-mismatch-op.txt
  08-a4-rollback.txt
  09-a3b-wrong-comment-or-user.txt
  10-a3b-op-checksum-refusal.txt
  11-a5-apply.txt
  12-a5-post-install.txt
  13-a5-selftest-result.json
  14-a5-probe-result.json
  15-a5-start-log.txt
  16-a5-audit-start.jsonl
  17-a5-install-receipt.json
  18-a5-uninstall-cli.txt
  19-a5-status-first.xml
  20-a5-status-second.xml
  21-a6-public-certificate.txt
  22-a6-browser-fingerprint.png
  23-a6-negative-pin.txt
  24-a6-external-c8.json
  25-a6-access-allowed-denied.txt
  26-a6-netconf-read-signout.txt
  27-a7-rerun.txt
  28-a7-before-after.txt
  29-a8-induced-failure.txt
  30-a8-rollback-and-revert.txt
  31-a8-residue.txt
  32-a8-reinstall.txt
  33-a9-uninstall.txt
  34-a9-after-uninstall.txt
  35-a9-shared-stays.txt
  36-a9-manual-restore.txt
  37-final-baseline-compare.txt
  38-a10-version-transition.txt
  39-windows-path.txt
  40-cli-pull.txt
SHA256SUMS                        # sanitized evidence, not release provenance
```

No entry should imply that missing evidence was captured. Record absent/not applicable explicitly. Include raw internal RPC XML only when obtained through authorized sanitized capture; label any instrumentation or non-stock test separately.

## 4. Baseline / checkpoint ledger

| Checkpoint | UTC | Commit identity (time/comment/index at capture) | Config delta vs baseline | Process/PID | File listing/hash evidence | 9443 allowed/denied | Alarms / management reachability | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Initial clean device | | | | | | | | |
| Operator staging, before bootstrap | | | | | | | | |
| A1 bootstrap pending | | | | | | | | |
| A1 after rollback | | | | | | | | |
| A2 after rollback | | | | | | | | |
| A3 after rollback | | | | | | | | |
| A4 after rollback | | | | | | | | |
| A5 bootstrap confirmed | | | | | | | | |
| A5 diagnostics confirmed | | | | | | | | |
| A5 runtime confirmed | | | | | | | | |
| A7 after rerun | | | | | | | | |
| A8 separate clean baseline | | | | | | | | |
| A8 failed runtime pending | | | | | | | | |
| A8 rollback then revert | | | | | | | | |
| A8 positive reinstall | | | | | | | | |
| A9 after stock uninstall | | | | | | | | |
| A9 after manual restoration | | | | | | | | |
| A10 second tag / final baseline | | | | | | | | |

### Commit timeline

| Stage | Candidate diff expected/actual | Confirmed commit UTC/comment | Deadline UTC | K/C check completion UTC and seconds left | Confirm/rollback UTC/comment | Same-session or bootstrap cross-session observation | Result / evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Bootstrap | | | | | | | |
| Diagnostics | | | | | | | |
| Runtime | | | | | | | |
| Failed runtime | | | | | | | |
| Revert | | | | | | | |
| Uninstall | | | | | | | |
| Separate manual restoration | | | | | | | |

Never claim a confirm was same-session solely from history; record what the transcript and available observation establish. Never use `commit check` to verify a pending commit.

## 5. File evidence

| Path | Expected owner/mode | Expected identity / state | Before | After transfer/install | After stock uninstall / revert | Evidence / result |
| --- | --- | --- | --- | --- | --- | --- |
| `/var/db/jwicket` | U / 0700 real dir | Root-created; stays | | | | |
| `/var/db/scripts/op/jwicket-install-op.py` | U / 0644 | OP_SHA; configured pin | | | | |
| `<home>/jwicket.py` | U / not group/other writable | BUNDLE_SHA; operator staged | | | | |
| `/var/db/scripts/jet/jwicket-next.py` | U / 0644 | BUNDLE_SHA staging; gone after use | | | | |
| `/var/db/scripts/jet/jwicket.py` | U / 0644 | BUNDLE_SHA + JET pin | | | | |
| `/var/db/scripts/jet/jwicket_selftest.py` | U / 0644 | BUNDLE_SHA + JET pin | | | | |
| `/var/db/scripts/jet/jwicket_probe.py` | U / 0644 | BUNDLE_SHA + JET pin | | | | |
| `/var/db/scripts/jet/jwicket-prev.py` | U / 0644 if present | absent on fresh install | | | | |
| `/var/db/jwicket/jwicket.ini` | U / 0600 | TLS/NETCONF, correct IP and instance | | | | |
| `/var/db/jwicket/tls.key` | U / 0600 | mode and owner only; never read/export/hash | | | | |
| `/var/db/jwicket/tls.crt` | U / 0644 | PEM file hash, DER cert fingerprint separate | | | | |
| `/var/db/jwicket/selftest-result.json` | U / 0600 | fresh D2, exact payload | | | | |
| `/var/db/jwicket/probe-result.json` | U / 0600 | fresh D2, modules OK | | | | |
| `/var/db/jwicket/install-receipt.json` | U / 0600 | device receipt; no workstation receipt | | | | |
| `/var/db/jwicket/uninstall-cli.txt` | U / 0600 | generated exact scoped units | | | | |
| `/var/db/jwicket/startup-refused.txt` | U if created | absent on success; retained failure evidence | | | | |
| Logs, audit, rotations | U; actual modes | evidence retained after failure, removed on uninstall | | | | |
| `lab-token`, `lab-ca.pem` | no new file | absent in fresh D27 install | | | | |
| Other files/sentinel | unchanged | preserved by stock uninstall | | | | |

For transfer checks record exact owner/mode **before any correction** and after. Distinguish operator staging from files the installer creates. Record exact file checksum and certificate DER pin separately. Record refusal on a symlink, unsafe owner/mode or mismatched hash, never key contents.

## 6. Health and TLS / reachability

| Check | Actual output or observation | Deadline margin / status | Evidence |
| --- | --- | --- | --- |
| K1/K2 | | | |
| C2 fresh selftest, exact version/payload | | | |
| C3 module probe incl ssl | | | |
| C4 single new start line | | | |
| C5 matching audit start | | | |
| C6 startup-refused absence | | | |
| C7 stable PID at 30 s | | | |
| C8 on-box (default / mgmt_junos NOT AVAILABLE reason) | | | |
| C8 external wrong pin rejected before HTTP | | | |
| C8 external correct pin, HTTP 200 version/build | | | |
| C10 exact committed delta | | | |
| C11 exact history | | | |
| C12 revert/uninstall removal | | | |
| C13 no process twice, 10 s apart; stop RPC if used | | | |

| TLS / access field | Observed result / evidence |
| --- | --- |
| On-box shell SHA-256 certificate fingerprint | |
| Op script SHA-256 fingerprint | |
| Browser SHA-256 fingerprint | |
| External verifier SHA-256 fingerprint | |
| Certificate PEM file SHA-256 (different from above) | |
| SAN IP, subject/issuer, RSA bits, validity | |
| External TLS protocol / HTTP status / version / build | |
| Management allow source IP/route/filter, 9443 result | |
| Denied management source IP/route/filter, 9443 result | |
| Data-plane source/revenue interface, 9443 result | |
| Actual named Junos account sign-in, read parity and sign-out | |
| Restricted account denied read, if applicable | |
| No SSH forwarding or process-wide routing switch | |

`NOT AVAILABLE` is valid for the on-box C8 subcheck in mgmt_junos only as specified; it is never a substitute for external C8 and actual sign-in. A default-instance connection that cannot be made remains an open on-box subcheck. Record raw error and independent result.

## 7. Residue and ownership ledger

| Statement/path | Existed before? | Added by which stage/operator? | Expected stock uninstall/revert action | Actual action / `Stays:` reason | Manual cleanup only? | Evidence / discrepancy |
| --- | --- | --- | --- | --- | --- | --- |
| `system scripts language python3` | | | | | | |
| `system services netconf ssh` | | | | | | |
| op stanza and file | | | | | | |
| diagnostics and daemon stanzas/files | | | | | | |
| root-made directory | | | | | | |
| operator TLS pair | | | | | | |
| settings/receipt/uninstall unit | | | | | | |
| diagnostic result/log/audit/refusal files | | | | | | |
| home bundle / sentinel | | | | | | |
| unrelated config and files | | | | | | |

Record stock result before any manual restoration. M4 shared statements stay; document separately whether owner-approved cleanup returns the original baseline. Unexpected residual config or file, unreadable process state, exit 8 or closed port but remaining process is not a pass.

## 8. Test results and defects

| ID | Result (initial NOT RUN) | Actual exit / observed message | Evidence / deviation / bug link |
| --- | --- | --- | --- |
| A0 release gate | BLOCKED until verified | | |
| A1 absent dir | NOT RUN | | |
| A2 untrusted dir / missing pair | NOT RUN | | |
| A3 gate cancel / wrong name | NOT RUN | | |
| A4 wrong bundle hash | NOT RUN | | |
| A3b foreign pending / wrong comment | NOT RUN | | |
| A3b wrong op checksum | NOT RUN | | |
| A5 fresh stock install | NOT RUN | | |
| A6a default-instance C8 | NOT RUN | | |
| A6b mgmt_junos C8 + external | NOT RUN | | |
| A6c management scope and Junos sign-in | NOT RUN | | |
| A7 idempotency | NOT RUN | | |
| A8 induced failure / rollback / revert / reinstall | NOT RUN | | |
| A9 stock uninstall | NOT RUN | | |
| A9 separate manual restoration | NOT RUN | | |
| A10 second release transition | NOT RUN | | |
| Native Windows | NOT RUN | | |
| CLI pull | NOT RUN | | |

| Defect ID | Severity | Expected vs actual | First divergent command/check | Recovery or workaround (not counted as stock) | Owner disposition |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

## 9. Q-item coverage and residual uncertainty

| Q-item | Observed subset, not full certification | Still open / blocked | Evidence |
| --- | --- | --- | --- |
| Q-INST-01 | | All raw RPC shapes, other platforms until proven | |
| Q-INST-02 | | JET wrong-checksum startup/respawn challenge if not tested | |
| Q-INST-03 | | Session drop / foreign confirm / other lifecycle cases if not tested | |
| Q-INST-05 | | HTTPS copy certificate validation, other transports, unknown op limitations | |
| Q-INST-06 M4 | | Other cells, methods, second tag/in-place upgrade disposition | |

## 10. Review and final disposition

- Runbook version and actual artifact/device cell:
- Stock M4 result (PASS / FAIL / BLOCKED / NOT RUN):
- Successful external TLS and NETCONF sign-in evidence:
- Residual risks or failed/unavailable checks:
- Recovery/cleanup performed and final baseline comparison:
- Owner's dated review and disposition (do not prefill):
- Certification authority/status (remains not certified unless separately approved):
- Proposed documentation update (do not edit `DEVICE_STATUS`, gate G1 or matrix without governance approval):
- Redaction and evidence integrity reviewer/date:

A pass of this record is evidence for the exact tested cell only. It is not a security review, approval for production, full Q-INST-06 certification, or claim that M4 has qualified other platforms.
