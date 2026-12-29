"""Three Odds and Enhanced population proof, 29 Dec 2026.

Failing-first coverage for the empty-population defects:
- the optimizer must search the whole admitted clean pool, not a
  truncated search_pool prefix;
- a second priced option for one fixture stays searchable but may
  never be combined with itself;
- an in-band combination above the joint floor must beat a
  higher joint_c_hat combination below the floor;
- a lawful band-unreachable empty is named and the census proof
  accepts it, while a thin pool is never padded;
- feasibility mirrors the optimizer for both bands, with no 2.10
  cap, per-fixture alternatives, joint floor, and fifth-leg gate;
- Enhanced A-D pivot fields survive the optimizer unchanged;
- signed final identity is preserved and never split;
- the lawful pool sink records Three Odds and Enhanced parity;
- weak-day skips are named lawful reasons.

No network, no booking, no codes.
"""
import copy
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import empty_majority_gate as gate  # noqa: E402
import funnel_census as fc  # noqa: E402
import slip_builder as sb  # noqa: E402
import three_odds_enhanced as enhanced  # noqa: E402
import three_odds_optimizer as opt  # noqa: E402


CFG = json.load(open(os.path.join(FILES, "slips_config.json")))
CATS = {c["name"]: c for c in CFG["categories"]}
BAND_CATEGORIES = ("three_odds", "three_odds_enhanced")


def leg(eid, odds, c_hat, p_model=None, **extra):
    row = {
        "eventId": eid,
        "ft_over15_odds": odds,
        "c_hat": c_hat,
        "p_model_pct": c_hat if p_model is None else p_model,
        "p_market_pct": round(100.0 / odds - 3.0, 1),
        "league": "Test League",
        "kickoff_wat": "20:00",
    }
    row.update(extra)
    return row


def raw_leg(eid, odds, confidence=80.0, p_model=80.0):
    return {
        "eventId": eid,
        "odds": odds,
        "confidence": confidence,
        "p_model_pct": p_model,
    }


def band_config(category):
    return {"categories": [copy.deepcopy(CATS[category])]}


class PopulationSearchTests(unittest.TestCase):
    def test_full_pool_searched_beyond_search_pool_for_both(self):
        # The top 24 ranked legs are all short 1.20 and cannot reach
        # 3.00 within five legs. Two lawful 1.50 legs sit outside
        # search_pool=24 and complete the band.
        pool = [leg("short%d" % i, 1.20, 95.0) for i in range(24)]
        pool += [leg("long1", 1.50, 72.0), leg("long2", 1.50, 72.0)]
        for name in BAND_CATEGORIES:
            build = CATS[name]["build"]
            self.assertEqual(build["optimizer"]["search_pool"], 24, name)
            result = opt.optimize(pool, build)
            self.assertTrue(result["book"], (name, result))
            ids = {row["eventId"] for row in result["legs"]}
            self.assertTrue(ids & {"long1", "long2"}, (name, ids))
            self.assertGreaterEqual(result["product"], 3.0, name)
            self.assertLess(result["product"], 4.0, name)
            self.assertEqual(result["leg_count"], len(result["legs"]), name)
            expected = 1.0
            for row in result["legs"]:
                expected *= row["ft_over15_odds"]
            self.assertAlmostEqual(result["product"], expected, places=6,
                                   msg=name)

    def test_duplicate_fixture_is_alternative_not_dropped(self):
        # X at 1.30 cannot reach the band with Y and Z; X at 1.60
        # can. The second priced option for X must stay searchable
        # as an alternative and still count as a duplicate fixture.
        pool = [leg("X", 1.30, 80.0), leg("X", 1.60, 70.0),
                leg("Y", 1.50, 80.0), leg("Z", 1.50, 80.0)]
        for name in BAND_CATEGORIES:
            result = opt.optimize(pool, CATS[name]["build"])
            self.assertTrue(result["book"], (name, result))
            ids = [row["eventId"] for row in result["legs"]]
            self.assertEqual(sorted(ids), ["X", "Y", "Z"], name)
            self.assertEqual(len(ids), len(set(ids)), name)
            chosen_x = [row for row in result["legs"]
                        if row["eventId"] == "X"][0]
            self.assertEqual(chosen_x["ft_over15_odds"], 1.60, name)
            self.assertAlmostEqual(result["product"], 3.60, places=6,
                                   msg=name)
            self.assertEqual(
                result["rejected"].get("duplicate_fixture"), 1, name)

    def test_joint_floor_qualifying_combo_beats_higher_c_hat_weak(self):
        # AAA is in band with the highest joint_c_hat (0.729) but
        # its p_model joint is 0.125, below the 0.25 floor. BB is
        # also in band with a lower joint_c_hat (0.490) and a
        # p_model joint of 0.5625, so it must book instead of the
        # whole day being skipped.
        pool = [leg("A%d" % i, 1.45, 90.0, p_model=50.0)
                for i in range(3)]
        pool += [leg("B1", 1.74, 70.0, p_model=75.0),
                 leg("B2", 1.74, 70.0, p_model=75.0)]
        for name in BAND_CATEGORIES:
            result = opt.optimize(pool, CATS[name]["build"])
            self.assertTrue(result["book"], (name, result))
            self.assertEqual(
                {row["eventId"] for row in result["legs"]},
                {"B1", "B2"}, name)
            self.assertAlmostEqual(result["product"], 1.74 * 1.74,
                                   places=6, msg=name)
            self.assertAlmostEqual(result["joint"], 0.5625,
                                   places=4, msg=name)
            self.assertAlmostEqual(result["joint_c_hat"], 0.49,
                                   places=4, msg=name)

    def test_unreachable_empty_named_and_thin_never_padded(self):
        pool = [leg("a", 1.20, 80.0), leg("b", 1.35, 80.0),
                leg("c", 1.40, 80.0)]
        raw = [raw_leg(row["eventId"], row["ft_over15_odds"], 80.0, 80.0)
               for row in pool]
        for name in BAND_CATEGORIES:
            result = opt.optimize(pool, CATS[name]["build"])
            self.assertFalse(result["book"], name)
            self.assertEqual(result["legs"], [], name)
            self.assertTrue(any("band unreachable" in f and
                                "never padded" in f
                                for f in result["failed_tests"]),
                            (name, result["failed_tests"]))
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertFalse(feasible, (name, proof))
            self.assertIn("no combination inside the three to below "
                          "four band", proof, name)
            self.assertIn("3 lawful leg(s)", proof, name)

        thin_pool = [leg("clean1", 1.45, 72.0),
                     leg("clean2", 1.45, 72.0),
                     leg("thin", 1.50, 99.0, thin_data=True),
                     leg("gate", 1.60, 99.0, slip_eligible=False)]
        for name in BAND_CATEGORIES:
            result = opt.optimize(thin_pool, CATS[name]["build"])
            self.assertFalse(result["book"], name)
            self.assertEqual(result["legs"], [], name)
            self.assertEqual(result["rejected"].get("thin_data"), 1, name)
            self.assertEqual(result["rejected"].get("gate_blocked"), 1, name)
            self.assertNotIn(
                "thin", {row["eventId"] for row in result["would_be"]},
                name)

    def test_unreachable_proof_census_accepts_both_categories(self):
        odds = [1.20, 1.35, 1.40]
        admitted = [{"eventId": "e%d" % i, "ft_over15_odds": price}
                    for i, price in enumerate(odds)]
        proof = sb._tier1_pool_proof(
            admitted, {}, {},
            {"product_floor": 3.0, "cap": 5,
             "optimizer": {"min_legs": 2}},
            qualified=3, parity_checked=True)
        self.assertEqual(proof["max_reachable_combined_odds"], 2.268)
        reason = ("3 qualified leg(s) but 0 shipped: no slip: book "
                  "test failed: band unreachable: no clean 2 to 5 "
                  "leg combination reaches 3.00 inside [3.00, 4.00); "
                  "skip day, no code, never padded")
        for name in BAND_CATEGORIES:
            slip = {"category": name, "qualified": 3,
                    "tier1_pool_proof": copy.deepcopy(proof),
                    "empty_reason": reason}
            warning = fc._lawful_band_unreachable(slip, name, reason)
            self.assertIsNotNone(warning, name)
            self.assertIn("3 qualified", warning, name)
            self.assertIn("3 admitted", warning, name)
            self.assertIn("0 excluded", warning, name)
            self.assertIn("2.268", warning, name)

    def test_weak_day_skip_is_a_named_lawful_census_reason(self):
        self.assertTrue(any("weak day" in marker.lower()
                            for marker in fc.LAWFUL_EMPTY_MARKERS))


class FeasibilityMirrorTests(unittest.TestCase):
    def test_no_2_10_cap_for_both_categories(self):
        raw = [raw_leg("a", 2.30), raw_leg("b", 1.50)]
        for name in BAND_CATEGORIES:
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertTrue(feasible, (name, proof))
            self.assertIn("3.4500", proof, name)

    def test_duplicate_alternative_needed_for_band(self):
        # X's max-odds option is 2.09 but its low chance fails the
        # joint floor; X's max-chance option is 1.20 and cannot
        # reach 3.00. The middle alternative 1.50 completes 3.375
        # with Y and Z and must stay visible to feasibility.
        raw = [raw_leg("X", 1.20, 90.0, 90.0),
               raw_leg("X", 1.50, 80.0, 80.0),
               raw_leg("X", 2.09, 20.0, 20.0),
               raw_leg("Y", 1.50, 80.0, 80.0),
               raw_leg("Z", 1.50, 80.0, 80.0)]
        for name in BAND_CATEGORIES:
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertTrue(feasible, (name, proof))
            self.assertIn("3.3750", proof, name)

    def test_same_fixture_options_never_combine_with_themselves(self):
        raw = [raw_leg("X", 1.90, 90.0, 90.0),
               raw_leg("X", 1.70, 90.0, 90.0)]
        for name in BAND_CATEGORIES:
            feasible, proof = gate._feasibility(
                name, raw, band_config(name))
            self.assertFalse(feasible, (name, proof))

    def test_thin_weak_and_fifth_blocked_are_impossible_for_both(self):
        thin = [raw_leg("a", 1.20), raw_leg("b", 1.35),
                raw_leg("c", 1.40)]
        weak = [raw_leg("a", 1.45, 90.0, 50.0),
                raw_leg("b", 1.45, 90.0, 50.0),
                raw_leg("c", 1.45, 90.0, 50.0)]
        fifth = [raw_leg("a", 1.25, 80.0, 80.0),
                 raw_leg("b", 1.25, 80.0, 80.0),
                 raw_leg("c", 1.25, 80.0, 80.0),
                 raw_leg("d", 1.25, 80.0, 80.0),
                 raw_leg("e", 1.25, 80.0, 69.0)]
        for label, raw in (("thin", thin), ("weak", weak),
                           ("fifth", fifth)):
            for name in BAND_CATEGORIES:
                feasible, proof = gate._feasibility(
                    name, raw, band_config(name))
                self.assertFalse(feasible, (label, name, proof))


class EnhancedAndFinalIdentityTests(unittest.TestCase):
    def test_enhanced_ad_pivot_rules_and_fields_preserved(self):
        events = {"e1": {"odds": {"markets": [
            {"name": "GG/NG",
             "outcomes": {"Yes": 2.0, "No": 2.0}},
            {"name": "1st Half - Over/Under",
             "outcomes": {"Over 0.5": 1.4, "Under 0.5": 3.0}},
        ]}}}
        pool = [
            leg("e1", 1.45, 80.0, p_model=68.0, p_market_pct=70.0),
            leg("e2", 1.45, 80.0, p_model=85.0, p_market_pct=70.0),
            leg("e3", 1.45, 80.0, p_model=80.0, p_market_pct=75.0),
        ]
        enriched = enhanced.rank_shadow(
            enhanced.enrich_pool(pool, events, {}))
        by_id = {row["eventId"]: row for row in enriched}
        self.assertAlmostEqual(by_id["e1"]["blend"], 73.5, places=2)
        self.assertEqual(by_id["e1"]["boost"], 4.0)
        self.assertAlmostEqual(by_id["e1"]["shadow_score"], 77.5,
                               places=2)
        self.assertFalse(by_id["e1"]["demoted"])
        self.assertTrue(by_id["e2"]["demoted"])
        self.assertAlmostEqual(by_id["e2"]["shadow_score"], 63.5,
                               places=2)
        result = opt.optimize(enriched, CATS["three_odds_enhanced"]["build"])
        self.assertTrue(result["book"], result)
        selected = {row["eventId"]: row for row in result["legs"]}
        self.assertEqual(set(selected), {"e1", "e2", "e3"})
        for eid in selected:
            for field in ("blend", "blend_rank", "shadow_score",
                          "boost", "demoted", "btts_implied",
                          "fh_over05_implied", "weather", "lineups",
                          "closing_odds"):
                self.assertIn(field, selected[eid], (eid, field))
            self.assertEqual(selected[eid]["blend"],
                             by_id[eid]["blend"], eid)
            self.assertEqual(selected[eid]["shadow_score"],
                             by_id[eid]["shadow_score"], eid)

    def test_signed_final_identity_preserved_and_not_split(self):
        signed = leg(
            "final", 1.45, 80.0, p_model=80.0,
            market="Over/Under", specifier="total=1.5",
            outcome="Over 1.5", arbiter_final=True,
            arbiter={"final_pick": {
                "event_id": "final", "market": "Over/Under",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.45, "probability": 0.80}})
        pool = [signed, leg("A", 1.45, 80.0), leg("B", 1.45, 80.0),
                leg("final", 1.30, 90.0, market="1X2",
                    specifier="", outcome="Home",
                    arbiter_final=False)]
        before = copy.deepcopy(pool)
        result = opt.optimize(pool, CATS["three_odds"]["build"])
        self.assertTrue(result["book"], result)
        ids = [row["eventId"] for row in result["legs"]]
        self.assertEqual(sorted(ids), ["A", "B", "final"])
        self.assertEqual(len(ids), len(set(ids)))
        chosen = [row for row in result["legs"]
                  if row["eventId"] == "final"][0]
        self.assertEqual(chosen["market"], "Over/Under")
        self.assertEqual(chosen["specifier"], "total=1.5")
        self.assertEqual(chosen["outcome"], "Over 1.5")
        self.assertIs(chosen["arbiter_final"], True)
        self.assertEqual(chosen["arbiter"], signed["arbiter"])
        self.assertEqual(pool, before)

    def test_lawful_pool_sink_parity_for_both_categories(self):
        ranked = [{"eventId": "e1", "ft_over15_odds": 1.20,
                   "c_hat": 80.0, "p_model_pct": 80.0,
                   "p_market_pct": 78.0}]
        verdicts = {"e1": {"eventId": "e1", "verdict": "SELECTION"}}
        for name in BAND_CATEGORIES:
            lawful_sink = []
            proof_sink = {}
            with mock.patch.object(
                    sb, "_tier1_rate_board",
                    return_value=([], list(ranked), {}, [], verdicts)), \
                    mock.patch.object(
                        sb, "_tier1_parity_admitted",
                        side_effect=lambda rows, _v, _c: (
                            list(rows), {})):
                cat = copy.deepcopy(CATS[name])
                legs, qualified, shortfall, notes = \
                    sb._build_tier1_calibrated_pool(
                        cat, [], CFG, events=[],
                        lawful_pool_sink=lawful_sink,
                        tier1_proof_sink=proof_sink)
            self.assertEqual(legs, [], name)
            self.assertEqual(qualified, 1, name)
            self.assertTrue(shortfall, name)
            self.assertEqual(
                lawful_sink,
                [{"eventId": "e1", "odds": 1.20,
                  "p_model_pct": 80.0, "confidence": 80.0}],
                name)
            self.assertEqual(proof_sink.get("admitted_count"), 1, name)

    def test_build_slips_passes_lawful_sink_to_enhanced(self):
        cfg = sb.load_config()
        seen = {}

        def fake(cat, *args, **kwargs):
            seen[cat["name"]] = kwargs.get("lawful_pool_sink")
            return [], 0, "empty: test", []

        with mock.patch.object(
                sb, "_build_tier1_calibrated_pool", side_effect=fake):
            sb.build_slips([], cfg=cfg, events=[], board_type="main")
        self.assertIsInstance(seen.get("three_odds"), list)
        self.assertIsInstance(seen.get("three_odds_enhanced"), list)
        self.assertIsNot(seen["three_odds"],
                         seen["three_odds_enhanced"])


if __name__ == "__main__":
    unittest.main()
