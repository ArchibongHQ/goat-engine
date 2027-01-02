#!/usr/bin/env python3
"""Searched prefix proof for a lawful three odds empty.

Generation 1217 shape, 2 Jan 2027: 135 qualified Tier 1 legs,
132 admitted after three named parity exclusions, and the
optimizer searched only its standing ranked prefix of 24 clean
legs (Peter confirmed Option A on 30 Dec 2026; the prefix is
never widened here). The searched prefix cannot reach 3.00,
although legs beyond the prefix could. The funnel census must
judge the pool the optimizer actually searched, proved by the
optimizer, and keep alarming when that proof is missing, the
searched pool can reach the band, the prefix does not match
the configured 24, a parity exclusion is unnamed, or a leg
beyond the prefix outranked the prefix tail.
"""
import copy
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import funnel_census as fc  # noqa: E402
import slip_builder as sb  # noqa: E402
import three_odds_optimizer as opt  # noqa: E402

CFG = sb.load_config()
CATS = {row["name"]: row for row in CFG["categories"]}
BUILD = CATS["three_odds"]["build"]
BAND_REASON = (
    "135 qualified leg(s) but 0 shipped: no slip: book test "
    "failed: band unreachable: no clean 2 to 5 leg combination "
    "reaches 3.00 inside [3.00, 4.00); skip day, no code, "
    "never padded; ships empty, never padded")


def leg(eid, odds, c_hat):
    return {"eventId": eid, "ft_over15_odds": odds,
            "odds": odds, "c_hat": c_hat,
            "p_model_pct": c_hat,
            "p_market_pct": round(100.0 / odds - 3.0, 1),
            "league": "Test League", "kickoff_wat": "20:00",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5"}


def admitted_pool():
    # Top 24 by estimated chance are short priced: their best
    # five multiply below 3.00. The remaining admitted legs are
    # longer priced, so the full admitted pool maximum is above
    # 3.00 even though the searched prefix cannot reach it.
    pool = [leg("top%03d" % i, 1.20, 90.0 - i * 0.1)
            for i in range(24)]
    pool += [leg("rest%03d" % i, 1.45, 60.0 - i * 0.01)
             for i in range(108)]
    return pool


def gen_proof():
    pool = admitted_pool()
    result = opt.optimize(pool, BUILD)
    assert not result["book"], result
    excluded = {"x1": ["verdict_r25"],
                "x2": ["slip_contract:release_gate:audit_blocked"],
                "x3": ["verdict_r25"]}
    proof = sb._tier1_pool_proof(
        pool, excluded, {}, BUILD, qualified=135,
        parity_checked=True)
    searched = result.get("searched_pool_proof")
    if searched is not None:
        proof["searched_pool_proof"] = searched
    return proof, result


def cards(count=20):
    return [{
        "eventId": "sr:match:1217%04d" % i,
        "verdict": "SELECTION", "slip_eligible": True,
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.30,
        "xg_kind": "real" if i % 2 else "model",
        "attack_rating": 0.8 + i / 100.0,
        "combined_xg": 1.8 + i / 50.0,
    } for i in range(count)]


def census_for(proof, category="three_odds"):
    slip = {"category": category, "legs": [],
            "qualified": 135, "empty_reason": BAND_REASON,
            "pool_counts": {"eligible": 140, "qualified": 135,
                            "legs": 0}}
    if proof is not None:
        slip["tier1_pool_proof"] = proof
    board = {"cards": cards(), "clean_qualified": 135,
             "oracle_card": {"families": {"goals": 44}},
             "slips": [slip]}
    return fc.build_funnel_census(board)


def oracle_alarms(census):
    return [entry for entry in census["alarms"]
            if entry["code"] == "oracle_fills_goat_empty"]


class SearchedPoolProofTests(unittest.TestCase):
    def test_optimizer_returns_searched_prefix_proof(self):
        _proof, result = gen_proof()
        searched = result.get("searched_pool_proof")
        self.assertIsInstance(searched, dict, result.keys())
        self.assertEqual(searched["search_pool"], 24)
        self.assertEqual(searched["clean_count"], 132)
        self.assertEqual(searched["searched_count"], 24)
        self.assertEqual(len(searched["searched_leg_odds"]), 24)
        self.assertTrue(all(
            price == 1.20
            for price in searched["searched_leg_odds"]))
        self.assertLess(searched["searched_max_product"], 3.00)
        self.assertAlmostEqual(
            searched["searched_max_product"], 1.20 ** 5, places=4)
        self.assertEqual(
            searched["excluded_beyond_prefix_count"], 108)
        self.assertIs(
            searched["no_excluded_outranked_prefix_tail"], True)
        self.assertLessEqual(
            searched["prefix_tail_rank_key"],
            searched["best_excluded_rank_key"])

    def test_gen_shape_is_lawful_warning_not_alarm(self):
        proof, _result = gen_proof()
        self.assertEqual(proof["qualified_count"], 135)
        self.assertEqual(proof["admitted_count"], 132)
        self.assertEqual(proof["excluded_count"], 3)
        # Full admitted maximum reaches past the band; only the
        # searched prefix proof makes this empty lawful.
        self.assertGreaterEqual(
            proof["max_reachable_combined_odds"], 3.00)
        for category in ("three_odds", "three_odds_enhanced"):
            census = census_for(copy.deepcopy(proof), category)
            self.assertEqual(oracle_alarms(census), [], category)
            warnings = [entry for entry in census["warnings"]
                        if entry["code"]
                        == "lawful_band_unreachable"]
            self.assertEqual(len(warnings), 1, category)
            message = warnings[0]["message"]
            self.assertIn("135 qualified", message)
            self.assertIn("132 admitted", message)
            self.assertIn("3 excluded", message)
            self.assertIn("24", message)
            self.assertIn("no code", message)

    def test_missing_searched_proof_keeps_alarm(self):
        proof, _result = gen_proof()
        proof.pop("searched_pool_proof", None)
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_reachable_searched_pool_keeps_alarm(self):
        proof, _result = gen_proof()
        searched = proof["searched_pool_proof"]
        searched["searched_leg_odds"] = [1.45] * 24
        searched["searched_max_product"] = round(1.45 ** 5, 4)
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_stamped_searched_maximum_mismatch_keeps_alarm(self):
        proof, _result = gen_proof()
        proof["searched_pool_proof"]["searched_max_product"] = 2.10
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_prefix_not_matching_config_keeps_alarm(self):
        for field, value in (("search_pool", 10),
                             ("searched_count", 10)):
            proof, _result = gen_proof()
            proof["searched_pool_proof"][field] = value
            census = census_for(proof)
            self.assertEqual(len(oracle_alarms(census)), 1, field)
        proof, _result = gen_proof()
        proof["configured_search_pool"] = 10
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_unnamed_parity_exclusion_keeps_alarm(self):
        for reasons in ({}, {"verdict_r25": 1},
                        {"": 3}, {"verdict_r25": 0}):
            proof, _result = gen_proof()
            proof["exclusion_reasons"] = reasons
            census = census_for(proof)
            self.assertEqual(len(oracle_alarms(census)), 1, reasons)

    def test_excluded_leg_outranking_tail_keeps_alarm(self):
        proof, _result = gen_proof()
        searched = proof["searched_pool_proof"]
        searched["best_excluded_rank_key"] = [
            searched["prefix_tail_rank_key"][0] - 1.0,
        ] + list(searched["prefix_tail_rank_key"][1:])
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)
        proof, _result = gen_proof()
        proof["searched_pool_proof"][
            "no_excluded_outranked_prefix_tail"] = False
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_clean_count_mismatch_keeps_alarm(self):
        proof, _result = gen_proof()
        proof["searched_pool_proof"]["clean_count"] = 20
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)
        proof, _result = gen_proof()
        proof["searched_pool_proof"]["clean_count"] = 200
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_searched_prices_outside_admitted_keep_alarm(self):
        proof, _result = gen_proof()
        searched = proof["searched_pool_proof"]
        # 1.21 never appears in the admitted pool, and the
        # stamped maximum is kept honest for those prices, so
        # only the admitted-pool cross-check can catch it.
        searched["searched_leg_odds"] = [1.21] * 24
        searched["searched_max_product"] = round(1.21 ** 5, 4)
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_slip_builder_stamps_searched_proof(self):
        pool = admitted_pool()
        ranked = pool + [leg("x%d" % i, 1.30, 50.0)
                         for i in range(1, 4)]
        verdicts = {row["eventId"]: {
            "eventId": row["eventId"], "verdict": "SELECTION"}
            for row in ranked}
        excluded = {"x1": ["verdict_r25"],
                    "x2": ["verdict_r25"],
                    "x3": ["verdict_r25"]}
        proof_sink = {}
        with mock.patch.object(
                sb, "_tier1_rate_board",
                return_value=([], list(ranked), {}, [], verdicts)), \
                mock.patch.object(
                    sb, "_tier1_parity_admitted",
                    return_value=(list(pool), dict(excluded))):
            legs, qualified, shortfall, _notes = \
                sb._build_tier1_calibrated_pool(
                    copy.deepcopy(CATS["three_odds"]), [], CFG,
                    events=[{"eventId": "top000"}],
                    tier1_proof_sink=proof_sink)
        self.assertEqual(legs, [])
        self.assertEqual(qualified, 135)
        self.assertIn("band unreachable", shortfall)
        self.assertEqual(proof_sink["configured_search_pool"], 24)
        searched = proof_sink.get("searched_pool_proof")
        self.assertIsInstance(searched, dict, proof_sink.keys())
        self.assertEqual(searched["search_pool"], 24)
        self.assertEqual(searched["clean_count"], 132)
        self.assertEqual(searched["searched_count"], 24)
        self.assertLess(searched["searched_max_product"], 3.00)
        census = census_for(copy.deepcopy(proof_sink))
        self.assertEqual(oracle_alarms(census), [])


if __name__ == "__main__":
    unittest.main()
