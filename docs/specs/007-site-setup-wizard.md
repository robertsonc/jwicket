# Spec 007: Site setup wizard (SOHO, dual-ISP branch, branch with VPN)

| Field | Value |
| --- | --- |
| Status | **Draft. Nothing is built. Never run on a device. Nothing qualified.** The wizard never commits. **Live commit is out of scope until gate G4.** |
| Parity priority | Beyond parity ([catalog N7](../catalog.md#n7-set-up-a-site-from-a-profile)): J-Web 24.4 has no use-case wizard for an installed device, no dual-ISP or IP-monitoring flow, and its Setup Wizard runs only on a factory-default device, where J-Wicket cannot run (catalog W1; ledger `GS-SETUP-*`, `out-of-scope`). The rows it builds on are `P2` to `P4` (section 4.3) |
| Gate | G3 for the local preview (no device writes). Its device preview waits on decision D5 (Spec 002 open question 2). Applying a profile is a Spec 002 change: G4 |
| Decides scope | Project owner. The security reviewer reviews it: it writes zones, NAT, routing, DHCP service and IPsec, and handles a pre-shared key ([governance, 2.2](../governance.md#22-spec-reviews)) |
| Code | None. It will build on [Spec 001](001-policy-inventory.md)'s committed-configuration model, [Spec 002](002-change-protocol.md)'s change protocol and [Spec 003](003-firewall-policy-builder.md)'s preview pattern. [`junos/session.py`](../../src/jwicket/junos/session.py) `ALLOWED_RPCS` stays read-only |
| Tests | None yet. Acceptance criteria in section 14 |
| Decisions it rests on | [ADR 0004](../adr/0004-no-sample-data.md), [0005](../adr/0005-committed-config-with-provenance.md), [0006](../adr/0006-device-explains-policy-decisions.md), [0009](../adr/0009-central-management-coexistence.md), [0010](../adr/0010-usable-without-knowing-junos.md); [Spec 002](002-change-protocol.md) sections 7, 9.2 and 12. It needs one change to Spec 002 check 9 (open question 1) |

## 1. Status

The point: an operator who knows what the site needs, but not Junos, picks a profile, answers a
short set of questions in network terms (which port faces the internet, the LAN subnet, the second
ISP, the HQ peer), and gets one complete, explained Junos configuration for it, checked against
what is already on the box. Then it stops.

Three profiles, decided by the owner on 2026-11-28:

| Profile | Site | WAN | LAN | What the wizard builds |
| --- | --- | --- | --- | --- |
| **P-SOHO** | Small office or home office, internet gateway | 1, static or DHCP | 1 subnet | Zones, the LAN DHCP server, source NAT to the WAN interface, an outbound policy, the default route |
| **P-BRANCH** | Branch office, internet gateway | 2 ISPs, each static or DHCP | 1 or 2 subnets | P-SOHO for each LAN, plus one zone and one source NAT rule per ISP, and failover between the ISPs decided by ISP reachability, not only by link state |
| **P-BRANCH-VPN** | P-BRANCH plus a site-to-site VPN to HQ | As P-BRANCH | As P-BRANCH | P-BRANCH plus a route-based IKEv2 VPN to HQ, one tunnel per ISP, so the VPN follows the ISP failover; and a reference configuration for the HQ side |

**Live commit is out of scope until gate G4.** Before G4 the wizard produces a proposal only: the
`set` commands, the Junos XML Spec 002 would load, the diff against the committed configuration, a
plain explanation of every statement ([ADR 0010](../adr/0010-usable-without-knowing-junos.md)) and a
checklist of what to verify after commit. It hands that proposal to Spec 002 as one change of kind
`site.setup`, and Spec 002 stops at `previewed`.

| Part | State |
| --- | --- |
| Profiles, inputs and validation (6.2, 6.3) | Specified, not built |
| Rendering per profile (6.4) | Specified, not built. Every statement's source and label are in section 10 |
| Brownfield and management-path checks (section 7) | Specified, not built |
| Local preview (6.7) | Specified, not built |
| Device preview | Spec 002 section 12; not built; its G3 status waits on D5 |
| Commit, post-commit checks (6.8) | G4, through Spec 002; not built |
| On a device | **Not run.** No statement in this spec has been committed by J-Wicket on any device |

## 2. Problem

### 2.1 The owner's request

On 2026-11-28 the owner asked for "a spec for a config wizard, something that will help the user
setup the SRX configuration as they desired", starting with three use cases: a SOHO internet
gateway with one LAN, one WAN, DHCP on the LAN side and source NAT for internet access; a branch
office internet gateway with one or two LAN subnets and dual internet, "with the necessary NAT
config and failover based on isp Reachability"; and that branch plus a site-to-site VPN. The owner
chose static and DHCP WAN addressing for the first version (PPPoE later) and accepted the design
decisions in section 5.

### 2.2 What J-Web 24.4 offers

| Need | J-Web 24.4 | Source |
| --- | --- | --- |
| Zones, interfaces, DHCP pool, default gateway in one flow | The Setup Wizard, **only on a factory-default device**: "As the device is running a factory default configuration, the J-Web Setup Wizard screen opens"; Standalone mode creates trust and untrust "even if these zones are not available in the factory default settings" | **verified**, [catalog W1](../catalog.md#w1-setup-wizard). The ledger marks its rows `out-of-scope` for J-Wicket: J-Wicket cannot run on a factory-default device, and on an installed device creating trust and untrust is a brownfield hazard (`GS-SETUP-ZONES`) |
| The same settings on an installed device | Separate pages: zones (`SPO-ZONES-ZONE-ADD`), DHCP server pools and groups (`NET-DHCPS-POOL-ADD`, `NET-DHCPS-GROUP-ADD`), source NAT (`NET-NATPOL-SNAT-ADD`), static routes (`NET-STATICRT-ADD`), security policies (`SPO-SECPOL-ADD`). No flow ties them together or checks that they agree | **verified** rows in the [parity ledger](../parity/jweb-24.4.csv) |
| Dual ISP, failover on reachability | RPM setup (`DA-RPM-SETUP`, `P4`). The ledger has **no row for IP monitoring**, the Junos feature that changes a route when a probe fails | Ledger; whether J-Web 24.4 has an IP-monitoring page anywhere is **unknown** (the J-Web 24.4 reference observation, [governance 4.12](../governance.md#412-proposed-additions)) |
| Site-to-site VPN | Create VPN > Site to Site (`NET-IPSEC-S2S-ADD`, `P4`; catalog W6), one tunnel, one gateway | **verified**, catalog W6 |

### 2.3 What goes wrong today

Each of these is a mistake an operator new to Junos makes, and the wizard's checks exist for it:

1. **The DHCP server answers nobody.** A LAN zone without the host-inbound service for DHCP drops
   the clients' requests (10.1).
2. **Internet works from the box but not from the LAN.** No source NAT rule, or a rule for the
   wrong zone pair (10.3).
3. **Failover that never fails over.** Two default routes with different preferences switch only
   when the link or next hop goes away; an upstream ISP outage with the link still up keeps the
   traffic on the dead ISP (10.4).
4. **Failover that flaps or strands sessions.** Sessions already open stay on the old ISP and its
   NAT address after the route changes (10.5).
5. **A VPN tied to one ISP.** One IKE gateway on the first ISP's interface: when that ISP fails,
   the tunnel goes with it (10.6).
6. **Cutting your own access.** Changing the interface, zone or route the operator's own session
   uses (Spec 002, 9.2).
7. **A pre-shared key in clear text** in a screenshot, a ticket or a log.

## 3. Users and jobs

| User | Job | What this spec gives them |
| --- | --- | --- |
| SE or partner setting up a lab or a pilot | "Give me a working branch config for this box in minutes, and show me exactly what it is." | A profile, the proposal, the explanation and the export |
| Administrator new to Junos | "I know my subnets and my ISPs; I don't know Junos." | Questions in network terms; every statement explained (ADR 0010) |
| Experienced Junos administrator | "Show me the `set` lines and the diff; I'll review and paste them myself." | The `set` export and the diff, before G4 the only way the proposal reaches the device |
| HQ firewall administrator | "What do I configure on my side for this branch's tunnels?" | The HQ reference configuration (6.7), never sent anywhere |
| Read-only or auditor class | "What would this change do?" | The local preview of a proposal someone shares with them; no device preview and no apply, since their class cannot enter configuration mode (Spec 002 section 12) |

## 4. Scope and non-scope

### 4.1 In scope

- The three profiles, IPv4 only, on a standalone SRX or vSRX where J-Wicket is already installed
  and running.
- WAN addressing: static (address, prefix length, gateway) or DHCP client.
- LAN: one subnet (P-SOHO) or one or two subnets (P-BRANCH, P-BRANCH-VPN), each on its own routed
  interface or VLAN unit, each its own zone or both in one zone (operator's choice, 6.2).
- A DHCP server per LAN subnet, with router, DNS servers and lease time.
- Source NAT to the egress interface's address, per ISP.
- One outbound security policy per LAN zone and ISP zone pair, and, with the VPN, the policies
  between the LAN zones and the VPN zone in both directions.
- Failover between two ISPs on reachability: probes out each ISP to targets the operator picks,
  and a route change when a probe fails (6.4, 10.4).
- A route-based IKEv2 VPN to one HQ peer address, one tunnel per ISP, with pre-shared-key
  authentication.
- Optional system basics the profiles need: host name, DNS servers, NTP servers.
- Outputs: `set` lines, Junos XML, the local diff, the explanation, the verification checklist,
  the HQ reference configuration.

### 4.2 Not in scope

| Not in scope | Why |
| --- | --- |
| A factory-default device, first boot, root password | J-Wicket is not installed there; J-Web's Setup Wizard or the console does this ([catalog W1](../catalog.md#w1-setup-wizard)) |
| Applying a profile before G4 | Governance: nothing writes to a firewall before G4 ([section 3](../governance.md#3-gates-g0-to-g5)) |
| Merging into an existing site configuration | Greenfield first (5, principle 2): the wizard refuses rather than merges (7.1). A brownfield mode is open question 7 |
| PPPoE, LTE, IPv6, DHCPv6 | Owner's choice for the first version (2.1); PPPoE is the next addition |
| Both ISPs carrying traffic at once (load sharing) | The owner chose failover; active/active is a later profile |
| Chassis cluster, MNHA, dual routing engines | Refused (7.8), as Spec 002 check 11 refuses them |
| Logical systems and tenant systems | Root scope only (7.9) |
| Dynamic routing (BGP or OSPF over the tunnels), more than one VPN peer, ADVPN, remote-access VPN | Later profiles |
| Certificates for IKE | Pre-shared key only in the first version; certificates need a PKI flow (`NET-IPSEC-CERT`) |
| Destination NAT, port forwarding, a DMZ | Later profiles; a destination NAT rule opens the site to the internet and needs its own review |
| Content Security, IDP, ATP, screens beyond the defaults section 10 names | Later; licences and signature downloads |
| Changing the management path: fxp0, `mgmt_junos`, `system services`, `system login`, J-Wicket's own listener and application statements | Never, at any gate (7.2; Spec 002 check 9) |

### 4.3 Parity ledger rows

The wizard is a new J-Wicket workflow, not one J-Web row. It writes what these rows write, so each
row's change kind, when it is specified, must agree with what the wizard renders:
`NET-IFACE-ADD` (`P2`), `NET-NATPOL-SNAT-ADD` (`P2`), `NET-STATICRT-ADD` (`P2`), `SPO-SECPOL-ADD`
(`P2`, Spec 003), `SPO-ZONES-ZONE-ADD` (`P3`), `NET-DHCPS-POOL-ADD` and `NET-DHCPS-GROUP-ADD`
(`P3`), `NET-DHCPC-ADD` (`P3`), `DA-BASIC-SYSID-EDIT` and `DA-BASIC-TIME-EDIT` (`P3`),
`DA-RPM-SETUP` (`P4`), `NET-IPSEC-S2S-ADD` (`P4`). The `GS-SETUP-*` rows stay `out-of-scope`. No
ledger row changes status with this Draft.

## 5. Principles

1. **Intent in, one proposal out.** The operator answers in network terms; the wizard owns the
   Junos. One profile run is one Spec 002 change, so it commits and rolls back as a whole.
2. **Greenfield first.** The wizard creates only names it owns and touches only interfaces that
   carry no configuration. Anything already there that it would have to change is a blocker that
   names what is in the way (7.1).
3. **Never cut the management path.** fxp0, `mgmt_junos`, the interface J-Wicket's listener binds
   and the interface the operator's own session arrives on are never offered as LAN or WAN (7.2).
4. **Explain every statement** in plain words, with its Junos source (ADR 0010): the proposal is
   reviewable by someone who does not know Junos.
5. **Every statement is sourced.** The renderer emits only statements section 10 lists with a
   label; a statement whose label is `unknown` is a blocker for G4 until its Q-WIZ test passes.
6. **Deterministic.** The same inputs and the same committed configuration always give the same
   proposal, byte for byte, so a reviewer can compare two exports.
7. **Secrets never leave as text.** The pre-shared key is entered once, never shown again, never
   logged, never exported in clear (13).
8. **Preview until G4.** Before G4 the code holds no write RPC (Spec 002 section 17); the wizard's
   only route to the device is the operator pasting the export.

## 6. Behaviour

### 6.1 Flow

```mermaid
flowchart TD
  A["Choose a profile: P-SOHO, P-BRANCH, P-BRANCH-VPN"] --> B["Read: interfaces, committed configuration,<br/>routes, facts (section 9)"]
  B --> C{"Platform and scope checks<br/>(standalone, root, not managed, 7.8 to 7.10)"}
  C -->|refused| X["Refused, with the reason"]
  C -->|ok| D["Inputs: ports, subnets, ISPs, probes, HQ peer (6.2)"]
  D --> E["Validation (6.3)"]
  E -->|errors| D
  E -->|ok| F["Render the proposal (6.4, 6.5)"]
  F --> G["Brownfield and management-path checks (7.1, 7.2)"]
  G -->|blocker| D
  G -->|ok| H["Local preview: set lines, XML, diff,<br/>explanation, checklist, HQ reference (6.7)"]
  H --> I{"Gate"}
  I -->|before G4| J["Export; stop. Device preview only if D5 allows it"]
  I -->|G4| K["Spec 002 change site.setup:<br/>lock, load, commit check, commit confirmed"]
  K --> L["Post-commit checks (6.8)"]
  L -->|pass| M["Operator confirms"]
  L -->|fail or no answer| N["Junos rolls back at the deadline"]
```

### 6.2 Inputs

Asked in this order, in network terms. Every field has the explanation ADR 0010 asks for, and the
Junos statement it becomes is shown beside it once rendered.

**Every profile**

| Input | Values | Default | Notes |
| --- | --- | --- | --- |
| Host name | Junos host-name characters | Unchanged | Optional; the lab gate and the installer already depend on it, so the wizard shows the current one and changes it only if asked |
| DNS servers | 1 to 3 IPv4 addresses | From a DHCP WAN if one is offered; otherwise required | Used by the box and handed to DHCP clients |
| NTP servers | 0 to 3 addresses or names | None | Optional |
| LAN subnet(s) | Network and prefix length, /30 to /16 | `192.168.1.0/24` for the first, `192.168.2.0/24` for the second | Private ranges suggested; a public range is a warning |
| LAN gateway address | An address in the subnet | The first usable address | The SRX's own address on that LAN |
| LAN port(s) | Interfaces the read shows as unconfigured (7.1) | None | fxp0 and the management-path interfaces are never listed (7.2) |
| LAN zone(s) | One zone per LAN subnet, or both subnets in one zone | One zone per subnet (`jw-lan1`, `jw-lan2`) | Two zones let a later policy separate them; one zone lets them talk with no policy (10.3) |
| DHCP server | On or off per LAN; range, lease time | On; the subnet minus the gateway and the first 9 addresses; 1 day | The range never includes the gateway address |
| Outbound policy | Permit all from LAN to internet, or permit only named applications | Permit all, with session-close logging | The narrower form uses Spec 003's application picker |

**WAN (P-SOHO once; P-BRANCH and P-BRANCH-VPN for ISP 1 and ISP 2)**

| Input | Values | Default | Notes |
| --- | --- | --- | --- |
| WAN port | An unconfigured interface | None | Never the LAN port, fxp0 or a management-path interface |
| Addressing | Static or DHCP client | DHCP | Static asks for address, prefix length and the ISP gateway |
| Role (P-BRANCH) | ISP 1 primary, ISP 2 backup | ISP 1 primary | Failover, not load sharing (4.2) |

**Failover (P-BRANCH, P-BRANCH-VPN)**

| Input | Values | Default | Notes |
| --- | --- | --- | --- |
| Probe targets per ISP | 1 or 2 IPv4 addresses, reached out that ISP only | None: the operator chooses | The ISP's own gateway proves only the first hop; a target beyond the ISP proves the path. The wizard suggests the ISP gateway plus one public anycast resolver the operator names, and says what each proves |
| Probe interval, loss threshold | Seconds; consecutive losses | Section 10.4 gives the values and their sources | Faster detection means more probe traffic and more risk of flapping |
| Return to ISP 1 | Automatic when ISP 1's probes recover | Automatic | Section 10.4 says what Junos does |

**VPN (P-BRANCH-VPN)**

| Input | Values | Default | Notes |
| --- | --- | --- | --- |
| HQ peer address | One IPv4 address | None | A name is not accepted: the IKE gateway needs an address or a dynamic peer, and dynamic HQ peers are not in scope |
| HQ prefixes | 1 to 8 IPv4 prefixes | None | Routed into the tunnel; must not overlap the LAN subnets |
| Pre-shared key | 16 to 128 printable characters, or "generate" | Generate (32 random characters) | Shown once, for the HQ administrator, then never again (13) |
| Tunnel per ISP | Always two tunnels, primary over ISP 1 | Fixed | One tunnel would die with its ISP (2.3, 5) |
| Local identity | The WAN address, or a hostname identity for a DHCP WAN | Per section 10.6 | A DHCP WAN's address can change; HQ must then match on identity, not address |

### 6.3 Validation

Each rule gives a message in network terms. **Errors** block rendering; **warnings** are shown and
kept in the proposal.

| ID | Rule | Kind |
| --- | --- | --- |
| V-01 | LAN subnets do not overlap each other, any WAN subnet, any HQ prefix, or any address the committed configuration already routes or assigns | Error |
| V-02 | The LAN gateway is inside its subnet and is not the network or broadcast address | Error |
| V-03 | The DHCP range is inside its subnet and excludes the gateway | Error |
| V-04 | Each chosen interface is unconfigured (7.1) and is not a management-path interface (7.2) | Error |
| V-05 | No interface is used twice (LAN and WAN, or both ISPs) | Error |
| V-06 | A static WAN's gateway is inside the WAN subnet | Error |
| V-07 | Probe targets are not inside a LAN subnet or an HQ prefix | Error |
| V-08 | The same probe target for both ISPs | Warning: "both probes test the same host; if it fails, both ISPs look down" |
| V-09 | A LAN subnet in public address space | Warning |
| V-10 | Both WANs on DHCP with failover | Warning until Q-WIZ-03 settles 10.4's DHCP case; at G4 a blocker if that test fails |
| V-11 | The HQ peer address equals a probe target | Warning: the VPN's own traffic then decides ISP health |
| V-12 | A pre-shared key shorter than 16 characters or found in a small built-in list of common keys | Error |
| V-13 | The device has no interface the read shows as unconfigured, or fewer than the profile needs | Error: names how many are needed and which are in use |

### 6.4 What each profile builds

The renderer builds configuration in fixed blocks, always in this order, and only from statements
section 10 lists. The exact statements, with their labels and sources, are in section 10; this
section says what each block is for.

| Block | P-SOHO | P-BRANCH | P-BRANCH-VPN | Purpose |
| --- | --- | --- | --- | --- |
| B1 System basics | if asked | if asked | if asked | Host name, DNS servers, NTP |
| B2 LAN interfaces | 1 | 1 or 2 | 1 or 2 | The SRX's address on each LAN |
| B3 WAN interfaces | 1 | 2 | 2 | Static address or DHCP client per ISP |
| B4 Zones | `jw-lan*`, `jw-wan1` | `jw-lan*`, `jw-isp1`, `jw-isp2` | as P-BRANCH, plus `jw-vpn` | Interfaces into zones, with only the host-inbound services each needs (10.1, 10.2) |
| B5 DHCP server | per LAN | per LAN | per LAN | Pool and group per LAN subnet (10.1) |
| B6 Source NAT | 1 rule set | 1 rule set per ISP | as P-BRANCH; no NAT into the tunnel | LAN to internet through the egress interface's address (10.3) |
| B7 Security policies | LAN to WAN | LAN to each ISP | as P-BRANCH, plus LAN to VPN and VPN to LAN | Outbound access; site-to-site traffic both ways (10.3, 10.6) |
| B8 Routing | default route (static WAN; a DHCP WAN installs its own) | default route per ISP, primary preferred | as P-BRANCH, plus HQ prefixes into the tunnels, primary preferred | Where traffic goes (10.4, 10.6) |
| B9 Reachability and failover | — | probes and the route change on failure | as P-BRANCH | Failover on ISP reachability (10.4) |
| B10 VPN | — | — | IKE proposal, policy, gateway per ISP; IPsec proposal, policy, VPN per ISP; two `st0` units; TCP MSS for the tunnel | Route-based tunnels that follow the ISP (10.6) |

Names: every object the wizard creates starts with `jw-` and the profile's short name, for example
`jw-isp1`, `jw-lan1-pool`, `jw-snat-isp1`, `jw-hq-isp2` (6.5). The wizard never creates `trust` or
`untrust`: those names belong to the factory default and to the operator (7.3).

### 6.5 Layout and ownership

- **Direct layout** by default: statements at their normal places, every name prefixed `jw-`. This
  is what an administrator reading `show configuration` expects, and what the explanation points to.
- **Group layout** (`[edit groups jw-site]` with `apply-groups jw-site`) as an option, so the whole
  site can be reviewed or removed as one group. It waits on the same evidence as the installer's
  group layout (Q-INST-04): whether every hierarchy here inherits as expected from a group,
  security policies and NAT rule ordering included, is **unknown** until Q-WIZ-01 records it.
- The change record (Spec 002 6.5) lists every element created, so removal (open question 6) has
  an exact inverse.

### 6.6 The change kind handed to Spec 002

| Field | Value |
| --- | --- |
| Kind | `site.setup`, one per profile run |
| Scope | Root only (Spec 002 check 4) |
| Hierarchy allowlist (check 9) | `interfaces <the chosen interfaces>` and `interfaces st0 unit <the two units>`; `security zones security-zone jw-*`; `security nat source rule-set jw-*`; `security policies from-zone jw-* to-zone jw-*`; `security ike` and `security ipsec` objects named `jw-*`; `security flow tcp-mss ipsec-vpn` (P-BRANCH-VPN); `routing-options static` routes the profile owns; `services rpm probe jw-*` and `services ip-monitoring policy jw-*`; `access address-assignment pool jw-*`; `system services dhcp-local-server group jw-*` (open question 1); `system host-name`, `system name-server`, `system ntp server` (B1 only, when asked) |
| Never written | `system login`, `system root-authentication`, `system services` other than the `dhcp-local-server` groups above, `system scripts`, `system extensions`, `system management-instance`, `routing-instances mgmt_junos`, fxp0, `lo0` filters, any interface not chosen in 6.2 |
| Risk flags | "Access path at risk" whenever B3, B4 or B8 changes anything the operator's own session could use (7.2); "Changes the default route" for B8; "Opens IKE to the internet" for B10 |
| Inverse | Delete exactly the created elements, in reverse block order (open question 6) |

The `system services dhcp-local-server` and `system` B1 entries conflict with Spec 002 check 9 as
written ("never `system services`"). This spec asks for a narrow exception (open question 1); until
the owner and security reviewer accept it, P-SOHO's DHCP block renders in the export only, marked
"apply by hand", and is left out of the Spec 002 change.

### 6.7 Outputs (local preview)

As Spec 003 section 6.6, plus:

- **The explanation**: for every block, what it does and why, in plain words, each sentence tied to
  its statements and its source in section 10.
- **The verification checklist**: the operational commands an administrator runs after commit to
  see the site work, and what a good result looks like (10.7), so the same checks can be run by
  hand before G4.
- **The HQ reference configuration** (P-BRANCH-VPN): the HQ side of both tunnels, for an HQ SRX, as
  text the HQ administrator reviews and applies themselves. It is never sent anywhere, carries the
  pre-shared key only as a placeholder, and says which values HQ must match (identities, proposals,
  prefixes).
- **The export**: `set` lines, Junos XML and the explanation as one text file. The pre-shared key
  appears in it only as a placeholder unless the operator asks for it once, at export time, after
  a warning (13).

### 6.8 After commit (G4)

Inside Spec 002's confirm window, before the operator can confirm, J-Wicket runs read-only checks
and shows each result (**proposed**; the RPCs are section 9's, added to the read allowlist by a
reviewed change):

| Check | Pass |
| --- | --- |
| Every created interface is up, with its address | Link up; static address present, or a DHCP lease bound |
| The default route | Present, through ISP 1 (P-BRANCH: ISP 1 preferred) |
| The DHCP server | Running on each LAN (a lease is not required: no client may be connected yet) |
| Probes (P-BRANCH) | Each ISP's probes report results, and ISP 1's pass |
| Tunnels (P-BRANCH-VPN) | The primary tunnel's IKE and IPsec security associations are up; the backup's state is shown, not required |

A failed check leaves the change unconfirmed and says what failed; the operator may still confirm
(their path to the box works) or let Junos roll back. The checks cannot prove the LAN side works:
the checklist (6.7) says what to test from a LAN client.

### 6.9 Endpoints and lifecycle

Proposed, mirroring Spec 003 section 6.8: `POST /api/wizard/site/drafts` (profile and inputs; returns
the proposal), `GET` and `PUT` on the draft, `POST .../preview` (device preview, if D5 allows),
`POST .../export`, and at G4 the hand-off to Spec 002's change endpoints. A draft holds the inputs,
never the pre-shared key in clear (13); it expires with the web session.

### 6.10 Audit

`site_wizard_draft` on create and on each render (user, source, profile, a hash of the inputs
without the key, the blocker count); `site_wizard_export`; and Spec 002's change records at G4.
Never the pre-shared key, never the full inputs.

## 7. Cases the design must handle

<!-- JUNOS-DEPENDENT: 7.1 to 7.10 are filled with the research below. -->

## 8. What this spec needs from other specs

## 9. Data sources

## 10. Junos semantics this feature depends on

## 11. What is verified, inferred and unknown, in one place

## 12. UI requirements

## 13. Security considerations

## 14. Acceptance tests

## 15. Qualification needed

## 16. Open questions

## Sources
