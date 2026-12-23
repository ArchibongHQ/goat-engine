"""14 Dec 2026 board audit slice 2: rationale / metric / devig.

Regression pins for: push folded into Win (Teplice 79.0 vs true
71.1), mixed conditional/unconditional bases (14/68), template
constants dressed as data, de-vig stale final fields (>5 pts on
46/68), non-partition outcome sets with no fallback (30/101),
stale edge report, and story-rate denominator drift.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import coherence_gate as cg
import devig_shadow
import edge_log
import metric_definitions as md
import p0_live


def teplice():
    # FK Teplice v Sparta Prague, Handicap Home (+2.0) @1.18 as
    # shipped 14 Dec: raw 79.0 (value prob), p_win 0.7111, p_push 0.
    return {"verdict": "SELECTION", "home": "FK Teplice",
            "away": "Sparta Prague", "eventId": "sr:match:teplice",
            "market": "Handicap", "outcome": "Home (+2.0)",
            "market_family": "asian_handicap", "odds": 1.18,
            "raw_prob": 79.0, "implied_prob": 79.2,
            "confidence": 79.0, "value_edge": -0.2, "raw_edge": -0.2,
            "p_win": 0.7111250816155809, "p_push": 0.0}


class TestPushNotFolded(unittest.TestCase):
    def test_teplice_push_recovered_not_folded_into_win(self):
        v = teplice()
        cg.normalise(v)
        self.assertEqual(v["p_win_pct"], 71.1)
        self.assertEqual(v["p_push_pct"], 15.8)
        self.assertEqual(v["p_lose_pct"], 13.1)
        self.assertEqual(v["confidence"], 71.1)
        self.assertEqual(v["push_split_source"],
                         "recovered_from_p_win")
        # EV on the true split, not the folded Win.
        self.assertEqual(v["ev_value"], -0.3)
        text = cg.regenerate_rationale(v, [])
        self.assertIn("win 71.1%, push 15.8%, lose 13.1%", text)
        self.assertNotIn("Win 79.0%", text)

    def test_conditional_and_value_bases_labelled_and_reconcile(self):
        v = teplice()
        cg.normalise(v)
        text = cg.regenerate_rationale(v, [])
        # Conditional basis named; value probability printed so
        # value_edge arithmetic reconciles from the text alone.
        self.assertIn("Conditional on no push: win 84.4% "
                      "(conditional basis)", text)
        self.assertIn("Value probability 79.0% (interim win + "
                      "half push)", text)
        self.assertAlmostEqual(
            v["c_hat_value_prob"] - v["implied_prob"],
            v["value_edge"], places=1)
        self.assertEqual(v["p_conditional_win_pct"], 84.4)

    def test_dnb_push_recovered_from_conditional_raw(self):
        # Isa Town DNB Home @1.01: raw 95.1 conditional, p_win
        # 0.8581, draw (push) folded into lose as shipped.
        v = {"verdict": "SELECTION", "market": "Draw No Bet",
             "outcome": "Home", "market_family": "draw_no_bet",
             "odds": 1.01, "raw_prob": 95.1, "implied_prob": 90.2,
             "p_win": 0.8581, "p_push": 0.0}
        cg.normalise(v)
        self.assertEqual(v["p_win_pct"], 85.8)
        self.assertEqual(v["p_push_pct"], 9.8)
        self.assertEqual(v["p_lose_pct"], 4.4)
        # Canonical value basis: win plus half push, so the value
        # probability is 85.8 plus 4.9 and the edge over the
        # de-vigged implied 90.2 is half a point.
        self.assertEqual(v["c_hat_value_prob"], 90.7)
        self.assertEqual(v["value_edge"], 0.5)

    def test_unknown_split_never_fabricated(self):
        # Otelul Away (+1.0): no p_win, no p_push recorded.
        v = {"verdict": "SELECTION", "market": "Handicap",
             "outcome": "Away (+1.0)",
             "market_family": "asian_handicap", "odds": 1.32,
             "raw_prob": 74.5, "implied_prob": 70.8,
             "p_win": None, "p_push": 0.0}
        cg.normalise(v)
        self.assertFalse(v["push_split_known"])
        self.assertIsNone(v["p_win_pct"])
        self.assertIsNone(v["ev_value"])
        self.assertEqual(v["confidence_basis"],
                         "calibrated_value_prob_push_split_unknown")
        self.assertIn("push_split_unknown",
                      cg.coherence_violations(v))
        text = cg.regenerate_rationale(v, [])
        self.assertIn("not folded into Win", text)
        self.assertNotIn("Win 74.5%", text)

    def test_normalise_idempotent_after_recovery(self):
        v = teplice()
        cg.normalise(v)
        first = {k: v[k] for k in ("confidence", "p_win_pct",
                                   "p_push_pct", "ev_value",
                                   "value_edge", "push_split_source")}
        cg.normalise(v)
        self.assertEqual(first, {k: v[k] for k in first})

    def test_constants_not_dressed_as_data(self):
        v = teplice()
        v["rationale_pre_assignment"] = (
            "Model lambda H 1.23 / A 1.75 (total 2.98; "
            "book-implied total 2.98 where available; league mean "
            "2.60) from de-vigged 1X2. Form: A W (ppg None, pos "
            "None) vs B L. Previews found: 0..")
        cg.normalise(v)
        text = cg.regenerate_rationale(v, [])
        self.assertNotIn("league mean 2.60", text)
        self.assertIn("default constant, not league-measured", text)
        self.assertNotIn("book-implied total 2.98 where available",
                         text)
        self.assertNotIn("None", text)
        self.assertNotIn("..", text.replace("...", ""))

    def test_negative_ev_reconciling_sentence(self):
        v = teplice()
        cg.normalise(v)
        text = cg.regenerate_rationale(v, ["negative_ev"])
        self.assertIn("analysis pick", text)
        self.assertIn("not a value claim", text)


class TestMetricDefinitions(unittest.TestCase):
    def test_story_denominator_is_selections_not_fixtures(self):
        # Truth slice 15 Dec 2026: exact recomputes from shipped
        # market/outcome, so fixtures carry them.
        verdicts = (
            [{"verdict": "SELECTION", "story_exact_match": True,
              "market": "M", "outcome": "Home",
              "story_pick": {"market": "M", "outcome": "Home"}}] * 57
            + [{"verdict": "SELECTION", "story_exact_match": False,
                "market": "M", "outcome": "Away",
                "story_pick": {"market": "M", "outcome": "Home"}}] * 11
            + [{"verdict": "NO_BET"}] * 39)
        rates = md.story_rates(verdicts)
        self.assertEqual(rates["selections"], 68)
        self.assertEqual(rates["denominator"], "shipped SELECTIONs")
        self.assertAlmostEqual(rates["story_exact_match_rate"],
                               57 / 68, places=4)

    def test_push_capable_detection(self):
        self.assertTrue(md.is_push_capable(
            {"market_family": "asian_handicap",
             "outcome": "Home (+2.0)"}))
        self.assertFalse(md.is_push_capable(
            {"market_family": "asian_handicap",
             "outcome": "Home (+1.5)"}))
        self.assertTrue(md.is_push_capable(
            {"market_family": "draw_no_bet", "outcome": "Home"}))
        self.assertTrue(md.is_push_capable(
            {"market_family": "totals", "outcome": "Over 2.0"}))
        self.assertFalse(md.is_push_capable(
            {"market_family": "totals", "outcome": "Over 2.5"}))


class TestDevigFallbackAndReprice(unittest.TestCase):
    def test_non_partition_set_takes_labelled_fallback(self):
        rec = devig_shadow.shadow_record({
            "odds": [1.15, 1.2, 1.3, 1.4, 1.5, 1.6],
            "family": "excluded_number_of_goals"})
        self.assertFalse(rec["partition"])
        self.assertEqual(rec["method"], "raw_implied_no_devig")
        self.assertIn("non-partition", rec["fallback"])
        # Raw implied for the 1.15 shot -- never the 0.15% absurdity
        # power de-vig over overlapping outcomes produced.
        self.assertAlmostEqual(rec["shadow_p"][0], 1 / 1.15, places=5)

    def test_partition_book_still_devigs(self):
        rec = devig_shadow.shadow_record(
            {"odds": [2.0, 3.4, 3.8], "family": "1x2"})
        self.assertTrue(rec["partition"])
        self.assertEqual(rec["method"], "shin")
        self.assertAlmostEqual(sum(rec["shadow_p"]), 1.0, places=5)

    def _event(self, odds_home=1.18, odds_away=4.6):
        return {"eventId": "sr:match:teplice", "markets": [{
            "id": "16", "specifier": "hcp=2.0",
            "outcomes": {"Home (+2.0)": odds_home,
                         "Away (-2.0)": odds_away}}]}

    def test_reprice_after_final_pick_change(self):
        v = teplice()
        v.update({"market_id": "16", "specifier": "hcp=2.0",
                  "p_fair_live": 0.0015, "edge_live_pts": 75.2,
                  "devig_method_live": "power"})
        rep, _ = p0_live.reprice_devig(
            [v], {"sr:match:teplice": self._event()},
            stage="test_final")
        self.assertEqual(rep["repriced"], 1)
        self.assertAlmostEqual(v["p_fair_live"] * 100,
                               v["implied_prob"], delta=0.1)
        self.assertNotEqual(v["edge_live_pts"], 75.2)
        self.assertEqual(v["devig_pick_key"], p0_live.pick_key(v))

    def test_unpriceable_pick_clears_stale_devig(self):
        v = teplice()
        v.update({"p_fair_live": 0.0015, "edge_live_pts": 75.2,
                  "devig_method_live": "power"})
        rep, _ = p0_live.reprice_devig([v], {}, stage="test_final")
        self.assertEqual(rep["cleared_stale"], 1)
        self.assertIsNone(v["p_fair_live"])
        self.assertIsNone(v["edge_live_pts"])
        self.assertIsNone(v["devig_method_live"])


class TestEdgeReportFreshness(unittest.TestCase):
    def test_stale_selected_subset_flagged_not_quoted(self):
        rows = [{"priced": True, "selected": True,
                 "value_edge_pts": 1.0, "raw_edge_pts": 2.0,
                 "edge_comp": 55.0, "family": "totals"}] * 101
        report = edge_log.edge_report(rows, expected_selected=68)
        self.assertTrue(report["stale_selected"])
        text = edge_log.render_text(report)
        self.assertIn("STALE SELECTED SUBSET", text)
        self.assertIn("stored edge_report file", text)

    def test_fresh_selected_subset_not_flagged(self):
        rows = [{"priced": True, "selected": True,
                 "value_edge_pts": 1.0, "raw_edge_pts": 2.0,
                 "edge_comp": 55.0, "family": "totals"}] * 68
        report = edge_log.edge_report(rows, expected_selected=68)
        self.assertFalse(report["stale_selected"])


if __name__ == "__main__":
    unittest.main()
