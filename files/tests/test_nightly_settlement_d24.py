#!/usr/bin/env python3
"""D-24 tests: nightly settlement covers every analysed fixture of the day,
including non-shipped picks — final + half-time score, last pre-kickoff
odds for every scored candidate, and the model's numbers.

Proof anchors (9 Dec 2026, verified on disk): the day's record is
scattered across results.json, scores.json, outcome_rows.json,
outcomes.jsonl and closing_prices.json, and no unified settlement
record exists; 2 acquired fixtures have no verdict at all (D-14 test
anchors). The settlement file D-24 writes is per-run-folder
settlement.json — not the ORACLE settlement file D-11 is backfilling.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, FILES_DIR)

# The suite runs every test module in one process and older modules pin
# the LIVE copies of scoring/learning/clv in sys.modules. Load the REPO
# files by path under their real names so these tests exercise the D-24
# code no matter which module imported first; tearDownModule restores
# whatever was cached before.
_PREV_MODULES = {name: sys.modules.get(name) for name in (
    "nightly_settlement", "scoring", "learning", "clv", "closing_odds",
    "oracle_clv", "grading")}


def _load_repo_module(name):
    path = os.path.join(FILES_DIR, name + ".py")
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ns = _load_repo_module("nightly_settlement")


def tearDownModule():
    for name, prev in _PREV_MODULES.items():
        if prev is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = prev


DATE = "2026-12-09"
KO = "2026-12-09T15:00:00Z"          # kickoff (UTC)
KO_WAT = "2026-12-09 16:00:00+01:00"  # same kickoff, WAT offset form (as real verdicts carry it)
BEFORE_KO = "2026-12-09T14:30:00Z"
AFTER_KO = "2026-12-09T16:30:00Z"


def _event(eid, home, away):
    return {"eventId": eid, "home": home, "away": away,
            "league": "Test League", "level": "Senior", "kickoffUtc": KO}


def _verdict(eid, home, away, market="1X2", market_family="1x2",
             market_id="1", outcome="Home", odds=1.80, raw_prob=62.0,
             confidence=58, value_edge=6.2, specifier=""):
    return {"eventId": eid, "home": home, "away": away, "league": "Test League",
            "level": "Senior", "kickoff_wat": KO_WAT, "verdict": "SELECTION",
            "market": market, "market_family": market_family,
            "market_id": market_id, "outcome": outcome, "odds": odds,
            "raw_prob": raw_prob, "confidence": confidence,
            "raw_edge": 6.2, "value_edge": value_edge, "combined_score": 71.0,
            "specifier": specifier, "thin_data": False, "pivoted": False,
            "evaluated_families": {
                "1x2": {"combined_score": 53.0, "family": "1x2",
                        "reason": "Model H 62% vs implied 55%.", "selected": True}}}


def _closing_entry(market_id, market, outcome, odds, seen=BEFORE_KO, specifier=""):
    return {"market_id": market_id, "market": market, "outcome": outcome,
            "odds": odds, "retrieved_at": seen, "source": "sportybet",
            "specifier": specifier}


def _closing_prices(entries_by_event):
    return {"date": DATE, "source": "sportybet",
            "prices": entries_by_event}


class TestNightlySettlement(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, doc):
        with open(os.path.join(self.run, name), "w") as f:
            json.dump(doc, f)

    def _base_run(self, with_result=True, with_dispute=True, with_no_verdict=True):
        events = [
            _event("sr:match:1", "Alpha", "Beta"),
            _event("sr:match:2", "Gamma", "Delta"),
            _event("sr:match:3", "Epsilon", "Zeta"),
            _event("sr:match:4", "Eta", "Theta"),
            _event("sr:match:5", "Iota", "Kappa"),
        ]
        verdicts = [
            _verdict("sr:match:1", "Alpha", "Beta"),
            _verdict("sr:match:2", "Gamma", "Delta", market="Over/Under 2.5 Goals",
                     market_family="totals", market_id="18", outcome="Over 2.5",
                     odds=1.90, raw_prob=58.0, confidence=54,
                     specifier="total=2.5"),
            _verdict("sr:match:3", "Epsilon", "Zeta"),
            {"eventId": "sr:match:5", "home": "Iota", "away": "Kappa",
             "league": "Test League", "level": "Senior", "kickoff_wat": KO_WAT,
             "verdict": "NO_BET", "no_bet_reason": "no market passed the edge gate",
             "thin_data": False, "pivoted": False},
        ]
        results = {"date": DATE, "fixtures": [], "header": {"disputed": []}}
        if with_result:
            results["fixtures"].append({
                "eventId": "sr:match:1", "home_score": 2, "away_score": 1,
                "ht_home": 1, "ht_away": 0, "source": "gismo",
                "confirmed_by": "betexplorer"})
        if with_dispute:
            results["header"]["disputed"].append({
                "eventId": "sr:match:3", "gismo": "2-1", "betexplorer": "1-1"})
        entries = {
            "sr:match:1": [
                _closing_entry("1", "1X2", "Home", 1.75),
                _closing_entry("1", "1X2", "Draw", 3.60),
                _closing_entry("1", "1X2", "Away", 5.00),
                _closing_entry("18", "Over/Under", "Over 2.5", 2.00, specifier="total=2.5"),
                _closing_entry("18", "Over/Under", "Under 2.5", 1.80, specifier="total=2.5"),
                _closing_entry("21", "Both Teams To Score", "Yes", 1.90),
                _closing_entry("21", "Both Teams To Score", "No", 1.85),
            ],
            "sr:match:2": [
                _closing_entry("18", "Over/Under", "Over 2.5", 1.95, specifier="total=2.5"),
                _closing_entry("1", "1X2", "Home", 2.10),
                _closing_entry("1", "1X2", "Draw", 3.40),
                _closing_entry("1", "1X2", "Away", 3.30),
                _closing_entry("18", "Over/Under", "Under 2.5", 1.85, specifier="total=2.5"),
                _closing_entry("21", "Both Teams To Score", "Yes", 1.80),
                _closing_entry("21", "Both Teams To Score", "No", 2.00),
            ],
            "sr:match:3": [_closing_entry("1", "1X2", "Home", 1.70)],
        }
        self._write("events.json", events)
        self._write("verdicts.json", verdicts)
        self._write("results.json", results)
        self._write("closing_prices.json", _closing_prices(entries))
        return events, verdicts, results

    def _fixture(self, settlement, eid):
        for f in settlement["fixtures"]:
            if f["eventId"] == eid:
                return f
        self.fail(f"no fixture {eid} in settlement")

    def _pick(self, fixture):
        for c in fixture["candidates"]:
            if c.get("picked"):
                return c
        self.fail("no pick candidate on fixture")

    # -- coverage: every analysed fixture gets a record ----------------

    def test_every_analysed_fixture_gets_a_record(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        self.assertIsNotNone(s)
        self.assertEqual(s["summary"]["fixtures_total"], 5)
        ids = {f["eventId"] for f in s["fixtures"]}
        self.assertEqual(ids, {"sr:match:1", "sr:match:2", "sr:match:3",
                               "sr:match:4", "sr:match:5"})

    def test_settled_fixture_records_ft_and_ht_scores(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        f = self._fixture(s, "sr:match:1")
        self.assertEqual(f["status"], "settled")
        self.assertEqual(f["score_ft"], "2-1")
        self.assertEqual(f["score_ht"], "1-0")
        self.assertEqual(f["result_source"], "gismo")
        self.assertEqual(f["confirmed_by"], "betexplorer")

    def test_settled_pick_carries_model_numbers_closing_and_grade(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        pick = self._pick(self._fixture(s, "sr:match:1"))
        self.assertEqual(pick["grade"], "W")  # Home won 2-1
        self.assertEqual(pick["odds_taken"], 1.80)
        self.assertEqual(pick["closing_odds"], 1.75)
        self.assertIsNotNone(pick["clv"])
        self.assertAlmostEqual(pick["model"]["p_raw"], 0.62)
        self.assertAlmostEqual(pick["model"]["p_cal"], 0.58)
        self.assertAlmostEqual(pick["model"]["value_edge"], 6.2)

    def test_derivable_candidates_carry_closing_odds(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        f = self._fixture(s, "sr:match:1")
        by_cand = {c["candidate"]: c for c in f["candidates"]}
        self.assertEqual(by_cand["1x2_draw"]["closing_odds"], 3.60)
        self.assertEqual(by_cand["over_2.5"]["closing_odds"], 2.00)
        self.assertEqual(by_cand["btts_no"]["closing_odds"], 1.85)
        self.assertEqual(by_cand["1x2_home"]["grade"], "W")
        self.assertEqual(by_cand["1x2_away"]["grade"], "L")

    def test_pending_fixture_records_model_numbers_and_clv_without_a_grade(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        f = self._fixture(s, "sr:match:2")
        self.assertEqual(f["status"], "pending")
        self.assertIsNone(f["score_ft"])
        self.assertIsNone(f["score_ht"])
        pick = self._pick(f)
        self.assertIsNone(pick["grade"])  # no result — never guessed
        self.assertEqual(pick["odds_taken"], 1.90)
        self.assertEqual(pick["closing_odds"], 1.95)
        self.assertIsNotNone(pick["clv"])  # CLV is computed before the result
        self.assertAlmostEqual(pick["model"]["p_raw"], 0.58)

    def test_disputed_fixture_is_held_ungraded_with_both_scores(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        f = self._fixture(s, "sr:match:3")
        self.assertEqual(f["status"], "disputed")
        self.assertIsNone(f["score_ft"])  # held — no outcome guessed
        self.assertEqual(f["disputed"]["gismo"], "2-1")
        self.assertEqual(f["disputed"]["betexplorer"], "1-1")
        pick = self._pick(f)
        self.assertIsNone(pick["grade"])

    def test_no_verdict_fixture_is_recorded_not_skipped(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        f = self._fixture(s, "sr:match:4")
        self.assertEqual(f["status"], "no_verdict")
        self.assertEqual(f["candidates"], [])

    def test_no_bet_fixture_records_its_reason(self):
        self._base_run()
        s = ns.build_settlement(self.run, DATE)
        f = self._fixture(s, "sr:match:5")
        self.assertEqual(f["status"], "pending")
        self.assertEqual(f["no_bet_reason"], "no market passed the edge gate")
        self.assertTrue(any(c["candidate"] == "no_bet"
                            for c in f["candidates"]))

    # -- closing: pre-kickoff rule and missing counts ------------------

    def test_closing_after_kickoff_is_not_used(self):
        events, verdicts, results = self._base_run()
        prices = _closing_prices({
            "sr:match:1": [_closing_entry("1", "1X2", "Home", 1.60, seen=AFTER_KO)],
            "sr:match:2": [],
            "sr:match:3": [],
        })
        self._write("closing_prices.json", prices)
        s = ns.build_settlement(self.run, DATE)
        pick = self._pick(self._fixture(s, "sr:match:1"))
        self.assertIsNone(pick["closing_odds"])
        self.assertIsNotNone(pick["closing_missing_reason"])

    def test_missing_closing_is_counted_not_hidden(self):
        self._base_run()
        self._write("closing_prices.json", _closing_prices({}))
        s = ns.build_settlement(self.run, DATE)
        self.assertGreater(s["summary"]["candidates_missing_closing"], 0)
        self.assertEqual(s["summary"]["candidates_with_closing"], 0)

    # -- merge: settled never downgrades, pending upgrades -------------

    def test_merge_settled_never_downgrades(self):
        self._base_run()
        first = ns.build_settlement(self.run, DATE)
        # Second run: the result file is gone (a bad re-fetch) — the
        # settled row must survive, and its closing odds must survive.
        self._write("results.json", {"date": DATE, "fixtures": [],
                                     "header": {"disputed": []}})
        self._write("closing_prices.json", _closing_prices({}))
        second = ns.build_settlement(self.run, DATE)
        merged = ns.merge_settlement(first, second)
        f = self._fixture(merged, "sr:match:1")
        self.assertEqual(f["status"], "settled")
        self.assertEqual(f["score_ft"], "2-1")
        self.assertEqual(self._pick(f)["closing_odds"], 1.75)

    def test_merge_pending_upgrades_when_result_arrives(self):
        self._base_run(with_result=False)
        first = ns.build_settlement(self.run, DATE)
        self.assertEqual(self._fixture(first, "sr:match:2")["status"], "pending")
        # The result arrives on the re-run.
        results = {"date": DATE, "fixtures": [{
            "eventId": "sr:match:2", "home_score": 3, "away_score": 1,
            "ht_home": 2, "ht_away": 0, "source": "gismo",
            "confirmed_by": "betexplorer"}], "header": {"disputed": []}}
        self._write("results.json", results)
        second = ns.build_settlement(self.run, DATE)
        merged = ns.merge_settlement(first, second)
        f = self._fixture(merged, "sr:match:2")
        self.assertEqual(f["status"], "settled")
        self.assertEqual(f["score_ft"], "3-1")
        self.assertEqual(f["score_ht"], "2-0")
        self.assertEqual(self._pick(f)["grade"], "W")  # Over 2.5 won 3-1

    def test_merge_late_closing_lands_on_a_settled_row(self):
        self._base_run()
        self._write("closing_prices.json", _closing_prices({}))
        first = ns.build_settlement(self.run, DATE)
        self.assertIsNone(self._pick(self._fixture(first, "sr:match:1"))["closing_odds"])
        # The sweep lands later.
        self._base_run()
        second = ns.build_settlement(self.run, DATE)
        merged = ns.merge_settlement(first, second)
        self.assertEqual(self._pick(self._fixture(merged, "sr:match:1"))["closing_odds"], 1.75)

    # -- streaming loaders (19 Dec 2026 OOM: events 740 MB whole-loaded) --

    def test_streaming_loaders_keep_only_needed_rows(self):
        events, verdicts, _results = self._base_run()
        # Give match 1 a full odds payload: only the picked market/outcome
        # (opening odds) may survive the streamed load.
        events[0]["odds"] = {"markets": [
            {"id": "1", "outcomes": {"Home": 2.05, "Draw": 3.40}},
            {"id": "99", "outcomes": {"Whatever": 9.99}},
        ]}
        self._write("events.json", events)
        slim = ns.load_events(self.run, verdicts)
        by_id = {e["eventId"]: e for e in slim}
        self.assertEqual(by_id["sr:match:1"]["odds"]["markets"],
                         [{"id": "1", "outcomes": {"Home": 2.05}}])
        self.assertNotIn("odds", by_id["sr:match:4"])
        # Closing prices: pick-exact and derivable-alias rows survive,
        # unrelated market rows are dropped while streaming.
        prices = ns.load_closing_prices(self.run, verdicts)
        kept = {(e["market_id"], e["outcome"])
                for e in prices["sr:match:1"]}
        self.assertIn(("1", "Home"), kept)       # pick + derivable
        self.assertIn(("21", "No"), kept)        # derivable btts_no
        # Closing jsonl: only pick-exact rows survive.
        os.makedirs(os.path.join(self.run, "closing_odds"))
        with open(os.path.join(self.run, "closing_odds",
                               DATE + ".jsonl"), "w") as f:
            f.write(json.dumps({"eventId": "sr:match:1", "market_id": "1",
                                "specifier": "", "outcome": "Home",
                                "odds_closing": 1.70,
                                "seen_at": BEFORE_KO}) + "\n")
            f.write(json.dumps({"eventId": "sr:match:1", "market_id": "99",
                                "specifier": "", "outcome": "Whatever",
                                "odds_closing": 9.99,
                                "seen_at": BEFORE_KO}) + "\n")
        rows = ns.load_closing_rows(self.run, DATE, verdicts)
        self.assertEqual([r["market_id"] for r in rows], ["1"])
        # End to end: opening odds still land on the settled pick.
        s = ns.build_settlement(self.run, DATE)
        self.assertEqual(self._pick(self._fixture(s, "sr:match:1"))
                         ["odds_open"], 2.05)

    # -- CLI: dry-run, write, exit codes --------------------------------

    def test_exit_2_with_no_events(self):
        self.assertEqual(ns.main(["--run-dir", self.run, "--date", DATE]), 2)

    def test_dry_run_writes_nothing(self):
        self._base_run()
        self.assertEqual(ns.main(["--run-dir", self.run, "--date", DATE]), 0)
        self.assertFalse(os.path.exists(os.path.join(self.run, "settlement.json")))

    def test_write_round_trips_and_is_idempotent(self):
        self._base_run()
        self.assertEqual(ns.main(["--run-dir", self.run, "--date", DATE, "--write"]), 0)
        path = os.path.join(self.run, "settlement.json")
        with open(path) as f:
            first = json.load(f)
        self.assertEqual(first["summary"]["fixtures_total"], 5)
        self.assertEqual(ns.main(["--run-dir", self.run, "--date", DATE, "--write"]), 0)
        with open(path) as f:
            second = json.load(f)
        self.assertEqual(first["summary"], second["summary"])
        self.assertEqual(first["fixtures"], second["fixtures"])


if __name__ == "__main__":
    unittest.main()
