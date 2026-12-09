# SRX4100: G1 reads on dev6 (idle memory, TLS, recorded replies, read-only refusals), 2026-12-07

**Result: read-only; nothing was committed or changed on the device. Recorded under the
[sole-maintainer interim](../../adr/0017-sole-maintainer-interim.md): not certified, and no gate
counts it.** Claude Code ran these reads on the owner's instruction ("Proceed", to a plan that named
them). They fill gaps in five G1 tests on the lab SRX4100:

- **Q-RT-02:** idle memory is now recorded.
- **Q-TLS-01:** compression and handshake time are recorded.
- **Q-REL-01:** a recorded reply now exists for every RPC in `ALLOWED_RPCS` and every configuration
  filter, plus the refusals a `read-only` class gets.
- **Q-AUTH-03:** a `view`-only class is refused every log read and every configuration read
  J-Wicket makes.
- **Q-LOAD-03:** a first look at the log lines NETCONF reads leave, from the two captures' own
  lines.

The replies are in
[`tests/fixtures/recorded-srx4100-25.2R1-S1.4/`](../../../tests/fixtures/recorded-srx4100-25.2R1-S1.4/SOURCE.md)
and the tests replay them.

## Setup

- **Device:** the lab SRX4100 of the [dev6 upgrade](../2026-12-07-srx4100-dev6-upgrade-m3/README.md),
  Junos `25.2R1-S1.4`, standalone, security log `mode stream` to the cloud manager, no
  `security log report`. Its clock runs about 33.5 minutes fast; times below are desk UTC unless
  marked.
- **J-Wicket:** `v0.1.0.dev6` as process 16726, started by that upgrade at 02:22 desk UTC (02:55:42
  in J-Wicket's log, device clock). Bundle SHA-256 `53f46d2a7776…`, payload `de3e45d37e35…`. TLS on
  the management address, port 9443, backend `netconf`. `jwicket.ini` sets `[log] file` and
  `[log] audit_file`.
- **Accounts:**
  - `jwicket`, super-user class, key login from the desk, for the device reads, the CLI forms and
    the allowed replies.
  - `ACCOUNT_RO2`, of the predefined `read-only` class (`show cli authorization`: `view` only), key
    login from the lab server, for the refusals.
  - No password was typed or read.
- **Load:** none. The load generator was not started, and the session table held only the lab's
  own traffic.

## Results (desk UTC, 8 December)

| Step | Time | Result |
| --- | --- | --- |
| 1. Idle reading (Q-RT-02) | 03:51:09 | Process 16726, elapsed 01:28:58, **34,476 KiB resident, 57,416 KiB virtual** (`ps`); `show system processes extensive` agreed (56M size, 34M resident). J-Wicket's audit trail held only `start`, `stop`, `start` (no sign-in since an earlier start at 00:50:30Z device clock). This reading came before every other step here (`raw/rt02-idle.txt`) |
| 2. Standard error (Q-RT-02) | 03:51:18 | `fstat -p 16726` and `procstat -f 16726` print headers and no descriptors as `jwicket` (exit 0), although the process runs as `jwicket` (`raw/rt02-fds.txt`). Where its standard error goes was not found |
| 3. TLS (Q-TLS-01) | 03:51:39 to 03:52:12 | From the lab server (OpenSSL 3.0.13, curl 8.5.0) to the management address, port 9443. TLS 1.3 `TLS_AES_256_GCM_SHA384` and TLS 1.2 `ECDHE-RSA-AES256-GCM-SHA384`, X25519, RSA-PSS. **Compression: NONE** on both, and also with `-comp` offered on 1.2. TLS 1.0 and 1.1 refused (alert 70). HSTS `max-age=31536000`. **Handshake time** (`time_appconnect − time_connect`, 30 new connections each, 0.5 s apart): TLS 1.3 median 19.0 ms (min 14.8, p90 31.2, max 35.2); TLS 1.2 median 28.0 ms (min 15.3, p90 39.8, max 50.8) (`raw/tls01.sh`, `raw/tls01.txt`) |
| 4. Recorded replies, super-user | 03:54:01 | Through PyEZ 2.8.3 with J-Wicket's own requests (`raw/capture_rel01.py`, `raw/rel01-capture.log`). Both inventory filters, `get-log` of `messages` (426,893 bytes, 0.21 s), and all ten report types with `count 5` and `descending` (each about 0.47 s) answered |
| 5. CLI forms | 03:57:05 to 03:57:22 | `display xml rpc` for `show log messages` and for each report type's CLI spelling (`raw/cli-display-xml-rpc.txt`) |
| 6. Read-only class, NETCONF | 03:58:09 to 03:58:13 | One session, 20 requests: J-Wicket's three configuration reads and every RPC in `ALLOWED_RPCS` (`raw/mk_ro_requests.py`, `raw/rel01-read-only-replies.txt`) |
| 7. Read-only class, CLI | 03:58:56 | `show security log report in-detail …`, `show log messages`, `show security log` and `show cli authorization` (`raw/cli-read-only.txt`) |
| 8. NETCONF log lines (Q-LOAD-03) | 04:13:13 | `show log interactive-commands`, filtered to the two captures' seconds, and the log files' sizes (`raw/interactive-commands-netconf.txt`) |

**What the replies showed** (the fixtures' `SOURCE.md` has the detail):

- **`get-log`:** `file-content` with `encoding="text"`, `junos:seconds` and `filesize`, text starting
  with a newline, the same as on the vSRX. The file's times are the device's local time zone.
  - Both parsers read a 15-line excerpt: the daemon's `clean_file_reply` and `tail`, and the
    browser's `logparse.parse` (BSD syslog, host, daemon, PID).
  - The rotation line has one space between the time and the host name, the others two; both are
    parsed.
- **On-box reports:** every one of the ten types answered with a `security-log-report-in-detail`
  element (namespace `…/junos/25.2R0/junos-rtlogd`) holding one empty `entry`. The ten replies are
  identical apart from the message ID. This device has no report database, so it returned no
  records.
- **Configuration:** the inventory filter now returns `system time-zone` (`US/Central`), which
  `facts.time_zone` reads. The minimal filter returned only `security`, since no custom
  applications are configured.
- **Read-only class (`view`):**
  - **Refused:** the three configuration reads, `get-log`, `get-security-log-information` and all
    ten report RPCs, each with `permission denied`. The configuration reads got one `rpc-error` per
    element asked for (12 for the inventory filter), not a reply with those parts left out. At the
    CLI, `show security log report in-detail all`, `show log messages` and `show security log`
    each answered `error: permission denied: log`.
  - **Answered:** software, the session summary, both health reads, and cluster status (the same
    standalone error the super-user gets).

## Findings

1. **The report reply is structured XML; J-Wicket reads it as text.** `live._read_report` passes
   the reply to `reply_text`. That looks for `file-content` or `output`, and otherwise takes the
   element's own text. On this reply that gives no lines, which is right when there are no
   records. Whether a populated `entry` holds a text line or child elements was not seen.
   - If it holds child elements, J-Wicket would show an empty report where the device has records,
     with no error.
   - Spec 004 now records the wrapper as verified and the entry layout as unknown.
   - Settling it needs a device with `security log report` and some records: a configuration
     change, not made here.
   - Settled on 2026-12-08: a populated entry holds text lines
     ([the log report record](../2026-12-08-srx4100-log-report/README.md)).
2. **The CLI hint for a report type was wrong for six of the ten types.** When a report type
   returns nothing readable, the Logs view tells the operator to run
   `show security log report in-detail <type>`. On this release the CLI takes `session all`,
   `session close`, `session create`, `session deny`, `idp all` and `utm all` as two words; with the
   hyphen it is a syntax error. `display xml rpc` confirmed the pairing of each spelling with its
   RPC.
   - Fixed with this record: `logparse.reportCommand(type)` builds the command.
   - A test checks all ten spellings.
3. **A `view`-only operator can read neither logs nor the inventory on this release.** Spec 004 took
   `view` from the CLI page for the report RPCs and the security log buffer; both are refused. The
   log configuration read is refused too, so Spec 004's Q-AUTH-03 case, "`read-only` class on
   `get-log` … while it can read the log configuration", does not arise here: that class cannot
   read the log configuration either. Which permission bits grant these reads is still unknown.
   Finding out needs a test login class, which is a commit.
4. **Refusals reach J-Wicket in two shapes, and both are classified as denied.**
   - A reply with one `rpc-error`: PyEZ raises `PermissionError`, whose text is only the bad
     element (`get-log`). `classify` matches it by class name.
   - A reply with several `rpc-error`s, as for every configuration read: ncclient raises one
     `RPCError` over the whole reply, and PyEZ cannot find the message there. It raises a plain
     `RpcError`, whose text carries the messages, and `classify` matches the text.
   - The new `RecordedDenialThroughPyEZTests` replays the six recorded refusals through PyEZ and
     ncclient. It runs in the CI job that installs them.
5. **NETCONF reads are logged to `interactive-commands`, one line per RPC that runs (Q-LOAD-03).**
   - The super-user capture's 13 RPCs wrote 13 `UI_NETCONF_CMD` lines, plus one for
     `close-session`.
   - Each NETCONF session wrote 7 more: authentication, login and logout for the CLI session that
     starts NETCONF, its `xml-mode netconf` line, then authentication, login and logout for the
     NETCONF session.
   - In the read-only capture, the three refused configuration reads still wrote `UI_NETCONF_CMD`,
     plus one `UI_CMDLINE_DENIED` line per refused element (16).
   - The 12 refused operational RPCs wrote no `UI_NETCONF_CMD`. Each wrote
     `UI_CMDLINE_DENIED: … command '' is denied` instead, and syslog folded nine identical ones into
     "last message repeated 9 times". Line counts therefore undercount runs of identical lines.
   - None of these lines is in `messages`, although `messages` records `authorization info`, the
     facility and level governance cites for `UI_NETCONF_CMD` from the System Log Explorer. On this
     release they reach `interactive-commands` (`interactive-commands any`). Their facility is
     therefore not `authorization` at `info` or above here (**inferred**: `interactive-commands`).
   - `interactive-commands` turns over at 1024K and last did at 19:00 device time. It held 199 KB
     at 22:46.
6. **A non-root account cannot see the daemon's descriptors.** J-Wicket's process runs as
   `jwicket`, but `fstat` and `procstat -f` show none of its descriptors to `jwicket`. Most likely
   this is because the process changed credentials when Junos started it (inferred). Where a
   daemonized app's standard error goes still needs a root shell.

## Not covered

- **Q-RT-02:**
  - The idle reading is one sample at 88 minutes, not the method's ten-minute series. It meets
    "idle memory is recorded", but it is the dev6 bundle's figure, not the earlier bundle's, whose
    other Q-RT-02 results stand.
  - Where standard error goes (finding 5).
- **Q-TLS-01:**
  - Compression shows that none was negotiated; whether this client build actually offered it
    (`-comp` needs an OpenSSL built with zlib) was not checked.
  - The directory-owner refusal (a write test, not run).
  - A provisioning path: Spec 006 section 7.5 describes one, but that spec is not accepted (D18,
    D19), so choosing it is the owner's call.
- **Q-REL-01:**
  - Populated report entries (finding 1).
  - A second and third release.
  - A cluster and a multi-SPU platform.
  - `display xml rpc` for the session-list filters.
- **Q-AUTH-03:** which permissions grant the log and configuration reads (finding 3); every class
  other than `read-only` and super-user.
- **Q-LOAD-03:**
  - Lines per view per minute, and how soon the file rotates under J-Wicket's polling: no view was
    open.
  - Whether J-Wicket's long-lived per-operator session logs the same way.
