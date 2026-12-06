#!/usr/bin/env python3
"""Tests for verifier_independence.py (D3 + D23).

Stdlib unittest only. Run from the slice-b-verifier staging dir:
    python3 -m unittest test_verifier_independence -v
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import verifier_independence as vi
from verifier_independence import (
    DecisionsFittingRefused, VerifierCalibrationMap, fit_on_outcomes,
    guard_fit_input, label_disagreement, market_sweep, audit_as_of,
    calibration_band_check, cross_feed_check, independence_audit,
    update_pi_ratings, pi_lambdas, ordered_logit_1x2,
    negative_binomial_over, verifier_probability, new_pi_ratings,
)


class TestLabelDisagreement(unittest.TestCase):
    def test_noise_under_3pp_same_market_same_value(self):
        r = label_disagreement(0.70, 0.72, "totals|Over 2.5",
                               "totals|Over 2.5", True, True)
        self.assertEqual(r["label"], "NOISE")
        self.assertFalse(r["hold"])
        self.assertEqual(r["action"], "KEEP")
        self.assertAlmostEqual(r["delta_pp"], 2.0)

    def test_genuine_at_5pp(self):
        r = label_disagreement(0.70, 0.65)
        self.assertEqual(r["label"], "GENUINE_DISAGREEMENT")
        self.assertTrue(r["hold"])
        self.assertEqual(r["action"], "KEEP_LABELLED")

    def test_genuine_different_best_market_even_when_close(self):
        r = label_disagreement(0.70, 0.71, "totals|Over 2.5",
                               "1x2|Home")
        self.assertEqual(r["label"], "GENUINE_DISAGREEMENT")
        self.assertTrue(r["hold"])

    def test_genuine_value_threshold_crossed(self):
        # Engine says value, verifier says no value, probabilities close.
        r = label_disagreement(0.70, 0.69, "totals|Over 2.5",
                               "totals|Over 2.5", True, False)
        self.assertEqual(r["label"], "GENUINE_DISAGREEMENT")

    def test_grey_zone_3_to_5pp_no_other_trigger_is_logged_not_held(self):
        r = label_disagreement(0.70, 0.66, "totals|Over 2.5",
                               "totals|Over 2.5", True, True)
        self.assertEqual(r["label"], "NOISE")
        self.assertFalse(r["hold"])
        self.assertEqual(r["action"], "KEEP")

    def test_outlier_engine_far_from_close(self):
        r = label_disagreement(0.70, 0.68, close_q=0.55)
        self.assertEqual(r["label"], "OUTLIER")
        self.assertTrue(r["outlier"])
        self.assertTrue(r["bug_check"])
        self.assertTrue(r["hold"])
        self.assertEqual(r["action"], "KEEP_LABELLED")

    def test_outlier_boundary_exactly_10pp_is_not_outlier(self):
        r = label_disagreement(0.70, 0.69, close_q=0.60)
        self.assertNotEqual(r["label"], "OUTLIER")

    def test_outlier_verifier_far_from_close(self):
        r = label_disagreement(0.60, 0.75, close_q=0.60)
        self.assertEqual(r["label"], "OUTLIER")

    def test_missing_probability_is_not_available_never_a_hold(self):
        r = label_disagreement(None, 0.70)
        self.assertIsNone(r["label"])
        self.assertFalse(r["hold"])
        self.assertEqual(r["status"], "not_available")

    def test_hold_never_removes_the_leg(self):
        # The label carries no removal instruction anywhere in the dict.
        r = label_disagreement(0.70, 0.55, close_q=0.68)
        self.assertIn(r["action"], ("KEEP", "KEEP_LABELLED"))
        self.assertNotIn("DROP", str(r))
        self.assertNotIn("REMOVE", str(r).upper().replace("NEVER", ""))


class TestPiRatingsModel(unittest.TestCase):
    def test_cold_start_returns_none(self):
        ratings = new_pi_ratings()
        self.assertEqual(pi_lambdas(ratings, "Arsenal", "Chelsea"),
                         (None, None))
        p, reason = verifier_probability(
            "1x2", "1X2", "Home", "", ratings, "Arsenal", "Chelsea")
        self.assertIsNone(p)
        self.assertIn("cold start", reason)

    def test_ratings_update_on_results_and_supremacy_moves(self):
        ratings = new_pi_ratings()
        for _ in range(5):
            update_pi_ratings(ratings, "Arsenal", "Chelsea", 3, 0)
        lam_h, lam_a = pi_lambdas(ratings, "Arsenal", "Chelsea")
        self.assertGreater(lam_h, lam_a)
        # And the reverse fixture favours Chelsea's goals less.
        lam_h2, lam_a2 = pi_lambdas(ratings, "Chelsea", "Arsenal")
        self.assertGreater(lam_a2, lam_h2)

    def test_ordered_logit_sums_to_one_and_favours_home(self):
        probs = ordered_logit_1x2(1.0)
        self.assertAlmostEqual(sum(probs), 1.0, places=6)
        self.assertGreater(probs[0], probs[2])
        probs_neg = ordered_logit_1x2(-1.0)
        self.assertGreater(probs_neg[2], probs_neg[0])
        # A big supremacy still leaves a real draw probability.
        self.assertGreater(ordered_logit_1x2(2.0)[1], 0.05)

    def test_ordered_logit_differs_from_poisson_draw(self):
        # Sanity: the ordered-logit draw is not the independent-Poisson
        # draw; the two families genuinely disagree on draws.
        ph, pd, pa = ordered_logit_1x2(0.0)
        self.assertAlmostEqual(ph, pa, places=6)
        self.assertGreater(pd, 0.20)

    def test_negative_binomial_over_is_monotone_and_bounded(self):
        prev = 1.0
        for line in (0.5, 1.5, 2.5, 3.5):
            p = negative_binomial_over(2.6, line)
            self.assertTrue(0.0 < p < 1.0)
            self.assertLessEqual(p, prev)
            prev = p
        # Whole-number line: P(over 2) < P(over 1.5) is implied above;
        # exact push mass is positive.
        self.assertLess(negative_binomial_over(2.6, 2.0),
                        negative_binomial_over(2.6, 1.5))

    def test_verifier_probability_1x2_and_totals(self):
        ratings = new_pi_ratings()
        for _ in range(10):
            update_pi_ratings(ratings, "Arsenal", "Chelsea", 2, 1)
        p, _ = verifier_probability("1x2", "1X2", "Home", "", ratings,
                                    "Arsenal", "Chelsea")
        self.assertTrue(0.0 < p < 1.0)
        p_o, _ = verifier_probability("totals", "Over/Under", "Over",
                                      "2.5", ratings, "Arsenal", "Chelsea")
        self.assertTrue(0.0 < p_o < 1.0)
        p_dnb, _ = verifier_probability("draw_no_bet", "DNB", "Home", "",
                                        ratings, "Arsenal", "Chelsea")
        self.assertTrue(0.0 < p_dnb < 1.0)

    def test_verifier_probability_dnb_conditioned_above_raw_win(self):
        ratings = new_pi_ratings()
        for _ in range(10):
            update_pi_ratings(ratings, "Arsenal", "Chelsea", 2, 1)
        p_win, _ = verifier_probability("1x2", "1X2", "Home", "", ratings,
                                        "Arsenal", "Chelsea")
        p_dnb, _ = verifier_probability("draw_no_bet", "DNB", "Home", "",
                                        ratings, "Arsenal", "Chelsea")
        self.assertGreater(p_dnb, p_win)

    def test_verifier_probability_unsupported_family(self):
        ratings = new_pi_ratings()
        update_pi_ratings(ratings, "A", "B", 1, 0)
        p, reason = verifier_probability("player_props", "Scorer", "Yes",
                                         "", ratings, "A", "B")
        self.assertIsNone(p)
        self.assertIn("outside", reason)

    def test_btts_yes_plus_no_sums_to_one(self):
        ratings = new_pi_ratings()
        for _ in range(5):
            update_pi_ratings(ratings, "A", "B", 2, 2)
        yes, _ = verifier_probability("btts", "BTTS", "Yes", "", ratings,
                                      "A", "B")
        no, _ = verifier_probability("btts", "BTTS", "No", "", ratings,
                                     "A", "B")
        self.assertAlmostEqual(yes + no, 1.0, places=6)


class TestCrossFeed(unittest.TestCase):
    def test_agree_within_tolerance(self):
        r = cross_feed_check("home_xg", 1.60, 1.75, "FotMob", 0.3)
        self.assertTrue(r["agree"])
        self.assertEqual(r["action"], "agree")

    def test_disagree_never_averages(self):
        r = cross_feed_check("home_xg", 1.60, 2.40, "FotMob", 0.3)
        self.assertFalse(r["agree"])
        self.assertEqual(r["action"], "use_primary_widen_confidence")
        self.assertNotIn("average", r["evidence"].lower())

    def test_missing_value_is_unverifiable(self):
        r = cross_feed_check("home_xg", 1.60, None, "FotMob", 0.3)
        self.assertIsNone(r["agree"])
        self.assertEqual(r["action"], "unverifiable")


class TestMarketSweep(unittest.TestCase):
    def _cands(self):
        return [
            {"market": "Over/Under", "outcome": "Over", "specifier": "2.5",
             "odds": 1.80, "verifier_p": 0.62, "devigged_q": 0.55},
            {"market": "1X2", "outcome": "Home", "specifier": "",
             "odds": 1.50, "verifier_p": 0.70, "devigged_q": 0.65},
            {"market": "BTTS", "outcome": "Yes", "specifier": "",
             "odds": 2.10, "verifier_p": 0.50, "devigged_q": 0.48},
        ]

    def test_no_better_market_when_selected_is_verifier_best(self):
        r = market_sweep(self._cands(),
                         {"market": "1X2", "outcome": "Home",
                          "specifier": ""})
        self.assertFalse(r["better_market_missed"])
        self.assertIsNone(r["missed"])
        self.assertEqual(r["status"], "ok")

    def test_better_market_missed_flagged_and_named(self):
        r = market_sweep(self._cands(),
                         {"market": "BTTS", "outcome": "Yes",
                          "specifier": ""})
        self.assertTrue(r["better_market_missed"])
        self.assertEqual(r["missed"]["market"], "1X2")
        self.assertGreater(r["missed"]["chat_gain_pts"], 2.0)

    def test_within_eps_is_not_missed(self):
        cands = [
            {"market": "Over/Under", "outcome": "Over", "specifier": "2.5",
             "odds": 1.80, "verifier_p": 0.62, "devigged_q": 0.55},
            {"market": "1X2", "outcome": "Home", "specifier": "",
             "odds": 1.50, "verifier_p": 0.63, "devigged_q": 0.65},
        ]
        r = market_sweep(cands, {"market": "Over/Under", "outcome": "Over",
                                 "specifier": "2.5"})
        self.assertFalse(r["better_market_missed"])

    def test_no_candidates_is_not_available(self):
        r = market_sweep([], {"market": "1X2", "outcome": "Home",
                              "specifier": ""})
        self.assertEqual(r["status"], "not_available")
        self.assertFalse(r["better_market_missed"])

    def test_verifier_map_calibrates_sweep(self):
        vmap = VerifierCalibrationMap(temperature=2.0)
        r = market_sweep(self._cands(),
                         {"market": "1X2", "outcome": "Home",
                          "specifier": ""}, verifier_map=vmap)
        self.assertEqual(r["status"], "ok")
        # Temperature 2.0 shrinks 0.70 toward 0.5.
        self.assertLess(r["verifier_best"]["chat_v"], 70.0)


class TestAsOfAudit(unittest.TestCase):
    T0 = "2026-12-03T05:00:00+01:00"

    def test_all_before_decision_is_ok(self):
        r = audit_as_of([
            {"name": "xg", "as_of": "2026-12-03T04:00:00+01:00",
             "source": "FotMob"},
            {"name": "odds", "as_of": "2026-12-03T05:00:00+01:00",
             "source": "SportyBet"}], self.T0)
        self.assertEqual(r["status"], "OK")
        self.assertEqual(r["checked"], 2)

    def test_input_after_decision_is_leak(self):
        r = audit_as_of([
            {"name": "lineup", "as_of": "2026-12-03T05:30:00+01:00",
             "source": "club"}], self.T0)
        self.assertEqual(r["status"], "LEAK")
        self.assertEqual(len(r["violations"]), 1)
        self.assertEqual(r["violations"][0]["name"], "lineup")

    def test_missing_timestamp_is_unverifiable_not_ok(self):
        r = audit_as_of([{"name": "xg", "source": "FotMob"}], self.T0)
        self.assertEqual(r["status"], "UNVERIFIABLE")
        self.assertIn("xg", r["unverifiable"])

    def test_unparseable_decision_time_is_unverifiable(self):
        r = audit_as_of([{"name": "xg", "as_of": "2026-12-03T04:00:00Z"}],
                        "not-a-time")
        self.assertEqual(r["status"], "UNVERIFIABLE")


class TestCalibrationBand(unittest.TestCase):
    def test_earned_band_keeps_claimed(self):
        r = calibration_band_check(72.0, 150, 66.0)
        self.assertEqual(r["band_status"], "earned")
        self.assertEqual(r["reported_conf_pct"], 72.0)

    def test_provisional_band_downgrades_to_global(self):
        r = calibration_band_check(72.0, 40, 66.0)
        self.assertEqual(r["band_status"], "provisional")
        self.assertEqual(r["reported_conf_pct"], 66.0)

    def test_unknown_band_n_is_provisional(self):
        r = calibration_band_check(72.0, None, 66.0)
        self.assertEqual(r["band_status"], "provisional")


class TestD23Guard(unittest.TestCase):
    def _outcome_rows(self, n=20):
        rows = []
        for i in range(n):
            rows.append({"outcome": 1 if i % 2 == 0 else 0,
                         "claimed_p": 0.60 if i % 2 == 0 else 0.45,
                         "event_id": "sr:match:%d" % (1000 + i)})
        return rows

    def test_outcome_rows_pass_guard(self):
        rows = self._outcome_rows()
        self.assertIs(guard_fit_input(rows, source="test"), rows)

    def test_decisions_fed_input_is_refused_every_key(self):
        for key in ("engine_pick", "story_pick", "selected_market",
                    "verdict", "slip", "included_in_slip", "action",
                    "swap", "decided_by", "verifier_action", "decision",
                    "pick", "chosen_market", "selection"):
            rows = self._outcome_rows(3)
            rows[1][key] = "something"
            with self.assertRaises(DecisionsFittingRefused, msg=key):
                guard_fit_input(rows, source="test")

    def test_fit_on_decisions_declaration_refused(self):
        with self.assertRaises(DecisionsFittingRefused):
            guard_fit_input({"fit_on": "decisions", "rows": []})

    def test_malformed_input_raises_value_error_not_refusal(self):
        with self.assertRaises(ValueError):
            guard_fit_input([{"claimed_p": 0.6}])  # no outcome
        with self.assertRaises(ValueError):
            guard_fit_input("not a list")

    def test_fit_on_outcomes_returns_outcomes_only_map(self):
        # Overconfident claimed probs: temperature > 1 should win.
        rows = ([{"outcome": 1, "claimed_p": 0.90}] * 30
                + [{"outcome": 0, "claimed_p": 0.90}] * 30
                + [{"outcome": 1, "claimed_p": 0.60}] * 30
                + [{"outcome": 0, "claimed_p": 0.40}] * 30)
        vmap = fit_on_outcomes(rows, source="test")
        self.assertEqual(vmap.fitted_on, "outcomes")
        self.assertEqual(vmap.n, 120)
        self.assertGreater(vmap.temperature, 1.0)
        # Calibrating 0.90 down toward 0.5.
        self.assertLess(vmap.calibrate(0.90), 0.90)

    def test_fit_on_outcomes_refuses_decisions(self):
        rows = self._outcome_rows(5)
        rows[0]["engine_pick"] = "1X2|Home"
        with self.assertRaises(DecisionsFittingRefused):
            fit_on_outcomes(rows, source="test")

    def test_fit_skips_push_rows_and_counts_them(self):
        rows = self._outcome_rows(10)
        rows.append({"outcome": "push", "claimed_p": 0.70})
        rows.append({"outcome": "void", "claimed_p": 0.70})
        vmap = fit_on_outcomes(rows, source="test")
        self.assertEqual(vmap.n, 10)
        self.assertEqual(vmap.n_skipped, 2)

    def test_fit_needs_at_least_two_scored_outcomes(self):
        with self.assertRaises(ValueError):
            fit_on_outcomes([{"outcome": 1, "claimed_p": 0.6}])

    def test_map_round_trip_and_decisions_map_refused(self):
        vmap = fit_on_outcomes(self._outcome_rows(), source="test")
        restored = VerifierCalibrationMap.from_dict(vmap.to_dict())
        self.assertEqual(restored.temperature, vmap.temperature)
        self.assertEqual(restored.fitted_on, "outcomes")
        with self.assertRaises(DecisionsFittingRefused):
            VerifierCalibrationMap.from_dict(
                {"temperature": 1.5, "fitted_on": "decisions", "n": 50})

    def test_classmethod_fit_also_guards(self):
        rows = self._outcome_rows(5)
        rows[2]["slip"] = "Top 5"
        with self.assertRaises(DecisionsFittingRefused):
            VerifierCalibrationMap.fit(rows, source="test")


class TestIndependenceAudit(unittest.TestCase):
    def _payload(self):
        return {
            "engine_p": 0.70, "verifier_p": 0.62,
            "engine_best": "totals|Over 2.5",
            "verifier_best": "totals|Over 2.5",
            "engine_value": True, "verifier_value": True,
            "close_q": 0.66,
            "candidates": [
                {"market": "Over/Under", "outcome": "Over",
                 "specifier": "2.5", "odds": 1.80, "verifier_p": 0.62,
                 "devigged_q": 0.55},
                {"market": "1X2", "outcome": "Home", "specifier": "",
                 "odds": 1.50, "verifier_p": 0.58, "devigged_q": 0.65}],
            "selected": {"market": "Over/Under", "outcome": "Over",
                         "specifier": "2.5"},
            "as_of_inputs": [
                {"name": "xg", "as_of": "2026-12-03T04:00:00+01:00",
                 "source": "FotMob"}],
            "decision_time": "2026-12-03T05:00:00+01:00",
            "claimed_conf": 72.0, "band_n": 150, "global_calibrated": 66.0,
            "second_feed": {"field": "home_xg", "primary": 1.60,
                            "second": 1.70, "provider": "FotMob",
                            "tolerance": 0.3},
        }

    def test_full_payload_ok_no_hold(self):
        r = independence_audit(self._payload())
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["label"]["label"], "GENUINE_DISAGREEMENT")
        # 8pp gap is genuine -> hold, but the leg is never removed.
        self.assertTrue(r["hold"])
        self.assertIn("INDEPENDENCE_GENUINE_DISAGREEMENT", r["flags"])
        self.assertNotIn("DROP", str(r))

    def test_noise_payload_no_hold(self):
        p = self._payload()
        p["engine_p"] = 0.70
        p["verifier_p"] = 0.69
        r = independence_audit(p)
        self.assertFalse(r["hold"])
        self.assertEqual(r["label"]["label"], "NOISE")

    def test_missing_payload_is_not_available(self):
        r = independence_audit(None)
        self.assertEqual(r["status"], "not_available")
        self.assertFalse(r["hold"])

    def test_empty_payload_is_not_available_not_a_hold(self):
        r = independence_audit({})
        self.assertEqual(r["status"], "not_available")
        self.assertFalse(r["hold"])

    def test_as_of_leak_holds(self):
        p = self._payload()
        p["engine_p"] = 0.70
        p["verifier_p"] = 0.69
        p["as_of_inputs"] = [
            {"name": "lineup", "as_of": "2026-12-03T06:00:00+01:00",
             "source": "club"}]
        r = independence_audit(p)
        self.assertEqual(r["as_of"]["status"], "LEAK")
        self.assertTrue(r["hold"])
        self.assertIn("AS_OF_LEAK", r["flags"])

    def test_better_market_missed_holds(self):
        p = self._payload()
        p["engine_p"] = 0.70
        p["verifier_p"] = 0.69
        p["candidates"] = [
            {"market": "Over/Under", "outcome": "Over", "specifier": "2.5",
             "odds": 1.80, "verifier_p": 0.55, "devigged_q": 0.55},
            {"market": "1X2", "outcome": "Home", "specifier": "",
             "odds": 1.50, "verifier_p": 0.70, "devigged_q": 0.65}]
        r = independence_audit(p)
        self.assertTrue(r["sweep"]["better_market_missed"])
        self.assertTrue(r["hold"])
        self.assertIn("BETTER_MARKET_MISSED", r["flags"])

    def test_second_feed_disagreement_flagged_not_averaged(self):
        p = self._payload()
        p["second_feed"]["second"] = 2.40
        r = independence_audit(p)
        self.assertIn("SECOND_FEED_DISAGREE", r["flags"])
        self.assertEqual(r["second_feed"]["action"],
                         "use_primary_widen_confidence")

    def test_provisional_band_flagged(self):
        p = self._payload()
        p["band_n"] = 12
        r = independence_audit(p)
        self.assertIn("CALIBRATION_BAND_PROVISIONAL", r["flags"])
        self.assertEqual(r["calibration_band"]["reported_conf_pct"], 66.0)

    def test_decisions_fitted_map_refused_in_payload(self):
        p = self._payload()
        p["verifier_map"] = {"temperature": 1.5, "fitted_on": "decisions",
                             "n": 50}
        r = independence_audit(p)
        self.assertEqual(r["status"], "refused")
        self.assertTrue(r["hold"])
        self.assertIn("DECISIONS_FIT_REFUSED", r["flags"])

    def test_outcomes_fitted_map_accepted_in_payload(self):
        p = self._payload()
        p["verifier_map"] = {"temperature": 1.2, "fitted_on": "outcomes",
                             "n": 500}
        r = independence_audit(p)
        self.assertNotEqual(r["status"], "refused")


if __name__ == "__main__":
    unittest.main()
