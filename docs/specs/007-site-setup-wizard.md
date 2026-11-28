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
| LAN port(s) | One routed interface per LAN subnet, from those the read shows as unconfigured (7.1), or the recognized factory-default LAN (7.3) | None | fxp0 and the management-path interfaces are never listed (7.2). Several switched ports behind one VLAN interface (the SRX300 factory layout) is open question 4: its statements are not yet verified |
| LAN zone(s) | One zone per LAN subnet, or both subnets in one zone | One zone per subnet (`jw-lan1`, `jw-lan2`) | Two zones let a later policy separate them; one zone lets them talk with no policy (10.3) |
| DHCP server | On or off per LAN; range, lease time | On; the subnet minus the gateway and the first 9 addresses; 1 day | The range never includes the gateway address |
| Outbound policy | Permit all from LAN to internet, or permit only named applications | Permit all | The narrower form uses Spec 003's application picker; logging follows Spec 003 (10.3) |

**WAN (P-SOHO once; P-BRANCH and P-BRANCH-VPN for ISP 1 and ISP 2)**

| Input | Values | Default | Notes |
| --- | --- | --- | --- |
| WAN port | An unconfigured interface | None | Never the LAN port, fxp0 or a management-path interface |
| Addressing | Static or DHCP client | DHCP | Static asks for address, prefix length and the ISP gateway |
| Role (P-BRANCH) | ISP 1 primary, ISP 2 backup | ISP 1 primary | Failover, not load sharing (4.2) |

**Failover (P-BRANCH, P-BRANCH-VPN)**

| Input | Values | Default | Notes |
| --- | --- | --- | --- |
| Failover method | **Reachability** (probes) when ISP 1 and ISP 2 are both static; **link only** when either is DHCP | Decided by the addressing, never chosen silently | A probe is forced out its ISP by a literal next-hop address, which a DHCP WAN does not have in advance (10.4). The proposal says, in words, which method it built and what that method cannot detect |
| Probe targets for ISP 1 | 1 or 2 IPv4 addresses | None: the operator chooses | The ISP gateway proves only the first hop; a target beyond the ISP proves the path. The wizard explains both and suggests one of each. ISP 2 gets its own probe too, shown on the Overview, so the operator knows the backup is usable before it is needed |
| Probe timing | Probes per test, interval, test interval, consecutive losses | 3 probes, 5 s apart, every 10 s, 3 consecutive losses (the values of Juniper's IP-monitoring example, 10.4) | About 30 s to detect a failure. Faster detection means more probe traffic and more flapping risk |
| Return to ISP 1 | When every ISP 1 probe reports reachable again | Automatic (Junos's behaviour, 10.4) | `no-preempt` (stay on ISP 2 until an operator moves back) is open question 5 |

**VPN (P-BRANCH-VPN)**

| Input | Values | Default | Notes |
| --- | --- | --- | --- |
| HQ peer addresses | 1 or 2 IPv4 addresses | None | **Two addresses** (recommended): one tunnel per ISP, each pinned to its ISP by a host route, both up at once. **One address**: the backup tunnel can only come up after a failover, because until then the route to HQ points at ISP 1 (10.6). Names are not accepted in the first version |
| HQ prefixes | 1 to 8 IPv4 prefixes | None | Routed into the tunnel; must not overlap the LAN subnets |
| Pre-shared key | 16 to 128 printable characters, or "generate" | Generate (32 random characters) | Shown once, for the HQ administrator, then never again (13) |
| Tunnel per ISP | Always two tunnels, primary over ISP 1 | Fixed | One tunnel would die with its ISP (2.3) |
| Local and remote identities | Hostname identities, one per tunnel | `<host-name>-isp1`, `<host-name>-isp2`; HQ `hq` | A DHCP WAN's address can change, so HQ matches on identity, not address (10.6) |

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
| V-10 | P-BRANCH or P-BRANCH-VPN with either WAN on DHCP | Warning: "failover will follow link and lease only; an ISP outage beyond the first hop will not switch to ISP 2". Q-WIZ-03 may lift it (10.4) |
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
| B8 Routing | default route (static WAN; a DHCP WAN installs its own) | static: one default route through ISP 1 and a less preferred one through ISP 2; DHCP: the client-installed routes, ISP 1 given the lower metric | as P-BRANCH, plus HQ prefixes into `st0.0`, with `st0.1` less preferred; with two HQ addresses, a host route to each through its ISP | Where traffic goes (10.4, 10.6) |
| B9 Reachability and failover | — | static WANs: an RPM test per ISP and an IP-monitoring policy that moves the default route to ISP 2 when ISP 1's test fails; DHCP: none (link only, V-10) | as P-BRANCH | Failover on ISP reachability (10.4) |
| B10 VPN | — | — | One IKE proposal and policy; one IKE gateway per ISP; one IPsec proposal and policy; one IPsec VPN per ISP bound to `st0.0` and `st0.1`; VPN monitoring; TCP MSS 1350 for tunnel traffic | Route-based tunnels that follow the ISP (10.6) |
| B11 Screens | basic untrust screen on the WAN zone | on each ISP zone | as P-BRANCH | Optional, on by default: the four protections section 10.7 names |

**Why one zone per ISP.** Both ISPs could share one zone, since `source-nat interface` uses
whichever interface the packet leaves by (10.3). But when a route change moves a session to an
egress interface in the **same** zone, Junos keeps the session and its NAT rule; with interface NAT
that can leave ISP 1's address on packets sent through ISP 2 (10.5). In separate zones the old
session is not kept, and new traffic is translated to ISP 2's address. So each ISP gets its own zone
(`jw-isp1`, `jw-isp2`), its own NAT rule set and its own policies.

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
| Hierarchy allowlist (check 9) | `interfaces <the chosen interfaces>` and `interfaces st0 unit <the two units>`; `security zones security-zone jw-*`; `security nat source rule-set jw-*`; `security policies from-zone jw-* to-zone jw-*`; `security ike` and `security ipsec` objects named `jw-*`; `security flow tcp-mss ipsec-vpn` (P-BRANCH-VPN); `routing-options static` routes the profile owns; `services rpm probe jw-*` and `services ip-monitoring policy jw-*`; `security screen ids-option jw-*` and its zone attachment; `access address-assignment pool jw-*`; `system services dhcp-local-server group jw-*` (open question 1); `system host-name`, `system name-server`, `system ntp server` (B1 only, when asked) |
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

### 7.1 Brownfield

Severities as Spec 003 section 7.1: **blocker** (no proposal until resolved), **warning** (shown;
export allowed), **info**.

| ID | Case | How it is detected | What the wizard does | Severity |
| --- | --- | --- | --- | --- |
| SW-01 | A chosen interface already has configuration (a unit, an address, a family) | Committed read of `[edit interfaces]` | Refused, naming what is there. The interface is not offered in 6.2 unless it is unconfigured or the recognized factory-default element (7.3) | blocker |
| SW-02 | A chosen interface is already in a zone | `[edit security zones]` | Refused, naming the zone | blocker |
| SW-03 | A `jw-` name the profile would create already exists | Every hierarchy in 6.6 | Refused: "a site from an earlier run exists"; changing it is open question 6 | blocker |
| SW-04 | A default route already exists | `[edit routing-options static]` and the route table (section 9) | P-SOHO with a static WAN, P-BRANCH: refused, naming the route and where it came from. A DHCP-installed default on an interface the wizard does not use: refused for the same reason | blocker |
| SW-05 | A NAT rule set already has the same from and to context | `[edit security nat source]` | Cannot happen for `jw-` zones (they are new); listed because Junos refuses two rule sets with the same contexts (10.3) | — |
| SW-06 | Address overlap with anything already assigned or routed | Interfaces' addresses, static routes, address-assignment pools | V-01 | blocker |
| SW-07 | `system services dhcp` (the legacy DHCP server) is configured | `[edit system services]` | Refused: Junos rejects legacy and extended DHCP together (10.1) | blocker |
| SW-08 | Existing `security ike` or `ipsec` objects | `[edit security ike]`, `[edit security ipsec]` | Info, listed; the wizard's objects are separate (`jw-`). An existing gateway on the same peer address and interface: blocker | info, or blocker |
| SW-09 | `st0` units in use | `[edit interfaces st0]` | The wizard takes the two lowest free units and says which | info |
| SW-10 | Group-owned or inherited configuration on any touched element | The `inherit`/`groups` read (ADR 0005) | Spec 002 check 6: refused, naming the group | blocker |
| SW-11 | Commits after the proposal was built | Spec 003 RC-07 (`basis_sha256`) | Rebuild required | blocker |

### 7.2 The management path

The wizard never offers, and refuses in its checks, any interface that carries the way into the box
(**proposed**; Spec 002 section 9.2 says why):

- `fxp0` and every interface in `routing-instances mgmt_junos`;
- the interface J-Wicket's listener binds (the settings' listen address, read from J-Wicket's own
  settings, not from the request);
- the interface on which the operator's own HTTP connection arrived (the route to their source
  address), and the interface NETCONF reaches the device on when J-Wicket is not on loopback;
- `lo0`.

On a box managed through a revenue port (an SRX300 without fxp0, reached on its LAN), the LAN
interface is the management path. The wizard then keeps that interface exactly as it is and builds
around it, or refuses the profile if the profile needs to change it. Every proposal that changes
routing carries "access path at risk" (6.6), because a new default route can change how replies
reach the operator.

### 7.3 Factory-default configuration

An SRX300 ships with a site configuration of its own: trust and untrust zones, `ge-0/0/0` and
`ge-0/0/7` in untrust as DHCP clients, `ge-0/0/1` to `ge-0/0/6` behind `irb.0` in trust as a DHCP
server, trust-to-trust and trust-to-untrust permit policies, source NAT to the untrust interface and
a basic screen on untrust (**verified**, [SRX300 factory default][srx300-fd]). Its LAN subnet is
given as `192.168.1.1/24` on that page and as `192.168.2.0/24` in Juniper's branch guided setup
([guided setup][gs-defaults]): which is right for a release is **unknown** (Q-WIZ-06).

A strictly greenfield wizard would refuse every port of a factory-default SRX300. So (**proposed**):

- J-Wicket recognizes the factory-default site elements by their shape (the zones, interfaces,
  policies, NAT rule and DHCP group listed above), never by name alone.
- The proposal may **replace** them: delete exactly the recognized elements and build the profile.
  The preview lists every deleted element, and the operator confirms the replacement by typing the
  host name, as for "access path at risk".
- Anything outside the recognized shape stays a blocker (7.1).
- If J-Wicket is reached through the factory LAN (7.2), the LAN is kept, not replaced.

Exactly which statements the factory default contains is **unknown** until Q-WIZ-06 records it per
release ("view it with `file show /etc/config/<file>`", [SRX300 factory default][srx300-fd]). A vSRX's
default (fxp0 as a DHCP client, web management on fxp0, two public name servers;
**verified**, [vSRX phone-home][vsrx-ph]) has no site configuration to replace. Its default zones,
policies and NAT are **unknown**.

### 7.4 DHCP WANs and failover

A probe is kept on its ISP by a next-hop address that must be a literal IPv4 address
(**verified**, YANG, 10.4). A DHCP WAN's gateway is learned at run time, so the wizard cannot render
a reachability probe for it. Juniper once documented IP monitoring on a DHCP interface; that page
now redirects elsewhere, so whether and how it works is **unknown** (Q-WIZ-03). Until then:

- both ISPs static: reachability failover (B9);
- either ISP on DHCP: link-only failover, V-10's warning, and the proposal's explanation says what
  will not be detected.

### 7.5 Sessions during failover

Failover changes routes, not sessions. What Junos does with an existing session whose route now
points at another egress interface (**verified**, [Feature Explorer 4807][fe-4807], introduced in
18.3R1 for the SRX300 line; the summary is a paraphrase, **inferred** in detail):

- same zone and the same NAT rule: the session is kept, with its translation;
- otherwise: the session is not kept, and a reroute that fails times the session out after
  `route-change-timeout`, 30 s by default (**verified**, [route-change-timeout][rct]).

So with one zone per ISP (6.4), long-lived sessions (SSH, VoIP calls, VPN clients) drop at
failover and their applications reconnect. The proposal says so. Whether a kept session's NAT
address could ever follow it to ISP 2 is **unknown** and moot with separate zones.

### 7.6 The VPN across failover

Two tunnels, one per ISP (`st0.0` over ISP 1, `st0.1` over ISP 2), each with its own IKE gateway
bound to its ISP's interface (**proposed**; Juniper's recommended dual-ISP VPN pattern is
**unknown**: no Juniper page the research could read gives one).

- **Two HQ addresses:** a host route to HQ address A through ISP 1 and to HQ address B through
  ISP 2 keeps each tunnel on its ISP, so both are up and the backup is ready (**inferred**).
- **One HQ address:** the route to it follows the default route, which points at ISP 1 until
  failover. The ISP 2 tunnel's packets would leave by ISP 1 with ISP 2's source address, so it is
  set to start on traffic, not immediately: traffic reaches `st0.1` only when `st0.0` is down, and
  after an ISP 1 failure the default route already points at ISP 2 (**inferred**). The cost: a
  slower VPN failover (the IKE negotiation happens then).
- Each tunnel uses VPN monitoring with `verify-path`, so `st0` comes up only when the peer answers
  and goes down when it stops (**verified** behaviour, [VPN monitoring][vpn-mon]). HQ prefixes route
  to `st0.0`, with `st0.1` less preferred. That `st0` going down removes the more preferred route
  is **inferred** (Q-WIZ-05).
- HQ must route the branch prefixes back through whichever tunnel is up; the HQ reference
  configuration (6.7) says how, and says HQ is the administrator's to apply.

### 7.7 Central management

Spec 002 check 10: on a device with `outbound-ssh` clients (Security Director, Security Director
Cloud), the proposal is shown with a warning that the manager may overwrite or flag it, and applying
it needs the recorded acknowledgement. A site the manager also defines is the manager's to change:
the wizard says so.

### 7.8 High availability

Chassis cluster, MNHA and dual routing engines: refused, as Spec 002 check 11 and the installers do.
A site profile on a cluster needs redundant Ethernet interfaces and is a later profile.

### 7.9 Logical and tenant systems

Root scope only. An operator whose login class is bound to a logical or tenant system is refused
(Spec 002 check 4).

### 7.10 Platform differences

| Platform | Difference | Effect |
| --- | --- | --- |
| SRX300 line | Factory default as 7.3; no `junos-ike` package, so IPsec runs under `kmd`, not `iked` (**verified**, [J-Web 25.4 IPsec global settings][jweb-ike-pkg]) | Whether every B10 statement behaves the same under `kmd` is **unknown** (Q-WIZ-05 runs on both) |
| vSRX | Interfaces as the hypervisor presents them; fxp0 as management | No factory site to replace |
| Releases with the 26.2R1 security model | DH groups 1, 2 and 5, IKE MD5 and SHA-1, IPsec HMAC-MD5-96 and HMAC-SHA-256-96, DES and 3DES, and the `basic`, `compatible` and `standard` proposal sets are absent from the 26.2R1 junos-es model, present through 25.4R1 (**verified** by YANG only; no release note found) | B10 uses none of them, so one rendering serves every release 23.2R1 onward |
| Releases before the `dhcp` rename | The DHCP client statement was `dhcp-client`; it is now `dhcp`, "no change in the functionality" (**verified**, [DHCP client on SRX][dhcp-client]) | Which release renamed it is **unknown**; the wizard renders `dhcp` and refuses releases older than the oldest Q-WIZ-01 cell |

## 8. What this spec needs from other specs

| From | What |
| --- | --- |
| [Spec 001](001-policy-inventory.md) | The committed-configuration read with group provenance, extended to interfaces, zones' interfaces, NAT, routing options, `services rpm` and `ip-monitoring`, `access address-assignment`, `system services dhcp-local-server`, `security ike` and `ipsec` (section 9). Each extension is a constant filter, never built from request input |
| [Spec 002](002-change-protocol.md) | The `site.setup` change kind (6.6); preview-only mode (section 12); check 9 extended for `dhcp-local-server` groups (open question 1); "access path at risk" (9.2); the confirm window holding until the 6.8 checks finish |
| [Spec 003](003-firewall-policy-builder.md) | The preview layout, the export and the brownfield severities; the application picker for the narrower outbound policy |
| [Spec 005](005-explain-junos-in-place.md) | The explanations of zones, host-inbound traffic, source NAT, security policies; new ones for RPM, IP monitoring, DHCP pools, IKE and IPsec, route-based VPNs |

## 9. Data sources

All committed reads; nothing here changes the device. Each new RPC is a reviewed addition to
`ALLOWED_RPCS` (CONTRIBUTING.md).

| Read | RPC | Used for | Status |
| --- | --- | --- | --- |
| Interfaces and their state | `get-interface-information` with `terse` (**proposed** addition) | Which interfaces exist, are up, carry addresses (6.2, 7.1, 7.2) | Reply format **unknown** (Q-REL-01) |
| Committed configuration, the hierarchies in 6.6 | `get-configuration` with `database="committed"`, `inherit`, `groups`, constant filters (Spec 001's path) | Brownfield and ownership checks (7.1, 7.3) | Spec 001's reader; the new filters are **proposed** |
| Default and host routes | `get-route-information` for `0.0.0.0/0` and the HQ addresses (**proposed** addition) | SW-04; the route to the operator's address (7.2) | **unknown** reply format (Q-REL-01) |
| Facts | `get-software-information`, `get-chassis-cluster-status` (allowed today) | Release, model, HA refusal (7.8, 7.10) | Allowed today |
| After commit (G4, 6.8) | `get-rpm-probe-results`, the DHCP server binding read, `get-ike-security-associations-information`, `get-security-associations-information` (names **unknown** until Q-REL-01 records them) | Post-commit checks | **proposed** |

## 10. Junos semantics this feature depends on

Every statement the renderer may emit is listed here with its label. Sources: Juniper documentation
(now served from networkingdocs.hpe.com) and the Juniper junos-es YANG models for 23.2R1 and
26.2R1 ([Juniper/yang][yang]). A YANG check proves that a path exists, its type and its default; it
does not prove behaviour, and hidden statements are absent from YANG.

### 10.1 LAN interface and DHCP server

```
set interfaces <lan-if> unit 0 family inet address <gateway>/<len>
set system services dhcp-local-server group jw-lan1 interface <lan-if>.0
set access address-assignment pool jw-lan1-pool family inet network <subnet>/<len>
set access address-assignment pool jw-lan1-pool family inet range jw-r1 low <first>
set access address-assignment pool jw-lan1-pool family inet range jw-r1 high <last>
set access address-assignment pool jw-lan1-pool family inet dhcp-attributes router <gateway>
set access address-assignment pool jw-lan1-pool family inet dhcp-attributes name-server <dns>
set access address-assignment pool jw-lan1-pool family inet dhcp-attributes maximum-lease-time <seconds>
set security zones security-zone jw-lan1 interfaces <lan-if>.0 host-inbound-traffic system-services dhcp
```

- The server, pool, range and `dhcp-attributes` statements: **verified** ([DHCP server on SRX][dhcp-server],
  its CLI quick configuration and step-by-step; YANG 23.2R1 and 26.2R1).
- The legacy `system services dhcp` server "is being deprecated" on SRX, its commands are hidden, and
  "A commit error is displayed if both legacy DHCPD and extended DHCP is configured simultaneously"
  (**verified**, [DHCP server on SRX][dhcp-server], [legacy and extended][dhcp-legacy]). It is still in
  the 26.2R1 model without a deprecated status; the wizard never uses it (SW-07).
- The pool must be in the same routing instance and logical system as the server group (**verified**,
  [legacy and extended][dhcp-legacy]). Both are in the root instance here.
- Host-inbound DHCP is configured per interface: "A DHCP server is configured only per interface", and
  "Inbound traffic destined to this device is dropped by default" (**verified**, [zones][zones]). The
  DHCP server example itself shows no host-inbound statement.
- With a DHCP WAN, `dhcp-attributes propagate-settings <wan-if>.0` hands the ISP's DNS servers to
  LAN clients instead of a fixed `name-server` (path **verified** in YANG; behaviour **inferred**).

### 10.2 WAN interface

```
set interfaces <wan-if> unit 0 family inet address <address>/<len>          (static)
set interfaces <wan-if> unit 0 family inet dhcp                             (DHCP)
set interfaces <wan-if> unit 0 family inet dhcp metric <n>                  (P-BRANCH, DHCP)
set security zones security-zone jw-isp1 interfaces <wan-if>.0 host-inbound-traffic system-services dhcp   (DHCP)
```

- `family inet dhcp` replaced `dhcp-client` with no change in function (**verified**,
  [DHCP client on SRX][dhcp-client]); only `dhcp` is in the junos-es models 17.4R1 to 26.2R1
  (**verified**, YANG). The rename's release is **unknown**.
- The DHCP client installs a default route: its `metric` is described as the "Client initiated
  default-route metric", 0 to 255, default 0 (**verified**, YANG). The route's preference and protocol
  are **unknown** (sources disagree; Q-WIZ-03). For two DHCP WANs the wizard gives ISP 1 the lower
  metric (**inferred** to prefer ISP 1 while both leases hold).
- Host-inbound DHCP on a DHCP client's interface: **inferred** from the "dropped by default" rule; no
  Juniper page read states it for the client (Q-WIZ-01).

### 10.3 Zones, source NAT and policies

```
set security zones security-zone jw-lan1 interfaces <lan-if>.0
set security nat source rule-set jw-snat-lan1-isp1 from zone jw-lan1
set security nat source rule-set jw-snat-lan1-isp1 to zone jw-isp1
set security nat source rule-set jw-snat-lan1-isp1 rule jw-r1 match source-address <lan-subnet>
set security nat source rule-set jw-snat-lan1-isp1 rule jw-r1 match destination-address 0.0.0.0/0
set security nat source rule-set jw-snat-lan1-isp1 rule jw-r1 then source-nat interface
set security policies from-zone jw-lan1 to-zone jw-isp1 policy jw-lan1-out match source-address any
set security policies from-zone jw-lan1 to-zone jw-isp1 policy jw-lan1-out match destination-address any
set security policies from-zone jw-lan1 to-zone jw-isp1 policy jw-lan1-out match application any
set security policies from-zone jw-lan1 to-zone jw-isp1 policy jw-lan1-out then permit
```

- NAT rule set, match and `then source-nat interface`: **verified** verbatim ([source NAT][nat-src]);
  the rule's YANG description is "Use egress interface address" (**verified**, YANG). "You cannot
  configure the same from and to contexts for different rule sets"; an interface match is more
  specific than a zone match (**verified**, [source NAT][nat-src]). The wizard matches the LAN subnet,
  not `0.0.0.0/0`, so only LAN traffic is translated (**proposed**).
- Zone-pair policies: **verified** verbatim ([security policies][secpol]), current in the 26.2R1 model.
  Evaluation order: "intra-zone (trust-to-trust), inter-zone (trust-to-untrust), then global"; and
  "Global policies without from-zone and to-zone information do not support VPN tunnels"
  (**verified**, [global policies][globpol]). The wizard writes zone-pair policies only. No newer
  policy syntax was found.
- Session logging on these policies is not rendered: its statement was not part of this research,
  and Spec 003 settles how J-Wicket renders policy logging.
- One LAN zone holding both subnets lets the two subnets talk without a policy (intra-zone traffic
  is permitted by default): **inferred**; the operator's choice in 6.2 says so.

### 10.4 Dual ISP: RPM and IP monitoring

```
set routing-options static route 0.0.0.0/0 next-hop <isp1-gw>
set routing-options static route 0.0.0.0/0 qualified-next-hop <isp2-gw> preference 10
set services rpm probe jw-isp1 test jw-t1 probe-type icmp-ping
set services rpm probe jw-isp1 test jw-t1 target address <target>
set services rpm probe jw-isp1 test jw-t1 probe-count 3
set services rpm probe jw-isp1 test jw-t1 probe-interval 5
set services rpm probe jw-isp1 test jw-t1 test-interval 10
set services rpm probe jw-isp1 test jw-t1 thresholds successive-loss 3
set services rpm probe jw-isp1 test jw-t1 next-hop <isp1-gw>
set services ip-monitoring policy jw-failover match rpm-probe jw-isp1
set services ip-monitoring policy jw-failover then preferred-route route 0.0.0.0/0 next-hop <isp2-gw>
```

- RPM and IP-monitoring statements: **verified**, Juniper's SRX example
  ([IP monitoring example][ipmon-ex]), and every path in YANG 23.2R1 and 26.2R1. The timing values
  are that example's.
- What IP monitoring does: it adds "a new static route that has a higher priority (lower preference)
  value" than the configured static route; "If any probe fails, the action is taken"; "All tests
  must fail for the RPM probe to be considered unreachable"; "Recovery is performed only when all RPM
  probes report the IP as reachable" (**verified**, [IP monitoring][ipmon]).
- `next-hop` under an RPM test sends the probe to that next hop, so the ISP 1 probe stays on ISP 1
  after failover (**verified**, [RPM next-hop][rpm-nh]); its type is a literal IPv4 address
  (**verified**, YANG), hence 7.4.
- `destination-interface` is documented for service-interface timestamping on M, MX and T only; the
  wizard does not use it (**verified**, [destination-interface][rpm-di]).
- On the SRX300, SRX320, SRX340, SRX1500, SRX4600 and vSRX, RPM does not support "Source address and
  destination port and next-hop" together (**verified**, [RPM limits][rpm-lim]): the wizard uses
  ICMP with `next-hop` only.
- The two static default routes: `qualified-next-hop` with a preference keeps ISP 2's route as the
  backup when ISP 1's next hop is unreachable (**verified**, [qualified-next-hop][qnh]); it alone does
  not detect an upstream failure (**verified**, same page; BFD detects next-hop liveness only and
  needs the ISP to run it, [BFD for static routes][bfd]).
- Whether ICMP echo replies to the probes need any host-inbound service on the ISP zone: **unknown**
  (Q-WIZ-02); the wizard adds none.

### 10.5 Sessions and NAT after a reroute

**Verified** in 7.5: [Feature Explorer 4807][fe-4807] and [route-change-timeout][rct]. The wizard
leaves `route-change-timeout` at its default (30 s).

### 10.6 Route-based IKEv2 VPN, one tunnel per ISP

```
set interfaces st0 unit 0 family inet
set interfaces st0 unit 1 family inet
set security zones security-zone jw-vpn interfaces st0.0
set security zones security-zone jw-vpn interfaces st0.1
set security zones security-zone jw-isp1 interfaces <wan1-if>.0 host-inbound-traffic system-services ike
set security zones security-zone jw-isp2 interfaces <wan2-if>.0 host-inbound-traffic system-services ike
set security ike proposal jw-ike authentication-method pre-shared-keys
set security ike proposal jw-ike dh-group group19
set security ike proposal jw-ike authentication-algorithm sha-256
set security ike proposal jw-ike encryption-algorithm aes-256-cbc
set security ike policy jw-ike-pol proposals jw-ike
set security ike policy jw-ike-pol pre-shared-key ascii-text <key>
set security ike gateway jw-hq-isp1 ike-policy jw-ike-pol
set security ike gateway jw-hq-isp1 address <hq-a>
set security ike gateway jw-hq-isp1 external-interface <wan1-if>.0
set security ike gateway jw-hq-isp1 local-identity hostname <host>-isp1
set security ike gateway jw-hq-isp1 remote-identity hostname hq
set security ike gateway jw-hq-isp1 version v2-only
  (the same six lines for jw-hq-isp2 with <hq-b or hq-a>, <wan2-if>.0, <host>-isp2)
set security ipsec proposal jw-esp protocol esp
set security ipsec proposal jw-esp encryption-algorithm aes-256-gcm
set security ipsec policy jw-esp-pol proposals jw-esp
set security ipsec vpn jw-hq-isp1 bind-interface st0.0
set security ipsec vpn jw-hq-isp1 ike gateway jw-hq-isp1
set security ipsec vpn jw-hq-isp1 ike ipsec-policy jw-esp-pol
set security ipsec vpn jw-hq-isp1 vpn-monitor verify-path
set security ipsec vpn jw-hq-isp1 establish-tunnels immediately
  (jw-hq-isp2 on st0.1; establish-tunnels on-traffic with one HQ address, immediately with two)
set routing-options static route <hq-prefix> next-hop st0.0
set routing-options static route <hq-prefix> qualified-next-hop st0.1 preference 10
set routing-options static route <hq-a>/32 next-hop <isp1-gw>          (two HQ addresses)
set routing-options static route <hq-b>/32 next-hop <isp2-gw>          (two HQ addresses)
set security policies from-zone jw-lan1 to-zone jw-vpn policy jw-lan1-hq ...
set security policies from-zone jw-vpn to-zone jw-lan1 policy jw-hq-lan1 ...
set security flow tcp-mss ipsec-vpn mss 1350
```

- The route-based IKEv2 structure (`version v2-only`, `bind-interface st0.0`, host-inbound `ike`,
  `static route … next-hop st0.0`, `st0` in its own zone): **verified**
  ([IKEv2 VPN][ikev2]). Hostname identities and `establish-tunnels immediately`: **verified**
  ([branch guided setup, VPN][gs-vpn]; that example is IKEv1).
- Defaults that matter: IKE `version` defaults to **v1-only**, `establish-tunnels` to `on-traffic`
  (**verified**, YANG); so the wizard sets both explicitly.
- Algorithms: group19, SHA-256, AES-256-CBC for IKE and AES-256-GCM for ESP all exist in 23.2R1 and
  26.2R1 (**verified**, YANG) and avoid everything 26.2R1 removes (7.10). Juniper's own IKEv2
  example uses group2 and SHA-1, which no longer commit on 26.2R1 (**verified**, YANG).
- `vpn-monitor` with `verify-path`: "Junos OS activates st0 interface only when it receives a
  response from the peer", and the tunnel is brought down and renegotiated when ICMP replies stop
  (**verified**, [VPN monitoring][vpn-mon]). HQ must answer the monitor's ICMP (**inferred**).
- A static route with two next hops of different preference over two `st0` units: **inferred** from
  [qualified-next-hop][qnh]; whether a down `st0` removes its route: **inferred** (Q-WIZ-05).
- TCP MSS 1350: "We recommend a value of 1350 as the starting point" (**verified**,
  [route-based VPNs][rbvpn]).
- The pre-shared key is stored and shown as a `$9$` string marked `## SECRET-DATA` (**verified**,
  [branch guided setup, VPN][gs-vpn]). How strong that encoding is: **unknown**; the wizard treats
  it as reversible (13).
- `iked` (the `junos-ike` package) versus `kmd`: the SRX300 line runs `kmd` (7.10).

### 10.7 System basics and screens

```
set system host-name <name>
set system name-server <dns>
set system ntp server <ntp>
set security screen ids-option jw-untrust-screen icmp ping-death
set security screen ids-option jw-untrust-screen ip source-route-option
set security screen ids-option jw-untrust-screen ip tear-drop
set security screen ids-option jw-untrust-screen tcp land
set security zones security-zone jw-isp1 screen jw-untrust-screen
```

- Paths **verified** in YANG 26.2R1; the screen and its attachment as in Juniper's
  [branch guided setup][gs-vpn]. `system name-server` sets the device's own resolver only; LAN clients
  get DNS from the pool (10.1) (**verified**, YANG descriptions).
- `system ntp boot-server` is deprecated (**verified**, YANG); the wizard never uses it.

The verification checklist (6.7) lists, per block, the operational command an administrator runs
and what a good result looks like; the exact command names and outputs are recorded by Q-WIZ-01
to Q-WIZ-05 before they are shown as fact.

## 11. What is verified, inferred and unknown, in one place

| Claim | Status | Settled by |
| --- | --- | --- |
| The DHCP server, pool, NAT, zone and policy statements of 10.1 to 10.3 | **verified** (docs and YANG) | Q-WIZ-01 commits them per cell |
| Host-inbound DHCP per interface on the LAN | **verified** | Q-WIZ-01 |
| Host-inbound DHCP on a DHCP client's interface | **inferred** | Q-WIZ-01 |
| The DHCP client's default route preference | **unknown** | Q-WIZ-03 |
| RPM and IP-monitoring statements and behaviour | **verified** | Q-WIZ-02 measures it |
| Reachability failover with a DHCP WAN | **unknown** | Q-WIZ-03 |
| Probe replies need no host-inbound service | **unknown** | Q-WIZ-02 |
| Sessions after a reroute across zones | **verified** (Feature Explorer; detail inferred) | Q-WIZ-04 |
| IKEv2 statements, defaults and algorithms | **verified** (docs and YANG) | Q-WIZ-05 |
| Two-tunnel failover by route preference and VPN monitoring | **inferred**; Juniper's recommended pattern **unknown** | Q-WIZ-05 |
| One HQ address: the backup tunnel comes up after failover on traffic | **inferred** | Q-WIZ-05 |
| SRX300 factory-default contents per release | **verified** in outline; exact statements and LAN subnet **unknown** | Q-WIZ-06 |
| Group layout inherits correctly for these hierarchies | **unknown** | Q-WIZ-01 (and Q-INST-04) |
| The 26.2R1 algorithm removals | **verified** by YANG only | Q-WIZ-05 on a 26.2 cell, when one exists |

## 12. UI requirements

- **Choose a profile** with a one-line picture of each (LAN, ISPs, HQ), and what the profile needs:
  ports, addresses, a second ISP, an HQ peer.
- **One page per input group** (6.2), each field with its plain explanation and, once rendered, the
  statement it becomes (ADR 0010). Ports are offered from the read, marked "in use" with what uses
  them, never fxp0 or the management path.
- **A site diagram** that updates as the operator answers: LAN subnets, the SRX, each ISP with its
  failover method in words ("switches when probes to 192.0.2.53 through ISP 1 fail"), the tunnels.
- **The proposal** as Spec 003's preview: blocks B1 to B11 collapsible, each with its explanation;
  the diff; the brownfield results by severity; the risk flags. Replacing factory-default elements
  (7.3) is a separate, red list.
- **The pre-shared key** field never echoes; "generate" shows the key once with a copy button and
  the warning that it will not be shown again.
- **Export** as text, with the key as a placeholder unless the operator asks for it once (13).
- **The HQ reference** in its own tab, marked "for the HQ administrator; J-Wicket does not apply it".
- Read-only classes see a shared proposal with no device preview and no apply, and are told why.

## 13. Security considerations

- **No device writes before G4.** The code before G4 holds no write RPC (Spec 002 section 17).
- **Scope of writes at G4.** The hierarchy allowlist in 6.6; never `system login`, other `system
  services`, `system scripts`, `system extensions`, fxp0, `mgmt_junos` or `lo0` filters. The
  `dhcp-local-server` exception is the owner's and security reviewer's decision (open question 1).
- **Attack surface added to the device.** IKE (UDP 500 and 4500) answered on each ISP interface;
  DHCP answered on the LAN and the DHCP client on the WAN. Nothing else is opened on an ISP zone: no
  ping, no SSH, no web management, and never J-Wicket's listener. The proposal lists every
  host-inbound service it adds, per interface.
- **Outbound policy.** "Permit all to the internet" is the SOHO default the operator expects; the
  proposal says it permits every application and offers the narrower form.
- **The pre-shared key.** Entered once; held only in the draft in server memory, never on disk,
  never in the audit trail, the diagnostic log, the export (unless asked once) or the HQ reference.
  Junos stores it as `$9$`, which J-Wicket treats as reversible: anyone with `view-configuration`
  secret access can recover it (**inferred**). Generated keys use the operating system's
  cryptographic random source.
- **Device preview** loads the key into the operator's private copy; whether that may happen at G3
  is part of D5.
- **Probe targets** are sent ICMP every 10 s for the life of the site; the proposal names them so
  the operator picks targets they may probe.
- **Central management and HA** refusals and acknowledgements as section 7.

## 14. Acceptance tests

Fixtures needed: committed configurations (synthetic until Q-REL-01) for a clean vSRX, a
factory-default SRX300 (7.3), a box with each SW-01 to SW-10 case, a centrally managed box, a
cluster; interface and route reads for each.

| ID | Criterion |
| --- | --- |
| AC-007-01 | Each profile renders, from the same inputs and configuration, byte-identical output twice (principle 6) |
| AC-007-02 | Every rendered statement is in section 10's lists; a test fails on any other statement |
| AC-007-03 | V-01 to V-13 each produce their message on a crafted input, and only on it |
| AC-007-04 | SW-01 to SW-11 each produce their severity on the matching fixture |
| AC-007-05 | fxp0, `mgmt_junos` interfaces, the listener's interface and the request's arrival interface are never offered and are refused if posted |
| AC-007-06 | The factory-default fixture yields a "replace" proposal listing exactly the recognized elements; one extra statement in the fixture turns it into a blocker |
| AC-007-07 | P-BRANCH with both static WANs renders B9; with either DHCP renders no RPM or IP monitoring and carries V-10 |
| AC-007-08 | P-BRANCH-VPN with two HQ addresses renders both host routes and `establish-tunnels immediately` twice; with one address, no host routes and `on-traffic` on the ISP 2 tunnel |
| AC-007-09 | The pre-shared key appears in no response after the one that generated it, no log line, no audit record, no export without the explicit request; a test scans all of them for the key |
| AC-007-10 | Before G4, no code path sends anything but the reads of section 9 (and, if D5 allows, Spec 002's preview RPCs) |
| AC-007-11 | The `site.setup` change touches only 6.6's allowlist; a renderer change that writes outside it fails the test |
| AC-007-12 | The browser check: each profile's pages, the diagram, the proposal, the export and the HQ tab, as `admin` and as a read-only class, with no console errors or CSP violations |

## 15. Qualification needed

Proposed in [governance 4.12](../governance.md#412-proposed-additions); the owner decides whether
each becomes a test (D10, D23). Each applies the rendered export by hand on a lab device before G4
(the owner's lab procedure), and through Spec 002 at G4.

| Test | What it settles |
| --- | --- |
| Q-WIZ-01 | P-SOHO, static and DHCP WAN, on a lab vSRX and an SRX300-class box: commits, a LAN client gets a lease and reaches the internet through NAT; host-inbound needs (10.1, 10.2); the group layout |
| Q-WIZ-02 | P-BRANCH, both static: failover when ISP 1's upstream (not its link) fails, the time it takes, recovery, and no flapping at the default timing |
| Q-WIZ-03 | DHCP WANs: the DHCP default route's preference; whether reachability failover can work with a DHCP WAN |
| Q-WIZ-04 | Sessions and NAT across failover, per 7.5 |
| Q-WIZ-05 | P-BRANCH-VPN against an HQ lab SRX, with one and with two HQ addresses, under `iked` and under `kmd`: tunnels, routes and failover |
| Q-WIZ-06 | The factory-default site configuration of each SRX300-class model and release in the lab, recorded as evidence |

## 16. Open questions

1. **`system services dhcp-local-server` and Spec 002 check 9.** Check 9 refuses all of `system
   services`. Allow writes to `dhcp-local-server group jw-*` only (proposed), or keep P-SOHO's DHCP
   server as "apply by hand"? Owner with the security reviewer (D23).
2. **Device preview with a pre-shared key** (part of D5): may a key be loaded into a private copy
   at G3?
3. **The factory-default replacement** (7.3): accept the "replace recognized elements" design, or
   require an operator to clear the factory site by hand first?
4. **Switched LANs** (several ports behind one VLAN interface, the SRX300 factory layout): add to
   the first version once its statements are verified, or later?
5. **Failback**: automatic when ISP 1 recovers (Junos's default, proposed), or `no-preempt`?
6. **Changing or removing a site**: the first version only creates. A later "edit site" and
   "remove site" (the inverse in 6.6) need their own brownfield rules.
7. **A brownfield mode** that merges into an existing site (for example, add a second ISP to a
   working SOHO) instead of refusing.
8. **The next profiles**: PPPoE WANs (owner, 2.1), load sharing across ISPs, a DMZ with destination
   NAT, a cluster pair.

## Sources

[srx300-fd]: https://networkingdocs.hpe.com/documentation/us/en/hardware/srx300/topics/topic-map/srx300-configuring-junos.html
[gs-defaults]: https://networkingdocs.hpe.com/documentation/us/en/software/guided-setup/branch-srx-gs/topics/topic-map/step-1-p1-verify_defaults.html
[vsrx-ph]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/junos-install-upgrade/topics/task/phone-home-client-deploying-vsrx.html
[dhcp-server]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/dhcp/topics/topic-map/dhcp-server-configuration.html
[dhcp-legacy]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/dhcp/topics/topic-map/dhcp-legacy-and-extended.html
[dhcp-client]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/dhcp/topics/topic-map/dhcp-client-security-devices.html
[zones]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/security-policies/topics/topic-map/security-zone-configuration.html
[nat-src]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/nat/topics/topic-map/nat-source.html
[secpol]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/security-policies/topics/topic-map/security-policy-configuration.html
[globpol]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/security-policies/topics/topic-map/security-global-policies.html
[ipmon-ex]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/network-mgmt/topics/example/ip-monitoring-security-configuring.html
[ipmon]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/network-mgmt/topics/concept/ip-monitoring-security-understanding.html
[rpm-nh]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/statement/next-hop-edit-services-rpm.html
[rpm-di]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/statement/destination-interface-edit-services.html
[rpm-lim]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/flow-monitoring/network-mgmt/topics/topic-map/real-time-performance-monitoring.html
[qnh]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/statement/qualified-next-hop-edit-routing-options.html
[bfd]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/static-routing/topics/topic-map/bfd-static-routes.html
[fe-4807]: https://apps.juniper.net/feature-explorer/feature/4807
[rct]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/cli-reference/topics/ref/statement/security-edit-route-change-timeout.html
[ikev2]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/vpn-ipsec/topics/topic-map/security-vpns-for-ikev2.html
[gs-vpn]: https://networkingdocs.hpe.com/documentation/us/en/software/guided-setup/branch-srx-gs/topics/topic-map/step-2-p1-add-ipsec-vpn.html
[vpn-mon]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/vpn-ipsec/topics/topic-map/security-vpn-monitoring-methods.html
[rbvpn]: https://networkingdocs.hpe.com/documentation/us/en/software/junos/vpn-ipsec/topics/topic-map/security-route-based-ipsec-vpns.html
[jweb-ike-pkg]: https://networkingdocs.hpe.com/documentation/us/en/software/jweb-srx25.4/jweb-srx/topics/concept/j-web-security-ipsec-vpn-global-settings.html
[yang]: https://github.com/Juniper/yang

- Juniper documentation pages above, read 2026-11-28 (juniper.net documentation now redirects to
  networkingdocs.hpe.com).
- Juniper junos-es YANG configuration models 23.2R1, 24.4R1, 25.2R1, 25.4R1 and 26.2R1
  ([Juniper/yang][yang]), checked 2026-11-28 for every path in section 10.
