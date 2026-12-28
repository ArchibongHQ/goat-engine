#!/usr/bin/env python3
"""Tests for the league name to division code mapping (lane 4464).

The mapping exists so the fitted per-division rho arm can find its
division code from a board fixture. The dangerous failure is a wrong
code, because it silently changes rho. These tests pin the refusals:
league name alone never maps, a same-named league in another country
never maps, and women, youth and reserve shapes never map to the
senior division.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import football_data_refresh as rfr
import league_division_map as ldm


class TestCoverage(unittest.TestCase):
    def test_all_38_rho_codes_reachable(self):
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "data", "f6_tables.json")
        with open(path) as f:
            rho_codes = set(json.load(f)["rho_per_division"])
        self.assertEqual(len(rho_codes), 38)
        self.assertEqual(ldm.division_codes(), rho_codes)

    def test_agrees_with_existing_country_league_table(self):
        for key, code in rfr.COUNTRY_LEAGUE_TO_DIV.items():
            result = ldm.division_for(key[0], key[1])
            self.assertEqual(result["division"], code, key)


class TestMapping(unittest.TestCase):
    def test_england_premier_league_maps_e0(self):
        result = ldm.division_for("England", "Premier League")
        self.assertEqual(result["division"], "E0")
        self.assertTrue(result["provenance"])

    def test_france_ligue_1_maps_f1_and_ligue_2_maps_f2(self):
        self.assertEqual(ldm.division_for("France", "Ligue 1")["division"], "F1")
        self.assertEqual(ldm.division_for("France", "Ligue 2")["division"], "F2")

    def test_out_of_season_divisions_map(self):
        cases = [
            ("Argentina", "Primera Division", "ARG"),
            ("Austria", "Bundesliga", "AUT"),
            ("Brazil", "Brasileirao Serie A", "BRA"),
            ("China", "Super League", "CHN"),
            ("Denmark", "Superliga", "DEN"),
            ("Finland", "Veikkausliiga", "FIN"),
            ("Ireland", "Premier Division", "IRL"),
            ("Japan", "J1 League", "JAP"),
            ("Mexico", "Liga MX", "MEX"),
            ("Norway", "Eliteserien", "NOR"),
            ("Poland", "Ekstraklasa", "POL"),
            ("Romania", "Liga I", "ROM"),
            ("Russia", "Premier League", "RUS"),
            ("Switzerland", "Super League", "SUI"),
            ("Sweden", "Allsvenskan", "SWE"),
            ("USA", "MLS", "USA"),
        ]
        for country, league, code in cases:
            self.assertEqual(
                ldm.division_for(country, league)["division"], code,
                (country, league))

    def test_accents_and_case_normalise(self):
        self.assertEqual(
            ldm.division_for("TURKIYE", "Süper Lig")["division"], "T1")
        self.assertEqual(
            ldm.division_for("Brazil", "Brasileirão")["division"], "BRA")


class TestRefusals(unittest.TestCase):
    def test_league_name_alone_is_ambiguous_and_refused(self):
        for league in ("Premier League", "Ligue 1", "Super League",
                       "Division 1", "First Division", "Bundesliga"):
            result = ldm.division_for(None, league)
            self.assertIsNone(result["division"], league)
            self.assertEqual(result["reason"],
                             "ambiguous_league_name_without_country", league)

    def test_same_named_league_other_country_never_maps(self):
        # 28 December 2026 board: Premier League was Nigeria, Egypt,
        # Jamaica, Uganda, Ethiopia and Rwanda, never England.
        for country in ("Nigeria", "Egypt", "Jamaica", "Uganda",
                        "Ethiopia", "Rwanda"):
            result = ldm.division_for(country, "Premier League")
            self.assertIsNone(result["division"], country)
        self.assertIsNone(ldm.division_for("Mali", "Ligue 1")["division"])
        self.assertIsNone(
            ldm.division_for("Saudi Arabia", "Division 1")["division"])
        self.assertIsNone(
            ldm.division_for("Indonesia", "Super League")["division"])

    def test_missing_inputs_refused_by_name(self):
        self.assertEqual(ldm.division_for("England", None)["reason"],
                         "league_missing")
        self.assertEqual(ldm.division_for("", "Premier League")["reason"],
                         "ambiguous_league_name_without_country")

    def test_women_youth_reserve_never_map_to_senior(self):
        for league in ("Premier League, Women", "U21 Premier League",
                       "Premier League 2", "Ligue 1, Women"):
            result = ldm.division_for("England", league)
            self.assertIsNone(result["division"], league)
            self.assertEqual(
                result["reason"],
                "women_youth_or_reserve_not_senior_division", league)


class TestCensus(unittest.TestCase):
    def test_census_counts_sum_to_input(self):
        rows = [
            {"category_name": "England", "league": "Premier League"},
            {"category_name": "Nigeria", "league": "Premier League"},
            {"league": "Ligue 2"},
            {"category_name": "France", "league": "Ligue 2"},
        ]
        census = ldm.census(rows)
        self.assertEqual(census["total"], 4)
        self.assertEqual(census["mapped"], 2)
        self.assertEqual(census["mapped"] + sum(census["refused"].values()), 4)
        self.assertEqual(census["by_division"], {"E0": 1, "F2": 1})


if __name__ == "__main__":
    unittest.main()
