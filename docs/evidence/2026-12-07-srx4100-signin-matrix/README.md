# SRX4100 sign-in matrix: three login classes through J-Wicket dev4 over TLS, 2026-12-07

**Result: owner-verified ([ADR 0017](../../adr/0017-sole-maintainer-interim.md)), not certified.** The owner ran [`tools/lab/signin_matrix.py`](../../../tools/lab/signin_matrix.py) on the lab server against J-Wicket `v0.1.0.dev4` on the lab SRX4100, following the [test plan](../../test-plans/srx4100-signin-matrix.md). Three password accounts each signed in, made the UI's six reads and signed out:
- a `read-only` account;
- an account in a custom security class;
- a `super-user` account.

After sign-out each old cookie was refused with 401. The device logged every NETCONF command under the signed-in account and its class, and J-Wicket's own account ran nothing. Every pass criterion in the plan held, and no stop condition occurred.

This counts toward [Q-AUTH-01](../../governance.md#q-auth-01-per-operator-netconf-to-loopback) and [Q-AUTH-03](../../governance.md#q-auth-03-least-privilege) only as owner-verified lab evidence. It certifies nothing, passes no gate, and leaves `DEVICE_STATUS` unchanged.

## Setup

- **Device:** the physical lab SRX4100 of the [Q-INST-06 runs](../2026-12-07-srx4100-installer-q-inst-06/README.md), Junos `25.2R1-S1.4`. Its clock runs about 33.5 minutes fast. Times in `raw/signin-matrix.jsonl` are the lab server's UTC. Device times, in the other files, are about 33.5 minutes later.
- **Release:** `v0.1.0.dev4`, as step 5 of that record reinstalled it: TLS on the management address, port 9443, backend `netconf`. J-Wicket's audit trail opens with its start line, version `0.1.0.dev4`, at 20:02:16Z device time.
- **Tool:** `tools/lab/signin_matrix.py` from branch `lab/q-auth-01-signin` at `eeadc18`, run with the lab server's Python 3. It pinned the certificate's SHA-256, the value the install printed, which was checked again before the run. It paused 3 s between reads.
- **Accounts:** three local accounts. The owner created them at 14:30 device time and checked each with a password-only SSH login from the lab server. Both show in `raw/`:
  - the creation: the first lines of `device-interactive-commands.txt`, with the hashes masked by Junos as `SECRET-DATA`;
  - the check: the first three lines of `device-messages-sshd.txt`.

  | Role | Login class |
  | --- | --- |
  | `ro` | built-in `read-only` |
  | `rw` | a custom class with `configure`, `security-control`, `view` and `view-configuration` |
  | `root` | `super-user` |

- **Who did what:** the owner ran the tool and holds the passwords, in a mode-0600 file on the lab server. Claude Code did not read, type or send any password. Afterwards Claude Code read the device read-only with the `jwicket` key account.

## Results

Lab server UTC 20:22:56 to 20:24:13. Device time 14:56:26 to 14:57:41 CST.

| Role | Sign-in | Inventory | Health | Sessions summary, list | Log sources | `messages`, last 20 lines | Sign-out | Old cookie |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `ro` | 200 | Device facts and HA `ok`. Configuration, clock and management **`denied`** | `ok` | `ok`, `ok` | **`denied`** | **`denied`** | 200 | 401 `signed-out` |
| `rw` | 200 | All `ok`, 3 policies | `ok` | `ok`, `ok` | `ok` | **`denied`** | 200 | 401 `signed-out` |
| `root` | 200 | All `ok`, 3 policies | `ok` | `ok`, `ok` | `ok` | `ok` | 200 | 401 `signed-out` |

Every answer except the old-cookie reads was HTTP 200. None was 5xx. Before sign-in and after sign-out `/api/session` said `authenticated: false`, and after sign-in `true`.

**On the device.** The sources are `raw/device-messages-sshd.txt` and `raw/device-interactive-commands.txt`.
- `sshd` accepted each account's password from `127.0.0.1`, at 14:56:26, 14:56:52 and 14:57:19.
- Each sign-in shows `UI_LOGIN_EVENT` for that account with its class: `j-read-only`, `j-CLASS_RW` or `j-super-user`. It shows client mode `netconf` and an SSH connection from `127.0.0.1` to port 830. Just before it, on the same connection, a `cli`-mode login runs `xml-mode netconf need-trailer` and logs out. That is how Junos starts NETCONF over SSH, not a second sign-in.
- Every J-Wicket read appears as `UI_NETCONF_CMD: User '<account>' used NETCONF client to run command ...`. Sign-out appears as `close-session`, then `UI_LOGOUT_EVENT`.
- For `ro`, each configuration read logged `UI_CMDLINE_DENIED` for the hierarchies J-Wicket asks for: `security`, `applications`, `logical-systems`, `tenants`, `system`, `services` and `chassis`.
- During the run, every other `interactive-commands` line in the window was a child process (`package-info`, `uspinfo`) of these three accounts' `mgd` sessions. J-Wicket's own account ran nothing.

**J-Wicket's audit trail** (`raw/jwicket-audit.jsonl`) has, for each account:
- `login`, `read_inventory`, `read_health`, two `read_sessions` and `logout`, from the lab server's address;
- `read_log` with status `denied` for `rw` and `ok` for `root`.

`ro` has no `read_log` line (finding 5).

**After the run** (`raw/device-after.txt`, 15:01 device time):
- `show system users` lists no session of the three accounts. It lists only the console `root` and one administrator's CLI session from 25 November.
- The two license alarms are present. They date from the owner's account commit at 14:31, which cleared and re-raised them as every commit does.
- The manager's outbound-SSH connection is `ESTABLISHED`.

## Findings

1. **Per-operator attribution holds on dev4 over TLS for three classes.** Q-AUTH-01's attribution criterion was met on the first SRX4100 run (24 and 25 November), with `read-only`, `operator` and `super-user` accounts. This run repeats it with `v0.1.0.dev4` over TLS and password-only accounts, and adds a custom class.
2. **Each panel a class may not read said `denied`, never empty.**
   - `ro` was denied the configuration, clock, management, log sources and `messages` panels.
   - `rw` was denied `messages`.

   Junos logged a denial for each configuration hierarchy J-Wicket asked for. That matches the 25 November observation that Junos refuses the read (`error: permission denied`) rather than omitting the subtree. This run captured no raw replies, so it does not settle [omit-or-refuse](../../architecture.md#omit-or-refuse) by itself.
3. **Reading `messages` needs a permission the `rw` class lacks.** The device ran `get-log filename=messages` for `rw`, and J-Wicket showed `denied`. The [dev3 class](../2026-11-26-srx4100-dev3/README.md), with `security system trace view` plus `interface`, was denied too. Which permission Junos requires was not determined here.
4. **`read-only` reads health and the session table.** Its summary and filtered list returned `ok`, with 0 rows for TCP port 22 at the time. A list can show the addresses and ports of traffic through the firewall. That is Junos's `view` permission, which J-Wicket follows. Q-AUTH-03 should record `read-only` as enough for the Sessions view.
5. **Two refusals leave no audit line.**
   - The log-sources read, a configuration read, writes no audit line for any class. [Spec 004, 5.6](../../specs/004-live-sessions-and-logs.md) lists no event for it.
   - `ro`'s `messages` read was answered from its cached log-sources failure. No device read happened, so no `read_log` line was written, as the spec says for a read without a device read.

   Both behaviours match the spec. Whether a refusal answered without a device read should still be audited is queued for the security reviewer.

## Not covered

- **The rest of Q-AUTH-01:** a wrong password, the daemon-account SSH-key case, idle and absolute timeouts, a second sign-in by the same account, and the session cap.
- **That no password appears in J-Wicket's files on the device.** Checking needs the passwords, which only the owner holds.
- **The rest of Q-AUTH-03:**
  - the CLI comparison as each account;
  - raw RPC replies;
  - the `operator` class, a class without `security`, regexp-limited classes and scope-bound classes.
- **Writes:** J-Wicket has none.
- **The installer fixes of [#55](https://github.com/robertsonc/jwicket/pull/55):** not exercised by this run.

## Clean-up

There was nothing on the device to restore. The env file in the owner's home directory on the lab server still holds the three passwords in plain text. The owner deletes it, or rotates the passwords, when the accounts are no longer needed.

## `raw/`

All files are redacted:
- account names become `ACCOUNT_RO`, `ACCOUNT_RW` and `ACCOUNT_ROOT`;
- the custom class name becomes `CLASS_RW`;
- the host name becomes `LAB_HOSTNAME`;
- addresses become `LAB_MGMT_IP`, `LAB_SERVER_IP`, `DESK_IP`, `DEVICE_MANAGER_SRC_IP` and `MANAGER_IP`;
- administrator names become `ADMIN_A` and its siblings.

`127.0.0.1` is kept, because it is the point.

| File | What it is |
| --- | --- |
| `signin-matrix.jsonl` | The tool's record, 36 rows: each step's HTTP status and each panel's status, by role. It holds no account names, passwords, cookies or tokens, and is copied unchanged from the lab server |
| `jwicket-audit.jsonl` | J-Wicket's whole audit file on the device at the time: the daemon's start line and the run's 20 lines |
| `device-messages-sshd.txt` | Every `messages` line naming the three accounts: the owner's three SSH checks at 14:30, then the run's three loopback sign-ins |
| `device-interactive-commands.txt` | Every `interactive-commands` line naming the three accounts, from their creation to the last sign-out. Three later lines are left out: Claude Code's own reads as `jwicket`, made to collect these files |
| `device-after.txt` | Device time, `show system users`, alarms and the manager's connection after the run |
