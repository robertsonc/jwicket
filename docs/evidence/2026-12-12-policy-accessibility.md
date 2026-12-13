# Policies and Objects keyboard and contrast checks, December 12, 2026

[UI-001-17](../specs/001-policy-inventory.md#8-ui-requirements) passed the fixture checks
below. This extends the [earlier browser check](2026-12-12-policy-followup.md) to all
three colour schemes, both themes and the extra states that exposed contrast problems.
The result covers these tasks in Chromium. It does not certify WCAG conformance or
qualify a device.

## Browser and inputs

We drove the loopback development server with external Python Playwright 1.62.0 and
headless Chromium 140.0.7339.0 at 1440 × 960 with reduced motion. We set Chromium's
standard and fixed fonts to DejaVu Sans and DejaVu Sans Mono. The run took place
December 13 around 03:52–03:55 UTC, December 12 in Kansas. We tested on the integration
branch based on `169bc9b`, including the per-pair layout in policies.js blob `2b00ecd` during the
keyboard and contrast work. No page exception, console error or CSP violation occurred.

Run `make dev DEV_FIXTURE=tests/fixtures/branch` and repeat with each fixture in the table.
Use a fresh context per account. Each state was checked in Obsidian, HPE and Nordic,
in day and night mode. The 48 fixture and view combinations produced 288 contrast checks,
plus targeted reruns after fixes.

| Fixture | Account | States per account |
| --- | --- | ---: |
| branch | admin | 12 |
| branch-edge | admin | 12 |
| branch | auditor | 2 |
| branch-edge | auditor | 2 |
| cluster-lsys | admin | 10 |
| cluster-lsys | lsys-a-admin | 10 |

On each readable root inventory, open Policies, expand Summary, open the first rule,
scroll to its evaluation order, return to the list, open Warnings and then filter with
`action:permit`. In Objects, inspect Zones, Address books and Applications and select
the first row of each populated tab. The cluster root has no address or application rows.
The auditors saw the two access-denied views.

## Keyboard observations

- From Policies, Tab reached Summary. Enter expanded it. Arrow keys, Home, End and
  Ctrl+Home moved focus in the matrix. Enter on trust → untrust applied the pair filter.
  Tab reached the query input. Enter applied the permit query and clearing it restored
  the unfiltered list.
- Enter on baseline-dns focused the detail heading. Tab reached the previous-policy
  control. Escape returned focus to baseline-dns. On branch we also opened the second
  global-blocklist occurrence and checked that Escape restored the exact invoking button.
- Tab reached JSON export. Enter moved focus to Save. Tab and Enter cancelled it.
  Space toggled the warnings panel. On the cluster, Enter, Down and Enter selected
  LS-A and then T-1, displaying a-out and t-out-web respectively.
- On Objects, the left and right arrows changed tabs. Tab reached row names. Enter
  selected trust and opened corp-lan and tcp-8443 details on the populated tabs.
  Escape returned focus to the opening address or application button.
- The policy and object tables rendered native rows. The virtualized table row-count
  clause did not apply. The zone matrix used a grid with all rows present, including
  the header (4 on branch, 5 on branch-edge and 3 on cluster-lsys).

## Contrast findings and recheck

Chromium's DevTools `Audits.checkContrast` ran with `reportAAA` false. We recorded the
reported selector, ratio, text and whether the element or a descendant was at the
center of its bounding rectangle. The following visible text fell below 4.5:1 before
the [stylesheet fixes](../../src/jwicket/static/css/policies.css).

| Text | Lowest ratio observed |
| --- | ---: |
| Hidden-character badges | 3.30:1 |
| Excluded service telnet | 3.99:1 |
| Policy links on the warning panel | 4.23:1 |
| Deactivated labels and wide service or protocol labels | 4.40:1 |
| Missing reference label | 4.46:1 |

Mixing each foreground with the theme text colour cleared these findings. We repeated
the warning checks after the link fix on both branch fixtures in all six colour modes.
No tested content with a visible center retained a low-contrast finding. The wordmark
dash was excluded as logo text. Chromium also reported covered or offscreen nodes and
a query text layer beneath the input. We checked the evaluation order, unified-policy
notice, end of the warnings list and zone control-character badges again after scrolling
them into view. The center test can miss partially visible text and cannot judge all
overlapping layers. The run did not include screen readers or other browser engines.
