# Fixtures

**Everything in this directory is synthetic except `log-samples/juniper-docs.txt` and the `recorded-*` directories**. `recorded-srx4100-25.2R1-S1.4/` holds nineteen replies read over NETCONF from a lab SRX4100 with J-Wicket's exact requests, six of them refusals to a read-only class, four on-box report replies read at its CLI with `| display xml` once the report database held records, and two replies to RPCs J-Wicket does not send (high availability and CLI authorization), read at its CLI as evidence (its `SOURCE.md` says how). `recorded-vsrx-24.4R2-S3.5/` holds five replies read over NETCONF from a lab vSRX on Junos 24.4R2-S3.5, sanitized where they carried addresses, identifiers or host details (its `SOURCE.md` says how). `log-samples/juniper-docs.txt` is a parser corpus of
log lines copied verbatim from Juniper documentation (see [its README](log-samples/README.md)), which
also carries addresses outside the ranges below. The XML follows the Junos configuration and RPC
reply structure as documented for Junos 24.4, but none of it was captured from a device. Addresses
use RFC 1918 and documentation ranges (RFC 5737); secrets are obvious placeholders.

Recorded replies from real releases replace these as qualification test Q-REL-01 runs (see
`docs/governance.md`). A recorded fixture lives in its own directory named after the release and
platform, for example `recorded-vsrx-24.4R2-S3.5/`, with a `SOURCE.md` saying who captured it, when,
with which command, and what was redacted.

| Directory | Shows |
| --- | --- |
| `branch/` | A standalone branch firewall with brownfield traits: a policy and addresses inherited from a configuration group, an inactive policy, nested address sets, a zone-attached address book, a global policy, a policy with settings J-Wicket does not model, and an outbound-SSH central-management client. User `auditor` is denied the configuration read, to show login-class enforcement. Its `live.json` also serves the Sessions and Logs cases listed [below](#cases-for-the-ac-004-20-browser-check): a few sessions that are not `Valid`, an undocumented close reason, `UI_NETCONF_CMD` lines and an `interactive-commands` file that turns over every 5 minutes. |
| `branch-edge/` | A copy of `branch/` with the edge cases J-Wicket must show honestly: deactivated statements (the default policy, policy-rematch, pre-ID, an address, an application, set members, a nested set, a screen, a port, an interface, an attach and a book), a logical system `LS-OFF` whose `[edit security policies]` is deactivated, a logical system `LS-EMPTY` with no security section, configuration comments (annotate) on rules, pairs, the default policy and objects, unified policies, an outbound-SSH client that is deactivated next to one that is not, an application with an ALG and an inactivity timeout, a `functional-zone management`, the time zone `Europe/Paris`, and hidden or direction-changing characters (U+200B, U+0085, U+202E) in names, descriptions and comments. Whether Junos accepts every one of these names is not verified. Its `live.json` is the one of `branch/` plus a dense profile, so about 900 to 1,000 sessions are active and the unfiltered list is refused; users `sessions-denied` and `sessions-failed` have their session reads denied or failing ([below](#cases-for-the-ac-004-20-browser-check)). |
| `log-states/` | Every log-source state: a deactivated syslog file, no `messages` file (so it is assumed), `security log mode stream-event`, four streams (a remote host, a RADIUS server, a local stream file and a deactivated one; their tags are J-Wicket's inferred reading), on-box reporting on a release without the report queries (SRX550M on 22.4R3), `security log disable` and `security log format binary`. It has no session table: `/api/sessions` answers "This fixture has no session table." |
| `cluster-lsys/` | A chassis cluster (two nodes, two redundancy groups) with a logical system and a tenant system, each with its own zones and policies. Its `live.json` serves a synthetic two-node session table that follows the root policies: every session is listed on both nodes under the same session id, the node1 copy has zero counters and no role field, and node1 reports a slightly smaller active count. One profile (`web-out-ha-state`) is the exception: its copies carry `session-state` `Active` on node0 and `Backup` on node1, so the device-marked path and the inferred path both show. Whether a real cluster reports equal ids on both nodes is unknown. |
| `recorded-srx4100-25.2R1-S1.4/` | Recorded, not synthetic: software, cluster status (standalone error), session summary and list, both health reads, the inventory and log-source configuration reads and the security log buffer (25 November 2026); the inventory read again with the time zone, the minimal inventory read, a `get-log` excerpt, the on-box report wrapper with no records, and six `-denied` refusals to a `read-only` class (8 December 2026); three populated report replies (`-populated`) and one with no matching records (`-empty`), read at the CLI with `| display xml` after `security log report` was set (8 December 2026); the high-availability read's `not configured` error and the CLI authorization reply, read at the CLI for RPCs J-Wicket does not send (9 December 2026); from an SRX4100 on Junos 25.2R1-S1.4; parsed by `tests/test_recorded.py`, `tests/test_health.py`, `tests/test_recorded_ha_signals.py` and, for the log excerpt, `tests/js/logparse.test.mjs`. |
| `recorded-vsrx-24.4R2-S3.5/` | Recorded, not synthetic, and sanitized: a session list filtered to one host pair and ICMP (four sessions), the session summary with the same filters (four matches), the unfiltered session summary (six active), a `get-log` read of one log file as a super-user class (`file-content`) and the same read as a restricted class (`rpc-error`, permission denied), from a lab vSRX on Junos 24.4R2-S3.5; parsed by `tests/test_recorded_vsrx.py`; capture and redaction in [its `SOURCE.md`](recorded-vsrx-24.4R2-S3.5/SOURCE.md). The files are named per variant (`-filtered`, `-matching`, `-summary`, `-allowed`, `-denied`), not one `<rpc-name>.xml` per RPC, and the denial is stored as the recorded XML reply rather than as an `errors.json` entry, so `jwicket.fixtures.FixtureSession` does not replay this directory. |

`address-spellings.json` is not a device fixture: it is the table of address spellings that the query
planner's tests and the `/api/sessions` tests share.

Layout of a fixture directory (read by `jwicket.junos.session.FixtureSession`):

- `config.xml`: the `<configuration>` returned by the inventory read
- `<rpc-name>.xml`: one reply per operational RPC
- `errors.json`: optional, maps `"<user>:<rpc>"` or `"*:<rpc>"` to `denied`, `unsupported` or `failed`
- `users.json`: optional, the user names the development server accepts
- `live.json`: optional, drives the development server's time-based sessions and log lines
  (`jwicket.fixtures.LiveModel`; synthetic, and its filter and reply emulation is inferred device
  behaviour). A fixture with neither `live.json` nor `get-flow-session-information.xml` has no session
  table, and says so.
  Optional keys besides the profiles' own: a profile's `flows_per_second` (its own random stream, so
  the other profiles' flows do not change), `validity` (sent as `sess-state`, default `Valid`),
  `ha_state` (on a cluster, `session-state` `Active` on the first node and `Backup` on the others),
  `"logged": false` (no RT_FLOW lines and no buffer events) and `close_undocumented` (close reasons
  outside the 28 documented ones); and, for the whole spec, `netconf_reads` (`UI_NETCONF_CMD` lines
  for the reading user and another NETCONF client in one file) and `rotate` (file name to a turnover
  period in seconds). The docstring of `LiveModel` says how each is emulated.
- `logs/<file>.log`: optional, the text `show log <file>` returns

## Cases for the AC-004-20 browser check

The browser check of 29 November 2026
([evidence](../../docs/evidence/2026-11-29-ac-004-20-browser-check/README.md)) could not reach these
states with the fixtures of that day. They are synthetic, like the rest of these fixtures: they show
how the browser renders a state, not how a device produces it. `tests/test_fixture_cases.py` holds
each one. That the browser renders them as the requirements say has not been checked yet; that is
the re-run. The Logs rows name `admin`: on `branch`, `auditor` cannot read the log configuration
(`errors.json` denies its `get-configuration`), so every Logs source is denied for it.

| Requirement | Fixture, user | What to do | What the data holds |
| --- | --- | --- | --- |
| UI-004-11 refused card and narrowing | `branch-edge`, `admin` | Open Sessions with no filter, then add `src:10.20.0.10` | Profile `partner-sync`: about 3.4 sessions a second from the two web servers (`10.20.0.10`, `10.20.0.11`) to the partner portal under `dmz-updates`, each lasting 150 to 330 s, so about 900 to 1,000 sessions are active and the list is refused. `src:10.20.0.10` matches about 370 to 440 sessions, a list close to the 500 J-Wicket lists. `dport:443` still matches more than 500. The profile writes no log lines (`dmz-updates` has no log statement). The portal's two addresses are the fixture's choice |
| UI-004-12 denied and failed session reads | `branch-edge`, `sessions-denied` and `sessions-failed` | Sign in as each and open Sessions | `errors.json` answers `get-flow-session-information` with `denied` for one and `failed` for the other. The failed summary makes the list `count-unknown` with reason `summary-failed`. A failed list after a good summary, and stale rows, are not produced: `errors.json` maps whole RPC names |
| UI-004-13 amber validity dot | `branch`, any user | Open Sessions and show the Validity column | Profile `web-out-pending`: a few sessions at a time (about 4.5 on average) with `sess-state` `Pending`. The value is invented: only `Valid` is recorded, and whether a listed session can carry `Pending` is unknown |
| UI-004-16 a copy the device marks Backup | `cluster-lsys`, `admin` | Open Sessions and show backup copies | Profile `web-out-ha-state`: about 16 sessions at a time whose node1 copy carries `session-state` `Backup`. That this element holds the HA role is inferred from the 24.4R2 YANG; no recorded reply carries it |
| UI-004-37 an undocumented close reason | `branch`, `admin` | Logs, `traffic-log`, search `SYNTHETIC` | Profile `web-out-undocumented`: every close has the reason `SYNTHETIC undocumented reason`, which is deliberately not one of the 28 documented reasons |
| UI-004-38 a reset after rotation | `branch`, `admin` | Logs, `interactive-commands`; wait for the next multiple of 5 minutes (UTC) | `rotate` turns the file over every 300 s: it then starts with the `newsyslog` line recorded on the lab SRX4100 (`logfile turned over due to size>1024K`) and holds only newer lines, so a cursor from before is a reset. A real file turns over on size, not on a timer |
| UI-004-40 own reads hidden, another user's shown | `branch`, `admin` | Logs, `interactive-commands` | `netconf_reads`: a `UI_NETCONF_CMD` line for the signed-in user every 5 s and one for `nms-poller`, another NETCONF client, every 30 s, in the wording and file recorded on SRX4100 25.2R1-S1.4 ([evidence](../../docs/evidence/2026-12-07-srx4100-g1-reads/README.md)). The summary read is written as recorded (`get-flow-session-information level=summary`); the other command texts and the intervals are the fixture's choice |
