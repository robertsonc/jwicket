# Policies and Objects browser follow-up, December 12, 2026

[AC-001-21](../specs/001-policy-inventory.md#8-ui-requirements) remains open. Nine of the
eleven partial checks in the [first run](2026-12-12-ac-001-21/README.md) now pass on
synthetic inputs. Together the two runs cover 15 of 17 requirements. The outstanding
checks concern the placement of global rules and the breadth of accessibility testing.
This record leaves sign-off, device qualification and parity status unchanged.

## Method

The follow-up ran around 02:47–02:51 UTC on December 13, still December 12 in Kansas.
We used the same external Playwright 1.62.0, headless Chromium 140.0.7339.0, font
settings and 1440 × 960 viewport as the first run. We used the loopback development
server with temporary copies of [branch](../../tests/fixtures/branch/config.xml) and
[branch-edge](../../tests/fixtures/branch-edge/config.xml), signing in as admin unless
specified below. The starting revision was `772e196`. We repeated affected checks as the
missing-section, contrast and group display changes in this branch became available.

The XML additions below are synthetic parser inputs. They make no claim about commands
or configurations a device accepts. Two browser response substitutions are called out
explicitly. No uncaught exception or CSP violation occurred. Chromium logged one expected
failed-resource error for the deliberate 401.

## Checks that now pass

Each row adds to the observations for the same ID from the first run.

| ID | Procedure and observed result |
| --- | --- |
| UI-001-01 | For the inventory response only, Playwright set `meta.read_as` to user `lab-fixture` and backend `lab-token`. Policies and Objects both showed “lab token: as lab-fixture” with the amber chip class. This checks presentation only. |
| UI-001-04 | In three separate branch copies, set `inactive="inactive"` on security, policies or the first outer policy. Rows named the respective security, security policies or zone-pair reason. The first two also flagged the inactive default. On branch-edge the part-off detail named `match source-address cafe.de` as deactivated and distinguished it from the active rule. |
| UI-001-05 | Set `junos:group` on a policy, security zone, interface, address book, address, address set, application and application set. Give each name child a different group. Previously Objects named the inherited field but omitted the contributing group. After the fix the browser showed both group names and inherited fields for each type. |
| UI-001-06 | Added a distinct unfamiliar child element to each of those eight nodes. The warnings listed all eight names. On branch-edge both views reproduced all 23 snapshot and scope warnings in order, comparing each warning's text content to the inventory response. The allow-web detail grouped the owner note, second line, migration note and pair note under configuration comments and exposed the direction controls as U+202E and U+202C. |
| UI-001-07 | In global, create a set of 513 distinct /32 leaves. Use it as source for baseline-dns with a nonexistent destination. Detail reported a stop at 512, named the missing destination and left address placeholders. For allow-web, use web1, web2 and tcp-8443 with source port 50000. The command supplied 10.20.0.10, 10.20.0.11, 50000, 8443 and tcp in the corresponding fields. |
| UI-001-11 | Pressed Enter on trust, corp-lan, web-servers, tcp-8443 and web-apps. Each selection opened its own detail and configuration path, distinguishing sets from individual objects. |
| UI-001-13 | Added fixture users with `get-configuration` set to `failed` and `unsupported` in errors.json. Both views showed the appropriate state and explanation. Removing security entirely previously led Policies to claim the default decided every flow. The recheck showed the missing-section card, explained possible login-class filtering and withheld the default action. Objects also explained the ambiguity. |
| UI-001-14 | Playwright answered inventory refresh with HTTP 401, `signed_out: true` and error text “Fixture device disconnected”. Sign-in returned and identified the device session ending with that text. The first run measured Retry-After separately. |
| UI-001-16 | Combined the first run's browser storage checks and both runs' CSP observations with all 32 [static tests](../../tests/test_static.py) and three [Trusted Types policy tests](../../tests/test_preauth_bounds.py), which passed. |

## Remaining checks

**UI-001-03.** The main list groups global rules after all pairs. The selected policy's
detail supplies the per-pair order. The requirement describes per-pair sections, so the
main list still needs a decision or a layout change.

**UI-001-17.** Tab reached Summary, the policy filter and baseline-dns. Enter opened
detail and moved focus to its heading. Escape returned focus to baseline-dns. On Objects,
Tab reached Zones and successive Right Arrow presses selected Address books and
Applications. The inspected tables rendered native rows without virtualization.

Before the CSS fix, Chromium's `Audits.checkContrast` with `reportAAA: false` flagged
policy text at 3.99:1 in Obsidian day and zone text at 4.42:1 at night. After the fix
we checked Policies, Zones, Address books and Applications in both modes of Obsidian,
HPE and Nordic. Across those 24 main views only the brand wordmark dash was flagged
in day mode (1.85:1 or 1.93:1). We counted it separately from application text.
In the Obsidian day baseline-dns detail, Chromium also flagged an offscreen skipped
deny badge at y=1415. Scrolling the same node to the center and checking again cleared
that finding. The run samples keyboard paths and visible text. It does not establish
AA contrast or keyboard reachability for every control, detail and interaction state.
