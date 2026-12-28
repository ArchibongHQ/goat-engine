#!/usr/bin/env python3
"""Empty slip categories (11 Dec 2026 second board): Phase 5 eligibility
alignment, family best-line pools, 20,000-odds reach/distinctness,
non-senior routing and empty-reason plumbing.

Run from files/tests: python3 -m unittest test_empty_slip_categories -v
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402
import build_telegram_codes_message as telegram  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")


def line(market, market_id, outcome, odds=1.50, edge=8.0, specifier="",
         raw_prob=None):
    # Probability truth consistent by construction (Q4/Q17):
    # confidence is implied plus the claimed edge, capped, and
    # the line carries its own exact-leg SUPPORTED audit and
    # odds age, so the release gate judges the family pool
    # mechanism, not stale synthetic arithmetic.
    conf = min(92.0, round(100.0 / odds + edge, 2))
    return {"market": market, "market_id": str(market_id),
            "specifier": specifier, "outcome": outcome, "odds": odds,
            "raw_prob": conf if raw_prob is None else raw_prob,
            "combined_score": 60.0,
            "confidence": conf, "c_hat": conf,
            "value_edge": round(conf - 100.0 / odds, 2),
            "raw_edge": round(conf - 100.0 / odds, 2),
            "ev_value": round(conf * odds - 100.0, 1),
            "odds_age_hours": 1.0,
            "goal_verifier": {"action": "KEEP", "trigger": "NONE",
                "evidence_audit": {"verdict": "SUPPORTED",
                    "audited_market": market,
                    "audited_specifier": specifier,
                    "audited_outcome": outcome,
                    "audited_odds": odds}},
            # De-vigged implied near confidence: coherent leg
            # (Option A coherence quarantine, 17 Dec 2026).
            "implied_prob": round(100.0 / odds, 2),
            "score_breakdown": {"edge": 50.0 + edge, "confidence": 92,
                                "data": 70, "lowvar": 85, "news": 70,
                                "total": 60.0}}


def mk(i, edge=5.0, odds=1.50, action="KEEP", trigger="NONE",
       audit="SUPPORTED", league="Synthetic League", level="Senior",
       early=False, market="Over/Under", outcome="Over 2.5",
       market_family="totals", families=None, xg=None):
    # Confidence rises with the claimed edge but stays inside
    # the quarantine caps; value_edge and ev_value are derived
    # from confidence and odds so they always agree (Q4/Q17).
    conf = round(min(92.0, 70.0 + edge * 0.5), 2)
    v = {
        "eventId": "sr:match:920000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": league, "level": level,
        "kickoff_wat": "2026-12-12 12:00:00+01:00",
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "market_family": market_family, "market_id": "18",
        "specifier": "total=2.5", "odds": odds, "raw_prob": conf,
        "combined_score": 60.0, "confidence": conf, "c_hat": conf,
        "ev_value": round(conf * odds - 100.0, 1), "lb_ev": 0.05,
        "implied_prob": round(100.0 / odds, 2),
        "value_edge": round(conf - 100.0 / odds, 2),
        "odds_age_hours": 1.0,
        "story_pick": {"market": market, "outcome": outcome},
        "story_disagrees": False,
        "score_breakdown": {"edge": 50.0 + edge, "confidence": 92,
                            "data": 70, "lowvar": 85, "news": 70,
                            "total": 60.0},
        "thin_data": False, "early_pass_done": early, "pivoted": False,
        "bookAs": {"market_id": "18", "market_name": market,
                   "specifier": "total=2.5", "selection_desc": outcome},
        "goal_verifier": {
            "action": action, "trigger": trigger,
            "agreement": {"agree": True, "distance_pts": 1.0,
                          "evidence": "synthetic", "story_pick": None},
            # Exact-leg audit stamp (Q4/Q17), verdict as given.
            "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                               "evidence": "synthetic", "flags": [],
                               "recomputed_prob": conf,
                               "audited_market": market,
                               "audited_specifier": "total=2.5",
                               "audited_outcome": outcome,
                               "audited_odds": odds},
            "reason": "%s: synthetic" % trigger, "swap": None,
            "swap_target_audit": None},
        "evaluated_families": families or {},
    }
    if action in ("KEEP_LABELLED",):
        v["verifier_label"] = "VERIFIER_FLAG"
    if xg is not None:
        v["xg"] = xg
    return v


def cfg():
    return slip_builder.load_config(CONFIG)


def build(vs):
    with mock.patch.object(slip_builder, "_phase4_enabled",
                           return_value=True), \
            mock.patch.object(slip_builder, "_early_overnight_legs",
                              return_value=None):
        return slip_builder.build_slips(copy.deepcopy(vs), None, cfg())


def family_board(n=14):
    vs = []
    for i in range(n):
        fams = {
            # Audit 18 Dec 2026: corners legs need a sourced lambda.
            "corners": {"reason": "Corner lambdas H 5.8 / A 3.7 / "
                        "total 9.5 (last-5, n=5, synthetic)",
                        "best_line": line(
                "Corners - Over/Under", "900100", "Over 8.5",
                odds=1.60, edge=9.5 - i * 0.1, specifier="total=8.5")},
            "1x2": {"best_line": line("1X2", "1", "Home", odds=1.80,
                                      edge=9.0 - i * 0.1)},
            "draw_no_bet": {"best_line": line(
                "Draw No Bet", "11", "Home", odds=1.40, edge=2.0)},
            "double_chance": {"best_line": line(
                "Double Chance", "10", "Home or Draw", odds=1.30,
                edge=1.0)},
            # raw_prob coherent with the claimed edge: family
            # candidates rank on the post-normalise (shrunk) edge
            # since 14 Dec 2026, so an incoherent raw 70.0 at
            # implied 69.0 would shrink below the both_halves line.
            "halves": {"best_line": line(
                "1st Half - Over/Under", "60", "Over 0.5",
                odds=1.45, edge=8.5 - i * 0.1, specifier="total=0.5")},
            "totals": {"best_line": line(
                "Over/Under", "18", "Over 2.5", odds=1.80,
                edge=8.8 - i * 0.1, specifier="total=2.5")},
            "clean_sheet": {"best_line": line(
                "Home Team Clean Sheet", "104", "Yes", odds=1.90,
                edge=7.5 - i * 0.1)},
            "both_halves": {"best_line": line(
                "Both Halves Under X.5", "59", "No", odds=1.55,
                edge=3.0, specifier="total=1.5")},
        }
        vs.append(mk(i, edge=10.0 - i * 0.1, odds=1.50, families=fams))
    return vs


class TestEligibilityPhase5(unittest.TestCase):
    def elig(self, v):
        with mock.patch.object(slip_builder, "_phase4_enabled",
                               return_value=True):
            return slip_builder.eligibility(v, cfg())

    def test_model_labelled_leg_eligible(self):
        v = mk(1, action="KEEP_LABELLED", trigger="GOAL_STORY")
        self.assertEqual(self.elig(v), (True, "eligible"))

    def test_goal_both_and_weak_audit_eligible(self):
        for audit in ("WEAKLY_SUPPORTED", "UNVERIFIABLE"):
            v = mk(2, action="KEEP_LABELLED", trigger="GOAL_BOTH",
                   audit=audit)
            self.assertTrue(self.elig(v)[0], audit)
            v = mk(3, audit=audit)
            self.assertTrue(self.elig(v)[0], audit)

    def test_selfcheck_contradicted_without_hard_trigger_eligible(self):
        v = mk(4)
        v["engine_selfcheck"] = {"outcome": "CONTRADICTED",
                                 "m1_trigger": None}
        self.assertTrue(self.elig(v)[0])

    def test_hard_leg_labelled_eligible(self):
        # C-plus (F-350/F-351): M1 is a ranking-penalty label, never
        # exclusion; the leg stays slip-eligible.
        v = mk(5, action="KEEP_LABELLED", trigger="M1")
        ok, reason = self.elig(v)
        self.assertTrue(ok, reason)

    def test_not_supported_blocks_and_missing_verifier_eligible(self):
        # Audit 18 Dec 2026: NOT_SUPPORTED blocks every slip,
        # Lottery included. A missing verifier block stays a label.
        self.assertFalse(self.elig(mk(6, audit="NOT_SUPPORTED"))[0])
        v = mk(7)
        del v["goal_verifier"]
        self.assertTrue(self.elig(v)[0])

    def test_negative_value_labelled_cut_and_under_excluded(self):
        # C-plus: negative value never fences; only the product
        # definitions remain (cut family, Under direction).
        self.assertTrue(self.elig(mk(8, edge=-6.0))[0])
        self.assertFalse(self.elig(mk(
            9, market_family="cards_shots_fouls_offsides"))[0])
        self.assertFalse(self.elig(mk(10, outcome="Under 2.5"))[0])


class TestFamilyPools(unittest.TestCase):
    # Family-pool mechanism incl. corners_10: corners legs only
    # exist while the corners flag is ON (14 Dec 2026 flag-OFF
    # exclusion), so these mechanism tests enable it explicitly.
    def setUp(self):
        self._corners_env = mock.patch.dict(
            os.environ, {"GOAT_BATCHC_CORNERS_NB": "1",
             "GOAT_CORNERS_PROOF_FILE": os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "corners_proof_passing.json")})
        self._corners_env.start()
        self.addCleanup(self._corners_env.stop)

    def test_family_categories_fill_from_best_lines(self):
        # Audit 18 Dec 2026: slips share the overlap cap, so the
        # board needs enough fixtures for every family to fill.
        # Coverage first overlap priority (21 Dec 2026) spends
        # fixture appearances on the long and bold slips first,
        # so the family board widens to forty fixtures. The
        # fill assertions below are unchanged.
        out = build(family_board(40))
        for name, market, want in (
                ("corners_10", "Corners - Over/Under", 10),
                ("goal_rush", "Over/Under", 8),
                ("clean_sheet", "Home Team Clean Sheet", 5),
                ("halves_10", "1st Half - Over/Under", 10)):
            legs = out[name]["legs"]
            self.assertEqual(len(legs), want, name)
            self.assertTrue(all(l["market"] == market for l in legs), name)
            self.assertEqual(len({l["eventId"] for l in legs}), want, name)
            for l in legs:
                self.assertEqual(l["bookAs"]["market_id"], l["market_id"])
                self.assertEqual(l["bookAs"]["market_name"], l["market"])
                self.assertEqual(l["bookAs"]["specifier"], l["specifier"])
                self.assertEqual(l["bookAs"]["selection_desc"], l["outcome"])
                self.assertTrue(l["sourced_from"].startswith(
                    "family_"), l)

    def test_no_under_candidate_and_m1_fixture_blocked_from_clean(self):
        vs = family_board(12)
        vs[0]["evaluated_families"]["corners"]["best_line"] = line(
            "Corners - Over/Under", "900100", "Under 8.5", edge=99.0,
            specifier="total=8.5")
        vs[1] = mk(1, action="KEEP_LABELLED", trigger="M1",
                   families=vs[1]["evaluated_families"])
        out = build(vs)
        ids = [l["eventId"] for l in out["corners_10"]["legs"]]
        # Under best line never enters (product definition). Audit
        # 18 Dec 2026: M1 blocks clean slips, corners included;
        # Lottery only, labelled speculative.
        self.assertNotIn(vs[0]["eventId"], ids)
        self.assertNotIn(vs[1]["eventId"], ids)
        self.assertTrue(all(not l["outcome"].startswith("Under")
                            for l in out["corners_10"]["legs"]))

    def test_final_selection_leg_is_candidate_and_deduped(self):
        vs = family_board(11)
        # Fixture 10's final pick is itself a corners leg with the
        # highest edge; it must appear once, as the final selection.
        # Doctrine EV ranking: the leg must also carry the best
        # lower-bound EV (confidence 75 @1.50), not edge alone.
        # Gate-clean final leg (Q4/Q17): confidence, edge, EV and
        # implied agree, and the audit stamp moves with the leg
        # identity. A 50 point edge claim is quarantined as
        # implausible and can never ship.
        vs[10].update(market="Corners - Over/Under", outcome="Over 9.5",
                      market_family="corners", market_id="900100",
                      specifier="total=9.5",
                      value_edge=round(88.0 - 100.0 / 1.50, 2),
                      confidence=88.0, c_hat=88.0, raw_prob=88.0,
                      implied_prob=80.0,
                      ev_value=round(88.0 * 1.50 - 100.0, 1))
        vs[10]["goal_verifier"]["evidence_audit"].update(
            audited_market="Corners - Over/Under",
            audited_specifier="total=9.5",
            audited_outcome="Over 9.5", audited_odds=1.50)
        vs[10]["bookAs"] = {"market_id": "900100",
                            "market_name": "Corners - Over/Under",
                            "specifier": "total=9.5",
                            "selection_desc": "Over 9.5"}
        # Candidate mechanism: the final selection is in the family
        # pool once. On the built board the overlap cap may move it
        # to earlier slips, so assert the pool, not the final slip.
        cfg_ = cfg()
        eligible, _ = slip_builder.eligible_legs(
            [slip_builder.haircut_copy(v) for v in vs], cfg_)
        cat = next(c for c in cfg_["categories"]
                   if c["name"] == "corners_10")
        pool, _counts = slip_builder._family_candidates(
            cat, eligible, vs, cfg_)
        mine = [l for l in pool if l["eventId"] == vs[10]["eventId"]]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["outcome"], "Over 9.5")


class TestLong100(unittest.TestCase):
    def test_reaches_target_distinct_from_lottery(self):
        vs = [mk(i, edge=30.0 - i * 0.1, odds=1.60) for i in range(45)]
        out = build(vs)
        legs = out["long_100"]["legs"]
        self.assertGreaterEqual(out["long_100"]["combined_odds"], 100.0)
        self.assertLessEqual(len(legs), 30)
        self.assertNotEqual(
            {l["eventId"] for l in legs},
            {l["eventId"] for l in out["lottery_ticket"]["legs"]})


class TestNonSeniorAndEmptyReasons(unittest.TestCase):
    def test_nonsenior_fills_and_senior_slips_exclude_it(self):
        vs = family_board(12)
        # Test-change-reason: the synthetic edge values are
        # lowered so the claimed edge stays consistent with the
        # implied probability under the release gate quarantine
        # check. The routing assertion is unchanged.
        vs.append(mk(30, edge=10.0, league="Liga MX, Women",
                     level="Women's", action="KEEP_LABELLED",
                     trigger="GOAL_STORY",
                     families=family_board(1)[0]["evaluated_families"]))
        vs.append(mk(31, edge=9.0, league="Premier League U21",
                     level="U21", action="KEEP_LABELLED",
                     trigger="GOAL_STORY"))
        out = build(vs)
        ns = [l["eventId"] for l in out["nonsenior"]["legs"]]
        self.assertEqual(set(ns), {vs[12]["eventId"], vs[13]["eventId"]})
        for name in ("value_picks", "corners_10", "goal_rush",
                     "lottery_ticket"):
            self.assertNotIn(vs[12]["eventId"],
                             [l["eventId"] for l in out[name]["legs"]],
                             name)

    def test_every_category_has_legs_or_empty_reason(self):
        vs = family_board(12)
        for v in vs:
            v["xg"] = {"home": None, "away": None, "source": "footystats"}
        out = build(vs)
        # Test-change-reason: Peter retired six categories on
        # 23 Dec 2026, then added Best 40 five optional on
        # 28 Dec 2026, leaving twenty-six active slips. Best 40
        # rows record empty with the builder pending reason.
        self.assertEqual(len(out), 26)
        for name, info in out.items():
            self.assertIn("empty_reason", info, name)
            self.assertIn("pool_counts", info, name)
            if not info["legs"]:
                self.assertTrue(info["empty_reason"], name)
            # Pool counts describe the final slip, after every
            # guardrail, not the pool before them.
            self.assertEqual(info["pool_counts"]["legs"],
                             len(info["legs"]), name)
        self.assertIn("0/12 fixtures with xG values",
                      out["xg_10"]["empty_reason"])
        self.assertIn("early", out["overnight"]["empty_reason"].lower())

    def test_slips_document_carries_empty_reason(self):
        out = build(family_board(12))
        doc = slip_builder.slips_document(out)
        xg = [s for s in doc["slips"] if s["category"] == "xg_10"][0]
        self.assertEqual(xg["legs"], [])
        self.assertTrue(xg["empty_reason"])


class TestTelegramEmptyReason(unittest.TestCase):
    def test_real_reason_rendered_not_generic(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "codes.json"), "w") as f:
                json.dump({"codes": {}}, f)
            with open(os.path.join(d, "slips.json"), "w") as f:
                json.dump({"slips": [{
                    "name": "xG 10", "category": "xg_10", "legs": [],
                    "combined_odds": None, "hit_rate": None,
                    "empty_reason": "0/172 fixtures with xG values"}]}, f)
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump({"verdicts": []}, f)
            text = telegram.build(d, "2026-12-11")
        # Plain heading, exact recorded count preserved.
        self.assertIn(
            "Expected Goals 10: Expected goals data was not "
            "publicly available for enough fixtures: 0/172 "
            "fixtures with expected goals values", text)


if __name__ == "__main__":
    unittest.main()
