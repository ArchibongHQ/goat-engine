"""Best 40 PR 1150 hybrid extraction, lane 4789, 28 Dec 2026.

DeepSeek PR 1150 parts extracted into the Muse builder: midrank
story percentile, recomputed Oracle rank field validation with
fields named, deterministic duplicate dedupe, rank rule and gate
class printed, agreement near reasons and odds mismatch named,
combined refill census detail. Muse shape, wiring and edge kept.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import best40_builder  # noqa: E402

def goat_leg(i, p=0.8, odds=1.5, kickoff="2026-12-28T18:00:00"):
    return {"engine": "goat", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "market_id": "m1",
            "booking_identity_fault": None, "odds": odds,
            "probability": p, "kickoff": kickoff}


def oracle_leg(i, p=0.8, odds=1.5, tier=0, family="goals",
               strength=0.9, p_stats=0.8, delta=0.1,
               kickoff="2026-12-28T18:00:00", market="Over/Under",
               specifier="total=1.5", outcome="Over 1.5"):
    return {"engine": "oracle", "event_id": "e%d" % i,
            "market": market, "specifier": specifier,
            "outcome": outcome, "market_id": "m1",
            "booking_identity_fault": None, "odds": odds,
            "probability": p, "kickoff": kickoff,
            "data_tier": tier, "story_family": family,
            "story_strength": strength, "p_stats": p_stats,
            "delta_p": delta, "rankable": True,
            "unrankable_reason": None}


def fixture(goat=None, oracle=None, stamped=False):
    return {"goat": goat, "oracle": oracle, "agreement": {
        "stamped": stamped, "strong": False}}


def final(i, p=0.8, odds=1.5, engine="goat",
          kickoff="2026-12-28T18:00:00"):
    return {"source": "arbiter_final", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": odds, "market_id": "m1",
            "booking_identity_fault": None, "probability": p,
            "kickoff": kickoff, "chosen_engine": engine}


def ids(row):
    return [leg["event_id"] for leg in row["legs"]]



class MidrankPercentileTest(unittest.TestCase):
    def test_singleton_family_not_inflated_to_top(self):
        # e1 alone in family corners strength 0.2. e2 and e3 in
        # goals, strengths 0.9 and 0.1, same p_stats. Midrank:
        # e2 percentile 0.75, e1 singleton 0.5, e3 0.25.
        rows = [fixture(oracle=oracle_leg(1, family="corners",
                                         strength=0.2, p_stats=0.8)),
                fixture(oracle=oracle_leg(2, family="goals",
                                         strength=0.9, p_stats=0.8)),
                fixture(oracle=oracle_leg(3, family="goals",
                                         strength=0.1, p_stats=0.8))]
        out = best40_builder.build_best40(rows, [])
        self.assertEqual(ids(out["oracle_best_40"]),
                         ["e2", "e1", "e3"])


class RankFieldValidationTest(unittest.TestCase):
    def test_invalid_rank_fields_unrankable_named(self):
        bad_tier = oracle_leg(1, tier=1.5)
        bad_stats = oracle_leg(2, p_stats=1.4)
        bad_family = oracle_leg(3, family="  ")
        good = oracle_leg(4, tier=0)
        out = best40_builder.build_best40(
            [fixture(oracle=bad_tier), fixture(oracle=bad_stats),
             fixture(oracle=bad_family), fixture(oracle=good)], [])
        row = out["oracle_best_40"]
        self.assertEqual(ids(row), ["e4"])
        self.assertEqual(row["census"]["unrankable"], 3)
        reasons = row["census"]["unrankable_reasons"]
        self.assertEqual(reasons.get("data_tier"), 1)
        self.assertEqual(reasons.get("p_stats"), 1)
        self.assertEqual(reasons.get("story_family"), 1)


class DuplicateDedupeTest(unittest.TestCase):
    def test_duplicate_fixture_rows_one_leg_counted(self):
        row = fixture(goat=goat_leg(1), oracle=oracle_leg(1))
        out = best40_builder.build_best40([row] * 5, [final(1)] * 3)
        self.assertEqual(ids(out["goat_best_40"]), ["e1"])
        self.assertEqual(ids(out["oracle_best_40"]), ["e1"])
        self.assertEqual(ids(out["agreement_best_40"]), ["e1"])
        self.assertEqual(ids(out["arbiter_best_40"]), ["e1"])
        self.assertEqual(
            out["goat_best_40"]["census"]["duplicate_fixtures"], 4)
        self.assertEqual(
            out["arbiter_best_40"]["census"]["duplicate_finals"], 2)

    def test_shuffled_duplicates_same_result(self):
        a = fixture(goat=goat_leg(1, p=0.9))
        b = fixture(goat=goat_leg(1, p=0.6))
        c = fixture(goat=goat_leg(2, p=0.7))
        one = best40_builder.build_best40([a, b, c], [])
        two = best40_builder.build_best40([b, c, a], [])
        self.assertEqual(ids(one["goat_best_40"]),
                         ids(two["goat_best_40"]))
        self.assertEqual(
            [leg["probability"] for leg in one["goat_best_40"]["legs"]],
            [leg["probability"] for leg in two["goat_best_40"]["legs"]])


class RowLabelsTest(unittest.TestCase):
    def test_every_row_prints_rank_rule_gate_cap(self):
        out = best40_builder.build_best40(
            [fixture(goat=goat_leg(1), oracle=oracle_leg(1))],
            [final(1)])
        for key, row in out.items():
            self.assertEqual(row["gate_class"], "optional", key)
            self.assertEqual(row["cap"], 40, key)
            self.assertTrue(row["rank_rule"], key)
        self.assertIn("story", out["oracle_best_40"]["rank_rule"])
        self.assertIn("probability",
                      out["goat_best_40"]["rank_rule"])


class AgreementDetailTest(unittest.TestCase):
    def test_near_reasons_classified_odds_mismatch_named(self):
        rows = [
            fixture(goat=goat_leg(1, p=0.8, odds=1.5),
                    oracle=oracle_leg(1, p=0.7, odds=1.6),
                    stamped=True),
            fixture(goat=goat_leg(2),
                    oracle=oracle_leg(2, market="BTTS",
                                      outcome="Yes")),
            fixture(goat=goat_leg(3),
                    oracle=oracle_leg(3, specifier="total=2.5",
                                      outcome="Over 2.5")),
            fixture(goat=goat_leg(4),
                    oracle=oracle_leg(4, outcome="Under 1.5")),
        ]
        out = best40_builder.build_best40(rows, [])
        row = out["agreement_best_40"]
        self.assertEqual(ids(row), ["e1"])
        leg = row["legs"][0]
        self.assertEqual(leg["odds"], 1.6)
        self.assertEqual(leg["odds_mismatch"], [1.5, 1.6])
        self.assertAlmostEqual(leg["weaker_probability"], 0.7)
        self.assertAlmostEqual(leg["mean_probability"], 0.75)
        near = row["census"]["near_reasons"]
        self.assertEqual(near.get("different_market"), 1)
        self.assertEqual(near.get("different_line"), 1)
        self.assertEqual(near.get("different_outcome"), 1)
        self.assertEqual(row["census"]["near_excluded"], 3)


class CombinedCensusTest(unittest.TestCase):
    def test_shared_tie_refill_collision_named(self):
        rows = []
        for i in range(1, 46):
            rows.append(fixture(
                goat=goat_leg(i, p=0.99 - i * 0.001),
                oracle=oracle_leg(i, strength=1.0 - i * 0.01,
                                  p_stats=0.9 - i * 0.001)))
        out = best40_builder.build_best40(rows, [])
        census = out["oracle_goat_best_40"]["census"]
        self.assertTrue(census["shared_fixture_ids"])
        self.assertTrue(census["rank_ties_kept_by_oracle"])
        self.assertTrue(census["refills"]["goat"]
                        or census["refills"]["oracle"])
        self.assertIn("collisions_skipped", census)


if __name__ == "__main__":
    unittest.main()
