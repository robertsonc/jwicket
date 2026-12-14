# SRX4100: fresh install of v0.1.0.dev8 by M3 from the lab server, 2026-12-13

**Owner-verified once the owner has checked it; never certified. This record passes no gate and
marks no gate or matrix cell. It records no Alpha Exit decision for `v0.1.0.dev8`.** This run carries
out governance [D32](../../governance.md#25-decisions-pending). The owner gave it in chat on
2026-12-13: "D29: install v0.1.0.dev8 by M3 from the lab server on the lab SRX4100, testers: me".
D29 was already in use, so it is recorded as D32. It is a fresh install, not an upgrade:
`v0.1.0.dev7` was removed at step 6 of its
[Alpha Exit run](../2026-12-10-srx4100-alpha-exit/README.md) on 2026-12-10.

## Setup

- **Device:** lab SRX4100 `LAB_HOSTNAME`, Junos 25.2R1-S1.4, standalone (`show chassis cluster
  status`: not enabled), veriexec `loaded active enforce`, managed over outbound SSH by
  `EMS-srx.sdcloud.juniperclouds.net`. The device clock runs about 33.5 minutes fast, so times in
  device CST read about 34 minutes later than the real time.
- **Candidate:** `v0.1.0.dev8`, published 2026-12-13T22:48:58Z from `a0a9ded` (#133), immutable,
  pre-release. `jwicket.py` SHA-256 `22097f6e…77e0`, payload `533f498608af0f1b…`. Its release record,
  `docs/releases/v0.1.0.dev8.sha256sums`, was merged in #134 before the run.
- **Method:** M3, the container `jwicket-install:0.1.0.dev8` built on the lab server `LAB_SERVER`.
  It uses the QA sweep's state directory and known-hosts file and a one-key agent, as in the dev7
  run. Account `jwicket` by key; `--access tls --listen-address LAB_MGMT_IP --lab-hardware
  --ack-managed`.
- **Testers:** the owner (D32).

## Results

| Step | Desk UTC | Result | Raw |
| --- | --- | --- | --- |
| Release checks | first 22:49 to 22:50 (output not saved); rerun 23:26 and filed | Met: release attestation and all five assets; build provenance for all four, `refs/tags/v0.1.0.dev8`, `a0a9ded`, GitHub-hosted; four `OK` digests; header version, source ref and payload; the record on `main` `cmp`-identical; P-D for `jwicket.py` byte-identical | `A1` |
| Image | 22:51 | Met: the context's wheel and requirements file came from the release, verified by attestation, with `sha256sum -c` passing on the lab server; image `sha256:1425415b…`; `--version` `jwicket-install 0.1.0.dev8` | `A2` |
| Before | about 22:52 | No commit since step 6b (2026-12-10 22:34:58 device CST); `/var/db/jwicket` empty, `jwicket`'s, 700; no J-Wicket process; `language python3` and the empty `application` container present | `B1` |
| Dry run | 22:54:54 | Met: P-C passed (P-A skipped, no `gh` in the container); bundle and payload as released; host key matched; refusals R-MODEL and R-MANAGED only, each overridden; two stages planned (diagnostics, then runtime) and the files; `language python3` and `netconf ssh` kept | `C1` |
| Apply | 23:22:04 to 23:23:53 | Met: exit 0. The owner typed `LAB_HOSTNAME` and `lab only`. Diagnostics committed, C2 (version `0.1.0.dev8`), C3, C10, C11 passed, confirmed. Runtime committed; C4 one new start line `version=0.1.0.dev8 payload=533f498608af0f1b`, C5, C6, C7 (process 77139 at both reads), C8 (200, version and build over HTTPS with the pinned certificate), C10, C11 passed, confirmed. New certificate, fingerprint `D7:60:B9:FD:…:CA:43` | `C2`, `C3` |
| After | 23:24:53 to 23:24:58 | Met: four new commits by `jwicket`; `compare rollback 4` shows only the three `jwicket*.py` entries with checksum `22097f6e…`; process 77139; the three scripts in `/var/db/scripts/jet`; eight files in `/var/db/jwicket`, all 0600 but `tls.crt` (0644); one start line, `listening on LAB_MGMT_IP:9443 tls=True backend=netconf routing_instance=mgmt_junos`; veriexec still enforcing; the manager's connection `ESTABLISHED`; only the two license alarms, raised again after the commits | `D01` to `D09` |
| TLS from the desk | 23:24:58 | Met: the served certificate's SHA-256 is the installer's printed fingerprint, CN and IP SAN `LAB_MGMT_IP`, valid to 2027-03-13; `/api/session` over curl with that certificate as the only CA: 200, `version 0.1.0.dev8`, `build 533f498608af0f1b`, `backend netconf`, not signed in | `D10`, `D11` |

The owner's one-key agent was stopped after the apply: no `ssh-agent` was listed on the lab server
(`C3`). Claude Code's agent for the dry run was stopped right after it (`C1`, last lines).

## The owner's first sign-in

Added after the install. The owner signed in from their browser through the lab server's proxy and
reported in chat on 2026-12-13: "I logged in, it's working. On dev 8." J-Wicket's audit trail on the
device, read afterwards (`D12`), agrees:

| Desk UTC | Event | Result |
| --- | --- | --- |
| 2026-12-14 00:28:31 | `login` | `backend netconf`, account `ADMIN_C`, from `LAB_SERVER_IP` (the proxy) |
| 00:28:33 to 00:28:41 | First reads | inventory (3 policies, configuration `ok`), summary-only sessions `ok`, health (routing engine and SPU `ok`), sessions `ok` with 32 rows, the session-deny report `ok` |
| 00:31:58 to 00:32:43 | Later reads | a filtered sessions read (1 row), sessions `ok` with 29 rows, the session-deny report `ok` |

This closes the installer's caveat that the `netconf` backend's reach to the device's NETCONF
"rests on the probe (check C3) only" until someone signs in once: a sign-in and live reads over
NETCONF worked on this install. It was one owner's sign-in and a few minutes of use; it is not a
soak, a load test or a check of every view.

## Not covered

- Restart recovery, crash respawn, removal, and any load or browser test of dev8's new console
  views on this device. The CHANGELOG's known limitations for `v0.1.0.dev8` (Q-LOAD-02, AC-009-05 to
  07) stay open.
- An Alpha Exit run or decision for `v0.1.0.dev8`.

## Deviations

1. **The release checks' filed output is a rerun.** The checks ran first at 22:49 to 22:50, before
   #134 merged, and their output was not saved. They were run again at 23:26, after the install,
   to file `A1`. Between the two runs only #134 changed on `main`.
2. **The dry run had no terminal** (no `-it`), as at dev7: it does not prompt.

## Files

`raw/` holds the redacted files; each file's first line names the tag, commit and payload.
- `A1`, `A2`: the release checks and the image build.
- `B1`: the reads before the install.
- `C1` to `C3`: the dry run, the apply (carriage returns stripped) and the lab server's state
  directory after it.
- `D01` to `D11`: the reads after the install, and the TLS checks from the desk.
- `D12`: the audit trail after the owner's first sign-in.

Not filed: the receipt and journal (paths only), the key, the settings file's contents and the
certificate itself (its fingerprint is in `C2` and `D10`). In `show system connections` only the
manager's line is kept. Redactions: `LAB_HOSTNAME`, `LAB_MGMT_IP`, `LAB_SERVER`, `LAB_SERVER_IP`,
`DEVICE_MANAGER_SRC_IP`, `MANAGER_IP`, `PUBLIC_IP` (a filter in `D12`), `SERIAL`, `ADMIN_A`, `ADMIN_B`, `ADMIN_C`, `SCRATCH` and `~`.
The manager's host name is kept, as in the earlier SRX4100 records.
