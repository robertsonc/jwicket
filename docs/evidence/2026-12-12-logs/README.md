# Logs browser check, December 12, 2026 (Central)

The [Spec 004](../../specs/004-live-sessions-and-logs.md#8-ui-requirements) Logs state cards
passed the UI-004-41 cases below. The browser also showed rotation, selective hiding of NETCONF
reads and the unknown close reason that the [November check](../2026-11-29-ac-004-20-browser-check/README.md)
could not exercise. AC-004-20 remains open. This targeted run does not establish parity or qualify a device.

## Method

The run used Python Playwright 1.62.0 outside the repository, headless Chromium 140.0.7339.0,
1440 × 980 and 390 × 844 CSS pixels, and the loopback development server. Chromium needed its
fixed and standard fonts set to DejaVu Sans Mono and DejaVu Sans through the DevTools protocol
because the default fixed font rendered blank. No product styles were injected. The browser showed
UTC on December 13. No browser console errors, uncaught page errors or CSP violations were observed
during the recorded checks.

The source cards were present in logs.js blob `739db10`. The rotation, NETCONF and traffic export
checks preceded the header change in logs.js blob `755ddb0`. The timestamp, pause and resume checks include it.
Use `make dev DEV_FIXTURE=tests/fixtures/branch` with each [fixture](../../../tests/fixtures/README.md)
in turn. Sign in as `admin` unless otherwise indicated. All replies were synthetic. Counts vary with time.

This written record omits screenshots. AC-004-20 still requires desktop and phone screenshots.

## Observations

| UI-004 | Check and result |
| --- | --- |
| 04 | On `branch`, open `interactive-commands` and press Space twice. The UTC read time stayed in view through LIVE, PAUSED and LIVE at both widths. On the phone it held at 02:20:15 on pause and advanced to 02:20:17 on resume. Hidden tabs, minimum intervals and Retry-After were outside this check. |
| 30, 31 | The picker showed file metadata, report notes and disabled badges. On `cluster-lsys` the traffic card named the remote destination 192.0.2.50 and local reporting. The phone report used `lsys-a-admin`. With deactivated mode and report, the card identified the vSRX event default, its basis and both inactive settings. |
| 36, 37 | Search `SYNTHETIC` in `branch` → `traffic-log` and click a row gutter. The query marked 47 matches and the decoded close retained “SYNTHETIC undocumented reason”. A BSD close showed TCP FIN, session 129585 and NAT fields. A generic commit showed the host, process, tag and message parts. A live session link and clipboard contents were not verified. |
| 38 | On `branch`, leave `interactive-commands` open across a five-minute UTC boundary. The 02:20:00 notice announced a fresh tail and kept older lines. On `traffic-log` turn Follow off. The pill counted 30 new lines. The first reply's `dropped` value of 1862 matched “1,862 older not read”. |
| 40 | On `branch`, `interactive-commands` hid 51 own reads while showing `nms-poller`. Clicking Show revealed `admin` summary reads. The footer explained NETCONF noise. The `branch-edge` phone view also retained the other user. |
| 41 | `branch` as `auditor` named the missing trace permission. On `log-states`, select `traffic-old`, `messages`, log buffer and on-box report. The respective cards explained deactivation, the assumed default, disabled logging and the 23.1R1 requirement on 22.4R3. All four also appeared at phone width. |
| 41 | Additional cases showed the unknown mode card alongside a failed read and retry action. A supported report with a mode caveat retained all three rows below its note. |
| 42 | Pause `branch` → `traffic-log` at 2,000 lines. JSON, CSV and raw downloads each contained 2,000 records excluding headers. JSON identified the fixture, device, user, query and source. This tests one window size. No J-Web comparison was run. |

## Temporary fixture variants

Each case used a separate copy outside the checkout, served by the same development server as
`admin`. The browser received the normal API responses.

- For the default mode case, replace `<mode>event</mode>` in the branch configuration with
  `<mode inactive="inactive">stream</mode><report inactive="inactive"/>`.
- For the unknown mode and failure, remove that original mode from another branch copy, change
  both product names in `get-software-information.xml` from `vsrx` to `synthetic-model` and add
  `"admin:get-log": "failed"` to `errors.json`. Open `interactive-commands`.
- For the report note, change the cluster configuration's stream mode to event, leaving reporting enabled.
- For the two BSD decodes, omit `live.json` from a branch copy and append the November 24 TCP FIN
  line for session 129585 from [the parser tests](../../../tests/js/logparse.test.mjs) to
  `logs/messages.log`. Open `messages` and select the close and commit rows.
