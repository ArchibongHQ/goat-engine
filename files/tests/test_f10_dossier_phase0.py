#!/usr/bin/env python3
"""F10 Phase 0 tests — dossier data-integrity gates (dossier plan §1A).

Covers dossier_phase0.py: the marker classifier, the table-driven
level with its fail-closed default, the Roman-numeral overrides,
the women's-separate rule, the team-name mapping round-trip, and
the Man Utd resolution. The live-DB verification numbers live in
the F10 landing record (verify_phase0, read-only); these tests use
synthetic tables only, never the live DB.

Run from files/tests: python3 -m unittest test_f10_dossier_phase0 -v
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import dossier_phase0 as p0  # noqa: E402

TABLE = {
    "Premier League": {"level": "senior", "source": "marker"},
    "UEFA Youth League": {"level": "youth", "source": "marker"},
    "UEFA Champions League": {"level": "senior", "source": "marker"},
    "Primera Division, Women": {"level": "women", "source": "marker"},
    "NB III": {"level": "senior", "source": "override"},
    "II Liga": {"level": "senior", "source": "override"},
    "II Lyga": {"level": "senior", "source": "override"},
    "U21 Premier League 2": {"level": "u21", "source": "marker"},
}

MAPPING = {
    "manchester united": ["man utd", "man united"],
    "liverpool": ["liverpool fc"],
}


class TestMarkerLevel(unittest.TestCase):
    def test_senior_leagues(self):
        for lg in ("Premier League", "La Liga", "Serie A",
                   "UEFA Champions League", "Bundesliga"):
            self.assertEqual(p0.marker_level(lg), "senior", lg)

    def test_youth_and_reserve_markers(self):
        self.assertEqual(p0.marker_level("UEFA Youth League"), "youth")
        self.assertEqual(p0.marker_level("U19 Division de Honor Juvenil"),
                         "youth")
        self.assertEqual(p0.marker_level("U21 Premier League 2"), "u21")
        self.assertEqual(p0.marker_level("U23 Pro League"), "u23")
        self.assertEqual(p0.marker_level("Primera LPF, Reserves"), "reserve")
        self.assertEqual(p0.marker_level("U20 Paulista"), "youth")

    def test_women_is_its_own_level(self):
        self.assertEqual(p0.marker_level("Primera Division, Women"), "women")
        self.assertEqual(p0.marker_level("Super League, Women"), "women")

    def test_empty_label_has_no_evidence(self):
        self.assertIsNone(p0.marker_level(""))
        self.assertIsNone(p0.marker_level(None))


class TestTableLevelFailClosed(unittest.TestCase):
    def test_table_wins(self):
        self.assertEqual(p0.table_level("UEFA Youth League", TABLE), "youth")
        self.assertEqual(p0.table_level("Premier League", TABLE), "senior")

    def test_absent_league_is_unclassified(self):
        # Fail-closed: a league NOT in the table is excluded from
        # first-team history until a human classifies it — never
        # silently included on marker evidence alone.
        self.assertEqual(p0.table_level("Some New League", TABLE),
                         "unclassified")
        self.assertEqual(p0.table_level("", TABLE), "unclassified")

    def test_first_team_predicate(self):
        self.assertTrue(p0.is_first_team_level("senior"))
        self.assertTrue(p0.is_first_team_level("women", "women"))
        self.assertFalse(p0.is_first_team_level("women"))
        self.assertFalse(p0.is_first_team_level("senior", "women"))
        for lvl in ("u21", "u23", "youth", "reserve", "srl",
                    "unclassified"):
            self.assertFalse(p0.is_first_team_level(lvl), lvl)
            self.assertFalse(p0.is_first_team_level(lvl, "women"), lvl)


class TestRomanNumeralOverrides(unittest.TestCase):
    def test_nb_iii_and_ii_liga_are_senior(self):
        # F4's "ii " substring marker misflags these senior leagues
        # (NB III 713, II Liga 302, II Lyga 159 fixtures, 8 Dec 2026).
        # The table overrides beat the markers.
        for lg in ("NB III", "II Liga", "II Lyga"):
            self.assertEqual(p0.classify_competition_level(lg, TABLE),
                             "senior", lg)
            self.assertEqual(p0.table_level(lg, TABLE), "senior", lg)

    def test_overrides_beat_markers_without_a_table(self):
        self.assertEqual(p0.classify_competition_level("NB III", {}),
                         "senior")


class TestTeamNames(unittest.TestCase):
    def test_man_utd_resolves(self):
        # The 3 Dec false zero, resolved: SportyBet "Man Utd" and
        # external "Man United" share one canonical key.
        self.assertEqual(p0.canonical_team_name("Man Utd", MAPPING),
                         "manchester united")
        self.assertEqual(p0.canonical_team_name("Man United", MAPPING),
                         "manchester united")
        self.assertEqual(p0.canonical_team_name("Manchester United", MAPPING),
                         "manchester united")

    def test_round_trip(self):
        # canonical -> all aliases -> canonical returns the same name.
        for canonical, aliases in MAPPING.items():
            for alias in aliases:
                self.assertEqual(
                    p0.canonical_team_name(alias, MAPPING), canonical)

    def test_resolve_never_guesses(self):
        known = {"manchester united", "liverpool"}
        self.assertEqual(
            p0.resolve_team_name("Man Utd", known, MAPPING),
            "manchester united")
        self.assertIsNone(
            p0.resolve_team_name("Manchester City", known, MAPPING))
        self.assertIsNone(p0.resolve_team_name("", known, MAPPING))

    def test_empty_name(self):
        self.assertEqual(p0.canonical_team_name("", MAPPING), "")
        self.assertEqual(p0.canonical_team_name(None, MAPPING), "")


class TestCommittedDataLoads(unittest.TestCase):
    def test_competition_table_loads_and_covers_known_leagues(self):
        table = p0.load_competition_table()
        self.assertGreater(len(table), 1000)
        self.assertEqual(table["UEFA Youth League"]["level"], "youth")
        self.assertEqual(table["UEFA Champions League"]["level"], "senior")
        self.assertEqual(table["NB III"]["level"], "senior")
        self.assertEqual(table["II Liga"]["level"], "senior")
        self.assertEqual(table["Primera Division, Women"]["level"], "women")
        levels = {row["level"] for row in table.values()}
        self.assertTrue(levels <= set(p0.LEVELS))

    def test_team_mapping_loads(self):
        mapping = p0.load_team_mapping()
        self.assertIn("manchester united", mapping)
        self.assertIn("man utd", mapping["manchester united"])
        self.assertIn("man united", mapping["manchester united"])


if __name__ == "__main__":
    unittest.main()
