#!/usr/bin/env python3
"""Tests for the OD13 exposure cap (exposure_cap.py).

Run (serialized, own TMPDIR — never the shared /tmp tmpfs):
    TMPDIR=~/workspace/scratch/exposure-cap python3 tests/run_tests.py
Exit 0 = all green. Stdlib unittest only.
"""

import copy
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
sys.path.insert(0, STAGING)

import exposure_cap as ec

RUN1 = "/home/hatch/workspace/daily-runs/2026-12-01"


def n_cats(slips):
    """Number of slip categories in a v6 dict-shape board (metadata keys
    like date/version are not categories)."""
    return len([v for v in slips.values()
                if isinstance(v, dict) and "legs" in v])


def verdict(eid, market="Home O/U", family="team_totals", outcome="Over 0.5",
            odds=1.32, score=70.0, edge=5.0, kickoff="2026-12-01 20:45:00+01:00",
            raw_prob=75.0, verdict="SELECTION", implied_prob=None):
    return {"eventId": eid, "home": "Home " + eid[-4:], "away": "Away " + eid[-4:],
            "league": "Test League", "kickoff_wat": kickoff, "market": market,
            "market_family": family, "market_id": "1", "specifier": "total=0.5",
            "outcome": outcome, "odds": odds, "implied_prob": implied_prob,
            "confidence": 70,
            "raw_prob": raw_prob, "raw_edge": edge, "combined_score": score,
            "pivoted": False, "thin_data": False, "verdict": verdict}


def leg_from(v):
    return ec._leg_from_verdict(v)


def slip_dict(cats):
    """cats: list of (name, [verdicts]) -> v6 dict shape."""
    out = {"date": "2026-12-01", "version": "test"}
    for name, vs in cats:
        out[name] = {"legs": [leg_from(v) for v in vs]}
    return out


class TestFixtureCap(unittest.TestCase):
    def test_fixture_cap_binds(self):
        # One fixture in 7 slips; cap is 5. Must end <= 5 with swaps logged.
        hot = verdict("sr:match:100", score=90.0)
        pool = [hot]
        cats = []
        for i in range(7):
            filler = verdict("sr:match:%d" % (200 + i), score=60.0 + i)
            pool.append(filler)
            cats.append(("Slip %d" % i, [hot, filler]))
        # extra pool verdicts to swap in (different fixtures, decent scores)
        for i in range(10):
            pool.append(verdict("sr:match:%d" % (300 + i), score=55.0 + i))
        slips = slip_dict(cats)
        new, rep = ec.rebalance(slips, pool)
        m = ec.measure(*ec.normalize_slips(new, pool)[:1])
        self.assertLessEqual(m["max_fixture_slips"], 5)
        self.assertEqual(n_cats(new), 7, "no slip dropped")
        self.assertTrue(all(len(v["legs"]) == 2 for v in new.values() if isinstance(v, dict) and "legs" in v),
                        "no slip ships short when replacements exist")
        self.assertGreaterEqual(len(rep["swaps"]), 2)
        self.assertTrue(all(s["cap"] == "fixture" for s in rep["swaps"]))

    def test_anchor_protected_first(self):
        # Fixture in an anchor slip (Strongest 5) and a family slip (Corners):
        # the removal must come from the family slip first.
        hot = verdict("sr:match:100", score=90.0)
        corner = verdict("sr:match:100", market="Home Team Total Corners",
                         family="corners", outcome="Over 3.5", odds=1.50, score=80.0)
        pool = [hot, corner]
        for i in range(6):
            pool.append(verdict("sr:match:%d" % (400 + i), market="Home Team Total Corners",
                                family="corners", outcome="Over 3.5", odds=1.50, score=50.0 + i))
        for i in range(4):
            pool.append(verdict("sr:match:%d" % (500 + i), score=55.0 + i))
        slips = slip_dict([
            ("Strongest 5", [hot]),
            ("Corners", [corner]),
            ("Morning", [hot]),
            ("Afternoon", [hot]),
            ("Night", [hot]),
            ("Goals", [hot]),
        ])
        new, rep = ec.rebalance(slips, pool)
        # Strongest 5 still holds the fixture; Corners lost it.
        self.assertEqual(new["Strongest 5"]["legs"][0]["eventId"], "sr:match:100")
        self.assertNotEqual(new["Corners"]["legs"][0]["eventId"], "sr:match:100")
        self.assertEqual(new["Corners"]["legs"][0]["market_family"], "corners")


class TestFamilyCap(unittest.TestCase):
    def test_family_cap_binds(self):
        # 10 legs, 6 of them Asian Handicap (60%); cap 40% -> at most 4.
        # Slips use known §14 diversified (anchor) names: under K2 an
        # unknown "Slip N" name would be anchor-protected AND out of the
        # family scope, so it cannot carry this test's premise.
        names = ["Strongest 5", "Top 3 treble", "Top 10 singles",
                 "Best value 5", "Defensible 10", "Value acca",
                 "Top best 20", "40 best", "High-odds acca", "Top 10"]
        pool = []
        cats = []
        for i in range(6):
            v = verdict("sr:match:%d" % (100 + i), market="Handicap",
                        family="asian_handicap", outcome="Home (+1.5)", odds=1.20,
                        score=80.0 - i)
            pool.append(v)
            cats.append((names[i], [v]))
        for i in range(4):
            v = verdict("sr:match:%d" % (200 + i), score=50.0 + i)
            pool.append(v)
            cats.append((names[6 + i], [v]))
        for i in range(10):
            pool.append(verdict("sr:match:%d" % (300 + i), score=45.0 + i))
        # A third family in the pool is what makes the re-balance possible:
        # AH legs can move to corners instead of piling into team_totals
        # (which is already at the cap).
        for i in range(10):
            pool.append(verdict("sr:match:%d" % (400 + i), market="Home Team Total Corners",
                                family="corners", outcome="Over 3.5", odds=1.50,
                                score=44.0 + i))
        slips = slip_dict(cats)
        new, rep = ec.rebalance(slips, pool)
        cats2, _, _ = ec.normalize_slips(new, pool)
        m = ec.measure(cats2)
        self.assertLessEqual(m["max_family_share"], 0.40)
        self.assertTrue(any(s["cap"] == "family" for s in rep["swaps"]))

    def test_family_slip_exempt_within_slip(self):
        # A Corners slip is 100% corners BY DESIGN; the family cap is
        # measured over the non-family slips only, so the Corners slip
        # must keep all its legs when the diversified slips are balanced.
        corners = [verdict("sr:match:%d" % (100 + i), market="Home Team Total Corners",
                           family="corners", outcome="Over 3.5", odds=1.50, score=70.0)
                   for i in range(5)]
        fams = [("team_totals", "Home O/U", "Over 0.5"), ("totals", "Over/Under", "Over 2.5"),
                ("asian_handicap", "Handicap", "Home (+1.5)"), ("draw_no_bet", "Draw No Bet", "Home"),
                ("btts", "BTTS", "Yes")]
        others = []
        for i in range(10):
            fam, mkt, out = fams[i % len(fams)]
            others.append(verdict("sr:match:%d" % (200 + i), market=mkt, family=fam,
                                  outcome=out, odds=1.40, score=60.0))
        pool = corners + others
        slips = slip_dict([("Corners", corners),
                           ("Strongest 5", others[:5]),
                           ("Morning", others[5:])])
        new, rep = ec.rebalance(slips, pool)
        self.assertEqual(rep["swaps"], [], "no re-balance when the diversified slips are balanced")
        self.assertEqual(len(new["Corners"]["legs"]), 5, "Corners slip untouched")
        self.assertEqual(rep["after"]["max_family_share"], 0.2)

    def test_single_family_board_unresolved_not_gutted(self):
        # A board where every leg is one family: no swap can change the
        # share, and dropping legs cannot either (F == T). The cap must log
        # CAP_UNRESOLVED and leave the board alone — never gut slips.
        pool = [verdict("sr:match:%d" % (100 + i), score=60.0 + i) for i in range(6)]
        # Known anchor names (see test_family_cap_binds: unknown names are
        # out of family scope under K2, so they cannot carry this premise).
        cats = [(n, [pool[i], pool[(i + 1) % 6]])
                for i, n in enumerate(
                    ["Strongest 5", "Top 3 treble", "Top 10 singles"])]
        slips = slip_dict(cats)
        new, rep = ec.rebalance(slips, pool)
        self.assertEqual(len(rep["unresolved"]), 1)
        self.assertEqual(rep["unresolved"][0]["code"], "CAP_UNRESOLVED")
        total = sum(len(v["legs"]) for v in new.values() if isinstance(v, dict) and "legs" in v)
        self.assertEqual(total, 6, "no leg removed when dropping cannot move the share")


class TestReplacementRules(unittest.TestCase):
    def test_no_replacement_ships_short_never_pads(self):
        # Fixture in 6 slips, pool has NO other eligible verdict: every slip
        # holds the SAME filler fixture, so no replacement exists anywhere.
        # Each over-cap fixture loses one leg; slips ship short, the cap
        # does not invent a leg. (Both the hot fixture and the filler sit in
        # 6 slips, so two short-ships is the correct outcome.)
        hot = verdict("sr:match:100", score=90.0)
        filler = verdict("sr:match:200", score=60.0)
        cats = [("Slip %d" % i, [hot, filler]) for i in range(6)]
        slips = slip_dict(cats)
        new, rep = ec.rebalance(slips, [hot, filler])
        m = ec.measure(*ec.normalize_slips(new, [])[:1])
        self.assertLessEqual(m["max_fixture_slips"], 5)
        self.assertEqual(n_cats(new), 6, "no slip dropped")
        short = [v for v in new.values() if isinstance(v, dict) and len(v.get("legs", [])) == 1]
        self.assertEqual(len(short), 2, "one short-ship per over-cap fixture")
        self.assertTrue(any(s["replacement"] is None for s in rep["swaps"]))

    def test_under_candidate_never_selected(self):
        # An Under verdict with a huge score must never be swapped in.
        hot = verdict("sr:match:100", score=90.0)
        under = verdict("sr:match:999", market="Over/Under", family="totals",
                        outcome="Under 2.5", odds=1.90, score=99.0, raw_prob=90.0)
        good = verdict("sr:match:888", score=50.0)
        cats = [("Slip %d" % i, [hot, verdict("sr:match:%d" % (200 + i), score=60.0)])
                for i in range(6)]
        slips = slip_dict(cats)
        pool = [hot, under, good] + [verdict("sr:match:%d" % (200 + i), score=60.0)
                                     for i in range(6)]
        new, rep = ec.rebalance(slips, pool)
        for v in new.values():
            if isinstance(v, dict):
                for leg in v.get("legs", []):
                    self.assertNotEqual(leg.get("eventId"), "sr:match:999")

    def test_lone_leg_slip_never_emptied(self):
        # A fixture whose only holding slips are lone legs: the cap logs
        # CAP_UNRESOLVED and leaves the leg in place. (Family cap disabled
        # for this test via params so only the fixture violation fires.)
        hot = verdict("sr:match:100", score=90.0)
        cats = [("Slip %d" % i, [hot]) for i in range(6)]
        slips = slip_dict(cats)
        new, rep = ec.rebalance(slips, [hot], {"max_family_share": 1.0})
        self.assertEqual(len(rep["unresolved"]), 1)
        self.assertEqual(rep["unresolved"][0]["code"], "CAP_UNRESOLVED")
        total = sum(len(v["legs"]) for v in new.values() if isinstance(v, dict) and "legs" in v)
        self.assertEqual(total, 6, "no leg removed from a lone-leg slip")

    def test_three_odds_product_preserved(self):
        # A 3-odds slip at 3.00: a replacement must keep the product in
        # [2.75, 3.25] or the slip ships short.
        hot = verdict("sr:match:100", score=90.0, odds=1.50)
        a = verdict("sr:match:201", odds=1.40, score=80.0)
        b = verdict("sr:match:202", odds=1.43, score=79.0)  # 1.50*1.40*1.43 = 3.00
        bad = verdict("sr:match:777", odds=2.50, score=95.0)   # would blow the product out
        good = verdict("sr:match:778", odds=1.45, score=60.0)  # 1.40*1.43*1.45 = 2.90 ok
        cats = [("3 odds slip", [hot, a, b]),
                ("Slip 1", [hot]), ("Slip 2", [hot]), ("Slip 3", [hot]),
                ("Slip 4", [hot]), ("Slip 5", [hot])]
        slips = slip_dict(cats)
        pool = [hot, a, b, bad, good]
        new, rep = ec.rebalance(slips, pool)
        legs = new["3 odds slip"]["legs"]
        prod = 1.0
        for leg in legs:
            prod *= float(leg["odds"])
        self.assertTrue(2.75 <= prod <= 3.25, "3-odds product kept in range: %.2f" % prod)
        self.assertNotIn("sr:match:777", [l["eventId"] for l in legs])


class TestDeterminism(unittest.TestCase):
    def _board(self):
        hot = verdict("sr:match:100", score=90.0)
        pool = [hot]
        cats = []
        for i in range(7):
            pool.append(verdict("sr:match:%d" % (200 + i), score=60.0 + i))
            cats.append(("Slip %d" % i, [hot, pool[-1]]))
        for i in range(10):
            pool.append(verdict("sr:match:%d" % (300 + i), score=55.0 + i))
        return slip_dict(cats), pool

    def test_deterministic(self):
        slips, pool = self._board()
        _, rep1 = ec.rebalance(copy.deepcopy(slips), pool)
        _, rep2 = ec.rebalance(copy.deepcopy(slips), pool)
        self.assertEqual(rep1["swaps"], rep2["swaps"])

    def test_idempotent(self):
        slips, pool = self._board()
        new1, rep1 = ec.rebalance(copy.deepcopy(slips), pool)
        new2, rep2 = ec.rebalance(copy.deepcopy(new1), pool)
        self.assertEqual(rep2["swaps"], [], "second run makes no further swaps")
        self.assertEqual(new1, new2)


class TestShapes(unittest.TestCase):
    def test_envelope_shape_roundtrip(self):
        v = verdict("sr:match:100", score=90.0)
        slips = {"date": "2026-12-02", "run": "early_pass",
                 "slips": [{"name": "all_early", "display_name": "All early",
                            "legs": [leg_from(v)]}]}
        new, rep = ec.rebalance(slips, [v])
        self.assertEqual(new["date"], "2026-12-02")
        self.assertEqual(new["slips"][0]["name"], "all_early")
        self.assertEqual(len(new["slips"][0]["legs"]), 1)

    def test_string_leg_shape(self):
        v = verdict("sr:match:100", score=90.0)
        slips = [{"name": "Strongest 5", "legs": ["sr:match:100"]}]
        new, rep = ec.rebalance(slips, [v])
        self.assertEqual(new[0]["legs"][0]["eventId"], "sr:match:100")
        self.assertEqual(new[0]["legs"][0]["market"], "Home O/U")


@unittest.skipUnless(os.path.exists(os.path.join(RUN1, "slips_v6_corrected.json")),
                     "1 Dec corrected board not present")
class TestRegressionRealBoards(unittest.TestCase):
    def _load(self, sfile, vfile):
        with open(os.path.join(RUN1, sfile)) as fh:
            slips = json.load(fh)
        with open(os.path.join(RUN1, vfile)) as fh:
            verdicts = json.load(fh)
        if isinstance(verdicts, dict):
            verdicts = verdicts.get("verdicts", [])
        return slips, verdicts

    def test_corrected_top40_unchanged(self):
        # The 1 Dec corrected board (Top 40 HQS04D + Top 10 QV2EF0): the cap
        # must NOT bind — AH 35% in the Top 40, max fixture in 2 slips.
        slips, verdicts = self._load("slips_v6_corrected.json", "verdicts_v6_corrected.json")
        new, rep = ec.rebalance(copy.deepcopy(slips), verdicts)
        self.assertEqual(rep["swaps"], [], "corrected board is already within the cap")
        self.assertEqual(rep["before"]["max_fixture_slips"], 2)
        self.assertEqual(rep["after"]["max_fixture_slips"], 2)
        top40 = new["top_40"]["legs"]
        fams = {}
        for leg in top40:
            fams[leg.get("market_family")] = fams.get(leg.get("market_family"), 0) + 1
        self.assertEqual(fams.get("asian_handicap"), 14, "Top 40 AH 14/40 = 35%")
        self.assertEqual(len(top40), 40)
        self.assertEqual(new, slips, "byte-identical board in, byte-identical board out")

    def test_v2_full_board_fixture_cap(self):
        # The delivered v2 board (22 categories, 318 legs): the top fixture
        # sat in 9 slips — but ALL 9 of its legs are Under-direction
        # selections (v2 predates rule 17), and string-leg resolution now
        # refuses to promote an Under verdict into a leg, so those 106
        # Under legs drop at normalisation with CAP_UNRESOLVED_LEG notes
        # and the measured top fixture is 7 slips. The cap must bring it
        # to <= 5 without dropping a slip.
        slips, verdicts = self._load("slips.json", "verdicts.json")
        new, rep = ec.rebalance(copy.deepcopy(slips), verdicts)
        under_notes = [n for n in rep["notes"] if n["code"] == "CAP_UNRESOLVED_LEG"]
        self.assertEqual(len(under_notes), 106, "v2's Under legs drop at normalisation")
        self.assertEqual(rep["before"]["max_fixture_slips"], 7)
        self.assertLessEqual(rep["after"]["max_fixture_slips"], 5)
        self.assertEqual(len(new["slips"]), 22, "all 22 categories survive")
        total_raw = sum(len(c.get("legs", [])) for c in slips["slips"])
        total_after = sum(len(c.get("legs", [])) for c in new["slips"])
        # Legs leave via the Under-drop at normalisation (106) and via
        # no-replacement short-shipping (short): nothing else may vanish.
        short = sum(1 for s in rep["swaps"] if s["replacement"] is None)
        self.assertEqual(total_raw - total_after, 106 + short)

    def test_v3_board_fixture_cap(self):
        # The v3 board (22 categories, 237 legs, 61 fixtures): max 11 -> <= 5.
        slips, verdicts = self._load("slips_v3.json", "verdicts_v3.json")
        new, rep = ec.rebalance(copy.deepcopy(slips), verdicts)
        self.assertEqual(rep["before"]["max_fixture_slips"], 11)
        self.assertLessEqual(rep["after"]["max_fixture_slips"], 5)
        self.assertEqual(len(new["slips"]), 22)


class TestLongshotBan(unittest.TestCase):
    def _anchor(self, hot):
        return [{"key": "Strongest 5", "name": "Strongest 5", "legs": [hot]}]

    def test_longshot_candidate_skipped_in_anchor_slip(self):
        # Plan §15: implied < 30% can never anchor a slip. The longshot
        # has the top score (99) but implied_prob 20.0 (percent scale, as
        # the board stores it); the eligible candidate (35.0) must win.
        hot = leg_from(verdict("sr:match:100", score=90.0))
        longshot = leg_from(verdict("sr:match:777", odds=5.0, score=99.0,
                                    implied_prob=20.0))
        eligible = leg_from(verdict("sr:match:778", odds=1.5, score=50.0,
                                    implied_prob=35.0))
        repl = ec.best_replacement(self._anchor(hot), 0, hot,
                                   [longshot, eligible], dict(ec.DEFAULT_PARAMS))
        self.assertIsNotNone(repl)
        self.assertEqual(repl["eventId"], "sr:match:778")

    def test_longshot_ban_via_odds_fallback(self):
        # No recorded implied_prob: the fallback is 1/odds (fraction).
        # Odds 5.0 -> implied 0.20 < 0.30 -> banned.
        hot = leg_from(verdict("sr:match:100", score=90.0))
        longshot = leg_from(verdict("sr:match:777", odds=5.0, score=99.0))
        eligible = leg_from(verdict("sr:match:778", odds=1.5, score=50.0))
        repl = ec.best_replacement(self._anchor(hot), 0, hot,
                                   [longshot, eligible], dict(ec.DEFAULT_PARAMS))
        self.assertIsNotNone(repl)
        self.assertEqual(repl["eventId"], "sr:match:778")

    def test_implied_exactly_30_is_allowed(self):
        # The ban is ip < 0.30; exactly 30% is allowed.
        hot = leg_from(verdict("sr:match:100", score=90.0))
        edge = leg_from(verdict("sr:match:777", odds=3.33, score=99.0,
                                implied_prob=30.0))
        repl = ec.best_replacement(self._anchor(hot), 0, hot,
                                   [edge], dict(ec.DEFAULT_PARAMS))
        self.assertIsNotNone(repl)
        self.assertEqual(repl["eventId"], "sr:match:777")

    def test_longshot_ban_does_not_apply_outside_anchors(self):
        # The ban is anchor-only: the same longshot IS eligible for a
        # non-anchor slip.
        hot = leg_from(verdict("sr:match:100", score=90.0))
        cats = [{"key": "Slip 0", "name": "Slip 0", "legs": [hot]}]
        longshot = leg_from(verdict("sr:match:777", odds=5.0, score=99.0,
                                    implied_prob=20.0))
        repl = ec.best_replacement(cats, 0, hot, [longshot], dict(ec.DEFAULT_PARAMS))
        self.assertIsNotNone(repl)
        self.assertEqual(repl["eventId"], "sr:match:777")


class TestCategoryPredicates(unittest.TestCase):
    def test_time_window_excludes_out_of_window_candidate(self):
        hot = leg_from(verdict("sr:match:100", score=90.0))
        cats = [{"key": "Morning", "name": "Morning", "legs": [hot]}]
        night = leg_from(verdict("sr:match:777", score=99.0,
                                 kickoff="2026-12-01 20:45:00+01:00"))
        morning = leg_from(verdict("sr:match:778", score=50.0,
                                   kickoff="2026-12-01 09:00:00+01:00"))
        repl = ec.best_replacement(cats, 0, hot, [night, morning],
                                   dict(ec.DEFAULT_PARAMS))
        self.assertIsNotNone(repl)
        self.assertEqual(repl["eventId"], "sr:match:778")

    def test_window_boundary_1400_is_afternoon(self):
        self.assertFalse(ec._in_window(14, (0, 14)))
        self.assertTrue(ec._in_window(14, (14, 18)))
        self.assertFalse(ec._in_window(6, (0, 6)))
        self.assertTrue(ec._in_window(0, (0, 6)))

    def test_max_suffix_stripped_from_category_name(self):
        # Boards name the slip "Value acca, max 10"; it is the §14 Value
        # acca (anchor, edge-ranked), not an unknown category.
        self.assertEqual(ec._norm_name("Value acca, max 10"), "value acca")
        fams, win, ranking, is_anchor, _, known = ec.category_rule("Value acca, max 10")
        self.assertTrue(known)
        self.assertTrue(is_anchor)
        self.assertEqual(ranking, "edge")

    def test_edge_ranking_for_best_value_5(self):
        hot = leg_from(verdict("sr:match:100", score=90.0))
        cats = [{"key": "Best value 5", "name": "Best value 5", "legs": [hot]}]
        high_score = leg_from(verdict("sr:match:777", score=99.0, edge=1.0))
        high_edge = leg_from(verdict("sr:match:778", score=50.0, edge=9.0))
        repl = ec.best_replacement(cats, 0, hot, [high_score, high_edge],
                                   dict(ec.DEFAULT_PARAMS))
        self.assertIsNotNone(repl)
        self.assertEqual(repl["eventId"], "sr:match:778")


class TestProjectedOk(unittest.TestCase):
    def test_replacement_at_fixture_cap_is_skipped(self):
        # Hot fixture in 6 slips; top-scored pool candidate A already sits
        # in 5 slips (at the cap); second-best B is free. The swap must
        # pick B, never A.
        hot = verdict("sr:match:100", score=90.0)
        a = verdict("sr:match:900", score=99.0)
        b = verdict("sr:match:901", score=50.0)
        cats, pool = [], [hot, a, b]
        for i in range(6):
            filler = verdict("sr:match:%d" % (200 + i), score=40.0)
            pool.append(filler)
            cats.append(("Slip %d" % i, [hot, filler]))
        for i in range(5):
            cats.append(("Cap Slip %d" % i, [a]))
        new, rep = ec.rebalance(slip_dict(cats), pool, {"max_family_share": 1.0})
        self.assertNotIn("sr:match:900",
                         [s["replacement"]["eventId"] for s in rep["swaps"] if s["replacement"]])
        m = ec.measure(*ec.normalize_slips(new, pool)[:1])
        self.assertLessEqual(m["max_fixture_slips"], 5)
        self.assertEqual(m["per_fixture_slips"]["sr:match:900"], 5)

    def test_projected_family_share_uses_family_bearing_denominator(self):
        # 3 totals + 1 corners + 6 family-less legs: measured top share is
        # 75% (3 of 4 family legs). Swapping the corners leg for a totals
        # leg would take the measured share to 100% — the old code approved
        # it (its denominator counted all 10 legs: 4/10 = 40% <= cap).
        legs = [leg_from(verdict("sr:match:%d" % (100 + i), market="Over/Under",
                                 family="totals", outcome="Over 2.5", score=60.0))
                for i in range(3)]
        legs.append(leg_from(verdict("sr:match:200", market="Home Team Total Corners",
                                     family="corners", outcome="Over 3.5", score=60.0)))
        for i in range(6):
            legs.append(leg_from(verdict("sr:match:%d" % (300 + i),
                                         market="Mystery Market", family=None, score=60.0)))
        # Known diversified name (Night is a §14 time slip): under K2 an
        # unknown "Slip 0" would be out of the family scope and the measured
        # share would be 0, not 0.75.
        cats = [{"key": "Night", "name": "Night", "legs": legs}]
        self.assertEqual(ec.measure(cats)["max_family_share"], 0.75)
        repl = leg_from(verdict("sr:match:400", market="Over/Under",
                                family="totals", outcome="Over 2.5", score=60.0))
        self.assertFalse(ec._projected_ok(cats, 0, legs[3], repl, dict(ec.DEFAULT_PARAMS)))


class TestInputErrors(unittest.TestCase):
    def test_unrecognised_shape_reports_not_throws(self):
        new, rep = ec.rebalance("junk-shape", [])
        self.assertEqual(new, "junk-shape")
        self.assertTrue(any(n["code"] == "CAP_INPUT_ERROR" for n in rep["notes"]))
        self.assertIn("summary", rep)

    def test_unresolvable_string_leg_dropped_and_noted(self):
        slips = [{"name": "Strongest 5", "legs": ["sr:match:missing"]}]
        new, rep = ec.rebalance(slips, [])
        self.assertEqual(new[0]["legs"], [])
        self.assertTrue(any(n["code"] == "CAP_UNRESOLVED_LEG" for n in rep["notes"]))

    def test_non_list_verdicts_reports_not_throws(self):
        v = verdict("sr:match:100", score=90.0)
        slips = slip_dict([("Strongest 5", [v])])
        new, rep = ec.rebalance(slips, 5)
        self.assertEqual(new, slips)
        self.assertTrue(any(n["code"] == "CAP_INPUT_ERROR" for n in rep["notes"]))

    def test_bad_params_raise(self):
        with self.assertRaises(ValueError):
            ec._coerce_params({"max_slips_per_fixture": 0})
        with self.assertRaises(ValueError):
            ec._coerce_params({"max_family_share": 1.5})
        with self.assertRaises(ValueError):
            ec._coerce_params({"three_odds_range": [2.75]})
        with self.assertRaises(ValueError):
            ec._coerce_params({"three_odds_range": [3.25, 2.75]})
        with self.assertRaises(ValueError):
            ec._coerce_params({"anchor_longshot_min_implied": 1.5})

    def test_empty_boards_are_noops(self):
        new, rep = ec.rebalance({}, [])
        self.assertEqual(new, {})
        self.assertEqual(rep["swaps"], [])
        self.assertEqual(rep["after"]["total_legs"], 0)
        new, rep = ec.rebalance([], [])
        self.assertEqual(new, [])
        self.assertEqual(rep["after"]["max_family_share"], 0.0)
        m = ec.measure([])
        self.assertEqual(m["total_legs"], 0)
        self.assertEqual(m["max_fixture_slips"], 0)


class TestDropOk(unittest.TestCase):
    def _three_odds(self):
        legs = [leg_from(verdict("sr:match:100", odds=1.50)),
                leg_from(verdict("sr:match:201", odds=1.40)),
                leg_from(verdict("sr:match:202", odds=1.43))]
        return {"name": "3 odds slip", "legs": legs}

    def test_three_odds_drop_refused_when_product_breaks(self):
        cat = self._three_odds()
        # Dropping the 1.50 leg leaves 1.40*1.43 = 2.00, out of [2.75, 3.25].
        self.assertFalse(ec._drop_ok(cat, cat["legs"][0], dict(ec.DEFAULT_PARAMS)))

    def test_plain_drop_allowed(self):
        legs = [leg_from(verdict("sr:match:100")), leg_from(verdict("sr:match:201"))]
        cat = {"name": "Slip 0", "legs": legs}
        self.assertTrue(ec._drop_ok(cat, legs[0], dict(ec.DEFAULT_PARAMS)))

    def test_bad_odds_candidate_never_returned(self):
        # A candidate with non-numeric odds must never be the replacement,
        # even with the top score — the old if/elif returned it.
        cat = self._three_odds()
        cats = [dict(cat, key="3 odds slip")]
        bad = leg_from(verdict("sr:match:999", odds="not-a-number", score=99.0))
        repl = ec.best_replacement(cats, 0, cats[0]["legs"][0], [bad],
                                   dict(ec.DEFAULT_PARAMS))
        self.assertIsNone(repl)
        good = leg_from(verdict("sr:match:778", odds=1.45, score=60.0))
        repl = ec.best_replacement(cats, 0, cats[0]["legs"][0], [bad, good],
                                   dict(ec.DEFAULT_PARAMS))
        self.assertIsNotNone(repl)
        self.assertEqual(repl["eventId"], "sr:match:778")


# Parity reference is the LIVE C1 module (landed 2 Dec 2026). Do NOT
# import the staged C1 copy: it predates the infer_family landing fix,
# and inserted at sys.path[0] at import time it shadowed the live module
# for every test module imported after this one — which broke
# test_goat_verifier's TestUnderDirectionGoalsForm tests in the full
# suite (2 Dec 2026, 2 failures). The live dir is already on sys.path
# (STAGING insert at the top of this file).
try:
    from engine import goat_verifier_rederive as _rv
    HAS_C1 = True
except Exception:
    _rv = None
    HAS_C1 = False


@unittest.skipUnless(HAS_C1, "C1 staged build not present")
class TestVendoredParity(unittest.TestCase):
    def test_infer_family_matches_c1(self):
        markets = ["DC", "Double Chance", "Home DC", "DC Home", "Home O/U",
                   "Draw No Bet", "Handicap", "1X2", "BTTS", "Goal Bounds",
                   "Asian Total", "Home Team Total Corners", "To Qualify",
                   "Win Either Half", "1X2 and Total", "Result and Total",
                   # Goals-form markets (live C1 landing fix, 2 Dec 2026).
                   "Over 2.5 Goals", "Under 2.5 Goals"]
        for m in markets:
            self.assertEqual(ec.infer_family(m), _rv.infer_family(m), m)

    def test_is_under_direction_matches_c1(self):
        cases = [("totals", "Over/Under", "Under 2.5"),
                 ("totals", "Over/Under", "Over 2.5"),
                 ("btts", "BTTS", "No"),
                 ("btts", "BTTS", "Yes"),
                 ("corners", "Home Team Total Corners", "Over 3.5"),
                 ("corners", "Home Team Total Corners", "Under 3.5"),
                 ("team_totals", "Home O/U", "Under 1.5"),
                 ("", "Goal Bounds", "0-1"),
                 ("", "Goal Bounds", "2-3"),
                 # Goals-form markets with no family recorded (live C1 fix).
                 (None, "Under 2.5 Goals", "Under"),
                 (None, "Over 2.5 Goals", "Over"),
                 ("totals", "Under 2.5 Goals", "Under")]
        for fam, mkt, out in cases:
            self.assertEqual(ec.is_under_direction(fam, mkt, out),
                             _rv.is_under_direction(fam, mkt, out),
                             (fam, mkt, out))


class TestCLI(unittest.TestCase):
    def _write(self, d, name, obj):
        p = os.path.join(d, name)
        with open(p, "w") as fh:
            json.dump(obj, fh)
        return p

    def test_cli_happy_path_writes_outputs(self):
        import tempfile
        v = verdict("sr:match:100", score=90.0)
        with tempfile.TemporaryDirectory() as d:
            sp = self._write(d, "slips.json", slip_dict([("Strongest 5", [v])]))
            vp = self._write(d, "verdicts.json", [v])
            op, rp = os.path.join(d, "out.json"), os.path.join(d, "rep.json")
            self.assertEqual(ec.main(["exposure_cap.py", sp, vp,
                                      "--out", op, "--report", rp]), 0)
            self.assertTrue(os.path.exists(op) and os.path.exists(rp))
            with open(rp) as fh:
                rep = json.load(fh)
            self.assertIn("summary", rep)
            self.assertEqual(rep["params"]["max_slips_per_fixture"], 5)

    def test_cli_input_error_exits_2_but_still_writes(self):
        # K1 (coordinator decision, 2 Dec 2026): a CAP_INPUT_ERROR is a
        # loud failure (exit 2) — the board is returned unchanged and the
        # report notes it, but the exit code stops the pipeline.
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            sp = self._write(d, "slips.json", "junk-shape")
            vp = self._write(d, "verdicts.json", [])
            op, rp = os.path.join(d, "out.json"), os.path.join(d, "rep.json")
            self.assertEqual(ec.main(["exposure_cap.py", sp, vp,
                                      "--out", op, "--report", rp]), 2)
            self.assertTrue(os.path.exists(op) and os.path.exists(rp))
            with open(op) as fh:
                self.assertEqual(json.load(fh), "junk-shape")
            with open(rp) as fh:
                rep = json.load(fh)
            self.assertTrue(any(n["code"] == "CAP_INPUT_ERROR"
                                for n in rep["notes"]))
            # Atomic write leaves no temp files behind.
            leftovers = [f for f in os.listdir(d) if f.startswith(".exposure_cap_")]
            self.assertEqual(leftovers, [])

    def test_cli_no_args_returns_2(self):
        self.assertEqual(ec.main(["exposure_cap.py"]), 2)

    def test_cli_unknown_flag_returns_2(self):
        import tempfile
        v = verdict("sr:match:100", score=90.0)
        with tempfile.TemporaryDirectory() as d:
            sp = self._write(d, "slips.json", slip_dict([("Strongest 5", [v])]))
            vp = self._write(d, "verdicts.json", [v])
            self.assertEqual(ec.main(["exposure_cap.py", sp, vp, "--bogus"]), 2)

    def test_cli_malformed_json_returns_2(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            sp = os.path.join(d, "slips.json")
            with open(sp, "w") as fh:
                fh.write("{not json")
            vp = self._write(d, "verdicts.json", [])
            self.assertEqual(ec.main(["exposure_cap.py", sp, vp]), 2)

    def test_cli_nan_json_returns_2(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            sp = os.path.join(d, "slips.json")
            with open(sp, "w") as fh:
                fh.write('{"x": NaN}')
            vp = self._write(d, "verdicts.json", [])
            self.assertEqual(ec.main(["exposure_cap.py", sp, vp]), 2)

    def test_cli_bad_params_returns_2(self):
        import tempfile
        v = verdict("sr:match:100", score=90.0)
        with tempfile.TemporaryDirectory() as d:
            sp = self._write(d, "slips.json", slip_dict([("Strongest 5", [v])]))
            vp = self._write(d, "verdicts.json", [v])
            for bad in ({"max_slips_per_fixture": 0},
                        {"max_family_share": 1.5},
                        {"three_odds_range": [2.75]},
                        {"anchor_longshot_min_implied": 1.5}):
                pp = self._write(d, "params.json", bad)
                self.assertEqual(ec.main(["exposure_cap.py", sp, vp, "--params", pp]), 2)

    def test_cli_out_must_not_clobber_inputs(self):
        import tempfile
        v = verdict("sr:match:100", score=90.0)
        with tempfile.TemporaryDirectory() as d:
            sp = self._write(d, "slips.json", slip_dict([("Strongest 5", [v])]))
            vp = self._write(d, "verdicts.json", [v])
            op = os.path.join(d, "out.json")
            # --out equal to the slips file: refused.
            self.assertEqual(ec.main(["exposure_cap.py", sp, vp, "--out", sp]), 2)
            # --out equal to --report: refused.
            self.assertEqual(ec.main(["exposure_cap.py", sp, vp,
                                      "--out", op, "--report", op]), 2)
            with open(sp) as fh:
                self.assertEqual(json.load(fh)["Strongest 5"]["legs"][0]["eventId"],
                                 "sr:match:100")


class TestDuplicateCategoryNames(unittest.TestCase):
    def test_duplicate_names_keep_their_own_legs(self):
        # Two list entries both named "dup": the old by-name denormalise
        # overwrote the first entry's legs with the second's.
        v1 = verdict("sr:match:100", score=90.0)
        v2 = verdict("sr:match:200", score=80.0)
        slips = [{"name": "dup", "legs": [leg_from(v1)]},
                 {"name": "dup", "legs": [leg_from(v2)]}]
        new, rep = ec.rebalance(slips, [v1, v2])
        self.assertEqual(new[0]["legs"][0]["eventId"], "sr:match:100")
        self.assertEqual(new[1]["legs"][0]["eventId"], "sr:match:200")


class TestUnknownCategory(unittest.TestCase):
    def test_unknown_category_is_logged(self):
        v = verdict("sr:match:100", score=90.0)
        slips = slip_dict([("Totally New Slip", [v])])
        _, rep = ec.rebalance(slips, [v])
        notes = [n for n in rep["notes"] if n["code"] == "CAP_UNKNOWN_CATEGORY"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["category"], "Totally New Slip")

    def test_unknown_category_is_anchor_protected_and_out_of_family_scope(self):
        # K2 (coordinator decision, 2 Dec 2026): an unknown category is
        # protected like an anchor slip and excluded from the family-share
        # scope until a human classifies it. The unknown slip carries the
        # LOWEST-score leg here, so under the old "first in removal order"
        # behaviour it would lose the hot fixture first; under K2 the swap
        # must come from a known non-anchor slip instead.
        hot = verdict("sr:match:100", score=10.0)
        cold = verdict("sr:match:200", score=60.0)
        slips = slip_dict([
            ("Night", [verdict("sr:match:100", score=90.0)]),
            ("Goals", [verdict("sr:match:100", score=80.0)]),
            ("Corners", [verdict("sr:match:100", score=70.0)]),
            ("BTTS", [verdict("sr:match:100", score=60.0)]),
            ("Team Goals", [verdict("sr:match:100", score=50.0)]),
            ("Totally New Slip", [hot]),
        ])
        new, rep = ec.rebalance(slips, [hot, cold])
        self.assertEqual(
            [l["eventId"] for l in new["Totally New Slip"]["legs"]],
            ["sr:match:100"])
        hot_slips = sum(
            1 for name in new
            if name != "date" and name != "version"
            and any(l["eventId"] == "sr:match:100"
                    for l in new[name]["legs"]))
        self.assertEqual(hot_slips, 5)
        # And the family scope ignores the unknown slip entirely.
        cats, _, _ = ec.normalize_slips(
            slip_dict([("Totally New Slip", [hot])]), [hot])
        self.assertEqual(ec.measure(cats)["family_scope_legs"], 0)


class TestStaleAggregates(unittest.TestCase):
    def test_changed_legs_refresh_aggregates_and_drop_code(self):
        # A slip carrying a booked code and stored aggregates whose legs
        # change: the code must go (it describes different legs) and the
        # aggregates are recomputed from the legs now in the slip.
        l1 = leg_from(verdict("sr:match:100", odds=1.50, raw_prob=75.0))
        l2 = leg_from(verdict("sr:match:201", odds=1.40, raw_prob=75.0))
        l3 = leg_from(verdict("sr:match:202", odds=1.43, raw_prob=80.0))
        slips = {"Slip 0": {"legs": [l1, l2], "combined_odds": 2.10,
                            "hit_rate": 0.5625, "code": "OLDCODE"}}
        cats, shape, _ = ec.normalize_slips(slips, [])
        cats[0]["legs"] = [l1, l3]
        notes = []
        out = ec.denormalize_slips(cats, shape, slips, notes)
        self.assertNotIn("code", out["Slip 0"])
        self.assertEqual(out["Slip 0"]["combined_odds"], 2.15)
        self.assertEqual(out["Slip 0"]["hit_rate"], 0.6)
        self.assertTrue(any(n["code"] == "CAP_STALE_CODE" for n in notes))

    def test_unchanged_legs_keep_code_and_aggregates(self):
        l1 = leg_from(verdict("sr:match:100", odds=1.50, raw_prob=75.0))
        l2 = leg_from(verdict("sr:match:201", odds=1.40, raw_prob=75.0))
        slips = {"Slip 0": {"legs": [l1, l2], "combined_odds": 2.10,
                            "hit_rate": 0.5625, "code": "KEEPME"}}
        cats, shape, _ = ec.normalize_slips(slips, [])
        notes = []
        out = ec.denormalize_slips(cats, shape, slips, notes)
        self.assertEqual(out["Slip 0"]["code"], "KEEPME")
        self.assertEqual(out["Slip 0"]["combined_odds"], 2.10)
        self.assertEqual(notes, [])


class TestKickoffParsing(unittest.TestCase):
    def test_iso_t_separator_accepted(self):
        self.assertEqual(ec._kickoff_hour("2026-12-01T15:00:00+01:00"), 15)
        self.assertEqual(ec._kickoff_hour("2026-12-01 15:00:00+01:00"), 15)
        self.assertIsNone(ec._kickoff_hour("garbage"))
        self.assertIsNone(ec._kickoff_hour(None))


class TestFixturePassContinues(unittest.TestCase):
    def test_unfixable_offender_does_not_block_fixable_ones(self):
        # eA in 6 lone-leg slips: no replacement exists (pool holds only
        # eA/eB, both at the cap elsewhere) and no drop is safe. eB in 6
        # two-leg slips: fixable by dropping. The old code logged eA and
        # broke, leaving eB at 6 too.
        eA = verdict("sr:match:100", score=90.0)
        eB = verdict("sr:match:200", score=90.0)
        cats = [("Slip A%d" % i, [eA]) for i in range(6)]
        for i in range(6):
            filler = verdict("sr:match:%d" % (300 + i), score=60.0)
            cats.append(("Slip B%d" % i, [eB, filler]))
        slips = slip_dict(cats)
        new, rep = ec.rebalance(slips, [eA, eB], {"max_family_share": 1.0})
        self.assertEqual(len(rep["unresolved"]), 1)
        self.assertEqual(rep["unresolved"][0]["eventId"], "sr:match:100")
        m = ec.measure(*ec.normalize_slips(new, [eA, eB])[:1])
        self.assertEqual(m["per_fixture_slips"]["sr:match:100"], 6)
        self.assertEqual(m["per_fixture_slips"]["sr:match:200"], 5)
        total = sum(len(v["legs"]) for v in new.values()
                    if isinstance(v, dict) and "legs" in v)
        self.assertEqual(total, 17)


class TestStringLegUnderDrop(unittest.TestCase):
    def test_string_leg_under_and_nobet_drop_with_notes(self):
        over = verdict("sr:match:100", market="Over/Under", family="totals",
                       outcome="Over 2.5", score=90.0)
        under = verdict("sr:match:200", market="Over/Under", family="totals",
                        outcome="Under 2.5", score=90.0)
        nobet = verdict("sr:match:300", market="Over/Under", family="totals",
                        outcome="Over 2.5", score=90.0, verdict="NO_BET")
        slips = [{"name": "Strongest 5",
                  "legs": ["sr:match:100", "sr:match:200", "sr:match:300"]}]
        new, rep = ec.rebalance(slips, [over, under, nobet])
        self.assertEqual([l["eventId"] for l in new[0]["legs"]], ["sr:match:100"])
        notes = [n for n in rep["notes"] if n["code"] == "CAP_UNRESOLVED_LEG"]
        self.assertEqual(len(notes), 2)
        self.assertEqual({n["eventId"] for n in notes},
                         {"sr:match:200", "sr:match:300"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
