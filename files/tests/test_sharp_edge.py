#!/usr/bin/env python3
"""F5b tests: sharp edge as a second edge input + report-only flag.

Run from files/:
    python3 -m unittest tests.test_sharp_edge -v

Covers sharp_edge.py (1X2 reuse of clv.sharp_clv_for_pick, the
cross-market mapping, the flag, the ranker) and the slip_builder /
build_report wiring (rank key validation, attach-before-ranking,
flag onto the leg, membership unchanged with/without the flag path).
No live calls, no run-folder writes, no quota spend: every Pinnacle
close here is a hand-built dict (the Coventry v Ipswich 1 Dec 2026
Pinnacle trio 2.53/3.5/2.91, from the 1 Dec test fixture).
"""
import copy
import json
import math
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import goat_pricing as pricing
import model_core
import sharp_closing as sharp
import sharp_edge
import slip_builder

# Coventry v Ipswich, 1 Dec 2026: Pinnacle 2.53/3.5/2.91, SportyBet NG
# 2.44/3.59/3.03 (files/tests/fixtures/consensus_2026-12-01.json).
# Proportional de-vig (sharp_closing's own method):
#   booksum = 1/2.53 + 1/3.5 + 1/2.91 = 1.024614
#   fair Home = 1 / ((1/2.53) / 1.024614) = 2.59227
#   sharp edge on Home at 2.44 = 2.44 / 2.59227 - 1 = -5.87%.
COVENTRY_FAIR = sharp.devig_1x2_proportional(
    {"Home": 2.53, "Draw": 3.5, "Away": 2.91})[0]
COVENTRY_CLOSE = {
    "odds": {"Home": 2.53, "Draw": 3.5, "Away": 2.91},
    "fair_odds": COVENTRY_FAIR,
    "bookmaker": "pinnacle", "provider": "oddspapi",
    "quality": "KICKOFF_PROXY",
    "source": "oddspapi:pinnacle:history",
}
COVENTRY_CLOSES = {"sr:match:90000001": COVENTRY_CLOSE}


def _leg(event="sr:match:90000001", market="1X2", outcome="Home",
         odds=2.44, specifier="", family="1x2"):
    return {"eventId": event, "home": "Coventry", "away": "Ipswich",
            "league": "Championship", "kickoff_wat": "2026-12-01 13:00:00+01:00",
            "verdict": "SELECTION", "market": market, "outcome": outcome,
            "odds": odds, "specifier": specifier, "market_family": family,
            "raw_prob": 40.0, "combined_score": 60.0, "confidence": 65}


def make_verdict(i, market="1X2", outcome="Home", odds=2.44,
                 raw_prob=None, combined=60.0, edge=5.0, family="1x2",
                 specifier=""):
    """One synthetic eligible verdict (shape: test_slip_structure).

    Gate-clean probability truth (Q4/Q17): confidence is implied
    plus a 10 point edge, capped, and value_edge, raw_edge, EV
    and implied are derived from it, with an exact-leg SUPPORTED
    audit and odds age. A fixed 92 confidence at 2.44 is a 51
    point edge claim the quarantine must drop, so the sharp
    wiring would judge arithmetic, not membership.
    """
    conf = round(min(92.0, 100.0 / odds + 10.0), 2)
    if raw_prob is None:
        raw_prob = conf
    gv = {
        "action": "KEEP",
        "agreement": {"agree": True, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": conf,
                           "audited_market": market,
                           "audited_specifier": specifier,
                           "audited_outcome": outcome,
                           "audited_odds": odds},
        "reason": "no strong disagreement",
        "swap": None,
    }
    return {
        "eventId": "sr:match:900000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-02 12:00:00+01:00",
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "odds": odds, "raw_prob": raw_prob, "combined_score": combined,
        "confidence": conf, "c_hat": conf, "lb_ev": 0.05,
        "implied_prob": round(conf - 8.0, 2),
        "odds_age_hours": 1.0,
        "story_pick": {"market": market, "outcome": outcome},
        "story_disagrees": False,
        "ev_value": round(conf * odds - 100.0, 1),
        "score_breakdown": {"edge": edge, "confidence": 65, "data": 70,
                            "lowvar": 85, "news": 70, "total": combined},
        "value_edge": round(conf - 100.0 / odds, 2),
        "raw_edge": round(conf - 100.0 / odds, 2),
        "thin_data": False, "early_pass_done": False,
        # Test-change-reason: R25 proof fence drops DC/DNB verdicts
        # without structured p_win/p_draw; fixture carries them.
        "p_win": 0.5, "p_draw": 0.25,
        "market_family": family, "specifier": specifier,
        "pivoted": False, "goal_verifier": gv,
    }


class TestSharpEdge1x2(unittest.TestCase):
    def test_reuses_clv_linear_form(self):
        # The sharp edge IS clv.sharp_clv_for_pick's linear form --
        # one computation, shared, not a second copy.
        import clv as clv_mod
        leg = _leg()
        row = clv_mod.sharp_clv_for_pick(leg, COVENTRY_CLOSE)
        self.assertEqual(row["sharp_clv"], "available")
        rec = sharp_edge.sharp_edge_for_leg(leg, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertEqual(rec["sharp_edge_linear"],
                         row["sharp_clv_linear"])
        self.assertEqual(rec["fair_odds"], row["closing_odds_fair"])
        self.assertEqual(rec["basis"], "fair")
        self.assertIn("clv.sharp_clv_for_pick", rec["derivation"])

    def test_hand_computed_value(self):
        # 2.44 / 2.59227 - 1 = -5.87% (see the arithmetic above).
        rec = sharp_edge.sharp_edge_for_leg(_leg(), COVENTRY_CLOSE)
        self.assertAlmostEqual(rec["sharp_edge_pct"], -5.87, places=1)
        self.assertAlmostEqual(rec["fair_odds"], 2.5923, places=3)

    def test_no_close_is_not_available_never_zero(self):
        rec = sharp_edge.sharp_edge_for_leg(_leg(), None)
        self.assertEqual(rec["sharp_edge"], "not_available")
        self.assertIsNone(rec["sharp_edge_pct"])
        self.assertIn("no Pinnacle close", rec["reason"])

    def test_positive_edge(self):
        # SportyBet 2.80 beats the Pinnacle fair 2.59227: +8.01%.
        rec = sharp_edge.sharp_edge_for_leg(
            _leg(odds=2.80), COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertAlmostEqual(rec["sharp_edge_pct"], 8.01, places=1)


class TestCrossMarketMapping(unittest.TestCase):
    def test_totals_over_from_fitted_lambdas(self):
        leg = _leg(market="Over/Under", outcome="Over 2.5", odds=2.10,
                   specifier="total=2.5", family="totals")
        rec = sharp_edge.sharp_edge_for_leg(leg, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertIn("totals:poisson", rec["derivation"])
        self.assertGreater(rec["fair_odds"], 1.0)
        # Self-consistency: pct is odds/fair - 1 from the record.
        self.assertAlmostEqual(
            rec["sharp_edge_pct"],
            100.0 * (2.10 / rec["fair_odds"] - 1.0), places=1)
        # The fit reproduces the Pinnacle trio: the mapping's input
        # is the sharp price, not the model.
        fit = model_core.fit_lambdas_from_1x2(2.53, 3.5, 2.91)
        self.assertTrue(fit["converged"])
        self.assertLess(fit["max_abs_error"], 0.01)

    def test_totals_integer_line_not_mapped(self):
        leg = _leg(market="Over/Under", outcome="Over 2.0", odds=2.10,
                   specifier="total=2.0", family="totals")
        rec = sharp_edge.sharp_edge_for_leg(leg, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "not_available")
        self.assertIn("not a half line", rec["reason"])

    def test_asian_handicap_half_line(self):
        # Real 7 Dec shape: market Handicap, outcome Home (+0.5).
        leg = _leg(market="Handicap", outcome="Home (+0.5)", odds=1.78,
                   specifier="hcp=0.5", family="asian_handicap")
        rec = sharp_edge.sharp_edge_for_leg(leg, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertIn("asian_handicap:skellam", rec["derivation"])
        # Half line: no push is possible, so fair == 1 / p_cover.
        fit = model_core.fit_lambdas_from_1x2(2.53, 3.5, 2.91)
        p_cover, p_push = pricing.ah_cover_prob(
            fit["lambda_home"], fit["lambda_away"], 0.5, "home")
        self.assertEqual(p_push, 0.0)
        self.assertAlmostEqual(rec["fair_odds"], 1.0 / p_cover, places=3)

    def test_asian_handicap_whole_line_push_formula(self):
        # Whole line: a push refunds, so the EV-correct fair odds are
        # 1 + (1 - p_win - p_push) / p_win -- NOT 1 / p_cover.
        leg = _leg(market="Handicap", outcome="Home (0.0)", odds=2.00,
                   specifier="hcp=0.0", family="asian_handicap")
        rec = sharp_edge.sharp_edge_for_leg(leg, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        fit = model_core.fit_lambdas_from_1x2(2.53, 3.5, 2.91)
        p_cover, p_push = pricing.ah_cover_prob(
            fit["lambda_home"], fit["lambda_away"], 0.0, "home")
        p_win = p_cover - 0.5 * p_push
        expected = 1.0 + (1.0 - p_win - p_push) / p_win
        self.assertAlmostEqual(rec["fair_odds"], expected, places=3)
        # And it must NOT equal the overstated 1 / p_cover when a
        # push exists.
        if p_push > 0.01:
            self.assertNotAlmostEqual(rec["fair_odds"], 1.0 / p_cover,
                                      places=2)

    def test_double_chance_and_dnb_exact(self):
        p_home = 1.0 / COVENTRY_FAIR["Home"]
        p_draw = 1.0 / COVENTRY_FAIR["Draw"]
        p_away = 1.0 / COVENTRY_FAIR["Away"]
        dc = _leg(market="Double Chance", outcome="Home or Away",
                  odds=1.31, family="double_chance")
        rec = sharp_edge.sharp_edge_for_leg(dc, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertAlmostEqual(rec["fair_odds"], 1.0 / (1.0 - p_draw),
                               places=3)
        dnb = _leg(market="Draw No Bet", outcome="Home", odds=1.80,
                   family="draw_no_bet")
        rec = sharp_edge.sharp_edge_for_leg(dnb, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertAlmostEqual(rec["fair_odds"],
                               (1.0 - p_draw) / p_home, places=3)

    def test_btts_and_team_totals(self):
        btts = _leg(market="GG/NG", outcome="Yes", odds=1.43,
                    family="btts")
        rec = sharp_edge.sharp_edge_for_leg(btts, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertIn("btts:poisson", rec["derivation"])
        team = _leg(market="Home O/U", outcome="Over 1.5", odds=1.60,
                    specifier="total=1.5", family="team_totals")
        rec = sharp_edge.sharp_edge_for_leg(team, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertIn("team_totals:poisson", rec["derivation"])

    def test_markets_direct_close_preferred_over_mapping(self):
        """F5a contract §0.1/§0.5: a markets[totals] close is preferred
        over the 1X2-derived mapping; the raw entry is used only when
        no fair entry exists for the outcome."""
        close = dict(COVENTRY_CLOSE)
        close["markets"] = {
            "totals": {
                "odds": {"Over 2.5": 2.02, "Under 2.5": 1.90},
                "fair_odds": {"Over 2.5": 1.95, "Under 2.5": 1.92},
                "source": "oddspapi:pinnacle:history",
            },
        }
        leg = {"market": "Over/Under", "outcome": "Over 2.5",
               "specifier": "total=2.5", "odds": 2.10}
        fair, derivation = sharp_edge.fair_odds_for_leg(leg, close)
        self.assertAlmostEqual(fair, 1.95, places=6)
        self.assertEqual(derivation, "pinnacle_markets_direct:totals:fair")
        # No fair entry for the outcome -> raw entry, basis in the
        # derivation.
        close["markets"]["totals"]["fair_odds"] = {"Under 2.5": 1.92}
        fair, derivation = sharp_edge.fair_odds_for_leg(leg, close)
        self.assertAlmostEqual(fair, 2.02, places=6)
        self.assertEqual(derivation, "pinnacle_markets_direct:totals:raw")
        # No entry for the outcome at all -> falls back to the mapping.
        close["markets"]["totals"]["odds"] = {"Under 2.5": 1.90}
        fair, derivation = sharp_edge.fair_odds_for_leg(leg, close)
        self.assertIsNotNone(fair)
        self.assertTrue(derivation.startswith("mapped_from_pinnacle_1x2_fair"))
        # No markets sub-object at all -> the mapping, as before.
        close2 = dict(COVENTRY_CLOSE)
        fair2, derivation2 = sharp_edge.fair_odds_for_leg(leg, close2)
        self.assertAlmostEqual(fair2, fair, places=6)
        self.assertEqual(derivation2, derivation)

    def test_markets_direct_sharp_edge_record(self):
        close = dict(COVENTRY_CLOSE)
        close["markets"] = {
            "totals": {"fair_odds": {"Over 2.5": 1.95},
                       "odds": {"Over 2.5": 2.02},
                       "source": "oddspapi:pinnacle:history"},
        }
        leg = {"market": "Over/Under", "outcome": "Over 2.5",
               "specifier": "total=2.5", "odds": 2.10}
        rec = sharp_edge.sharp_edge_for_leg(leg, close)
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertAlmostEqual(rec["fair_odds"], 1.95, places=6)
        self.assertAlmostEqual(rec["sharp_edge_linear"],
                               round(2.10 / 1.95 - 1.0, 4), places=6)
        self.assertEqual(rec["basis"], "fair")
        self.assertIn("pinnacle_markets_direct:totals:fair",
                      rec["derivation"])

    def test_unmapped_family_is_not_available(self):
        leg = _leg(market="Corners", outcome="Over 9.5", odds=1.90,
                   specifier="total=9.5", family="corners")
        rec = sharp_edge.sharp_edge_for_leg(leg, COVENTRY_CLOSE)
        self.assertEqual(rec["sharp_edge"], "not_available")
        self.assertIn("corners", rec["reason"])

    def test_unconverged_fit_is_not_available(self):
        # The fit's converged gate is load-bearing: a fit that does
        # not converge must never price a leg.
        leg = _leg(market="Over/Under", outcome="Over 2.5", odds=2.10,
                   specifier="total=2.5", family="totals")
        real_fit = model_core.fit_lambdas_from_1x2
        try:
            model_core.fit_lambdas_from_1x2 = lambda *a: {
                "converged": False, "max_abs_error": 0.05,
                "lambda_home": 1.0, "lambda_away": 1.0}
            rec = sharp_edge.sharp_edge_for_leg(leg, COVENTRY_CLOSE)
        finally:
            model_core.fit_lambdas_from_1x2 = real_fit
        self.assertEqual(rec["sharp_edge"], "not_available")
        self.assertIn("did not converge", rec["reason"])


class TestFlag(unittest.TestCase):
    def test_flag_below_threshold_only(self):
        # Home at 2.44 is -5.87%: flagged. At 2.55 (-1.63%): not.
        bad = _leg(odds=2.44)
        ok = _leg(odds=2.55)
        summary = sharp_edge.attach_sharp_edges(
            [bad, ok], COVENTRY_CLOSES)
        self.assertTrue(bad.get("flag_for_review"))
        self.assertTrue(any(r.startswith("sharp_edge:")
                            for r in bad.get("flag_reasons") or []))
        self.assertFalse(ok.get("flag_for_review"))
        self.assertEqual(summary["n_flagged"], 1)
        self.assertEqual(summary["n_available"], 2)

    def test_threshold_is_a_parameter(self):
        bad = _leg(odds=2.44)  # -5.87%
        sharp_edge.attach_sharp_edges([bad], COVENTRY_CLOSES,
                                      threshold_pct=-10.0)
        self.assertFalse(bad.get("flag_for_review"))

    def test_flag_never_drops_the_leg(self):
        # The flag is report-only: eligibility() never reads it.
        bad = make_verdict(1, odds=2.44)
        sharp_edge.attach_sharp_edges([bad], {
            "sr:match:90000001": COVENTRY_CLOSE})
        cfg = slip_builder.load_config()
        ok, _reason = slip_builder.eligibility(bad, cfg)
        self.assertTrue(bad.get("flag_for_review"))
        self.assertTrue(ok)

    def test_missing_close_gets_a_record_not_a_flag(self):
        leg = _leg()
        summary = sharp_edge.attach_sharp_edges([leg], {})
        self.assertEqual(leg["sharp_edge"]["sharp_edge"],
                         "not_available")
        self.assertFalse(leg.get("flag_for_review"))
        self.assertEqual(summary["n_not_available"], 1)


class TestRanker(unittest.TestCase):
    def test_order_and_none_last(self):
        legs = [
            {"sharp_edge": {"sharp_edge": "available",
                            "sharp_edge_pct": -2.0},
             "combined_score": 90.0, "kickoff_wat": "2026-12-02 12:00:00+01:00"},
            {"sharp_edge": {"sharp_edge": "available",
                            "sharp_edge_pct": 5.0},
             "combined_score": 10.0, "kickoff_wat": "2026-12-02 12:00:00+01:00"},
            {"sharp_edge": {"sharp_edge": "not_available"},
             "combined_score": 99.0, "kickoff_wat": "2026-12-02 12:00:00+01:00"},
            {"combined_score": 50.0,
             "kickoff_wat": "2026-12-02 12:00:00+01:00"},
        ]
        ranked = slip_builder.RANKERS["sharp_edge"](legs)
        self.assertEqual([r["combined_score"] for r in ranked],
                         [10.0, 90.0, 99.0, 50.0])

    def test_rank_key_locked_out_by_d13(self):
        # D-13 (10 Dec 2026): the Pinnacle sharp price is a
        # closing-line-value REFERENCE only -- it must never choose a
        # pick. "sharp_edge" is therefore NOT a valid rank key: a
        # config naming it fails validation, exactly like any other
        # unknown key. (This test replaced the F5b assertion that the
        # key validated; the ranker itself stays reachable only by
        # direct RANKERS lookup, for the unit test above.)
        self.assertNotIn("sharp_edge", slip_builder.VALID_RANK_KEYS)
        self.assertIn("sharp_edge", slip_builder.RANKERS)
        cfg_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..", "slips_config.json")
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["categories"][5]["rank_key"] = "sharp_edge"
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as tmp:
            json.dump(cfg, tmp)
            tmp_path = tmp.name
        try:
            with self.assertRaises(slip_builder.SlipConfigError):
                slip_builder.load_config(tmp_path)
        finally:
            os.unlink(tmp_path)
        cfg["categories"][5]["rank_key"] = "not_a_key"
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as tmp:
            json.dump(cfg, tmp)
            tmp_path = tmp.name
        try:
            with self.assertRaises(slip_builder.SlipConfigError):
                slip_builder.load_config(tmp_path)
        finally:
            os.unlink(tmp_path)


class TestBuilderWiring(unittest.TestCase):
    # The board below carries a corners leg (the unmapped-family
    # case): corners legs only exist while the corners flag is ON
    # (14 Dec 2026 flag-OFF exclusion), so enable it explicitly.
    # Sharp-edge behaviour under test is unchanged either way.
    def setUp(self):
        self._corners_env = mock.patch.dict(
            os.environ, {"GOAT_BATCHC_CORNERS_NB": "1",
             "GOAT_CORNERS_PROOF_FILE": os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "corners_proof_passing.json")})
        self._corners_env.start()
        self.addCleanup(self._corners_env.stop)

    def _board(self):
        # 1X2, totals, AH, DC legs -- the mapped families -- plus a
        # corners leg (unmapped) and a no-close leg.
        vs = [
            make_verdict(1, market="1X2", outcome="Home", odds=2.44,
                         combined=70.0, family="1x2"),
            make_verdict(2, market="Over/Under", outcome="Over 2.5",
                         odds=2.10, combined=65.0, family="totals",
                         specifier="total=2.5"),
            make_verdict(3, market="Handicap", outcome="Home (+0.5)",
                         odds=1.78, combined=60.0,
                         family="asian_handicap", specifier="hcp=0.5"),
            make_verdict(4, market="Double Chance",
                         outcome="Home or Away", odds=1.31, combined=55.0,
                         family="double_chance"),
            make_verdict(5, market="Corners", outcome="Over 9.5",
                         odds=1.90, combined=50.0, family="corners",
                         specifier="total=9.5"),
        ]
        # Audit policy 18 Dec 2026: a corners leg needs a SUPPORTED
        # audit (already on the fixture) and a sourced corners
        # lambda, else it ships on no slip. Stamp the lambda so
        # this test still pins the unmapped sharp-edge record.
        vs[4]["corners_lambda"] = {"home": 5.0, "away": 4.5,
                                   "total": 9.5,
                                   "source": "synthetic corners sample"}
        return vs

    def _closes(self, verdicts):
        # One shared close per fixture (same trio -- the mapping is
        # what varies, not the fixture).
        return {v["eventId"]: copy.deepcopy(COVENTRY_CLOSE)
                for v in verdicts}

    def test_inert_without_closes(self):
        vs = self._board()
        built = slip_builder.build_slips(copy.deepcopy(vs), None)
        for slip in built.values():
            for leg in slip["legs"]:
                self.assertNotIn("sharp_edge", leg)
                self.assertNotIn("flag_for_review", leg)

    def test_membership_identical_with_and_without_flag_path(self):
        # THE no-veto proof: the same board built with sharp closes
        # and without them must carry the same legs in every slip.
        vs = self._board()
        closes = self._closes(vs)
        without = slip_builder.build_slips(copy.deepcopy(vs), None)
        with_closes = slip_builder.build_slips(
            copy.deepcopy(vs), None, sharp_closes=closes)
        self.assertEqual(set(without), set(with_closes))
        for name in without:
            self.assertEqual(
                [l["eventId"] for l in without[name]["legs"]],
                [l["eventId"] for l in with_closes[name]["legs"]],
                "slip %s changed membership under the flag path" % name)
        # ... and the flagged leg is still IN its slips, flagged.
        flagged = [l for s in with_closes.values() for l in s["legs"]
                   if l.get("flag_for_review")]
        self.assertTrue(flagged, "no leg flagged on this board")
        flagged_ids = {l["eventId"] for l in flagged}
        for name in without:
            for leg in without[name]["legs"]:
                if leg["eventId"] in flagged_ids:
                    self.assertIn(
                        leg["eventId"],
                        [l["eventId"] for l in with_closes[name]["legs"]])

    def test_flag_and_record_land_on_the_leg(self):
        vs = self._board()
        built = slip_builder.build_slips(
            copy.deepcopy(vs), None, sharp_closes=self._closes(vs))
        legs = [l for s in built.values() for l in s["legs"]]
        by_id = {l["eventId"]: l for l in legs}
        one = by_id["sr:match:90000001"]
        self.assertEqual(one["sharp_edge"]["sharp_edge"], "available")
        self.assertTrue(one.get("flag_for_review"))
        self.assertTrue(any(r.startswith("sharp_edge:")
                            for r in one.get("flag_reasons") or []))
        # The unmapped corners leg: a record, no flag, still present.
        five = by_id["sr:match:90000005"]
        self.assertEqual(five["sharp_edge"]["sharp_edge"],
                         "not_available")
        self.assertFalse(five.get("flag_for_review"))

    def test_synthetic_totals_leg_gets_a_record(self):
        v = make_verdict(1, market="1X2", outcome="Home", odds=2.44)
        line = {"market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.36, "raw_prob": 75.0, "combined_score": 62.0,
                "confidence": 70}
        leg = slip_builder._synthetic_leg(
            v, line, sharp_closes=self._closes([v]))
        self.assertEqual(leg["sharp_edge"]["sharp_edge"], "available")
        self.assertIn("totals:poisson",
                      leg["sharp_edge"]["derivation"])

    def test_tier1_synthetic_leg_gets_a_record(self):
        v = make_verdict(1, market="1X2", outcome="Home", odds=2.44)
        v["evaluated_families"] = {"totals": {"combined_score": 62.0}}
        r = {"eventId": "sr:match:90000001", "home": "Home 1",
             "away": "Away 1", "league": "Synthetic League",
             "ft_over15_odds": 1.30, "p_model_pct": 80.0,
             "p_market_pct": 76.9, "c_hat": 75.0}
        leg = slip_builder._tier1_synthetic_leg(
            v, r, sharp_closes=self._closes([v]))
        self.assertEqual(leg["sharp_edge"]["sharp_edge"], "available")
        self.assertEqual(leg["market"], "Over/Under")

    def test_sharp_edge_never_orders_a_pool(self):
        # F-351 / D-13: the sharp price is a reference only, never
        # a rank input. Even with a post-load config mutation
        # naming "sharp_edge" (load_config rejects it — see
        # test_rank_key_locked_out_by_d13), the pool keeps its
        # C-plus/legacy rank order (shared rank key here), sharp
        # records ride along, and legs are NOT sharp-sorted.
        vs = self._board()
        cfg = slip_builder.load_config()
        cfg = copy.deepcopy(cfg)
        # Test-change-reason: defensible_10 left the board in the
        # 17 Dec strategy slips; value_picks is the top_n pool
        # mutated here. Assertions unchanged.
        # Test-change-reason: on the 27-slip board the overlap
        # cap trims value_picks to 3 legs before pool order can
        # be judged, so this test isolates the one category.
        # Pool ordering is the mechanism under test; overlap is
        # pinned by its own tests.
        for cat in cfg["categories"]:
            if cat["name"] == "value_picks":
                cat["rank_key"] = "sharp_edge"
                cat["build"] = {"kind": "top_n", "n": 10,
                                "pool": "eligible"}
        cfg["categories"] = [c for c in cfg["categories"]
                             if c["name"] == "value_picks"]
        cfg["approved_slips"] = ["value_picks"]
        for key in ("board_order", "build_order"):
            if key in cfg.get("global", {}):
                cfg["global"][key] = ["value_picks"]
        built = slip_builder.build_slips(
            copy.deepcopy(vs), None, cfg, sharp_closes=self._closes(vs))
        legs = built["value_picks"]["legs"]
        pcts = [slip_builder._sharp_edge_pct(l) for l in legs]
        available = [p for p in pcts if p is not None]
        self.assertEqual(len(available), 4)
        self.assertNotEqual(available, sorted(available, reverse=True))
        # Order is the shared F-354 rank key (penalty tier, doctrine
        # EV prefix, labelled score) -- never the sharp edge. Raw
        # combined_score alone no longer orders the pool.
        cat = next(c for c in cfg["categories"]
                   if c["name"] == "value_picks")
        keys = [slip_builder.category_rank_key(cat, l) for l in legs]
        self.assertEqual(keys, sorted(keys))

class TestReportWiring(unittest.TestCase):
    def test_leg_fields_carry_sharp_edge(self):
        import build_report
        for field in ("sharp_edge", "flag_for_review", "flag_reasons"):
            self.assertIn(field, build_report._LEG_FIELDS)
        leg = {"eventId": "sr:match:90000001", "home": "Coventry",
               "away": "Ipswich", "market": "1X2", "outcome": "Home",
               "odds": 2.44, "confidence": 65,
               "flag_for_review": True,
               "flag_reasons": ["sharp_edge:-5.87% below -5.0% "
                                "(SportyBet 2.440 vs Pinnacle fair 2.592)"],
               "sharp_edge": {"sharp_edge": "available",
                              "sharp_edge_pct": -5.87}}
        obj = build_report._leg_object(leg)
        self.assertTrue(obj["flag_for_review"])
        self.assertEqual(obj["sharp_edge"]["sharp_edge_pct"], -5.87)
        self.assertIn("sharp_edge:-5.87%",
                      build_report._sharp_flag_suffix(leg))

    def test_flag_suffix_only_for_sharp_reasons(self):
        import build_report
        leg = {"flag_for_review": True,
               "flag_reasons": ["citation missing: no source"]}
        self.assertEqual(build_report._sharp_flag_suffix(leg), "")
        self.assertEqual(
            build_report._sharp_flag_suffix({"flag_reasons": []}), "")


if __name__ == "__main__":
    unittest.main()
