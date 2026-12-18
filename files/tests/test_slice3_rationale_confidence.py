"""Slice 3 P0 (13 Dec board audit items 4-5): rationale restore +
thin discount enforced + divergence/xG/news absence printed.

Audit evidence: final rationale template mentioned form/xG/H2H/news/
gaps on 0/625 (pre-assignment median 916 chars vs final 371); thin
median confidence 60.1 (the -5 thin discount was overwritten by the
coherence normalise); xG 0/625, previews 0/625, news rows 23/625 yet
absence was never printed; audit text could describe a stale market.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import coherence_gate
import data_honesty


def sel(**kw):
    v = {"verdict": "SELECTION", "home": "Alpha", "away": "Beta",
         "eventId": "sr:match:9", "market": "Double Chance",
         "outcome": "Home or Draw", "market_family": "double_chance",
         "odds": 1.50, "raw_prob": 70.0, "implied_prob": 63.0,
         "confidence": 70.0, "value_edge": 7.0, "raw_edge": 7.0,
         "thin_data": False, "story_thin_data": False,
         "data_score_published": 55.0, "story_data_100": 55.0,
         "verdict_data_score": 35.0, "data_score_divergence": 20.0,
         "xg_kind": "none", "news_rows_verified": 0,
         "previews_found": 0,
         "score_breakdown": {"data": 55, "news": 40},
         "odds_retrieved_at": "2026-12-13T01:00:00+00:00",
         "rationale_pre_assignment": (
             "Alpha v Beta (League, kickoff 2026-12-13 15:00 WAT). "
             "Model rates the home win 55.0% / draw 25.0% / away win "
             "20.0% (expected goals 1.80 / 0.90). "
             "Form: Alpha WWDLW (ppg 2.00) vs Beta LLDWL (ppg 0.80); "
             "season Over 2.5 H 60.0% / A 40.0%. "
             "H2H: Alpha unbeaten in the last 4 meetings. "
             "Pick: Over/Under Over 2.5 @ 2.10 - raw probability "
             "52.0%, combined score 61.00 (data 35). "
             "Previews: 0 source(s) () - research pick was None. "
             "Runner-up: Over 1.5 @ 1.30 (calibrated edge +9.0).")}
    v.update(kw)
    return v


class TestThinDiscountEnforced(unittest.TestCase):
    def test_thin_confidence_discounted_five_points(self):
        thin = sel(thin_data=True, story_thin_data=True,
                   data_score_published=35.0)
        rich = sel()
        coherence_gate.normalise(thin)
        coherence_gate.normalise(rich)
        self.assertEqual(thin["thin_discount_pts"], 5.0)
        self.assertEqual(rich["thin_discount_pts"], 0.0)
        self.assertAlmostEqual(rich["confidence"] - thin["confidence"],
                               5.0, places=1)
        self.assertAlmostEqual(thin["value_edge"],
                               rich["value_edge"] - 5.0, places=1)

    def test_published_below_floor_counts_thin_without_flag(self):
        v = sel(thin_data=False, story_thin_data=False,
                data_score_published=39.0)
        coherence_gate.normalise(v)
        self.assertEqual(v["thin_discount_pts"], 5.0)

    def test_thin_discount_idempotent(self):
        v = sel(thin_data=True)
        coherence_gate.normalise(v)
        first = v["confidence"]
        coherence_gate.normalise(v)
        self.assertEqual(v["confidence"], first)


class TestRationaleRestore(unittest.TestCase):
    def rationale(self, **kw):
        v = sel(**kw)
        coherence_gate.normalise(v)
        return v, coherence_gate.regenerate_rationale(v, ["data_thin"])

    def test_fixture_narrative_restored_pick_sentences_dropped(self):
        _v, rat = self.rationale()
        self.assertIn("Form: Alpha WWDLW", rat)
        self.assertIn("H2H: Alpha unbeaten", rat)
        self.assertIn("expected goals 1.80 / 0.90", rat)
        # Stale pick sentences never ride along.
        self.assertNotIn("Pick: Over/Under Over 2.5", rat)
        self.assertNotIn("Runner-up", rat)
        self.assertNotIn("combined score 61.00", rat)
        self.assertIn("Assigned market: Double Chance Home or Draw", rat)

    def test_gaps_and_absence_printed(self):
        _v, rat = self.rationale()
        self.assertIn("xG: Not publicly available", rat)
        self.assertIn("no verified news rows", rat)
        self.assertIn("previews found: 0", rat)
        self.assertIn("Data score 55", rat)

    def test_divergence_printed_and_resolved(self):
        _v, rat = self.rationale()
        self.assertIn("divergence 20", rat)
        self.assertIn("story 55", rat)
        self.assertIn("legacy verdict 35", rat)
        self.assertIn("not averaged", rat)

    def test_thin_discount_printed(self):
        _v, rat = self.rationale(thin_data=True, story_thin_data=True,
                                 data_score_published=35.0)
        self.assertIn("THIN DATA", rat)
        self.assertIn("thin-data penalty -5.0 pts applied to "
                      "confidence (fixed policy constant", rat)

    def test_sources_printed_when_present(self):
        _v, rat = self.rationale(
            odds_check={"odds_source": "inventory_exact"},
            xg_kind="apwin", xg_source="apwin_shadow")
        self.assertIn("inventory_exact", rat)
        self.assertIn("apwin", rat)


class TestStaleAudit(unittest.TestCase):
    def test_audit_describing_old_market_flagged_stale(self):
        v = sel(pick_changed_from="Over/Under Over 2.5",
                goal_verifier={"evidence_audit": {
                    "verdict": "WEAKLY_SUPPORTED", "delta_pts": 3.0,
                    # Bound stamp for the old pick (18 Dec evidence
                    # binding): exact key differs from the final
                    # Double Chance pick, so it reads stale.
                    "audited_market": "Over/Under",
                    "audited_outcome": "Over 2.5",
                    "audited_specifier": "total=2.5",
                    "audited_odds": 2.10,
                    "evidence": "totals Over 2.5 recomputed 52.0%"}})
        coherence_gate.normalise(v)
        rat = coherence_gate.regenerate_rationale(v)
        self.assertTrue(v["evidence_audit_stale"])
        self.assertIn("Evidence audit stale", rat)
        self.assertIn("Over/Under Over 2.5", rat)
        self.assertNotIn("WEAKLY_SUPPORTED", rat)

    def test_audit_matching_final_market_printed(self):
        v = sel(goal_verifier={"evidence_audit": {
            "verdict": "SUPPORTED", "delta_pts": 1.5,
            # Bound stamp matching the final pick exactly (18 Dec
            # evidence binding); an unbound audit now downgrades.
            "audited_market": "Double Chance",
            "audited_outcome": "Home or Draw",
            "audited_specifier": "",
            "audited_odds": 1.50,
            "evidence": "double chance recomputed 68.5%"}})
        coherence_gate.normalise(v)
        rat = coherence_gate.regenerate_rationale(v)
        self.assertFalse(v["evidence_audit_stale"])
        self.assertIn("Evidence audit (Double Chance Home or Draw): "
                      "SUPPORTED", rat)


class TestDivergenceResolutionRecord(unittest.TestCase):
    def test_reconcile_records_resolution(self):
        v = sel(score_breakdown={"data": 35, "news": 100})
        data_honesty.reconcile(v, {"data_100": 55.0,
                                   "thin_data": False})
        self.assertEqual(v["data_score_published"], 55.0)
        self.assertEqual(v["data_score_divergence"], 20.0)
        self.assertIn("not averaged", v["data_score_divergence_resolution"])
        self.assertIn("story", v["data_score_divergence_resolution"])


if __name__ == "__main__":
    unittest.main()
