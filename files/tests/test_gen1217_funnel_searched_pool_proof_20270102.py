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
import json
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import funnel_census as fc  # noqa: E402
import goals_rich  # noqa: E402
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


def gen_proof(category="three_odds"):
    pool = admitted_pool()
    build = CATS[category]["build"]
    if category == "three_odds_enhanced":
        import three_odds_enhanced as enhanced
        for row in pool:
            row["btts_implied"] = None
            row["fh_over05_implied"] = None
            row["shadow_score"] = enhanced.shadow_score(
                row)["shadow_score"]
        build = dict(build)
        build["optimizer"] = dict(
            build.get("optimizer") or {},
            objective_key="shadow_score")
    result = opt.optimize(
        pool, build, priority_fn=goals_rich.priority,
        bonus_fn=lambda row: goals_rich.bonus("three_odds", row))
    assert not result["book"], result
    excluded = {"x1": ["verdict_r25"],
                "x2": ["slip_contract:release_gate:audit_blocked"],
                "x3": ["verdict_r25"]}
    proof = sb._tier1_pool_proof(
        pool, excluded, {}, build, qualified=135,
        parity_checked=True)
    proof["agreement_event_ids"] = []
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


def census_for(proof, category="three_odds", qualified=135):
    slip = {"category": category, "legs": [],
            "qualified": qualified, "empty_reason": BAND_REASON,
            "pool_counts": {"eligible": qualified + 5,
                            "qualified": qualified,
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
            category_proof, _result = gen_proof(category)
            # The proof reaches the census through slips.json,
            # so the lawful shape must survive a JSON round trip.
            category_proof = json.loads(
                json.dumps(category_proof))
            census = census_for(category_proof, category)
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

    def test_proof_carries_every_admitted_leg_identity(self):
        proof, _result = gen_proof()
        searched = proof["searched_pool_proof"]
        self.assertEqual(len(proof["admitted_legs"]), 132)
        self.assertEqual(len(searched["searched_legs"]), 24)
        self.assertEqual(
            len(searched["beyond_prefix_legs"]), 108)
        self.assertEqual(searched["rejected_legs"], [])
        identities = [
            row["eventId"] for row in
            searched["searched_legs"]
            + searched["beyond_prefix_legs"]]
        self.assertEqual(
            sorted(identities),
            sorted(row["eventId"]
                   for row in proof["admitted_legs"]))
        self.assertEqual(
            [row["eventId"]
             for row in searched["searched_legs"]],
            ["top%03d" % i for i in range(24)])

    def test_clean_count_hiding_admitted_legs_keeps_alarm(self):
        # Internal consistency alone used to pass this shape:
        # clean 24, searched 24, beyond 0, although 108 of the
        # 132 admitted legs were accounted nowhere.
        proof, _result = gen_proof()
        searched = proof["searched_pool_proof"]
        searched["clean_count"] = 24
        searched["excluded_beyond_prefix_count"] = 0
        searched["best_excluded_rank_key"] = None
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_invented_rank_keys_keep_alarm(self):
        proof, _result = gen_proof()
        searched = proof["searched_pool_proof"]
        tail = list(searched["prefix_tail_rank_key"])
        tail[0] = -999.0
        searched["prefix_tail_rank_key"] = tail
        best = list(searched["best_excluded_rank_key"])
        best[0] = -998.0
        searched["best_excluded_rank_key"] = best
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_swapped_searched_and_beyond_leg_keeps_alarm(self):
        proof, _result = gen_proof()
        searched = proof["searched_pool_proof"]
        searched["searched_legs"][0], \
            searched["beyond_prefix_legs"][0] = \
            searched["beyond_prefix_legs"][0], \
            searched["searched_legs"][0]
        census = census_for(proof)
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_missing_or_unknown_leg_identity_keeps_alarm(self):
        proof, _result = gen_proof()
        proof["searched_pool_proof"][
            "beyond_prefix_legs"].pop()
        self.assertEqual(
            len(oracle_alarms(census_for(proof))), 1)
        proof, _result = gen_proof()
        proof["searched_pool_proof"]["searched_legs"][0][
            "eventId"] = "invented001"
        self.assertEqual(
            len(oracle_alarms(census_for(proof))), 1)
        proof, _result = gen_proof()
        proof["searched_pool_proof"]["searched_legs"][1] = \
            copy.deepcopy(
                proof["searched_pool_proof"]["searched_legs"][0])
        self.assertEqual(
            len(oracle_alarms(census_for(proof))), 1)

    def test_invented_ranking_input_keeps_alarm(self):
        # A beyond leg quietly demoted in the searched proof,
        # while the admitted record still carries its real
        # estimated chance, must not earn the lawful warning.
        for field, value in (("c_hat", 1.0),
                             ("odds", 1.01),
                             ("agreement", True),
                             ("bonus_pts", 1.5),
                             ("priority_class", 0),
                             ("tier1_penalty_pts", 500.0)):
            proof, _result = gen_proof()
            proof["searched_pool_proof"][
                "beyond_prefix_legs"][0][field] = value
            census = census_for(proof)
            self.assertEqual(
                len(oracle_alarms(census)), 1, field)
        # A consistent invented named-tier pair on a neutral
        # league is still invented: the census recomputes the
        # bonus and priority class from the league identity.
        proof, _result = gen_proof()
        beyond = proof["searched_pool_proof"][
            "beyond_prefix_legs"][0]
        beyond["bonus_pts"] = 1.5
        beyond["priority_class"] = 0
        self.assertEqual(
            len(oracle_alarms(census_for(proof))), 1)

    def test_rejected_admitted_leg_named_and_accounted(self):
        pool = admitted_pool()
        pool[0] = dict(pool[0], arbiter_final=True)
        rejected_leg = leg("rej001", 1.45, 60.0)
        rejected_leg["thin_data"] = True
        alternative = leg("top000", 1.45, 60.0)
        alternative["outcome"] = "Over 2.5"
        alternative["specifier"] = "total=2.5"
        unpriced = leg("rej002", 1.45, 60.0)
        unpriced["ft_over15_odds"] = None
        unpriced["odds"] = None
        pool = pool + [rejected_leg, alternative, unpriced]
        result = opt.optimize(
            pool, BUILD, priority_fn=goals_rich.priority,
            bonus_fn=lambda row: goals_rich.bonus(
                "three_odds", row))
        excluded = {"x1": ["verdict_r25"],
                    "x2": ["verdict_r25"],
                    "x3": ["verdict_r25"]}
        proof = sb._tier1_pool_proof(
            pool, excluded, {}, BUILD, qualified=138,
            parity_checked=True)
        proof["agreement_event_ids"] = []
        proof["searched_pool_proof"] = \
            result["searched_pool_proof"]
        rejected = proof["searched_pool_proof"]["rejected_legs"]
        self.assertEqual(
            [(row["eventId"], row["reject_reason"])
             for row in rejected],
            [("rej001", "thin_data"),
             ("top000", "signed_final_alternative"),
             ("rej002", "no_odds")])
        census = census_for(
            copy.deepcopy(proof), qualified=138)
        self.assertEqual(oracle_alarms(census), [])
        for mutate in (
                lambda rows: rows.clear(),
                lambda rows: rows[0].update(
                    reject_reason="made_up_reason"),
                lambda rows: rows[0].update(
                    eventId="invented001"),
                lambda rows: rows[0].update(thin_data=False)):
            hostile = copy.deepcopy(proof)
            mutate(hostile["searched_pool_proof"]
                   ["rejected_legs"])
            census = census_for(hostile, qualified=138)
            self.assertEqual(len(oracle_alarms(census)), 1)

    def test_tampered_btts_implied_beyond_prefix_keeps_alarm(self):
        # Only btts_implied changes on one beyond prefix leg,
        # from absent to a value below the boost floor, so the
        # recomputed shadow score and rank key stay honest.
        # The admitted record still carries the absent value,
        # so the proof leg no longer matches the admitted leg
        # and the empty keeps its alarm.
        proof, _result = gen_proof("three_odds_enhanced")
        beyond = proof["searched_pool_proof"][
            "beyond_prefix_legs"][0]
        self.assertIsNone(beyond["btts_implied"])
        beyond["btts_implied"] = 10.0
        census = census_for(
            json.loads(json.dumps(proof)),
            "three_odds_enhanced")
        self.assertEqual(len(oracle_alarms(census)), 1)

    def test_slip_builder_stamps_searched_proof(self):
        for category in ("three_odds", "three_odds_enhanced"):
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
                    return_value=([], list(ranked), {}, [],
                                  verdicts)), \
                    mock.patch.object(
                        sb, "_tier1_parity_admitted",
                        return_value=(list(pool),
                                      dict(excluded))):
                legs, qualified, shortfall, _notes = \
                    sb._build_tier1_calibrated_pool(
                        copy.deepcopy(CATS[category]), [], CFG,
                        events=[{"eventId": "top000"}],
                        tier1_proof_sink=proof_sink)
            self.assertEqual(legs, [], category)
            self.assertEqual(qualified, 135, category)
            self.assertIn("band unreachable", shortfall, category)
            self.assertEqual(
                proof_sink["configured_search_pool"], 24, category)
            self.assertEqual(
                proof_sink["agreement_event_ids"], [], category)
            searched = proof_sink.get("searched_pool_proof")
            self.assertIsInstance(
                searched, dict, proof_sink.keys())
            self.assertEqual(searched["search_pool"], 24, category)
            self.assertEqual(searched["clean_count"], 132, category)
            self.assertEqual(
                searched["searched_count"], 24, category)
            self.assertLess(
                searched["searched_max_product"], 3.00, category)
            census = census_for(
                json.loads(json.dumps(proof_sink)), category)
            self.assertEqual(oracle_alarms(census), [], category)


if __name__ == "__main__":
    unittest.main()
