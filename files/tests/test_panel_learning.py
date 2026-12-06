#!/usr/bin/env python3
"""D15 + D21 tests: log-loss primary headlines, discrimination backtest,
rolling windows, predictability trend (panel.py + learning.py).

learning.py imports closing_odds / clv / grading / scoring at top; they
are stubbed here (only the names used at import time matter — the new
functions under test are pure).
"""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Stub lifecycle: these stubs must not leak into the single-process gate
# suite (tests/run_tests.py discovers everything in one process). Save
# whether each module pre-existed and the original value of every
# attribute about to be overwritten, so both hazards are undone after
# `import learning` / `import panel` below: a pre-existing REAL module
# gets its attributes back, and a stub created here is removed from
# sys.modules entirely. learning.py / panel.py already hold direct
# references to the stub objects, so the restore does not change what
# they use.
_MISSING = object()  # sentinel: attribute did not exist before patching
_stubbed_names = ("closing_odds", "clv", "grading", "scoring")
_patched_attrs = {
    "closing_odds": ("movement",),
    "clv": ("clv_linear", "clv_log", "load_fd_dryrun",
            "load_fd_consensus_index"),
    "grading": (),
    "scoring": (),
}
_preexisted = {name: name in sys.modules for name in _stubbed_names}
_saved_attrs = {}
for _name in _stubbed_names:
    sys.modules.setdefault(_name, types.ModuleType(_name))
    for _attr in _patched_attrs[_name]:
        _saved_attrs[(_name, _attr)] = getattr(sys.modules[_name], _attr,
                                                _MISSING)
sys.modules["closing_odds"].movement = lambda a, b: None
sys.modules["clv"].clv_linear = lambda a, b: None
sys.modules["clv"].clv_log = lambda a, b: None
sys.modules["clv"].load_fd_dryrun = lambda *a: {}
sys.modules["clv"].load_fd_consensus_index = lambda *a: ({}, {})

# Same hazard one hop further out: learning.py / panel.py are imported
# while the stubs above are installed, so the cached modules are bound
# to them (e.g. learning.clv_mod is the stub clv whose functions return
# None). Record whether they pre-existed so they can be dropped below
# when this file caused their import.
_preexisted_consumer = {name: name in sys.modules
                        for name in ("learning", "panel")}

import learning
import panel

# Restore: pre-existing modules get their original attributes back (or
# the attribute deleted if it did not exist before); stubs created here
# are removed from sys.modules so a later import loads the real module.
for _name in _stubbed_names:
    if _preexisted[_name]:
        for _attr in _patched_attrs[_name]:
            _saved = _saved_attrs[(_name, _attr)]
            if _saved is _MISSING:
                delattr(sys.modules[_name], _attr)
            else:
                setattr(sys.modules[_name], _attr, _saved)
    else:
        sys.modules.pop(_name, None)
del _preexisted, _saved_attrs
# Drop the stub-bound `learning` / `panel` modules themselves when this
# file caused their import, so a later `import learning` / `import panel`
# loads them fresh against the restored real deps. This file's own tests
# keep using the module objects via the `learning` / `panel` globals.
for _name, _existed in _preexisted_consumer.items():
    if not _existed:
        sys.modules.pop(_name, None)
del _preexisted_consumer


def _picks():
    return [
        {"grade": {"outcome": "W"}, "raw_prob": 70, "odds": 1.5},
        {"grade": {"outcome": "L"}, "raw_prob": 60, "odds": 2.0},
        {"grade": {"outcome": "W"}, "raw_prob": 80, "odds": 1.3},
        {"grade": {"outcome": "L"}, "raw_prob": 55, "odds": 2.2},
    ]


def _triple_rows(n=300, fav_prob=0.6, fav_win_rate=0.7, start="2026-11-04"):
    """Synthetic scored 1X2 rows: market triple with a favourite that
    wins fav_win_rate of the time. Dates spread over 40 days."""
    from datetime import date, timedelta
    rows = []
    base = date.fromisoformat(start)
    for i in range(n):
        d = base + timedelta(days=i % 40)
        fav_wins = (i % 10) < int(fav_win_rate * 10)
        rows.append({
            "date": d.isoformat(),
            "market_probs": (fav_prob, 0.25, 1.0 - fav_prob - 0.25),
            "outcome": "home" if fav_wins else "away",
        })
    return rows


class TestHeadlineMetricsD15(unittest.TestCase):
    def test_primary_metric_is_log_loss(self):
        self.assertEqual(panel.PRIMARY_GATE_METRIC, "log_loss")
        self.assertEqual(panel.SECONDARY_GATE_METRIC, "brier")
        self.assertEqual(panel.REPORTING_METRIC, "rps")

    def test_headline_puts_logloss_first(self):
        block = panel.headline_metrics(_picks())
        self.assertEqual(block["primary_metric"], "log_loss")
        h = block["headline"]
        self.assertIsNotNone(h["logloss_ours"])
        self.assertIsNotNone(h["logloss_market"])
        self.assertIsNotNone(h["brier_ours"])
        self.assertIsNone(h["rps"])
        self.assertIn("reporting secondary", h["rps_note"])

    def test_logloss_skill_accessor(self):
        ours, mkt, skill, n = panel.logloss_skill_for_picks(_picks())
        self.assertEqual(n, 4)
        self.assertAlmostEqual(skill, 1.0 - ours / mkt, places=3)

    def test_rps_1x2_reporting_only(self):
        # Perfect forecast scores 0; a draw-actual vs home-heavy scores > 0.
        self.assertAlmostEqual(panel.rps_1x2((1.0, 0.0, 0.0), "home"), 0.0)
        self.assertGreater(panel.rps_1x2((0.8, 0.1, 0.1), "draw"), 0.0)
        with self.assertRaises(ValueError):
            panel.rps_1x2((0.5, 0.3, 0.2), "over")


class TestDiscriminationBacktest(unittest.TestCase):
    def test_insufficient_data_below_min_n(self):
        # Only 1 scored day exists: the backtest CANNOT run yet, and the
        # TODO must say RPS targets stay.
        rows = _triple_rows(n=100)
        res = panel.discrimination_backtest(
            [r["market_probs"] for r in rows],
            [r["market_probs"] for r in rows],
            [(1 / 3, 1 / 3, 1 / 3)] * 100,
            [r["outcome"] for r in rows])
        self.assertEqual(res["status"], "insufficient_data")
        self.assertIn("do NOT delete any RPS target", res["todo"])

    def test_backtest_runs_at_min_n(self):
        rows = _triple_rows(n=300)
        # Genuinely better model with VARYING probabilities (a constant
        # model gives a zero-variance separation, which is inconclusive
        # by construction — the backtest says so honestly).
        model = []
        for i, r in enumerate(rows):
            if r["outcome"] == "home":
                model.append((0.85, 0.10, 0.05) if i % 2 == 0
                             else (0.70, 0.20, 0.10))
            else:
                model.append((0.05, 0.10, 0.85) if i % 2 == 0
                             else (0.10, 0.20, 0.70))
        res = panel.discrimination_backtest(
            model, [r["market_probs"] for r in rows],
            [(1 / 3, 1 / 3, 1 / 3)] * 300,
            [r["outcome"] for r in rows])
        self.assertEqual(res["status"], "ok")
        self.assertIn("logloss", res)
        self.assertIn("rps", res)
        self.assertIn(res["verdict"][:9], ("CONFIRMED", "NOT CONFI"))
        self.assertGreater(res["logloss"]["standardised_separation"], 0)


class TestGateMetricSummary(unittest.TestCase):
    def test_logloss_first_over_outcome_rows(self):
        rows = [
            {"date": "2026-12-01", "p_raw": 0.7, "fair": 0.65, "outcome": 1},
            {"date": "2026-12-01", "p_raw": 0.6, "fair": 0.65, "outcome": 0},
            {"date": "2026-12-01", "p_raw": 0.7, "fair": 0.65,
             "outcome": "push"},
        ]
        s = learning.gate_metric_summary(rows)
        self.assertEqual(s["n"], 2)
        self.assertEqual(s["n_excluded_push_or_half"], 1)
        self.assertEqual(s["primary_metric"], "log_loss")
        self.assertIsNotNone(s["logloss_ours"])
        self.assertIsNotNone(s["brier_ours"])


class TestRollingWindows(unittest.TestCase):
    def test_trailing_windows(self):
        dates = ["2026-11-04", "2026-12-03"]
        wins = learning.rolling_windows(dates, window_days=30, step_days=7)
        self.assertEqual(wins[0]["label"], "current")
        self.assertEqual(wins[0]["window_end"], "2026-12-03")
        self.assertEqual(wins[0]["window_start"], "2026-11-04")
        # Trailing, not cumulative: the second window ends 7 days earlier.
        self.assertEqual(wins[1]["window_end"], "2026-11-26")
        self.assertEqual(wins[1]["window_start"], "2026-10-28")

    def test_empty_dates(self):
        self.assertEqual(learning.rolling_windows([]), [])

    def test_rows_in_window(self):
        rows = [{"date": "2026-11-10"}, {"date": "2026-12-01"},
                {"date": "2026-12-03"}]
        got = learning.rows_in_window(rows, "2026-11-04", "2026-12-03")
        self.assertEqual(len(got), 3)
        got2 = learning.rows_in_window(rows, "2026-12-01", "2026-12-03")
        self.assertEqual(len(got2), 2)

    def test_window_summaries_measurement_only_below_min_n(self):
        rows = [{"date": "2026-12-01", "p_raw": 0.7, "fair": 0.65,
                 "outcome": 1}] * 10
        out = learning.rolling_window_summaries(rows)
        self.assertEqual(out["windows"][0]["status"], "measurement_only")
        self.assertEqual(out["window_days"], 30)
        self.assertIn("never fitted on", out["note"])

    def test_window_summaries_ok_at_min_n(self):
        rows = [{"date": "2026-12-01", "p_raw": 0.7, "fair": 0.65,
                 "outcome": 1 if i % 2 else 0} for i in range(300)]
        out = learning.rolling_window_summaries(rows)
        self.assertEqual(out["windows"][0]["status"], "ok")
        self.assertEqual(out["windows"][0]["n"], 300)


class TestPredictabilityTrend(unittest.TestCase):
    def test_trend_rises_with_favourite_strength(self):
        # Early window: weak favourites winning 60%; late window: strong
        # favourites winning 90% -> rising trend.
        early = _triple_rows(n=150, fav_prob=0.5, fav_win_rate=0.6,
                             start="2026-11-04")
        late = _triple_rows(n=150, fav_prob=0.7, fav_win_rate=0.9,
                            start="2026-11-24")
        # Re-date: early rows in Nov, late rows in Dec, so windows separate.
        from datetime import date, timedelta
        for i, r in enumerate(early):
            r["date"] = (date(2026, 11, 4) + timedelta(days=i % 15)).isoformat()
        for i, r in enumerate(late):
            r["date"] = (date(2026, 11, 24) + timedelta(days=i % 10)).isoformat()
        res = panel.predictability_trend(early + late, window_days=15,
                                         step_days=7, min_n=10)
        self.assertGreater(len(res["windows"]), 1)
        self.assertEqual(res["trend"]["direction"], "rising")
        self.assertGreater(res["trend"]["delta_pts"], 0)

    def test_caveats_always_present(self):
        res = panel.predictability_trend(_triple_rows(n=50))
        caveats = " ".join(res["caveats"])
        self.assertIn("NOT rising edge", caveats)
        self.assertIn("11 MAJOR leagues", caveats)
        self.assertIn("never changes a pick", caveats)

    def test_single_window_no_trend_yet(self):
        # All rows on one date -> a single trailing window -> no trend.
        rows = [{"date": "2026-12-01", "market_probs": (0.6, 0.25, 0.15),
                 "outcome": "home" if i % 10 < 7 else "away"}
                for i in range(50)]
        res = panel.predictability_trend(rows, min_n=10)
        self.assertEqual(len(res["windows"]), 1)
        self.assertEqual(res["trend"]["direction"],
                         "single window — no trend yet")

    def test_bad_rows_skipped(self):
        rows = [{"date": "2026-12-01", "market_probs": (0.5, 0.3, 0.2),
                 "outcome": "home"},
                {"date": "2026-12-01", "market_probs": None,
                 "outcome": "home"},
                {"date": "2026-12-01", "market_probs": (0.5, 0.3, 0.2),
                 "outcome": "bogus"}]
        res = panel.predictability_trend(rows, min_n=1)
        self.assertEqual(res["rows_skipped"], 2)
        self.assertEqual(res["windows"][0]["n"], 1)


if __name__ == "__main__":
    unittest.main()
