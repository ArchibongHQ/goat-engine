#!/usr/bin/env python3
"""F-355 APWin xG shadow fetcher tests. No live calls."""
import json, os, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import apwin_xg

MD = """# Arsenal Standings, Matches, Stats and Results

2026/27 Season · England · Emirates Stadium

### Performance in Premier League 2026/27

- **Matches played:** 14
- **Expected goals (xG):** 1.61
- **Expected goals against (xGA):** 1.22
"""
STALE = MD.replace("2026/27", "2020/21").replace("Premier League", "Serie B")

class Parse(unittest.TestCase):
    def test_parse_hit(self):
        r = apwin_xg.parse_team_page(MD)
        self.assertEqual((r["apwin_xg"], r["apwin_xga"], r["matches_played"]),
                         (1.61, 1.22, 14))
        self.assertEqual(r["season"], "2026/27")
        self.assertEqual(r["source"], "APWin")
        self.assertIn("method unknown", r["method"])
    def test_parse_no_xg(self):
        self.assertIsNone(apwin_xg.parse_team_page("# X\n2026/27 Season")["apwin_xg"])

class Seniority(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(apwin_xg.seniority("Arsenal"), "senior")
        self.assertEqual(apwin_xg.seniority("Sporting CP II"), "reserve")
        self.assertEqual(apwin_xg.seniority("Goztepe U19"), "youth")
        self.assertEqual(apwin_xg.seniority("Arsenal Women"), "women")
    def test_identity_gate_rejects_mismatch(self):
        # senior fixture, II page -> reject; youth fixture, senior page -> reject
        self.assertFalse(apwin_xg.identity_ok("Vitoria SC Guimaraes", "vitoria-sc-guimaraes-ii", "Primeira Liga")[0])
        self.assertFalse(apwin_xg.identity_ok("Gimnastica U19", "gimnastica-torrelavega", "U19")[0])
        self.assertTrue(apwin_xg.identity_ok("Arsenal", "arsenal-fc", "Premier League")[0])
        self.assertTrue(apwin_xg.identity_ok("Sporting CP II", "sporting-cp-ii", "Liga 3")[0])

class Freshness(unittest.TestCase):
    def test_stale_rejected(self):
        ok, why = apwin_xg.freshness_ok(apwin_xg.parse_team_page(STALE), "2026-12-13")
        self.assertFalse(ok); self.assertIn("stale", why)
    def test_current_ok(self):
        self.assertTrue(apwin_xg.freshness_ok(apwin_xg.parse_team_page(MD), "2026-12-13")[0])
    def test_calendar_season_ok(self):
        md = MD.replace("2026/27 Season", "2026 Season").replace("Premier League 2026/27", "Eliteserien 2026")
        self.assertTrue(apwin_xg.freshness_ok(apwin_xg.parse_team_page(md), "2026-12-13")[0])

class Slug(unittest.TestCase):
    def test_alias_wins(self):
        slugs = {"arsenal-fc", "arsenal-de-sarandi", "vitoria-guimaraes-sc", "vitoria-sc-guimaraes-ii"}
        self.assertEqual(apwin_xg.resolve_slug("Arsenal", slugs), "arsenal-fc")
        self.assertEqual(apwin_xg.resolve_slug("Vitoria SC Guimaraes", slugs), "vitoria-guimaraes-sc")
    def test_exact_only_no_guess(self):
        self.assertIsNone(apwin_xg.resolve_slug("Gamma Team", {"gamma-team-ii"}))
        self.assertEqual(apwin_xg.resolve_slug("AC Leon", {"ac-leon"}), "ac-leon")

class ShadowRun(unittest.TestCase):
    def test_shadow_sidecar_and_coverage(self):
        fx = [{"eventId": "sr:match:1", "home": "Arsenal", "away": "AC Leon",
               "league": "Premier League"},
              {"eventId": "sr:match:2", "home": "Gamma Team", "away": "Arsenal",
               "league": "Gamma Ethniki"}]
        pages = {"arsenal-fc": MD, "ac-leon": MD.replace("Arsenal", "AC Leon")}
        with tempfile.TemporaryDirectory() as td:
            out = apwin_xg.run_shadow(fx, td, "2026-12-13",
                slug_index={"arsenal-fc", "ac-leon"},
                fetch=lambda slug: pages.get(slug), budget_s=60)
            self.assertTrue(out["shadow"]); self.assertFalse(out["affects_selections"])
            cov = out["coverage"]
            self.assertEqual(cov["teams_covered"], 2)
            self.assertEqual(cov["fixtures_both_teams"], 1)
            # Denominator is every fixture handed in (full fixtures
            # list), not a prep subset: label must say so.
            self.assertEqual(cov["fixtures"], 2)
            self.assertEqual(cov["population"], "full_fixtures")
            row = out["fixtures"]["sr:match:1"]
            self.assertEqual(row["home"]["apwin_xg"], 1.61)
            self.assertIn("shadow_lambda_home", row)
            self.assertTrue(os.path.exists(os.path.join(td, "apwin_xg_shadow.json")))
            # separate field, never plain xg
            self.assertNotIn("xg", row["home"])
    def test_kill_switch(self):
        cfg = dict(apwin_xg.load_config(), kill_switch=True)
        with tempfile.TemporaryDirectory() as td:
            out = apwin_xg.run_shadow([], td, "2026-12-13", config=cfg,
                                      slug_index=set(), fetch=lambda s: None)
            self.assertEqual(out["status"], "kill_switch")

class SlugVariants(unittest.TestCase):
    def test_suffix_prefix_variants(self):
        s = {"everton-fc", "everton-de-vina-del-mar", "ss-lazio", "molde-fk",
             "real-madrid-cf", "real-madrid-castilla-cf", "afc-bournemouth", "bournemouth-fc"}
        self.assertEqual(apwin_xg.resolve_slug("Everton", s), "everton-fc")
        self.assertEqual(apwin_xg.resolve_slug("Lazio", s), "ss-lazio")
        self.assertEqual(apwin_xg.resolve_slug("Molde", s), "molde-fk")
        self.assertEqual(apwin_xg.resolve_slug("Real Madrid", s), "real-madrid-cf")
        self.assertEqual(apwin_xg.resolve_slug("Bournemouth", s), "bournemouth-fc")
    def test_unique_token_superset(self):
        s = {"brighton-hove-albion-fc", "brighton-and-hove-albion-u23"}
        self.assertEqual(apwin_xg.resolve_slug("Brighton", s), "brighton-hove-albion-fc")
    def test_ambiguous_superset_rejected(self):
        s = {"norwich-city-fc", "norwich-united", "norwich-cbs-fc"}
        self.assertIsNone(apwin_xg.resolve_slug("Norwich", s))

class Candidates(unittest.TestCase):
    def test_candidates_ranked_and_league_gate(self):
        s={"1-fsv-mainz-05","tsv-schott-mainz","ca-osasuna","ssc-napoli","napoli-under-19"}
        self.assertIn("1-fsv-mainz-05", apwin_xg.candidate_slugs("Mainz", s))
        self.assertIn("ca-osasuna", apwin_xg.candidate_slugs("Osasuna", s))
        self.assertTrue(apwin_xg.league_ok("Premier League 2026/27", "Premier League"))
        self.assertTrue(apwin_xg.league_ok("La Liga 2026/27", "LaLiga"))
        self.assertTrue(apwin_xg.league_ok("Serie D 2026/27", "Serie D, Group H"))
        self.assertFalse(apwin_xg.league_ok("Regionalliga 2026/27", "Bundesliga"))

if __name__ == "__main__":
    unittest.main()

HTML = """<html><head><title>Arsenal Standings, Matches, Stats and Results</title></head>
<body><h2>2026/27 Season</h2><h3>Performance in Premier League 2026/27</h3>
<ul><li>Matches played: 14</li>
<li><strong>Expected goals (xG):</strong> 1.61</li>
<li><strong>Expected goals against (xGA):</strong> 1.22</li></ul></body></html>"""

class HtmlParser(unittest.TestCase):
    def test_parse_html_direct(self):
        r = apwin_xg.parse_team_page(HTML)
        self.assertEqual((r["apwin_xg"], r["apwin_xga"], r["matches_played"]), (1.61, 1.22, 14))
        self.assertEqual(r["season"], "2026/27")
        self.assertIn("Premier League", r["performance"])
        self.assertTrue(apwin_xg.freshness_ok(r, "2026-12-19")[0])

class LeagueGate(unittest.TestCase):
    def test_cup_exemption(self):
        self.assertTrue(apwin_xg.league_ok("Ligue 1 2026/27", "Coupe de France"))
        self.assertTrue(apwin_xg.league_ok("Girabola 2026/27", "CAF Champions League"))
    def test_renamed_aliases(self):
        self.assertTrue(apwin_xg.league_ok("Super Lig 2026/27", "Turkish Super League"))
        self.assertTrue(apwin_xg.league_ok("Liga 1 2026/27", "Super League"))
    def test_wrong_league_still_rejected(self):
        self.assertFalse(apwin_xg.league_ok("Regionalliga 2026/27", "Bundesliga"))
    def test_title_identity(self):
        self.assertTrue(apwin_xg.title_ok("Arsenal", "Arsenal Standings, Matches"))
        self.assertFalse(apwin_xg.title_ok("Al Faisaly", "Al Hilal Standings, Matches"))

class ShadowClock(unittest.TestCase):
    def test_coverage_report_promotion_bar(self):
        cov = {"senior": {"teams": 100, "covered": 45, "pct": 45.0},
               "fixtures_both_pct": 30.0}
        rep = apwin_xg.shadow_day_report("2026-12-19", cov, clock_start="2026-12-19")
        self.assertEqual(rep["clock_day"], 1)
        self.assertTrue(rep["senior_bar_met"])
        self.assertFalse(rep["promotion_ready"])
        self.assertTrue(rep["shadow"]); self.assertFalse(rep["affects_selections"])

class WrongTeamRefusal(unittest.TestCase):
    # 1 Jan 2027: shadow rows named the wrong club on both sides of
    # four fixtures. A shared prefix (Hapoel, Maccabi, Ironi) is not
    # identity proof, and a refused row must never print as usable.
    def test_title_ok_rejects_shared_prefix_wrong_club(self):
        self.assertFalse(apwin_xg.title_ok(
            "Hapoel Afula FC", "Hapoel Haifa Standings, Matches",
            slug="hapoel-haifa-fc"))
        self.assertFalse(apwin_xg.title_ok(
            "Maccabi Kabilio Jaffa", "Maccabi Haifa Standings, Matches",
            slug="maccabi-haifa-fc"))
        self.assertFalse(apwin_xg.title_ok(
            "Bnei Yehuda Tel Aviv FC", "Hapoel Tel Aviv Standings",
            slug="hapoel-tel-aviv-fc"))
        self.assertFalse(apwin_xg.title_ok(
            "Ironi Modiin", "Ironi Tiberias Standings",
            slug="ironi-tiberias"))
        self.assertFalse(apwin_xg.title_ok("Hapoel Afula FC", None,
                                           slug="hapoel-afula-fc"))
        # Honest short and suffix forms still pass.
        self.assertTrue(apwin_xg.title_ok(
            "Norwich", "Norwich City Standings", slug="norwich-city-fc"))
        self.assertTrue(apwin_xg.title_ok(
            "West Ham", "West Ham United Standings",
            slug="west-ham-united-fc"))

    def test_league_ok_generic_league_word_is_not_identity(self):
        self.assertFalse(apwin_xg.league_ok(
            "Israeli Premier League 2026/27", "National League",
            category="Israel"))
        self.assertTrue(apwin_xg.league_ok(
            "Liga Leumit 2026/27", "National League", category="Israel"))
        self.assertFalse(apwin_xg.league_ok(None, "National League",
                                            category="Israel"))

    def test_run_shadow_never_falls_through_to_wrong_club(self):
        # Afula shape: correct page present, wrong club also present.
        # The wrong club must not be accepted for either side.
        fx = [{"eventId": "sr:match:9", "home": "Hapoel Ra`anana FC",
               "away": "Hapoel Afula FC", "league": "National League",
               "category_name": "Israel"}]
        def page(title, league):
            return ("# %s Standings, Matches, Stats and Results\n\n"
                    "2026/27 Season\n\n### Performance in %s 2026/27\n\n"
                    "- **Matches played:** 14\n"
                    "- **Expected goals (xG):** 1.62\n"
                    "- **Expected goals against (xGA):** 1.10\n"
                    % (title, league))
        pages = {
            "hapoel-raanana-afc": page("Hapoel Ra'anana", "Liga Leumit"),
            "hapoel-afula-fc": page("Hapoel Afula", "Liga Leumit"),
            "hapoel-haifa-fc": page("Hapoel Haifa",
                                    "Israeli Premier League"),
        }
        with tempfile.TemporaryDirectory() as td:
            out = apwin_xg.run_shadow(
                fx, td, "2027-01-01", slug_index=set(pages),
                fetch=lambda slug: pages.get(slug), budget_s=60,
                aliases={})
            row = out["fixtures"]["sr:match:9"]
            self.assertEqual(row["home"]["slug"], "hapoel-raanana-afc")
            self.assertEqual(row["away"]["slug"], "hapoel-afula-fc")
            self.assertEqual(row["away"]["page_title"],
                             "Hapoel Afula Standings, Matches, Stats "
                             "and Results")
            self.assertEqual(row["away"]["identity"], "verified")

    def _shadow_row(self, home_slug, away_slug, home_title, away_title):
        side = lambda slug, title: {
            "apwin_xg": 1.62, "apwin_xga": 1.10, "matches_played": 14,
            "season": "2026/27", "performance": "Liga Leumit 2026/27",
            "slug": slug, "url": "https://www.apwin.com/team/%s/" % slug,
            "as_of": "2027-01-01", "source": "APWin",
            "method": apwin_xg.METHOD, "page_title": title,
            "identity": "verified"}
        return {"home_team": "Hapoel Ra`anana FC",
                "away_team": "Hapoel Afula FC", "league": "National League",
                "category_name": "Israel",
                "home": side(home_slug, home_title),
                "away": side(away_slug, away_title),
                "shadow_lambda_home": 1.3, "shadow_lambda_away": 1.3}

    def test_stamp_refuses_wrong_team_slug_by_name_and_clears(self):
        verdicts = [{"eventId": "sr:match:9",
                     "home": "Hapoel Ra`anana FC",
                     "away": "Hapoel Afula FC",
                     "apwin_xg": {"home": 1.62, "away": 1.62},
                     "shadow_lambda_home": 1.3,
                     "shadow_lambda_away": 1.3}]
        shadow = {"fixtures": {"sr:match:9": self._shadow_row(
            "hapoel-haifa-fc", "hapoel-haifa-fc",
            "Hapoel Haifa Standings", "Hapoel Haifa Standings")}}
        rec = apwin_xg.stamp_shadow_on_verdicts(verdicts, shadow)
        self.assertNotIn("apwin_xg", verdicts[0])
        self.assertNotIn("shadow_lambda_home", verdicts[0])
        self.assertEqual(rec["verdict_both_teams"], 0)
        refused = rec["refused"]
        self.assertTrue(any(r["reason"] == "identity_wrong_team"
                            and r["team"] == "Hapoel Afula FC"
                            for r in refused), refused)

    def test_stamp_refuses_same_slug_both_sides(self):
        verdicts = [{"eventId": "sr:match:9",
                     "home": "Hapoel Ra`anana FC",
                     "away": "Hapoel Afula FC"}]
        shadow = {"fixtures": {"sr:match:9": self._shadow_row(
            "hapoel-afula-fc", "hapoel-afula-fc",
            "Hapoel Afula Standings", "Hapoel Afula Standings")}}
        rec = apwin_xg.stamp_shadow_on_verdicts(verdicts, shadow)
        self.assertNotIn("apwin_xg", verdicts[0])
        self.assertTrue(any(r["reason"] == "identity_same_slug_both_sides"
                            for r in rec["refused"]), rec)

    def test_stamp_refuses_shadow_row_without_page_title(self):
        verdicts = [{"eventId": "sr:match:9",
                     "home": "Hapoel Ra`anana FC",
                     "away": "Hapoel Afula FC"}]
        row = self._shadow_row("hapoel-raanana-afc", "hapoel-afula-fc",
                               None, None)
        rec = apwin_xg.stamp_shadow_on_verdicts(
            verdicts, {"fixtures": {"sr:match:9": row}})
        self.assertNotIn("apwin_xg", verdicts[0])
        self.assertTrue(any(
            r["reason"] == "identity_provenance_incomplete"
            for r in rec["refused"]), rec)

    def test_stamp_accepts_verified_row_and_keeps_provenance(self):
        verdicts = [{"eventId": "sr:match:9",
                     "home": "Hapoel Ra`anana FC",
                     "away": "Hapoel Afula FC",
                     "league": "National League"}]
        row = self._shadow_row(
            "hapoel-raanana-afc", "hapoel-afula-fc",
            "Hapoel Ra'anana Standings", "Hapoel Afula Standings")
        rec = apwin_xg.stamp_shadow_on_verdicts(
            verdicts, {"fixtures": {"sr:match:9": row}})
        self.assertEqual(rec["verdict_both_teams"], 1)
        self.assertEqual(rec["refused"], [])
        prov = verdicts[0]["apwin_xg"]["provenance"]
        self.assertEqual(prov["away"]["page_title"],
                         "Hapoel Afula Standings")
        self.assertEqual(prov["away"]["identity"], "verified")
        self.assertFalse(verdicts[0]["apwin_xg"]["affects_selections"])

    def test_shared_prefix_alone_is_never_proof(self):
        # Fresh and security review 1 Jan 2027: subset rule alone
        # accepted slug hapoel title Hapoel for two different clubs.
        for team, slug, title in (
                ("Hapoel Afula FC", "hapoel", "Hapoel Standings"),
                ("Leeds United", "united-fc", "United Standings"),
                ("Real Madrid", "real", "Real Standings"),
                ("Maccabi Tel Aviv", "maccabi", "Maccabi Standings")):
            self.assertFalse(
                apwin_xg.identity_proof(team, slug, title)[0],
                (team, slug, title))

    def test_wrong_alias_never_verified_on_shared_prefix(self):
        aliases = {"hapoel haifa": "hapoel-afula",
                   "real madrid": "atletico-madrid"}
        self.assertFalse(apwin_xg.identity_proof(
            "Hapoel Haifa", "hapoel-afula", "Hapoel Afula Standings",
            aliases=aliases)[0])
        self.assertFalse(apwin_xg.identity_proof(
            "Real Madrid", "atletico-madrid",
            "Atletico Madrid Standings", aliases=aliases)[0])

    def test_stamp_refuses_stale_shadow_season_by_name(self):
        verdicts = [{"eventId": "sr:match:9",
                     "home": "Hapoel Ra`anana FC",
                     "away": "Hapoel Afula FC"}]
        row = self._shadow_row(
            "hapoel-raanana-afc", "hapoel-afula-fc",
            "Hapoel Ra'anana Standings", "Hapoel Afula Standings")
        for side in ("home", "away"):
            row[side]["season"] = "2024/25"
            row[side]["identity"] = "forged_verified"
        rec = apwin_xg.stamp_shadow_on_verdicts(
            verdicts, {"run_date": "2027-01-01",
                       "fixtures": {"sr:match:9": row}})
        self.assertNotIn("apwin_xg", verdicts[0])
        self.assertTrue(any("stale" in r["reason"]
                            for r in rec["refused"]), rec)

    def test_shared_city_word_alone_is_never_proof(self):
        for team, slug, title in (
                ("Real Madrid", "madrid", "Madrid Standings"),
                ("Atletico Madrid", "madrid", "Madrid Standings"),
                ("Manchester City", "manchester",
                 "Manchester Standings"),
                ("Manchester United", "manchester",
                 "Manchester Standings")):
            self.assertFalse(
                apwin_xg.identity_proof(team, slug, title,
                                        aliases={})[0], team)
        # Honest short forms with trailing place word still pass.
        self.assertTrue(apwin_xg.identity_proof(
            "FC Twente Enschede", "fc-twente", "Twente Standings",
            aliases={})[0])
        self.assertTrue(apwin_xg.identity_proof(
            "Norwich", "norwich-city-fc", "Norwich City Standings",
            aliases={})[0])

    def test_wrong_alias_shared_city_never_verified(self):
        aliases = {"manchester city": "manchester-united",
                   "sheffield wednesday": "sheffield-united"}
        self.assertFalse(apwin_xg.identity_proof(
            "Manchester City", "manchester-united",
            "Manchester United Standings", aliases=aliases)[0])
        self.assertFalse(apwin_xg.identity_proof(
            "Sheffield Wednesday", "sheffield-united",
            "Sheffield United Standings", aliases=aliases)[0])

    def test_stamp_freshness_uses_today_not_shadow_run_date(self):
        verdicts = [{"eventId": "sr:match:9",
                     "home": "Hapoel Ra`anana FC",
                     "away": "Hapoel Afula FC",
                     "league": "National League"}]
        row = self._shadow_row(
            "hapoel-raanana-afc", "hapoel-afula-fc",
            "Hapoel Ra'anana Standings", "Hapoel Afula Standings")
        for side in ("home", "away"):
            row[side]["season"] = "2024/25"
        rec = apwin_xg.stamp_shadow_on_verdicts(
            verdicts, {"run_date": "2025-01-01",
                       "fixtures": {"sr:match:9": row}})
        self.assertNotIn("apwin_xg", verdicts[0])
        self.assertTrue(any("stale" in r["reason"]
                            for r in rec["refused"]), rec)

    def test_malformed_season_refuses_never_crashes(self):
        for season in ("abc/def", 2026, "2026/xx"):
            ok, why = apwin_xg.freshness_ok(
                {"season": season, "matches_played": 5}, "2027-01-01")
            self.assertFalse(ok, season)
            self.assertIn("malformed", why)

    def test_league_suffix_rule_never_crosses_category(self):
        self.assertFalse(apwin_xg.league_ok(
            "Israeli Premier League 2026/27", "Premier League",
            category="England"))
        self.assertFalse(apwin_xg.league_ok(
            "Premier League 2026/27", "Israeli Premier League",
            category="Israel"))
        self.assertFalse(apwin_xg.league_ok(
            "National League 2026/27", "Israeli National League",
            category="Israel"))

    def test_trailing_distinguishing_words_never_missing(self):
        for team, slug, title in (
                ("Paris Saint Germain", "paris-fc", "Paris FC Standings"),
                ("Sheffield Wednesday", "sheffield-fc",
                 "Sheffield FC Standings"),
                ("Nottingham Forest", "nottingham",
                 "Nottingham Standings"),
                ("Aston Villa", "aston", "Aston Standings"),
                ("Crystal Palace", "crystal", "Crystal Standings")):
            self.assertFalse(apwin_xg.identity_proof(
                team, slug, title, aliases={})[0], team)
            self.assertFalse(apwin_xg.identity_proof(
                team, slug, title,
                aliases={apwin_xg.norm(team): slug})[0], team)
        self.assertTrue(apwin_xg.identity_proof(
            "Casa Pia Lisbon", "casa-pia-ac", "Casa Pia Standings",
            aliases={})[0])

    def test_stamp_league_never_from_shadow_row(self):
        row = self._shadow_row(
            "hapoel-raanana-afc", "hapoel-afula-fc",
            "Hapoel Ra'anana Standings", "Hapoel Afula Standings")
        for verdicts in (
                [{"eventId": "sr:match:9",
                  "home": "Hapoel Ra`anana FC",
                  "away": "Hapoel Afula FC"}],
                [{"eventId": "sr:match:9",
                  "home": "Hapoel Ra`anana FC",
                  "away": "Hapoel Afula FC",
                  "league": "Premier League"}]):
            rec = apwin_xg.stamp_shadow_on_verdicts(
                verdicts, {"fixtures": {"sr:match:9": row}})
            self.assertNotIn("apwin_xg", verdicts[0])
            self.assertTrue(rec["refused"], rec)

    def test_season_suffix_must_be_next_year(self):
        ok, why = apwin_xg.freshness_ok(
            {"season": "2026/99", "matches_played": 5}, "2027-01-01")
        self.assertFalse(ok)
        self.assertIn("malformed", why)

    def test_league_alias_group_respects_category_country(self):
        self.assertFalse(apwin_xg.league_ok(
            "English Premier League 2026/27", "Premier League",
            category="Israel"))
        self.assertTrue(apwin_xg.league_ok(
            "English Premier League 2026/27", "Premier League",
            category="England"))

    def test_league_division_and_category_held(self):
        self.assertFalse(apwin_xg.league_ok(
            "Serie B 2026/27", "Serie A", category="Italy"))
        self.assertFalse(apwin_xg.league_ok(
            "Ligue 2 2026/27", "Ligue 1", category="France"))
        self.assertFalse(apwin_xg.league_ok(
            "La Liga 2 2026/27", "La Liga", category="Spain"))
        self.assertFalse(apwin_xg.league_ok(
            "Premier League 2026/27", "Premier League",
            category="Israel"))
        self.assertTrue(apwin_xg.league_ok(
            "Serie A 2026/27", "Serie A", category="Italy"))
        self.assertTrue(apwin_xg.league_ok(
            "Premier League 2026/27", "Premier League",
            category="England"))

    def test_two_shared_words_never_prove_other_club(self):
        for team, slug, title in (
                ("Los Angeles Galaxy", "los-angeles-fc",
                 "Los Angeles FC Standings"),
                ("New York Red Bulls", "new-york",
                 "New York Standings"),
                ("San Jose Earthquakes", "san-jose",
                 "San Jose Standings")):
            self.assertFalse(apwin_xg.identity_proof(
                team, slug, title, aliases={})[0], team)
        self.assertTrue(apwin_xg.identity_proof(
            "Leyton Orient London", "leyton-orient-fc",
            "Leyton Orient Standings", aliases={})[0])

    def test_league_alias_groups_bind_category(self):
        self.assertFalse(apwin_xg.league_ok(
            "Liga Leumit 2026/27", "National League",
            category="England"))
        self.assertTrue(apwin_xg.league_ok(
            "Liga Leumit 2026/27", "National League",
            category="Israel"))
        self.assertFalse(apwin_xg.league_ok(
            "Super Lig 2026/27", "Turkish Super League",
            category="Israel"))
        self.assertFalse(apwin_xg.league_ok(
            "La Liga 2026/27", "Primera Division",
            category="Argentina"))

    def test_stamp_duplicate_conflicting_names_refuse(self):
        verdicts = [
            {"eventId": "sr:match:9", "home": "Alpha", "away": "Beta",
             "league": "National League"},
            {"eventId": "sr:match:9", "home": "Hapoel Ra`anana FC",
             "away": "Hapoel Afula FC", "league": "National League"}]
        row = self._shadow_row(
            "hapoel-raanana-afc", "hapoel-afula-fc",
            "Hapoel Ra'anana Standings", "Hapoel Afula Standings")
        rec = apwin_xg.stamp_shadow_on_verdicts(
            verdicts, {"fixtures": {"sr:match:9": row}})
        self.assertNotIn("apwin_xg", verdicts[0])
        self.assertNotIn("apwin_xg", verdicts[1])
        self.assertTrue(rec["refused"], rec)

    def test_alias_short_trailing_word_never_dropped(self):
        self.assertFalse(apwin_xg.identity_proof(
            "Casa Pia", "casa", "Casa Standings",
            aliases={"casa pia": "casa"})[0])
        self.assertFalse(apwin_xg.identity_proof(
            "Rio Ave", "rio", "Rio Standings",
            aliases={"rio ave": "rio"})[0])
        self.assertFalse(apwin_xg.identity_proof(
            "Union SG", "union", "Union Standings",
            aliases={"union sg": "union"})[0])

    def test_malformed_matches_played_never_fresh(self):
        for mp in (True, "5", -3, 0, None, 1000000000):
            ok, _why = apwin_xg.freshness_ok(
                {"season": "2026/27", "matches_played": mp},
                "2027-01-01")
            self.assertFalse(ok, mp)

    def test_alias_verified_slug_still_accepted(self):
        # Verified alias map entry is identity proof for spelling
        # variants the subset rule alone would refuse.
        self.assertTrue(apwin_xg.identity_proof(
            "Imortal DC", "imortal-dc-albufeira",
            "Imortal Albufeira Standings")[0])

class CliEntrypoint(unittest.TestCase):
    def test_cli_writes_shadow_clock(self):
        with tempfile.TemporaryDirectory() as td:
            json.dump([{"eventId": "sr:match:1", "home": "No Such Team",
                        "away": "Other Missing Team", "league": "Test League"}],
                      open(os.path.join(td, "fixtures.json"), "w"))
            json.dump([], open(os.path.join(td, "apwin_slug_index.json"), "w"))
            script = os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "apwin_xg.py")
            p = subprocess.run([sys.executable, script, "--run-dir", td,
                                "--date", "2026-12-19"],
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stderr)
            out = json.load(open(os.path.join(td, "apwin_xg_shadow.json")))
            self.assertEqual(out["shadow_clock"]["clock_day"], 1)
            self.assertFalse(out["affects_selections"])
