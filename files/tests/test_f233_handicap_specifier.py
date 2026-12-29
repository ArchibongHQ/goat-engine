#!/usr/bin/env python3
"""F-233 recurrence (10 Dec 2026): build_batch5.py hardcodes "" as the
handicap_3way candidate specifier — the verdict's top-level specifier,
bookAs.specifier AND the handicap_3way best_line.specifier are ALL ""
so the exact bind can never match.

The 10 Dec recurrence: sr:match:77531726 (AL Mosul v Ghaz Al-Shamal,
Handicap Away (0:1), on the Lottery slip) — the booker bound the
CORRECT market (id 14) using the live specifier "hcp=0:1", so the
booking is right and the verdict is wrong. Root cause: build_batch5
built the candidate with specifier "" although the market desc line
(hx:ax, already parsed) was in hand. The fix derives f"hcp={hx}:{ax}"
from the desc at candidate construction.

The test drives the real build_cands() on a staged minimal run folder
(GOAT_RUN_DIR): the 10 Dec recurrence fixture plus a second desc
variant, proving the specifier derives from the desc line, not from a
constant.

Run targeted only:
    cd files && python3 -m unittest tests.test_f233_handicap_specifier -v
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)

EID = "sr:match:77531726"


def _stage_run(tmp, markets):
    run = os.path.join(tmp, "run")
    os.makedirs(os.path.join(run, "analysis_batches"))
    os.makedirs(os.path.join(run, "raw"))
    json.dump({"eventIds": [EID], "fixtures": [
        {"eventId": EID, "home": "AL Mosul", "away": "Ghaz Al-Shamal",
         "league": "Test League",
         "kickoff_wat": "2026-12-10 12:00:00+01:00"}]},
        open(os.path.join(run, "analysis_batches", "batch_5.json"), "w"))
    json.dump([{"eventId": EID, "odds": {"markets": markets}}],
              open(os.path.join(run, "events.json"), "w"))
    json.dump({}, open(os.path.join(run, "enrichment_v2.json"), "w"))
    json.dump({"blocks": {}}, open(os.path.join(run, "football_data.json"), "w"))
    json.dump({}, open(os.path.join(run, "msport_comparison.json"), "w"))
    json.dump({}, open(os.path.join(run, "coverage.json"), "w"))
    # Hard gate fixture: build_batch5 now fails closed without
    # a ready AI Mode enrichment record, so the staged run
    # carries the positive ready fixture for this fixture.
    # The gate itself is unchanged.
    sys.path.insert(0, HERE)
    from hard_gate_fixture import write_ready_gate
    write_ready_gate(run, board_date="2026-12-10",
                     generation_id="gen1", event_id=EID)
    return run


def _load_driver(run):
    # build_batch5 captures GOAT_RUN_DIR at import (BASE). Scope
    # the variable to the load and restore the caller value:
    # leaving it set pointed every later test in the shard at
    # this deleted staging dir (suite pollution, 20 Dec 2026).
    old = os.environ.get("GOAT_RUN_DIR")
    os.environ["GOAT_RUN_DIR"] = run
    try:
        spec = importlib.util.spec_from_file_location(
            "build_batch5_f233", os.path.join(STAGE, "build_batch5.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        if old is None:
            os.environ.pop("GOAT_RUN_DIR", None)
        else:
            os.environ["GOAT_RUN_DIR"] = old


class TestHandicap3waySpecifier(unittest.TestCase):
    def _h3_cands(self, markets):
        with tempfile.TemporaryDirectory() as tmp:
            run = _stage_run(tmp, markets)
            mod = _load_driver(run)
            cands = mod.build_cands(EID, mod.build_model(EID))
            return [c for c in cands if c["family"] == "handicap_3way"]

    def test_recurrence_fixture_carries_hcp_0_1(self):
        # The 10 Dec recurrence, verbatim: desc "Handicap 0:1".
        markets = [{"name": "Handicap", "desc": "Handicap 0:1", "id": 14,
                    "outcomes": {"Home (0:1)": 3.5, "Draw (0:1)": 3.8,
                                 "Away (0:1)": 1.9}}]
        h3 = self._h3_cands(markets)
        self.assertEqual(len(h3), 3)
        for c in h3:
            self.assertEqual(c["specifier"], "hcp=0:1", c)
        self.assertEqual(
            [c["outcome"] for c in h3],
            ["Home (0:1)", "Draw (0:1)", "Away (0:1)"])

    def test_specifier_derives_from_desc_not_constant(self):
        # A different desc line must yield a different specifier.
        markets = [{"name": "Handicap", "desc": "Handicap 2:0", "id": 14,
                    "outcomes": {"Home (2:0)": 1.9, "Draw (2:0)": 3.8,
                                 "Away (2:0)": 4.2}}]
        h3 = self._h3_cands(markets)
        self.assertEqual(len(h3), 3)
        for c in h3:
            self.assertEqual(c["specifier"], "hcp=2:0", c)

    def test_no_handicap_3way_candidate_has_empty_specifier(self):
        markets = [{"name": "Handicap", "desc": "Handicap 0:1", "id": 14,
                    "outcomes": {"Home (0:1)": 3.5, "Draw (0:1)": 3.8,
                                 "Away (0:1)": 1.9}}]
        h3 = self._h3_cands(markets)
        self.assertTrue(h3)
        self.assertTrue(all(c["specifier"] for c in h3))
