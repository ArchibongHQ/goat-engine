"""D-73 xG coverage: alias resolution, slug alias verify, quarantine."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fotmob_xg_refresh as fr
import xg_fetcher as xf


class TestResolveTeamKey(unittest.TestCase):
    MAP = {
        "psis semarang": {"aliases": ["psis"]},
        "elche": {},
        "inter": {},
        "inter miami": {},
        "real madrid": {},
        "real sociedad": {},
    }

    def test_exact_and_alias(self):
        self.assertEqual(xf.resolve_team_key("PSIS Semarang", self.MAP),
                         "psis semarang")
        self.assertEqual(xf.resolve_team_key("PSIS", self.MAP),
                         "psis semarang")

    def test_unique_containment(self):
        self.assertEqual(xf.resolve_team_key("Elche CF", self.MAP), "elche")

    def test_ambiguous_is_quarantine_none(self):
        # 'Real' alone could be Madrid or Sociedad: never guess.
        self.assertIsNone(xf.resolve_team_key("Real", self.MAP))

    def test_unknown_none(self):
        self.assertIsNone(xf.resolve_team_key("Persiku Kudus", self.MAP))


class TestSlugAlias(unittest.TestCase):
    def test_psis_short_slug_confirms(self):
        # Verified live 11 Dec 2026: fotmob.com/teams/165202/overview/psis
        self.assertTrue(fr._slug_matches_team("psis", "PSIS Semarang"))

    def test_exact_still_confirms(self):
        self.assertTrue(fr._slug_matches_team("real-madrid", "Real Madrid"))

    def test_generic_slug_never_confirms(self):
        self.assertFalse(fr._slug_matches_team("inter", "Inter Miami"))
        self.assertFalse(fr._slug_matches_team("real", "Real Madrid"))

    def test_longer_slug_never_confirms(self):
        self.assertFalse(
            fr._slug_matches_team("psis-semarang-reserves", "PSIS Semarang"))


class TestQuarantine(unittest.TestCase):
    def test_persiku_wrong_team_row(self):
        row = {"team": "Persiku Kudus",
               "home": "Fiukungdomsklubben Odense", "away": "Aalborg BK"}
        self.assertIn("wrong-team", xf.row_team_quarantine(row))

    def test_correct_row_passes(self):
        row = {"team": "PSIS Semarang", "home": "PSIS Semarang",
               "away": "Persiku Kudus"}
        self.assertIsNone(xf.row_team_quarantine(row))

    def test_fixture_mode_row_untouched(self):
        self.assertIsNone(xf.row_team_quarantine(
            {"team": None, "home": "A", "away": "B"}))


class TestDiscoveryBudget(unittest.TestCase):
    def test_budget_grown(self):
        self.assertGreaterEqual(fr.DISCOVERY_BUDGET, 80)
        self.assertGreaterEqual(fr.DEFAULT_MAX_TEAMS, 20)


if __name__ == "__main__":
    unittest.main()


class TestNoWrongMerges(unittest.TestCase):
    """11 Dec dry-run regressions: containment merged wrong clubs."""
    MAP = {"psv eindhoven": {}, "cs universitatea craiova": {},
           "hamburger sv": {}, "arsenal": {}}

    def test_fc_eindhoven_is_not_psv(self):
        self.assertIsNone(xf.resolve_team_key("FC Eindhoven", self.MAP))

    def test_reserve_and_women_blocked(self):
        self.assertIsNone(xf.resolve_team_key(
            "CS Universitatea Craiova II", self.MAP))
        self.assertIsNone(xf.resolve_team_key("Hamburger SV II", self.MAP))
        self.assertIsNone(xf.resolve_team_key("Arsenal WFC", self.MAP))
