# ADR 0017: Sole-maintainer interim: pre-releases and alpha move without D1, D2 and D12

Status: Proposed (2026-11-29). Written by a contributor at the owner's direction of the same day,
in the owner's words: "D1 and D2 will not happen until we have more collaboration. So we need to
amend the spec, so that we can continue forward with pre-release / alpha builds without them. For
now I am the only one actively working on this project", and, of D12: "we cannot stall the project
progression". The owner accepts it by merging its pull request, which then sets
`Status: Accepted (YYYY-MM-DD)`. It changes who may approve evidence and lab runs, so in the
ordinary course it would also need the security reviewer; that role is the one this record works
around, so the record itself is the first entry in the review queue it creates (decision 5).

## Context

The governance page assigns three things to roles nobody holds:

- **D1, the security reviewer**, signs G1 and G4, runs Q-SEC-01 and reviews every change that
  touches a security control ([governance, roles](../governance.md#roles)).
- **D2, the qualification lab owner**, certifies every result and approves the lab procedure.
  Until then "no result can be certified" (R-08).
- **D12, a hardware variant of the lab procedure**, approved by the lab owner with the security
  reviewer, blocks "every further hardware run". The owner's lab SRX4100 ran at the owner's
  direction on 24 and 25 November with its deviations recorded, but every further run waits on D12.
  An SRX380 arrives in a few weeks.

The project has one active person, the owner, who also owns the lab hardware. Nobody else will
hold D1 or D2 until more people collaborate. Read literally, the rules stop all further hardware
runs, make every new result uncountable, and leave the read-only alpha lane of
[governance section 3.4](../governance.md#34-labdev-read-only-alpha-and-production) without
anyone allowed to verify its evidence. Pre-releases `v0.1.0.dev3` and `v0.1.0.dev4` already exist
([release records](../releases/README.md)), so the release machinery is not the blocker; the roles
are.

The risk the roles guard against does not go away because they are empty: one person checking
their own work misses things a second person would catch. So the interim has to keep the
difference visible, not erase it.

## Decision

1. **Interim roles.** Until D1 or D2 is filled, the owner holds the lab owner's duties for the
   lab/dev and read-only alpha lanes only, and performs a recorded **self-review** where the
   security reviewer's review is asked for. Neither makes the owner the security reviewer or the
   lab owner for a gate.
2. **A new evidence status, owner-verified.** A result the owner has checked against the test's
   written method and pass criterion is marked **owner-verified** in the catalogue and the matrix,
   with the date. It is never written as certified or qualified, and it counts toward no gate.
   Evidence rules 1 to 5 and 7 apply unchanged: lab equipment, a pinned build, the method as
   written, raw output kept, filed in the repository, never edited.
3. **Hardware runs on the owner's own lab hardware.** In place of D12, the owner may approve a run
   on lab hardware the owner owns and controls (today the SRX4100; the SRX380 when it arrives). Each
   run needs, before it starts, the written plan of governance section 3.4 step 1 (device,
   isolation, purpose, exact intended change, restore path, cleanup window) or a test plan under
   `docs/test-plans/` that holds those, and keeps the rules of step 3: veriexec enforcing,
   `commit confirmed` for configuration, no J-Wicket configuration writes, no public listener.
   A listener on hardware is loopback or the management interface (the
   [TLS-on-fxp0 variant](../deploy-lab.md#variant-tls-on-fxp0-when-the-tunnel-is-refused)) only;
   a listener in a revenue zone (the rest of Q-NET-01) still waits for D12.
4. **The read-only alpha lane, verified by the owner.** In [Alpha Exit](../governance.md#alpha-exit),
   the owner verifies the evidence in place of the lab owner. Testers are the owner and anyone the
   owner names in the Alpha Exit record. Everything else in Alpha Exit holds: one named standalone
   platform and release, the exact distributed artifact verified by its digest and attestation,
   read-only, lab equipment only, labelled unsupported, the installers' refusals kept. A candidate
   is an existing `v<major>.<minor>.<patch>.dev<N>` tag with an Alpha Exit record; no new tag form.
5. **Self-review and the review queue.** A change that the security reviewer would review merges
   on the owner's self-review: a dated note in the pull request saying what was checked against
   [SECURITY.md](../../SECURITY.md) and the threat model, with the CI checks green. An automated or
   AI review may be attached as input; it is not an approval
   ([governance, roles](../governance.md#roles)). Every such change is added to the review queue in
   [governance section 2.6](../governance.md#26-interim-sole-maintainer), which is the security
   reviewer's first task once named.
6. **What self-review cannot do.** It cannot merge a change that weakens a control (bind, TLS,
   file trust, throttles, the RPC allowlist's read-only rule, a refusal in the installers); that
   still waits for D1. It cannot add a write RPC or any J-Wicket configuration write ([amendment
   1](#amendment-1-installer-write-rpcs-2026-12-07) allows one narrow case for the installers). It cannot pass
   a gate: G1 and G4 keep the security reviewer's sign-off and every gate keeps certified evidence.
   Adding a read RPC to `ALLOWED_RPCS` is allowed on self-review with a recorded reply from a lab
   device, and is queued.
7. **Contributor review.** "At least one reviewer other than the author" and the second reviewer for
   tooling pins and CI are waived while the owner is the only contributor: the owner merges with
   CI green. They return when a second contributor is active.
8. **Leaving the interim.** The interim ends for each role when the owner names someone to it.
   That person first works the review queue (D1) or re-checks the owner-verified results (D2); an
   owner-verified result becomes certified only by that check, or is re-run. A queued change the
   reviewer rejects is reverted or fixed before G1 is logged.

## Consequences

- Hardware runs on the SRX4100 resume now, and the SRX380 can start when it arrives, each with a
  written plan. Q-AUTH-01's SSH-key case, Q-RT-02's idle memory, Q-TLS-01's provisioning path and
  Q-LOAD-02 with Q-LOAD-04 phases 0 to 3 can be run and marked owner-verified.
- A read-only alpha on the SRX4100 (25.2R1-S1.4) becomes possible once its Alpha Exit evidence is
  owner-verified, without any gate passing.
- No gate moves. G1 still needs Q-SEC-01 and certified results, so the project cannot claim
  least-privilege reads are proven, and nothing reaches production or writes to a device.
- The review queue grows with every security-relevant change. A reviewer named later inherits a
  backlog, not a blank slate; keeping it short and concrete is the owner's job.
- Self-review is weaker than independent review. The owner-verified label, the queue and decision
  6 exist so that the difference stays visible in every status cell and pull request.

## Would be proven wrong by

- A second active contributor or a named reviewer: the matching parts of this record lapse
  (decisions 7 and 8).
- An owner-verified result that a later certified run contradicts: the interim's verification is
  not trustworthy enough, and the owner-verified statuses are reopened.

## Amendment 1: installer write RPCs (2026-12-07)

Status: Proposed (2026-12-07). Written by a contributor at the owner's direction of the same day. The
owner was asked how decision 6 should treat the installers' writes and chose "Amend ADR 0017", whose
option read: "Keep the rule for J-Wicket itself. Allow an installer write that has been tested on your
own lab hardware to merge on your dated self-review, with a review-queue row." The owner accepts the
amendment by merging its pull request. It changes what self-review may merge, so it is itself an entry
in the review queue (decision 5).

**Context.** Decision 6 says self-review "cannot add a write RPC", and the
[governance table](../governance.md#26-interim-sole-maintainer) lists "a write RPC" beside the
installers' refusals. The rule was written with J-Wicket's own controls in view, but its words also
cover the installers' fixed RPC list (`INSTALL_RPCS`), which exists to write: it already holds the file
and commit writes, each sent only after the lab gate. The upgrade from `v0.1.0.dev4` to
`v0.1.0.dev5` on the lab SRX4100 showed that a commit changing only J-Wicket's checksum does not
restart it, so an upgrade needs one more write, `request extension-service restart-daemonize-app`
([record](https://github.com/robertsonc/jwicket/pull/59)). Moving J-Wicket's state directory
into the account's home directory, as the owner decided the same day, will probably need another.

**Decision.** Decision 6 stands for J-Wicket itself. Self-review still cannot add a write RPC to the
daemon or any J-Wicket configuration write. A write RPC may be added to the installers' fixed list on
the owner's dated self-review only when all of these hold:

1. **Recorded on lab hardware.** Its request form and its effect were recorded on the owner's own lab
   hardware, under a written plan (decision 3), and filed as evidence. The form comes from
   `| display xml rpc` or an equivalent record, and the effect from at least one run.
2. **Fixed arguments.** Its arguments name only J-Wicket's own files, applications or directories,
   from the installers' constants. No operator input reaches it.
3. **Behind the gate.** It is sent only after the lab gate, inside a stage under `commit confirmed` or
   in the installer's recovery from a failed stage. Like every write, it is never retried.
4. **Schema-checked.** Its input leaves are in the YANG fixture that AC-006-29 checks, or the reason
   they cannot be is recorded beside the list.
5. **Queued.** It joins the review queue, with the question it leaves for the reviewer.

This does not let self-review remove or weaken an installer refusal, a check, the lab gate or
`commit confirmed`. Those still wait for D1.

**Consequences.**
- The upgrade fix can merge on self-review once its CI is green and its review-queue row is in place.
- Each such write is in the queue, for the reviewer named later.
- Self-review of an installer write is weaker than independent review. The device record of its form
  and effect is what keeps it checkable.
