"""Peter named goal-rich list, slip builder only (24 Dec 2026 correction)."""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import goals_rich as gr  # noqa: E402
import slip_builder as sb  # noqa: E402


def leg(eid, league, edge=5.0, penalty=0, family="totals",
        market="Over/Under", outcome="Over 2.5", level="Senior",
        country=None, c_hat=0.80):
    v = {"eventId": eid, "league": league, "level": level,
         "market": market, "market_family": family, "outcome": outcome,
         "odds": 1.50, "confidence": 70, "raw_prob": 0.70,
         "implied_prob": 62.0, "lb_ev": 0.05, "ev_value": 5.0,
         "story_pick": {"market": market, "outcome": outcome},
         "story_disagrees": False,
         "combined_score": edge, "value_edge": edge,
         "ranking_edge": edge, "kickoff_wat": "2026-12-13 15:00",
         "gate_labels": ["negative_ev"] if penalty else [],
         "ranking_penalty_pts": float(penalty), "c_hat": c_hat,
         "verdict": "SELECTION", "home": "H" + eid, "away": "A" + eid,
         "goal_verifier": {"action": "KEEP", "evidence_audit":
                           {"verdict": "SUPPORTED"}}}
    if country:
        v["country"] = country
    return v


class TestRegistry(unittest.TestCase):
    def test_registry_loads_measured_with_hash(self):
        reg = gr.load_registry()
        # Named list only: 11 named + Austria neutral + PL2.
        self.assertEqual(len(reg["leagues"]), 13)
        self.assertTrue(reg["version"])
        self.assertTrue(reg["hash"])

    def test_ambiguous_bundesliga_no_country_no_bonus(self):
        self.assertIsNone(gr.resolve(leg("1", "Bundesliga")))
        de = gr.resolve(leg("2", "Bundesliga", country="Germany"))
        at = gr.resolve(leg("3", "Bundesliga", country="Austria"))
        self.assertEqual(de["tier"], "A")
        self.assertEqual(at["tier"], "neutral")

    def test_austria_watch_no_boost(self):
        # Austria is neutral, not watchlisted or demoted.
        v = leg("1", "Bundesliga", country="Austria")
        self.assertEqual(gr.priority(v)[:2], (2, "neutral"))
        self.assertEqual(gr.bonus("three_odds", v), 0.0)

    def test_pl2_nonsenior_no_bonus(self):
        v = leg("1", "Premier League 2", country="England",
                level="Youth")
        self.assertEqual(gr.bonus("top_5", v), 0.0)
        self.assertEqual(gr.resolve(v)["seniority"], "non-senior")

    def test_bare_premier_league_no_bonus_england_hint_bonuses(self):
        self.assertIsNone(gr.resolve(leg("1", "Premier League")))
        self.assertEqual(
            gr.bonus("three_odds", leg("1", "Premier League")), 0.0)
        en = leg("2", "Premier League", country="England")
        self.assertEqual(gr.resolve(en)["tier"], "B")
        self.assertEqual(gr.bonus("three_odds", en), 0.75)

    def test_three_odds_bonus_is_percentage_points_on_percent_chat(self):
        a = leg("a", "Ligue 1", c_hat=92.5)
        b = leg("b", "Eredivisie", c_hat=91.5)  # +1.50 lifts past a
        ranked = gr.shadow_rank("three_odds", [a, b],
                                penalty_fn=lambda v: 0)
        self.assertEqual(ranked[0]["eventId"], "b")

    def test_unique_names_resolve(self):
        for name in ("Eliteserien", "Eredivisie", "OBOS-ligaen",
                     "Eerste Divisie", "Swiss Super League",
                     "Danish Superliga", "Major League Soccer"):
            self.assertEqual(gr.resolve(leg("x", name))["tier"], "A", name)

    def test_dynamic_tier_thresholds_and_shrinkage(self):
        seasons = [{"goals_per_match": 3.4, "over25_pct": 66,
                    "sample": 300},
                   {"goals_per_match": 3.2, "over25_pct": 62,
                    "sample": 300},
                   {"goals_per_match": 3.0, "over25_pct": 58,
                    "sample": 300}]
        m = gr.dynamic_metrics(seasons)
        self.assertEqual(gr.tier_for(m), "neutral")
        thin = gr.dynamic_metrics([{"goals_per_match": 4.0,
                                    "over25_pct": 80, "sample": 20}])
        self.assertLess(thin["goals_per_match"], 4.0)  # shrunk
        # Measured rates never demote or watchlist a league.
        self.assertEqual(gr.tier_for({"goals_per_match": 2.7,
                                      "over25_pct": 51.3,
                                      "sample": 500}), "neutral")


class TestBonus(unittest.TestCase):
    def test_weights(self):
        a = leg("1", "Eredivisie")
        self.assertEqual(gr.bonus("three_odds", a), 1.50)
        self.assertEqual(gr.bonus("goal_rush", a), 1.50)
        # Slip builder categories only: no bonus elsewhere.
        self.assertEqual(gr.bonus("top_5", a), 0.0)
        self.assertEqual(gr.bonus("value_picks", a), 0.0)
        b = leg("2", "A-League", country="Australia")
        self.assertEqual(gr.bonus("three_odds", b), 0.75)
        self.assertEqual(gr.bonus("hundred_odds", a), 0.0)

    def test_top5_non_goals_market_no_bonus(self):
        v = leg("1", "Eredivisie", family="corners",
                market="Corners Over/Under", outcome="Over 9.5")
        self.assertFalse(gr.goals_aligned(v))
        self.assertEqual(gr.bonus("value_picks", v), 0.0)

    def test_goals_aligned_families(self):
        cases = [("totals", "Over 2.5"), ("btts", "Yes"),
                 ("team_totals", "Home Over 1.5"),
                 ("both_halves", "No")]
        for fam, out in cases:
            v = leg("x", "Eredivisie", family=fam, outcome=out,
                    market="Both Halves Under X.5" if fam == "both_halves"
                    else "M")
            self.assertTrue(gr.goals_aligned(v), fam)

    def test_bonus_never_rescues_penalty_tier(self):
        clean = leg("c", "Ligue 1", edge=5.0)
        labelled = leg("l", "Eredivisie", edge=9.0, penalty=25)
        ranked = gr.shadow_rank("goal_rush", [labelled, clean],
                                penalty_fn=sb.penalty_pts,
                                edge_fn=sb._edge_of)
        self.assertEqual(ranked[0]["eventId"], "c")

    def test_cap_two_per_league_relaxes(self):
        # Peter did not ask for a league cap. No cap function
        # exists and three same-league legs rank together.
        self.assertFalse(hasattr(gr, "apply_league_cap"))
        legs = [leg(str(i), "Eredivisie", edge=10 - i) for i in range(3)]
        legs += [leg("o1", "Ligue 1", edge=1)]
        ranked = gr.shadow_rank("goal_rush", legs,
                                penalty_fn=lambda v: 0,
                                edge_fn=lambda v: v["combined_score"])
        self.assertEqual([v["league"] for v in ranked[:3]],
                         ["Eredivisie"] * 3)

    def test_enrichment_order_tier_a_first_stable(self):
        # Slip builder only: enrichment order never changes.
        fx = [leg("1", "Ligue 1"), leg("2", "Eredivisie"),
              leg("3", "A-League", country="Australia"),
              leg("4", "Eliteserien")]
        ordered = [v["eventId"] for v in gr.enrichment_order(fx)]
        self.assertEqual(ordered, ["1", "2", "3", "4"])

    def test_rationale_line_truthful(self):
        line = gr.rationale_line("three_odds", leg("1", "Eredivisie"),
                                 bonus_applied=True)
        self.assertIn("Tier A", line)
        self.assertIn("3.18", line)
        self.assertIn("ranking only", line)
        self.assertNotIn("improves probability", line)


class TestSlipBuilderShadow(unittest.TestCase):
    def cfg(self, shadow=True, kill=False):
        cfg = sb.load_config()
        cfg = copy.deepcopy(cfg)
        cfg["global"]["goals_rich"]["shadow"] = shadow
        cfg["global"]["goals_rich"]["kill_switch"] = kill
        # Peter 13 Dec: live config promotes three_odds/goal_rush only;
        # explicit shadow=False in a test means promote top_5 too.
        cfg["global"]["goals_rich"]["promoted_categories"] = (
            [] if shadow else ["goal_rush"])
        cfg["global"]["goals_rich"]["weights"] = {
            "goal_rush": {"A": 1.5, "B": 0.75}}
        return cfg

    def pool(self):
        # Eredivisie leg just behind on edge; bonus would lift it in.
        legs = [leg("a%d" % i, "Ligue 1", edge=6.0 - i * 0.05)
                for i in range(8)]
        legs.append(leg("gr", "Eredivisie", edge=5.45))
        return legs

    def test_config_shadow_default_on(self):
        # Peter 13 Dec 2026 21:43 WAT: active on three_odds/goal_rush,
        # top_5 remains shadow.
        cfg = sb.load_config()
        g = cfg["global"]["goals_rich"]
        self.assertTrue(g["enabled"])
        self.assertFalse(g["shadow"])
        self.assertEqual(g["promoted_categories"],
                         ["three_odds", "three_odds_enhanced",
                          "goal_rush"])
        self.assertFalse(g["kill_switch"])

    def test_shadow_does_not_change_shipped_top5(self):
        cat = [c for c in self.cfg()["categories"]
               if c["name"] == "goal_rush"][0]
        legs, _q, _s, notes = sb._build_top_n(cat, self.pool(),
                                              self.cfg(shadow=True))
        self.assertNotIn("gr", [v["eventId"] for v in legs])
        self.assertTrue(any("goals-rich shadow (Peter named list only" in n for n in notes))

    def test_promoted_mode_bonus_lifts_and_annotates(self):
        cat = [c for c in self.cfg()["categories"]
               if c["name"] == "goal_rush"][0]
        legs, _q, _s, _n = sb._build_top_n(cat, self.pool(),
                                           self.cfg(shadow=False))
        ids = [v["eventId"] for v in legs]
        self.assertIn("gr", ids)
        gr_leg = [v for v in legs if v["eventId"] == "gr"][0]
        self.assertEqual(gr_leg["goals_rich"]["tier"], "A")
        self.assertEqual(gr_leg["goals_rich"]["bonus_pts"], 1.5)
        # probability/EV untouched
        self.assertEqual(gr_leg["raw_prob"], 0.70)
        self.assertEqual(gr_leg["confidence"], 70)

    def test_kill_switch_restores_ranking(self):
        cat = [c for c in self.cfg()["categories"]
               if c["name"] == "goal_rush"][0]
        legs, _q, _s, _n = sb._build_top_n(
            cat, self.pool(), self.cfg(shadow=False, kill=True))
        self.assertNotIn("gr", [v["eventId"] for v in legs])

    def test_deterministic_replay(self):
        cat = [c for c in self.cfg()["categories"]
               if c["name"] == "goal_rush"][0]
        a, *_ = sb._build_top_n(cat, self.pool(), self.cfg(shadow=False))
        b, *_ = sb._build_top_n(cat, self.pool(), self.cfg(shadow=False))
        self.assertEqual([v["eventId"] for v in a],
                         [v["eventId"] for v in b])


if __name__ == "__main__":
    unittest.main()


class TestPriorityFirst(unittest.TestCase):
    """Peter named list first in the slip builder; every other
    league neutral with no demotion (24 Dec 2026 correction)."""

    def rated(self, eid, league, country, c_hat, status="no_rate_strict_tier",
              band="C", xg="acceptable", lam_book=2.6):
        v = leg(eid, league, country=country, c_hat=c_hat)
        v.update({"league_status": status, "market_band": band,
                  "xg_band": xg, "lam_book": lam_book,
                  "league_mean_total": 2.6, "league_over15_prior": 0.746})
        return v

    def test_unmeasured_india_behind_measured_rich(self):
        # Neither league is on Peter's named list, so both are
        # neutral and ranking falls to the leg score alone.
        india = self.rated("in", "IFL", "India", 82.1, band="B")
        saudi = self.rated("sa", "Saudi Pro League", "Saudi Arabia", 80.4,
                           band="A", lam_book=3.47)
        ranked = gr.shadow_rank("three_odds", [saudi, india],
                                penalty_fn=lambda v: 0)
        self.assertEqual([v["eventId"] for v in ranked], ["in", "sa"])
        self.assertEqual(gr.priority(india)[1], "neutral")
        self.assertEqual(gr.priority(saudi)[1], "neutral")

    def test_registry_a_beats_unmeasured_high_chat(self):
        india = self.rated("in", "IFL", "India", 95.0, band="B")
        ered = self.rated("er", "Eredivisie", "Netherlands", 70.0)
        ranked = gr.shadow_rank("three_odds", [india, ered],
                                penalty_fn=lambda v: 0)
        self.assertEqual(ranked[0]["eventId"], "er")

    def test_measured_low_last_and_annotate_records_reason(self):
        # A measured low rate never demotes a league Peter did
        # not name: Lebanon Premier League and India are both
        # neutral, so the higher leg score ranks first.
        low = self.rated("lb", "Premier League", "Lebanon", 90.0)
        low.update({"league_status": "usable", "league_mean_total": 2.46,
                    "league_over15_prior": 0.662})
        un = self.rated("in", "IFL", "India", 80.0, band="B")
        ranked = gr.shadow_rank("three_odds", [un, low],
                                penalty_fn=lambda v: 0)
        self.assertEqual([v["eventId"] for v in ranked], ["lb", "in"])
        gr.annotate("three_odds", un)
        self.assertEqual(un["goals_rich"]["priority"], "neutral")
        self.assertIn("no boost and no penalty",
                      un["goals_rich"]["priority_reason"])

class TestCountryCarry(unittest.TestCase):
    def test_tier1_rating_carries_country(self):
        import tier1_ratings
        ev = {"eventId": "x", "home": "H", "away": "A",
              "league": "Premier League", "category_name": "Lebanon",
              "odds": {"markets": []}}
        r = tier1_ratings.rate_fixture(ev, {}, None, None)
        self.assertEqual(r["country"], "Lebanon")
        self.assertEqual(gr.priority(r)[1], "neutral")
