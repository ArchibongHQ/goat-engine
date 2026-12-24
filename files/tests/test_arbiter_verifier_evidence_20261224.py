"""Arbiter and verifier evidence defects found on 24 Dec 2026.

The Arbiter fair price normalised overlapping Goal Bounds and
Excluded Goals outcomes as if they formed one partition. A leg at
odds 1.05 therefore read as fair chance 0.096 instead of about
0.95, the deterministic checker faulted it as price implausible,
and Arbiter rejected it on a false premise. The verifier also had
no Arbiter final lock of its own, so a proposed swap could replace
the signed final and only a later release gate would catch it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card
import arbiter_core
import arbiter_live
import arbiter_producers
import engine_selfcheck
from engine import goal_verifier


def fixture(market, outcomes):
    return {"raw_markets": [{
        "market_name": market, "specifier": "",
        "outcomes": [{"outcome": outcome, "odds": odds}
                     for outcome, odds in outcomes]}]}


class FairProbability(unittest.TestCase):
    def test_overlapping_goal_bounds_are_not_normalised(self):
        fx = fixture("Goal Bounds", [
            ("0-1", 8.0), ("0-2", 3.0), ("0-3", 1.7),
            ("0-4", 1.08), ("1-3+", 1.25), ("1-4+", 2.0),
            ("1-5+", 1.05), ("2-5+", 1.6)])
        leg = {"market_name": "Goal Bounds", "specifier": "",
               "outcome": "1-5+"}
        for fair in (arbiter_producers._fair_probability(fx, leg),
                     arbiter_live._fair_probability(fx, leg)):
            self.assertGreater(fair, 0.90)
            self.assertLess(fair, 0.96)

    def test_overlapping_excluded_goals_are_not_normalised(self):
        fx = fixture("Excluded Goals", [
            ("0", 1.10), ("1", 1.35), ("2", 1.55),
            ("3", 1.80), ("4", 1.15), ("5", 1.04)])
        leg = {"market_name": "Excluded Goals", "specifier": "",
               "outcome": "0"}
        self.assertGreater(
            arbiter_producers._fair_probability(fx, leg), 0.85)

    def test_partition_market_still_de_vigs(self):
        fx = fixture("1X2", [("Home", 2.0), ("Draw", 3.4),
                             ("Away", 3.8)])
        leg = {"market_name": "1X2", "specifier": "",
               "outcome": "Home"}
        fair = arbiter_producers._fair_probability(fx, leg)
        self.assertAlmostEqual(fair, 0.5 / (0.5 + 1 / 3.4 + 1 / 3.8))


class BannedDirectionAdjudication(unittest.TestCase):
    def test_both_halves_under_no_is_lawful_over_direction(self):
        # No means at least one half has two or more goals at the
        # 1.5 line. That is over direction, not an Under leg and
        # not GG-No. Yes is the banned Under side.
        self.assertFalse(arbiter_card.is_banned_leg({
            "market_name": "Both Halves Under X.5",
            "specifier": "total=1.5", "outcome": "No"}))
        self.assertTrue(arbiter_card.is_banned_leg({
            "market_name": "Both Halves Under X.5",
            "specifier": "total=1.5", "outcome": "Yes"}))
        self.assertTrue(arbiter_card.is_banned_leg({
            "market_name": "Both Halves Over X.5",
            "specifier": "total=0.5", "outcome": "No"}))
        self.assertTrue(arbiter_card.is_banned_leg({
            "market_name": "Home To Win Either Half",
            "specifier": "", "outcome": "No"}))
        self.assertTrue(arbiter_card.is_banned_leg({
            "market_name": "GG/NG", "specifier": "",
            "outcome": "No"}))


class DeterministicChecker(unittest.TestCase):
    def packet(self, a_over=None, b_over=None):
        leg_a = {"market": "Over/Under", "specifier": "total=2.5",
                 "outcome": "Over 2.5"}
        leg_b = {"market": "1X2", "specifier": "",
                 "outcome": "Home"}
        def cand(base_leg, **over):
            row = {"verdict": "pick", "leg": base_leg,
                   "evidence_ids": ["ev:sr:1:markets",
                                    "ev:sr:1:stats"],
                   "audit": {"status": "SUPPORTED", "leg": base_leg},
                   "interim_probability": 0.60,
                   "fair_probability": 0.58,
                   "coverage": {"form": "fresh"}}
            row.update(over)
            return row
        return {
            "offered_legs": [leg_a, leg_b],
            "evidence_ids": ["ev:sr:1:identity",
                             "ev:sr:1:markets",
                             "ev:sr:1:stats",
                             "ev:sr:1:verdict"],
            "candidates": {"A": cand(leg_a, **(a_over or {})),
                           "B": cand(leg_b, **(b_over or {}))}}

    def test_hard_fault_outweighs_thin_coverage(self):
        packet = self.packet(
            a_over={"coverage": {"form": "missing"}},
            b_over={"leg": {"market": "Corners",
                            "specifier": "total=9.5",
                            "outcome": "Over 9.5"},
                    "audit": {"status": "SUPPORTED",
                              "leg": {"market": "Corners",
                                      "specifier": "total=9.5",
                                      "outcome": "Over 9.5"}}})
        out = arbiter_core.deterministic_evidence_checker(packet)
        self.assertEqual(out["verdict"], "A_stands")
        self.assertTrue(out["killed_premises"])
        self.assertTrue(all(
            row["evidence_id"] != "ev:sr:1:identity"
            for row in out["killed_premises"]))

    def test_banned_direction_is_checker_fault(self):
        banned = {"market": "Over/Under",
                  "specifier": "total=2.5", "outcome": "Under 2.5"}
        packet = self.packet(b_over={
            "leg": banned,
            "audit": {"status": "SUPPORTED", "leg": banned}})
        packet["offered_legs"].append(banned)
        out = arbiter_core.deterministic_evidence_checker(packet)
        self.assertEqual(out["verdict"], "A_stands")

    def test_missing_evidence_both_abstains(self):
        packet = self.packet(
            a_over={"evidence_ids": []},
            b_over={"evidence_ids": []})
        out = arbiter_core.deterministic_evidence_checker(packet)
        self.assertEqual(out["verdict"], "abstain")

    def test_duplicate_story_coherence_does_not_double_count(self):
        a = {"story_alignment": 0.9, "coherence": 0.9,
             "coverage": {"form": "fresh"}}
        b = {"story_alignment": 0.3, "coherence": 0.3,
             "coverage": {"form": "fresh"}}
        scores = {
            "a": {"total": 27.0, "missing": [],
                  "components": {"honesty": 0.0, "coverage": 0.0,
                                 "story": 13.5,
                                 "coherence": 13.5,
                                 "price": 0.0, "freshness": 0.0}},
            "b": {"total": 9.0, "missing": [],
                  "components": {"honesty": 0.0, "coverage": 0.0,
                                 "story": 4.5,
                                 "coherence": 4.5,
                                 "price": 0.0, "freshness": 0.0}}}
        normalized = arbiter_core.normalize_like_for_like(
            a, b, scores)
        self.assertIn("coherence", normalized)
        self.assertEqual(scores["a"]["components"]["coherence"],
                         scores["b"]["components"]["coherence"])
        self.assertGreater(scores["a"]["components"]["story"],
                           scores["b"]["components"]["story"])


class VerifierFinalLock(unittest.TestCase):
    def verdict(self):
        return {
            "eventId": "sr:1", "verdict": "SELECTION",
            "market": "Goal Bounds", "specifier": "",
            "outcome": "1-5+", "odds": 1.05,
            "arbiter": {"mode": "live", "chosen_engine": "oracle",
                        "final_pick": {
                            "market": "Goal Bounds",
                            "specifier": "",
                            "outcome": "1-5+"}}}

    def test_swap_on_signed_final_becomes_labelled_proposal(self):
        action, target, trigger, reason, proposal = \
            goal_verifier.apply_arbiter_final_lock(
                "SWAP",
                {"market": "Over/Under", "specifier": "total=2.5",
                 "outcome": "Over 2.5", "odds": 1.9},
                "GOAL_STORY", "story disagrees", self.verdict())
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(target)
        self.assertEqual(trigger, "GOAL_STORY")
        self.assertIn("Arbiter final", reason)
        self.assertEqual(proposal["market"], "Over/Under")
        self.assertEqual(proposal["outcome"], "Over 2.5")

    def test_unlocked_row_swap_is_unchanged(self):
        row = self.verdict()
        row.pop("arbiter")
        target = {"market": "Over/Under", "outcome": "Over 2.5"}
        action, kept, _trigger, _reason, proposal = \
            goal_verifier.apply_arbiter_final_lock(
                "SWAP", target, "GOAL_STORY", "story disagrees", row)
        self.assertEqual(action, "SWAP")
        self.assertIs(kept, target)
        self.assertIsNone(proposal)

    def test_count_definitions_name_two_partitions(self):
        definitions = goal_verifier.verifier_count_definitions()
        self.assertIn("agree, mismatch, unverifiable and skipped",
                      definitions["rederivation_partition"])
        self.assertIn("keep, labels and proposed swaps",
                      definitions["action_partition"])
        self.assertIn("overlap", definitions["overlap"])


class SupportComposition(unittest.TestCase):
    def test_exact_counts_once_per_slip_leg(self):
        def verdict(event_id, audit, labels):
            row = {"eventId": event_id, "market": "Over/Under",
                   "specifier": "total=2.5", "outcome": "Over 2.5",
                   "odds": 1.9, "gate_labels": labels,
                   "goal_verifier": {
                       "action": "KEEP_LABELLED" if labels else "KEEP",
                       "evidence_audit": {"verdict": audit}}}
            engine_selfcheck.bind_evidence_audit(
                row["goal_verifier"]["evidence_audit"], event_id,
                row["market"], row["specifier"], row["outcome"],
                row["odds"])
            return row

        verdicts = [
            verdict("sr:1", "SUPPORTED", []),
            verdict("sr:2", "WEAKLY_SUPPORTED",
                    ["audit_weakly_supported"]),
            verdict("sr:3", "UNVERIFIABLE", ["audit_unverifiable"]),
            verdict("sr:4", "NOT_SUPPORTED",
                    ["audit_not_supported"]),
        ]
        slips = [{"name": "Steady 5", "legs": [
            {"eventId": "sr:1"}, {"eventId": "sr:2"},
            {"eventId": "sr:3"}, {"eventId": "sr:4"},
            {"eventId": "sr:missing"}]}]
        composition = engine_selfcheck.support_composition(
            slips, verdicts)
        self.assertEqual(composition["Steady 5"], {
            "legs": 5, "supported": 1, "weakly_supported": 1,
            "unverifiable": 1, "not_supported": 1,
            "audit_not_supported_label": 1, "missing_verdict": 1,
            "leg_mismatch": 0})


if __name__ == "__main__":
    unittest.main()
