"""Synthetic one-zone-pair examples for the off-box source-CIDR preview model."""

from __future__ import annotations

import json
import random
import unittest
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from unittest.mock import patch

from tools import policy_preview as model

FIXTURE = Path(__file__).parent / "fixtures" / "policy-preview-source-cidrs.json"


def fixture_rule(data):
    return model.SourceRule(**{**data, "source_cidrs": tuple(data["source_cidrs"])})


def rule(name, *cidrs, action="permit", source_only=True, active=True):
    return model.SourceRule(name, cidrs or None, action, source_only, active)


class SourceCidrPreviewTests(unittest.TestCase):
    def setUp(self):
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.proposal = fixture_rule(data["proposal"])
        self.rules = tuple(fixture_rule(r) for r in data["rules"])

    def test_two_earlier_rules_together_shadow_the_proposed_prefix(self):
        preview = model.preview_insert(self.proposal, self.rules, at=2)
        self.assertEqual(preview.status, "ok")
        self.assertEqual(preview.model, "jwicket-local/1")
        self.assertIn("Not the device's answer.", preview.label)
        self.assertEqual(
            [(p.first, p.last, p.before.rule, p.after.rule) for p in preview.pieces],
            [
                ("192.0.2.0", "192.0.2.127", "existing-lower", "existing-lower"),
                ("192.0.2.128", "192.0.2.255", "existing-upper", "existing-upper"),
            ],
        )

    def test_insertion_before_second_rule_affects_only_upper_half(self):
        preview = model.preview_insert(self.proposal, self.rules, at=1)
        lower, upper = preview.pieces
        self.assertEqual(preview.status, "ok")
        self.assertEqual((lower.first, lower.last), ("192.0.2.0", "192.0.2.127"))
        self.assertEqual(lower.before, lower.after)
        self.assertEqual((upper.first, upper.last), ("192.0.2.128", "192.0.2.255"))
        self.assertEqual(upper.before, model.Decision("existing-upper", "deny"))
        self.assertEqual(upper.after, model.Decision("proposed", "permit"))

    def test_earlier_overlap_cannot_prove_coverage_but_disjoint_space_is_retained(self):
        rules = (replace(self.rules[0], source_only=False), self.rules[1])
        preview = model.preview_insert(self.proposal, rules, at=1)
        self.assertEqual(preview.status, "unknown")
        lower, upper = preview.pieces
        self.assertEqual(lower.before, model.Decision("existing-lower", None, "other match dimensions unknown"))
        self.assertEqual(lower.before, lower.after)
        self.assertEqual(upper.before, model.Decision("existing-upper", "deny"))
        self.assertEqual(upper.after, model.Decision("proposed", "permit"))

    def test_unknown_or_partially_invalid_source_does_not_claim_disjointness(self):
        for source_cidrs in (None, (), ("192.0.2.0/25", "unresolved-object"), ("192.0.2.5/24",), ("::/0",)):
            with self.subTest(source_cidrs=source_cidrs):
                rules = (replace(self.rules[0], source_cidrs=source_cidrs), self.rules[1])
                preview = model.preview_insert(self.proposal, rules, at=2)
                self.assertEqual(preview.status, "unknown")
                piece, = preview.pieces
                self.assertEqual((piece.first, piece.last), ("192.0.2.0", "192.0.2.255"))
                self.assertEqual(piece.after, model.Decision("existing-lower", None, "source match unknown"))

    def test_earlier_overlapping_rule_wins_and_inactive_unknown_rule_is_skipped(self):
        rules = (rule("inactive", active=False), rule("first", "192.0.2.64/26", action="reject"), *self.rules)
        preview = model.preview_insert(self.proposal, rules, at=len(rules))
        self.assertEqual(preview.status, "ok")
        self.assertEqual(
            [(p.first, p.last, p.before.rule, p.before.action) for p in preview.pieces],
            [
                ("192.0.2.0", "192.0.2.63", "existing-lower", "permit"),
                ("192.0.2.64", "192.0.2.127", "first", "reject"),
                ("192.0.2.128", "192.0.2.255", "existing-upper", "deny"),
            ],
        )

    def test_action_change_cannot_be_inferred_without_a_current_same_pair_decider(self):
        proposal = rule("proposed", "0.0.0.0/0")
        preview = model.preview_insert(proposal, [], at=0)
        piece, = preview.pieces
        self.assertEqual(preview.status, "unknown")
        self.assertEqual((int(IPv4Address(piece.first)), int(IPv4Address(piece.last))), (0, (1 << 32) - 1))
        self.assertIsNone(piece.before.action)
        self.assertEqual(piece.before.reason, "global and default policies not modeled")
        self.assertEqual(piece.after, model.Decision("proposed", "permit"))

    def test_unknown_action_on_definitely_matching_rule(self):
        unknown = replace(self.rules[0], action=None)
        preview = model.preview_insert(self.proposal, (unknown, self.rules[1]), at=2)
        self.assertEqual(preview.status, "unknown")
        self.assertEqual(preview.pieces[0].after, model.Decision("existing-lower", None, "action unknown"))

    def test_proposal_outside_subset_does_not_emit_partial_pieces(self):
        for proposal in (replace(self.proposal, source_only=False), rule("unresolved"), rule("v6", "2001:db8::/64")):
            with self.subTest(proposal=proposal):
                preview = model.preview_insert(proposal, self.rules, at=1)
                self.assertEqual((preview.status, preview.pieces), ("unknown", ()))

    def test_bounds_fail_incomplete_without_a_partial_decision(self):
        for constant, maximum, reason in (
            ("MAX_RULES", 1, "rule limit"),
            ("MAX_COMPARISONS", 1, "comparison budget"),
            ("MAX_PIECES", 1, "piece limit"),
            ("MAX_CPU_SECONDS", 0, "CPU budget"),
            ("MAX_PREFIXES", 0, "source expansion limit"),
        ):
            with self.subTest(constant=constant), patch.object(model, constant, maximum):
                preview = model.preview_insert(self.proposal, self.rules, at=1)
                self.assertEqual((preview.status, preview.pieces, preview.reason), ("incomplete", (), reason))
                self.assertEqual(preview.total_rules, 2)
                self.assertLessEqual(preview.rules_considered, preview.total_rules)

    def test_invalid_placement_is_rejected(self):
        for at in (-1, len(self.rules) + 1):
            with self.subTest(at=at), self.assertRaises(ValueError):
                model.preview_insert(self.proposal, self.rules, at=at)

    def test_interval_model_agrees_with_first_match_on_small_synthetic_inputs(self):
        """Compare the interval partition to a point model only over a 16-address test range."""
        rng = random.Random(77)
        pool = tuple(f"203.0.113.{i}/{bits}" for bits in (29, 30, 31, 32) for i in range(0, 16, 2 ** (32 - bits)))
        address_space = IPv4Network("203.0.113.0/28")
        for case in range(20):
            current = tuple(rule(f"r{i}", *rng.sample(pool, 2), active=bool(rng.randrange(2))) for i in range(4))
            proposed = rule("p", *rng.sample(pool, 3), action="deny")
            at = rng.randrange(len(current) + 1)
            preview = model.preview_insert(proposed, current, at=at)
            for address in address_space:
                def matches(entry, point=address):
                    return entry.active and any(point in IPv4Network(n) for n in entry.source_cidrs)

                final = (*current[:at], proposed, *current[at:])
                pieces = [p for p in preview.pieces if IPv4Address(p.first) <= address <= IPv4Address(p.last)]
                with self.subTest(case=case, addr=address):
                    if not matches(proposed):
                        self.assertEqual(pieces, [])
                        continue
                    piece, = pieces
                    expected_before = next((r.name for r in current if matches(r)), None)
                    expected_after = next(r.name for r in final if matches(r))
                    self.assertEqual((piece.before.rule, piece.after.rule), (expected_before, expected_after))


if __name__ == "__main__":
    unittest.main()
