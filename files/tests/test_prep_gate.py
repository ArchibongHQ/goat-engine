#!/usr/bin/env python3
"""Tests for the combined livescore_prep.gate (issue #6).

The 22:00 prep writer must write the combined gate onto
livescore_prep_<date>.json: Phase A (run_prep) writes its own gate,
Phase B (run_prep_phaseb) combines it with its own gate, and the
starter polls livescore_prep.gate for {prep_ok, prep_partial}.
Before this fix neither phase wrote any gate field into the file —
the gates existed only as return values / stdout — so the starter's
poll could never see one.

Run from the files dir:
  python3 -m unittest tests.test_prep_gate -v
No network: every live path is exercised through injected fetchers.
"""

import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_STAGING = os.path.dirname(_HERE)
if _STAGING not in sys.path:
    sys.path.insert(0, _STAGING)


def _staged_module(name, filename):
    # Load the STAGED module by file path: a plain import can resolve
    # to the live pipeline dir (test_goat_scoring_v4 inserts it at
    # sys.path[0]), which does not carry this fix yet.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(_STAGING, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run_prep_phaseb = _staged_module(
    "livescore_phaseb_staged", "livescore_phaseb.py").run_prep_phaseb
run_prep = _staged_module(
    "livescore_referee_staged", "livescore_referee.py").run_prep

FIXTURES = os.path.join(_HERE, "fixtures")
GOLDEN = 72221462


def _load(name):
    with open(os.path.join(FIXTURES, name)) as f:
        return json.load(f)


def _fixtures_file(tmp, rows):
    path = os.path.join(tmp, "fixtures.json")
    with open(path, "w") as f:
        json.dump(rows, f)
    return path


def _daylist_doc(matches):
    """Minimal unified_sport_matches envelope for the given match rows."""
    return {"doc": [{"event": "unified_sport_matches", "data": {"sport": {
        "realcategories": [{"cc": {"name": "England"}, "tournaments": [
            {"name": "Premier League", "matches": matches}]}]}}} ]}


def _daylist_match(mid, lineup, uts, home_uid=38, away_uid=44):
    return {"_id": mid, "_doctype": "soccer",
            "_dt": {"time": "12:30", "date": "05/12/26", "tz": "UTC",
                    "tzoffset": 0, "uts": uts},
            "teams": {"home": {"name": "Chelsea", "uid": home_uid},
                      "away": {"name": "Liverpool", "uid": away_uid}},
            "coverage": {"lineup": lineup}, "statcoverage": {},
            "status": {"name": "Ended"}, "result": {"home": 3, "away": 0}}


def _rows():
    return [{"eventId": "sr:match:72221462",
             "ko": "2026-12-05 13:30:00+01:00",
             "league": "Premier League", "home": "Chelsea",
             "away": "Liverpool"}]


def _clean_fetcher(feed_path):
    if feed_path.startswith("stats_h2h_versus"):
        return _load("g01_stats_h2h_versus_38_44_72221462.json")
    if feed_path.startswith("stats_match_get"):
        return _load("a09_stats_match_get.json")
    raise AssertionError("unexpected feed %r" % feed_path)


def _failing_match_get(feed_path):
    if feed_path.startswith("stats_h2h_versus"):
        return _load("g01_stats_h2h_versus_38_44_72221462.json")
    raise ValueError("match-get feed down")


def _phase_a_file(tmp, gate=None, fetch_errors=0):
    """A Phase A prep file as run_prep writes it (gate=None = pre-fix)."""
    packet = {"schema_version": 1, "step": "prep", "date": "2026-12-05",
              "families": ["referee", "topcards"],
              "counts": {"fetch_errors": fetch_errors},
              "livescore": {"referee_avg": {}}, "notes": []}
    if gate is not None:
        packet["gate"] = gate
    path = os.path.join(tmp, "livescore_prep_2026-12-05.json")
    with open(path, "w") as f:
        json.dump(packet, f)
    return path


def _read_gate(tmp):
    with open(os.path.join(tmp, "livescore_prep_2026-12-05.json")) as f:
        return json.load(f)


class PhaseAGateTests(unittest.TestCase):
    def test_phase_a_writes_its_gate(self):
        # No enrich cache, empty day-list: every fixture is
        # referee_pending_enrich, no fetch errors -> prep_ok.
        with tempfile.TemporaryDirectory() as tmp:
            fx = _fixtures_file(tmp, _rows())
            packet, gate, path = run_prep(
                "2026-12-05", tmp, fx,
                daylist_fetcher=lambda _d: {"doc": []})
            self.assertEqual(gate, "prep_ok")
            self.assertEqual(packet["gate"], "prep_ok")
            self.assertEqual(_read_gate(tmp)["gate"], "prep_ok")


class PhaseBCombinedGateTests(unittest.TestCase):
    def _run_b(self, tmp, fetcher=_clean_fetcher):
        fx = _fixtures_file(tmp, _rows())
        dl = _daylist_doc([_daylist_match(GOLDEN, 2, 1796473800)])
        return run_prep_phaseb("2026-12-05", tmp, fx, fetcher=fetcher,
                               daylist_fetcher=lambda _d: dl)

    def test_both_ok_combines_to_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            _phase_a_file(tmp, gate="prep_ok")
            packet, gate, _path = self._run_b(tmp)
            self.assertEqual(gate, "prep_ok")  # return stays Phase B gate
            self.assertEqual(packet["gate"], "prep_ok")
            self.assertEqual(_read_gate(tmp)["gate"], "prep_ok")
            self.assertIn(
                "Combined prep gate prep_ok (phase A prep_ok, "
                "phase B prep_ok).", _read_gate(tmp)["notes"])

    def test_phase_a_partial_dominates_clean_phase_b(self):
        with tempfile.TemporaryDirectory() as tmp:
            _phase_a_file(tmp, gate="prep_partial", fetch_errors=1)
            packet, gate, _path = self._run_b(tmp)
            self.assertEqual(gate, "prep_ok")
            self.assertEqual(packet["gate"], "prep_partial")
            self.assertEqual(_read_gate(tmp)["gate"], "prep_partial")

    def test_phase_b_failure_dominates_clean_phase_a(self):
        with tempfile.TemporaryDirectory() as tmp:
            _phase_a_file(tmp, gate="prep_ok")
            packet, gate, _path = self._run_b(tmp, fetcher=_failing_match_get)
            self.assertEqual(gate, "prep_partial")
            self.assertEqual(packet["gate"], "prep_partial")
            self.assertEqual(_read_gate(tmp)["gate"], "prep_partial")

    def test_prefix_packet_gate_derived_from_counts(self):
        # Pre-fix Phase A file: no gate field, Phase A families present.
        # fetch_errors=1 derives prep_partial; 0 derives prep_ok.
        with tempfile.TemporaryDirectory() as tmp:
            _phase_a_file(tmp, gate=None, fetch_errors=1)
            packet, _gate, _path = self._run_b(tmp)
            self.assertEqual(packet["gate"], "prep_partial")
            self.assertEqual(_read_gate(tmp)["gate"], "prep_partial")
        with tempfile.TemporaryDirectory() as tmp:
            _phase_a_file(tmp, gate=None, fetch_errors=0)
            packet, _gate, _path = self._run_b(tmp)
            self.assertEqual(packet["gate"], "prep_ok")
            self.assertEqual(_read_gate(tmp)["gate"], "prep_ok")

    def test_standalone_phase_b_packet_is_partial(self):
        # No Phase A file at all: Phase A never ran, so the combined
        # gate cannot honestly be prep_ok even when Phase B is clean.
        with tempfile.TemporaryDirectory() as tmp:
            packet, gate, _path = self._run_b(tmp)
            self.assertEqual(gate, "prep_ok")
            self.assertEqual(packet["gate"], "prep_partial")
            self.assertEqual(_read_gate(tmp)["gate"], "prep_partial")


if __name__ == "__main__":
    unittest.main()
