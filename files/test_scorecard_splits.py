#!/usr/bin/env python3
"""Tests for the Nightly Scorecard scorer splits + rolling reader (Slice A).

Run from this directory:
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest test_scorecard_splits -v
The staged scoring.py needs its live sibling modules (grading, clv,
panel, ...), so the live files dir must be on sys.path AFTER this dir;
that is arranged below (staging dir first, live dir second).
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if LIVE not in sys.path:
    sys.path.append(LIVE)

import rolling as rolling_mod
import scoring as scoring_mod
import build_scorecard as builder_mod

RUNS_ROOT = "/home/hatch/workspace/daily-runs"
DEC4 = os.path.join(RUNS_ROOT, "2026-12-04", "scores.json")
PROOF_DEC4 = ("/home/hatch/workspace/scratch/nightly-scorecard-2026-12-05"
              "/proof/2026-12-04")


def make_pick(league="Premier League", grade="W", profit=0.5, confidence=65.0,
              home="Home FC", away="Away FC", odds=1.5):
    return {"eventId": "sr:match:test-%s-%s" % (league, grade),
            "home": home, "away": away, "league": league,
            "market": "Match Result", "market_family": "1x2",
            "outcome": "Home", "odds": odds, "confidence": confidence,
            "grade": {"outcome": grade, "outcome_word": None,
                      "profit_fraction": None, "profit_units": profit,
                      "reason": None},
            "clv": {"clv": "not_available", "reason": "test"},
            "pivoted": False, "thin_data": False}


def load_dec4_picks():
    with open(DEC4) as f:
        return json.load(f)["picks"]


class TestLeagueSplit(unittest.TestCase):
    def test_ranked_rule_and_sort(self):
        rows = ([make_pick("League A", "W", 0.5) for _ in range(3)]
                + [make_pick("League A", "L", -1.0)]
                + [make_pick("League B", "W", 0.2) for _ in range(2)]
                + [make_pick("League C", "L", -1.0)])
        out = scoring_mod.by_league_split(rows)
        by_name = {r["league"]: r for r in out}
        self.assertTrue(by_name["League A"]["ranked"])   # 4 graded
        self.assertFalse(by_name["League B"]["ranked"])  # 2 graded
        self.assertFalse(by_name["League C"]["ranked"])  # 1 graded
        self.assertEqual(by_name["League A"]["n_graded"], 4)
        self.assertEqual(by_name["League A"]["n_win"], 3)
        self.assertEqual(by_name["League A"]["n_loss"], 1)
        self.assertAlmostEqual(by_name["League A"]["hit_rate"], 0.75)
        self.assertAlmostEqual(by_name["League A"]["profit_units"], 0.5)
        # Ranked rows come first, then the unranked group.
        self.assertEqual(out[0]["league"], "League A")
        self.assertEqual([r["league"] for r in out[1:]], ["League B", "League C"])

    def test_sort_by_hit_rate_then_n(self):
        rows = ([make_pick("Low", "W", 0.1), make_pick("Low", "L", -1.0)]
                + [make_pick("High", "W", 0.1) for _ in range(3)]
                + [make_pick("Mid", "W", 0.1) for _ in range(2)]
                + [make_pick("Mid", "L", -1.0)])
        # Low: 2 graded -> unranked; High: 3W hit 1.0; Mid: 3 graded hit .667
        out = scoring_mod.by_league_split(rows)
        self.assertEqual([r["league"] for r in out], ["High", "Mid", "Low"])

    def test_unknown_league(self):
        rows = [make_pick(None, "W", 0.5)]
        out = scoring_mod.by_league_split(rows)
        self.assertEqual(out[0]["league"], "unknown")
        self.assertFalse(out[0]["ranked"])


class TestAgeGroupClassifier(unittest.TestCase):
    # Real league names from the 4 Dec board.
    CASES = [
        ("Premier League", "Home FC", "Away FC", "Senior"),
        ("LaLiga", "Alaves", "Espanyol", "Senior"),
        ("U19 Premier League", "Arsenal", "Chelsea", "Youth/Reserve"),
        ("U19 PAF Ligi", "HJK", "KuPS", "Youth/Reserve"),
        ("U19 Division de Honor Juvenil", "Real Madrid", "Barcelona", "Youth/Reserve"),
        ("U19 Super League", "Team A", "Team B", "Youth/Reserve"),
        ("Primera LPF, Reserves", "River", "Boca", "Youth/Reserve"),
        ("U23 Pro League", "Team A", "Team B", "Youth/Reserve"),
        ("U19 European Championship, Women, Qualification", "England", "France", "Women"),
        ("U23 Friendly Games, Women", "USA", "Japan", "Women"),
        ("Int. Friendly Games W", "Nigeria", "Ghana", "Women"),
        ("Premier League Cup", "Team A", "Team B", "Senior"),  # no marker: stays Senior
    ]

    def test_real_league_names(self):
        for league, home, away, expected in self.CASES:
            with self.subTest(league=league):
                got = scoring_mod.classify_age_group(
                    {"league": league, "home": home, "away": away})
                self.assertEqual(got, expected)

    def test_team_name_markers(self):
        # Team-name markers count when the league carries none.
        self.assertEqual(scoring_mod.classify_age_group(
            {"league": "Premier League", "home": "Arsenal U21", "away": "Chelsea"}),
            "Youth/Reserve")
        self.assertEqual(scoring_mod.classify_age_group(
            {"league": "Regionalliga West", "home": "Bayern II", "away": "Dortmund II"}),
            "Youth/Reserve")
        self.assertEqual(scoring_mod.classify_age_group(
            {"league": "Premier League", "home": "Arsenal Women", "away": "Chelsea"}),
            "Women")

    def test_women_beats_youth(self):
        # A women's youth competition counts as Women (pipeline level
        # tag and story_selector both check women first).
        self.assertEqual(scoring_mod.classify_age_group(
            {"league": "U19 European Championship, Women, Qualification",
             "home": "A", "away": "B"}), "Women")

    def test_age_group_split_always_three_rows(self):
        rows = [make_pick("Premier League", "W", 0.5)]
        out = scoring_mod.by_age_group_split(rows)
        self.assertEqual([r["group"] for r in out],
                         ["Senior", "Youth/Reserve", "Women"])
        self.assertEqual(out[0]["n_graded"], 1)
        self.assertEqual(out[1]["n"], 0)
        self.assertIsNone(out[1]["hit_rate"])
        self.assertEqual(out[2]["n"], 0)


class TestConfidenceBands(unittest.TestCase):
    def test_band_edges(self):
        self.assertEqual(scoring_mod.confidence_band(40.0), "40-50%")
        self.assertEqual(scoring_mod.confidence_band(49.9), "40-50%")
        self.assertEqual(scoring_mod.confidence_band(50.0), "50-60%")
        self.assertEqual(scoring_mod.confidence_band(80.0), "80-90%")
        self.assertEqual(scoring_mod.confidence_band(82.0), "80-90%")
        self.assertEqual(scoring_mod.confidence_band(100.0), "90-100%")
        self.assertEqual(scoring_mod.confidence_band(None), "unknown")

    def test_fraction_scale(self):
        self.assertEqual(scoring_mod.confidence_band(0.65, fraction_scale=True), "60-70%")
        self.assertEqual(scoring_mod.confidence_band(0.05, fraction_scale=True), "0-10%")
        rows = [make_pick(confidence=0.65), make_pick(confidence=0.82)]
        out = scoring_mod.by_confidence_band_split(rows)
        self.assertEqual([r["band"] for r in out], ["60-70%", "80-90%"])

    def test_band_midpoint_diagnostic_and_gap(self):
        rows = ([make_pick(confidence=65.0, grade="W", profit=0.5) for _ in range(3)]
                + [make_pick(confidence=65.0, grade="L", profit=-1.0)])
        out = scoring_mod.by_confidence_band_split(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["band"], "60-70%")
        self.assertEqual(out[0]["band_midpoint_fraction"], 0.65)
        self.assertAlmostEqual(out[0]["hit_rate"], 0.75)
        self.assertAlmostEqual(out[0]["band_midpoint_gap"], 0.10)

    def test_unknown_band_for_missing_confidence(self):
        rows = [make_pick(confidence=None, grade="W", profit=0.5),
                make_pick(confidence=65.0, grade="W", profit=0.5)]
        out = scoring_mod.by_confidence_band_split(rows)
        by_band = {r["band"]: r for r in out}
        self.assertIsNone(by_band["unknown"]["band_midpoint_fraction"])
        self.assertIsNone(by_band["unknown"]["band_midpoint_gap"])
        self.assertEqual(by_band["unknown"]["n"], 1)


class TestRollingReader(unittest.TestCase):
    def _write_day(self, root, day, overall, picks=None, raw=None):
        d = os.path.join(root, day)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "scores.json"), "w") as f:
            if raw is not None:
                f.write(raw)
            else:
                json.dump({"date": day, "summary": {"overall": overall},
                           "picks": picks or []}, f)

    def test_skips_target_day_missing_and_corrupt(self):
        with tempfile.TemporaryDirectory() as root:
            # Two good days before the target, one corrupt, one missing.
            self._write_day(root, "2026-12-01",
                            {"n": 10, "n_graded": 10, "n_win": 6, "n_loss": 4,
                             "n_push": 0, "hit_rate": 0.6, "profit_units": 1.0,
                             "roi": 0.1},
                            picks=[{"grade": {"outcome": "W", "profit_units": 0.5},
                                    "clv": {"clv": "available", "clv_log": 0.02,
                                            "usable": True}}])
            self._write_day(root, "2026-12-02",
                            {"n": 10, "n_graded": 8, "n_win": 5, "n_loss": 3,
                             "n_push": 0, "hit_rate": 0.625, "profit_units": -2.0,
                             "roi": -0.25})
            self._write_day(root, "2026-12-03", None, raw="{not json")
            # Target day itself: must be ignored even though it exists.
            self._write_day(root, "2026-12-04",
                            {"n": 50, "n_graded": 50, "n_win": 50, "n_loss": 0,
                             "n_push": 0, "hit_rate": 1.0, "profit_units": 99.0,
                             "roi": 1.98})
            out = rolling_mod.rolling_for_date("2026-12-04", root)
            last7 = out["last_7"]
            self.assertEqual(last7["days"], 2)  # 12-01 + 12-02 only
            self.assertEqual(last7["n_graded"], 18)
            self.assertEqual(last7["n_win"], 11)
            self.assertEqual(last7["n_loss"], 7)
            self.assertAlmostEqual(last7["hit_rate"], 11 / 18, places=4)
            self.assertAlmostEqual(last7["profit_units"], -1.0)
            self.assertAlmostEqual(last7["roi"], -1.0 / 18, places=4)
            self.assertEqual(last7["mean_clv"], 2.0)  # percent, board units
            self.assertEqual(last7["mean_clv_log"], 0.02)
            self.assertEqual(last7["mean_clv_pct"], 2.0)
            self.assertEqual(last7["n_clv"], 1)
            self.assertIn("2026-12-03", last7["days_missing"])  # corrupt
            self.assertIn("2026-11-28", last7["days_missing"])  # missing
            self.assertNotIn("2026-12-04", [r["date"] for r in out["days"]])  # target excluded
            self.assertEqual([r["date"] for r in out["days"]], ["2026-12-01", "2026-12-02"])
            self.assertEqual(sum(r["n_graded"] for r in out["days"]), 18)

    def test_no_days_gives_zeroed_aggregate(self):
        with tempfile.TemporaryDirectory() as root:
            out = rolling_mod.rolling_for_date("2026-12-04", root)
            self.assertEqual(out["last_7"]["days"], 0)
            self.assertEqual(out["last_7"]["n_graded"], 0)
            self.assertIsNone(out["last_7"]["hit_rate"])
            self.assertIsNone(out["last_7"]["mean_clv"])
            self.assertEqual(len(out["last_7"]["days_missing"]), 7)

    def test_overall_recomputed_when_summary_missing(self):
        with tempfile.TemporaryDirectory() as root:
            d = os.path.join(root, "2026-12-03")
            os.makedirs(d)
            picks = [{"grade": {"outcome": "W", "profit_units": 0.4},
                      "clv": {"clv": "not_available"}},
                     {"grade": {"outcome": "L", "profit_units": -1.0},
                      "clv": {"clv": "not_available"}},
                     {"grade": {"outcome": "P", "profit_units": 0.0},
                      "clv": {"clv": "not_available"}}]
            with open(os.path.join(d, "scores.json"), "w") as f:
                json.dump({"date": "2026-12-03", "picks": picks}, f)
            out = rolling_mod.rolling_for_date("2026-12-04", root)
            self.assertEqual(out["last_7"]["n_graded"], 3)
            self.assertEqual(out["last_7"]["n_win"], 1)
            self.assertEqual(out["last_7"]["n_push"], 1)
            self.assertAlmostEqual(out["last_7"]["profit_units"], -0.6)


class TestDec4Integration(unittest.TestCase):
    """Verification against the 4 Dec ground truth."""

    def test_split_sums(self):
        picks = load_dec4_picks()
        splits = scoring_mod.build_scorecard_splits(picks)
        for key in ("by_league", "by_age_group", "by_confidence_band"):
            rows = splits[key]
            self.assertEqual(sum(r["n_graded"] for r in rows), 200, key)
            self.assertEqual(sum(r["n_win"] for r in rows), 161, key)
            self.assertEqual(sum(r["n_loss"] for r in rows), 38, key)
            self.assertEqual(sum(r["n_push"] for r in rows), 1, key)
            self.assertAlmostEqual(sum(r["profit_units"] for r in rows),
                                   -8.48, delta=0.05, msg=key)
            self.assertEqual(sum(r["n"] for r in rows), 228, key)

    def test_dec4_rolling(self):
        out = rolling_mod.rolling_for_date("2026-12-04", RUNS_ROOT)
        # Only 1-3 Dec exist before 4 Dec: 128+98+87 graded, 65+68+76 won,
        # 61+28+11 lost, -15.33-8.52+1.46 profit.
        for key in ("last_7", "last_30"):
            agg = out[key]
            self.assertEqual(agg["days"], 3, key)
            self.assertEqual(agg["dates"], ["2026-12-01", "2026-12-02", "2026-12-03"], key)
            self.assertEqual(agg["n_graded"], 313, key)
            self.assertEqual(agg["n_win"], 209, key)
            self.assertEqual(agg["n_loss"], 100, key)
            self.assertAlmostEqual(agg["hit_rate"], 209 / 309, places=4, msg=key)
            self.assertAlmostEqual(agg["profit_units"], -22.39, places=2, msg=key)
            self.assertAlmostEqual(agg["roi"], -22.39 / 313, places=4, msg=key)
            self.assertIsNotNone(agg["mean_clv"], key)
        self.assertEqual([r["date"] for r in out["days"]], ["2026-12-01", "2026-12-02", "2026-12-03"])
        self.assertEqual(sum(r["n_graded"] for r in out["days"]), 313)
        self.assertEqual([r["n_win"] for r in out["days"]], [65, 68, 76])
        self.assertIn("2026-11-04", out["days_missing"])
        self.assertEqual(len(out["days_missing"]), 27)


class TestScorecardBuilder(unittest.TestCase):
    """Tests for the ORACLE-enhancement pass: booked-vs-planned, detail
    cards, by-market / by-price-band splits, biggest lists, header."""

    def test_booked_str(self):
        self.assertEqual(builder_mod.booked_str(30, 27),
                         "27 booked of 30 planned")
        self.assertEqual(builder_mod.booked_str(40, 40),
                         "40 booked of 40 planned")
        self.assertEqual(builder_mod.booked_str(30, None),
                         "— booked of 30 planned")
        self.assertEqual(builder_mod.booked_str(None, 27), "—")
        self.assertEqual(builder_mod.booked_str(None, None), "—")

    def test_bar_segments_sum_to_100(self):
        segs = builder_mod.bar_segments(16, 5, 0, 9, 30)
        self.assertAlmostEqual(sum(p for _, p in segs), 100.0, places=6)
        self.assertEqual([c for c, _ in segs], ["bw", "bl", "bp", "bn"])
        self.assertEqual(builder_mod.bar_segments(0, 0, 0, 0, 0),
                         [("bw", 0.0), ("bl", 0.0), ("bp", 0.0), ("bn", 0.0)])

    def test_price_band_boundaries(self):
        cases = [(1.01, "1.00–1.29"), (1.29, "1.00–1.29"),
                 (1.30, "1.30–1.59"), (1.59, "1.30–1.59"),
                 (1.60, "1.60–1.99"), (1.99, "1.60–1.99"),
                 (2.00, "2.00–2.99"), (2.99, "2.00–2.99"),
                 (3.00, "3.00+"), (12.0, "3.00+")]
        for odds, want in cases:
            self.assertEqual(builder_mod.price_band(odds), want, odds)
        self.assertIsNone(builder_mod.price_band(None))

    def test_aggregate_rows_splits_home_away(self):
        # The ORACLE finding in miniature: Home O/U loses, Away O/U wins.
        rows = ([make_pick("L", "L", -1.0, home="H1", away="A1")
                 for _ in range(3)]
                + [make_pick("L", "W", 0.5, home="H2", away="A2")])
        for p in rows[:3]:
            p["market"] = "Home O/U"
        rows[3]["market"] = "Away O/U"
        out = builder_mod.aggregate_rows(rows, lambda p: p["market"])
        by_name = {r["label"]: r for r in out}
        self.assertEqual(by_name["Home O/U"]["n"], 3)
        self.assertEqual(by_name["Home O/U"]["n_win"], 0)
        self.assertEqual(by_name["Home O/U"]["hit_rate"], 0.0)
        self.assertAlmostEqual(by_name["Home O/U"]["roi"], -1.0)
        self.assertEqual(by_name["Away O/U"]["n_win"], 1)
        self.assertAlmostEqual(by_name["Away O/U"]["roi"], 0.5)
        # Best hit rate first.
        self.assertEqual(out[0]["label"], "Away O/U")

    def test_aggregate_rows_ungraded_not_settled(self):
        rows = [make_pick("L", "W", 0.5), make_pick("L", "W", 0.5)]
        rows[0]["grade"] = {"outcome": "not_gradeable", "outcome_word": None,
                            "profit_fraction": None, "profit_units": None,
                            "reason": None}
        out = builder_mod.aggregate_rows(rows, lambda p: "M")
        self.assertEqual(out[0]["n"], 2)
        self.assertEqual(out[0]["n_graded"], 1)
        self.assertEqual(out[0]["n_win"], 1)
        self.assertAlmostEqual(out[0]["hit_rate"], 1.0)

    def _minimal_data(self, slips_stats, codes=None, fl_graded=None,
                      fl_from_booked=True):
        codes = codes or {}
        return {
            "flavour": "main", "codes": codes, "fl_graded": fl_graded or [],
            "fl_from_booked": fl_from_booked,
            "scores": {"slips": {n: {"stats": s} for n, s in slips_stats.items()}},
            "slip_odds_for": lambda n: (None, None),
            "booked_legs_for": lambda n: None,
        }

    def test_slip_rows_no_booking_file(self):
        data = self._minimal_data({"100 odds": {"n": 30, "n_win": 16,
                                                "n_loss": 5, "n_push": 0,
                                                "n_unsettled": 9}})
        rows, _ = builder_mod.slip_rows(data)
        self.assertEqual(rows[0]["legs_text"], "— booked of 30 planned")

    def test_fl_booked_source(self):
        pick = make_pick("L", "L", -1.0)
        data = self._minimal_data(
            {}, fl_graded=[{"leg": {"eventId": pick["eventId"]}, "pick": pick}],
            fl_from_booked=False)
        rows, _ = builder_mod.slip_rows(data)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["n_booked"])
        self.assertEqual(rows[0]["legs_text"], "— booked of 1 planned")
        data["fl_from_booked"] = True
        rows, _ = builder_mod.slip_rows(data)
        self.assertEqual(rows[0]["n_booked"], 1)
        self.assertEqual(rows[0]["legs_text"], "1 booked of 1 planned")

    def test_slip_rows_dec4_booked_planned(self):
        data = builder_mod.gather(PROOF_DEC4, "main")
        rows, _ = builder_mod.slip_rows(data)
        by_name = {r["name"]: r["legs_text"] for r in rows}
        self.assertEqual(by_name["Overnight"], "4 booked of 6 planned")
        self.assertEqual(by_name["3 odds"], "5 booked of 5 planned")
        self.assertEqual(by_name["100 odds"], "27 booked of 30 planned")
        self.assertEqual(by_name["1000 odds"], "34 booked of 38 planned")
        self.assertEqual(by_name["Lottery ticket"], "37 booked of 40 planned")
        self.assertEqual(by_name["20,000 odds"], "10 booked of 11 planned")
        self.assertEqual(by_name["Defensible 10"], "9 booked of 10 planned")
        self.assertEqual(by_name["Match result 10"], "10 booked of 10 planned")
        self.assertEqual(by_name["Halves 10"], "8 booked of 10 planned")
        self.assertEqual(by_name["Corners 10"], "3 booked of 3 planned")
        self.assertEqual(by_name["Feeling Lucky"], "1 booked of 1 planned")

    def test_detail_card_pending_first(self):
        won = make_pick("L", "W", 0.5, home="Won FC", away="Opp")
        won["kickoff_wat"] = "2026-12-04 20:00:00+01:00"
        pending = make_pick("L", "no_result", 0.0, home="Pend FC", away="Opp")
        pending["kickoff_wat"] = "2026-12-04 21:00:00+01:00"
        pending["grade"] = {"outcome": "no_result", "outcome_word": None,
                            "profit_fraction": None, "profit_units": None,
                            "reason": None}
        # Finished but ungraded counts as open too (the slip counts it
        # as unsettled), so it also sorts before decided legs.
        ungraded = make_pick("L", "not_gradeable", 0.0, home="Ungr FC", away="Opp")
        ungraded["kickoff_wat"] = "2026-12-04 22:00:00+01:00"
        ungraded["grade"] = {"outcome": "not_gradeable", "outcome_word": None,
                             "profit_fraction": None, "profit_units": None,
                             "reason": None}
        data = {
            "pick_by_id": {won["eventId"]: won, pending["eventId"]: pending,
                           ungraded["eventId"]: ungraded},
            "slip_legs": {"Test slip": {"legs": [
                {"eventId": won["eventId"], "market": "Over/Under",
                 "outcome": "Over 1.5", "odds": 1.5,
                 "grade": {"outcome": "W"}},
                {"eventId": pending["eventId"], "market": "Over/Under",
                 "outcome": "Over 1.5", "odds": 1.5,
                 "grade": {"outcome": "no_result"}},
                {"eventId": ungraded["eventId"], "market": "Over/Under",
                 "outcome": "Over 1.5", "odds": 1.5,
                 "grade": {"outcome": "not_gradeable"}},
            ]}},
            "fl_graded": [],
        }
        row = {"name": "Test slip", "code": "ABC123", "n_legs": 3,
               "n_win": 1, "n_loss": 0, "n_push": 0, "n_pending": 2,
               "status": "PENDING", "odds": 3.38, "return": "—"}
        card = builder_mod.slip_detail_card(data, row)
        self.assertIn("Pend FC", card)
        self.assertIn("Won FC", card)
        self.assertIn("Ungr FC", card)
        # Open legs first even though their kickoffs are later.
        self.assertLess(card.index("Pend FC"), card.index("Won FC"))
        self.assertLess(card.index("Ungr FC"), card.index("Won FC"))
        self.assertIn("1W · 0L · 0 push · 2 pending · 3 legs", card)
        self.assertIn('class="bar"', card)

    def test_detail_card_empty_when_no_legs(self):
        row = {"name": "Test slip", "code": None, "n_legs": 5,
               "n_win": 0, "n_loss": 0, "n_push": 0, "n_pending": 5,
               "status": "PENDING", "odds": None, "return": "—"}
        self.assertEqual(
            builder_mod.slip_detail_card({"slip_legs": {}, "fl_graded": []}, row),
            "")

    def test_slips_membership_dec4(self):
        data = builder_mod.gather(PROOF_DEC4, "main")
        membership = data["slip_membership"]
        legs = membership.get("sr:match:67015504") or []
        self.assertIn("100 odds", legs)
        self.assertIn("Lottery ticket", legs)

    def test_biggest_lists(self):
        picks = [make_pick("L", "W", 0.5, odds=1.2),
                 make_pick("L", "W", 0.5, odds=2.5),
                 make_pick("L", "L", -1.0, odds=3.0),
                 make_pick("L", "L", -1.0, odds=1.4)]
        wins, misses = builder_mod.biggest_lists(picks)
        self.assertEqual([p["odds"] for p in wins], [2.5, 1.2])
        self.assertEqual([p["odds"] for p in misses], [3.0, 1.4])

    def test_build_header_explainer_and_flavour(self):
        data = builder_mod.gather(PROOF_DEC4, "main")
        doc = builder_mod.build(data)
        self.assertIn("cut-off 23:59 WAT", doc)
        self.assertEqual(doc.count("How to read this board"), 1)
        self.assertIn("Built by GOAT AI", doc)
        self.assertNotIn("VX1NYJ", doc)
        self.assertIn("WhatsApp only", doc)
        data_wa = builder_mod.gather(PROOF_DEC4, "whatsapp")
        self.assertIn("VX1NYJ", builder_mod.build(data_wa))


if __name__ == "__main__":
    unittest.main()
