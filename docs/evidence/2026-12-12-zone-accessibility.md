# Zone pairs keyboard and accessibility check, 12 December 2026 (Central)

**UI-009-05 passed the sampled keyboard, text contrast and reduced-motion checks.**
[AC-009-05](../specs/009-zone-pairs.md#14-acceptance-tests) remains open. This run inspected
the browser accessibility tree. Actual screen-reader use, unsafe labels, the exact 500/501
boundary and full fixture coverage for UI-009-01 through 06 still need verification.

Codex used Playwright with headless Chromium 140.0.7339.0 on Linux at 03:54–03:55 UTC on
13 December 2026. The run included the zone widget, CSS and concurrent Sessions grid changes in this branch. The development server ran against synthetic
fixtures on loopback. The browser used DejaVu Sans and DejaVu Sans Mono as standard and fixed
fonts. No observed console errors, page errors or securitypolicyviolation events occurred.
No device, server limit change or modified API reply was involved.

## Keyboard and table access

To repeat, run `make dev DEV_FIXTURE=tests/fixtures/branch`, sign in as admin with a nonempty
fixture password and open Sessions. Leave the 5 s poll interval in place. The counts below are
observations from a time-varying fixture.

- At 1440 × 900, activate Zone pairs with Enter. Five Tabs reached the trust to untrust cell.
  Enter opened detail with focus on Matrix. Three Tabs reached Swap. Enter reversed both the
  heading and selector values to untrust → trust. Enter again restored trust → untrust.
- Two more Tabs reached the host choices and another 12 reached the first session.
  Enter opened 371218. Leave the panel open for a poll, then press Escape. Focus returned to
  the visible button for 371218. The server logged two list reads 5.104 seconds apart.
  Before the fix, Chromium could leave focus on the document body after this sequence.
- In a separate run, Enter on host 10.10.0.11 and on Unidentified kept the active choice
  focused. On the final page, focus moved from Next to Previous. Activating Matrix returned
  focus to the initiating cell. A second session, 370840, also regained focus after a poll.
- The accessibility tree showed the table “Measured traffic by direction”, column headers
  Direction, pps, Mbps and Status, and row headers “Forward from trust to untrust” and
  “Reply from untrust to trust”. Both rows exposed numeric cells, contributor fractions and
  the partial-rate state. At 375 × 812 with touch emulation, the traffic block occupied 309 px
  and the pair container 341 px, with no horizontal overflow in either on this pair.

## Contrast and motion

For the matrix and selected pair, inspect enabled, rendered text nodes and selects in the zone
area and view switch. For each scheme and theme, wait 210 ms after switching. Composite CSS
background colours over ancestor backgrounds, linearise sRGB channels and compare relative
luminance with the 0.05 offset. The minimum sampled text contrast ratios, rounded down, were
the same in both views.

| Scheme | Dark | Light |
| --- | ---: | ---: |
| HPE | 9.81 | 6.65 |
| Obsidian | 7.92 | 8.79 |
| Nordic | 8.10 | 9.21 |

This check excludes disabled controls, visually hidden labels, native popup surfaces and
non-text graphics. It does not establish full WCAG conformance.

With reduced motion emulated from navigation, the zone canvas made zero arc calls through
a second sample while the table showed measured rates. Switching to no preference produced
784 calls in about 1.4 seconds. Switching back to reduced motion left the count at 784 both
200 ms and 700 ms later. The probe counted calls to the original canvas arc method only on
canvases under the zone section.

## Other fixtures

- On branch as auditor the matrix reported 0 of 125 mapped. Zone unknown moved focus to
  Back, and Enter restored focus to Zone unknown.
- On branch-edge the view switch was unavailable for the unfiltered admin and sessions-denied
  cases. On cluster-lsys as admin the matrix reported 111 mapped and 111 backups separately.

The 12 zone-pair module tests and 32 static-asset tests passed.
