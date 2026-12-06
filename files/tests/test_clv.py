#!/usr/bin/env python3
"""D7 tests: CLV vs the no-vig close (clv.py).

Stubs grading / oracle_clv / sharp_closing in sys.modules: clv.py
imports them at top, and the live versions pull in call_counter etc.
The stubs implement the small faithful arithmetic clv.py needs; the
no-vig functions under test use goat_pricing (real, in this dir).
"""
import math
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# --- stubs (installed before importing clv) ---
# Save any pre-existing entries first: these stubs must not leak into the
# single-process gate suite (tests/run_tests.py discovers everything in
# one process). They are restored right after `import clv` below.
# `_saved_clv` covers `clv` itself: see the restore block below.
_saved_stubbed = {name: sys.modules.get(name)
                  for name in ("oracle_clv", "grading", "sharp_closing")}
_saved_clv = sys.modules.get("clv")
_oclv = types.ModuleType("oracle_clv")


def _clv_log(a, b):
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if a <= 1.0 or b <= 1.0:
        return None
    return math.log(a / b)


def _clv_linear(a, b):
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if a <= 1.0 or b <= 1.0:
        return None
    return a / b - 1.0


_oclv.clv_log = _clv_log
_oclv.clv_linear = _clv_linear
_oclv.clv_pct = lambda a, b: (100.0 * _clv_log(a, b)
                             if _clv_log(a, b) is not None else None)
_oclv.parse_utc = lambda v: None
_oclv.snapshots_before_kickoff = lambda rows, ko: []
_oclv.mean_clv = lambda rows: {}
sys.modules["oracle_clv"] = _oclv

_grading = types.ModuleType("grading")


def _devig_1x2_method(h, d, a, method="proportional"):
    inv = [1.0 / h, 1.0 / d, 1.0 / a]
    s = sum(inv)
    return (inv[0] / s, inv[1] / s, inv[2] / s, "proportional", None)


_grading.devig_1x2_method = _devig_1x2_method
_grading.dc_fair_odds_from_1x2 = lambda ph, pd, pa: {
    "1X": 1.0 / (ph + pd), "12": 1.0 / (1.0 - pd), "X2": 1.0 / (pd + pa)}
_grading.dnb_fair_odds = lambda pw, pd: (1.0 - pd) / pw
sys.modules["grading"] = _grading

_sharp = types.ModuleType("sharp_closing")
_sharp.QUALITY_KICKOFF_PROXY = "KICKOFF_PROXY"
_sharp.sharp_price_for_outcome = lambda close, outcome: None
sys.modules["sharp_closing"] = _sharp

import clv

# Restore sys.modules: clv.py already holds direct references to the stub
# objects, so this does not change what clv uses — it only lets later test
# files import the real grading / sharp_closing / oracle_clv instead of
# the stubs (which lack e.g. grade_goat_pick and record_discovery_call).
for _name, _mod in _saved_stubbed.items():
    if _mod is None:
        sys.modules.pop(_name, None)
    else:
        sys.modules[_name] = _mod
del _saved_stubbed
# `clv` itself was imported while the stubs were installed, so the cached
# module is bound to them (e.g. its oclv.parse_utc is the stub that always
# returns None, which makes match_closing_price drop every entry for any
# later file that imports clv). Restoring the three names above is not
# enough on its own: if this file caused that import, drop the cached
# module so a later `import clv` loads it fresh against the restored real
# deps. test_clv's own tests keep using the module object via the global
# `clv`, so this does not change what they test.
if _saved_clv is None:
    sys.modules.pop("clv", None)
else:
    sys.modules["clv"] = _saved_clv
del _saved_clv


class TestFairCloseOdds(unittest.TestCase):
    def test_power_fair_close(self):
        # Coventry close [2.44, 3.59, 3.03]: power p_home 0.403633.
        fair = clv.fair_close_odds([2.44, 3.59, 3.03], "Home")
        self.assertAlmostEqual(fair, 1.0 / 0.403633, places=3)

    def test_proportional_differs_from_power(self):
        power = clv.fair_close_odds([2.44, 3.59, 3.03], "Home", method="power")
        prop = clv.fair_close_odds([2.44, 3.59, 3.03], "Home", method="proportional")
        self.assertNotEqual(power, prop)
        self.assertLess(power, prop)  # favourite fair odds lower under power

    def test_bad_inputs_return_none(self):
        self.assertIsNone(clv.fair_close_odds([2.0, 3.0], "Home"))
        self.assertIsNone(clv.fair_close_odds([1.0, 3.0, 4.0], "Home"))
        self.assertIsNone(clv.fair_close_odds([2.0, 3.0, 4.0], "Over"))
        self.assertIsNone(clv.fair_close_odds(None, "Home"))
        self.assertIsNone(clv.fair_close_odds([2.0, 3.0, 4.0], "Home",
                                              method="bogus"))


class TestClvVsNoVigClose(unittest.TestCase):
    def test_positive_when_taken_beats_fair_close(self):
        # Took 2.60; fair close 2.4775 -> positive no-vig CLV.
        rec = clv.clv_vs_no_vig_close({"odds": 2.60, "outcome": "Home"},
                                      [2.44, 3.59, 3.03])
        self.assertEqual(rec["clv_no_vig"], "available")
        self.assertGreater(rec["clv_log_no_vig"], 0.0)
        self.assertAlmostEqual(rec["clv_log_no_vig"], math.log(2.60 / rec["closing_odds_fair"]), places=3)
        self.assertEqual(rec["basis"], "no-vig close (power de-vig)")
        self.assertEqual(rec["devig_method"], "power")

    def test_negative_when_taken_worse_than_fair_close(self):
        rec = clv.clv_vs_no_vig_close({"odds": 2.20, "outcome": "Home"},
                                      [2.44, 3.59, 3.03])
        self.assertEqual(rec["clv_no_vig"], "available")
        self.assertLess(rec["clv_log_no_vig"], 0.0)

    def test_stricter_than_raw_close(self):
        # Raw close 2.44 vs taken 2.50: raw CLV positive, but the fair
        # close is 2.4775 — the no-vig CLV is smaller (margin removed).
        rec = clv.clv_vs_no_vig_close({"odds": 2.50, "outcome": "Home"},
                                      [2.44, 3.59, 3.03])
        raw = math.log(2.50 / 2.44)
        self.assertGreater(raw, rec["clv_log_no_vig"])
        self.assertGreater(rec["clv_log_no_vig"], 0.0)

    def test_missing_triple_is_not_available_never_zero(self):
        rec = clv.clv_vs_no_vig_close({"odds": 2.50, "outcome": "Home"}, None)
        self.assertEqual(rec["clv_no_vig"], "not_available")
        self.assertNotIn("clv_log_no_vig", rec)
        rec2 = clv.clv_vs_no_vig_close({"odds": None, "outcome": "Home"},
                                       [2.44, 3.59, 3.03])
        self.assertEqual(rec2["clv_no_vig"], "not_available")


class TestMeanClvNoVig(unittest.TestCase):
    def test_mean_and_coverage(self):
        rows = [
            clv.clv_vs_no_vig_close({"odds": 2.60, "outcome": "Home"},
                                    [2.44, 3.59, 3.03]),
            clv.clv_vs_no_vig_close({"odds": 2.20, "outcome": "Home"},
                                    [2.44, 3.59, 3.03]),
            clv.clv_vs_no_vig_close({"odds": 2.50, "outcome": "Home"}, None),
        ]
        m = clv.mean_clv_no_vig(rows)
        self.assertEqual(m["n_picks"], 3)
        self.assertEqual(m["n_with_no_vig_close"], 2)
        self.assertAlmostEqual(m["no_vig_close_coverage"], 2 / 3, places=4)
        self.assertIsNotNone(m["mean_clv_log_no_vig"])
        self.assertEqual(m["by_devig_method"]["power"]["n"], 2)

    def test_empty_rows(self):
        m = clv.mean_clv_no_vig([])
        self.assertEqual(m["n_picks"], 0)
        self.assertIsNone(m["mean_clv_log_no_vig"])


class TestFdDerivationUsesLiveDevig(unittest.TestCase):
    def test_dc_derivation_defaults_to_power(self):
        row = {"AvgCH": 2.44, "AvgCD": 3.59, "AvgCA": 3.03}
        pick = {"market_family": "double_chance", "outcome": "Home or Draw",
                "specifier": ""}
        block = {"covered": True, "division": "E0",
                 "home_team": {"football_data_name": "Coventry"},
                 "away_team": {"football_data_name": "Ipswich"}}
        index = {("E0", "Coventry", "Ipswich", "2026-12-01"): row}
        entry, reason = clv.closing_price_from_football_data(
            pick, index, {"latest_date_by_division": {}}, block, "2026-12-01")
        self.assertIsNone(reason)
        self.assertTrue(entry["derived_from_closing_1x2_fair"])
        self.assertEqual(entry["consensus"]["devig_method"], "power")
        # Power 1X fair: 1/(0.403633+0.27253) = 1.479...
        self.assertAlmostEqual(entry["odds"], 1.0 / (0.403633 + 0.27253), places=2)


if __name__ == "__main__":
    unittest.main()
