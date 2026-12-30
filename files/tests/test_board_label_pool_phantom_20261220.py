"""Sibling PR 893 real-data fixes, integrated 20 Dec 2026.

Kept: rich fixture not thin, stale audit named on the card,
Slip Score tier aliases and derivation, nine qualified legs
rank. Superseded parts are pinned as superseded: placeholder
reconciliation is Slice B (probe bindable markets, keep real
fixtures, named exclusions), a WEAKLY_SUPPORTED corners leg
stays watchlist (Slice A, slip pool needs SUPPORTED). A
lower-bound EV below the former clean floor is slip-eligible,
penalty-ranked and labelled cautious value margin below on the card since
Peter discarded that fence on 24 Dec 2026.
"""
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
        "ev_value": 1.03,
        "kickoff_wat": "2026-12-20T19:30:00+01:00",
        "odds_retrieved_at": "2026-12-20T15:59:00+00:00",
        "evidence_audit_accepted_verdict": "WEAKLY_SUPPORTED",
        "data_score_published": 65.0, "story_data_100": 65.0,
        "previews_found": 5, "thin_data": False,
        "corners_lambda": {"source": "non_goal_rates last 5",
                           "home": 5.0, "away": 4.65, "total": 9.65},
        "story_data_score_components": {
            "last5": 20.0, "h2h": 10.0, "stats": 10.0,
            "venue": 15.0, "corners_rates": 10.0},
        "gate_labels": ["verifier_labelled", "negative_ev"],
        "slip_eligible": True,
    }
    base.update(kw)
    return base


class BoardLabelPoolPhantomTest(unittest.TestCase):
    def test_rich_fixture_not_thin(self):
        cov = bp.coverage_vector(verdict(), NOW)
        self.assertEqual(cov["tier"], "partial")
        self.assertEqual(cov["quality"], 65.0)
        self.assertEqual(cov["capped_quality"], 65.0)

    def test_weakly_corners_watchlist_supported_eligible(self):
        # Slice A wins over PR 893 here: the slip pool needs a
        # SUPPORTED corners audit, so the card must agree.
        self.assertFalse(bp.gate_pass(verdict(), NOW))
        self.assertEqual(bp.pick_label(verdict(), NOW),
                         "Analysis pick (watchlist)")
        ok = verdict(evidence_audit_accepted_verdict="SUPPORTED")
        self.assertTrue(bp.gate_pass(ok, NOW))
        self.assertEqual(bp.pick_label(ok, NOW), "Slip-eligible")

    def test_lb_below_clean_band_stays_watchlist(self):
        # Test-change-reason: Peter 29 Dec 2026 superseded the
        # 24 Dec discard. Below minus 21.8 percent routes to
        # Lottery only, so the pick is watchlist on the clean
        # board surface, and the card still prints the literal
        # words cautious value margin below with the ranking
        # penalty, so the label reaches this surface too.
        v = verdict(market="Over 1.5 Goals", outcome="Over 1.5",
                    confidence=40.0, odds=2.0, lb_ev=-0.30,
                    evidence_audit_accepted_verdict="SUPPORTED")
        self.assertFalse(bp.gate_pass(v, NOW))
        self.assertEqual(bp.pick_label(v, NOW),
                         "Analysis pick (watchlist)")
        card = bp.card_text(v, NOW)
        self.assertIn("cautious value margin below", card)
        self.assertIn("ranking penalty of 8.2 points", card)

    def test_under_never_slip_eligible(self):
        v = verdict(market="Total Goals", outcome="Under 2.5",
                    evidence_audit_accepted_verdict="SUPPORTED")
        self.assertFalse(bp.gate_pass(v, NOW))

    def test_over_in_over_or_under_market_is_not_under(self):
        over = verdict(market="Over or Under", outcome="Over 2.5",
                       evidence_audit_accepted_verdict="SUPPORTED")
        self.assertTrue(bp.gate_pass(over, NOW))
        under = verdict(market="Over or Under", outcome="Under 2.5",
                        evidence_audit_accepted_verdict="SUPPORTED")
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

    def test_placeholder_nine_reconcile_named(self):
        # Slice B supersedes the phantom drop: no bindable
        # market means a named exclusion, listed equals
        # reported plus excluded.
        fixtures = [{"eventId": "sr:match:1", "home": "A",
                     "away": "B"}]
        fixtures += [{
            "eventId": "sr:match:11111111481596%d" % i,
            "home": "H%d" % i, "away": "A%d" % i,
            "league": "Cup", "ko": "2026-12-20 17:00:00+01:00",
        } for i in range(9)]
        recon = bp.reconcile_fixture_counts(
            fixtures, [verdict()], [])
        self.assertTrue(recon["ok"], recon["problems"])
        self.assertEqual(recon["counts"],
                         {"listed": 10, "reported": 1,
                          "excluded": 9})
        self.assertTrue(all(
            r["reason_code"]
            == "placeholder_id_no_bindable_markets"
            for r in recon["excluded"]))

    def test_unexplained_fixture_fails_reconciliation(self):
        recon = bp.reconcile_fixture_counts(
            [{"eventId": "sr:match:2", "home": "A", "away": "B"}],
            [], [])
        self.assertFalse(recon["ok"])
        self.assertEqual(len(recon["unexplained_ids"]), 1)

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
            sc._data_tier_value({"data_score_published": 75.0},
                                values),
            (1.0, "Full"))
        self.assertEqual(
            sc._data_tier_value(
                {"score_breakdown": {"data": 30.0}}, values),
            (0.3, "Sparse"))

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
