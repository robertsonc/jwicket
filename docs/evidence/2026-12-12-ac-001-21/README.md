# Policies and Objects browser check, 2026-12-12

[AC-001-21](../../specs/001-policy-inventory.md#8-ui-requirements) remains open. The six normal
fixture runs produced no console errors, uncaught exceptions or CSP violations. We verified the
source-port correction in the rendered commands. Several cases still lack browser evidence,
including AA contrast, the lab-token banner and truncated resolutions. No parity row changes
or device qualification follow from this check.

## How to repeat the check

The run started at 02:19 UTC on December 13 (December 12 in Kansas), on the integration
branch based on `c7238b3` with Git blobs `85f0a84` for policies.js and `5c951e9` for api.js. Sessions and Logs work was concurrent. The server was
[`jwicket.devserver`](../../../src/jwicket/devserver.py) on loopback. Run
`make dev DEV_FIXTURE=tests/fixtures/branch` from the repository root, then repeat for each
fixture below. Use a fresh browser context per user and any nonempty fixture password.
Open Policies, inspect the first rule with Enter when available, close with Escape, and open
Objects. Try the additional actions below as admin.

| Synthetic fixture | Accounts tested | Example check |
| --- | --- | --- |
| `branch` | `admin`, `auditor` | Matrix selection |
| `cluster-lsys` | `admin`, `lsys-a-admin` | Logical system detail |
| `branch-edge` | `admin`, `auditor` | Configuration warnings |

[The cluster fixture](../../../tests/fixtures/cluster-lsys/users.json) has no `auditor`.
The extra cluster account exercised the root view. It does not simulate a denied read.
Both branch fixtures exercised that case.

We used external Python Playwright 1.62.0 with headless Chromium 140.0.7339.0 at 1440 × 960.
The headless shell initially rendered monospace text at zero width. For the recorded runs
we set Chromium's fixed and standard fonts to DejaVu Sans Mono and DejaVu Sans through
`Page.setFontFamilies`. We captured visible text, control states, request URLs and status,
console and page errors, and `securitypolicyviolation` events from document startup.
This record contains written observations only.

## Results by UI requirement

Pass means the named check succeeded on the fixtures. Partial identifies untested parts or
a difference from the wording. Each number below carries the prefix `UI-001-`.

| ID | Result | Observation and remaining checks |
| --- | --- | --- |
| 01 | Partial | Both views showed host, model, release, user, scope, read time and source or denial. Branch showed `central-mgr`. Cluster showed `RG0 primary node0`. Check the amber lab-token variant separately. |
| 02 | Pass | The fixture notice occupied all 1,440 pixels across the top of both views, including denied reads. |
| 03 | Partial | The trust → untrust detail listed baseline-dns, allow-web, skipped block-telnet, global-blocklist and default-policy in that order. The main list groups global rules once after all pairs. Confirm whether the per-pair detail satisfies the section requirement. |
| 04 | Partial | block-telnet retained position 3 with its deactivation reason. Tenant T-1 named the inactive scope. Edge marked permit-all, rematch and pre-ID deactivated. Other ancestor reasons remain untested. |
| 05 | Partial | corp-baseline appeared on a rule and an address, mgmt-baseline on the zone view and node0 on the cluster policy. Check inherited parts and multiple groups on each remaining type. |
| 06 | Partial | Edge showed a comment badge, hidden-character warning, settings not shown and warnings naming disabled parts on rules, zones, books and applications. Full verbatim comparison remains open. |
| 07 | Partial | baseline-dns resolved corp-lan to 10.10.0.0/16 from global. Its command used `source-port <source-port>` and an address placeholder. LS-A and T-1 showed `logical-systems LS-A` and `tenants T-1` in their configuration paths and `logical-system LS-A` and `tenant T-1` in the match commands. Exercise truncation, unresolved detail and unambiguous prefill. |
| 08 | Pass | Switch to LS-A. The default row reads “not configured (Junos default: deny-all)”. |
| 09 | Pass | Open Summary and press Enter on trust → untrust. The nine-cell matrix set `from:trust to:untrust` and showed the pair. Selecting the same cell cleared the filter. |
| 10 | Pass | Tested all 13 keys below. Chips said Browser, the explanation said Browser filtered, and the queries issued no inventory reads. `addr:` showed COL 6 and a caret. |
| 11 | Partial | Opened Zones, Address books and Applications on both branches as admin. Edge marked an interface, address book, set member and application port deactivated. Check individual detail panels across all three tabs. |
| 12 | Pass | Count live showed one live session in baseline-dns detail. Each link opened its target with `policy:baseline-dns`. Logs requested traffic-log with `contains=baseline-dns`. |
| 13 | Partial | Both auditors saw the login-class denial with no policy or object rows. Check failed, unsupported and missing-security-section responses. |
| 14 | Partial | See the separate HTTP checks below. A device-ended session with `signed_out: true` remains untested. |
| 15 | Pass | CSV and JSON each called `/api/export` for root and returned 200. Both offered Save and Cancel with branch-fw-01, Root system, UTC read time and admin. Cancel was selected. |
| 16 | Partial | At the end of each run session storage and IndexedDB were empty. Local storage keys were limited to summary and theme preferences. No CSP event fired. The browser run alone cannot establish every text insertion path. |
| 17 | Partial | Enter opened a rule and selected a matrix cell. Escape dismissed detail. Switched from day to night. A keyboard traversal, contrast measurements and virtual grid audit remain open. |

## Branch query checks

Enter each query separately after deselecting the matrix cell. Counts exclude the default
row. The address results include uncertain matches. The UI named `partner-portal` as
unreadable on both address and destination searches.

| Query | Policies out of 10 |
| --- | ---: |
| `from:trust to:untrust src:10.10.3.4` | 3 |
| `addr:10.10.3.4` | 10 |
| `dst:10.20.0.50` | 8 |
| `name:allow-web` | 1 |
| `zone:trust` | 7 |
| `app:junos-ssh` | 1 |
| `action:deny` | 3 |
| `group:corp-baseline` | 2 |
| `inactive:yes` | 1 |
| `log:close` | 3 |
| `count:yes` | 1 |

## Separate HTTP checks

On branch as admin, Playwright intercepted the next inventory refresh once and returned
HTTP 429 with `Retry-After: 3`. The retry reached the route 3.012 seconds later and the
development server returned 200. Clearing context cookies and refreshing then returned
401. The sign-in form explained that the browser no longer had a session. Chromium logged
two failed-resource console errors for those deliberate HTTP responses. No page exception
or CSP violation accompanied them.
