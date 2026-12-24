"""Regression tests for the D-20 scored-share floor (10 Dec 2026):
publish the share of markets actually scored in the board header with a
95% floor, and list any "logged only" residue.

The census is exercised through the real module loaded from the repo
copy (files/scored_share.py, resolved from this file's location --
never a run-folder copy), with synthetic run folders in temp dirs.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO_FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_FILES not in sys.path:
    sys.path.insert(0, REPO_FILES)
spec = importlib.util.spec_from_file_location(
    "scored_share", os.path.join(REPO_FILES, "scored_share.py"))
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)


def _market(name, outcomes):
    return {"id": "1", "name": name, "desc": name, "group": "Main",
            "status": 0, "outcomes": outcomes}


def _event(eid, markets):
    return {"eventId": eid, "home": "Home FC", "away": "Away FC",
            "league": "Test League", "kickoff_wat": "2026-12-10 12:00:00+01:00",
            "odds": {"markets": markets}}


def _verdict(eid):
    return {"eventId": eid, "verdict": "SELECTION", "market": "1X2",
            "outcome": "Home", "odds": 1.5}


class ScoredShareCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, "analysis_results"))

    def _write(self, name, obj, sub=""):
        path = os.path.join(self.dir, sub, name) if sub else \
            os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return path

    def _run(self, events, verdicts, candidates):
        """candidates: {filename: {eventId: {'cands': [...]}}}."""
        self._write("events.json", events)
        self._write("verdicts.json", {"verdicts": verdicts})
        for fname, data in (candidates or {}).items():
            self._write(fname, data, sub="analysis_results")
        return ss.compute_scored_share(self.dir)

    def _cand(self, market, outcome):
        return {"market": market, "outcome": outcome, "family": "totals",
                "odds": 1.5}

    def test_share_counts_scored_entries_not_outcomes(self):
        # Fixture 1 offers 1X2 (3 outcomes, 1 entry) + Over/Under 2.5
        # (2 outcomes, 1 entry). Only the 1X2 Home outcome is priced:
        # 1 of 2 entries scored = 50%, not 1 of 5 outcomes.
        events = [_event("sr:match:1", [
            _market("1X2", {"Home": 1.5, "Draw": 4.0, "Away": 6.0}),
            _market("Over/Under", {"Over 2.5": 1.9, "Under 2.5": 1.9}),
        ])]
        verdicts = [_verdict("sr:match:1")]
        cands = {"batch_1_candidates.json": {
            "sr:match:1": {"cands": [self._cand("1X2", "Home")]}}}
        c = self._run(events, verdicts, cands)
        self.assertIsNone(c["unavailable"])
        self.assertEqual(c["markets_offered"], 2)
        self.assertEqual(c["markets_scored"], 1)
        self.assertEqual(c["markets_logged_only"], 1)
        self.assertAlmostEqual(c["scored_share"], 0.5)
        self.assertTrue(c["below_floor"])
        self.assertEqual(c["residue"],
                         [{"market": "Over/Under", "offered": 1,
                           "logged_only": 1, "family": "totals",
                           "stage": "selectable",
                           "reason": "score grid"}])

    def test_at_floor_passes_and_flag_is_absent(self):
        events = [_event("sr:match:1", [
            _market("1X2", {"Home": 1.5, "Draw": 4.0, "Away": 6.0}),
        ])]
        verdicts = [_verdict("sr:match:1")]
        cands = {"batch_1_candidates.json": {
            "sr:match:1": {"cands": [self._cand("1X2", "Home")]}}}
        c = self._run(events, verdicts, cands)
        self.assertAlmostEqual(c["scored_share"], 1.0)
        self.assertFalse(c["below_floor"])
        self.assertEqual(c["residue"], [])
        note = ss.header_note_html(c)
        self.assertIn("At or above the 95% target", note)
        self.assertNotIn("Below the 95% target", note)

    def test_below_floor_flag_and_residue_in_header(self):
        events = [_event("sr:match:1", [
            _market("1X2", {"Home": 1.5, "Draw": 4.0, "Away": 6.0}),
            _market("Over/Under", {"Over 2.5": 1.9, "Under 2.5": 1.9}),
        ])]
        verdicts = [_verdict("sr:match:1")]
        cands = {"batch_1_candidates.json": {
            "sr:match:1": {"cands": [self._cand("1X2", "Home")]}}}
        c = self._run(events, verdicts, cands)
        stat = ss.header_stat_html(c)
        self.assertIn("50.0%", stat)
        note = ss.header_note_html(c)
        self.assertIn("Below the 95% target", note)
        self.assertIn("Over/Under", note)
        self.assertIn("Not checked: 1 markets", note)

    def test_missing_events_is_unavailable_not_zero(self):
        verdicts = [_verdict("sr:match:1")]
        self._write("verdicts.json", {"verdicts": verdicts})
        self._write("batch_1_candidates.json",
                    {"sr:match:1": {"cands": [self._cand("1X2", "Home")]}},
                    sub="analysis_results")
        c = ss.compute_scored_share(self.dir)
        self.assertIsNotNone(c["unavailable"])
        self.assertIsNone(c["scored_share"])
        self.assertEqual(c["markets_offered"], 0)
        self.assertIn("count unavailable", ss.header_note_html(c))

    def test_no_candidate_files_is_unavailable_not_zero(self):
        events = [_event("sr:match:1", [
            _market("1X2", {"Home": 1.5, "Draw": 4.0, "Away": 6.0}),
        ])]
        verdicts = [_verdict("sr:match:1")]
        self._write("events.json", events)
        self._write("verdicts.json", {"verdicts": verdicts})
        c = ss.compute_scored_share(self.dir)
        self.assertIsNotNone(c["unavailable"])
        self.assertIsNone(c["scored_share"])
        self.assertIn("candidate", c["unavailable"])

    def test_verdict_fixture_missing_from_payload_is_listed(self):
        events = [_event("sr:match:1", [
            _market("1X2", {"Home": 1.5, "Draw": 4.0, "Away": 6.0}),
        ])]
        verdicts = [_verdict("sr:match:1"), _verdict("sr:match:2")]
        cands = {"batch_1_candidates.json": {
            "sr:match:1": {"cands": [self._cand("1X2", "Home")]}}}
        c = self._run(events, verdicts, cands)
        self.assertEqual(c["fixtures_analysed"], 2)
        self.assertEqual(c["fixtures_with_payload"], 1)
        self.assertEqual(c["fixtures_without_payload"], ["sr:match:2"])
        # The missing fixture contributes nothing to the denominator.
        self.assertEqual(c["markets_offered"], 1)
        self.assertAlmostEqual(c["scored_share"], 1.0)

    def test_duplicate_offered_entries_count_once(self):
        dup = _market("Over/Under", {"Over 2.5": 1.9, "Under 2.5": 1.9})
        events = [_event("sr:match:1", [dup, dict(dup)])]
        verdicts = [_verdict("sr:match:1")]
        cands = {"batch_1_candidates.json": {
            "sr:match:1": {"cands": [self._cand("Over/Under", "Over 2.5")]}}}
        c = self._run(events, verdicts, cands)
        self.assertEqual(c["markets_offered"], 1)
        self.assertEqual(c["markets_scored"], 1)

    def test_write_scored_share_round_trips(self):
        events = [_event("sr:match:1", [
            _market("1X2", {"Home": 1.5, "Draw": 4.0, "Away": 6.0}),
        ])]
        verdicts = [_verdict("sr:match:1")]
        cands = {"batch_1_candidates.json": {
            "sr:match:1": {"cands": [self._cand("1X2", "Home")]}}}
        self._write("events.json", events)
        self._write("verdicts.json", {"verdicts": verdicts})
        self._write("batch_1_candidates.json",
                    cands["batch_1_candidates.json"],
                    sub="analysis_results")
        c = ss.write_scored_share(self.dir)
        self.assertAlmostEqual(c["scored_share"], 1.0)
        with open(os.path.join(self.dir, "scored_share.json"),
                  encoding="utf-8") as f:
            back = json.load(f)
        self.assertAlmostEqual(back["scored_share"], 1.0)
        self.assertEqual(back["floor"], 0.95)


if __name__ == "__main__":
    unittest.main()
