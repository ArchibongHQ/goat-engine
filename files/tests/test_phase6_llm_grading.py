"""Phase 6 grading — LLM check grading scaffolding (LAST30DAYS-DECISIONS.md
section 2, folded into the plan's Phase 6 section and
docs/phase6-llm-check-design.md section 11).

Fake data only: synthetic verdicts, synthetic scores, synthetic
closing prices — never a real LLM call, never a live board. The
recorded-board proof lives in the scratch proof script
(proof_grading.py), not here, so this suite is self-contained.

Run:  python3 -m unittest tests.test_phase6_llm_grading -v   (from files/)
"""
import copy
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import llm_check as lc
import llm_grading as lg


def _verdict(event_id, market="1X2", outcome="Home", market_id="1",
             specifier="", odds=1.82, value_edge=18.9, confidence=70.0):
    return {
        "eventId": event_id, "home": "Home FC", "away": "Away FC",
        "league": "Test League", "kickoff_wat": "2026-12-10 18:45:00+01:00",
        "market": market, "outcome": outcome, "market_id": market_id,
        "specifier": specifier, "odds": odds, "value_edge": value_edge,
        "confidence": confidence, "implied_prob": 51.3, "raw_prob": 81.2,
        "verdict": "SELECTION",
    }


def _scores(picks):
    """scores.json shape: picks carry the RESULT (grade) and, where
    the scoring recorded one, the shipped pick's CLV."""
    return {"date": "2026-12-10",
            "picks": picks}


def _pick(event_id, outcome="W", clv_log=None):
    pick = {"eventId": event_id,
            "grade": {"outcome": outcome, "profit_units": 1.0 if outcome == "W" else -1.0}}
    if clv_log is not None:
        pick["clv"] = {"clv": "available", "clv_log": clv_log}
    else:
        pick["clv"] = {"clv": "not_available", "reason": "no close"}
    return pick


def _closing(event_id, market_id="1", specifier="", outcome="Home",
             odds=1.60, retrieved_at="2026-12-10T17:00:00Z",
             kickoff_utc="2026-12-10T17:45:00Z"):
    return {"prices": {event_id: [
        {"market": "1X2", "market_id": market_id, "specifier": specifier,
         "outcome": outcome, "odds": odds, "retrieved_at": retrieved_at,
         "kickoff_utc": kickoff_utc, "source": "bookie:close",
         "reference": "bookie_close", "usable": True}]}}


def _merge_closing(*maps):
    out = {"prices": {}}
    for m in maps:
        for event_id, entries in m["prices"].items():
            out["prices"].setdefault(event_id, []).extend(entries)
    return out


def _taken_modify_verdict(event_id, engine, candidate, facts=None):
    """A verdict whose llm_check record is a TAKEN modify, built
    through the real apply_llm_recommendation (so changed_from is the
    real engine-alone snapshot, not hand-written)."""
    verdict = _verdict(event_id, **engine)
    rec = lc.apply_llm_recommendation(
        verdict,
        {"verdict": "modify", "market": candidate["market"],
         "outcome": candidate["outcome"], "facts": facts or []},
        candidates=[dict(candidate)],
        evidence={"value_edge": engine.get("value_edge", 18.9)})
    verdict["llm_check"] = rec
    return verdict


class TestChangedFromSnapshot(unittest.TestCase):
    """The grading spec's first bullet needs the engine pick in the
    record — changed_from must carry the full engine-alone pick, not
    just market/outcome, or the baseline is uncomputable."""

    def test_changed_from_carries_full_engine_pick(self):
        verdict = _verdict("sr:match:1", market_id="1", specifier="",
                           odds=1.82, value_edge=18.9, confidence=70.0)
        rec = lc.apply_llm_recommendation(
            verdict,
            {"verdict": "modify", "market": "Double Chance",
             "outcome": "Home or Draw", "facts": []},
            candidates=[{"market": "Double Chance",
                         "outcome": "Home or Draw", "odds": 1.25,
                         "value_edge": 12.4, "confidence": 66.0,
                         "raw_prob": 88.0, "implied_prob": 74.0}],
            evidence={})
        self.assertEqual(rec["changed_from"],
                         {"market": "1X2", "outcome": "Home",
                          "market_id": "1", "specifier": "",
                          "odds": 1.82, "value_edge": 18.9,
                          "confidence": 70.0, "raw_prob": 81.2,
                          "implied_prob": 51.3})


class TestTrustFlips(unittest.TestCase):
    """The deciding measure: a fake advisor that improves edge AND
    CLV on taken modifies is trusted; one that does not is not.
    (Synthetic graded data, per the task.)"""

    def test_improving_advisor_is_trusted(self):
        # Engine pick 1X2 Home @1.82 (edge 18.9, close 1.60 -> CLV
        # log(1.82/1.60) = 0.129). Taken modify: Double Chance Home or
        # Draw @1.25 (edge 22.0, close 1.05 -> CLV log(1.25/1.05) =
        # 0.174). Both deciding measures improve.
        engine = {"market": "1X2", "outcome": "Home", "market_id": "1",
                  "specifier": "", "odds": 1.82, "value_edge": 18.9}
        cand = {"market": "Double Chance", "outcome": "Home or Draw",
                "market_id": "10", "specifier": "", "odds": 1.25,
                "value_edge": 22.0, "confidence": 66.0, "raw_prob": 88.0,
                "implied_prob": 74.0}
        verdict = _taken_modify_verdict("sr:match:1", engine, cand)
        closing = _merge_closing(
            _closing("sr:match:1", market_id="1", outcome="Home", odds=1.60),
            {"prices": {"sr:match:1": [
                {"market": "Double Chance", "market_id": "10",
                 "specifier": "", "outcome": "Home or Draw", "odds": 1.05,
                 "retrieved_at": "2026-12-10T17:00:00Z",
                 "kickoff_utc": "2026-12-10T17:45:00Z",
                 "source": "bookie:close", "reference": "bookie_close",
                 "usable": True}]}})
        scores = _scores([_pick("sr:match:1", "W")])
        record = lg.grade_board([verdict], scores, closing)
        self.assertEqual(record["counts"]["taken_modify"], 1)
        self.assertEqual(record["edge_delta"]["n"], 1)
        self.assertAlmostEqual(record["edge_delta"]["mean"], 3.1)
        self.assertEqual(record["clv_delta"]["n"], 1)
        self.assertAlmostEqual(record["clv_delta"]["mean"],
                               round(math.log(1.25 / 1.05)
                                     - math.log(1.82 / 1.60), 4))
        self.assertGreater(record["clv_delta"]["mean"], 0)
        self.assertEqual(record["trust"]["verdict"], "trusted")
        self.assertIn("promotion", record["trust"])
        self.assertIn("none", record["trust"]["promotion"])

    def test_worsening_advisor_is_not_trusted(self):
        # Same setup, but the taken modify LOSES edge (12.4 < 18.9)
        # and CLV (close 1.30 -> log(1.25/1.30) < 0, below 0.129).
        engine = {"market": "1X2", "outcome": "Home", "market_id": "1",
                  "specifier": "", "odds": 1.82, "value_edge": 18.9}
        cand = {"market": "Double Chance", "outcome": "Home or Draw",
                "market_id": "10", "specifier": "", "odds": 1.25,
                "value_edge": 12.4, "confidence": 66.0, "raw_prob": 88.0,
                "implied_prob": 74.0}
        verdict = _taken_modify_verdict("sr:match:1", engine, cand)
        closing = _merge_closing(
            _closing("sr:match:1", market_id="1", outcome="Home", odds=1.60),
            {"prices": {"sr:match:1": [
                {"market": "Double Chance", "market_id": "10",
                 "specifier": "", "outcome": "Home or Draw", "odds": 1.30,
                 "retrieved_at": "2026-12-10T17:00:00Z",
                 "kickoff_utc": "2026-12-10T17:45:00Z",
                 "source": "bookie:close", "reference": "bookie_close",
                 "usable": True}]}})
        scores = _scores([_pick("sr:match:1", "L")])
        record = lg.grade_board([verdict], scores, closing)
        self.assertLess(record["edge_delta"]["mean"], 0)
        self.assertLess(record["clv_delta"]["mean"], 0)
        self.assertEqual(record["trust"]["verdict"], "not_trusted")

    def test_edge_up_clv_down_is_not_trusted(self):
        # Edge improves but CLV does not: BOTH measures must beat the
        # engine alone, so the layer is still not trusted.
        engine = {"market": "1X2", "outcome": "Home", "market_id": "1",
                  "specifier": "", "odds": 1.82, "value_edge": 18.9}
        cand = {"market": "Double Chance", "outcome": "Home or Draw",
                "market_id": "10", "specifier": "", "odds": 1.25,
                "value_edge": 22.0, "confidence": 66.0, "raw_prob": 88.0,
                "implied_prob": 74.0}
        verdict = _taken_modify_verdict("sr:match:1", engine, cand)
        closing = _merge_closing(
            _closing("sr:match:1", market_id="1", outcome="Home", odds=1.60),
            {"prices": {"sr:match:1": [
                {"market": "Double Chance", "market_id": "10",
                 "specifier": "", "outcome": "Home or Draw", "odds": 1.30,
                 "retrieved_at": "2026-12-10T17:00:00Z",
                 "kickoff_utc": "2026-12-10T17:45:00Z",
                 "source": "bookie:close", "reference": "bookie_close",
                 "usable": True}]}})
        scores = _scores([_pick("sr:match:1", "W")])
        record = lg.grade_board([verdict], scores, closing)
        self.assertGreater(record["edge_delta"]["mean"], 0)
        self.assertLess(record["clv_delta"]["mean"], 0)
        self.assertEqual(record["trust"]["verdict"], "not_trusted")


class TestCohortsAndHitRate(unittest.TestCase):
    """Hit rate of recommendations taken vs not taken, on the same
    fixtures and results. Reported, never deciding."""

    def _board(self):
        # 2 taken keeps (W, L), 1 taken modify (W), 2 declined (W, W),
        # 1 not_run (W — must NOT enter either hit rate).
        v1 = _verdict("sr:match:1")
        v1["llm_check"] = {"status": "ran", "recommendation": "keep",
                           "taken": True, "action": "kept",
                           "changed_from": None}
        v2 = _verdict("sr:match:2")
        v2["llm_check"] = {"status": "ran", "recommendation": "keep",
                           "taken": True, "action": "kept",
                           "changed_from": None}
        v3 = _taken_modify_verdict(
            "sr:match:3",
            {"market": "1X2", "outcome": "Home", "market_id": "1",
             "specifier": "", "odds": 1.82, "value_edge": 18.9},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "market_id": "10", "specifier": "", "odds": 1.25,
             "value_edge": 22.0, "confidence": 66.0, "raw_prob": 88.0,
             "implied_prob": 74.0})
        v4 = _verdict("sr:match:4")
        v4["llm_check"] = {"status": "ran", "recommendation": "modify",
                           "taken": False, "action": "kept",
                           "decline_reason": "fact(s) not verifiable",
                           "changed_from": None}
        v5 = _verdict("sr:match:5")
        v5["llm_check"] = {"status": "ran", "recommendation": "modify",
                           "taken": False, "action": "kept",
                           "decline_reason": "fact(s) not verifiable",
                           "changed_from": None}
        v6 = _verdict("sr:match:6")
        v6["llm_check"] = {"status": "not_run",
                           "reason": "not configured",
                           "recommendation": None, "taken": None,
                           "action": None, "changed_from": None}
        return [v1, v2, v3, v4, v5, v6]

    def test_hit_rates_taken_vs_declined(self):
        verdicts = self._board()
        scores = _scores([
            _pick("sr:match:1", "W"), _pick("sr:match:2", "L"),
            _pick("sr:match:3", "W"), _pick("sr:match:4", "W"),
            _pick("sr:match:5", "W"), _pick("sr:match:6", "W"),
        ])
        closing = _merge_closing(
            _closing("sr:match:3", market_id="1", outcome="Home", odds=1.60),
            {"prices": {"sr:match:3": [
                {"market": "Double Chance", "market_id": "10",
                 "specifier": "", "outcome": "Home or Draw", "odds": 1.05,
                 "retrieved_at": "2026-12-10T17:00:00Z",
                 "kickoff_utc": "2026-12-10T17:45:00Z",
                 "source": "bookie:close", "reference": "bookie_close",
                 "usable": True}]}})
        record = lg.grade_board(verdicts, scores, closing)
        self.assertEqual(record["counts"]["short_listed"], 6)
        self.assertEqual(record["counts"]["taken_keep"], 2)
        self.assertEqual(record["counts"]["taken_modify"], 1)
        self.assertEqual(record["counts"]["declined"], 2)
        self.assertEqual(record["counts"]["not_run"], 1)
        # Taken: 3 graded, 2 won (the not_run W is not counted).
        self.assertEqual(record["hit_rate"]["taken"]["n_graded"], 3)
        self.assertEqual(record["hit_rate"]["taken"]["n_win"], 2)
        self.assertAlmostEqual(record["hit_rate"]["taken"]["hit_rate"],
                               2 / 3, places=4)
        # Declined: 2 graded, 2 won.
        self.assertEqual(record["hit_rate"]["declined"]["n_graded"], 2)
        self.assertEqual(record["hit_rate"]["declined"]["hit_rate"], 1.0)
        # The improving modify is trusted (edge +3.1, CLV positive).
        self.assertEqual(record["trust"]["verdict"], "trusted")

    def test_ungraded_fixtures_excluded_from_hit_rate(self):
        verdicts = self._board()
        scores = _scores([
            _pick("sr:match:1", "W"), _pick("sr:match:2", "L"),
            _pick("sr:match:3", "W"), _pick("sr:match:4", "W"),
            _pick("sr:match:5", "W"),
            # sr:match:6 has a pick with no grade row at all.
            {"eventId": "sr:match:6"},
        ])
        record = lg.grade_board(verdicts, scores, {"prices": {}})
        self.assertEqual(record["counts"]["graded"], 5)
        self.assertEqual(record["counts"]["ungraded"], 1)
        self.assertEqual(record["hit_rate"]["taken"]["n_graded"], 3)


class TestNotRunAndMissingData(unittest.TestCase):
    """The check never ran, or the data to grade it is missing: the
    record says so instead of trusting by default."""

    def test_all_not_run_is_insufficient_data(self):
        verdicts = []
        for i in (1, 2):
            v = _verdict("sr:match:%d" % i)
            v["llm_check"] = {"status": "not_run",
                              "reason": "not configured",
                              "recommendation": None, "taken": None,
                              "action": None, "changed_from": None}
            verdicts.append(v)
        record = lg.grade_board(
            verdicts, _scores([_pick("sr:match:1", "W"),
                               _pick("sr:match:2", "L")]),
            {"prices": {}})
        self.assertEqual(record["counts"]["not_run"], 2)
        self.assertEqual(record["trust"]["verdict"], "insufficient_data")
        self.assertIsNone(record["edge_delta"]["mean"])
        self.assertIsNone(record["clv_delta"]["mean"])

    def test_no_close_excludes_fixture_from_clv_mean(self):
        # Taken modify improves edge, but NEITHER side has a closing
        # price and the scoring recorded no CLV: CLV is uncomputable,
        # so trust is insufficient_data, not trusted on edge alone.
        verdict = _taken_modify_verdict(
            "sr:match:1",
            {"market": "1X2", "outcome": "Home", "market_id": "1",
             "specifier": "", "odds": 1.82, "value_edge": 18.9},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "market_id": "10", "specifier": "", "odds": 1.25,
             "value_edge": 22.0, "confidence": 66.0, "raw_prob": 88.0,
             "implied_prob": 74.0})
        record = lg.grade_board([verdict],
                                _scores([_pick("sr:match:1", "W")]),
                                {"prices": {}})
        self.assertEqual(record["edge_delta"]["n"], 1)
        self.assertEqual(record["clv_delta"]["n"], 0)
        self.assertEqual(record["clv_delta"]["n_excluded_no_close"], 1)
        self.assertEqual(record["trust"]["verdict"], "insufficient_data")

    def test_scores_clv_used_when_no_close_entry(self):
        # The shipped pick's CLV is unavailable from closing prices
        # but the scoring recorded one (e.g. a derived close): the
        # module uses it and says so, instead of dropping the fixture.
        verdict = _taken_modify_verdict(
            "sr:match:1",
            {"market": "1X2", "outcome": "Home", "market_id": "1",
             "specifier": "", "odds": 1.82, "value_edge": 18.9},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "market_id": "10", "specifier": "", "odds": 1.25,
             "value_edge": 22.0, "confidence": 66.0, "raw_prob": 88.0,
             "implied_prob": 74.0})
        # Only the ENGINE side has a close entry (1.60).
        closing = _closing("sr:match:1", market_id="1", outcome="Home",
                           odds=1.60)
        shipped_clv = round(math.log(1.25 / 1.05), 4)
        scores = _scores([_pick("sr:match:1", "W", clv_log=shipped_clv)])
        record = lg.grade_board([verdict], scores, closing)
        self.assertEqual(record["clv_delta"]["n"], 1)
        self.assertEqual(record["clv_delta"]["per_fixture"][0]
                         ["shipped_source"], "scores")
        self.assertEqual(record["clv_delta"]["per_fixture"][0]
                         ["engine_source"], "closing_prices")

    def test_in_play_close_is_not_used(self):
        # A closing entry retrieved AFTER kickoff is an in-play price
        # and must not manufacture CLV (same rule as clv.py).
        verdict = _taken_modify_verdict(
            "sr:match:1",
            {"market": "1X2", "outcome": "Home", "market_id": "1",
             "specifier": "", "odds": 1.82, "value_edge": 18.9},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "market_id": "10", "specifier": "", "odds": 1.25,
             "value_edge": 22.0, "confidence": 66.0, "raw_prob": 88.0,
             "implied_prob": 74.0})
        closing = _closing("sr:match:1", market_id="1", outcome="Home",
                           odds=1.60, retrieved_at="2026-12-10T18:00:00Z",
                           kickoff_utc="2026-12-10T17:45:00Z")
        record = lg.grade_board([verdict],
                                _scores([_pick("sr:match:1", "W")]),
                                closing)
        self.assertEqual(record["clv_delta"]["n"], 0)
        self.assertEqual(record["trust"]["verdict"], "insufficient_data")

    def test_verdicts_without_record_are_not_short_listed(self):
        verdict = _verdict("sr:match:1")
        record = lg.grade_board([verdict], _scores([]), {"prices": {}})
        self.assertEqual(record["counts"]["short_listed"], 0)
        self.assertEqual(record["trust"]["verdict"], "insufficient_data")


class TestRecordRoundTrip(unittest.TestCase):
    """The grading record is JSON-safe and writes to disk."""

    def test_write_and_reload(self):
        verdict = _taken_modify_verdict(
            "sr:match:1",
            {"market": "1X2", "outcome": "Home", "market_id": "1",
             "specifier": "", "odds": 1.82, "value_edge": 18.9},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "market_id": "10", "specifier": "", "odds": 1.25,
             "value_edge": 22.0, "confidence": 66.0, "raw_prob": 88.0,
             "implied_prob": 74.0})
        record = lg.grade_board(
            [verdict], _scores([_pick("sr:match:1", "W")]),
            _merge_closing(
                _closing("sr:match:1", market_id="1", outcome="Home",
                         odds=1.60),
                {"prices": {"sr:match:1": [
                    {"market": "Double Chance", "market_id": "10",
                     "specifier": "", "outcome": "Home or Draw",
                     "odds": 1.05,
                     "retrieved_at": "2026-12-10T17:00:00Z",
                     "kickoff_utc": "2026-12-10T17:45:00Z",
                     "source": "bookie:close", "reference": "bookie_close",
                     "usable": True}]}}),
            date="2026-12-10")
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = lg.write_grading_record(record, tmp)
            self.assertTrue(path.endswith("llm_grading_2026-12-10.json"))
            with open(path, encoding="utf-8") as fh:
                reloaded = json.load(fh)
        self.assertEqual(reloaded["trust"]["verdict"], "trusted")
        self.assertEqual(reloaded["date"], "2026-12-10")
        # The record is a plain dict of JSON-safe values.
        json.dumps(record)


if __name__ == "__main__":
    unittest.main()
