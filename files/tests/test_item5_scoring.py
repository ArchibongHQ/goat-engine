#!/usr/bin/env python3
"""Tests for item 5a scoring.py / clv.py / learning_health_check.py
(ORACLE import item 5).

Run: python3 -m unittest discover -s tests -v   (from builds/item5/)
or:  python3 tests/test_item5_scoring.py

Covers: scoring reproduces known outcomes on a synthetic board +
synthetic results in a temp dir (ORACLE letters W/V/P/U/L); CLV
missing-price records not_available; football-data closing consensus
(1X2 / Over 2.5 / DC-DNB derived, and the time-gated + uncovered +
unsupported-line not_available cases); health check exits 2 when
outcomes coverage < 80% and 0 when healthy; the DISPUTED case (D7);
the void rule (postponed rows are never read as 0-0); the CLV strict
pre-kickoff window + corroboration (trio for 1X2/DC, pair for two-way
markets); BetExplorer parsing (synthetic + the live 1 Dec page);
closing-snapshot parsing.
"""

import importlib.util
import inspect
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import closing_odds as co_mod
import closing_odds_snapshot as snap_mod
import clv as clv_mod
import claimed_probability as cp
import grading
import results_fetch as rf


def _load_local_module(name):
    """Load <name>.py from THIS repo's files dir by path.

    The full suite loads test_e3_score_path.py first, which imports
    results_fetch from the LIVE pipeline dir (E3_MODULES_DIR defaults
    to live) -- so a plain `import results_fetch` here would get the
    live copy, which has no `league` parameter on find_betexplorer_row,
    and the league-disambiguation tests would error in the suite while
    passing standalone. Same trap test_f238_late_settlement.py already
    works around for merge_event_lists. Loading by path guarantees this
    file tests the repo code.
    """
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        name + ".py")
    spec = importlib.util.spec_from_file_location(name + "_local", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if "league" not in inspect.signature(rf.find_betexplorer_row).parameters:
    rf = _load_local_module("results_fetch")
import scoring
import learning_health_check as lhc

# ---------------------------------------------------------------- fixtures
SYNTH_VERDICTS = [
    # Home win 2-1, Over 2.5 @1.80 -> W, profit +0.80
    {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta", "league": "Test",
     "kickoff_wat": "2026-12-01 15:00:00+01:00", "verdict": "SELECTION",
     "market": "Over/Under", "market_family": "totals", "market_id": "18",
     "specifier": "total=2.5", "outcome": "Over 2.5", "odds": 1.80,
     "confidence": 70, "raw_prob": 72, "raw_edge": 5.0, "combined_score": 60.0,
     "pivoted": False, "thin_data": False},
    # Home win 2-1, AH Home -0.75 @1.90 -> V (-1.0 pushes, -0.5 wins), profit +0.45
    {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta", "league": "Test",
     "kickoff_wat": "2026-12-01 15:00:00+01:00", "verdict": "SELECTION",
     "market": "Asian Handicap", "market_family": "asian_handicap", "market_id": "16",
     "specifier": "hcp=-0.75", "outcome": "Home (-0.75)", "odds": 1.90,
     "confidence": 65, "raw_prob": 68, "raw_edge": 4.0, "combined_score": 55.0,
     "pivoted": True, "thin_data": False},
    # Draw 1-1, DNB Home @1.70 -> P, profit 0
    {"eventId": "sr:match:2", "home": "Gamma", "away": "Delta", "league": "Test",
     "kickoff_wat": "2026-12-01 16:00:00+01:00", "verdict": "SELECTION",
     "market": "Draw No Bet", "market_family": "draw_no_bet", "market_id": "20",
     "specifier": "", "outcome": "Home", "odds": 1.70,
     "confidence": 66, "raw_prob": 67, "raw_edge": 2.0, "combined_score": 50.0,
     "pivoted": False, "thin_data": True},
    # Away win 0-3, DC 1X @1.40 -> L, profit -1
    {"eventId": "sr:match:3", "home": "Epsilon", "away": "Zeta", "league": "Test",
     "kickoff_wat": "2026-12-01 17:00:00+01:00", "verdict": "SELECTION",
     "market": "Double Chance", "market_family": "double_chance", "market_id": "10",
     "specifier": "", "outcome": "Home or Draw", "odds": 1.40,
     "confidence": 68, "raw_prob": 70, "raw_edge": 3.0, "combined_score": 52.0,
     "pivoted": False, "thin_data": False},
    # No result fetched -> no_result
    {"eventId": "sr:match:4", "home": "Eta", "away": "Theta", "league": "Test",
     "kickoff_wat": "2026-12-01 21:00:00+01:00", "verdict": "SELECTION",
     "market": "1X2", "market_family": "1x2", "market_id": "1",
     "specifier": "", "outcome": "Home", "odds": 2.00,
     "confidence": 60, "raw_prob": 62, "raw_edge": 1.0, "combined_score": 45.0,
     "pivoted": False, "thin_data": False},
    # Corners pick with a result -> not_gradeable (needs match stats)
    {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta", "league": "Test",
     "kickoff_wat": "2026-12-01 15:00:00+01:00", "verdict": "SELECTION",
     "market": "Away Team Total Corners", "market_family": "corners", "market_id": "900301",
     "specifier": "total=3.5", "outcome": "Over 3.5", "odds": 1.69,
     "confidence": 61, "raw_prob": 76, "raw_edge": 21.0, "combined_score": 85.0,
     "pivoted": False, "thin_data": False},
    # No-bet fixture (result only in outcome rows)
    {"eventId": "sr:match:2", "home": "Gamma", "away": "Delta", "league": "Test",
     "kickoff_wat": "2026-12-01 16:00:00+01:00", "verdict": "NO_BET",
     "market": None, "market_family": None, "market_id": None,
     "specifier": None, "outcome": None, "odds": None,
     "confidence": None, "raw_prob": None, "raw_edge": None, "combined_score": None,
     "pivoted": False, "thin_data": True,
     "no_bet_reason": "Data void."},
]

SYNTH_RESULTS = {
    "date": "2026-12-01", "source": "gismo:match_info", "fetched_at": "2026-12-02T05:00:00Z",
    "fixtures_total": 4, "fixtures_with_result": 3, "missing_count": 1,
    "fixtures": [
        {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
         "home_score": 2, "away_score": 1, "ht_home": 1, "ht_away": 0,
         "status": "Ended", "source": "gismo:match_info"},
        {"eventId": "sr:match:2", "home": "Gamma", "away": "Delta",
         "home_score": 1, "away_score": 1, "ht_home": 0, "ht_away": 0,
         "status": "Ended", "source": "gismo:match_info"},
        {"eventId": "sr:match:3", "home": "Epsilon", "away": "Zeta",
         "home_score": 0, "away_score": 3, "ht_home": 0, "ht_away": 1,
         "status": "Ended", "source": "gismo:match_info"},
    ],
    "missing": [{"eventId": "sr:match:4", "home": "Eta", "away": "Theta",
                 "reason": "not_finished", "status": "Not started"}],
}


class TestScoringSynthetic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = self.tmp.name
        with open(os.path.join(self.run_dir, "verdicts.json"), "w") as f:
            json.dump(SYNTH_VERDICTS, f)
        with open(os.path.join(self.run_dir, "results.json"), "w") as f:
            json.dump(SYNTH_RESULTS, f)
        # Delivered board proof: the writing scoring path refuses
        # a codeless board since 25 Dec 2026.
        with open(os.path.join(self.run_dir, "codes.json"), "w") as f:
            json.dump({"codes": {"3 odds": "ABC123"}}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_known_outcomes(self):
        verdicts = scoring.load_verdicts(os.path.join(self.run_dir, "verdicts.json"))
        _, by_id = scoring.load_results(os.path.join(self.run_dir, "results.json"))
        rows, summary = scoring.score_board(verdicts, by_id, {})
        by_key = {(r["eventId"], r["market_family"]): r for r in rows}
        self.assertEqual(by_key[("sr:match:1", "totals")]["grade"]["outcome"], "W")
        self.assertAlmostEqual(by_key[("sr:match:1", "totals")]["grade"]["profit_units"], 0.80)
        self.assertEqual(by_key[("sr:match:1", "asian_handicap")]["grade"]["outcome"], "V")
        self.assertAlmostEqual(by_key[("sr:match:1", "asian_handicap")]["grade"]["profit_units"], 0.45)
        self.assertEqual(by_key[("sr:match:2", "draw_no_bet")]["grade"]["outcome"], "P")
        self.assertAlmostEqual(by_key[("sr:match:2", "draw_no_bet")]["grade"]["profit_units"], 0.0)
        self.assertEqual(by_key[("sr:match:3", "double_chance")]["grade"]["outcome"], "L")
        self.assertAlmostEqual(by_key[("sr:match:3", "double_chance")]["grade"]["profit_units"], -1.0)
        self.assertEqual(by_key[("sr:match:4", "1x2")]["grade"]["outcome"], "no_result")
        self.assertEqual(by_key[("sr:match:1", "corners")]["grade"]["outcome"], "not_gradeable")
        # Push counts as neither win nor loss: decided = W, V, L -> hit 2/3.
        overall = summary["overall"]
        self.assertEqual(overall["n"], 6)
        self.assertEqual(overall["n_graded"], 4)
        self.assertEqual(overall["n_win"], 2)
        self.assertEqual(overall["n_loss"], 1)
        self.assertEqual(overall["n_push"], 1)
        self.assertEqual(overall["n_half"], 1)
        self.assertAlmostEqual(overall["hit_rate"], 2 / 3, places=4)
        self.assertAlmostEqual(overall["profit_units"], 0.25, places=2)  # 0.80+0.45+0-1
        self.assertAlmostEqual(overall["roi"], 0.25 / 4, places=4)

    def test_splits(self):
        verdicts = scoring.load_verdicts(os.path.join(self.run_dir, "verdicts.json"))
        _, by_id = scoring.load_results(os.path.join(self.run_dir, "results.json"))
        _, summary = scoring.score_board(verdicts, by_id, {})
        self.assertEqual(summary["by_pivot"]["pivoted"]["n_graded"], 1)
        self.assertEqual(summary["by_pivot"]["non_pivot"]["n_graded"], 3)
        self.assertEqual(summary["by_data_tier"]["thin_data"]["n_graded"], 1)
        self.assertEqual(summary["by_market_family"]["totals"]["n_win"], 1)
        self.assertAlmostEqual(summary["coverage"]["outcomes_coverage"], 4 / 6, places=4)

    def test_outcome_rows_cover_everything(self):
        verdicts = scoring.load_verdicts(os.path.join(self.run_dir, "verdicts.json"))
        _, by_id = scoring.load_results(os.path.join(self.run_dir, "results.json"))
        rows = scoring.build_outcome_rows(verdicts, by_id)
        # 6 selected-market rows + 1 no-bet row + 7 candidate rows per
        # fixture with a result (3 fixtures x 7) = 28.
        self.assertEqual(len(rows), 6 + 1 + 3 * 7)
        picked = [r for r in rows if r["picked"]]
        self.assertEqual(len(picked), 6)
        cand = [r for r in rows if r["candidate"] == "over_2.5"]
        self.assertEqual(len(cand), 3)
        self.assertEqual({r["grade"] for r in cand}, {"W", "L"})
        no_bet = [r for r in rows if r["candidate"] == "no_bet"]
        self.assertEqual(len(no_bet), 1)
        self.assertEqual(no_bet[0]["result"], "1-1")

    def test_cli_dry_run_writes_nothing(self):
        rc = scoring.main(["--run-dir", self.run_dir])
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "scores.json")))

    def test_cli_write_writes_scores_and_outcome_rows(self):
        rc = scoring.main(["--run-dir", self.run_dir, "--write"])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.exists(os.path.join(self.run_dir, "scores.json")))
        self.assertTrue(os.path.exists(os.path.join(self.run_dir, "outcome_rows.json")))
        self.assertTrue(os.path.exists(os.path.join(self.run_dir, "ledger.json")))
        with open(os.path.join(self.run_dir, "scores.json")) as f:
            scores = json.load(f)
        self.assertEqual(scores["summary"]["overall"]["n"], 6)
        with open(os.path.join(self.run_dir, "outcome_rows.json")) as f:
            outcome = json.load(f)
        self.assertEqual(outcome["n_fixtures"], 7)


class TestClv(unittest.TestCase):
    def test_missing_price_is_not_available(self):
        pick = {"eventId": "sr:match:1", "market_id": "18", "specifier": "total=2.5",
                "outcome": "Over 2.5", "odds": 1.80}
        row = clv_mod.clv_for_pick(pick, None)
        self.assertEqual(row["clv"], "not_available")
        self.assertIn("reason", row)
        summary = clv_mod.mean_clv([row, dict(row)])
        self.assertEqual(summary["n_with_closing_price"], 0)
        self.assertEqual(summary["closing_price_coverage"], 0.0)
        self.assertIsNone(summary["mean_clv_pct"])

    def test_clv_arithmetic(self):
        pick = {"eventId": "sr:match:1", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds": 2.50}
        entry = {"odds": 2.00, "source": "bookie:close", "reference": "bookie_close"}
        row = clv_mod.clv_for_pick(pick, entry)
        self.assertEqual(row["clv"], "available")
        # 100*(1/2.00 - 1/2.50) = 100*(0.5-0.4) = +10pp (price shortened).
        self.assertAlmostEqual(row["clv_pp"], 10.0)
        self.assertEqual(row["reference"], "bookie_close")
        # Log form is the primary metric: log(2.50/2.00) = +0.2231.
        self.assertAlmostEqual(row["clv_log"], 0.2231, places=4)

    def test_match_closing_price_requires_exact_match(self):
        # E3 P2: entries are now also window-checked -- a matching entry
        # needs a timestamp strictly before the pick's kickoff.
        prices = {"sr:match:1": [{"market_id": "18", "specifier": "total=2.5",
                                  "outcome": "Over 2.5", "odds": 1.70,
                                  "retrieved_at": "2026-12-01T14:30:00Z"}]}
        pick = {"eventId": "sr:match:1", "market_id": "18", "specifier": "total=2.5",
                "outcome": "Over 2.5", "odds": 1.80,
                "kickoff_wat": "2026-12-01T15:00:00Z"}
        self.assertIsNotNone(clv_mod.match_closing_price(prices, pick))
        wrong_line = dict(pick, specifier="total=3.5")
        self.assertIsNone(clv_mod.match_closing_price(prices, wrong_line))
        wrong_event = dict(pick, eventId="sr:match:9")
        self.assertIsNone(clv_mod.match_closing_price(prices, wrong_event))


class TestClvStrictWindowAndCorroboration(unittest.TestCase):
    """ORACLE window rule + corroboration, via closing_odds.py."""

    def test_latest_closing_strictly_before_kickoff(self):
        rows = [
            {"eventId": "sr:match:1", "market_id": "1", "specifier": "",
             "outcome": "Home", "odds_closing": 2.40,
             "seen_at": "2026-12-01T14:30:00Z", "kickoff_utc": "2026-12-01T15:00:00Z"},
            {"eventId": "sr:match:1", "market_id": "1", "specifier": "",
             "outcome": "Home", "odds_closing": 2.20,
             "seen_at": "2026-12-01T14:55:00Z", "kickoff_utc": "2026-12-01T15:00:00Z"},
            # At kickoff and in-play rows must be DROPPED.
            {"eventId": "sr:match:1", "market_id": "1", "specifier": "",
             "outcome": "Home", "odds_closing": 2.10,
             "seen_at": "2026-12-01T15:00:00Z", "kickoff_utc": "2026-12-01T15:00:00Z"},
            {"eventId": "sr:match:1", "market_id": "1", "specifier": "",
             "outcome": "Home", "odds_closing": 1.90,
             "seen_at": "2026-12-01T15:20:00Z", "kickoff_utc": "2026-12-01T15:00:00Z"},
        ]
        best = co_mod.latest_closing(rows, "sr:match:1", market_id="1", specifier="", outcome="Home")
        self.assertIsNotNone(best)
        self.assertEqual(best["odds_closing"], 2.20)  # latest strictly before kickoff
        self.assertEqual(best["seen_at"], "2026-12-01T14:55:00Z")

    def test_latest_closing_undated_row_dropped(self):
        rows = [{"eventId": "sr:match:1", "market_id": "1", "specifier": "",
                 "outcome": "Home", "odds_closing": 2.40,
                 "seen_at": None, "kickoff_utc": "2026-12-01T15:00:00Z"}]
        self.assertIsNone(co_mod.latest_closing(rows, "sr:match:1"))

    def test_corroboration_1x2_trio(self):
        pick = {"market_family": "1x2", "outcome": "Home", "specifier": ""}
        prices = {("1X2", ""): {"Home": 2.44, "Draw": 3.59, "Away": 3.03}}
        odds, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 2.44)
        self.assertTrue(usable, why)
        # Missing a leg -> unusable (incomplete trio).
        prices_missing = {("1X2", ""): {"Home": 2.44, "Draw": 3.59}}
        _, usable, why = co_mod.closing_quote_for(pick, prices_missing)
        self.assertFalse(usable)
        self.assertIn("incomplete", why)

    def test_corroboration_two_way_pair(self):
        # Totals Over/Under 2.5: pair must carry positive overround.
        pick = {"market_family": "totals", "outcome": "Over 2.5", "specifier": "total=2.5"}
        prices = {("Over/Under", "total=2.5"): {"Over 2.5": 1.90, "Under 2.5": 1.95}}
        odds, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertTrue(usable, why)
        # Partner absent -> unusable (the typed-field corruption signature).
        prices_no_partner = {("Over/Under", "total=2.5"): {"Over 2.5": 1.90}}
        _, usable, why = co_mod.closing_quote_for(pick, prices_no_partner)
        self.assertFalse(usable)
        self.assertIn("partner", why)
        # Pair with no overround (feed swap) -> unusable.
        prices_flat = {("Over/Under", "total=2.5"): {"Over 2.5": 2.10, "Under 2.5": 2.10}}
        _, usable, why = co_mod.closing_quote_for(pick, prices_flat)
        self.assertFalse(usable)
        self.assertIn("overround", why)

    def test_corroboration_no_partner_family_published_unusable(self):
        pick = {"market_family": "asian_handicap", "outcome": "Home (-0.75)",
                "specifier": "hcp=-0.75"}
        prices = {("Asian Handicap", "hcp=-0.75"): {"Home (-0.75)": 1.90, "Away (+0.75)": 1.95}}
        odds, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 1.90)
        self.assertFalse(usable)  # published, excluded from the CLV mean


class TestDisputedAndVoid(unittest.TestCase):
    """D7 reconcile + the void rule, via results_fetch.py."""

    def _event(self, eid="sr:match:74695564", home="Arnett Gardens FC",
               away="Chapelton Maroons FC", ko="2026-12-01 02:00:00+01:00"):
        return {"eventId": eid, "home": home, "away": away,
                "league": "Premier League", "kickoff_wat": ko}

    def _gismo_row(self, hg, ag):
        return {"eventId": "sr:match:74695564", "home": "Arnett Gardens FC",
                "away": "Chapelton Maroons FC", "home_score": hg, "away_score": ag,
                "ht_home": 2, "ht_away": 0, "status": "Ended",
                "source": "gismo:match_info", "counts": {}}

    def _be_row(self, hg, ag):
        return {"teams": "Arnett Gardens - Chapelton Maroons",
                "league": "Jamaica Premier League", "date": "2026-12-01",
                "hg": hg, "ag": ag, "hg_ht": 2, "ag_ht": 0}

    def test_agree_confirms(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc)
        fixtures = [self._gismo_row(3, 0)]
        out, disputed, delta = rf.apply_second_source(
            [self._event()], fixtures, [self._be_row(3, 0)], "2026-12-01",
            {"sr:match:74695564": "resolved"}, now)
        self.assertEqual(disputed, [])
        self.assertEqual(out[0].get("confirmed_by"), "betexplorer")
        self.assertEqual(delta["confirmed"], 1)

    def test_disagree_is_disputed_and_held(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc)
        fixtures = [self._gismo_row(3, 0)]
        out, disputed, delta = rf.apply_second_source(
            [self._event()], fixtures, [self._be_row(2, 0)], "2026-12-01",
            {"sr:match:74695564": "resolved"}, now)
        self.assertEqual(out, [])  # no result written -- held ungraded
        self.assertEqual(len(disputed), 1)
        self.assertEqual(disputed[0]["gismo_score"], [3, 0])
        self.assertEqual(disputed[0]["betexplorer_score"], [2, 0])
        self.assertEqual(delta["disputed"], 1)

    def test_gismo_silent_betexplorer_fills(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc)
        out, disputed, delta = rf.apply_second_source(
            [self._event()], [], [self._be_row(3, 0)], "2026-12-01",
            {"sr:match:74695564": "unplayed"}, now)
        self.assertEqual(disputed, [])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["source"], "betexplorer")
        self.assertEqual((out[0]["home_score"], out[0]["away_score"]), (3, 0))
        self.assertEqual(delta["filled"], 1)

    def test_void_rule_postponed_never_read_as_0_0(self):
        # A postponed row is skipped by the BetExplorer parser and a
        # fixture with no result grades as no_result -- never 0-0, never L.
        html = ('<tr data-dt="1,12,2026"><td class="table-main__tt">'
                '<a href="/x">Arnett Gardens - Chapelton Maroons</a></td>'
                '<td class="table-main__result">POSTP.</td></tr>')
        rows = rf.parse_betexplorer_day(html)
        self.assertEqual(rows, [])
        pick = {"market_family": "1x2", "market": "1X2", "outcome": "Home", "odds": 1.63}
        grade = grading.grade_goat_pick(pick, None)
        self.assertEqual(grade["outcome"], "no_result")


class TestBetExplorerParse(unittest.TestCase):
    SYNTH_HTML = """
    <tr data-dt="1,12,2026"><td class="table-main__tt">
    <a href="/x">Arnett Gardens - Chapelton Maroons</a></td>
    <td class="table-main__result">3:0</td><td class="table-main__partial">(2:0)</td></tr>
    <tr data-dt="1,12,2026"><td class="table-main__tt">
    <a href="/x">Coventry - Ipswich</a></td>
    <td class="table-main__result">POSTP.</td></tr>
    <tr data-dt="1,12,2026"><td class="table-main__tt">
    <a href="/x">Alpha - Beta</a></td>
    <td class="table-main__result">1:1</td><td class="table-main__partial">(0:0)</td></tr>
    """

    def test_synthetic_page(self):
        rows = rf.parse_betexplorer_day(self.SYNTH_HTML)
        self.assertEqual(len(rows), 2)  # POSTP. skipped
        arnett = [r for r in rows if "Arnett" in r["teams"]][0]
        self.assertEqual((arnett["hg"], arnett["ag"]), (3, 0))
        self.assertEqual((arnett["hg_ht"], arnett["ag_ht"]), (2, 0))
        self.assertEqual(arnett["date"], "2026-12-01")

    def test_live_page(self):
        path = "/tmp/item5probe/betexplorer_20261201.html"
        if not os.path.exists(path):
            self.skipTest("live BetExplorer page not saved in /tmp/item5probe")
        with open(path, encoding="utf-8", errors="replace") as f:
            page = f.read()
        rows = rf.parse_betexplorer_day(page)
        self.assertGreater(len(rows), 100)  # live page had 323 result rows
        arnett = [r for r in rows if "Arnett" in r["teams"]]
        self.assertTrue(arnett, "Arnett Gardens row missing from live page")
        self.assertEqual((arnett[0]["hg"], arnett[0]["ag"]), (3, 0))


class TestClosingSnapshotParse(unittest.TestCase):
    def test_parse_odds_snapshot(self):
        # events.json-shaped payload (markets: [{id, name, outcomes}]).
        data = {"markets": [
            {"id": "1", "name": "1X2", "outcomes": {"Home": 2.44, "Draw": 3.59, "Away": 3.03}},
            {"id": "18", "name": "Over/Under",
             "outcomes": {"Over 1.5": 1.21, "Under 1.5": 4.10,
                          "Over 2.5": 1.90, "Under 2.5": 1.95,
                          "Over 3.5": 3.10, "Under 3.5": 1.36}},
            {"id": "29", "name": "GG/NG", "outcomes": {"Yes": 1.80, "No": 2.00}},
            {"id": "10", "name": "Double Chance",
             "outcomes": {"Home or Draw": 1.28, "Home or Away": 1.35, "Draw or Away": 1.60}},
            {"id": "20", "name": "Draw No Bet", "outcomes": {"Home": 1.70, "Away": 2.20}},
            {"id": "16", "name": "Asian Handicap",
             "outcomes": {"Home (-0.75)": 1.90, "Away (+0.75)": 1.95}},
        ]}
        snap = snap_mod.parse_odds_snapshot(data)
        self.assertEqual(snap["1x2"], {"Home": 2.44, "Draw": 3.59, "Away": 3.03})
        self.assertEqual(snap["ou15"], {"Over 1.5": 1.21, "Under 1.5": 4.10})
        self.assertEqual(snap["ou25"], {"Over 2.5": 1.90, "Under 2.5": 1.95})
        self.assertEqual(snap["btts"], {"Yes": 1.80, "No": 2.00})
        self.assertEqual(snap["dc"]["Home or Away"], 1.35)
        self.assertEqual(snap["dnb"]["Home"], 1.70)
        self.assertEqual(snap["ah"]["Home (-0.75)"], 1.90)


class TestFootballDataClv(unittest.TestCase):
    """Football-data closing consensus, using a REAL parsed.json row shape
    (values copied from the real Notts County v Stevenage row, E2,
    21 Nov 2026) -- no invented closing numbers."""

    def setUp(self):
        # Real closing row (parsed.json, E2, 21 Nov 2026):
        # AvgCH 1.99, AvgCD 3.35, AvgCA 3.67, AvgC>2.5 2.11, AvgC<2.5 1.67.
        self.row = {"Div": "E2", "Date": "2026-11-21", "HomeTeam": "Notts County",
                    "AwayTeam": "Stevenage", "AvgCH": 1.99, "AvgCD": 3.35,
                    "AvgCA": 3.67, "MaxCH": 2.05, "MaxCD": 3.5, "MaxCA": 3.9,
                    "BFECH": 2.1, "BFECD": 3.55, "BFECA": 4.0,
                    "AvgC>2.5": 2.11, "AvgC<2.5": 1.67,
                    "MaxC>2.5": 2.2, "MaxC<2.5": 1.75,
                    "BFEC>2.5": 2.14, "BFEC<2.5": 1.7}
        self.index = {("E2", "Notts County", "Stevenage", "2026-11-21"): self.row}
        self.meta = {"generated_at": "2026-12-01T02:51:37Z",
                     "latest_date_by_division": {"E2": "2026-11-28"}}
        self.block = {"eventId": "sr:match:999", "covered": True, "division": "E2",
                      "data_through": "2026-11-28",
                      "home_team": {"football_data_name": "Notts County"},
                      "away_team": {"football_data_name": "Stevenage"}}

    def test_1x2_closing_consensus(self):
        pick = {"eventId": "sr:match:999", "market_family": "1x2", "outcome": "Home",
                "specifier": "", "odds": 2.23}
        entry, reason = clv_mod.closing_price_from_football_data(
            pick, self.index, self.meta, self.block, "2026-11-21")
        self.assertIsNone(reason)
        self.assertEqual(entry["odds"], 1.99)
        self.assertEqual(entry["reference"], "football_data_consensus")
        self.assertEqual(entry["consensus"]["AvgCH"], 1.99)
        self.assertIn("NO Pinnacle", entry["honest_limit"])
        row = clv_mod.clv_for_pick(pick, entry)
        # 100*(1/1.99 - 1/2.23) = +5.41pp.
        self.assertAlmostEqual(row["clv_pp"], 5.41, delta=0.02)

    def test_over_25_closing_consensus(self):
        pick = {"eventId": "sr:match:999", "market_family": "totals",
                "outcome": "Over 2.5", "specifier": "total=2.5", "odds": 2.20}
        entry, reason = clv_mod.closing_price_from_football_data(
            pick, self.index, self.meta, self.block, "2026-11-21")
        self.assertIsNone(reason)
        self.assertEqual(entry["odds"], 2.11)
        row = clv_mod.clv_for_pick(pick, entry)
        self.assertAlmostEqual(row["clv_pp"], 100 * (1 / 2.11 - 1 / 2.20), delta=0.01)

    def test_dnb_derived_from_closing_1x2(self):
        # D2 (approved 3 Dec 2026): DNB is now derived via the power
        # de-vig (grading.devig_1x2_method default); fair value is
        # 1.5189 (was 1.5422 under the old proportional default).
        pick = {"eventId": "sr:match:999", "market_family": "draw_no_bet",
                "outcome": "Home", "specifier": "", "odds": 1.50}
        entry, reason = clv_mod.closing_price_from_football_data(
            pick, self.index, self.meta, self.block, "2026-11-21")
        self.assertIsNone(reason)
        self.assertTrue(entry["derived_from_closing_1x2_fair"])
        p_home, p_draw, _ = grading.devig_1x2_method(1.99, 3.35, 3.67)[:3]
        self.assertAlmostEqual(entry["odds"], grading.dnb_fair_odds(p_home, p_draw), places=9)
        self.assertAlmostEqual(entry["odds"], 1.5189, places=4)
        row = clv_mod.clv_for_pick(pick, entry)
        self.assertTrue(row["derived_from_closing_1x2_fair"])

    def test_time_gated_fixture_not_yet_in_csvs(self):
        pick = {"eventId": "sr:match:999", "market_family": "1x2", "outcome": "Home",
                "specifier": "", "odds": 2.23}
        entry, reason = clv_mod.closing_price_from_football_data(
            pick, self.index, self.meta, self.block, "2026-12-01")
        self.assertIsNone(entry)
        self.assertIn("not yet in the E2 CSVs", reason)
        self.assertIn("next daily refresh", reason)

    def test_uncovered_fixture(self):
        block = {"eventId": "sr:match:74695564", "covered": False,
                 "reason": "league not in the 21 divisions (Jamaica Premier League)"}
        pick = {"eventId": "sr:match:74695564", "market_family": "1x2",
                "outcome": "Home", "specifier": "", "odds": 1.63}
        entry, reason = clv_mod.closing_price_from_football_data(
            pick, self.index, self.meta, block, "2026-12-01")
        self.assertIsNone(entry)
        self.assertIn("never covered", reason)

    def test_unsupported_total_line(self):
        pick = {"eventId": "sr:match:999", "market_family": "totals",
                "outcome": "Over 1.5", "specifier": "total=1.5", "odds": 1.21}
        entry, reason = clv_mod.closing_price_from_football_data(
            pick, self.index, self.meta, self.block, "2026-11-21")
        self.assertIsNone(entry)
        self.assertIn("2.5 only", reason)

    def test_unsupported_family(self):
        pick = {"eventId": "sr:match:999", "market_family": "corners",
                "outcome": "Over 3.5", "specifier": "total=3.5", "odds": 1.69}
        entry, reason = clv_mod.closing_price_from_football_data(
            pick, self.index, self.meta, self.block, "2026-11-21")
        self.assertIsNone(entry)
        self.assertIn("no closing columns", reason)


class TestHealthCheck(unittest.TestCase):
    def _scores_doc(self, picks, outcomes_cov=1.0, close_cov=1.0, mean_clv_pct=1.5):
        return {"date": "2026-12-01",
                "summary": {"overall": {"n": len(picks),
                                        "n_graded": sum(1 for p in picks if p["grade"]["outcome"] in ("W", "L", "P", "V", "U")),
                                        "roi": 0.05},
                            "coverage": {"outcomes_coverage": outcomes_cov},
                            "clv": {"closing_price_coverage": close_cov,
                                    "mean_clv_pct": mean_clv_pct}},
                "picks": picks}

    _pick_counter = [0]

    def _pick(self, outcome, profit, raw_prob=70, odds=1.5):
        # Test-change-reason: claimed probability is the only
        # forecast source for Brier and log-loss; raw_prob never
        # substitutes, so the fixture carries a signed claimed
        # fraction on exact identity.
        self._pick_counter[0] += 1
        ident = {"event_id": "sr:match:%d" % self._pick_counter[0],
                 "market": "Over/Under", "specifier": "2.5",
                 "outcome": "Over"}
        return {"eventId": ident["event_id"], "market": "Over/Under",
                "specifier": "2.5", "outcome": "Over",
                "chosen_engine": "goat",
                "grade": {"outcome": outcome, "profit_units": profit},
                "raw_prob": raw_prob, "odds": odds,
                "claimed_probability": cp.build_claimed_probability(
                    probability_fraction=raw_prob / 100.0,
                    chosen_engine="goat", identity=ident,
                    board_date="2026-12-01", generation_id="gen-1",
                    generation_binding_limit=None,
                    signed_at_wat="2026-12-01T01:00:00+01:00",
                    source_card_field="clean.probability",
                    probability_source="verdict")}

    def test_healthy_exits_0(self):
        picks = [self._pick("W", 0.5), self._pick("L", -1.0), self._pick("W", 0.5),
                 self._pick("P", 0.0), self._pick("W", 0.5)]
        doc = self._scores_doc(picks)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(doc, f)
            path = f.name
        try:
            report = lhc.run_health(path)
            self.assertEqual(report["exit_code"], 0)
            # D15 (approved 3 Dec 2026): log-loss is the primary gate
            # metric now (was Brier).
            self.assertEqual(report["primary_score"], "log_loss")
            self.assertIsNotNone(report["brier"]["brier"])
            self.assertIsNotNone(report["brier"]["logloss"])
        finally:
            os.unlink(path)

    def test_coverage_below_80_exits_2(self):
        picks = [self._pick("W", 0.5), self._pick("no_result", None)]
        doc = self._scores_doc(picks, outcomes_cov=0.5)
        doc["summary"]["overall"]["n_graded"] = 1
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(doc, f)
            path = f.name
        try:
            report = lhc.run_health(path)
            self.assertEqual(report["exit_code"], 2)
            statuses = {c["name"]: c["status"] for c in report["checks"]}
            self.assertEqual(statuses["outcomes_coverage"], "fail")
        finally:
            os.unlink(path)

    def test_closing_coverage_50_80_warns_not_fails(self):
        picks = [self._pick("W", 0.5), self._pick("L", -1.0), self._pick("W", 0.5)]
        doc = self._scores_doc(picks, close_cov=0.65)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(doc, f)
            path = f.name
        try:
            report = lhc.run_health(path)
            statuses = {c["name"]: c["status"] for c in report["checks"]}
            self.assertEqual(statuses["closing_price_coverage"], "warn")
            self.assertEqual(report["exit_code"], 1)
        finally:
            os.unlink(path)

    def test_suspicious_clv_warns(self):
        picks = [self._pick("W", 0.5), self._pick("L", -1.0), self._pick("W", 0.5)]
        doc = self._scores_doc(picks, mean_clv_pct=45.0)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(doc, f)
            path = f.name
        try:
            report = lhc.run_health(path)
            statuses = {c["name"]: c["status"] for c in report["checks"]}
            self.assertEqual(statuses["clv_mean"], "warn")
        finally:
            os.unlink(path)

    def test_roi_tstat_noise_note(self):
        picks = [self._pick("W", 0.5), self._pick("L", -1.0), self._pick("W", 0.5),
                 self._pick("W", 0.5), self._pick("L", -1.0), self._pick("W", 0.5)]
        mean, sd, n, t = lhc.roi_tstat(picks)
        self.assertEqual(n, 6)
        self.assertIsNotNone(t)
        self.assertLess(abs(t), 2.0)
        doc = self._scores_doc(picks)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(doc, f)
            path = f.name
        try:
            report = lhc.run_health(path)
            self.assertIn("NOISE", report["roi_postmortem"]["note"])
        finally:
            os.unlink(path)


class TestBetExplorerLeagueDisambiguation(unittest.TestCase):
    """Fix 8: BetExplorer rows must match by league as well as teams+date.

    On 8 Dec 2026 the same pairing played twice (UEFA Youth League
    midday, UEFA Champions League 21:00). The teams+date-only matcher
    took the senior 3-5 row for the youth fixture (gismo 2-2) and raised
    a false D7 dispute on 7 legs. League matching resolves it: the BE
    rows carry the tournament name, and the fixture carries its league.
    BE day-page rows carry no kickoff time, so kickoff preference is not
    implementable from row data -- league is the disambiguator.
    """

    def _be_rows(self):
        return [
            {"teams": "Bayern Munich - Slavia Prague",
             "league": "UEFA Youth League", "date": "2026-12-08",
             "hg": 2, "ag": 2, "hg_ht": 1, "ag_ht": 1},
            {"teams": "Bayern Munich - Slavia Prague",
             "league": "UEFA Champions League", "date": "2026-12-08",
             "hg": 3, "ag": 5, "hg_ht": 1, "ag_ht": 3},
        ]

    def test_league_picks_youth_row(self):
        row = rf.find_betexplorer_row(
            self._be_rows(), "Bayern Munich", "Slavia Prague", "2026-12-08",
            league="UEFA Youth League")
        self.assertIsNotNone(row)
        self.assertEqual((row["hg"], row["ag"]), (2, 2))

    def test_league_picks_senior_row(self):
        row = rf.find_betexplorer_row(
            self._be_rows(), "Bayern Munich", "Slavia Prague", "2026-12-08",
            league="UEFA Champions League")
        self.assertIsNotNone(row)
        self.assertEqual((row["hg"], row["ag"]), (3, 5))

    def test_league_mismatch_is_none_never_guess(self):
        # Only the senior row exists, but the fixture is the youth one:
        # no match, never the other league's score.
        row = rf.find_betexplorer_row(
            self._be_rows()[1:], "Bayern Munich", "Slavia Prague",
            "2026-12-08", league="UEFA Youth League")
        self.assertIsNone(row)

    def test_no_league_keeps_old_ambiguity_rule(self):
        # Without a league the old behaviour stands: two different scores
        # on the nearest date is ambiguous and yields None.
        row = rf.find_betexplorer_row(
            self._be_rows(), "Bayern Munich", "Slavia Prague", "2026-12-08")
        self.assertIsNone(row)

    def test_same_league_tier_tokens_must_agree(self):
        # Adversarial review (9 Dec 2026): token-subset matching alone
        # has proven false positives -- a tier/kind qualifier one side
        # has and the other lacks means a different competition, even
        # when the remaining tokens nest.
        fps = [
            ("Bundesliga", "Bundesliga 2"),
            ("Erovnuli Liga", "Erovnuli Liga 2"),
            ("Premier League", "Premier League Cup"),
            ("National League", "National League North"),
            ("Serie A", "Serie A Women"),
            ("Serie A", "Serie B"),
            ("UEFA Youth League", "UEFA Champions League"),
        ]
        for a, b in fps:
            self.assertFalse(rf._same_league(a, b), f"{a!r} vs {b!r}")
            self.assertFalse(rf._same_league(b, a), f"{b!r} vs {a!r}")

    def test_same_league_allows_country_qualifiers_and_concat_names(self):
        # Same competition, different prefixes: country qualifiers are
        # the reason subset matching exists. "LaLiga" is a genuine
        # SportyBet league name and must match BE's "Spain La Liga"
        # (camelCase split before tokenising).
        tps = [
            ("Premier League", "Jamaica Premier League"),
            ("Champions League", "UEFA Champions League"),
            ("LaLiga", "Spain La Liga"),
            ("La Liga", "Spain La Liga"),
            ("Bundesliga", "Bundesliga"),
        ]
        for a, b in tps:
            self.assertTrue(rf._same_league(a, b), f"{a!r} vs {b!r}")
            self.assertTrue(rf._same_league(b, a), f"{b!r} vs {a!r}")
        self.assertFalse(rf._same_league("League One", "League Two"))
        self.assertFalse(rf._same_league("Primera Division", "La Liga"))

    def test_apply_second_source_youth_no_false_dispute(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 9, 5, 0, tzinfo=timezone.utc)
        event = {"eventId": "sr:match:74560736", "home": "Bayern Munich",
                 "away": "Slavia Prague", "league": "UEFA Youth League",
                 "kickoff_wat": "2026-12-08 12:00:00+01:00"}
        fixtures = [{"eventId": "sr:match:74560736", "home": "Bayern Munich",
                     "away": "Slavia Prague", "home_score": 2, "away_score": 2,
                     "ht_home": 1, "ht_away": 1, "status": "Ended",
                     "source": "gismo:match_info", "counts": {}}]
        out, disputed, delta = rf.apply_second_source(
            [event], fixtures, self._be_rows(), "2026-12-08",
            {"sr:match:74560736": "resolved"}, now)
        self.assertEqual(disputed, [])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].get("confirmed_by"), "betexplorer")
        self.assertEqual(delta["confirmed"], 1)


class TestPostmortemStripOnlyGradedLegs(unittest.TestCase):
    """Fix 9 (F-240): the strip consumes only scores.json graded legs.

    The 8 Dec strip's Bayern-Slavia corners LOSS is the SENIOR leg
    (sr:match:74166062, gismo counts, BE-confirmed); the youth leg
    (sr:match:74560736) is correctly held no_result. The strip was
    right, but leg_line carried no eventId, so the two same-name
    fixtures were indistinguishable at a glance -- that confusion
    produced the false F-240 finding. leg_line now carries eventId.
    """

    def _scores_doc(self, picks):
        return {
            "picks": picks,
            "summary": {"overall": {"hit_rate": 0.5, "profit_units": -1.0,
                                    "roi": -0.1}, "clv": {}},
            "by_confidence_band": [],
        }

    def _day_record(self, picks):
        return {
            "picks": {"selections": len(picks), "graded": 1, "win": 0,
                      "loss": 1, "push": 0, "not_gradeable": 0},
            "claimed_confidence_vs_hit_rate": {
                "mean_claimed_confidence_graded": 55.0},
            "slips_won": [],
            "not_gradeable_picks": "none",
        }

    def test_ungraded_same_name_leg_never_surfaces(self):
        import morning_scoring as ms_mod
        senior = {"eventId": "sr:match:74166062", "home": "Bayern Munich",
                  "away": "Slavia Prague", "league": "UEFA Champions League",
                  "market": "Away Team Total Corners", "outcome": "Over 3.5",
                  "specifier": "total=3.5", "odds": 3.10, "result": "3-5",
                  "confidence": 55,
                  "grade": {"outcome": "L", "profit_units": -1.0}}
        youth = {"eventId": "sr:match:74560736", "home": "Bayern Munich",
                 "away": "Slavia Prague", "league": "UEFA Youth League",
                 "market": "2nd Half - Double Chance", "outcome": "Draw or Away",
                 "specifier": "", "odds": 9.0, "result": None,
                 "confidence": 60,
                 "grade": {"outcome": "no_result", "profit_units": None}}
        scores = self._scores_doc([senior, youth])
        strip = ms_mod.build_postmortem(
            "2026-12-08", "/tmp", scores, {"missing": []},
            self._day_record([senior, youth]))
        worst = strip["worst_misses"]
        self.assertEqual(len(worst), 1)
        self.assertEqual(worst[0]["fixture"], "Bayern Munich v Slavia Prague")
        self.assertEqual(worst[0].get("eventId"), "sr:match:74166062")
        self.assertEqual(worst[0]["grade"], "LOSS")


if __name__ == "__main__":
    unittest.main()
