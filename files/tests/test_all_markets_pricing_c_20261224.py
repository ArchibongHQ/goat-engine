"""All-markets pricing arms C (24 Dec 2026).

The 24 December reconciliation found selectable variants with no story
pricing arm: half Asian and three-way handicaps, half team totals,
half and compound BTTS shapes, GG/NG 2+, No Draw BTTS, half clean
sheet and win to nil, Or Any Clean Sheet, Win Both Halves, GG in Both
Halves and Both Halves Over. Full-time team-total Under outcomes and
three-way handicap Draw outcomes were not even recorded as evaluated.
The Asian handicap Away (0) leg also carried specifier hcp=-0, which
never matches the book hcp=0 identity.

Settlement semantics pinned here: half markets settle on that half's
scoreline from the same half tensor the selector already builds;
Asian integer lines push, quarter lines split; three-way handicap
adds the virtual score with Draw payable; GG/NG 2+ needs both teams
to score at least twice; No Draw BTTS needs both to score and no
draw; Both Halves Under 1.5 Yes stays banned and No stays lawful
(measured rate only, D-18); Both Halves Over is evaluated only, the
batch engine's in_set=False shape; GG-No and Under never ship.

Run: python3 -m unittest tests.test_all_markets_pricing_c_20261224
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import grading
import story_selector as ss
from market_manifest import canonical_specifier


def _mk(mid, name, desc, spec, outcomes):
    return {"id": mid, "name": name, "desc": desc, "status": 0,
            "specifier": spec, "outcomes": outcomes}


def _event():
    markets = [
        _mk("1", "1X2", "1X2", "",
            {"Home": 1.85, "Draw": 3.80, "Away": 4.50}),
        _mk("18", "Over/Under", "Over/Under", "",
            {"Over 1.5": 1.22, "Under 1.5": 4.20,
             "Over 2.5": 2.00, "Under 2.5": 1.85}),
        _mk("29", "GG/NG", "GG/NG", "", {"Yes": 1.80, "No": 1.95}),
        # Full-time Asian handicap at level ball: Away (0) identity.
        _mk("16", "Handicap", "Asian Handicap 0", "hcp=0",
            {"Home (0)": 1.75, "Away (0)": 2.05}),
        # Half Asian handicaps: half line, integer line, quarter line.
        _mk("66", "1st Half - Handicap", "1st Half - Asian Handicap",
            "hcp=-0.5", {"Home (-0.5)": 2.60, "Away (+0.5)": 1.45}),
        _mk("66", "1st Half - Handicap", "1st Half - Asian Handicap",
            "hcp=-1", {"Home (-1.0)": 4.20, "Away (+1.0)": 1.18}),
        _mk("88", "2nd Half - Handicap", "2nd Half - Asian Handicap",
            "hcp=-0.25", {"Home (-0.25)": 2.10, "Away (+0.25)": 1.70}),
        # Three-way handicaps, full-time and halves.
        _mk("14", "Handicap", "Handicap 0:1", "hcp=0:1",
            {"Home (0:1)": 3.10, "Draw (0:1)": 3.60,
             "Away (0:1)": 2.05}),
        _mk("65", "1st Half - Handicap", "1st Half - Handicap",
            "hcp=1:0",
            {"Home (1:0)": 1.55, "Draw (1:0)": 3.90,
             "Away (1:0)": 4.80}),
        _mk("87", "2nd Half - Handicap X:Y", "2nd Half - Handicap 0:1",
            "hcp=0:1",
            {"Home (0:1)": 3.40, "Draw (0:1)": 3.50,
             "Away (0:1)": 1.95}),
        # Team totals, full-time and halves.
        _mk("19", "Home O/U", "Home Over/Under", "total=1.5",
            {"Over 1.5": 2.20, "Under 1.5": 1.62}),
        _mk("69", "1st Half - Home O/U", "1st half - Home Over/Under",
            "total=0.5", {"Over 0.5": 1.65, "Under 0.5": 2.10}),
        _mk("70", "1st Half - Away O/U", "1st half - Away Over/Under",
            "total=1.5", {"Over 1.5": 5.50, "Under 1.5": 1.12}),
        _mk("91", "2nd Half - Home Team Total",
            "2nd Half - Home Over/Under", "total=1.5",
            {"Over 1.5": 3.20, "Under 1.5": 1.32}),
        _mk("92", "2nd Half - Away Team Total",
            "2nd Half - Away Over/Under", "total=0.5",
            {"Over 0.5": 1.95, "Under 0.5": 1.80}),
        # BTTS variants.
        _mk("75", "1st Half - GG/NG", "1st Half - GG/NG", "",
            {"Yes": 3.40, "No": 1.28}),
        _mk("95", "2nd Half - GG/NG", "2nd Half - GG/NG", "",
            {"Yes": 3.10, "No": 1.33}),
        _mk("55", "1st/2nd Half GG/NG", "1st/2nd Half GG/NG", "",
            {"Yes/Yes": 8.50, "Yes/No": 4.20, "No/Yes": 3.80,
             "No/No": 1.65}),
        _mk("60000", "GG/NG 2+", "GG/NG 2+", "",
            {"Yes": 6.50, "No": 1.08}),
        _mk("900041", "No Draw Both Teams To Score Y/N",
            "No Draw Both Teams To Score Yes/No", "",
            {"Yes": 2.60, "No": 1.45}),
        # Clean sheet and win to nil variants.
        _mk("76", "1st Half - Home Clean Sheet",
            "1st Half - Home Team Clean Sheet", "",
            {"Yes": 1.55, "No": 2.30}),
        _mk("97", "2nd Half - Away Clean Sheet",
            "2nd Half - Away Team Clean Sheet", "",
            {"Yes": 2.90, "No": 1.38}),
        _mk("863", "Home Or Any Clean Sheet",
            "Home Team or Any Clean Sheet", "",
            {"Yes": 1.35, "No": 3.00}),
        _mk("864", "Draw Or Any Clean Sheet",
            "Draw or Any Clean Sheet", "", {"Yes": 1.60, "No": 2.25}),
        _mk("900036", "HT Home to Win to Nil Yes/No",
            "1st Half Home Team to Win to Nil", "",
            {"Yes": 3.60, "No": 1.25}),
        _mk("900052", "2nd Half Away to Win to Nil Y/N",
            "2nd Half Away Team to Win to Nil", "",
            {"Yes": 6.00, "No": 1.11}),
        # Both-halves shapes.
        _mk("48", "Home To Win Both Halves",
            "Home Team to Win Both Halves", "",
            {"Yes": 5.50, "No": 1.13}),
        _mk("900027", "GG in Both Halves Yes/No",
            "Both Teams to Score in Both Halves Yes/No", "",
            {"Yes": 9.00, "No": 1.05}),
        _mk("58", "Both Halves Over X.5", "Both Halves Over 1.5",
            "total=1.5", {"Yes": 4.50, "No": 1.18}),
        _mk("59", "Both Halves Under X.5", "Both Halves Under 1.5",
            "total=1.5", {"Yes": 1.95, "No": 1.80}),
    ]
    return {"eventId": "sr:match:50000024", "home": "Highfield United",
            "away": "Lowtown Rovers", "league": "Premier League",
            "kickoff_wat": "2026-12-24 20:00",
            "odds": {"markets": markets}, "stats": {}, "external": {}}


def _ident(row):
    return (row.get("market_name") or row.get("market"),
            canonical_specifier(row.get("specifier")),
            row.get("outcome"))


class TestPricingArmsC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verdict = ss._select_fixture_impl(_event(), {}, {}, {})
        cls.legs = cls.verdict.get("legs") or []
        cls.ens = cls.verdict.get("evaluated_not_selected") or []
        cls.leg_idents = {_ident(l) for l in cls.legs}
        cls.ens_idents = {_ident(e) for e in cls.ens}

    def leg(self, market, spec, outcome):
        for row in self.legs:
            if _ident(row) == (market, canonical_specifier(spec),
                               outcome):
                return row
        self.fail("no leg %r %r %r" % (market, spec, outcome))

    def test_half_asian_handicap_priced_with_push_and_quarter(self):
        home = self.leg("1st Half - Handicap", "hcp=-0.5", "Home (-0.5)")
        away = self.leg("1st Half - Handicap", "hcp=-0.5", "Away (+0.5)")
        self.assertAlmostEqual(home["p_win"] + away["p_win"], 1.0,
                               places=6)
        self.assertEqual(home["p_push"], 0.0)
        home1 = self.leg("1st Half - Handicap", "hcp=-1", "Home (-1.0)")
        away1 = self.leg("1st Half - Handicap", "hcp=-1", "Away (+1.0)")
        # Integer line: win by exactly one pushes.
        self.assertGreater(home1["p_push"], 0.0)
        self.assertAlmostEqual(
            home1["p_win"] + home1["p_push"] + away1["p_win"], 1.0,
            places=6)
        quarter = self.leg("2nd Half - Handicap", "hcp=-0.25",
                           "Home (-0.25)")
        # Quarter line splits 0 and -0.5: half-push mass is recorded.
        self.assertGreater(quarter["p_push"], 0.0)
        self.assertLess(quarter["p_push"], home1["p_push"] + 0.2)

    def test_away_level_ball_specifier_is_hcp_zero_not_minus_zero(self):
        leg = self.leg("Handicap", "hcp=0", "Away (0)")
        self.assertEqual(leg["specifier"], "hcp=0")
        self.assertEqual(canonical_specifier("hcp=-0"), "hcp=0")

    def test_three_way_handicap_draw_recorded_and_partitions(self):
        for market, spec in (("Handicap", "hcp=0:1"),
                             ("1st Half - Handicap", "hcp=1:0"),
                             ("2nd Half - Handicap X:Y", "hcp=0:1")):
            home = self.leg(market, spec, "Home (%s)" % spec[4:])
            away = self.leg(market, spec, "Away (%s)" % spec[4:])
            draw = [e for e in self.ens
                    if _ident(e) == (market, spec,
                                     "Draw (%s)" % spec[4:])]
            self.assertEqual(len(draw), 1, (market, spec))
            total = (home["p_win"] + away["p_win"]
                     + draw[0]["p_stats"])
            self.assertAlmostEqual(total, 1.0, places=3)

    def test_half_team_totals_over_leg_under_recorded(self):
        for market in ("1st Half - Home O/U", "1st Half - Away O/U",
                       "2nd Half - Home Team Total",
                       "2nd Half - Away Team Total"):
            overs = [l for l in self.legs
                     if _ident(l)[0] == market
                     and str(l.get("outcome")).startswith("Over")]
            unders = [e for e in self.ens
                      if _ident(e)[0] == market
                      and str(e.get("outcome")).startswith("Under")]
            self.assertEqual(len(overs), 1, market)
            self.assertEqual(len(unders), 1, market)
            self.assertAlmostEqual(
                overs[0]["p_win"] + unders[0]["p_stats"], 1.0,
                places=3)
        # Full-time team-total Under is recorded, never a leg.
        self.assertIn(("Home O/U", "total=1.5", "Under 1.5"),
                      self.ens_idents)
        self.assertNotIn(("Home O/U", "total=1.5", "Under 1.5"),
                         self.leg_idents)

    def test_btts_variants_priced_no_sides_banned(self):
        gg = self.leg("GG/NG", "", "Yes")
        for market in ("1st Half - GG/NG", "2nd Half - GG/NG",
                       "GG/NG 2+", "No Draw Both Teams To Score Y/N"):
            leg = self.leg(market, "", "Yes")
            self.assertLess(leg["p_win"], gg["p_win"], market)
            self.assertIn((market, "", "No"), self.ens_idents)
            self.assertNotIn((market, "", "No"), self.leg_idents)
        for outcome in ("Yes/Yes", "Yes/No", "No/Yes"):
            self.leg("1st/2nd Half GG/NG", "", outcome)
        self.assertIn(("1st/2nd Half GG/NG", "", "No/No"),
                      self.ens_idents)
        self.assertNotIn(("1st/2nd Half GG/NG", "", "No/No"),
                         self.leg_idents)
        combo = [self.leg("1st/2nd Half GG/NG", "", o)["p_win"]
                 for o in ("Yes/Yes", "Yes/No", "No/Yes")]
        no_no = [e for e in self.ens
                 if _ident(e) == ("1st/2nd Half GG/NG", "", "No/No")]
        self.assertAlmostEqual(sum(combo) + no_no[0]["p_stats"], 1.0,
                               places=3)

    def test_clean_sheet_and_win_to_nil_variants(self):
        for market in ("1st Half - Home Clean Sheet",
                       "2nd Half - Away Clean Sheet",
                       "Home Or Any Clean Sheet",
                       "Draw Or Any Clean Sheet",
                       "HT Home to Win to Nil Yes/No",
                       "2nd Half Away to Win to Nil Y/N"):
            self.leg(market, "", "Yes")
            self.assertIn((market, "", "No"), self.ens_idents)
            self.assertNotIn((market, "", "No"), self.leg_idents)
        cs = self.leg("1st Half - Home Clean Sheet", "", "Yes")
        wtn = self.leg("HT Home to Win to Nil Yes/No", "", "Yes")
        self.assertLess(wtn["p_win"], cs["p_win"])

    def test_both_halves_shapes_and_bans(self):
        self.leg("Home To Win Both Halves", "", "Yes")
        self.assertIn(("Home To Win Both Halves", "", "No"),
                      self.ens_idents)
        gg_both = self.leg("GG in Both Halves Yes/No", "", "Yes")
        half_gg = self.leg("1st Half - GG/NG", "", "Yes")
        self.assertLess(gg_both["p_win"], half_gg["p_win"])
        self.assertIn(("GG in Both Halves Yes/No", "", "No"),
                      self.ens_idents)
        # Both Halves Over is evaluated only, never a leg; No banned.
        self.assertNotIn(("Both Halves Over X.5", "total=1.5", "Yes"),
                         self.leg_idents)
        self.assertIn(("Both Halves Over X.5", "total=1.5", "Yes"),
                      self.ens_idents)
        self.assertIn(("Both Halves Over X.5", "total=1.5", "No"),
                      self.ens_idents)
        # Peter ruling: Under 1.5 Yes banned, No lawful measured only.
        self.assertNotIn(("Both Halves Under X.5", "total=1.5", "Yes"),
                         self.leg_idents)
        self.assertIn(("Both Halves Under X.5", "total=1.5", "Yes"),
                      self.ens_idents)
        no_rows = [r for r in self.legs + self.ens
                   if _ident(r) == ("Both Halves Under X.5",
                                    "total=1.5", "No")]
        self.assertEqual(len(no_rows), 1)


class TestDedupeKeepsBothSides(unittest.TestCase):
    def test_equal_odds_opposite_handicap_sides_both_survive(self):
        event = _event()
        # Home (-1.0) and Away (+1.0) share story, market and the
        # home-signed line; at equal odds the old dedupe key dropped
        # one priced outcome.
        event["odds"]["markets"].append(_mk(
            "16", "Handicap", "Asian Handicap -1", "hcp=-1",
            {"Home (-1.0)": 2.00, "Away (+1.0)": 2.00}))
        event["odds"]["markets"].append(_mk(
            "14", "Handicap", "Handicap 3:0", "hcp=3:0",
            {"Home (3:0)": 1.10, "Draw (3:0)": 9.00,
             "Away (3:0)": 1.10}))
        verdict = ss._select_fixture_impl(event, {}, {}, {})
        idents = {_ident(l) for l in verdict.get("legs") or []}
        self.assertIn(("Handicap", "hcp=-1", "Home (-1.0)"), idents)
        self.assertIn(("Handicap", "hcp=-1", "Away (+1.0)"), idents)
        self.assertIn(("Handicap", "hcp=3:0", "Home (3:0)"), idents)
        self.assertIn(("Handicap", "hcp=3:0", "Away (3:0)"), idents)


def _pick(family, market, outcome, spec=""):
    return {"eventId": "sr:match:1", "market_family": family,
            "market": market, "outcome": outcome, "specifier": spec,
            "odds": 2.0}


def _res(home=2, away=1, ht_home=1, ht_away=0):
    return {"home_score": home, "away_score": away,
            "ht_home": ht_home, "ht_away": ht_away,
            "source": "gismo:match_info"}


class TestPricingArmsCGrading(unittest.TestCase):
    def grade(self, family, market, outcome, spec="", **res):
        return grading.grade_goat_pick(
            _pick(family, market, outcome, spec), _res(**res))["outcome"]

    def test_half_asian_handicap_grades_on_half_score(self):
        # HT 1-0, FT 2-1: Home -0.5 first half wins, second half draw
        # loses Home -0.25 half (push half) and wins Away +0.25 half.
        self.assertEqual(self.grade(
            "asian_handicap", "1st Half - Handicap", "Home (-0.5)",
            "hcp=-0.5"), "W")
        self.assertEqual(self.grade(
            "asian_handicap", "1st Half - Handicap", "Home (-1.0)",
            "hcp=-1"), "P")
        self.assertIn(self.grade(
            "asian_handicap", "2nd Half - Handicap", "Home (-0.25)",
            "hcp=-0.25"), ("V", "P", "U"))
        self.assertEqual(self.grade(
            "asian_handicap", "2nd Half - Handicap", "Away (+0.5)",
            "hcp=-0.5"), "W")

    def test_handicap_family_label_drift_routes_by_specifier(self):
        # Story family stamp says handicap_3way for every
        # RESULT_HANDICAP leg; an Asian numeric specifier must still
        # grade as Asian, and a colon specifier as three-way.
        self.assertEqual(self.grade(
            "handicap_3way", "1st Half - Handicap", "Home (-0.5)",
            "hcp=-0.5"), "W")
        self.assertEqual(self.grade(
            "asian_handicap", "1st Half - Handicap", "Draw (0:1)",
            "hcp=0:1"), "W")

    def test_half_three_way_handicap_grades_on_half_score(self):
        # HT 1-0 with virtual 1:0 is 2-0 Home; virtual 0:1 is 1-1 Draw.
        self.assertEqual(self.grade(
            "handicap_3way", "1st Half - Handicap", "Home (1:0)",
            "hcp=1:0"), "W")
        self.assertEqual(self.grade(
            "handicap_3way", "1st Half - Handicap", "Draw (0:1)",
            "hcp=0:1"), "W")
        # Second half 1-1 with virtual 0:1 is 1-2 Away.
        self.assertEqual(self.grade(
            "handicap_3way", "2nd Half - Handicap X:Y", "Away (0:1)",
            "hcp=0:1"), "W")

    def test_btts_variant_grading(self):
        # HT 1-0 FT 2-1: half GG No, FT GG Yes, 2+ No, No Draw Yes.
        self.assertEqual(self.grade(
            "btts", "1st Half - GG/NG", "Yes"), "L")
        self.assertEqual(self.grade(
            "btts", "2nd Half - GG/NG", "Yes"), "W")
        self.assertEqual(self.grade(
            "btts", "1st/2nd Half GG/NG", "No/Yes"), "W")
        self.assertEqual(self.grade(
            "btts", "GG/NG 2+", "Yes"), "L")
        self.assertEqual(self.grade(
            "btts", "GG/NG 2+", "Yes", home=2, away=2,
            ht_home=1, ht_away=1), "W")
        self.assertEqual(self.grade(
            "btts", "No Draw Both Teams To Score Y/N", "Yes"), "W")
        self.assertEqual(self.grade(
            "btts", "No Draw Both Teams To Score Y/N", "Yes",
            home=1, away=1, ht_home=1, ht_away=0), "L")

    def test_both_halves_and_win_to_nil_grading(self):
        # HT 1-0 FT 2-1: home wins both halves? H2 is 1-1, so No.
        self.assertEqual(self.grade(
            "halves", "Home To Win Both Halves", "Yes"), "L")
        self.assertEqual(self.grade(
            "halves", "Home To Win Both Halves", "Yes",
            home=3, away=0, ht_home=1, ht_away=0), "W")
        self.assertEqual(self.grade(
            "both_halves", "GG in Both Halves Yes/No", "Yes"), "L")
        self.assertEqual(self.grade(
            "both_halves", "GG in Both Halves Yes/No", "Yes",
            home=2, away=2, ht_home=1, ht_away=1), "W")
        self.assertEqual(self.grade(
            "win_to_nil", "HT Home to Win to Nil Yes/No", "Yes"), "W")
        self.assertEqual(self.grade(
            "win_to_nil", "Home Team Win To Nil", "Yes"), "L")
        self.assertEqual(self.grade(
            "clean_sheet", "Home Or Any Clean Sheet", "Yes"), "W")


if __name__ == "__main__":
    unittest.main()
