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

## Acceptance criteria these replies exercise

`tests/test_recorded_srx4100_paths.py` (added 9 December 2026) runs these files through the paths the
daemon runs, not only the parsers: `build_inventory`, `api.read_snapshot`, and `/api/inventory`,
`/api/export`, `/api/sessions`, `/api/logs/sources` and `/api/logs` on a real server, with the daemon's
`PyEzUserSession` over a stand-in for PyEZ's `Device` that answers each request with the reply recorded
for it. Its docstring lists where the replay goes beyond what was recorded (replies from two dates, with a
commit in between, in one session, and filters that have changed since the recording, for the allowed
and the refused inventory reads).

The platform is **not qualified** (Q-REL-01): one platform, one release, standalone, one SPU. The tables
below say which parts of each criterion run on recorded data; they mark no criterion met, and AC-001-22
and AC-004-21 stay **Not met**.

Spec 001 (AC-001-22 asks for AC-001-01 to -19):

| AC | Exercised on these replies | No recording |
| --- | --- | --- |
| AC-001-01 | Two zone-pair rules in configuration order, then the global rule; unique ids; the zone-pair summary | A context with more than one rule |
| AC-001-02 | No default policy; `policy-rematch` and a pre-ID default policy present | A default policy (present, from a group, deactivated); any deactivated form |
| AC-001-03 | `permit` and `deny`, both log flags, `count` | `reject`, an unknown action, a scheduler, application services |
| AC-001-04 | Nothing deactivated, and nothing reads as deactivated | Every deactivated statement and reason |
| AC-001-05 | None | Groups and inheritance (the recorded configuration uses none) |
| AC-001-06 | No unmodelled setting reported where there is none; the pre-ID presence warning | Unmodelled settings and configuration comments |
| AC-001-07, -08 | `any` addresses and applications, and the dynamic application `any` | Address books, address sets, custom applications and sets |
| AC-001-09 | The root scope; an unknown scope answers 404 with the scope list | Logical and tenant systems |
| AC-001-10 | The snapshot's `meta`, read-as and source stamp | None |
| AC-001-11 | A `read-only` class's refusals: the configuration panel denied with no rows, the device's text in the diagnostic log only | A reply without `<configuration>`; a hidden `security` section; cluster errors other than the standalone reply |
| AC-001-12 | The full filter accepted (super-user class); refused, then the minimal retry refused and the panel still denied (`read-only` class) | The full filter rejected as unsupported; a minimal retry that succeeds |
| AC-001-13 | No secret or device id in the snapshot, the inventory response or the CSV export (the narrowed filter fetches neither) | A reply that holds a secret |
| AC-001-14 | Device identity from a single-node reply; the standalone cluster reply; no MNHA peer visible, so the HA mode stays unknown | A cluster in either layout; MNHA configured or deactivated |
| AC-001-15 | One active outbound-SSH client, without its secret | A deactivated client |
| AC-001-16 | The CSV export of the recorded rules, and its file name from the recorded host name | Formula neutralising (no recorded value starts with a formula character) |
| AC-001-17 to -19 | Not questions about a reply (read throttle, lost session, allowlist); every operational RPC replayed here goes through `PyEzUserSession.rpc` and its allowlist check, and the configuration reads use the fixed filters instead | Not applicable |

Spec 004 (AC-004-21 asks for AC-004-01 to -14, including a cluster and a multi-SPU platform):

| AC | Exercised on these replies | No recording |
| --- | --- | --- |
| AC-004-01 | None | A filtered session read (the vSRX recording has one) |
| AC-004-02 | 43 active sessions, under the listing limit: the summary, then the list | Every refusal: over the limit, no count, a denied or unsupported summary |
| AC-004-03 | None | A filtered read with the table-wide gauge |
| AC-004-04 | 25 rows with both wings, the policy name and index split, source NAT on some rows, unique ids, no location on one SPU | A cluster, several SPUs, truncation |
| AC-004-05 | Sign-in required, the root scope only, and the 1.5 s floor with `Retry-After` | The busy 429 |
| AC-004-06 | The log configuration refused to the `read-only` class: the sources and every log source denied, with no lines and no log read sent | A denied session summary or list (that class was answered the summary; its session list was not requested); `get-log`, buffer or report denied after the sources succeed for the same class |
| AC-004-07 | Three configured files, the structured-data flag, stream mode with its host | Path-like names, deactivated files, `messages` assumed, RADIUS and local stream files, deactivated mode, `security log disable` |
| AC-004-08 | None | The documented default mode (this device sets the mode) |
| AC-004-09 | No report source without `security log report`; no buffer source in stream mode | A configuration with `security log report` (the populated report replies were read after it was set, but the log configuration was not recorded again) |
| AC-004-10 | The `messages` excerpt: the last N lines on the first read, nothing new on the same reply, a bad cursor refused | Rotation and a sliding window (two different replies of one file) |
| AC-004-11 | A bad cursor refused before any read | Not otherwise a reply question |
| AC-004-12 | A `contains` filter with its drop count on the excerpt | None |
| AC-004-13 | A first `all` report read sends `descending`; the wrapper with no records reads as no lines; the populated text layout (`test_logs_report.py`) | A populated reply to J-Wicket's own request (those replies were read at the CLI with other options) |
| AC-004-14 | The buffer answered with security logs disabled | A buffer with events |
