"""Peter 24 Dec 2026 07:25 WAT correction.

Simulated Reality fixtures are banned and never added. Goal-rich
priority is Peter's named list only, in the slip builder only.
Every other league is neutral: no measured demotion, no watchlist
move, no enrichment or analysis priority, no league cap or quota.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import goals_rich as gr  # noqa: E402
import market_register as mr  # noqa: E402
import slip_builder as sb  # noqa: E402


def leg(league, country=None, **kw):
    v = {"eventId": kw.pop("eventId", "sr:match:1"), "league": league,
         "home": kw.pop("home", "Home"), "away": kw.pop("away", "Away"),
         "level": "Senior", "c_hat": 80.0}
    if country:
        v["country"] = country
    v.update(kw)
    return v


class TestSrlBanned(unittest.TestCase):
    def test_registry_contains_zero_srl(self):
        reg = gr.load_registry()
        blob = json.dumps(reg).lower()
        self.assertEqual(blob.count("simulated"), 0)
        self.assertEqual(blob.count("srl"), 0)

    def test_shared_classifier(self):
        self.assertTrue(mr.is_simulated_fixture(
            leg("Premier League SRL", "Simulated Reality League")))
        self.assertTrue(mr.is_simulated_fixture(
            leg("Premier League", home="Arsenal Srl")))
        self.assertTrue(mr.is_simulated_fixture(
            leg("Simulated Reality League")))
        self.assertFalse(mr.is_simulated_fixture(
            leg("Premier League", "England")))

    def test_srl_never_slip_eligible(self):
        v = leg("Bundesliga SRL", "Simulated Reality League",
                verdict="SELECTION", market="Over/Under",
                outcome="Over 1.5", odds=1.4, confidence=80,
                raw_prob=0.8, implied_prob=70.0, lb_ev=0.05,
                ev_value=5.0, combined_score=5.0, value_edge=5.0,
                ranking_edge=5.0, kickoff_wat="2026-12-24 20:00",
                gate_labels=[], ranking_penalty_pts=0.0,
                story_pick={"market": "Over/Under",
                            "outcome": "Over 1.5"},
                story_disagrees=False,
                goal_verifier={"action": "KEEP", "evidence_audit":
                               {"verdict": "SUPPORTED"}})
        eligible, ineligible = sb.eligible_legs([v], sb.load_config())
        self.assertEqual(eligible, [])
        self.assertEqual(ineligible[0][1], "srl_simulated")


class TestNamedListOnly(unittest.TestCase):
    def test_registry_is_named_list_plus_exceptions(self):
        reg = gr.load_registry()
        keys = {e["key"] for e in reg["leagues"]}
        self.assertEqual(len(keys), 13)
        self.assertIn("Austria|Bundesliga|senior", keys)
        self.assertIn("England|Premier League 2|non-senior", keys)

    def test_named_tier_a_and_b_priority(self):
        self.assertEqual(gr.priority(leg("Eredivisie"))[:2],
                         (0, "tier_a"))
        self.assertEqual(
            gr.priority(leg("Bundesliga", "Germany"))[:2],
            (0, "tier_a"))
        self.assertEqual(
            gr.priority(leg("Premier League", "England"))[:2],
            (1, "tier_b"))
        self.assertEqual(gr.bonus("three_odds", leg("Eredivisie")), 1.5)
        self.assertEqual(
            gr.bonus("goal_rush", leg("A-League", "Australia")), 0.75)

    def test_other_leagues_neutral_never_demoted(self):
        cases = [
            leg("Turkiye Kupasi", "Turkiye", league_status="usable",
                league_mean_total=2.0, league_over15_prior=0.5),
            leg("Jordan League", "Jordan", league_status="usable",
                league_mean_total=2.0, league_over15_prior=0.5),
            leg("Regionalliga Ost", "Austria Amateur"),
            leg("Karntner Liga", "Austria Amateur"),
            leg("Bundesliga", "Austria"),
            leg("Ligue 1", "France"),
            leg("Unknown League", "Nowhere"),
        ]
        for v in cases:
            cls, label, reason = gr.priority(v)
            self.assertEqual((cls, label), (2, "neutral"), v)
            self.assertNotIn("measured-low", reason)
            self.assertNotIn("watch", reason.lower())
            self.assertNotIn("deprioritis", reason.lower())
            self.assertEqual(gr.bonus("three_odds", v), 0.0)

    def test_strong_fixture_does_not_create_priority_class(self):
        v = leg("Ligue 1", "France", market_band="A", lam_book=3.5)
        self.assertEqual(gr.priority(v)[:2], (2, "neutral"))

    def test_pl2_nonsenior_no_bonus(self):
        v = leg("Premier League 2", "England")
        self.assertEqual(gr.priority(v)[1], "non_senior")
        self.assertEqual(gr.bonus("three_odds", v), 0.0)

    def test_enrichment_order_unchanged(self):
        fx = [leg("Ligue 1", eventId="1"),
              leg("Eredivisie", eventId="2"),
              leg("A-League", "Australia", eventId="3")]
        self.assertEqual(
            [v["eventId"] for v in gr.enrichment_order(fx)],
            ["1", "2", "3"])

    def test_no_league_cap_function(self):
        self.assertFalse(hasattr(gr, "apply_league_cap"))

    def test_bonus_slip_builder_categories_only(self):
        v = leg("Eredivisie")
        self.assertEqual(gr.bonus("value_picks", v), 0.0)
        self.assertEqual(gr.bonus("top_5", v), 0.0)
        self.assertEqual(gr.bonus("steady_2", v), 0.0)


if __name__ == "__main__":
    unittest.main()
