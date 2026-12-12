#!/usr/bin/env python3
"""Tests for D-42 non-senior / no-story handling (10 Dec 2026),
superseded by C-plus (F-350/F-351, 12 Dec 2026).

Originally a non-senior (youth, women, reserve) or story-less
fixture was excluded (No bet) unless Data >= 40. Under C-plus
thin/non-senior/no-story fixtures are analysed, assigned a story
market, labelled and routed (non-senior slip routing, D-17) —
never excluded. d42_exclusion_on() is therefore always False and
d42_exclusion_code() always None, whatever the
GOAT_D42_NON_SENIOR_EXCLUSION env flag says. The classifier and
thin test (Data < 40) remain the label/routing basis and stay
pinned here; apply_d42_exclusion remains only as the legacy
NO_BET shape helper, unreachable through the flag.

Run from the pipeline files dir:
  python3 -m unittest tests.test_d42_non_senior_exclusion -v
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/

import goat_merge as gm
import slip_builder as sb
import validate_board as vb

FLAG = "GOAT_D42_NON_SENIOR_EXCLUSION"


def _v(**kw):
    v = {
        "eventId": "sr:match:1",
        "league": "England Premier League",
        "home": "Arsenal", "away": "Chelsea",
        "level": "Senior",
        "verdict": "SELECTION",
        "market": "match_result", "market_family": "match_result",
        "market_id": "sr:market:1", "outcome": "Home", "odds": 1.8,
        "specifier": "",
        "combined_score": 80.0,
        "score_breakdown": {"data": 25.0, "total": 80.0},
        "thin_data": True,
        "p_win": 0.5, "p_draw": 0.25,
        "flag_for_oddsportal": False, "pivoted": False,
        "original_under_market": None,
        "evaluated_families": {
            "match_result": {"selected": True, "score": 80.0},
            "btts": {"selected": False, "score": 60.0},
        },
        "rationale": "test pick",
        # Pick-derived audit fields a SELECTION carries after the
        # merge's normalise_verdict (best-pick check, flagging,
        # story resolution): the conversion must drop them, not keep
        # the void pick's values.
        "best_alternative": {"family": "btts", "market": "btts",
                             "combined_score": 85.0},
        "best_pick_flag": False,
        "flag_for_review": True,
        "flag_reasons": ["selection outscored by btts"],
        "story_resolution": "engine_stands:too far",
    }
    v.update(kw)
    return v


def _rich(**kw):
    """Same fixture with rich data (Data 40 — the exception)."""
    kw.setdefault("score_breakdown", {"data": 40.0, "total": 80.0})
    kw.setdefault("thin_data", False)
    return _v(**kw)


class TestD42Flag(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get(FLAG)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._saved

    def test_flag_defaults_off(self):
        os.environ.pop(FLAG, None)
        self.assertFalse(gm.d42_exclusion_on())

    def test_flag_on_values_still_off_cplus(self):
        # F-351: the env flag can no longer re-enable exclusion.
        for val in ("1", "true", "yes", "True", " YES "):
            os.environ[FLAG] = val
            self.assertFalse(gm.d42_exclusion_on(), val)

    def test_flag_off_values(self):
        for val in ("0", "false", "no", ""):
            os.environ[FLAG] = val
            self.assertFalse(gm.d42_exclusion_on(), val)

    def test_flag_off_excludes_nothing(self):
        os.environ.pop(FLAG, None)
        self.assertIsNone(gm.d42_exclusion_code(
            _v(league="England U21 Premier League"), True))
        self.assertIsNone(gm.d42_exclusion_code(_v(), False))


class TestD42ExclusionCode(unittest.TestCase):
    # F-351: exclusion_code is always None (analysed + labelled +
    # routed, never excluded); each case also pins the classifier /
    # thin basis that drives the label and non-senior routing.
    def setUp(self):
        self._saved = os.environ.get(FLAG)
        os.environ[FLAG] = "1"

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._saved

    def test_non_senior_thin_labelled_not_excluded(self):
        v = _v(league="England U21 Premier League")
        self.assertIsNone(gm.d42_exclusion_code(v, True))
        self.assertEqual(gm.d42_classify(v)[0], "development")
        self.assertTrue(gm.d42_is_thin(v))

    def test_non_senior_rich_kept(self):
        self.assertIsNone(gm.d42_exclusion_code(
            _rich(league="England U21 Premier League"), True))

    def test_non_senior_rich_kept_above_threshold(self):
        v = _rich(league="England U21 Premier League")
        v["score_breakdown"] = {"data": 55.0, "total": 80.0}
        self.assertIsNone(gm.d42_exclusion_code(v, True))

    def test_boundary_data_39_thin_data_40_not(self):
        # Thin boundary still drives labelling/routing; neither
        # side is excluded under C-plus.
        v39 = _v(league="England U21 Premier League")
        v39["score_breakdown"] = {"data": 39.0, "total": 80.0}
        self.assertTrue(gm.d42_is_thin(v39))
        self.assertIsNone(gm.d42_exclusion_code(v39, True))
        rich = _rich(league="England U21 Premier League")
        self.assertFalse(gm.d42_is_thin(rich))
        self.assertIsNone(gm.d42_exclusion_code(rich, True))

    def test_no_story_thin_labelled_not_excluded(self):
        v = _v()
        self.assertIsNone(gm.d42_exclusion_code(v, False))
        self.assertEqual(gm.d42_classify(v)[0], "senior")
        self.assertTrue(gm.d42_is_thin(v))

    def test_no_story_rich_kept(self):
        self.assertIsNone(gm.d42_exclusion_code(_rich(), False))

    def test_senior_with_story_thin_kept(self):
        self.assertIsNone(gm.d42_exclusion_code(_v(), True))

    def test_no_bet_verdict_untouched(self):
        v = _v(league="England U21 Premier League", verdict="NO_BET",
               market=None, outcome=None, odds=None)
        self.assertIsNone(gm.d42_exclusion_code(v, False))

    def test_data_missing_entirely_fails_open(self):
        v = _v(league="England U21 Premier League",
               score_breakdown=None)
        v.pop("thin_data", None)
        self.assertIsNone(gm.d42_exclusion_code(v, False))

    def test_thin_flag_without_breakdown_falls_back(self):
        # No numeric score, but the recorded thin_data flag says
        # Data < 40 — the fallback still marks it thin for
        # labelling/routing; it is not excluded (F-351).
        v = _v(league="England U21 Premier League",
               score_breakdown=None, thin_data=True)
        self.assertTrue(gm.d42_is_thin(v))
        self.assertIsNone(gm.d42_exclusion_code(v, True))

    def test_women_club_thin_labelled_not_excluded(self):
        v = _v(league="England Women's Super League")
        self.assertEqual(gm.d42_classify(v)[0], "women_club")
        self.assertTrue(gm.d42_is_thin(v))
        self.assertIsNone(gm.d42_exclusion_code(v, True))

    def test_women_senior_international_thin_not_excluded(self):
        v = _v(league="Women's World Cup Qualification")
        self.assertEqual(gm.d42_classify(v)[0], "women_senior")
        self.assertTrue(gm.d42_is_thin(v))
        self.assertIsNone(gm.d42_exclusion_code(v, True))

    def test_reserve_thin_labelled_not_excluded(self):
        v = _v(league="Spain Primera Division",
               home="Real Madrid Reserves", away="Barcelona")
        self.assertEqual(gm.d42_classify(v)[0], "development")
        self.assertTrue(gm.d42_is_thin(v))
        self.assertIsNone(gm.d42_exclusion_code(v, True))

    def test_level_field_is_not_the_classifier(self):
        # The 9 Dec board carries 6 fixtures with level "Senior"
        # that classify as development (U19 / Premier League 2 /
        # EFL Trophy / Premier League Cup). The level field must
        # not override the classifier used for labelling/routing.
        for league in ("U19 Premier League", "EFL Trophy"):
            v = _v(league=league, level="Senior")
            self.assertEqual(gm.d42_classify(v)[0], "development",
                             league)
            self.assertIsNone(gm.d42_exclusion_code(v, True), league)

    def test_non_senior_and_no_story_still_not_excluded(self):
        # Both label bases present; still analysed and assigned.
        v = _v(league="England U21 Premier League")
        self.assertEqual(gm.d42_classify(v)[0], "development")
        self.assertTrue(gm.d42_is_thin(v))
        self.assertIsNone(gm.d42_exclusion_code(v, False))


class TestD42Apply(unittest.TestCase):
    def test_converts_to_no_bet_shape(self):
        v = _v(league="England U21 Premier League")
        self.assertEqual(gm.apply_d42_exclusion(v, "d42_non_senior"),
                         "d42_non_senior")
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertIsNone(v["market"])
        self.assertIsNone(v["market_family"])
        self.assertIsNone(v["market_id"])
        self.assertIsNone(v["outcome"])
        self.assertIsNone(v["odds"])
        self.assertEqual(v["specifier"], "")
        self.assertIsNone(v["combined_score"])
        self.assertIsNone(v["score_breakdown"])
        self.assertFalse(v["flag_for_oddsportal"])
        self.assertFalse(v["pivoted"])
        self.assertIsNone(v["original_under_market"])
        self.assertEqual(v["no_bet_reason_code"], "d42_non_senior")
        self.assertIn("D-42", v["no_bet_reason"])
        self.assertIn("D-42", v["rationale"])
        self.assertIn("Data 25", v["rationale"])
        # Evaluated families kept, none selected.
        self.assertTrue(all(not f.get("selected")
                            for f in v["evaluated_families"].values()))
        # Pick-derived audit fields dropped (never stale on a NO_BET).
        for k in ("best_alternative", "best_pick_flag",
                  "flag_for_review", "flag_reasons", "story_resolution"):
            self.assertNotIn(k, v, k)
        # Audit fields kept.
        self.assertTrue(v["thin_data"])
        self.assertEqual(v["level"], "Senior")
        self.assertEqual(v["p_win"], 0.5)

    def test_no_story_rationale_names_no_story(self):
        v = _v()
        gm.apply_d42_exclusion(v, "d42_no_story")
        self.assertEqual(v["no_bet_reason_code"], "d42_no_story")
        self.assertIn("no story", v["rationale"])
        self.assertIn("Data 25", v["rationale"])


class TestD42ClassifierPinning(unittest.TestCase):
    # The D-42 classifier mirrors slip_builder.classify_nonsenior
    # (same markers, same whole-word matching, same women logic).
    # If either drifts, this table fails — re-sync the mirror, never
    # extend it one-sided (the test_nonsenior_slip.py precedent).
    FIXTURES = [
        ("England Premier League", "Arsenal", "Chelsea"),
        ("England U21 Premier League", "Arsenal U21", "Chelsea U21"),
        ("U19 Premier League", "Arsenal U19", "Chelsea U19"),
        ("Premier League 2", "Arsenal U21", "Chelsea U21"),
        ("EFL Trophy", "Arsenal U21", "Chelsea U21"),
        ("Premier League Cup", "Arsenal U21", "Chelsea U21"),
        ("England Women's Super League", "Arsenal Women",
         "Chelsea Women"),
        ("Women's World Cup Qualification", "Nigeria", "Ghana"),
        ("Spain Primera Division", "Real Madrid Reserves",
         "Barcelona"),
        ("Italy Serie A", "Juventus Youth", "Inter"),
        ("Germany Bundesliga", "Bayern Munich U23",
         "Borussia Dortmund"),
        ("France Ligue 1", "PSG Academy", "Lyon"),
        ("UEFA Youth League", "Arsenal U19", "Chelsea U19"),
        ("England Championship", "Leeds", "Norwich"),
    ]

    def test_mirror_agrees_with_slip_builder(self):
        for league, home, away in self.FIXTURES:
            v = _v(league=league, home=home, away=away)
            mine = gm.d42_classify(v)
            theirs = sb.classify_nonsenior(v)
            self.assertEqual(mine[0], theirs[0],
                             (league, home, away, mine, theirs))
            self.assertEqual(mine[1], theirs[1],
                             (league, home, away, mine, theirs))

    def test_mirror_agrees_with_story_selector(self):
        # story_selector.classify_fixture returns a dict
        # {"class": ..., "reason": ...}, not a tuple.
        import story_selector as ss
        for league, home, away in self.FIXTURES:
            v = _v(league=league, home=home, away=away)
            mine = gm.d42_classify(v)
            theirs = ss.classify_fixture(v)
            self.assertEqual(mine[0], theirs["class"],
                             (league, home, away, mine, theirs))
            self.assertEqual(mine[1], theirs["reason"],
                             (league, home, away, mine, theirs))


class TestD42CodeRegistration(unittest.TestCase):
    def test_validate_board_knows_the_codes(self):
        self.assertIn("d42_non_senior", vb.NO_BET_CODES)
        self.assertIn("d42_no_story", vb.NO_BET_CODES)

    def test_merge_main_permits_the_codes(self):
        import merge_main as mm
        self.assertIn("d42_non_senior", mm.PERMITTED_NB_CODES)
        self.assertIn("d42_no_story", mm.PERMITTED_NB_CODES)


if __name__ == "__main__":
    unittest.main()
