# Spec 008: TLS and certificate provisioning

| Field | Value |
| --- | --- |
| Status | **Proposed.** Written on 2026-12-09 for the owner to accept, amend or reject ([governance, 2.2](../governance.md#22-spec-reviews)). Nothing in it is accepted, and no gate counts it. It describes the TLS code as it is, checked against the code, and proposes changes; none of the proposed changes is built. Nothing qualified. |
| Parity priority | `P0`. This spec covers one [parity ledger](../parity/jweb-24.4.csv) row, `GS-ACCESS-HTTPS` (`P0`: reach the UI over HTTPS and accept the self-signed certificate on first login), which this change moves to `specified` ([CONTRIBUTING](../../CONTRIBUTING.md), step 4; open question 15). It does not cover `DA-CERT-VIEW` (`P1`), which would show J-Wicket's certificate only if it came from the Junos PKI store, source (c). TLS is part of roadmap phase 1 ([governance, section 7](../governance.md#7-roadmap)) |
| Gate | G1. [Q-TLS-01](../governance.md#q-tls-01-on-box-tls) is a G1 test, and its last pass criterion, "one provisioning path is documented, and a spec chooses it", is this spec's to meet |
| Decides scope | Project owner. It is about transport, so the security reviewer reviews it ([governance, 2.2](../governance.md#22-spec-reviews)). While D1 is deferred, the owner's dated self-review stands in, and the spec joins the review queue ([2.6](../governance.md#26-interim-sole-maintainer)) when the owner self-reviews it. This change adds no row to that queue |
| Code | Daemon: [`web/server.py`](../../src/jwicket/web/server.py) (`make_tls_context`), [`settings.py`](../../src/jwicket/settings.py) (file trust), [`app.py`](../../src/jwicket/app.py) (`serve`), [`web/http.py`](../../src/jwicket/web/http.py) (HSTS, cookie names). Installers: [`transport.py`](../../tools/jwicket_install/transport.py) (`make_tls_pair`, `pinned_context`, `https_get`), [`plan.py`](../../tools/jwicket_install/plan.py) (the TLS constants, `shell_tls_lines`, `tls_renewal`, `certificate_expiry`), [`op_template.py`](../../tools/jwicket_install/op_template.py) (`_tls_pair`), [`reach.py`](../../tools/jwicket_install/reach.py). This spec changes no code |
| Tests | [`test_spec_008_tls.py`](../../tests/test_spec_008_tls.py) checks the facts this spec states about the code, the links to it and the ledger row it covers. The other tests are named in section 12 |
| Decisions it rests on | [ADR 0003](../adr/0003-tls-off-loopback.md) (Proposed, governance D11; its SSH-tunnel bullet superseded by D27); [ADR 0011](../adr/0011-owner-decisions-lab-gated-install.md) decision 4 (TLS by default, accepted 2026-11-25); [ADR 0012](../adr/0012-installer-design.md) decision 11; [ADR 0017](../adr/0017-sole-maintainer-interim.md) (the interim). Whether the protocol policy needs an ADR of its own is open question 13 |

## 1. Status

The point: on a device, an operator reaches J-Wicket only over TLS on the management address
(governance D27). This spec says where the certificate and key come from for each install method,
what they must look like, which TLS the daemon offers, how the browser and the installers' checks
trust it, and how it is renewed. It proposes one documented path for each method.

The eight decisions, each with its proposed answer. Every answer is **proposed**; none is accepted.

| # | Decision | Proposed answer | Section |
| --- | --- | --- | --- |
| 1 | Certificate sources | **Proposed:** (a) the installer's in-memory self-signed pair is the documented path for M1 to M3; (b) the operator's pair made with the device shell's `openssl` is the documented path for M4, M4U and M6, which answers Spec 006 open question 31; (c) a Junos PKI local certificate and (d) a CA-issued pair are not offered until their open questions are settled | 6.1 |
| 2 | Key rules | **Proposed:** RSA-2048 is the only documented algorithm; the key is a regular file owned by the daemon's account, mode 0600, not encrypted; an encrypted key refuses the start with a fixed message and never a prompt (not built); for (b) the key never leaves the device | 6.2 |
| 3 | Certificate profile | **Proposed:** the common name and one IP subjectAltName are the listen address; no DNS name; `CA:FALSE` (critical) and serverAuth; SHA-256; 90 days, at most 397; the shell unit states the two extensions once a device run shows the box's `openssl` accepts them (not built) | 6.3 |
| 4 | Protocol policy | **Proposed:** fixed in code, with no settings key. TLS 1.2 minimum, TLS 1.3 where the OpenSSL offers it, compression off (built). TLS 1.2 suites `ECDHE+AESGCM:ECDHE+CHACHA20:!aNULL:!eNULL` and renegotiation off, in a later code change (not built). TLS 1.3 suites stay the OpenSSL defaults: Python's `ssl` cannot set them | 6.4 |
| 5 | Client trust | **Proposed:** the certificate's SHA-256 fingerprint, compared by the operator in the browser and pinned by check C8 and the lab tools; no CA store. HSTS stays on but is not counted as a control while J-Wicket is reached by an IP address | 6.5 |
| 6 | Lifecycle | **Proposed:** warn 14 days before notAfter; the installer renews (a), the operator renews (b) and (d); a restart picks up a new pair, and no hot reload is added; the daemon reads its certificate's notAfter at start and warns, at start and on every read, while it is past or within 14 days, and it serves an expired certificate with that warning instead of refusing to start (not built); records keep the fingerprint, notAfter and file SHA-256, never the key | 6.6 |
| 7 | Acceptance tests | **Proposed:** AC-008-01 to AC-008-19, mapped to each Q-TLS-01 pass criterion in 12.1 | 12 |
| 8 | Open questions | **Proposed:** the questions in section 15, among them Spec 006 open question 31, ADR 0003 as amended by D27 (governance D11), and which platform deliverable 3's Q-TLS-01 run needs | 15 |

| Part | State | Evidence |
| --- | --- | --- |
| Daemon listener: TLS 1.2 minimum, compression off, handshake in the worker thread | Implemented | AC-008-01 to AC-008-03 (unit). On SRX4100 25.2R1-S1.4: TLS 1.2 and 1.3 served, 1.0 and 1.1 refused, no compression negotiated, handshake times recorded ([lab record][srx4100]; [G1 reads][g1-reads]); not certified |
| Daemon file trust for the key and certificate | Implemented | AC-008-07 to AC-008-09 (unit). On SRX4100 a key at mode 0644 refused the start ([lab record][srx4100]); the directory-owner refusal was not run on a device |
| Source (a), the installer's in-memory pair (M1 to M3) | Implemented | AC-008-11 (unit). **Owner-verified** on SRX4100, not certified: C8 returned 200 over HTTPS with the pinned certificate after M1 installs of dev4 on 2026-12-06 ([record][dev4]) and the M3 install of dev5 on 2026-12-07 ([QA sweep][qa-sweep]); the dev6 upgrade kept the pair, and its fingerprint did not change ([dev6 upgrade][dev6]). M2 has not run on a device. A renewal (a new pair on a rerun) has not run on a device |
| Source (b), the operator's shell pair (M4, M4U, M6) | Documented; the op script's check built | The shell unit is deploy-lab's, **verified on SRX4100** on 2026-11-24 by hand ([lab record][srx4100]). The op script's check of the pair is built against fake sessions and has never run on a device (AC-008-14) |
| Sources (c) and (d) | Not built | (c) **unknown** on every device. (d): the daemon loads a chain file (AC-008-15, unit); no installer accepts one |
| Proposed changes: TLS 1.2 suites, renegotiation, encrypted-key refusal, expiry warning, the shell unit's extensions | Not built | AC-008-04, AC-008-05, AC-008-10, AC-008-13, AC-008-18: not met |

A unit test here runs on the workstation's Python and OpenSSL, not the device's. It shows what the
code does with that stack; what the on-box `ssl` module does is shown only by a device run.

## 2. Problem

The operator's questions:

- "The browser says the certificate is not trusted. Is this the J-Wicket I installed?"
- "I only have the Junos CLI. Where does my certificate come from?"
- "What happens when the certificate expires, and who renews it?"
- "Can I use a certificate from our own CA?"

The security reviewer's: "Which TLS does the daemon offer, and what refuses a weak or exposed key?"

What is missing or wrong today:

1. **No spec chooses a provisioning path.** Q-TLS-01's last pass criterion is open, and ADR 0003
   leaves certificate provisioning "open: Q-TLS-01 and the Phase 1 spec decide it". Spec 006 decided
   the workstation methods' certificate (section 7.5, open question 30), not the on-box methods'
   (open question 31).
2. **The on-box methods cannot make a key.** The standard library makes no RSA key ([Spec 006,
   6.5](006-installation.md#65-m4-on-box-op-script-installer-run-locally)), and whether an op script may
   run `openssl` under veriexec is **unknown** (Q-INST-05). So M4 and M4U check a pair the operator
   made in the shell, which is outside Juniper support.
3. **The shell-made certificate's extensions depend on the `openssl` build.** The unit sets only the
   subject and an IP subjectAltName. Run on the workstation used for this spec (2026-12-09), OpenSSL
   3.6.0 added `basicConstraints = critical, CA:TRUE` and no extended key usage; LibreSSL 3.3.6 added
   neither. What the box's `openssl` adds is **unknown**: its version and configuration were not
   recorded.
4. **The TLS 1.2 suite list is a default.** The code sets no cipher list (verified in code). The box
   negotiated `ECDHE-RSA-AES256-GCM-SHA384` with a default client ([lab record][srx4100]); which other
   TLS 1.2 suites it accepts was not recorded (**unknown**).
5. **An encrypted key has no defined behaviour.** `make_tls_context` passes no password, so for an
   encrypted key OpenSSL's built-in pass-phrase prompt is used ([Python 3.7 `ssl`][py37-ssl],
   `load_cert_chain`). Under JET, with no terminal, the load is expected to fail with an OpenSSL error
   (**inferred**); started from a shell, the daemon would wait at the prompt (**inferred**).
6. **Nothing in the daemon reads the certificate's dates** (verified in code). Only the workstation
   installer warns about expiry, and only for the pair it made.

J-Web 24.4 is not a baseline here: J-Wicket does not use `system services web-management`
([architecture, section 14](../architecture.md#14-threat-model)), and its certificate is J-Wicket's
own. The ledger row this spec covers, `GS-ACCESS-HTTPS`, said in its note that J-Wicket is reached
through an SSH tunnel (withdrawn by D27) and that no numbered spec covers on-box TLS. This change
moves the row to `specified` with spec `008` and corrects the note (open question 15).

## 3. Users and jobs

| User | Job | What this spec gives them |
| --- | --- | --- |
| Operator installing from a workstation (M1, M2, M3) | "Which certificate do I accept?" | The installer prints the fingerprint and records it; `jwicket-install open` prints it again (6.5) |
| Operator with only the Junos CLI (M4, M4U, M6) | "How do I make the pair, and how does the installer know it?" | One shell unit, run once as the daemon's account; the op script checks the pair and prints its fingerprint before the lab gate (6.1) |
| Security reviewer | "What TLS is offered, and what refuses a bad key file?" | A fixed protocol policy (6.4) and the key rules (6.2), each with its test |
| Auditor or read-only operator | "Am I talking to this device's J-Wicket?" | The same fingerprint check. TLS needs no Junos permission, so every class sees the same certificate |
| Site with its own PKI | "Can I install our CA's certificate?" | Not yet: source (d) is open question 6; the daemon can already serve a chain (6.1) |

## 4. Scope and non-scope

**In scope:**

- where the certificate and key come from for each install method (6.1);
- the rules for the key file (6.2) and the certificate's profile (6.3);
- the TLS protocol policy of the daemon's listener (6.4; partly implemented);
- how clients trust the certificate (6.5; implemented for the installers and lab tools);
- expiry, renewal, restart and what is recorded (6.6; partly implemented).

**Not in scope:**

| Not here | Why, and where it goes |
| --- | --- |
| Client certificates (mutual TLS) | Sign-in is the operator's own Junos login ([ADR 0002](../adr/0002-junos-delegated-sign-in.md)). NETCONF over TLS with certificate mapping is an alternative the architecture lists, not used ([architecture, section 13](../architecture.md#13-if-per-operator-sign-in-fails-q-auth-01)) |
| A listener in a revenue zone | Q-NET-01, proposed for G2; blocked in the interim ([governance, 2.6](../governance.md#26-interim-sole-maintainer)) |
| Automatic renewal from a public CA (ACME and similar) | Needs a DNS name and an outbound connection; J-Wicket makes no outbound TLS connection ([architecture, section 14](../architecture.md#14-threat-model)). Open question 6 |
| Reloading the pair without a restart | Not proposed (6.6) |
| The SSH tunnel | Withdrawn by the owner (governance D27) |
| The installers' own SSH and NETCONF transport | [Spec 006, 8.10](006-installation.md#810-credentials-and-transport-trust) |
| J-Web's certificate (`web-management https`) | J-Wicket does not use J-Web's listener |

## 5. Principles

| # | Principle | What it means in practice | Basis |
| --- | --- | --- | --- |
| P1 | TLS off loopback, with no switch to turn it off | A non-loopback bind without `tls_cert` and `tls_key` refuses the start | [ADR 0003](../adr/0003-tls-off-loopback.md) (Proposed); `settings.validate` (verified in code) |
| P2 | The key is made where it is used, or in memory | (a) in the installer's memory, sent once by SCP; (b) in the device's shell; never on the workstation's disk | Spec 006 INV-08; [ADR 0012](../adr/0012-installer-design.md) decision 11 (accepted 2026-11-25) |
| P3 | Trust is a pinned fingerprint until a CA source exists | The operator, C8 and the lab tools compare the certificate's SHA-256; nothing trusts a CA store | Spec 006 INV-09 (verified in code) |
| P4 | The protocol policy is fixed in code | No setting can lower the version, change the suites or turn compression on | **Proposed**; today the only TLS settings are `tls_cert` and `tls_key` (verified in code, AC-008-03) |
| P5 | Fail closed at start, and never prompt | A key file the daemon cannot use refuses the start with a message naming it, before anything listens | `settings.py` ("Every rule here fails closed"); **proposed** for encrypted keys |
| P6 | Records hold public facts only | Fingerprint, notAfter and the certificate file's SHA-256; never the key | Spec 006 INV-08 (verified in code) |

## 6. Behaviour

### 6.1 Certificate sources (decision 1)

| Source | Methods (`plan.TLS_SOURCES`) | Who makes the key, and where | Status | Proposed role |
| --- | --- | --- | --- | --- |
| (a) The installer's in-memory self-signed pair | M1, M2, M3 (`in-memory`) | `transport.make_tls_pair`, with the `cryptography` library on the workstation, in memory; uploaded by SCP with mode 0600; never written to the workstation's disk | Implemented (verified in code). **Owner-verified** on SRX4100, not certified: C8 200 with the pin after M1 (2026-12-06) and M3 (2026-12-07) installs; the dev6 upgrade kept the pair | **Proposed:** the documented lab path for M1 to M3 |
| (b) The operator's pair, made with the shell's `openssl` | M4, M4U (`op-script`); M6 (`device-openssl`) | The operator, in the device's shell as the daemon's account, with `plan.shell_tls_lines`: [deploy-lab, TLS variant step 1](../deploy-lab.md#variant-tls-on-fxp0-when-the-tunnel-is-refused) | The unit **verified on SRX4100** (2026-11-24, by hand); outside Juniper support. The op script's check is built against fakes, never run on a device | **Proposed:** the documented path for M4, M4U and M6 |
| (c) A Junos PKI local certificate (the `security pki` hierarchy) | None | Junos | **Unknown**: where Junos keeps a local certificate's key, its owner and mode, and whether the daemon's account can read it. Q-TLS-01's method names this store as a candidate path | Not offered; open question 5 |
| (d) An operator-supplied, CA-issued pair and chain | None | The operator, or their CA | The daemon loads a certificate file that holds the leaf then its chain (`load_cert_chain`, verified in code; AC-008-15 on the workstation). No installer accepts one | Not offered at G1; open question 6 |

**What accepting decision 1 changes.** The repository calls these two certificates lab
certificates, not a provisioning path: the comment on `plan.TLS_CERT_DAYS` says "a lab certificate,
never a provisioning path (Q-TLS-01)", and deploy-lab's TLS variant leaves "a provisioning path for
real certificates" to Q-TLS-01 (verified in code and docs). Accepting decision 1 makes the same
self-signed certificates, unchanged, the documented G1 path for each method. Those statements are
true while this spec is Proposed; section 14 lists the ones that change on acceptance.

**Why (a) for the workstation methods.** The key exists only in the installer's memory and on the
device, no shell is needed, and the installer records the fingerprint and notAfter and renews the
pair (6.6). It is the only source with owner-verified device runs through an installer.

**Why (b) for the on-box methods (the proposed answer to Spec 006 open question 31).** M4 and M4U
have no workstation, and the op script cannot make a key: Python's standard library makes none
([Spec 006, 6.5](006-installation.md#65-m4-on-box-op-script-installer-run-locally)), and whether an op
script may run `openssl` under veriexec is unknown (Q-INST-05). The proposed answer: M4 and M4U use
`--access tls` (the only mode since D27; built: `AccessTests.test_no_access_mode_is_asked_and_it_listens_with_tls`)
with source (b). The op script never makes, writes or reads the key; it checks both files' owner and
mode, reads only the certificate, prints its fingerprint before the gate and records it (built
against fakes, AC-008-14). M6 renders the same unit ([Spec 006, 6.8](006-installation.md#68-m6-rendered-cli-paste-units)).
The cost: a shell step outside Juniper support, and no installer that warns before expiry (6.6).

**Why not (c) or (d) now.** (c) cannot be designed until a device read records where the key lives
and who can read it; if it needs a new RPC, that RPC needs a recorded reply and the security
reviewer ([CONTRIBUTING.md](../../CONTRIBUTING.md)). For (d), an installer would have to carry the
operator's key to the device without writing it to the workstation's disk (INV-08), and the key
file the operator hands over is already on a disk. A browser that trusts the CA also needs the name
it uses in the certificate and in `allowed_hosts` (6.3).

### 6.2 Key rules (decision 2)

| Rule | Today | Proposed |
| --- | --- | --- |
| Algorithm and size | (a) RSA-2048 (`plan.TLS_KEY_BITS`; fewer bits refused by `make_tls_pair`); (b) `-newkey rsa:2048`. Verified in code; a box-made RSA-2048 key served on SRX4100 (verified). The daemon checks neither type nor size: it loads what OpenSSL loads (verified in code). On the workstation it also served an ECDSA P-256 pair (AC-008-15); on the box that is **unknown** | RSA-2048 is the only documented algorithm. ECDSA P-256 is not documented until a device run records the on-box `ssl` serving it (open question 7). Whether OpenSSL should refuse small keys at load is open question 8 |
| Owner and mode of the key | The daemon accepts a regular file, not a link, owned by its own uid or root, with no group or other permission bits (`settings._check_file_stat`, verified in code). M4's op script requires more: owned by the account and mode exactly 0600 (`op_template._tls_pair`, verified in code) | Every documented source makes the key a regular file owned by the daemon's account, mode 0600, and the certificate owned by the account, mode 0644 (`plan.TLS_KEY_MODE`, `TLS_CERT_MODE`). The daemon's acceptance of a root-owned file stays, as ADR 0003 states it |
| A key the daemon cannot read | A root-owned key with mode 0600 passes the trust check (`settings._trusted_uids` trusts root and the daemon's own uid) and then fails to load, which refuses the start with "cannot load TLS certificate ... / key ...", naming both files, before anything listens (`app.serve`, verified in code; AC-008-09) | Keep the refusal. A later code change may say in the message that J-Wicket's account cannot read the key |
| Directories above the key | Every directory from `/` down must belong to root or the daemon's account and must not be writable by others unless sticky (`settings.check_directories`, verified in code) | Unchanged. Not yet run on a device (Q-TLS-01) |
| Encrypted keys | No password is passed, so OpenSSL's own pass-phrase prompt applies (section 2, item 5). Neither documented source makes an encrypted key: (a) uses no encryption (verified in code), (b) uses `-nodes` (verified in code) | **Proposed:** an encrypted key refuses the start with a fixed message naming the file, without a prompt. A later code change passes `load_cert_chain` a password callback that refuses. A pass phrase is not supported: the daemon starts unattended, so the phrase would have to be stored next to the key |
| Where the key goes | (a) made off the device, held in memory, sent once by SCP, then dropped (`TlsPair.forget_key`, best effort); never logged, printed or recorded (INV-08; verified in code). (b) made in the shell after `umask 077`; no J-Wicket code reads it: the op script reads only its metadata, and the daemon only through `load_cert_chain` (verified in code) | For (b), and for (c) if it is ever offered, the key never leaves the device |

### 6.3 Certificate profile (decision 3)

| Field | (a) today | (b) today | Proposed for every certificate J-Wicket makes or documents |
| --- | --- | --- | --- |
| Subject | `CN=<listen address>` (verified in code) | `-subj /CN=<listen address>` (verified in code) | The listen address, as canonical text |
| subjectAltName | One IP address, the listen address (verified in code) | `subjectAltName=IP:<listen address>` (verified in code) | Exactly that one IP address. No DNS name: the installers render `allowed_hosts = <address>:<port>`, and with `allowed_hosts` unset the daemon accepts only `<address>:<port>` off loopback ([architecture, gap 5](../architecture.md#15-known-gaps-in-the-current-code); verified in code). A hand-set `allowed_hosts` may hold a name, which belongs to source (d) |
| basicConstraints | `CA:FALSE`, critical (verified in code) | Whatever the `openssl` configuration adds: `CA:TRUE`, critical, with the workstation's OpenSSL 3.6.0; nothing with LibreSSL 3.3.6 (both run here, 2026-12-09); on the box **unknown** | `CA:FALSE`, critical |
| Extended key usage | serverAuth (verified in code) | None with either workstation build (run here); on the box **unknown** | serverAuth |
| Signature | SHA-256 (verified in code) | `-sha256` (verified in code) | SHA-256 |
| Validity | From 5 minutes before it is made, for 90 days and 5 minutes (`plan.TLS_CERT_DAYS`); `make_tls_pair` refuses fewer than 1 or more than 397 days (verified in code) | `-days 90` (verified in code) | 90 days for (a) and (b). Any certificate an installer makes: at most 397 days. A CA-issued certificate's lifetime is the CA's |

**Proposed change to the shell unit (not built).** Add
`-addext basicConstraints=critical,CA:FALSE -addext extendedKeyUsage=serverAuth` to the unit's
`openssl req` line, in `plan.shell_tls_lines` and deploy-lab together. Run on the workstation
(2026-12-09), both OpenSSL 3.6.0 and LibreSSL 3.3.6 accepted the two options and produced the
proposed profile. Whether the box's `openssl` accepts them is **unknown**, and the unit as it stands
is the verified one, so the change waits for a device run that records the box's `openssl` version
and the extensions of a certificate made with the new line (`openssl x509 -noout -text` prints the
public certificate only). Whether today's browsers accept a self-signed certificate marked `CA:TRUE`
as a server certificate was not checked here (**unknown**); the lab run reached the UI over the
box-made certificate ([lab record][srx4100]), whose extensions were not recorded.

### 6.4 Protocol policy (decision 4)

The policy is fixed in code. `[server]` has no key for versions, suites, compression or
renegotiation; its only TLS keys are `tls_cert` and `tls_key` (verified in code, AC-008-03).

| Property | Today in code | On a device | Proposed |
| --- | --- | --- | --- |
| Lowest version | `minimum_version = TLSv1_2` (verified in code) | TLS 1.0 and 1.1 refused with alert 70 on SRX4100 ([lab record][srx4100]; verified, not certified) | Keep |
| TLS 1.3 | No maximum is set, so TLS 1.3 is offered where the OpenSSL has it (verified in code) | `TLS_AES_256_GCM_SHA384` negotiated on SRX4100, whose Python reports OpenSSL 1.1.1zb (verified) | Keep. Python's `ssl` sets no TLS 1.3 suites: `set_ciphers` applies to TLS 1.2 and earlier ([Python 3.7 `ssl`][py37-ssl]), so the OpenSSL defaults stay. On the workstation's OpenSSL 3.6.0 those are the three AEAD suites `TLS_AES_256_GCM_SHA384`, `TLS_CHACHA20_POLY1305_SHA256` and `TLS_AES_128_GCM_SHA256` (run here); on 1.1.1zb, **inferred** the same |
| Compression | `OP_NO_COMPRESSION` (verified in code) | None negotiated on TLS 1.2 or 1.3 with dev6 ([G1 reads][g1-reads]); whether that client could offer it was not checked | Keep |
| TLS 1.2 suites | Not set: the library default (verified in code) | `ECDHE-RSA-AES256-GCM-SHA384` negotiated with a default client; the rest of the list not recorded (**unknown**) | **Proposed, not built:** `set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20:!aNULL:!eNULL")` in `make_tls_context`, in a later code change. With the workstation's OpenSSL 3.6.0 the string selects six TLS 1.2 suites, all ECDHE with AES-GCM or ChaCha20-Poly1305; with an RSA certificate the three `ECDHE-RSA-` ones apply (run here). The suite the box negotiated is among them |
| Renegotiation | Not set (verified in code); whether the box allows a TLS 1.2 renegotiation was not tested (**unknown**). TLS 1.3 has none ([RFC 8446, 4.1.2][rfc8446]) | Not tested | **Proposed, not built:** `OP_NO_RENEGOTIATION`. Python 3.7 has the flag with OpenSSL 1.1.0h or later ([Python 3.7 `ssl`][py37-ssl]), so the box's 1.1.1zb is expected to have it (**inferred**). The workstation's Python 3.9.6, built with LibreSSL 2.8.3, has no such attribute (run here), so the code must not assume it. What to do where it is missing is open question 9 |
| Handshake | In the worker thread, inside the socket deadline (`web/server.py`, verified in code; `TlsDeadlineTests`) | Median 19.0 ms on TLS 1.3 and 28.0 ms on TLS 1.2 over 30 new connections on SRX4100 with dev6 ([G1 reads][g1-reads]) | Keep. Each request is its own connection ([architecture, B3](../architecture.md#2-trust-boundaries)), so each pays a handshake unless the session is resumed; the cost on small hardware is Q-HW-01's |

### 6.5 Client trust (decision 5)

| Client | How it trusts the certificate | Status |
| --- | --- | --- |
| The operator's browser | The certificate is self-signed, so the browser warns. The operator accepts it only if the browser shows the SHA-256 fingerprint the installer printed. `jwicket-install open` prints it again from the workstation record, in the colon form `openssl x509 -fingerprint` uses (`reach.reach_lines`, `plan.fingerprint_display`); without a recorded fingerprint it says so. The M4 op script prints it before the lab gate; M6's unit ends by printing it | Verified in code; the comparison is the operator's |
| Check C8 (installers) | `transport.pinned_context`: no CA store, no host-name check, TLS 1.2 minimum. `https_get` compares the peer certificate's SHA-256 with the pin in constant time before it sends anything | Verified in code (AC-008-16); **owner-verified** on SRX4100 (C8 200 with the pin, section 1) |
| Lab tools | [`tools/lab/signin_matrix.py`](../../tools/lab/signin_matrix.py) checks the pinned SHA-256 after the handshake and before any request or password | Verified in code (AC-008-16) |
| HSTS | `Strict-Transport-Security: max-age=31536000` on every TLS response (`web/http.py`, `web/server.py`; verified in code, and seen on SRX4100) | A browser does not note a host it reached by an IP address as a Known HSTS Host ([RFC 6797, 8.1][rfc6797]), and J-Wicket is reached only by its IP address (6.3), so HSTS protects nothing today (**inferred**). **Proposed:** keep sending it, at no cost, and do not count it as a control. Q-TLS-01 checks only that it is present |
| The session cookie | `__Host-jwicket-<8 hex>` with `Secure`, `HttpOnly` and `SameSite=Strict` under TLS | Verified in code and on SRX4100 ([lab record][srx4100]) |

Accepting a certificate warning is a habit an attacker can use: an operator who clicks through
without comparing the fingerprint trusts whatever answers. The fingerprint comparison is the only
control until a CA-issued source exists (open question 6). A renewal changes the fingerprint, and
the installer says so (`TLS_RENEW_EXPIRY`, `TLS_RENEW_CHANGED`).

### 6.6 Lifecycle: expiry, renewal, restart and records (decision 6)

| Source | Who renews | How | What warns before expiry |
| --- | --- | --- | --- |
| (a) | The installer | A rerun makes and uploads a new pair when notAfter is within `TLS_RENEW_DAYS` (14) days or past, or when `tls.crt` is no longer the recorded file (`plan.tls_renewal`; [Spec 006, 7.5](006-installation.md#75-files-the-directory-and-the-daemons-account)). Verified in code; keeping the pair **owner-verified** on SRX4100 (dev6 upgrade); a renewal never run on a device | `jwicket-install status` and `open`, within 14 days; `status` counts an expired certificate as unhealthy (verified in code) |
| (b) | The operator | Run the shell unit again, then restart J-Wicket | Nothing today: the op script reads no dates, and `plan.certificate_expiry` judges only a recorded notAfter (verified in code). The daemon's expiry warning below would be the first |
| (c) | **Unknown** | **Unknown** | **Unknown** |
| (d) | The operator or their CA | Outside J-Wicket | The daemon's expiry warning below |

**Restart, not reload.** The daemon reads the settings, key and certificate only when it starts
(`app.serve`, verified in code; the installer's `RESTART_NEEDED` says so). A restart is `kill
<pid>`, after which Junos started it again on SRX4100 (verified), or the installers' `request
extension-service restart-daemonize-app jwicket.py` (verified on SRX4100 in the dev5 and dev6
upgrades). Sessions live in memory, so a restart signs every operator out (verified in code).
**Proposed:** no hot reload. It would add a signal handler or a route that swaps the key in a running
process, to save a restart of a few seconds.

**Expiry. Proposed, not built:** at start the daemon reads its certificate's notAfter once and keeps
it. Because the pair is read only at start, that is the notAfter of the certificate it serves until
the next restart; a new pair on disk does not clear the warning until a restart serves it. When
notAfter is past or within 14 days at start, the daemon logs a warning, and it starts anyway. On
every snapshot read it compares the kept notAfter with the read's clock (`App.wall_clock`) and,
while notAfter is past or within 14 days, adds the warning to that read's warnings. A start-time
entry alone would not do: `App.extra_warnings` is fixed when the app is built, `api.read_snapshot`
copies it unchanged (verified in code), and a certificate lasts 90 days, so a daemon that started
while the certificate was fresh would never warn. With the comparison on each read, a daemon that
keeps running shows the warning from the day the 14-day window opens. Refusing to start would cut
the only access path (D27), while the pinned fingerprint still identifies the server; C8 already
compares the fingerprint and not the dates (verified in code). The daemon knows only the two file
paths, not which source made the pair, so the warning cannot say who renews it (open question 16).
Python's `ssl` has no public call that decodes a certificate file, so the later code change reads
the `validity` field from the DER form itself ([RFC 5280, 4.1][rfc5280]) rather than the private
`ssl._ssl._test_decode_cert`. The same reader would let the op script record notAfter for (b) (open
question 11).

**Records.** The workstation record and the device receipt keep the certificate's SHA-256
fingerprint, its notAfter and the SHA-256 of `tls.crt` as uploaded, never the key (`plan.Receipt`,
INV-08; verified in code). The M4 op script records the fingerprint only (verified in code). The
start line is not changed: installer check C4 matches it exactly.

### 6.7 Start sequence

What the daemon does with the pair when it starts. Dashed steps are proposed and not built.

```mermaid
flowchart TD
  A[parse settings] --> B{bind is loopback?}
  B -- no, and no tls_cert or tls_key --> R1[refuse: TLS is required]
  B -- yes, no TLS --> L[listen without TLS: development server only]
  B -- TLS set --> C[check_tls_files: owner, mode, every directory above]
  C -- fails --> R2[refuse, naming the file]
  C --> D[make_tls_context: TLS 1.2 minimum, no compression, load the pair]
  D -. proposed .-> D2[TLS 1.2 suites, renegotiation off, refuse an encrypted key]
  D -- load fails --> R3[refuse: cannot load TLS certificate / key]
  D --> E[listen with TLS]
  E -. proposed .-> W[warn at start, and on each read, while notAfter is past or within 14 days]
```

A refusal writes its reason to `startup-refused.txt` ([architecture, B8](../architecture.md#2-trust-boundaries)).

## 7. Data sources

The daemon reads nothing from Junos for TLS. The installers read the files with RPCs they already
send ([Spec 006, section 12](006-installation.md#12-rpcs-and-commands-the-installers-send)): the
workstation installer reads the checksum of `tls.crt` with `get-sha256-checksum-information` (the
key's is never read), and the M4 op script reads the files' owner and mode and the text of `tls.crt`
(public). Verified in code; the replies on SRX4100 are Q-INST-06's.

Allowlist impact: none. `ALLOWED_RPCS` in [`junos/session.py`](../../src/jwicket/junos/session.py) is
unchanged. Source (c) might need a read of the PKI store; that RPC is **unknown**, and it would need
a recorded reply and the security reviewer.

## 8. Junos semantics this depends on

### 8.1 The on-box `ssl` module and OpenSSL

Python 3.7.10 with OpenSSL 1.1.1zb on SRX4100 25.2R1-S1.4 (**verified**, Q-RT-01 pass,
[lab record][srx4100]). `ssl.TLSVersion` and `minimum_version` work there: the daemon started with
them and refused TLS 1.0 and 1.1 (**verified**). Other platforms and releases: **unknown** (Q-RT-01,
Q-TLS-01 on the cells governance D3 confirms).

### 8.2 The shell's `openssl`

Present on SRX4100: the unit ran (**verified**). Its version and its default configuration were not
recorded (**unknown**); Python's `ssl` reported 1.1.1zb, which does not show the command's version.
The shell is outside Juniper support.

### 8.3 How JET starts the daemon

A JET application started by Junos has no terminal to prompt on (**inferred**; matters only for an
encrypted key, 6.2). After SIGTERM, Junos started it again (**verified on SRX4100**).

### 8.4 The Junos PKI local certificate store

Where the key of a local certificate is kept, with which owner and mode, and whether a non-root
account can read it: **unknown**. A device read on lab hardware settles it before source (c) is
designed (Q-TLS-01's method names this store).

### 8.5 Op scripts and `openssl`

Whether an op script may run `openssl` under veriexec: **unknown** (Q-INST-05). The op script does
not try.

## 9. What is verified, inferred and unknown, in one place

| Claim the design relies on | Status | Settled by |
| --- | --- | --- |
| On-box `ssl` serves TLS 1.2 and 1.3 and refuses 1.0 and 1.1 with `minimum_version` | **Verified** on SRX4100 25.2R1-S1.4, not certified | Q-TLS-01 on other cells |
| No compression is negotiated | **Verified** on SRX4100 with dev6, not certified | Q-TLS-01 |
| The installer's in-memory pair loads and serves on the box | **Owner-verified** on SRX4100 (C8 200 with the pin) | Q-INST-06, Q-TLS-01 |
| The shell unit makes a pair the daemon loads | **Verified** on SRX4100 | Q-TLS-01 |
| The extensions of a box-made certificate | **Unknown** | Q-TLS-01 (proposed addition) |
| The TLS 1.2 suites the box accepts today | **Unknown** | Q-TLS-01 (proposed addition) |
| `OP_NO_RENEGOTIATION` exists in the on-box Python | **Inferred** (Python 3.7 with OpenSSL 1.1.1zb) | Q-RT-01 (proposed addition) |
| The TLS 1.3 suites on the box are AEAD only | **Inferred** (OpenSSL 1.1.1 defaults; `TLS_AES_256_GCM_SHA384` negotiated) | Q-TLS-01 |
| An encrypted key fails to load under JET instead of prompting | **Inferred** | AC-008-10 makes it moot |
| A browser ignores HSTS for an IP-address host | **Inferred** from RFC 6797, 8.1 | — |
| The Junos PKI store's key is readable by the daemon's account | **Unknown** | A device read (open question 5) |
| An op script may run `openssl` | **Unknown** | Q-INST-05 |
| The installer's renewal runs on a device | **Unknown** (built, never run) | Q-INST-06 |

## 10. UI requirements

| ID | Requirement | Status |
| --- | --- | --- |
| UI-008-01 | While the daemon warns about its certificate's expiry (6.6), the warning appears with the other warnings of each read, in the operator's words: the certificate's expiry date, whether it has passed, and that a new pair and a restart are needed. It does not name the source or who renews it: the daemon does not know which source made its pair (open question 16) | Open (not built) |

The browser's own certificate view is where the operator compares the fingerprint; J-Wicket shows
nothing about TLS otherwise.

## 11. Security considerations

- **Key exposure.** (a) The key passes through the installer's memory and one SCP transfer with mode
  0600; Python cannot wipe the bytes it copied (`forget_key` says so). (b) The key is made on the
  device and never read by J-Wicket code. No record, log or output holds a key (INV-08; `SecretTests`).
- **Swapped files.** The TLS files are checked by path and then loaded by path, because `ssl` loads
  only from a path; the directory rule keeps other accounts from swapping them in between
  ([architecture, B8](../architecture.md#2-trust-boundaries)).
- **Downgrade and weak suites.** TLS 1.2 minimum (built). The TLS 1.2 suite list is the library
  default until the proposed policy is built (AC-008-04); until then the reviewer should treat the
  accepted suites as unknown.
- **Renegotiation.** A client-started renegotiation costs the routing engine a handshake inside a
  connection that is already admitted. Proposed off (AC-008-05).
- **Compression.** Off (CRIME class), built and seen on the box.
- **Handshake floods.** The connection cap (8) and the one deadline for the handshake and the
  request apply ([architecture, B3](../architecture.md#2-trust-boundaries)).
- **Click-through.** The fingerprint comparison is the operator's (6.5); a CA source would remove the
  warning, not the need to know which device answers.
- **HSTS.** Sent, but protects nothing for an IP-address host (6.5). It is not counted.
- **Settings.** No setting can weaken the policy (P4, AC-008-03). A new TLS setting would be a
  control change for the owner with an ADR ([governance, section 1](../governance.md#1-decision-rights)).
- **Encrypted keys.** Today the behaviour depends on whether a terminal exists (section 2, item 5).
  Proposed: a fixed refusal (AC-008-10).
- **Expired certificates.** Served with a warning on every read (proposed). The pin, not the dates,
  identifies the server; a browser still shows a date error, which the operator should read as
  "renew".

Q-SEC-01 questions this spec raises: is the proposed TLS 1.2 string enough, or should it also raise
OpenSSL's security level (open question 8); is serving an expired certificate with a warning
acceptable (open question 10); is the click-through risk of a self-signed certificate acceptable
for G1.

## 12. Acceptance tests

"Met (unit)" means the named tests pass on the workstation's Python and OpenSSL. A device column
entry is evidence from a lab record, never more than owner-verified in the interim, and not
certified. Tests in [`test_spec_008_tls.py`](../../tests/test_spec_008_tls.py) that need the
`openssl` command skip when it is missing. For this draft they ran with Python 3.9.6 built with
LibreSSL 2.8.3, where `test_compression_is_off` skips because that build's `OP_NO_COMPRESSION` is 0,
and with Python 3.12 built with OpenSSL 3.6.0, where it passes and the test that needs the
`cryptography` library skips.

| ID | Criterion | Tests | Status |
| --- | --- | --- | --- |
| AC-008-01 | The daemon's TLS context refuses anything below TLS 1.2 and sets no maximum | `test_spec_008_tls.py`: `ServerContextTests.test_minimum_version_is_tls_1_2` | Met (unit); 1.0 and 1.1 refused, 1.2 and 1.3 served on SRX4100 |
| AC-008-02 | Compression is off | `test_spec_008_tls.py`: `ServerContextTests.test_compression_is_off` | Met (unit); none negotiated on SRX4100 with dev6 |
| AC-008-03 | No setting changes the protocol policy: `tls_cert` and `tls_key` are the only TLS keys, the two file paths are the only inputs of `make_tls_context`, which builds the daemon's one TLS context, and `app.serve` hands that context to the listener unchanged | `test_spec_008_tls.py`: `CodeFactTests.test_no_setting_changes_the_protocol_policy`, `CodeFactTests.test_the_tls_context_takes_only_the_two_file_paths` | Met (unit) |
| AC-008-04 | The TLS 1.2 suites are `ECDHE+AESGCM:ECDHE+CHACHA20:!aNULL:!eNULL`; a client offering only other TLS 1.2 suites is refused | None yet | **Not met** (not built) |
| AC-008-05 | Renegotiation is off where `ssl.OP_NO_RENEGOTIATION` exists, and open question 9's answer holds where it does not | None yet | **Not met** (not built) |
| AC-008-06 | Under TLS the cookie is `__Host-jwicket-<8 hex>` with `Secure`, and every response carries HSTS | `test_api_units.py`: `RequestTests.test_cookie_names`, `RequestTests.test_cookies`; `test_http_server.py`: `TlsDeadlineTests.test_tls_request_is_served_with_hsts`. The HSTS test reads one response; every response is sent by `_respond`, which adds the header under TLS (verified in code) | Met (unit); both seen on SRX4100 |
| AC-008-07 | A key that group or other can read refuses the start, naming the file | `test_settings.py`: `FileTrustTests.test_tls_files` | Met (unit); a key at 0644 refused on SRX4100 |
| AC-008-08 | A directory above a TLS file that another account owns, or that others can write without the sticky bit, refuses the start | `test_settings.py`: `FileTrustTests.test_directory_owned_by_another_account_refused`; `test_spec_008_tls.py`: `CodeFactTests.test_a_tls_file_below_a_directory_others_can_write_is_refused` | Met (unit); not run on a device |
| AC-008-09 | A key the trust checks accept but J-Wicket's account cannot read refuses the start, naming the key, before anything listens | `test_spec_008_tls.py`: `ServerContextTests.test_a_key_the_daemon_cannot_read_refuses_the_start` | Met (unit) |
| AC-008-10 | An encrypted key refuses the start with a fixed message, without a prompt | None yet | **Not met** (not built) |
| AC-008-11 | Source (a): RSA-2048; common name and the one IP subjectAltName are the listen address; `CA:FALSE`, critical; serverAuth; 90 days; a validity outside 1 to 397 days or a key under 2048 bits is refused | `test_install_adversarial.py`: `PinnedHttpsTests.test_the_certificate_is_rsa_2048_for_the_address_and_never_shows_its_key`, `PinnedHttpsTests.test_the_pair_records_the_certificates_not_after`; `test_spec_008_tls.py`: `CodeFactTests.test_the_installer_constants_are_the_profile`, `CodeFactTests.test_the_installer_refuses_a_validity_or_key_size_outside_the_profile`, `InstallerCertificateTests.test_the_certificate_is_not_a_ca_and_is_for_server_auth` | Met (unit); **owner-verified** on SRX4100 (C8 200 with the pin; the pair kept on upgrade) |
| AC-008-12 | Source (b): the unit is the lab procedure's: `umask 077`, RSA-2048, no key encryption, SHA-256, 90 days, the listen address as common name and IP subjectAltName, modes 0600 and 0644, the fingerprint printed | `test_spec_008_tls.py`: `CodeFactTests.test_the_shell_unit_makes_the_documented_pair`; `test_docs.py`: `InstallGuideTests.test_root_step_and_tls_unit_are_the_plans` | Met (unit); the unit **verified on SRX4100** |
| AC-008-13 | A certificate the box makes with the source (b) unit carries `CA:FALSE` (critical) and serverAuth | None yet (a device read, then the unit change) | **Not met**: with today's unit the workstation's OpenSSL 3.6.0 makes `CA:TRUE`; the box is unknown |
| AC-008-14 | The M4 op script checks the operator's pair (the key a regular file owned by the account, mode 0600, never read; the certificate not writable by others, holding a PEM certificate), prints its fingerprint before the gate, and refuses the run with the shell unit printed when either file is wrong | `test_install_op.py`: `ApplyTests.test_the_operators_tls_pair_is_checked_never_written_and_the_key_never_read`, `AccessTests.test_tls_without_the_operators_pair_is_refused_with_the_shell_unit`, `DryRunTests.test_the_dry_run_shows_the_listener_and_the_certificate_fingerprint_before_the_gate` | Met (fixtures: fake sessions); never run on a device |
| AC-008-15 | The daemon serves a chain file (the leaf, then its intermediate) that a client trusting only the root verifies, and it serves an ECDSA P-256 pair | `test_spec_008_tls.py`: `ServerContextTests.test_a_chain_file_is_served_whole`, `ServerContextTests.test_an_ecdsa_p256_pair_is_served` | Met (unit), with the workstation's OpenSSL only; no installer offers either |
| AC-008-16 | C8 and the lab tools send nothing to a server whose certificate is not the pinned one | `test_install_adversarial.py`: `PinnedHttpsTests.test_another_certificate_gets_nothing`, `PinnedHttpsTests.test_another_certificate_the_ca_store_trusts_gets_nothing`; `test_install_op.py`: `AccessTests.test_c8_sends_nothing_to_another_certificate_and_the_stage_is_not_confirmed`; `test_lab_signin_matrix.py`: `MatrixTests.test_a_wrong_pin_sends_nothing`; `test_spec_008_tls.py`: `CodeFactTests.test_c8_trusts_a_pin_not_a_ca_store`, `CodeFactTests.test_c8_loads_no_ca_whatever_a_new_context_holds` | Met (unit); C8's pinned read **owner-verified** on SRX4100 |
| AC-008-17 | A rerun keeps the recorded pair only while `tls.crt` is the recorded file and notAfter is more than 14 days away; `status` and `open` warn within 14 days; the record holds the fingerprint, notAfter and file SHA-256 and never the key | `test_install_plan.py`: `TlsRenewalTests`; `test_install_workstation.py`: `TlsAccessTests.test_status_and_open_warn_about_an_expiring_certificate`, `TlsAccessTests.test_the_record_holds_the_certificates_not_after_and_file_sha256`; `test_install_state.py`: `SecretTests` | Met (unit); keeping the pair **owner-verified** on SRX4100 (dev6 upgrade); a renewal never run on a device |
| AC-008-18 | The daemon reads its certificate's notAfter at start; it warns at start, and on each snapshot read, while notAfter is past or within 14 days by the clock at that moment, so a daemon that started earlier begins to warn when the window opens; it shows the warning as UI-008-01 says, and it starts and keeps serving | None yet | **Not met** (not built) |
| AC-008-19 | Q-TLS-01 passes with the documented paths on the platform the owner names (open question 4), and the lab owner certifies it | Q-TLS-01 | **Not met** |

### 12.1 Q-TLS-01's pass criteria, mapped

Each pass criterion of [Q-TLS-01](../governance.md#q-tls-01-on-box-tls), quoted, and the acceptance
criteria that serve it. The last row's method items are not pass criteria but are recorded.

| Q-TLS-01 criterion | Acceptance criteria |
| --- | --- |
| TLS 1.2 handshakes succeed (TLS 1.3 recorded if the on-box OpenSSL offers it) | AC-008-01, AC-008-04, AC-008-19 |
| TLS 1.0 and 1.1 are refused | AC-008-01, AC-008-19 |
| the `Secure` cookie, the `__Host-jwicket-<8 hex>` cookie name and HSTS are present | AC-008-06, AC-008-19 |
| bad file modes, and a directory above a TLS file that another account owns or can write, refuse the start | AC-008-07, AC-008-08, AC-008-09, AC-008-10, AC-008-19 |
| one provisioning path is documented, and a spec chooses it | AC-008-11, AC-008-12, AC-008-13, AC-008-14, AC-008-17, AC-008-19 |
| Method: compression and handshake time recorded; the settings refusals for wrong owner and mode recorded | AC-008-02, AC-008-07, AC-008-19 |

## 13. Qualification needed

| Test | What it settles for this spec |
| --- | --- |
| Q-TLS-01 | Every pass criterion (12.1) on the platform the owner names. **Proposed additions to its method:** record the TLS 1.2 suites the listener accepts, one by one, before and after the suite change; record the box `openssl` version and the extensions of a certificate it makes, with the current and the proposed unit; record the directory-owner refusal; after the later code change, record an encrypted key's refusal |
| Q-RT-01 | **Proposed addition to its method:** record whether `ssl.OP_NO_RENEGOTIATION` exists in the on-box Python |
| Q-INST-05 | Whether an op script may run `openssl` (not needed by the proposed answer; recorded because it would change it) |
| Q-INST-06 | The installer's renewal and upload on a device, per method |
| Q-HW-01 | Handshake cost on small hardware, with RSA-2048 and, if open question 7 is taken up, ECDSA P-256 |
| Q-SEC-01 | The review of this spec and of the later code change |
| Q-NET-01 | Reaching the listener; unchanged by this spec |

What G1 needs from this spec, for governance to confirm: the spec accepted (open question 1), the
later code change built and reviewed, and Q-TLS-01 passed and certified on the cells the owner names.

## 14. What this spec needs from other documents

| Document | What it must provide | Exists? |
| --- | --- | --- |
| [Spec 006, open question 31](006-installation.md#21-open-questions-owner-decisions) | Takes 6.1's proposed answer, or another | Cross-referenced; the answer is not accepted |
| [Spec 006, 7.5](006-installation.md#75-files-the-directory-and-the-daemons-account) | Keeping and renewing source (a)'s pair | Yes |
| `plan.shell_tls_lines`, [deploy-lab](../deploy-lab.md#variant-tls-on-fxp0-when-the-tunnel-is-refused), the install guide | The unit's two extensions (6.3), changed together, after a device run | Not yet |
| [ADR 0003](../adr/0003-tls-off-loopback.md) | Its consequence "certificate provisioning ... is open" points here | Linked; the ADR is still Proposed (D11) |
| [Architecture, B1](../architecture.md#2-trust-boundaries) | The listener row names the suite policy once it is built | Not yet |
| The comment on `plan.TLS_CERT_DAYS` ("a lab certificate, never a provisioning path"); [deploy-lab, TLS variant step 1](../deploy-lab.md#variant-tls-on-fxp0-when-the-tunnel-is-refused) ("Choosing a provisioning path for real certificates is Q-TLS-01's"); [architecture, B1](../architecture.md#2-trust-boundaries) and [SECURITY.md, known gap 1](../../SECURITY.md#known-gaps) (Q-TLS-01 "met except a provisioning path"; how a trusted certificate gets onto a device "is undecided") | If the owner accepts decision 1, each says that sources (a) and (b) are the documented provisioning paths (6.1), in the change that records the acceptance. Until then they stay as they are: today these are lab certificates | Not yet (on acceptance) |

## 15. Open questions

| # | Question | Who decides | Settled by |
| --- | --- | --- | --- |
| 1 | Accept, amend or reject this spec's eight proposals (section 1) | Owner; security reviewer (D1, deferred; the owner's self-review in the interim) | This spec's status |
| 2 | Spec 006 open question 31: do M4 and M4U use `--access tls` with source (b), the operator's shell pair, as 6.1 proposes? | Owner, security reviewer | Q-INST-05, Q-TLS-01 |
| 3 | Accept ADR 0003 as amended by D27 (governance D11), with this spec as its provisioning answer? | Owner | ADR 0003's status |
| 4 | Deliverable 3 ([governance, section 8](../governance.md#8-what-ships-next)) and Q-TLS-01's platforms name the lab vSRX; every Q-TLS-01 result so far is from the SRX4100 25.2R1-S1.4 cell, plus a partial one from the vSRX proof build. Is the SRX4100 cell enough for this spec's provisioning criterion, or must Q-TLS-01 run on the lab vSRX too? | Owner (D3) | Governance section 8 and the matrix |
| 5 | Pursue source (c), the Junos PKI store? It needs a device read of where the key lives and who can read it, and perhaps a new RPC | Owner, security reviewer | A device read on lab hardware |
| 6 | Source (d), a CA-issued pair: offer it, and how? Proposed for later: the key made on the device with a signing request (`openssl req -new`) sent to the CA, so the key never leaves the device; the operator copies the issued certificate and chain back. A DNS name in the certificate also needs that name in `allowed_hosts` | Owner, security reviewer | A later spec revision |
| 7 | Document ECDSA P-256 as an alternative to RSA-2048? | Owner | Q-TLS-01, Q-HW-01 |
| 8 | Prefix the TLS 1.2 string with `@SECLEVEL=2`, so OpenSSL refuses RSA keys under 2048 bits when the pair loads (**inferred** from OpenSSL's security levels; not tested for this draft)? | Owner, security reviewer | Q-SEC-01, Q-TLS-01 |
| 9 | Where `ssl.OP_NO_RENEGOTIATION` is missing: refuse the start off loopback (proposed), or start and log it? On loopback (the development server) start and log | Owner, security reviewer | Q-RT-01 (proposed addition) |
| 10 | An expired certificate: warn and serve (proposed), or refuse the start? | Owner, security reviewer | Q-SEC-01 |
| 11 | Should the M4 op script record notAfter for (b) once the DER reader exists, so `status`-style warnings can cover it? | Owner | The later code change |
| 12 | Keep sending HSTS although it is inert for an IP-address host (proposed: keep)? | Owner | — |
| 13 | Record the protocol policy (decision 4) as an amendment to ADR 0003's third bullet, or in a new ADR? | Owner | An ADR |
| 14 | The external pages in Sources marked "not re-read" were cited from earlier reading, not opened for this draft. Re-read them before acceptance | Owner or reviewer | The re-read, dated |
| 15 | This change moves the ledger row `GS-ACCESS-HTTPS` to `specified` with spec `008` and corrects its note, as [CONTRIBUTING](../../CONTRIBUTING.md) step 4 asks of a spec's pull request. The ledger's `specified` means a Draft or Accepted spec covers the row, and this spec is Proposed. Keep the row at `specified` while the spec is Proposed, or return it to `planned` until the spec is accepted? If the owner rejects the spec, the row returns to `planned` | Owner | The parity ledger |
| 16 | Should the expiry warning (6.6, UI-008-01) say who renews the pair? The daemon knows only `tls_cert` and `tls_key`. It could learn the source from a new setting, which would be a settings change for the owner (section 11), or from the device receipt (`install-receipt.json`), which the daemon does not read today and which is advisory only, because the daemon's account can write it (Spec 006 INV-11). Proposed: no; the warning says what to do, and 6.6's table says who does it | Owner | The later code change |

## Sources

Code read on 2026-12-09 at this branch's base. "Run here" means run on the workstation used to write
this spec on 2026-12-09: OpenSSL 3.6.0 and LibreSSL 3.3.6 `openssl req` with the shell unit's options
and with the two proposed `-addext` options; `openssl ciphers -v` with the proposed TLS 1.2 string on
OpenSSL 3.6.0; and `hasattr(ssl, "OP_NO_RENEGOTIATION")` in Python 3.9.6 built with LibreSSL 2.8.3.
No device was contacted for this spec. Lab records are cited as they stand; none is certified.

- Lab records: [SRX4100 lab run, 24 and 25 November 2026][srx4100]; [dev4 installs, 6 December][dev4];
  [QA sweep with M3, 7 December][qa-sweep]; [dev6 upgrade with M3, 7 December][dev6];
  [G1 reads on dev6, 7 December][g1-reads]; [vSRX lab follow-up, 26 November][vsrx-vlab].
- External pages, not re-read for this draft (open question 14): [Python 3.7 `ssl`][py37-ssl]
  (`SSLContext.load_cert_chain`, `SSLContext.set_ciphers`, `OP_NO_RENEGOTIATION`);
  [RFC 6797, section 8.1][rfc6797]; [RFC 8446, section 4.1.2][rfc8446]; [RFC 5280, section 4.1][rfc5280].

[srx4100]: ../evidence/2026-11-24-srx4100-lab/README.md
[dev4]: ../evidence/2026-11-30-srx4100-dev4-status-replies/README.md
[qa-sweep]: ../evidence/2026-12-07-srx4100-qa-sweep-m3/README.md
[dev6]: ../evidence/2026-12-07-srx4100-dev6-upgrade-m3/README.md
[g1-reads]: ../evidence/2026-12-07-srx4100-g1-reads/README.md
[vsrx-vlab]: ../evidence/2026-11-26-vsrx-vlab/README.md
[py37-ssl]: https://docs.python.org/3.7/library/ssl.html
[rfc6797]: https://www.rfc-editor.org/rfc/rfc6797#section-8.1
[rfc8446]: https://www.rfc-editor.org/rfc/rfc8446#section-4.1.2
[rfc5280]: https://www.rfc-editor.org/rfc/rfc5280#section-4.1
