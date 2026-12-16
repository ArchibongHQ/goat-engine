#!/usr/bin/env python3
"""Regression tests for F-260 / F-266: the Overnight slip is carried
verbatim from the early pass, never rebuilt from the post-kickoff-
filtered main verdicts.

On 10 Dec 2026 the builder rebuilt Overnight by top_n from the
eligible_early pool — the early legs had kicked off by slip-build
time, so the pool held 1 leg (Santa Fe DNB) while the booker carried
the 10-leg early code KHEXJ6. Slip-merge then failed (booking legs
not in the slips file) and book-verify's shortfall line failed.
The fix: for a category with source early_pass (at the category level
— F-266: the first carry checked inside build, where the config does
not put it — or inside build), carry early_slips.json's Overnight
legs verbatim, never truncated by the stale n:6 / max_legs:6.

Run: python3 -m unittest tests.test_f260_overnight_carry -v
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
# After every early kickoff (00:00-03:07 WAT on 10 Dec): the pool
# build would find nothing, so a carried slip proves the carry path.
REGEN_TIME = "2026-12-10 06:00:00+01:00"


def early_leg(i, odds=1.50):
    """One early-pass Overnight leg, shaped like the real 10 Dec legs
    (kickoff 00:00-03:07 WAT — in the past at regen_time)."""
    return {"eventId": "sr:match:90000%02d" % i,
            "home": "Home %d" % i, "away": "Away %d" % i,
            "league": "Test League",
            "kickoff_wat": "2026-12-10 01:30:00+01:00",
            "market": "Draw No Bet", "market_family": "draw_no_bet",
            "market_id": "11", "specifier": "", "outcome": "Home",
            "odds": odds, "confidence": 90, "raw_prob": 86.6,
            "raw_edge": 24.4, "combined_score": 91.92,
            "pivoted": False, "thin_data": False,
            # Slice A proof fields, derived from confidence/odds:
            # carried legs must pass the same parity gate.
            "c_hat": 90.0, "confidence_calibrated": 90.0,
            "ev_value": 35.0, "lb_chance": 0.85, "lb_ev": 0.275}


class TestOvernightCarry(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="f260-carry-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.cfg = slip_builder.load_config(CONFIG)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write_early_slips(self, n_legs):
        with open(os.path.join(self.dir, "early_slips.json"), "w") as f:
            json.dump({"date": "2026-12-10",
                       "slips": [{"name": "Overnight",
                                  "legs": [early_leg(i)
                                           for i in range(1, n_legs + 1)],
                                  "combined_odds": round(1.50 ** n_legs, 2),
                                  "estimated_hit_rate": 0.05}]}, f)

    def _build(self, cfg=None):
        with mock.patch.dict(os.environ, {"GOAT_RUN_DIR": self.dir}):
            return slip_builder.build_slips(
                [], None, cfg or self.cfg, regen_time=REGEN_TIME)

    def test_category_level_source_carries_ten_legs_verbatim(self):
        # F-260 + F-266: the repo config carries "source": "early_pass"
        # at the CATEGORY level. 10 early legs (more than the stale
        # n:6 / max_legs:6) must arrive verbatim, in order, untruncated.
        self._write_early_slips(10)
        built = self._build()
        legs = built["overnight"]["legs"]
        self.assertEqual(len(legs), 10)
        self.assertEqual([l["eventId"] for l in legs],
                         ["sr:match:90000%02d" % i for i in range(1, 11)])
        self.assertEqual(round(built["overnight"]["combined_odds"], 2),
                         round(1.50 ** 10, 2))
        self.assertTrue(all(l["early_pass_done"] for l in legs))
        self.assertIn("Carried verbatim from the early pass",
                      " ".join(built["overnight"]["notes"]))

    def test_build_level_source_also_carries(self):
        # F-266: a config that puts the source inside build must work
        # too — the check accepts either level.
        cfg = copy.deepcopy(self.cfg)
        for cat in cfg["categories"]:
            if cat["name"] == "overnight":
                del cat["source"]
                cat["build"]["source"] = "early_pass"
        self._write_early_slips(3)
        built = self._build(cfg)
        self.assertEqual(len(built["overnight"]["legs"]), 3)
        self.assertEqual(built["overnight"]["legs"][0]["eventId"],
                         "sr:match:9000001")

    def test_no_early_slip_falls_back_to_pool_build(self):
        # No early_slips.json: the Overnight slip falls back to the
        # pool build (empty here — no verdicts), it does not crash and
        # does not invent legs.
        built = self._build()
        self.assertEqual(built["overnight"]["legs"], [])


if __name__ == "__main__":
    unittest.main()
