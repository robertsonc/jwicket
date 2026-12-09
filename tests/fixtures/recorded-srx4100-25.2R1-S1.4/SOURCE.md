# Recorded replies: SRX4100, Junos 25.2R1-S1.4

Recorded on 25 November 2026 (UTC; 24 November on the device's CST clock) from the project owner's lab SRX4100 (standalone, veriexec
enforcing, Security Director Cloud attached), the device of
[the lab record](../../../docs/evidence/2026-11-24-srx4100-lab/README.md). Captured over NETCONF
(`ssh -s <user>@<device> netconf`, base 1.0 framing) as a super-user-class account, sending exactly
the requests J-Wicket sends: the same RPC names, and for configuration the same filters and options
(`INVENTORY_FILTER`, `LOGS_FILTER` and `CONFIG_OPTIONS` imported from `jwicket.junos.session`).
Each file is the whole `<nc:rpc-reply>`.

| File | Request |
| --- | --- |
| `get-software-information.xml` | `<get-software-information/>` |
| `get-chassis-cluster-status.xml` | `<get-chassis-cluster-status/>` (an error reply: not a cluster) |
| `get-flow-session-information-summary.xml` | `<get-flow-session-information><summary/>` |
| `get-flow-session-information.xml` | `<get-flow-session-information/>` (25 sessions) |
| `get-route-engine-information.xml` | `<get-route-engine-information/>` |
| `get-performance-summary-information.xml` | `<get-performance-summary-information/>` |
| `get-configuration-inventory.xml` | `<get-configuration database="committed" inherit="inherit" groups="groups">` + `INVENTORY_FILTER` |
| `get-configuration-logs.xml` | the same options + `LOGS_FILTER` |
| `get-security-log-information.xml` | `<get-security-log-information/>` (logs disabled in this mode) |

Redaction: none. The owner stated the lab data is not secret. The inventory filter used here is the
narrowed one, which no longer fetches the outbound-SSH client's `secret` or `device-id`, so neither
is in the file. Addresses, host names and policy names are the lab's own.

What these replies showed (they are the first recorded replies, Q-REL-01 partial: one platform, one
release):

- Text values are padded with newlines (`<active-sessions>\n63\n</active-sessions>`); the parsers
  strip them.
- `active-sessions` counts invalidated sessions too: here 43 active = 21 valid + 22 invalidated,
  and the list, read a moment later, held 25. An earlier capture had 63 active = 37 valid + 26
  invalidated with 37 listed. Whether the list leaves invalidated sessions out is therefore likely
  but not established: the table changes between the two reads.
- The outbound-SSH client's `services` is a leaf-list text value (`<services>netconf</services>`),
  not the child elements the synthetic fixture had.
- A standalone device answers `get-chassis-cluster-status` with an `xnm:error` from `jsrpd`:
  "error: Chassis cluster is not enabled".

`tests/test_recorded.py` and `tests/test_health.py` parse these files.

## Added 8 December 2026 (UTC; 7 December on the device's CST clock)

Same device and release, now running J-Wicket 0.1.0.dev6; [the read record](../../../docs/evidence/2026-12-07-srx4100-g1-reads/README.md)
has the run. The allowed replies were read through PyEZ 2.8.3 as the super-user-class account the
daemon uses, sending J-Wicket's requests from `jwicket.junos.session` (`INVENTORY_FILTER`,
`INVENTORY_FILTER_MINIMAL`, `CONFIG_OPTIONS`) and `live.py`'s report and log parameters; each file is
the raw `<nc:rpc-reply>` PyEZ received. The `-denied` replies were read over NETCONF
(`ssh -s netconf`, base 1.0 framing) as an account of the predefined `read-only` class, whose only
permission is `view`; their message IDs are the capture's own labels.

| File | Request | Account |
| --- | --- | --- |
| `get-configuration-inventory-with-time-zone.xml` | `CONFIG_OPTIONS` + `INVENTORY_FILTER`, which has asked for `system time-zone` since 25 November | super-user class |
| `get-configuration-inventory-minimal.xml` | `CONFIG_OPTIONS` + `INVENTORY_FILTER_MINIMAL` | super-user class |
| `get-log-messages.xml` | `<get-log><filename>messages</filename></get-log>` (an excerpt, below) | super-user class |
| `get-sec-log-report-detail-all.xml` | `<get-sec-log-report-detail-all><count>5</count><descending/>` | super-user class |
| `get-configuration-inventory-denied.xml` | `CONFIG_OPTIONS` + `INVENTORY_FILTER` | `read-only` class |
| `get-configuration-inventory-minimal-denied.xml` | `CONFIG_OPTIONS` + `INVENTORY_FILTER_MINIMAL` | `read-only` class |
| `get-configuration-logs-denied.xml` | `CONFIG_OPTIONS` + `LOGS_FILTER` | `read-only` class |
| `get-log-denied.xml` | `<get-log><filename>messages</filename></get-log>` | `read-only` class |
| `get-security-log-information-denied.xml` | `<get-security-log-information/>` | `read-only` class |
| `get-sec-log-report-detail-all-denied.xml` | `<get-sec-log-report-detail-all><count>5</count><descending/>` | `read-only` class |

Not kept as files: the other nine report types answered the super-user exactly as `all` did (the ten
replies are identical once the message ID is removed), and refused the `read-only` class exactly as
`all` did, each naming its own RPC as the bad element. The `read-only` class's other reads (software,
cluster status, session summary, route engine, SPU summary) were answered as the super-user's are.

Redaction: the host name, the desk address and the SSH key fingerprint (on two lines) in the log excerpt are
replaced (`LAB_HOSTNAME`, `DESK_IP`, `SHA256:<redacted>`). The `get-log` reply is cut to 15 of its
3,989 lines: the first 11, then the first line of each of `mgd`, `craftd`, `cscript` and `aamwd`,
kept in file order with their bytes and entities unchanged. The `file-content` attributes are the
device's, so `filesize` (426802) is the whole file's. The other files needed no redaction.

What these replies showed:

- `get-log` answers in `file-content` with `encoding="text"`, `junos:seconds` and `filesize`, and the
  text starts with a newline, as on the vSRX. The file is in the device's local time zone. The
  rotation line has one space between the time and the host name; the others have two.
- The on-box report reply is a `security-log-report-in-detail` element in the
  `http://xml.juniper.net/junos/25.2R0/junos-rtlogd` namespace. With no records it holds one empty
  `entry`. This device keeps no report database (stream mode, no `security log report`), so how a
  populated `entry` is laid out, and whether `live._read_report`'s text reading shows it, is still
  unknown.
- `display xml rpc` pairs `show security log report in-detail <type>` with
  `get-sec-log-report-detail-<type>`, but the CLI spells `session-all`, `session-close`,
  `session-create`, `session-deny`, `idp-all` and `utm-all` as two words (`session all`); with the
  hyphen it is a syntax error.
- A `view`-only class is refused every log read (`get-log`, the security log buffer, all ten report
  types) with `permission denied`, over NETCONF and at the CLI (`error: permission denied: log`),
  although the CLI page for `in-detail` names `view`. Which permission grants them is not known.
- The configuration reads are refused to that class with one `rpc-error` per element J-Wicket asked
  for (12 for the inventory filter), not answered with those parts left out. Through PyEZ a single
  refusal becomes `PermissionError` and several become `RpcError`; `classify()` reads both as denied
  (`RecordedDenialThroughPyEZTests`).

## Added 8 December 2026, with records present

Same device and release. With the owner's go, `set security log report` was committed on the device
(2026-12-08 16:48 UTC) and the report read back at the CLI with `| display xml`, each with `count 3`,
so these files are CLI XML (an `<rpc-reply>` with a trailing `<cli>` element and indentation), not
NETCONF replies as PyEZ receives them; `display xml rpc` pairs each command with
`get-sec-log-report-detail-<type>` and `<count>`.

| File | Command |
| --- | --- |
| `get-sec-log-report-detail-all-populated.xml` | `show security log report in-detail all count 3 \| display xml` |
| `get-sec-log-report-detail-session-all-populated.xml` | `show security log report in-detail session all count 3 \| display xml` |
| `get-sec-log-report-detail-session-close-populated.xml` | `show security log report in-detail session close count 3 \| display xml` |
| `get-sec-log-report-detail-session-deny-empty.xml` | `show security log report in-detail session deny count 3 \| display xml` (no deny records) |

Redaction: the host name (`LAB_HOSTNAME`) and the NAT source address (`DEVICE_MANAGER_SRC_IP`) are
replaced. The `all` and `session all` files are byte-identical.

What these replies showed:

- A populated reply holds **one** `entry` (same namespace, inside `security-log-report-in-detail`)
  whose text is every record, one RFC 5424 structured-syslog line per record
  (`<14>1 <time> <host> RT_FLOW - RT_FLOW_SESSION_CREATE [key="value" ...]`, no SD-ID), separated by
  newlines and indented with whitespace. The entry has no child elements.
- The records carry `session-id`, not `session-id-32`, and `protocol-id` as a name (`ICMP`).
- With no matching records the reply holds one empty `entry`, as before the database existed.
- J-Wicket's earlier reading (`reply_text` on the report element) took only that element's own
  whitespace and showed such a reply as empty; `logs.report_lines` reads the entry's text
  (`tests/test_recorded.py`, `tests/js/logparse.test.mjs`).

## Added 9 December 2026, replies J-Wicket does not send

Same device and release, still running J-Wicket 0.1.0.dev6;
[the read record](../../../docs/evidence/2026-12-09-srx4100-reads/README.md) has the run. Read at
the CLI with `| display xml` as `jwicket`, the super-user-class account the daemon uses, so these
files are CLI XML (an `<rpc-reply>` with a trailing `<cli>` element and indentation), not NETCONF
replies. `| display xml rpc` pairs each command with the RPC named below, sent with no arguments.
Neither RPC is in `ALLOWED_RPCS`: these files are evidence, and J-Wicket does not send them.

| File | Command | RPC |
| --- | --- | --- |
| `get-chassis-high-availability-information-not-configured.xml` | `show chassis high-availability information \| display xml` | `<get-chassis-high-availability-information/>` |
| `get-authorization-information-super-user.xml` | `show cli authorization \| display xml` | `<get-authorization-information/>` |

Redaction: none was needed. The lab redaction list found nothing in either reply; the only account
name is `jwicket`.

What these replies showed:

- On this standalone device the HA read answers with an `xnm:error` from `jsrpd`, as the cluster
  read does, with the message "error: chassis high-availability mode not configured". J-Wicket's
  error patterns read that message as `failed`, not `unsupported`, and `facts.cluster`, given the
  error as a reply body, does not take it for "cluster not enabled". Whether NETCONF returns it in
  the reply body or as an `rpc-error` was not recorded. Whether a `read-only`-class account gets the same reply or a
  permission error was not recorded.
- The authorization read names the caller (`user`, `user-class`), lists each permission bit of the
  class as one `user-permission-entry` (44 for `super-user`, which is listed as its bits plus
  `all-control`, not as `all`), and reports the four allow and deny expressions (`none` here). It
  names no logical or tenant system.

`tests/test_recorded_ha_signals.py` reads these files.
