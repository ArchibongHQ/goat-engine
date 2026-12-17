"""F-329: verifier supported=0 root cause and label/D12 split."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "engine"))

from engine.phase5_checks import honest_counts, leg_outcome  # noqa: E402
from engine.goat_verifier_rederive import check_slip_arithmetic  # noqa: E402


def leg(verdict="MISMATCH", **statuses):
    checks = {c: {"status": "AGREE"} for c in
              ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10")}
    for code, status in statuses.items():
        checks[code] = {"status": status}
    return {"verdict": verdict, "checks": checks}


class TestSplit(unittest.TestCase):
    def test_model_disagreement_is_not_contradiction(self):
        out = leg_outcome(leg(D5="DISAGREE", D6="DISAGREE"))
        self.assertEqual(out["integrity"], "SUPPORTED")
        self.assertEqual(out["model_codes"], ["D5", "D6"])

    def test_hard_disagreement_contradicts(self):
        out = leg_outcome(leg(D7="DISAGREE", D6="DISAGREE"))
        self.assertEqual(out["integrity"], "CONTRADICTED")
        self.assertEqual(out["hard_codes"], ["D7"])

    def test_hard_unknown_unverified_model_unknown_supported(self):
        self.assertEqual(leg_outcome(leg(D8="CANNOT_DERIVE"))["integrity"],
                         "UNVERIFIED")
        out = leg_outcome(leg(verdict="UNVERIFIABLE", D4="CANNOT_DERIVE"))
        self.assertEqual(out["integrity"], "SUPPORTED")
        self.assertEqual(out["model_outcome"], "UNVERIFIED")

    def test_honest_counts_exclude_no_bets(self):
        counts = honest_counts([
            leg(D6="DISAGREE"), leg(D7="DISAGREE"),
            {"verdict": "NO_BET", "checks": {}}])
        self.assertEqual(counts["selections"], 2)
        self.assertEqual(counts["supported"], 1)
        self.assertEqual(counts["contradicted"], 1)
        self.assertEqual(counts["model_disagreement"], 1)


class TestD12(unittest.TestCase):
    def test_value_picks_approved_and_edge_ranking(self):
        legs = [{"eventId": "a"}, {"eventId": "b"}]
        by_id = {"a": {"value_edge": 9.0, "combined_score": 1.0},
                 "b": {"value_edge": 3.0, "combined_score": 99.0}}
        self.assertEqual(
            check_slip_arithmetic("Value Picks", legs, by_id), [])
        findings = check_slip_arithmetic("Value Picks", legs[::-1], by_id)
        self.assertTrue(any("value_edge" in f for f in findings))

    def test_edge_tuple_ranking(self):
        # Tuple rank values compare lexicographically (strategy
        # slips rank Long bands by edge, not story_conviction).
        legs = [{"eventId": "a", "value_edge": [75, 0.9, 0.7, 80]},
                {"eventId": "b", "value_edge": [75, 0.8, 0.7, 70]}]
        self.assertEqual(
            check_slip_arithmetic("Long 100+", legs, {}), [])

    def test_missing_rank_field_not_flagged(self):
        legs = [{"eventId": "a"}, {"eventId": "b"}]
        self.assertEqual(
            check_slip_arithmetic("Value Picks", legs, {}), [])


if __name__ == "__main__":
    unittest.main()
