# Solo Maintainer Development Profile

**Status: Proposed, 2026-12-24 UTC.** Owner review requested. This document
organizes the existing J-Wicket lab and release lanes for a solo maintainer.
It creates no new approval authority, gate waiver, deployment permission or
release type. The [governance roadmap](governance.md) and
[ADR 0017](adr/0017-sole-maintainer-interim.md) remain authoritative, including
their stated proposal and acceptance status.

## 1. Purpose and scope

J-Wicket can make progress before a second human maintainer, security reviewer
or qualification lab owner is available. The evidence required to develop a
feature on a disposable system differs from the evidence needed to distribute
a read-only alpha on a named lab setup or support a customer on real hardware.

This profile helps the owner choose the right lane, record evidence and
decisions, and track work that must be completed later. It keeps three
questions separate:

- **May this change merge?** Apply the repository's review and CI requirements,
  including the existing roles and sole-maintainer interim where applicable.
- **May this specific build be used in this specific lab?** Apply the lab plan,
  the access and safety controls, and the owner's scoped authorization.
- **What can we claim about the build?** Use the evidence labels below and the
  existing Alpha Exit process, gate log and qualification matrix.

A yes to one question does not answer the other two. In particular, merging a
pull request or publishing a prerelease does not authorize a device change.

## 2. Phase and scope

| Phase | Permitted scope | Review and evidence | What remains unproven |
| --- | --- | --- | --- |
| DEV | Local fixture work and separately authorized lab experiments on disposable equipment or owner-approved lab hardware. | Accepted design where required, relevant fixture tests, exact local build, written lab plan and restoration evidence when a device is used. Existing CI and review rules apply to merges. | Device qualification, distribution and production readiness. |
| Pre-alpha | An existing unsupported `.dev<N>` lab prerelease, evaluated only within the authorized lab scope. This is not a new tag form. | Owner's release decision, green required checks on the exact commit, reproducible artifacts, existing provenance and private access controls. Record which device tests have and have not run. | Alpha Exit, qualification on other releases and platform cells, production support. |
| Read-only alpha | Named testers, one explicitly named standalone platform, exact Junos version and access profile, lab equipment only. | All existing Alpha Exit requirements, evidence tied to the exact verified artifact, owner's recorded decision, review under the sole-maintainer interim where applicable. | G1–G5, certification, HA installation, wider trust profiles or J-Wicket configuration writes. |
| Release candidate / production | Only a separately approved phase, with actual product and supported platform scope established by the governance roadmap. | Existing gate criteria, independent human sign-offs where required, certified evidence and applicable signing and support requirements. This profile creates no RC tag or publication path. | Anything not demonstrated for the precise release and platform; no carry-forward of a lab-only exception. |

The dev and pre-alpha labels describe readiness; they do not add a release
workflow or reduce current release requirements. The distinction between a
local lab artifact and a distributed prerelease is important: governance
[section 3.4](governance.md#34-labdev-read-only-alpha-and-production) permits
a local experiment without a published signature, but the distributed
artifact must meet [Spec 006](specs/006-installation.md#11-release-workflow).

## 3. Review and decision process

Use [governance section 1](governance.md#1-decision-rights) and
[section 2.6](governance.md#26-interim-sole-maintainer) to identify who
must review and who can decide.

1. Record the intended lane, exact PR head, spec and acceptance criteria,
   affected controls, and exclusions. If an owner or independent reviewer
   decision is required, identify it before the work advances.
2. Attach an independent technical review where available. Record the
   reviewer's identity or tool, the revision reviewed, findings, tests,
   disagreements and their dispositions. An agent's analysis is review input,
   not a human approval. The owner may self-review only to the extent that
   ADR 0017 already permits.
3. Review required CI results for the exact revision. Rerun applicable checks
   if the revision changes. A failed required check remains a blocker; classify
   a skipped or unrun check honestly.
4. Obtain and record the owner's decision through the existing repository
   process. Follow all current merge controls. For security-relevant
   self-reviewed changes, include a dated note in the pull request stating
   what was checked against [SECURITY.md](../SECURITY.md) and the threat
   model, and append the change to the section 2.6 review queue.
5. For a lab use or release decision, make a separate record covering the
   artifact, named testers, intended system, preconditions, rollback, exclusions
   and evidence. Neither a technical review nor a self-review can provide
   independent human gate sign-off.

Do not use this profile to manufacture a second reviewer, impersonate the
owner, change branch or tag protection, or bypass platform or repository
approval requirements. The appointment of another active contributor or
reviewer ends the corresponding interim provision under ADR 0017.

## 4. Evidence and deferred qualification

Use the existing [evidence rules](governance.md#6-evidence-rules). Record the
method, exact build, environment, observations and result, with secrets
redacted and the redaction described. Preserve failed, inconclusive and
not-run tests. Evidence directories are never edited after merge; record
corrections as dated notes beside them.

| Evidence label | Meaning |
| --- | --- |
| Fixture result | A test performed without a real device. It demonstrates only the exercised code behavior. |
| Lab observation | A recorded real-device result, limited to the tested build, device and conditions. |
| Owner-verified | The owner has checked the evidence against the written method and criterion in the interim. Never certified. |
| Certified / qualified | The lab owner has certified the evidence, and the existing cell or gate requirements are met as applicable. |

Where the existing lanes explicitly allow later non-security qualification,
record the work as deferred, not as an exception to the acceptance criterion.
For standalone Alpha Exit, section 3.4 leaves the three-release reply matrix,
broad performance testing and HA qualification in their existing gates. The alpha
must still pass every existing Alpha Exit requirement, and unsupported HA
installation remains excluded. A missing or failed safety requirement is not
a deferral candidate.

Every proposed deferral record must name the existing permission, the
criterion, current result, reason, residual risk, restricted scope, responsible
owner, review-by date and closure evidence. The scope may only narrow the
existing lane. At expiry, stop relying on the deferral for new lab or release
decisions; the owner reviews it through the existing approval process. Never
promote an expired decision by default.

### Deferral record (copy into the relevant evidence or decision PR)

| Field | Entry |
| --- | --- |
| Record ID / status | `<ID>` / proposed, approved for lab scope, closed or expired |
| Lane / exact build | `<DEV / pre-alpha / read-only alpha>`, commit and artifact digest |
| Existing permission | Link to the governing decision that permits this deferral |
| Criterion / observed result | Test or AC ID; pass, fail, partial, inconclusive or not run; evidence link |
| Rationale / residual risk | What remains unknown and what could go wrong |
| Scope and exclusions | Named lab setup, testers, access, topology, permitted actions |
| Required controls | Evidence that applicable safety, integrity, CI and approval requirements still hold |
| Owner decision | Identity, date, link to actual decision; blank until given |
| Review-by date | Date to revisit or expire the record |
| Closure / owner | Responsible person, required test, evidence and gate that remains open |

## 5. Controls that the profile cannot waive

- Required CI, verification, release integrity, provenance, owner-controlled
  tagging and release approvals; keep the existing immutable release and
  checksum-record process.
- Junos per-operator authentication, authorization, read RPC allowlist, input
  validation, file trust, resource bounds, credential handling and audit rules.
- Veriexec enforcing, private verified management TLS, access isolation, and
  existing installer refusals. No public or revenue-zone listener is authorized
  here.
- Written lab plan, endpoint identity verification, explicit authorization,
  device safety and restoration checks. Follow the plan's abort criteria.
  Installer writes remain limited to the already specified, gated installer
  procedure, including confirmed commits and rollback. A separate native Junos
  experiment is not an application write authorization.
- Independent human and certified qualification requirements for G1–G5 and
  the prohibition on J-Wicket configuration writes before G4. Do not move
  gate status, platform qualification or acceptance criteria without the
  required evidence and decisions.
- Existing security and review requirements, including the private reporting
  process in [SECURITY.md](../SECURITY.md), and applicable platform safety
  restrictions. A repository decision cannot waive external safety
  restrictions or authorize a blocked action.

No approval to use a different phase substitutes for these controls.

## 6. Promotion record (copy for each candidate)

Record a new decision for each candidate or materially different setup. Use
the existing [release records](releases/README.md) and
[Alpha Exit template](releases/alpha-exit-template.md) where applicable; this
checklist supplements those records rather than replacing them.

- Candidate commit, tag if applicable, payload and asset SHA-256, release
  verification method and evidence.
- Requested lane and specific action; existing authority for that action.
- Exact platform model, Junos release, topology, access/authentication profile,
  installer path, and named testers; exclusions.
- Accepted specs and acceptance IDs, exact-head CI, technical-review summary
  and owner decision link.
- Required controls and lab plan, baseline, safety stop and restoration results.
- Test results by relevant criterion, evidence links and evidence level.
- Any valid non-security deferral IDs, current risk, review-by date, and the
  criteria and gates that remain open.
- Decision: proceed within the named existing lane, hold, or reject.
  Record dated owner approval and separate human role sign-offs where required.
  Record the lab-only, unsupported claim and link the evidence and known
  limitations in the release notes (via `tools/release_record.py alpha-exit`
  for Alpha Exit records) when required.

Approval is scoped to the named candidate and setup. Re-evaluate after a build,
platform, topology or trust change. A new release does not inherit Alpha Exit,
and a successful Alpha Exit does not pass G1 or qualify a platform.

## 7. Existing examples and review

The [dev6 owner-only standalone alpha decision](evidence/2026-12-09-dev6-standalone-alpha-decision.md)
and [dev7 SRX4100 Alpha Exit record](releases/v0.1.0.dev7.alpha-exit.md)
illustrate separate, scoped owner decisions. They are not blanket approval
for subsequent builds or configurations.

Review this proposal when the owner changes the maintainer or reviewer roles,
when a candidate cannot meet required controls, and before defining a release
candidate or moving any formal gate. Revisit deferred criteria when their
review-by dates arrive. A new proposal that changes decision rights or gate
criteria must follow the existing ADR and governance review process; this
document does not grant that authority.
