"""Tests for lineup_feed.py — F13 lineup / team-news feed.

Covers: the nominal -> net (D20-shrunk) shift mapping, the
pick-side shift, the single-shrink lambda wrapper, the FotMob
parsers (table form from the repo's 29 Nov fixture + prose form
from the live 8 Dec 2026 scrape), the TheSportsDB truncation flag,
the livescore-packet reader, and the API-Football not-configured
path (no key is ever used in tests — no live call).

Run: python3 -m unittest tests.test_lineup_feed_f13 -v
(or: python3 tests/run_tests.py)
"""
import os
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name):
    import importlib.util
    path = os.path.join(FILES, name)
    spec = importlib.util.spec_from_file_location(name[:-3], path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


FEED = _load("lineup_feed.py")

# Table form, modelled on tests/fixtures/xg_fetcher/fotmob_boca_nov29.md
# ("#### Team (4-3-3)" + "| num | Name | rating |" rows).
FOTMOB_TABLE = """### Lineups

#### Boca Juniors (4-3-3)

|     |     |     |
| --- | --- | --- |
| 1 | Álvaro Montero | 8.5 |
| 17 | Leandro Lozano | 8.0 |
| 2 | Lautaro Di Lollo | 7.9 |
| 42 | Facundo Herrera | 8.5 |
| 3 | Lautaro Blanco | 7.0 |
| 25 | Santiago Ascacíbar | 8.0 |
| 5 | Leandro Paredes (C) | 7.9 |
| 8 | Tomás Belmonte | 7.2 |
| 10 | Tomás Aranda | 6.9 |
| 16 | Miguel Merentiel | 6.9 |
| 22 | Sebastián Villa | 7.7 |

Substitutes

|     |     |     |
| --- | --- | --- |
| 13 | Enner Valencia | 7.4 |
| 7 | Carlos Palacios | 6.8 |

Coach: Rodolfo Arruabarrena

#### Gimnasia LP (5-3-2)

|     |     |     |
| --- | --- | --- |
| 1 | Nelson Insfrán | 7.1 |
| 4 | Juan Pintado | 6.8 |
| 2 | Renzo Giampaoli | 6.5 |
| 6 | Enzo Martínez | 6.9 |
| 3 | Mathías Fracchia | 6.4 |
| 15 | Pedro Silva Torrejón | 6.6 |
| 5 | Nicolás Garayalde | 7.0 |
| 8 | Augusto Max | 6.7 |
| 10 | Franco Torres | 6.9 |
| 9 | Rodrigo Castillo | 7.2 |
| 11 | Manuel Panaro | 6.8 |

Substitutes

|     |     |     |
| --- | --- | --- |
| 12 | Luis Ingolotti | 6.5 |
"""

# Prose form, modelled on the live 8 Dec 2026 firecrawl-local scrape
# of the same FotMob match page (line: "Team (4-3-3): [a](...) - ...").
FOTMOB_PROSE = (
    "Boca Juniors (4-3-3): [Álvaro Montero](https://x/1) - "
    "[Leandro Lozano](https://x/2), [Lautaro Di Lollo](https://x/3), "
    "[Facundo Herrera](https://x/4), [Lautaro Blanco](https://x/5) - "
    "[Santiago Ascacíbar](https://x/6), [Leandro Paredes](https://x/7), "
    "[Tomás Belmonte](https://x/8) - [Tomás Aranda](https://x/9), "
    "[Miguel Merentiel](https://x/10), [Sebastián Villa](https://x/11).\n"
    "Gimnasia LP (5-3-2): [Nelson Insfrán](https://x/12) - "
    "[Juan Pintado](https://x/13), [Renzo Giampaoli](https://x/14), "
    "[Enzo Martínez](https://x/15), [Mathías Fracchia](https://x/16), "
    "[Pedro Silva Torrejón](https://x/17) - [Nicolás Garayalde](https://x/18), "
    "[Augusto Max](https://x/19), [Franco Torres](https://x/20) - "
    "[Rodrigo Castillo](https://x/21), [Manuel Panaro](https://x/22).\n"
)


def _thesportsdb_payload(n_home_starters=5, n_away_starters=5):
    rows = []
    for i in range(n_home_starters):
        rows.append({"strPlayer": "Home Player %d" % (i + 1),
                     "strHome": "Yes", "strSubstitute": "No",
                     "strTeam": "Home FC"})
    for i in range(n_away_starters):
        rows.append({"strPlayer": "Away Player %d" % (i + 1),
                     "strHome": "No", "strSubstitute": "No",
                     "strTeam": "Away FC"})
    return {"lineup": rows}


class ShiftMappingCase(unittest.TestCase):
    def test_nominal_mapping(self):
        self.assertEqual(FEED.nominal_lineup_shift(0), 0.0)
        self.assertEqual(FEED.nominal_lineup_shift(1), 0.15)
        self.assertEqual(FEED.nominal_lineup_shift(2), 0.25)
        self.assertEqual(FEED.nominal_lineup_shift(3), 0.35)
        self.assertEqual(FEED.nominal_lineup_shift(0, True), 0.35)
        with self.assertRaises(ValueError):
            FEED.nominal_lineup_shift(-1)

    def test_net_shift_is_ten_percent_of_nominal(self):
        # The D20 tension, stated as numbers: 0.15 -> 0.015,
        # 0.35 -> 0.035. The net is what enters the re-price.
        for missing, nominal, net in [(1, 0.15, 0.015),
                                      (2, 0.25, 0.025),
                                      (3, 0.35, 0.035)]:
            rec = FEED.net_lineup_shift(missing)
            self.assertEqual(rec["nominal"], nominal)
            self.assertAlmostEqual(rec["net"], net)
            self.assertEqual(rec["keep_fraction"], 0.10)
            self.assertIn("D20", rec["rule"])

    def test_shift_against_pick(self):
        self.assertAlmostEqual(
            FEED.lineup_shift_against_pick(0.015, 0.0, "home"), -0.015)
        self.assertAlmostEqual(
            FEED.lineup_shift_against_pick(0.015, 0.035, "away"), -0.035)
        # Over pick: the more adverse side governs.
        self.assertAlmostEqual(
            FEED.lineup_shift_against_pick(0.015, 0.035, "over"), -0.035)
        self.assertEqual(
            FEED.lineup_shift_against_pick(0.0, 0.0, "home"), 0.0)
        with self.assertRaises(ValueError):
            FEED.lineup_shift_against_pick(0.015, 0.0, "draw")

    def test_apply_to_lambdas_shrinks_once_not_twice(self):
        # Nominal 0.35 against home: single 10% shrink -> -0.035 on
        # lambda_home. Double-shrinking (net passed as nominal) would
        # give -0.0035 and is the bug this test pins.
        lh, la, report = FEED.apply_lineup_to_lambdas(
            1.40, 1.10, nominal_shift_home=0.35, nominal_shift_away=0.0)
        self.assertAlmostEqual(lh, 1.40 - 0.035)
        self.assertAlmostEqual(la, 1.10)
        self.assertAlmostEqual(
            report["lineup_shift_home_applied"], -0.035)

    def test_keeper_applies_at_full_strength(self):
        # Keeper feature is NOT shrunk by the 10% guard (per D20).
        shift = FEED.keeper_lambda_shift(10, 15, 10)
        self.assertIsNotNone(shift)
        lh, la, _ = FEED.apply_lineup_to_lambdas(
            1.40, 1.10, keeper_shift_home=shift)
        self.assertAlmostEqual(la, 1.10 + shift)


class MissingFromXiCase(unittest.TestCase):
    def test_diff(self):
        missing = FEED.missing_from_xi(
            ["Montero", "Lozano", "Di Lollo"],
            ["Montero", "Lozano", "Paredes", "Villa"])
        self.assertEqual(missing, ["Paredes", "Villa"])

    def test_empty_expected_invents_nothing(self):
        self.assertEqual(FEED.missing_from_xi(["A", "B"], []), [])


class FotmobParserCase(unittest.TestCase):
    def test_table_form(self):
        out = FEED.parse_fotmob_lineups(FOTMOB_TABLE)
        self.assertEqual(out["source"], "fotmob")
        self.assertEqual(out["format"], "table")
        self.assertEqual(out["home"]["formation"], "4-3-3")
        self.assertEqual(len(out["home"]["xi"]), 11)
        self.assertIn("Álvaro Montero", out["home"]["xi"])
        self.assertIn("Sebastián Villa", out["home"]["xi"])
        self.assertEqual(len(out["home"]["substitutes"]), 2)
        self.assertEqual(len(out["away"]["xi"]), 11)

    def test_prose_form(self):
        out = FEED.parse_fotmob_lineups(FOTMOB_PROSE)
        self.assertEqual(out["source"], "fotmob")
        self.assertEqual(out["format"], "prose")
        self.assertEqual(len(out["home"]["xi"]), 11)
        self.assertEqual(out["home"]["xi"][0], "Álvaro Montero")
        self.assertEqual(out["away"]["xi"][0], "Nelson Insfrán")
        self.assertEqual(out["away"]["formation"], "5-3-2")

    def test_garbage_is_not_available(self):
        out = FEED.parse_fotmob_lineups("no lineups here at all")
        self.assertEqual(out["status"], "not_available")


class TheSportsDbParserCase(unittest.TestCase):
    def test_free_tier_five_rows_is_truncated(self):
        # Probed live 8 Dec 2026: the free key returns exactly 5
        # rows for the docs' own example event. That is not an XI.
        out = FEED.parse_thesportsdb_lineup(_thesportsdb_payload(5, 5))
        self.assertTrue(out["truncated"])
        self.assertEqual(len(out["home"]["xi"]), 5)

    def test_full_payload_is_not_truncated(self):
        out = FEED.parse_thesportsdb_lineup(
            _thesportsdb_payload(11, 11))
        self.assertFalse(out["truncated"])
        self.assertEqual(len(out["away"]["xi"]), 11)


class LivescorePacketCase(unittest.TestCase):
    def _packet(self, squads):
        return {"livescore": {"sr:match:1": {"event_id": "sr:match:1",
                                             "squads": squads}}}

    def test_no_coverage_is_not_available(self):
        packet = self._packet({"event_id": "sr:match:1",
                               "coverage": "no_lineup_coverage",
                               "coverage_lineup": 0,
                               "reason": "day-list coverage.lineup is 0"})
        out = FEED.lineups_from_livescore_packet(packet, "sr:match:1")
        self.assertEqual(out["status"], "not_available")

    def test_absent_fixture_is_not_available(self):
        out = FEED.lineups_from_livescore_packet({"livescore": {}},
                                                 "sr:match:1")
        self.assertEqual(out["status"], "not_available")

    def test_ok_squads_parse(self):
        def _side(prefix):
            return {"formation": "4-3-3",
                    "xi": [{"playername": "%s Player %d" % (prefix, i)}
                           for i in range(1, 12)],
                    "substitutes": [{"playername": "%s Sub 1" % prefix}]}
        packet = self._packet({"match_id": 1, "coverage_lineup": 1,
                               "status": "ok",
                               "home": _side("Home"),
                               "away": _side("Away")})
        out = FEED.lineups_from_livescore_packet(packet, "sr:match:1")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["source"], "livescore_squads")
        self.assertEqual(len(out["home"]["xi"]), 11)
        self.assertEqual(out["home"]["xi"][0], "Home Player 1")

    def test_ok_squads_parse_quarantined_names(self):
        # F-288 (D-66, 10 Dec 2026): livescore_phaseb writes player
        # names ONLY under "player_name_quarantined" (the quarantine
        # rule), never under "playername" or "name" — the 7 Dec 2026
        # packet carries 897 quarantined names and 0 "playername".
        # The reader used to look for "playername"/"name", so every
        # real packet came back "XI incomplete (home 0, away 0
        # starters)" even for fixtures with a full XI on file
        # (e.g. sr:match:76760652). The stored shape is the contract.
        def _side(prefix):
            return {"formation": "4-3-3",
                    "xi": [{"player_name_quarantined":
                            "%s, Player %d" % (prefix, i)}
                           for i in range(1, 12)],
                    "substitutes": [{"player_name_quarantined":
                                     "%s, Sub 1" % prefix}]}
        packet = self._packet({"match_id": 1, "coverage_lineup": 1,
                               "status": "ok",
                               "home": _side("Home"),
                               "away": _side("Away")})
        out = FEED.lineups_from_livescore_packet(packet, "sr:match:1")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["source"], "livescore_squads")
        self.assertEqual(len(out["home"]["xi"]), 11)
        # Names are kept as stored ("Surname, Firstname"); the
        # reader must not reformat them — the D-66 baseline and the
        # confirmed XI both come from this reader, so the diff stays
        # consistent in one form.
        self.assertEqual(out["home"]["xi"][0], "Home, Player 1")
        self.assertEqual(len(out["away"]["xi"]), 11)


class ApiFootballCase(unittest.TestCase):
    def test_no_key_is_not_configured_and_makes_no_call(self):
        import os
        saved = os.environ.pop("APIFOOTBALL_KEY", None)
        try:
            out = FEED.fetch_apifootball_lineups(123456)
            self.assertEqual(out["status"], "not_configured")
        finally:
            if saved is not None:
                os.environ["APIFOOTBALL_KEY"] = saved


if __name__ == "__main__":
    unittest.main()
