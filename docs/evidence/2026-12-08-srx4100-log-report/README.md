# SRX4100: on-box security log report and populated report replies, 2026-12-08

**Result: one configuration change, `set security log report`, committed with `commit confirmed 5`
and then confirmed. Recorded under the
[sole-maintainer interim](../../adr/0017-sole-maintainer-interim.md): not certified, and no gate
counts it.** Claude Code made the change on the owner's go ("Yes and yes", to a request that named
this commit). It settles finding 1 of the [G1 reads](../2026-12-07-srx4100-g1-reads/README.md):
what a populated report `entry` holds.

The replies are in
[`tests/fixtures/recorded-srx4100-25.2R1-S1.4/`](../../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md)
(the 2026-12-08 section), and `test_recorded.RecordedReplyTests.test_populated_report` replays them.
The parser change that reads them is in
[jwicket#84](https://github.com/robertsonc/jwicket/pull/84).

## Setup

- **Device:** the lab SRX4100 of the [G1 reads](../2026-12-07-srx4100-g1-reads/README.md), Junos
  `25.2R1-S1.4`, standalone. Before the change, security log had `mode stream` and
  `utc-timestamp`, streaming to the cloud manager, and no `report`. Its clock runs about 33.5
  minutes fast; times below are desk UTC unless marked.
- **J-Wicket:** `v0.1.0.dev6` as process 16726, the same process as in the G1 reads. It was not
  restarted.
- **Account:** `jwicket`, super-user class, key login from the desk. No password was typed or read.
- **Load:** none. The load generator was not started; the records are the lab's own traffic.

## Results (desk UTC, 8 December)

| Step | Time | Result |
| --- | --- | --- |
| 1. Change | 16:48:01 (11:21:32 CST device) | `configure private`, `set security log report`. `show \| compare` showed only `+ report;` under `[edit security log]`. `commit confirmed 5` with the comment "jwicket: on-box security log report for report-entry parsing (finding 1)": `commit complete` (`raw/commit-commands.txt`, `raw/commit-output.txt`) |
| 2. Confirm | 16:49:02 (11:22:33 CST device) | `commit comment "jwicket: confirm on-box security log report"`. The commit history shows both (`raw/after.txt`) |
| 3. Report reads | after the confirm | `show security log report in-detail <type> count 3 \| display xml` for `all`, `session all`, `session close` and `session deny` (`raw/xml-*.xml`). The first three held records at once |
| 4. Afterwards | 17:47:49 | The commit history, the alarms, the log configuration (`mode stream` and `report`) and J-Wicket's process, still 16726 (`raw/after.txt`) |

**What the replies showed:**

- **Layout:** each reply is one `security-log-report-in-detail` element (namespace
  `…/junos/25.2R0/junos-rtlogd`) holding **one `entry`**. The entry's text is the records, **one
  RFC 5424 line per record, separated by newlines**: `<14>1`, time, host, `RT_FLOW`, `-`, the
  message ID, then one structured-data element of `key="value"` pairs with no SD-ID.
- **Fields:** `RT_FLOW_SESSION_CREATE` and `RT_FLOW_SESSION_CLOSE` carry `session-id`, not
  `session-id-32`. A close also carries `reason`, `elapsed-time`, and the byte and packet counts
  each way.
- **Empty:** `session deny` returned one empty `entry`, the same shape as every reply in the G1
  reads, since no policy that logs denies had matched.
- **Order:** the three records of each reply had the same second, so these replies do not show
  whether the newest record comes first.

## Findings

1. **A populated entry holds text lines, not child elements.** Before jwicket#84, `reply_text`
   gave no lines for these replies. J-Wicket showed an empty report where the device had records,
   with no error. `logs.report_lines` now splits the text into one line per record. It still
   reads child elements, one `key="value"` line each, in case another release sends them. The
   browser's `logparse` reads the header-less `key="` lines as format `fields`.
2. **The records' times are the device's local time, with no offset.** The close records read
   `2026-12-08T11:21:32`, the commit's second in CST, although the security log has
   `utc-timestamp`. That setting governs the stream; the report does not follow it here
   (**inferred** from one change's records). The browser reads a time with no offset as UTC and
   marks it `zoned: false`, as `logparse.js` says it does, so these records' times are six hours
   off when shown as UTC. Whether to read them in the device's zone (`facts.time_zone` has
   `US/Central`) is not decided.
3. **These captures are CLI XML, not NETCONF replies.** Each ends with a `<cli>` element and is
   indented. The parser ignores both. A NETCONF capture of a populated report is still to come.
4. **Two Minor license alarms came with the commit.** `Juniper AV(331)` and `IDP-SIG(29)` "about
   to expire", stamped 11:23:11 device time. The same alarms came with earlier security commits on
   this device. They were left alone.

## Not covered

- **Other report types:** only `all`, `session all` and `session close` were seen populated. The
  other seven types' populated layout (`session create`, `session deny`, `screen`, `idp all`,
  `utm all`, `ipsec-vpn` and `threat`) is still inferred from these.
- **Other releases and platforms (Q-REL-01).**
- **Record order (Q-LOG-01):** see "Order" above.
- **NETCONF:** no populated report was read through J-Wicket's own sign-in.

## Left in place

`security log report` stays configured, so later runs can read populated reports. Removing it
is one `delete security log report` and a commit, which needs the owner's go.
