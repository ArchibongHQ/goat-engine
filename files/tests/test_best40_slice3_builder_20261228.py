"""Best 40 slice 3 builder, Peter 28 Dec 2026.

Settled ranking, refill, exact agreement and optional gate.
Forty is a cap, never a quota, none padded. Short or empty
rows print the reason named and carry no code and no link.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_slips  # noqa: E402
import best40_builder  # noqa: E402
import slip_builder  # noqa: E402


def goat_leg(i, p=0.8, odds=1.5, kickoff="2026-12-28T18:00:00"):
    return {"engine": "goat", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "market_id": "m1",
            "booking_identity_fault": None, "odds": odds,
            "probability": p, "implied_prob": max(0.01, p - 0.05),
            "lower_bound_ev": -0.05, "kickoff": kickoff}


def oracle_leg(i, p=0.8, odds=1.5, tier=0, family="goals",
               strength=0.9, p_stats=0.8, delta=0.1,
               kickoff="2026-12-28T18:00:00", market="Over/Under",
               specifier="total=1.5", outcome="Over 1.5"):
    return {"engine": "oracle", "event_id": "e%d" % i,
            "market": market, "specifier": specifier,
            "outcome": outcome, "market_id": "m1",
            "booking_identity_fault": None, "odds": odds,
            "probability": p, "implied_prob": max(0.01, p - 0.05),
            "lower_bound_ev": -0.05, "kickoff": kickoff,
            "data_tier": tier, "story_family": family,
            "story_strength": strength, "p_stats": p_stats,
            "delta_p": delta, "rankable": True,
            "unrankable_reason": None}


def fixture(goat=None, oracle=None, stamped=False):
    exact = bool(goat and oracle and (
        goat["market"], goat["specifier"], goat["outcome"]) == (
        oracle["market"], oracle["specifier"], oracle["outcome"]))
    return {"goat": goat, "oracle": oracle, "agreement": {
        "exact": exact,
        "goat_probability": goat["probability"] if goat else None,
        "oracle_probability": oracle["probability"] if oracle else None,
        "gap": (abs(goat["probability"] - oracle["probability"])
                if goat and oracle else None),
        "stamped": stamped, "strong": False}}


def final(i, p=0.8, odds=1.5, engine="goat",
          kickoff="2026-12-28T18:00:00"):
    return {"source": "arbiter_final", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": odds, "market_id": "m1",
            "booking_identity_fault": None, "probability": p,
            "implied_prob": max(0.01, p - 0.05),
            "lower_bound_ev": -0.05,
            "kickoff": kickoff, "chosen_engine": engine,
            "slip_score": 50.0, "tags": []}


def ids(row):
    return [leg["event_id"] for leg in row["legs"]]


class OracleRankTest(unittest.TestCase):
    def test_weak_story_high_probability_does_not_jump(self):
        rows = [fixture(oracle=oracle_leg(1, p=0.99, strength=0.1,
                                         p_stats=0.99)),
                fixture(oracle=oracle_leg(2, p=0.61, strength=0.95,
                                         p_stats=0.61))]
        out = best40_builder.build_best40(rows, [])
        self.assertEqual(ids(out["oracle_best_40"]), ["e2", "e1"])

    def test_tier_first_and_strength_percentile_inside_family(self):
        rows = [fixture(oracle=oracle_leg(1, tier=1, strength=0.99)),
                fixture(oracle=oracle_leg(2, tier=0, strength=0.2,
                                         family="corners")),
                fixture(oracle=oracle_leg(3, tier=0, strength=0.8,
                                         family="goals"))]
        out = best40_builder.build_best40(rows, [])
        # Tier 0 before tier 1. Inside tier 0 each leg is the
        # strongest of its own family, so stats chance decides.
        self.assertEqual(ids(out["oracle_best_40"])[-1], "e1")
        self.assertEqual(set(ids(out["oracle_best_40"])[:2]),
                         {"e2", "e3"})

    def test_strength_absent_fallback_and_unrankable_excluded(self):
        absent = oracle_leg(1, strength=None, p_stats=0.7, delta=0.2)
        absent2 = oracle_leg(2, strength=None, p_stats=0.7, delta=0.05)
        bad = oracle_leg(3)
        bad["rankable"] = False
        bad["unrankable_reason"] = "oracle_rank_fields_missing: p_stats"
        bad["p_stats"] = None
        out = best40_builder.build_best40(
            [fixture(oracle=absent), fixture(oracle=absent2),
             fixture(oracle=bad)], [])
        row = out["oracle_best_40"]
        self.assertEqual(ids(row), ["e1", "e2"])
        self.assertEqual(row["census"]["unrankable"], 1)
        self.assertIn("unrankable", " ".join(row["notes"]))


class GoatAndArbiterTest(unittest.TestCase):
    def test_goat_probability_edge_kickoff_ties(self):
        rows = [fixture(goat=goat_leg(1, p=0.8, odds=1.4)),
                fixture(goat=goat_leg(2, p=0.8, odds=1.6)),
                fixture(goat=goat_leg(3, p=0.9, odds=1.2))]
        out = best40_builder.build_best40(rows, [])
        self.assertEqual(ids(out["goat_best_40"]), ["e3", "e2", "e1"])
        self.assertTrue(all(leg["engine"] == "goat"
                            for leg in out["goat_best_40"]["legs"]))

    def test_arbiter_takes_no_unsigned_engine_leg(self):
        rows = [fixture(goat=goat_leg(1, p=0.99),
                        oracle=oracle_leg(1, p=0.99))]
        out = best40_builder.build_best40(rows, [final(2, p=0.7)])
        self.assertEqual(ids(out["arbiter_best_40"]), ["e2"])
        self.assertEqual(
            out["arbiter_best_40"]["legs"][0]["engine"], "arbiter")
        self.assertEqual(
            out["arbiter_best_40"]["census"]["chosen_engine_split"],
            {"goat": 1, "oracle": 0})


class CombinedRefillTest(unittest.TestCase):
    def test_twenty_twenty_no_fixture_twice_refill(self):
        rows = []
        for i in range(1, 46):
            rows.append(fixture(
                goat=goat_leg(i, p=0.99 - i * 0.001),
                oracle=oracle_leg(i, strength=1.0 - i * 0.01,
                                  p_stats=0.9 - i * 0.001)))
        out = best40_builder.build_best40(rows, [])
        row = out["oracle_goat_best_40"]
        self.assertEqual(len(row["legs"]), 40)
        self.assertEqual(len(set(ids(row))), 40)
        engines = [leg["engine"] for leg in row["legs"]]
        self.assertEqual(engines.count("oracle"), 20)
        self.assertEqual(engines.count("goat"), 20)
        self.assertIsNone(row["shortfall"])

    def test_half_runs_out_ships_short_named_no_padding(self):
        rows = [fixture(goat=goat_leg(i, p=0.9 - i * 0.01),
                        oracle=oracle_leg(i) if i <= 3 else None)
                for i in range(1, 26)]
        out = best40_builder.build_best40(rows, [])
        row = out["oracle_goat_best_40"]
        engines = [leg["engine"] for leg in row["legs"]]
        self.assertEqual(engines.count("oracle"), 3)
        self.assertEqual(engines.count("goat"), 20)
        self.assertIn("oracle half short", row["shortfall"])
        self.assertNotIn("code", row)
        self.assertNotIn("link", row)


class AgreementTest(unittest.TestCase):
    def test_exact_only_near_excluded_both_chances_printed(self):
        rows = [
            fixture(goat=goat_leg(1, p=0.8),
                    oracle=oracle_leg(1, p=0.7), stamped=True),
            fixture(goat=goat_leg(2, p=0.9),
                    oracle=oracle_leg(2, p=0.9, outcome="Under 1.5")),
            fixture(goat=goat_leg(3, p=0.9), oracle=None),
            fixture(goat=goat_leg(4, p=0.75),
                    oracle=oracle_leg(4, p=0.85)),
        ]
        out = best40_builder.build_best40(rows, [])
        row = out["agreement_best_40"]
        # Weaker chance first: e1 weaker 0.7, e4 weaker 0.75.
        self.assertEqual(ids(row), ["e4", "e1"])
        leg = row["legs"][1]
        self.assertEqual(leg["goat_probability"], 0.8)
        self.assertEqual(leg["oracle_probability"], 0.7)
        self.assertAlmostEqual(leg["agreement_gap"], 0.1)
        self.assertTrue(leg["agreement_stamped"])
        self.assertEqual(row["census"]["exact"], 2)
        self.assertEqual(row["census"]["near_excluded"], 1)
        self.assertEqual(row["census"]["oracle_no_bet"], 1)


class HonestyTest(unittest.TestCase):
    def test_oracle_zero_empty_reasons_no_code_no_link(self):
        rows = [fixture(goat=goat_leg(i)) for i in range(1, 5)]
        out = best40_builder.build_best40(rows, [final(i)
                                                for i in range(1, 5)])
        for key in ("oracle_best_40", "agreement_best_40"):
            row = out[key]
            self.assertEqual(row["legs"], [])
            self.assertIn("oracle pool 0", row["shortfall"])
            self.assertNotIn("code", row)
            self.assertNotIn("link", row)
        self.assertEqual(len(out["goat_best_40"]["legs"]), 4)
        self.assertIn("short", out["goat_best_40"]["shortfall"])

    def test_unknown_origin_and_identity_fault_excluded_named(self):
        mystery = goat_leg(1)
        mystery["engine"] = "mystery"
        fault = goat_leg(2)
        fault["booking_identity_fault"] = "booking_identity_unbindable"
        rows = [fixture(goat=mystery), fixture(goat=fault),
                fixture(goat=goat_leg(3))]
        out = best40_builder.build_best40(rows, [])
        row = out["goat_best_40"]
        self.assertEqual(ids(row), ["e3"])
        self.assertEqual(row["census"]["unknown_origin"], 1)
        self.assertEqual(row["census"]["identity_fault"], 1)

    def test_cap_forty_and_no_padding(self):
        rows = [fixture(goat=goat_leg(i, p=0.99 - i * 0.001))
                for i in range(1, 60)]
        out = best40_builder.build_best40(rows, [])
        self.assertEqual(len(out["goat_best_40"]["legs"]), 40)
        self.assertEqual(len(out["oracle_best_40"]["legs"]), 0)


class WiringTest(unittest.TestCase):
    def test_arbiter_slips_builds_legs_bookable(self):
        rows = [fixture(goat=goat_leg(1), oracle=oracle_leg(1))]
        slips = {s["key"]: s for s in arbiter_slips.build_slips(
            [final(1)], engine_legs=rows)}
        row = slips["oracle_best_40"]
        self.assertEqual(len(row["legs"]), 1)
        # Slice 4 booking: a Best 40 row with legs is bookable.
        self.assertTrue(row["bookable"])
        self.assertEqual(row["legs"][0]["engine"], "oracle")

    def test_arbiter_slips_without_engine_legs_empty_named(self):
        slips = {s["key"]: s for s in arbiter_slips.build_slips(
            [final(1)])}
        row = slips["oracle_best_40"]
        self.assertEqual(row["legs"], [])
        self.assertIn("no engine legs supplied", row["empty_reason"])
        self.assertFalse(row["bookable"])


class GenericBuilderWiringTest(unittest.TestCase):
    def test_rows_from_verdict_stamps_and_generic_leg(self):
        verdicts = [{
            "eventId": "e1", "home": "A", "away": "B",
            "verdict": "SELECTION",
            "arbiter": {"chosen_engine": "oracle",
                        "engine_legs": fixture(
                            goat=goat_leg(1), oracle=oracle_leg(1))}}]
        rows, by_event = slip_builder._best40_rows_from_verdicts(
            verdicts)
        self.assertEqual(len(rows["oracle_best_40"]["legs"]), 1)
        self.assertEqual(len(rows["arbiter_best_40"]["legs"]), 1)
        leg = slip_builder._best40_generic_leg(
            rows["oracle_best_40"]["legs"][0], by_event)
        self.assertEqual(leg["eventId"], "e1")
        self.assertEqual(leg["engine_origin"], "oracle")
        self.assertEqual(leg["bookAs"]["market_name"], "Over/Under")

    def test_no_stamp_no_rows(self):
        rows, _ = slip_builder._best40_rows_from_verdicts(
            [{"eventId": "e1", "verdict": "SELECTION"}])
        self.assertIsNone(rows)


if __name__ == "__main__":
    unittest.main()
