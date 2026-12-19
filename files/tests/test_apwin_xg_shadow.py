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
