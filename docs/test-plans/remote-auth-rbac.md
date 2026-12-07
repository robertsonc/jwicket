# Remote authentication and RBAC: configuration map and test plan (draft)

**Status: draft, not run; on the roadmap, waiting for a lab RADIUS or TACACS+ server to be chosen ([governance, section 8](../governance.md#8-what-ships-next)).** This maps what has to be configured for operators who sign in to J-Wicket with remote credentials (RADIUS, TACACS+, or a directory behind one of them), and how to test it. It expands [Q-AUTH-02](../governance.md#q-auth-02-radius-and-tacacs-template-users) and touches [Q-AUTH-03](../governance.md#q-auth-03-least-privilege), [Q-AUTH-04](../governance.md#q-auth-04-junos-lockout-and-j-wickets-throttle) and Q-LOAD-03. The owner asked for it on 2026-12-07: "If an SRX uses remote auth (ldaps, TACACS, radius, etc) we need to map out how/what needs to be configured".

## 1. Why J-Wicket needs nothing of its own

J-Wicket has no users or roles ([ADR 0002](../adr/0002-junos-delegated-sign-in.md)). At sign-in it opens NETCONF over SSH to the device as the operator, with the typed password. Junos then does everything:
- it authenticates the operator (locally, or against RADIUS or TACACS+, per `authentication-order`);
- it maps them to a login class;
- it allows or denies each RPC.

So RBAC with remote auth is configured on the SRX and the AAA server. J-Wicket shows what the class allows, and shows a denied read as denied ([architecture, remote authentication](../architecture.md#remote-authentication-and-template-users)).

## 2. What the device supports (checked on the lab SRX4100, Junos 25.2R1-S1.4)

Recorded on 2026-12-07 with CLI `?` completion in `configure private`, discarded without a commit (**verified** on that device and release only):

| Item | Options |
| --- | --- |
| `set system authentication-order` | `password`, `radius`, `tacplus`. **No LDAP or LDAPS option.** |
| `set system radius-server <address>` | `secret`, `port`, `source-address`, `routing-instance`, `timeout`, `retry`, `accounting-port`, `accounting-timeout`, `accounting-retry`, `max-outstanding-requests`, `message-authenticator` / `no-message-authenticator`, `tls` (RADIUS over TLS), `dynamic-request-port`, preauthentication options |
| `set system tacplus-server <address>` | `secret`, `port`, `source-address`, `routing-instance`, `timeout` (1 to 90 s), `single-connection` |
| `set system ldap-server` | `address`, `port`, `base`, `binddn`, `bindpw`, `ldaps-cert`, `routing-instance`. Mandatory: all but `routing-instance`. |
| `set system login user remote` | `class`, `authentication` (password or keys), `uid`, `full-name`, `cli`, `authorized-principals` |

**LDAP and LDAPS.** The `[edit system ldap-server]` hierarchy exists, but `authentication-order` on this SRX cannot name it. So nothing on this device shows directory sign-in for administrators.
- A third-party copy of a Junos manual says LDAPS login arrived in 20.2R1, configured through `authentication-order`. Its platform list was not read, and this device does not offer it (**unverified** source).
- What `system ldap-server` is used for on SRX is **unknown**.
- Until that is settled, the supported path for AD or LDAP users on this platform is a RADIUS or TACACS+ server that checks the directory. Examples are Microsoft NPS, Cisco ISE, Aruba ClearPass and FreeRADIUS with its LDAP module; the AAA server talks LDAPS to the directory.
- The SRX's `[edit access profile ... ldap-options]` LDAP is for firewall and VPN users, not device administrators.

## 3. What to configure

### 3.1 On the SRX

1. **AAA servers:** `radius-server` or `tacplus-server` entries with a `secret` and a `source-address` on the management network. For RADIUS, consider `message-authenticator`, which requires the Message-Authenticator attribute in access messages (the Blast-RADIUS mitigation, **inferred** from the option's help text), and `tls`.
2. **Authentication order.** The recommended form is `set system authentication-order [ radius password ]`, or `tacplus` in place of `radius`.
   - With `password` last, local accounts still work when the servers do not answer.
   - Junos does not try local passwords after a reachable server rejects, unless `password` is in the order (**verified**, [architecture](../architecture.md#remote-authentication-and-template-users)).
   - Key-based logins such as the `jwicket` lab account are not expected to depend on this order (**inferred**; check it before the first commit).
3. **One local template user per J-Wicket role**, each with a login class and no password, so nobody can sign in as the template directly (**inferred**; test it). For the lab, mirror the earlier local accounts: `jw-ro` with class `read-only`, `jw-op` with `operator`, and `jw-su` with `super-user`. The real classes come from Q-AUTH-03's least-privilege results.
4. **The `remote` fallback user.** Users with no local account and no mapping get the `remote` template if it exists, or fail to sign in otherwise (**verified**, [architecture](../architecture.md#remote-authentication-and-template-users)). Choose one:
   - no `remote` user, so unmapped users are refused;
   - `remote` with the least class.

   This is a security decision for the device owner.
5. **Accounting (optional):** `[edit system accounting]` with RADIUS or TACACS+ destinations. Each J-Wicket poll is a NETCONF command, so command accounting may send a record per poll (**inferred**; see 4).

### 3.2 On the AAA server

| Method | Map the user to a template | Optional per-user limits |
| --- | --- | --- |
| RADIUS (Juniper vendor attributes) | `Juniper-Local-User-Name` = the template name, such as `jw-ro` (**verified**) | `Juniper-Allow-Commands`, `Juniper-Deny-Commands`, `Juniper-Allow-Configuration`, `Juniper-Deny-Configuration` (regular expressions merged with the class, **verified**); `Juniper-User-Permissions` (attribute name **unverified**) |
| TACACS+ | `local-user-name` = the template name (**verified**) | `allow-commands`, `deny-commands`, `allow-configuration`, `deny-configuration` (**verified**). The service name, expected to be `junos-exec`, is **unverified** |
| AD or LDAP through the AAA server | The AAA server's policy maps directory groups to the attribute above, for example group `FW-ReadOnly` to `jw-ro` | Same as the method in front |

Attribute numbers, and the vendor ID 2636, are to be checked against the release's RADIUS page before the lab dictionary is written.

## 4. What remote auth changes for J-Wicket

| Area | Behaviour | Status |
| --- | --- | --- |
| Name shown and audited | J-Wicket shows and audits the name the operator typed, and its commit comments use it. Junos's own commit history may record the template instead | Typed name **verified** in code; Junos side **inferred** (Q-AUTH-02) |
| Per-user session limit (2) | Keyed on the typed name, case-insensitively. Two people mapped to one template are counted separately | **Verified** in code ([`auth/sessions.py`](../../src/jwicket/auth/sessions.py)) |
| Realm-style names | `user@domain` and `DOMAIN.user` pass J-Wicket's name check (up to 64 characters, with `.`, `@` and `-`). A backslash form like `DOMAIN\user` does not | **Verified** in code; Junos's own name rules not checked |
| Multi-factor | J-Wicket signs in with a password only, with no keyboard-interactive step. So an AAA server that answers with a challenge (a typed OTP prompt) fails the sign-in. A push approval, where the server holds the request until the phone approves, can work if it finishes inside the device's RADIUS timeout times its retries and J-Wicket's sign-in wait (`rpc_timeout_s`, 30 s). Password-plus-OTP in one string may work | Challenge failure **inferred**; push and appended OTP untested |
| Sign-in time | Each sign-in waits for the AAA server, and its LDAP lookup if any. At most 2 sign-ins are checked at once, so a slow server queues the rest | **Verified** in code; timing untested |
| Failed sign-ins and directory lockout | J-Wicket passes up to 5 failed sign-ins a minute for one name to Junos, and so to the AAA server and the directory. A directory lockout policy (say 5 failures in 15 minutes) can lock the person's directory account everywhere, by mistake or on purpose (Q-AUTH-04) | **Inferred** |
| Server unreachable | Local `password` accounts work if `password` is in the order. Remote users cannot sign in, and J-Wicket shows the device's authentication error | Order behaviour **verified**; J-Wicket's wording untested |
| Command accounting | If command accounting is on, J-Wicket's polls (about one RPC every 1.5 to 5 s per view per operator) may each become an accounting record, the AAA-side form of Q-LOAD-03's log volume | **Inferred** |
| Allow and deny regexps | Server-sent regexps are merged with the class. Whether they apply to NETCONF RPCs the way they apply to CLI commands is the main open point of Q-AUTH-02 | **Unknown** |

## 5. Lab build

Nothing here is built yet. It needs the owner's go, and a device commit for every SRX change.

- **AAA servers on the lab server (.24), on the management network:**
  - FreeRADIUS, with a Juniper dictionary;
  - a TACACS+ daemon;
  - a directory for the "AD behind RADIUS" case: Samba AD or OpenLDAP, which FreeRADIUS reads over LDAPS.
- **Directory groups:** `FW-ReadOnly`, `FW-Operator`, `FW-Admin`, and one user in no group.
- **On the SRX:**
  - the server entries;
  - `authentication-order [ radius password ]` first, then `[ tacplus password ]`;
  - the three template users;
  - optionally a `remote` user.

  Every SRX change goes in with `commit confirmed`, with `password` kept in the order, and with the console port (Avocent port 1) as the way back. The serial console needs a logged-in session, which only the owner can provide.
- **J-Wicket on the device**, already answering on its port, signed into for real. This is the first run where J-Wicket is in the loop. The emulated load reads were not.
- **Secrets:** the RADIUS and TACACS+ shared secrets and the test users' passwords are lab-only and generated for the run. They are typed into the device by the owner or set from a file, never pasted into chat or put in evidence.

## 6. Test matrix

For each method (RADIUS, TACACS+, and directory-behind-RADIUS):

1. **Each role** (read-only, operator, super-user): sign in to J-Wicket, then compare every view with the same user's CLI. Check:
   - what the views show;
   - which reads are denied;
   - what `show cli authorization` reports.
2. **Unmapped user**, with and without a `remote` template: refused, or given the `remote` class.
3. **Server regexps**: deny `show security flow session.*` for one user. Does J-Wicket's Sessions read show denied?
4. **Wrong password**, five times in a minute: what J-Wicket's throttle, Junos and the directory each record, and whether the directory locks the account.
5. **Server down**: a remote user is refused with a clear message, and a local account still signs in.
6. **Server slow**, with delay added at the AAA server: sign-in time and the 2-at-once queue.
7. **MFA**: a challenge response (expected to fail clearly), push approval inside and past 30 s, and an appended OTP.
8. **Accounting on**: records per minute per operator on the Sessions, Logs and Overview views.
9. **Names**: `user@domain`, mixed case, and a name over 32 characters.
10. **Attribution**: J-Wicket's audit trail, the device's `messages` (`UI_LOGIN_EVENT`, `UI_NETCONF_CMD`) and commit history for a change made through J-Wicket.

Pass, per Q-AUTH-02:
- each user's J-Wicket reads equal their CLI reads;
- denied reads show as denied;
- the fallback behaves as documented;
- every difference from the CLI is recorded.

## 7. Open questions

1. Is LDAPS sign-in for administrators available on any SRX release or platform, and what is `[edit system ldap-server]` for on SRX?
2. Do server-sent allow and deny regexps apply to NETCONF RPCs?
3. Can a template user with no password be signed into directly?
4. Does `authentication-order` affect key-based SSH logins?
5. What does Junos's commit history record for a remote user: the typed name or the template?
6. Which classes should the real roles use? That is Q-AUTH-03.
