"""Slice 4 P0 corners (13 Dec board audit): venue+against verified
rates, distance/low-line penalty, batch 2.5 parity, total-vs-team
shadow NB EV comparison, NB flag OFF until proof bar."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import corners_pricing as cp
import goat_scoring as gs
import story_selector as ss

HERE = os.path.join(os.path.dirname(__file__), "..")


def _rows(venue, f, a, n):
    return [{"usable": True, "team_side": venue,
             "corners_for": f, "corners_against": a}] * n


# Home team strong at home, weak away; away team the mirror. Overall
# for/against are identical (5/5) -- only the venue split separates them.
VENUE_NGR = {
    "home": {"matches_with_data": 10,
             "per_match": _rows("home", 8, 2, 5) + _rows("away", 2, 8, 5)},
    "away": {"matches_with_data": 10,
             "per_match": _rows("away", 2, 8, 5) + _rows("home", 8, 2, 5)},
}

MARKETS = {
    "Corners - Over/Under": {"Over 7.5": 1.5, "Under 7.5": 2.5,
                             "Over 8.5": 1.9, "Under 8.5": 1.9,
                             "Over 9.5": 2.6, "Under 9.5": 1.5},
    "Home Team Total Corners": {"Over 2.5": 1.10, "Under 2.5": 7.0,
                                "Over 3.5": 1.35, "Under 3.5": 3.1,
                                "Over 4.5": 1.8, "Under 4.5": 2.0,
                                "Over 5.5": 2.7, "Under 5.5": 1.45},
    "Away Team Total Corners": {"Over 2.5": 1.6, "Under 2.5": 2.3,
                                "Over 3.5": 2.4, "Under 3.5": 1.55},
}


class TestVerifiedVenueAgainstRates(unittest.TestCase):
    def test_venue_split_separates_identical_overall_rates(self):
        exp = cp.team_expectations(VENUE_NGR)
        self.assertIsNotNone(exp)
        self.assertTrue(exp["rates_verified"])
        self.assertEqual(exp["venue_n"], {"home": 5, "away": 5})
        # venue-pooled for/against + home split: home >> away, not the
        # bare +/-0.475 venue adjust on identical 5/5 rates (~1.0 gap)
        self.assertGreater(exp["home"] - exp["away"], 2.0)

    def test_live_lambda_uses_venue_rates(self):
        lam, prov = gs.non_goal_lambda(VENUE_NGR, "corners", 4.75,
                                       venue_adjust=True)
        self.assertIsNotNone(lam)
        self.assertGreater(lam[0] - lam[1], 2.0)
        self.assertEqual(prov, {"home": "per_match_last5",
                                "away": "per_match_last5"})

    def test_unusable_and_excluded_rows_never_count(self):
        bad = [{"usable": False, "team_side": "home",
                "corners_for": 9, "corners_against": 1}] * 5
        excl = [{"usable": True, "team_side": "home",
                 "excluded_families": ["corners"],
                 "corners_for": 9, "corners_against": 1}] * 5
        ngr = {s: {"matches_with_data": 10, "per_match": bad + excl}
               for s in ("home", "away")}
        self.assertIsNone(cp.team_expectations(ngr))

    def test_inflated_matches_with_data_does_not_pass_sample_gate(self):
        ngr = {s: {"matches_with_data": 10,
                   "per_match": _rows(s, 6, 4, 2)}
               for s in ("home", "away")}
        self.assertIsNone(cp.team_expectations(ngr))

    def test_implausible_rate_quarantined(self):
        ngr = {s: {"matches_with_data": 5,
                   "per_match": _rows(s, 20, 1, 5)}
               for s in ("home", "away")}
        self.assertIsNone(cp.team_expectations(ngr))

    def test_season_only_is_unverified_and_against_not_invented(self):
        ngr = {s: {"season_average_fallback": {
            "corner_kicks": {"avg": 8.0, "matches": 15}}}
            for s in ("home", "away")}
        exp = cp.team_expectations(ngr)
        self.assertIsNotNone(exp)
        self.assertFalse(exp["rates_verified"])
        # against = league prior, never against=for (which would give
        # raw 8*8/4.75 = 13.5/team before shrinkage)
        self.assertLess(exp["total"], 15.0)
        # unverified rates price/record but never select
        for cand in cp.price_corners(MARKETS, ngr):
            self.assertFalse(cand["in_set"])
            self.assertFalse(cand["corners_rates_verified"])

    def test_story_mu_venue_split_and_verified_lastx_preferred(self):
        # last-5 for-only present AND verified lastx for/against:
        # verified against-rates win, split carries home advantage.
        enr = {"non_goal_rates": {
            s: {"corners_lastxextended": {
                "for_avg": 5.0, "against_avg": 5.0,
                "for_n": 5, "against_n": 5}}
            for s in ("home", "away")}}
        event = {"eventId": "sr:match:1",
                 "last5": {"home": {"corners": 9.0, "n": 5},
                           "away": {"corners": 9.0, "n": 5}}}
        feats = ss.build_features(event, enrichment=enr)
        c = feats["counts"]["corners"]
        self.assertTrue(feats["corners_rates_verified"])
        self.assertEqual(feats["corners_mu_source"],
                         "corners_lastxextended")
        self.assertAlmostEqual(c["home"] - c["away"], 0.95, places=6)
        self.assertLess(c["home"] + c["away"], 12.0)


class TestDistanceLowLinePenalty(unittest.TestCase):
    def test_penalty_zero_at_and_above_distance_line(self):
        offered = [2.5, 3.5, 4.5, 5.5]
        self.assertEqual(cp.distance_line(5.5, offered), 4.5)
        self.assertEqual(cp.low_line_penalty_pts(5.5, 4.5, offered), 0.0)
        self.assertEqual(cp.low_line_penalty_pts(5.5, 5.5, offered), 0.0)
        self.assertGreater(cp.low_line_penalty_pts(5.5, 3.5, offered), 0.0)
        self.assertGreater(cp.low_line_penalty_pts(5.5, 2.5, offered),
                           cp.low_line_penalty_pts(5.5, 3.5, offered))

    def test_price_corners_penalises_and_unsets_far_below_line(self):
        cands = {c["label"]: c for c in cp.price_corners(MARKETS, VENUE_NGR)}
        low = cands["Home Corners Over 2.5"]
        dist = cands["Home Corners Over 4.5"]
        self.assertGreater(low["conf_extra"], dist["conf_extra"])
        self.assertGreater(low["low_line_penalty_pts"], 0.0)
        self.assertFalse(low["in_set"])  # >1 rung below distance line
        self.assertTrue(low["corners_rates_verified"])

    def test_shadow_would_select_respects_distance(self):
        rows = cp.price_all_corner_markets(MARKETS, VENUE_NGR)
        for r in rows:
            if r.get("outcome") and r.get("line") is not None \
                    and r.get("distance_line") is not None:
                self.assertIn("low_line_penalty_pts", r)
                if r["line"] < r["distance_line"] - 1.0:
                    self.assertFalse(r["would_select"], r)


class TestBatchParity25(unittest.TestCase):
    def test_every_batch_prices_team_2_5(self):
        for name in ("analyse_batch1.py", "analyse_batch2.py",
                     "analyse_batch3.py", "analyse_batch4.py"):
            with open(os.path.join(HERE, name)) as fh:
                src = fh.read()
            self.assertIn("for line in (2.5, 3.5, 4.5):", src, name)
        with open(os.path.join(HERE, "build_batch5.py")) as fh:
            src5 = fh.read()
        self.assertIn("for line in [2.5, 3.5, 4.5, 5.5]:", src5)
        self.assertIn("line in (2.5, 3.5, 4.5)", src5)
        with open(os.path.join(HERE, "analyze_batch6.py")) as fh:
            src6 = fh.read()
        self.assertIn("line in (2.5, 3.5, 4.5)", src6)

    def test_live_drivers_apply_low_line_penalty(self):
        for name in ("analyse_batch1.py", "analyse_batch2.py",
                     "analyse_batch3.py", "analyse_batch4.py",
                     "build_batch5.py", "analyze_batch6.py"):
            with open(os.path.join(HERE, name)) as fh:
                self.assertIn("low_line_penalty_pts", fh.read(), name)


class TestTotalVsTeamShadow(unittest.TestCase):
    def test_summary_row_compares_best_total_vs_best_team_on_nb_ev(self):
        rows = cp.price_all_corner_markets(MARKETS, VENUE_NGR)
        summary = [r for r in rows
                   if r.get("kind") == "corners_total_vs_team"]
        self.assertEqual(len(summary), 1)
        s = summary[0]
        self.assertTrue(s["record_only"])
        self.assertNotIn("in_set", s)
        self.assertNotIn("selectable", s)
        overs = [r for r in rows if (r.get("outcome") or "")
                 .startswith("Over")]
        best_total = max((r for r in overs
                          if r["market"] == "Corners - Over/Under"),
                         key=lambda r: r["ev_pts"])
        best_team = max((r for r in overs
                         if "Team Total Corners" in r["market"]),
                        key=lambda r: r["ev_pts"])
        self.assertEqual(s["best_total"]["ev_pts"], best_total["ev_pts"])
        self.assertEqual(s["best_team"]["ev_pts"], best_team["ev_pts"])
        self.assertEqual(
            s["shadow_nb_ev_winner"],
            "total" if best_total["ev_pts"] >= best_team["ev_pts"]
            else "team")
        self.assertAlmostEqual(
            s["ev_margin_pts"],
            round(best_total["ev_pts"] - best_team["ev_pts"], 2))


class TestProofBarFlagOn(unittest.TestCase):
    def test_flag_default_on_kill_switch_off(self):
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT
        # supersedes flag-OFF; default ON, explicit 0 disables.
        # The proof bar below still fails closed as a label.
        old = os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        try:
            self.assertTrue(cp.enabled())
            os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"
            self.assertFalse(cp.enabled())
        finally:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
            if old is not None:
                os.environ["GOAT_BATCHC_CORNERS_NB"] = old

    def test_proof_bar_requires_all_legs(self):
        good = dict(held_days=7, brier=0.20, brier_implied=0.21,
                    roi_pct=0.0, fair_clv_pct=0.0)
        self.assertTrue(cp.proof_bar_passes(**good))
        for bad in (dict(held_days=6), dict(brier=0.22),
                    dict(roi_pct=-4.4), dict(fair_clv_pct=-7.2),
                    dict(brier=None)):
            self.assertFalse(cp.proof_bar_passes(**{**good, **bad}), bad)

    def test_shadow_stays_record_only_even_with_flag_on(self):
        old = os.environ.get("GOAT_BATCHC_CORNERS_NB")
        os.environ["GOAT_BATCHC_CORNERS_NB"] = "1"
        try:
            rows = cp.price_all_corner_markets(MARKETS, VENUE_NGR)
            self.assertTrue(rows)
            for r in rows:
                self.assertTrue(r["record_only"])
                self.assertNotIn("in_set", r)
        finally:
            if old is None:
                os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
            else:
                os.environ["GOAT_BATCHC_CORNERS_NB"] = old


if __name__ == "__main__":
    unittest.main()
