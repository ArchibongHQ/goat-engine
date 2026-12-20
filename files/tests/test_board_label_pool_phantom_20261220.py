"""Board faults 20 Dec 2026: phantom count, coverage, label pool,
stale audit, Slip Score tier wiring and empty-slip reasons."""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation as bp  # noqa: E402
import slip_contract as sc  # noqa: E402

NOW = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)


def verdict(**kw):
    base = {
        "eventId": "sr:match:1", "home": "Arsenal", "away": "Man Utd",
        "league": "Premier League", "verdict": "SELECTION",
        "market": "Away Team Total Corners", "outcome": "Over 2.5",
        "specifier": "total=2.5", "odds": 1.46, "confidence": 69.2,
        "implied_prob": 64.0, "value_edge": 5.2, "lb_ev": -0.05,
        "kickoff_wat": "2026-12-20T19:30:00+01:00",
        "odds_retrieved_at": "2026-12-20T15:59:00+00:00",
        "evidence_audit_accepted_verdict": "WEAKLY_SUPPORTED",
        "data_score_published": 65.0, "story_data_100": 65.0,
        "previews_found": 5, "thin_data": False,
        "story_data_score_components": {
            "last5": 20.0, "h2h": 10.0, "stats": 10.0,
            "venue": 15.0, "corners_rates": 10.0},
        "gate_labels": ["verifier_labelled", "negative_ev"],
        "slip_eligible": True,
    }
    base.update(kw)
    return base


class BoardLabelPoolPhantomTest(unittest.TestCase):
    def test_rich_fixture_not_thin_and_label_matches_pool(self):
        v = verdict()
        cov = bp.coverage_vector(v, NOW)
        self.assertEqual(cov["tier"], "partial")
        self.assertEqual(cov["quality"], 65.0)
        self.assertEqual(cov["capped_quality"], 65.0)
        self.assertTrue(bp.gate_pass(v, NOW))
        self.assertEqual(bp.pick_label(v, NOW), "Slip-eligible")

    def test_over_in_over_or_under_market_is_not_under(self):
        over = verdict(market="Over or Under", outcome="Over 2.5")
        self.assertTrue(bp.gate_pass(over, NOW))
        under = verdict(market="Over or Under", outcome="Under 2.5")
        self.assertFalse(bp.gate_pass(under, NOW))

    def test_stale_audit_watchlist_with_plain_reason(self):
        v = verdict(evidence_audit_accepted_verdict="NOT_SUPPORTED",
                    evidence_audit_stale=True,
                    gate_labels=["evidence_audit_stale",
                                 "audit_not_supported"])
        self.assertFalse(bp.gate_pass(v, NOW))
        self.assertEqual(bp.pick_label(v, NOW),
                         "Analysis pick (watchlist)")
        self.assertIn("Evidence audit is stale", bp.card_text(v, NOW))

    def test_phantom_nine_reconcile_named(self):
        fixtures = [{"eventId": "sr:match:1", "home": "A", "away": "B"}]
        fixtures += [{
            "eventId": "sr:match:11111111481596%d" % i,
            "home": "H%d" % i, "away": "A%d" % i,
            "league": "Cup", "ko": "2026-12-20 17:00:00+01:00",
        } for i in range(9)]
        recon = bp.excluded_reconciliation(
            fixtures, [verdict()], {})
        self.assertTrue(recon["ok"])
        self.assertEqual(recon["listed"], 10)
        self.assertEqual(recon["reported"], 1)
        self.assertEqual(recon["excluded_count"], 9)
        self.assertTrue(all(r["reason"] == "phantom_11111111"
                            for r in recon["excluded"]))

    def test_unexplained_fixture_fails_reconciliation(self):
        recon = bp.excluded_reconciliation(
            [{"eventId": "sr:match:2", "home": "A", "away": "B"}],
            [], {})
        self.assertFalse(recon["ok"])
        self.assertEqual(len(recon["unexplained"]), 1)

    def test_slip_score_tier_aliases_and_derivation(self):
        values = {"full": 1.0, "standard": 0.65, "sparse": 0.3}
        self.assertEqual(
            sc._data_tier_value({"data_tier": "partial"}, values),
            (0.65, "Standard"))
        self.assertEqual(
            sc._data_tier_value({"data_tier": "thin"}, values),
            (0.3, "Sparse"))
        self.assertEqual(
            sc._data_tier_value(
                {"one_engine": {"coverage": {"tier": "partial"}}},
                values),
            (0.65, "Standard"))
        self.assertEqual(
            sc._data_tier_value({"story_data_100": 65.0}, values),
            (0.65, "Standard"))
        self.assertEqual(
            sc._data_tier_value({"data_score_published": 75.0}, values),
            (1.0, "Full"))

    def test_slip_score_nine_qualified_legs_rank(self):
        legs = []
        for i in range(9):
            leg = verdict(
                eventId="sr:match:%d" % (100 + i),
                confidence=70.0 + i, odds=1.30,
                story_exact_match=True, story_disagrees=False,
                odds_age_hours=0.1)
            leg.pop("data_score_published", None)
            # value_edge is confidence minus de-vigged implied,
            # the definition the release gate checks. Raw 1/odds
            # here made every leg quarantine as inconsistent.
            leg["value_edge"] = (leg["confidence"]
                                 - leg["implied_prob"])
            leg["ev_value"] = (leg["confidence"] / 100.0
                               * leg["odds"] - 1.0) * 100.0
            leg["goal_verifier"] = {"evidence_audit": {
                "verdict": "WEAKLY_SUPPORTED",
                "audited_market": leg["market"],
                "audited_specifier": leg["specifier"],
                "audited_outcome": leg["outcome"],
                "audited_odds": leg["odds"]}}
            legs.append(leg)
        ranked = sc.rank_by_slip_score(legs, "top_3_slip_score")
        self.assertEqual(len(ranked), 9)
        self.assertTrue(all(leg.get("slip_score") is not None
                            for leg in ranked))


if __name__ == "__main__":
    unittest.main()
