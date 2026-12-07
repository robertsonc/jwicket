# SRX4100 sign-in matrix: three login classes through J-Wicket dev4 (Q-AUTH-01, Q-AUTH-03)

**Status: run on 2026-12-07, every pass criterion held; owner-verified
([ADR 0017](../adr/0017-sole-maintainer-interim.md)), not certified.** Record:
[sign-in matrix evidence](../evidence/2026-12-07-srx4100-signin-matrix/README.md). The owner runs the
tool: Claude Code does not read, type or send passwords.

## What and why

- **Device:** the lab SRX4100, Junos `25.2R1-S1.4`, J-Wicket `v0.1.0.dev4` on the management address
  with TLS, as reinstalled on 2026-12-07 ([record](../evidence/2026-12-07-srx4100-installer-q-inst-06/README.md)).
  The certificate's SHA-256 fingerprint is the one that install printed. It was checked again before
  this run.
- **Accounts:** three local lab accounts that the owner created and confirmed on 2026-12-07. All three
  are password-only; each password is unique and was made with `openssl rand`.

  | Role | Login class |
  | --- | --- |
  | `ro` | built-in `read-only` |
  | `rw` | a custom class with `configure`, `security-control`, `view` and `view-configuration` |
  | `root` | `super-user` |

  The passwords are in a mode-0600 file in the owner's home directory on the lab server. Only the
  owner's run of the tool reads it.
- **Purpose:**
  - [Q-AUTH-01](../governance.md#q-auth-01-per-operator-netconf-to-loopback) on dev4 over TLS:
    each account signs in, reads and signs out; its old cookie is refused afterwards; and the device
    attributes the reads to that account.
  - [Q-AUTH-03](../governance.md#q-auth-03-least-privilege) for these three classes: what each of
    J-Wicket's reads returns for each.
- **Device change: none.** J-Wicket is read-only. Each sign-in opens a NETCONF session as that account
  to the device's own loopback, and sign-out closes it.

## Method

1. **The owner runs the tool.** The owner runs [`tools/lab/signin_matrix.py`](../../tools/lab/signin_matrix.py)
   on the lab server with the env file. Per account, in a fresh cookie jar, it does:
   - sign-in;
   - the UI's six reads: the inventory, health, the sessions summary, a sessions list filtered to
     TCP port 22 with at most 20 rows, the log sources, and the last 20 lines of `messages`;
   - sign-out;
   - one read with the old cookie.

   It pins the certificate and pauses 3 s between reads. It records each HTTP status and each panel's
   status, never data, account names, passwords, cookies or tokens.
2. **Claude Code reads the device afterwards.** It uses the `jwicket` key account, read-only:
   - J-Wicket's audit trail for the run's window;
   - the device's `messages` lines for the run: `sshd` accepting each account's password from
     `127.0.0.1`, and the NETCONF commands logged per user;
   - `show system users`, to confirm no session from the run is left;
   - alarms, and the manager's outbound-SSH connection.

## Pass

- Every account signs in and signs out.
- Each old cookie is refused with 401.
- The device names each account, not J-Wicket's daemon account, for its own NETCONF session.
- A panel a class may not read says denied, never empty.
- The record holds no password, cookie or token.

## Stop

Stop the run and ask the owner if any of these happens:
- a sign-in fails;
- any 5xx answer;
- an alarm beyond the two license alarms;
- the manager's connection drops.

## Not covered

- Wrong password, the SSH-key case, idle and absolute timeouts, a second sign-in by the same account,
  and the session cap (the rest of Q-AUTH-01).
- The CLI comparison as each account, raw RPC replies, and Q-AUTH-03's other classes.

## Clean-up

Nothing to restore on the device. The env file holds a super-user password in plain text: the owner
deletes it, or rotates those passwords, when the accounts are no longer needed.

## Evidence

The record goes to `docs/evidence/2026-12-07-srx4100-signin-matrix/`. It is redacted as before:
addresses, host name, serial and admin names. Account names become their roles.
