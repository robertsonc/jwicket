"""The direction guard on Junos's rollback deltas (Spec 006 sections 7.7, 7.9 and 12; INV-11, AC-006-03,
AC-006-11).

The installers read an entry's committed delta with get-rollback-information, rollback n and compare n+1.
Spec 006 section 12 records that order as giving what entry n added as '+' on vSRX 24.4R2.21 (verified);
on SRX4100 25.2R1-S1.4 the CLI's same RPC gave the same direction
(docs/evidence/2026-12-09-srx4100-rollback-direction). Read the other way round, the delta is the inverse of
what the commit did. Before Junos's history counts as ownership evidence, the installer's newest change to
a J-Wicket statement must agree with the committed configuration, and no newer commit may be another's: only
the installer's own deltas are read (INV-08). Otherwise the history credits nothing, the shared statements S1,
S8 and S9 stay even when both receipts list them, and a pending commit is not the installer's own bootstrap.

Every test runs on the configuration model or the recording fakes (tests/fakes_junos.py, tests/fakes_onbox.py)
and proves nothing about a device. A "reversed" fake answers get-rollback-information the other way round:
it models a release that does so. No device has been seen to; the guard exists because only one release is
verified.
"""

from __future__ import annotations

import contextlib
import dataclasses
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest import mock

import fakes_junos
import fakes_onbox
import install_support as s

from jwicket_install import op_template, plan

MISMATCH = "sources disagree: the commit history failed the direction check (spec 7.9)"
LINE_START = "Commit history is not used to decide what this installer added"
S9_PAIR = ("system scripts op allow-url-for-python", "")
S9_DELTA = "[edit system scripts]\n+    op {\n+        allow-url-for-python;\n+    }\n"
OWN_COMMENT = "jwicket 0.1.0.dev1 sha256:1f1f1f1f1f1f runtime confirmed"
_FORWARD = fakes_junos.rollback_delta


def _reversed_delta(history: Any, rollback: int, compare: int) -> str:
    """get-rollback-information answered the other way round: the inverse of the observed vSRX direction."""
    return _FORWARD(history, compare, rollback)


def reversed_device() -> Any:
    """Both fakes look rollback_delta up in fakes_junos at each read, so one patch covers M1 to M4U."""
    return mock.patch.object(fakes_junos, "rollback_delta", _reversed_delta)


def inverted(deltas: Dict[int, str]) -> Dict[int, str]:
    return {k: fakes_junos.invert_patch(v) for k, v in deltas.items()}


def kept(uplan: plan.UninstallPlan) -> Dict[str, str]:
    return {k.key: k.reason for k in uplan.kept}


def removed(uplan: plan.UninstallPlan) -> set:
    return {st.key for stage in uplan.stages for st in stage.remove}


# ------------------------------------------------------------------------------------------------
# The plan: delta_disagreement, ownership_from_history, recognise_bootstrap, the uninstall rules
# ------------------------------------------------------------------------------------------------


class DeltaDisagreementTests(unittest.TestCase):
    """The comparison itself: '+' configured and '-' not, for J-Wicket's own statements only."""

    COMMITTED = plan.StatementSet.of(
        {
            fakes_junos.LANGUAGE_PAIR,
            ("system services netconf ssh port", "830"),
            (" ".join(plan.SPEC_BY_KEY["S13"].path), "3d" * 32),
        }
    )

    def check(self, text: str) -> Optional[str]:
        return plan.delta_disagreement(plan.parse_patch(text), self.COMMITTED)

    def test_a_forward_delta_agrees(self) -> None:
        self.assertIsNone(self.check("[edit system scripts]\n+    language python3;\n"))

    def test_the_same_delta_read_the_other_way_round_disagrees(self) -> None:
        why = self.check("[edit system scripts]\n-    language python3;\n")
        self.assertEqual(why, "its delta removes S1 (system scripts language), which is still configured")

    def test_an_added_statement_that_is_not_configured_disagrees(self) -> None:
        why = self.check("[edit system scripts op]\n+    allow-url-for-python;\n")
        self.assertEqual(why, "its delta adds S9 (system scripts op allow-url-for-python), which is not configured")

    def test_a_presence_statement_is_compared_with_its_children(self) -> None:
        """'ssh;' becoming 'ssh { port 830; }': the read holds the child, not the bare presence pair, so the
        forward delta agrees and the same delta read the other way round does not."""
        forward = "[edit system services netconf]\n-    ssh;\n+    ssh {\n+        port 830;\n+    }\n"
        self.assertIsNone(self.check(forward))
        self.assertEqual(
            self.check(fakes_junos.invert_patch(forward)),
            "its delta adds S8 (system services netconf ssh), which is not configured",
        )
        self.assertIsNotNone(self.check("[edit system services netconf]\n+    ssh;\n"))
        self.assertEqual(
            self.check("[edit system services netconf ssh]\n-    port 830;\n"),
            "its delta removes a statement under S8 (system services netconf ssh), which is still configured",
        )

    def test_a_leaf_list_rendered_whole_changes_only_what_differs(self) -> None:
        """Junos may print apply-groups whole; a value on both sides is unchanged, and only 'apply-groups
        jwicket' is J-Wicket's."""
        committed = plan.StatementSet.of({("apply-groups", "global"), ("apply-groups", plan.GROUP_NAME)})
        install = "[edit]\n-  apply-groups global;\n+  apply-groups [ global jwicket ];\n"
        self.assertIsNone(plan.delta_disagreement(plan.parse_patch(install), committed))
        self.assertEqual(
            plan.delta_disagreement(plan.parse_patch(fakes_junos.invert_patch(install)), committed),
            "its delta removes G-APPLY (apply-groups), which is still configured",
        )
        other = "[edit]\n-  apply-groups [ global jwicket ];\n+  apply-groups [ global jwicket ops ];\n"
        for text in (other, fakes_junos.invert_patch(other), "[edit]\n+  apply-groups ops;\n"):
            with self.subTest(text=text):
                self.assertIsNone(plan.delta_disagreement(plan.parse_patch(text), committed))

    def test_a_value_the_read_keeps_only_as_a_hash_never_agrees(self) -> None:
        """A child the read hashes (state.KEEP_VALUE_LEAVES) cannot be compared, so it fails closed either way,
        and the reason names only J-Wicket's own path."""
        daemon = " ".join(plan.STANZA_KEYS["F-DAEMON"])
        committed = plan.StatementSet.of({(daemon + " arguments", "h:0123456789abcdef")})
        header = f"[edit {daemon}]\n"
        for text in (header + '+    arguments "--zz9";\n', header + '-    arguments "--zz9";\n'):
            with self.subTest(text=text):
                why = plan.delta_disagreement(plan.parse_patch(text), committed)
                self.assertEqual(
                    why,
                    f"its delta {'adds' if text.startswith(header + '+') else 'removes'} a statement under "
                    f"F-DAEMON ({daemon}), whose value the read keeps only as a hash, so it cannot be compared",
                )
                self.assertNotIn("zz9", str(why))
        # With nothing at that key, a removal agrees and an addition does not.
        self.assertIsNone(self.check(header + '-    arguments "--zz9";\n'))
        self.assertEqual(
            self.check(header + '+    arguments "--zz9";\n'),
            f"its delta adds a statement under F-DAEMON ({daemon}), which is not configured",
        )

    def test_a_value_change_is_compared_by_value(self) -> None:
        path = "[edit system extensions extension-service application file jwicket.py checksum]\n"
        self.assertIsNone(self.check(path + "-    sha-256 " + "1f" * 32 + ";\n+    sha-256 " + "3d" * 32 + ";\n"))
        self.assertIsNotNone(self.check(path + "-    sha-256 " + "3d" * 32 + ";\n+    sha-256 " + "1f" * 32 + ";\n"))

    def test_statements_the_select_only_read_never_holds_are_not_compared(self) -> None:
        self.assertIsNone(self.check("[edit system login]\n+    user intruder;\n"))

    def test_a_delta_that_does_not_parse_disagrees(self) -> None:
        self.assertEqual(self.check("+    language python3;\n"), "its delta does not parse")

    def test_the_reason_names_no_device_value(self) -> None:
        why = self.check("[edit system extensions extension-service application file jwicket.py]\n+    username zz9;\n")
        assert why is not None
        self.assertNotIn("zz9", why)


class OwnershipGuardTests(unittest.TestCase):
    """ownership_from_history with the committed configuration (spec 7.9)."""

    def setUp(self) -> None:
        self.facts, self.prior = s.prepared("running-install")
        self.deltas = s.deltas_of("running-install")

    def evidence(self, deltas: Dict[int, str], prior: Optional[plan.PriorState] = None) -> plan.OwnershipEvidence:
        prior = prior or self.prior
        return plan.ownership_from_history(prior.history, deltas, committed=prior.direct, user=s.USER)

    def test_a_forward_history_credits_s1_when_the_installer_added_it(self) -> None:
        evidence = self.evidence(self.deltas)
        self.assertIsNone(evidence.mismatch)
        self.assertTrue(evidence.history_available)
        self.assertIn("S1", evidence.keys)
        uplan = plan.build_uninstall_plan(evidence, self.facts, self.prior, method=plan.Method.WORKSTATION)
        self.assertIn("S1", removed(uplan))

    def test_a_reversed_history_is_available_but_credits_nothing(self) -> None:
        evidence = self.evidence(inverted(self.deltas))
        self.assertTrue(evidence.history_available, "a contradicting history is not an absent one")
        self.assertEqual(evidence.added, frozenset())
        self.assertEqual(evidence.keys, frozenset())
        assert evidence.mismatch is not None
        self.assertIn("history entry 1, the newest change to a J-Wicket statement", evidence.mismatch)
        self.assertIn("the other way round", evidence.mismatch)
        # Every installer entry is still counted; the guard only withholds what they would credit.
        self.assertEqual(set(evidence.sequences), {0, 1, 2, 3, 4, 5})

    def test_no_history_is_unavailable_not_a_mismatch(self) -> None:
        evidence = self.evidence({})
        self.assertFalse(evidence.history_available)
        self.assertIsNone(evidence.mismatch)

    def newer(self, entry: plan.CommitEntry, direct: plan.StatementSet) -> plan.PriorState:
        """The running install with ``entry`` as the newest commit (sequence 0) and ``direct`` committed."""
        shifted = tuple(dataclasses.replace(e, sequence=e.sequence + 1) for e in self.prior.history)
        return dataclasses.replace(
            self.prior, history=(entry, *shifted), direct=direct, effective=plan.expand_groups(direct)
        )

    def test_a_newer_commit_that_is_not_the_installers_fails_closed(self) -> None:
        """Only the installer's own deltas are read (INV-08). A newer entry that is not one of its counted commits
        may have changed J-Wicket's statements, so the guard cannot check the direction, in either direction and
        even when that entry's delta is at hand."""
        daemon = " ".join(plan.STANZA_KEYS["F-DAEMON"])
        undone = plan.StatementSet.of(p for p in self.prior.direct.pairs if not p[0].startswith(daemon))
        ssh = "system services netconf ssh"
        port = plan.StatementSet.of({p for p in self.prior.direct.pairs if p[0] != ssh} | {(ssh + " port", "830")})
        cases = {
            # Junos's own rollback of an unconfirmed stage (by root, no comment; tests/fakes_junos.py).
            "Junos's rollback": (plan.CommitEntry(0, "root", "junos", None, None, ""), undone),
            # Another administrator turns 'ssh;' into 'ssh { port 830; }'.
            "another account": (plan.CommitEntry(0, "admin", "cli", None, None, ""), port),
            # An installer comment, but committed by another account.
            "another installer account": (
                plan.CommitEntry(0, "otheradmin", "netconf", OWN_COMMENT, None, ""),
                self.prior.direct,
            ),
        }
        base = {k + 1: v for k, v in self.deltas.items()}
        for label, (entry, direct) in cases.items():
            prior = self.newer(entry, direct)
            delta = plan.patch_text(self.prior.direct, direct)
            for deltas in (base, {**base, 0: delta}, inverted({**base, 0: delta})):
                with self.subTest(label=label, deltas=deltas.get(0)):
                    evidence = self.evidence(deltas, prior)
                    self.assertTrue(evidence.history_available)
                    self.assertEqual(evidence.keys, frozenset())
                    self.assertEqual(
                        evidence.mismatch,
                        "history entry 0 is newer than this installer's last change to a J-Wicket statement "
                        "(entry 2) and is not one of its commits with a delta that was read and parses; other "
                        "accounts' deltas are not read, so the direction cannot be checked",
                    )

    def test_a_newer_installer_entry_not_read_or_not_parsed_fails_closed(self) -> None:
        prior = self.newer(plan.CommitEntry(0, s.USER, "netconf", OWN_COMMENT, None, ""), self.prior.direct)
        base = {k + 1: v for k, v in self.deltas.items()}
        self.assertIsNone(self.evidence({**base, 0: ""}, prior).mismatch, "an empty confirming commit is read")
        for deltas in (base, {**base, 0: "+ not a patch"}):
            with self.subTest(deltas=deltas.get(0)):
                evidence = self.evidence(deltas, prior)
                self.assertIn("history entry 0 is newer", str(evidence.mismatch))
                self.assertEqual(evidence.keys, frozenset())

    def test_the_guard_agrees_only_after_a_comparison_that_agreed(self) -> None:
        """Never fail open: whenever the history credits anything, delta_disagreement compared a delta and found
        no disagreement; every other outcome has a mismatch."""
        seen: List[Optional[str]] = []
        real = plan.delta_disagreement

        def spy(delta: plan.PatchDelta, committed: plan.StatementSet) -> Optional[str]:
            seen.append(real(delta, committed))
            return seen[-1]

        root = self.newer(plan.CommitEntry(0, "root", "junos", None, None, ""), self.prior.direct)
        own = self.newer(plan.CommitEntry(0, s.USER, "netconf", OWN_COMMENT, None, ""), self.prior.direct)
        base = {k + 1: v for k, v in self.deltas.items()}
        cases = [
            (self.prior, self.deltas),
            (self.prior, inverted(self.deltas)),
            (self.prior, {k: "" for k in self.deltas}),
            (self.prior, {k: "+ not a patch" for k in self.deltas}),
            (self.prior, {}),
            (root, base),
            (root, {**base, 0: ""}),
            (own, base),
            (own, {**base, 0: ""}),
        ]
        with mock.patch.object(plan, "delta_disagreement", spy):
            for prior, deltas in cases:
                with self.subTest(deltas=sorted(deltas.items())):
                    seen.clear()
                    evidence = self.evidence(deltas, prior)
                    if evidence.mismatch is None and evidence.history_available:
                        self.assertEqual(seen, [None], "credited only after one comparison that agreed")
                    elif evidence.history_available:
                        self.assertEqual(evidence.keys, frozenset())

    def test_a_change_under_a_presence_statement_is_compared_in_the_history(self) -> None:
        """An installer entry turning 'ssh;' into 'ssh { port 830; }' decides the direction by the child: forward
        it agrees, read the other way round it does not (the bare 'ssh;' it would add is not configured)."""
        ssh = "system services netconf ssh"
        direct = plan.StatementSet.of({p for p in self.prior.direct.pairs if p[0] != ssh} | {(ssh + " port", "830")})
        prior = self.newer(plan.CommitEntry(0, s.USER, "netconf", OWN_COMMENT, None, ""), direct)
        forward = {k + 1: v for k, v in self.deltas.items()}
        forward[0] = "[edit system services netconf]\n-    ssh;\n+    ssh {\n+        port 830;\n+    }\n"
        self.assertIsNone(self.evidence(forward, prior).mismatch)
        backward = self.evidence(inverted(forward), prior)
        self.assertIn("history entry 0, the newest change to a J-Wicket statement", str(backward.mismatch))
        self.assertIn("adds S8 (system services netconf ssh), which is not configured", str(backward.mismatch))
        self.assertEqual(backward.keys, frozenset())

    def test_a_history_of_confirming_commits_only_cannot_be_checked(self) -> None:
        empty = {k: "" for k in self.deltas}
        evidence = self.evidence(empty)
        self.assertTrue(evidence.history_available)
        self.assertEqual(evidence.keys, frozenset())
        self.assertIn("changes a J-Wicket statement, so the direction cannot be checked", str(evidence.mismatch))

    def test_the_operator_line_names_the_reason(self) -> None:
        evidence = self.evidence(inverted(self.deltas))
        line = plan.history_mismatch_line(str(evidence.mismatch))
        self.assertTrue(line.startswith(LINE_START))
        self.assertIn(str(evidence.mismatch), line)
        self.assertNotIn("<why>", line)
        self.assertEqual(line, plan.sanitize_display(line, limit=600))


class SharedStatementTests(unittest.TestCase):
    """Spec 7.9 with the guard: S1, S8 and S9 stay on a mismatch whatever the receipts say."""

    def scenario(self, *, reverse: bool, device_receipt_agrees: bool, history: bool = True) -> plan.UninstallPlan:
        facts, prior = s.prepared("running-install")
        deltas = s.deltas_of("running-install")
        # In this model the diagnostics commit (entry 3) also added S9, so S1, S8 and S9 are all the installer's.
        deltas[3] = deltas[3] + S9_DELTA
        direct = plan.StatementSet.of({*prior.direct.pairs, S9_PAIR})
        ws = prior.workstation_receipt
        assert ws is not None
        ws = dataclasses.replace(ws, statements_added=(*ws.statements_added, "S9"))
        dev = ws if device_receipt_agrees else dataclasses.replace(ws, statements_added=(), bootstrap_added=())
        prior = dataclasses.replace(
            prior,
            direct=direct,
            effective=plan.expand_groups(direct),
            workstation_receipt=ws,
            device_receipt=dev,
        )
        if not history:
            deltas = {}
        elif reverse:
            deltas = inverted(deltas)
        evidence = plan.ownership_from_history(prior.history, deltas, committed=prior.direct, user=s.USER)
        return plan.build_uninstall_plan(evidence, facts, prior, method=plan.Method.WORKSTATION, remove_shared=True)

    def test_forward_history_and_the_record_remove_all_three(self) -> None:
        uplan = self.scenario(reverse=False, device_receipt_agrees=True)
        self.assertEqual(set(kept(uplan)) & {"S1", "S8", "S9"}, set())
        self.assertLessEqual({"S1", "S9"}, removed(uplan))
        self.assertIn("netconf-removal", [st.name for st in uplan.stages])

    def test_a_reversed_reply_keeps_all_three_when_both_receipts_agree(self) -> None:
        uplan = self.scenario(reverse=True, device_receipt_agrees=True)
        self.assertEqual({k: kept(uplan)[k] for k in ("S1", "S8", "S9")}, dict.fromkeys(("S1", "S8", "S9"), MISMATCH))
        self.assertEqual(removed(uplan) & {"S1", "S8", "S9"}, set())
        self.assertNotIn("netconf-removal", [st.name for st in uplan.stages])

    def test_a_reversed_reply_keeps_all_three_when_the_receipts_disagree(self) -> None:
        uplan = self.scenario(reverse=True, device_receipt_agrees=False)
        self.assertEqual({k: kept(uplan)[k] for k in ("S1", "S8", "S9")}, dict.fromkeys(("S1", "S8", "S9"), MISMATCH))
        self.assertEqual(removed(uplan) & {"S1", "S8", "S9"}, set())

    def test_only_an_absent_history_falls_back_to_the_receipts(self) -> None:
        """The contrast: the receipts decide when there is no history, never when it contradicts the device."""
        uplan = self.scenario(reverse=False, device_receipt_agrees=True, history=False)
        self.assertLessEqual({"S1", "S9"}, removed(uplan))
        uplan = self.scenario(reverse=False, device_receipt_agrees=False, history=False)
        self.assertEqual(removed(uplan) & {"S1", "S8", "S9"}, set())


class BootstrapGuardTests(unittest.TestCase):
    """Spec 7.7 step 3 with the guard: a reversed reply never recognises the bootstrap (R-PENDING stands)."""

    def test_forward_recognised_and_reversed_refused(self) -> None:
        facts, prior = s.facts_of("own-bootstrap"), s.prior_of("own-bootstrap")
        delta = s.deltas_of("own-bootstrap")[0]

        def recognise(text: str) -> Optional[plan.Bootstrap]:
            return plan.recognise_bootstrap(
                prior, method=plan.Method.WORKSTATION, user=s.USER, nonce=s.NONCE, delta_text=text
            )

        self.assertIsNotNone(recognise(delta))
        self.assertIsNone(recognise(fakes_junos.invert_patch(delta)))
        install = plan.build_install_plan(
            s.bundle(), s.provenance(), s.options(), facts, prior, method=plan.Method.WORKSTATION
        )
        self.assertIn("R-PENDING", [r.code for r in install.refusals])

    def test_an_addition_the_raw_configuration_does_not_hold_is_refused(self) -> None:
        """The guard reads the raw view: a delta that adds 'netconf ssh' directly while only the group holds it
        contradicts the device, though the inherited view has it."""
        _, prior = s.facts_of("own-bootstrap"), s.prior_of("own-bootstrap")
        delta = s.deltas_of("own-bootstrap")[0]
        ssh = "system services netconf ssh"
        direct = plan.StatementSet.of(
            {p for p in prior.direct.pairs if not p[0].startswith(ssh)}
            | {("groups jwicket " + ssh, ""), ("apply-groups", plan.GROUP_NAME)}
        )
        grouped = dataclasses.replace(prior, direct=direct, effective=plan.expand_groups(direct))
        self.assertTrue(grouped.has_effective(plan.make_statement("S8", "bootstrap")))
        found = plan.recognise_bootstrap(
            grouped, method=plan.Method.WORKSTATION, user=s.USER, nonce=s.NONCE, delta_text=delta
        )
        self.assertIsNone(found)


# ------------------------------------------------------------------------------------------------
# M1 and M3: the workstation executor against the recording fake
# ------------------------------------------------------------------------------------------------


class WorkstationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fresh()

    def fresh(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.device = fakes_junos.FakeDevice()
        self.harness = fakes_junos.Harness(self.device, self.root)
        self.original_config = self.device.committed

    def console(self) -> fakes_junos.FakeConsole:
        return fakes_junos.FakeConsole(self.device, fakes_junos.gate_answers())

    def install(self, **kwargs: Any) -> Tuple[int, fakes_junos.FakeConsole]:
        console = self.console()
        code, _ = fakes_junos.install(self.harness, fakes_junos.make_bundle(), console, **kwargs)
        return code, console

    def uninstall(self) -> Tuple[int, fakes_junos.FakeConsole]:
        console = self.console()
        return self.harness.executor(console, apply=True).uninstall(), console

    def test_forward_reply_credits_s1_and_uninstall_removes_it(self) -> None:
        self.assertEqual(self.install()[0], plan.EXIT_OK)
        self.assertIn(fakes_junos.LANGUAGE_PAIR, self.device.committed.pairs)
        code, console = self.uninstall()
        self.assertEqual(code, plan.EXIT_OK, console.text())
        self.assertNotIn(fakes_junos.LANGUAGE_PAIR, self.device.committed.pairs)
        self.assertEqual(self.device.committed, self.original_config)
        self.assertNotIn(LINE_START, console.text())

    def test_reversed_reply_keeps_s1_and_says_why(self) -> None:
        self.assertEqual(self.install()[0], plan.EXIT_OK)
        with reversed_device():
            code, console = self.uninstall()
        self.assertEqual(code, plan.EXIT_OK, console.text())
        self.assertIn(fakes_junos.LANGUAGE_PAIR, self.device.committed.pairs)
        text = console.text()
        self.assertEqual(text.count(LINE_START), 1, "one operator line")
        self.assertIn(f"Stays: 'set system scripts language python3' (S1): {MISMATCH}", text)
        self.assertFalse(self.device.committed.under(" ".join(plan.STANZA_KEYS["F-DAEMON"])))

    def test_reversed_reply_does_not_recognise_the_netconf_bootstrap(self) -> None:
        """M1's NETCONF-off path: the pasted bootstrap read the other way round is R-PENDING, nothing is written,
        and Junos removes the bootstrap at its deadline."""
        self.device.committed = plan.StatementSet()
        self.device.candidate = self.device.committed
        code, console = self.install(apply=False)
        nonce = fakes_junos.bootstrap_nonce(console.text())
        assert nonce is not None
        self.device.cli_commit(["set system services netconf ssh"], f"jwicket-bootstrap netconf {nonce}", confirm=10)
        with reversed_device():
            code, console = self.install(bootstrap_nonce=nonce)
        self.assertEqual(code, plan.EXIT_REFUSED, console.text())
        self.assertIn("R-PENDING", console.text())
        self.assertIn(LINE_START, console.text())
        self.assertEqual(self.device.writes_before("never"), [])
        self.assertIsNotNone(self.device.pending)

    def rollback_reads(self, mark: int) -> list:
        return [c[2] for c in self.device.calls[mark:] if c[0] == "rpc" and c[1] == "get-rollback-information"]

    def test_junos_rolling_back_a_stage_is_not_read_and_keeps_the_shared_statements(self) -> None:
        """A partial run (spec 7.10): Junos's own rollback of the runtime stage is the newest commit and not the
        installer's, so its delta is not read and the guard fails closed: S1 stays, forward or reversed."""
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                self.fresh()
                self.device.inject.refuse_start = True
                code, _ = self.install(opts=fakes_junos.options(keep_partial=True))
                self.assertEqual(code, plan.EXIT_CHECK_FAILED)
                self.assertEqual(self.device.history[0].user, "root")
                self.device.inject.refuse_start = False
                mark = len(self.device.calls)
                with reversed_device() if reverse else contextlib.nullcontext():
                    code, console = self.uninstall()
                self.assertEqual(code, plan.EXIT_OK, console.text())
                self.assertNotIn("0", [r["rollback"] for r in self.rollback_reads(mark)])
                self.assertIn(fakes_junos.LANGUAGE_PAIR, self.device.committed.pairs)
                self.assertEqual(console.text().count(LINE_START), 1)
                self.assertIn(f"Stays: 'set system scripts language python3' (S1): {MISMATCH}", console.text())

    def test_another_accounts_commit_is_never_read(self) -> None:
        """INV-08: a later commit by another account may carry device secrets, so its delta is never asked for.
        The guard fails closed instead: S1 stays and the line says why; the stanzas still go."""
        self.assertEqual(self.install()[0], plan.EXIT_OK)
        secret = "set system login user bob authentication encrypted-password $6$zz9hash"
        self.device.cli_commit([secret], "maintenance", user="otheradmin")
        mark = len(self.device.calls)
        code, console = self.uninstall()
        self.assertEqual(code, plan.EXIT_OK, console.text())
        self.assertNotIn("0", [r["rollback"] for r in self.rollback_reads(mark)])
        self.assertTrue(self.rollback_reads(mark), "the installer's own entries are still read")
        self.assertNotIn("zz9hash", console.text())
        self.assertEqual(console.text().count(LINE_START), 1)
        self.assertIn("history entry 0 is newer than this installer's last change", console.text())
        self.assertIn(fakes_junos.LANGUAGE_PAIR, self.device.committed.pairs)
        self.assertFalse(self.device.committed.under(" ".join(plan.STANZA_KEYS["F-DAEMON"])))


# ------------------------------------------------------------------------------------------------
# M4 and M4U: the op script against its fakes
# ------------------------------------------------------------------------------------------------


class OpScriptTests(unittest.TestCase):
    def test_reversed_reply_does_not_recognise_the_op_bootstraps(self) -> None:
        for method in (plan.Method.ONBOX_LOCAL, plan.Method.ONBOX_URL):
            with self.subTest(method=method.value):
                box = fakes_onbox.FakeBox()
                box.paste_bootstrap(method)
                harness = fakes_onbox.Harness(box)
                with reversed_device():
                    code = harness.run(fakes_onbox.HOST)
                self.assertEqual(code, plan.EXIT_REFUSED, harness.output)
                self.assertIn("R-PENDING", harness.output)
                self.assertEqual(harness.output.count(LINE_START), 1)
                self.assertEqual(box.writes(), [])
                assert harness.jcs is not None
                self.assertEqual(harness.jcs.asked(), [], "no gate is asked when a refusal blocks")
                self.assertIsNotNone(box.pending)

    def test_forward_reply_recognises_the_op_bootstrap(self) -> None:
        box = fakes_onbox.FakeBox()
        box.paste_bootstrap()
        harness = fakes_onbox.Harness(box)
        self.assertEqual(harness.run(fakes_onbox.HOST), plan.EXIT_OK, harness.output)
        self.assertNotIn(LINE_START, harness.output)
        self.assertIsNone(box.pending)

    def test_reversed_reply_keeps_the_shared_statements_at_uninstall(self) -> None:
        box, harness = fakes_onbox.installed_box()
        with reversed_device():
            code = harness.run(op_template.UNINSTALL_ANSWER, fakes_onbox.HOST)
        self.assertEqual(code, plan.EXIT_OK, harness.output)
        self.assertEqual(harness.output.count(LINE_START), 1)
        self.assertIn(f"Stays: 'set system scripts language python3' (S1): {MISMATCH}", harness.output)
        self.assertTrue(box.committed.has("system scripts language", "python3"))
        self.assertFalse(box.committed.under("system extensions"))

    def test_another_accounts_commit_is_never_read_on_the_box(self) -> None:
        box, harness = fakes_onbox.installed_box()
        box.foreign_commit(confirmed=False)
        mark = len(box.calls)
        code = harness.run(op_template.UNINSTALL_ANSWER, fakes_onbox.HOST)
        self.assertEqual(code, plan.EXIT_OK, harness.output)
        reads = [c[2] for c in box.calls[mark:] if c[0] == "rpc" and c[1] == "get-rollback-information"]
        self.assertTrue(reads, "the installer's own entries are still read")
        self.assertNotIn("0", [r["rollback"] for r in reads])
        self.assertEqual(harness.output.count(LINE_START), 1)
        self.assertIn("history entry 0 is newer than this installer's last change", harness.output)
        self.assertTrue(box.committed.has("system scripts language", "python3"))
        self.assertFalse(box.committed.under("system extensions"))


if __name__ == "__main__":
    unittest.main()
