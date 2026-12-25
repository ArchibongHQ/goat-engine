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

import claimed_probability as cp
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


def _claimed_pick(i, outcome, fraction, odds, source="verdict"):
    ident = {"event_id": "sr:match:%d" % i, "market": "Over/Under",
             "specifier": "2.5", "outcome": "Over"}
    return {"eventId": ident["event_id"], "market": ident["market"],
            "specifier": "2.5", "outcome": "Over",
            "chosen_engine": "goat",
            "grade": {"outcome": outcome},
            # raw_prob rides along as a refused substitute: panel p
            # comes only from the signed claimed fraction below.
            "raw_prob": fraction * 100, "odds": odds,
            "claimed_probability": cp.build_claimed_probability(
                probability_fraction=fraction, chosen_engine="goat",
                identity=ident, board_date="2026-12-26",
                generation_id="gen-1", generation_binding_limit=None,
                signed_at_wat="2026-12-26T01:00:00+01:00",
                source_card_field="clean.probability",
                probability_source=source)}


def _picks():
    # Lawful complete denominator: every decisive row carries a
    # present, valid, unconditional-win signed claimed fraction on
    # exact identity. A raw_prob-only row is missing claimed state
    # and nulls the headline (pinned in the lane805 class below).
    return [_claimed_pick(1, "W", 0.70, 1.5),
            _claimed_pick(2, "L", 0.60, 2.0),
            _claimed_pick(3, "W", 0.80, 1.3),
            _claimed_pick(4, "L", 0.55, 2.2)]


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
        # Exact hand arithmetic over claimed fractions
        # (.70 W, .60 L, .80 W, .55 L) and raw implied 1/odds.
        self.assertEqual(h["logloss_ours"], 0.573654)
        self.assertEqual(h["logloss_market"], 0.491778)
        self.assertEqual(h["logloss_skill"], -0.1665)
        self.assertEqual(h["brier_ours"], 0.198125)
        self.assertEqual(h["brier_market"], 0.155244)
        self.assertEqual(block["claimed_denominator"], 4)
        self.assertEqual(block["claimed_present"], 4)
        self.assertEqual(block["claimed_missing"], 0)
        self.assertEqual(block["brier_status"], "complete")
        self.assertEqual(block["log_loss_status"], "complete")
        self.assertIsNone(h["rps"])
        self.assertIn("reporting secondary", h["rps_note"])

    def test_logloss_skill_accessor(self):
        ours, mkt, skill, n = panel.logloss_skill_for_picks(_picks())
        self.assertEqual((ours, mkt, skill, n),
                         (0.573654, 0.491778, -0.1665, 4))

    def test_rps_1x2_reporting_only(self):
        # Perfect forecast scores 0; a draw-actual vs home-heavy scores > 0.
        self.assertAlmostEqual(panel.rps_1x2((1.0, 0.0, 0.0), "home"), 0.0)
        self.assertGreater(panel.rps_1x2((0.8, 0.1, 0.1), "draw"), 0.0)
        with self.assertRaises(ValueError):
            panel.rps_1x2((0.5, 0.3, 0.2), "over")


class TestHeadlineClaimedDenominatorLane805(unittest.TestCase):
    """Headline null rules: no subset mean, no invented probability.

    Partial, stopped, duplicate, and empty claimed state print
    headline log-loss and Brier null beside denominator counts.
    A present subset may print only in labelled diagnostic fields.
    """

    def _assert_headline_null(self, block):
        h = block["headline"]
        for key in ("logloss_ours", "logloss_market", "logloss_skill",
                    "brier_ours", "brier_market", "brier_skill"):
            self.assertIsNone(h[key], key)

    def test_raw_prob_only_never_substitutes(self):
        picks = _picks()
        for pick in picks:
            del pick["claimed_probability"]
        block = panel.headline_metrics(picks)
        self._assert_headline_null(block)
        self.assertEqual(block["claimed_denominator"], 4)
        self.assertEqual(block["claimed_present"], 0)
        self.assertEqual(block["claimed_missing"], 4)
        self.assertEqual(block["brier_status"], "partial")
        self.assertEqual(block["log_loss_status"], "partial")
        self.assertEqual(block["present_subset_n"], 0)
        self.assertIsNone(block["logloss_present_subset_mean"])

    def test_partial_nulls_headline_subset_diagnostic_only(self):
        picks = _picks()
        del picks[3]["claimed_probability"]
        block = panel.headline_metrics(picks)
        self._assert_headline_null(block)
        self.assertEqual(block["claimed_denominator"], 4)
        self.assertEqual(block["claimed_present"], 3)
        self.assertEqual(block["claimed_missing"], 1)
        self.assertEqual(block["brier_status"], "partial")
        self.assertEqual(block["present_subset_n"], 3)
        self.assertEqual(block["present_subset_label"],
                         "partial subset diagnostic only, not headline")
        self.assertEqual(block["logloss_present_subset_mean"], 0.498703)
        self.assertEqual(block["brier_present_subset_mean"], 0.163333)

    def test_duplicate_identity_stops_no_subset_mean(self):
        picks = _picks()
        block = panel.headline_metrics(picks + [picks[0]])
        self._assert_headline_null(block)
        self.assertEqual(block["claimed_denominator"], 5)
        self.assertEqual(block["claimed_present"], 5)
        self.assertEqual(block["brier_status"], "stopped")
        self.assertEqual(block["log_loss_status"], "stopped")
        self.assertEqual(block["present_subset_n"], 0)
        self.assertEqual(block["present_subset_label"],
                         "stopped duplicate identity, no subset mean")
        self.assertIsNone(block["logloss_present_subset_mean"])
        self.assertIsNone(block["brier_present_subset_mean"])

    def test_unknown_basis_stops_headline(self):
        picks = [_picks()[0],
                 _claimed_pick(2, "L", 0.60, 2.0, source="mystery")]
        block = panel.headline_metrics(picks)
        self._assert_headline_null(block)
        self.assertEqual(block["claimed_denominator"], 2)
        self.assertEqual(block["claimed_present"], 1)
        self.assertEqual(block["claimed_invalid"], 1)
        self.assertEqual(block["brier_status"], "stopped")
        self.assertEqual(block["present_subset_label"],
                         "stopped claimed state, subset diagnostic "
                         "only, not headline")

    def test_empty_denominator_null_never_zero(self):
        block = panel.headline_metrics([])
        self._assert_headline_null(block)
        self.assertEqual(block["n"], 0)
        self.assertEqual(block["claimed_denominator"], 0)
        self.assertEqual(block["claimed_present"], 0)
        self.assertEqual(block["brier_status"], "not_applicable")
        self.assertEqual(block["log_loss_status"], "not_applicable")
        self.assertEqual(block["present_subset_n"], 0)
        self.assertEqual(block["present_subset_label"],
                         "empty denominator, no subset mean")
        self.assertIsNone(block["logloss_present_subset_mean"])

    def test_push_only_excluded_empty_denominator(self):
        pick = _picks()[0]
        pick["grade"] = {"outcome": "P"}
        block = panel.headline_metrics([pick])
        self._assert_headline_null(block)
        self.assertEqual(block["claimed_denominator"], 0)
        self.assertEqual(block["claimed_excluded"], 1)
        self.assertEqual(block["brier_status"], "not_applicable")
        self.assertEqual(block["present_subset_label"],
                         "empty denominator, no subset mean")


class TestPanelMarketDenominatorLane816(unittest.TestCase):
    """Market price is part of the headline denominator.

    A decisive present-claim row without a finite taken price
    above 1 must null the headline by name. The valid-price rows
    may print only as a labelled diagnostic subset with its own
    count, never as a complete headline over the full claimed
    denominator. String odds refuse by name, never raise.
    """

    def _assert_headline_null(self, block):
        h = block["headline"]
        for key in ("logloss_ours", "logloss_market", "logloss_skill",
                    "brier_ours", "brier_market", "brier_skill"):
            self.assertIsNone(h[key], key)

    def test_bad_odds_beside_complete_claimed_null_headline(self):
        cases = [(None, "missing"), (0, "invalid"),
                 (1.0, "invalid"), (0.95, "invalid"),
                 (-2.0, "invalid"), (True, "invalid"),
                 ("2.0", "invalid"), (float("inf"), "invalid"),
                 (float("nan"), "invalid")]
        for odds, state in cases:
            with self.subTest(odds=repr(odds)):
                picks = _picks()
                picks[3]["odds"] = odds
                block = panel.headline_metrics(picks)
                self._assert_headline_null(block)
                self.assertEqual(block["n"], 4)
                self.assertEqual(block["claimed_denominator"], 4)
                self.assertEqual(block["claimed_present"], 4)
                self.assertEqual(block["claimed"]["brier_status"],
                                 "complete")
                self.assertEqual(block["brier_status"], "partial")
                self.assertEqual(block["log_loss_status"], "partial")
                self.assertEqual(block["market_status"], "partial")
                self.assertEqual(block["market_denominator"], 4)
                self.assertEqual(block["market_valid"], 3)
                self.assertEqual(block["market_missing"],
                                 1 if state == "missing" else 0)
                self.assertEqual(block["market_invalid"],
                                 1 if state == "invalid" else 0)
                self.assertEqual(
                    block["market_valid"] + block["market_missing"]
                    + block["market_invalid"],
                    block["claimed_present"])
                self.assertIn(state, block["market_reason"])
                self.assertEqual(block["present_subset_n"], 3)
                self.assertEqual(
                    block["present_subset_label"],
                    "market odds incomplete, subset diagnostic "
                    "only, not headline")
                self.assertIsNotNone(
                    block["logloss_present_subset_mean"])
                self.assertIsNotNone(
                    block["brier_market_present_subset_mean"])
                self.assertIn("market", block["verdict"])

    def test_absent_odds_key_counts_missing(self):
        picks = _picks()
        del picks[0]["odds"]
        block = panel.headline_metrics(picks)
        self._assert_headline_null(block)
        self.assertEqual(block["market_missing"], 1)
        self.assertEqual(block["market_invalid"], 0)
        self.assertEqual(block["market_reason"],
                         "market_odds_missing")

    def test_no_valid_price_no_subset_mean(self):
        picks = _picks()
        for pick in picks:
            pick["odds"] = None
        block = panel.headline_metrics(picks)
        self._assert_headline_null(block)
        self.assertEqual(block["market_valid"], 0)
        self.assertEqual(block["market_missing"], 4)
        self.assertEqual(block["present_subset_n"], 0)
        self.assertIsNone(block["logloss_present_subset_mean"])
        self.assertIsNone(block["brier_present_subset_mean"])
        self.assertIsNone(block["brier_market_present_subset_mean"])

    def test_string_odds_refused_by_name_never_raised(self):
        pick = _picks()[0]
        pick["odds"] = "1.5"
        row = panel.ledger_row_for_pick(pick)
        self.assertIsNone(row["fair"])
        self.assertEqual(row["market_odds_state"], "invalid")
        block = panel.calibration_block_for_picks([pick])
        self.assertIsNone(block["brier_oracle"])
        self.assertEqual(block["market_reason"],
                         "market_odds_invalid")

    def test_huge_integer_odds_invalid_never_raised(self):
        # Lane845: a corrupt huge integer price must read invalid
        # by name through the ledger row and the block, never
        # raise OverflowError out of the finite check.
        for odds in (10 ** 309, 10 ** 400, -(10 ** 400)):
            with self.subTest(sign=odds > 0, digits=len(str(abs(odds)))):
                pick = _picks()[0]
                pick["odds"] = odds
                row = panel.ledger_row_for_pick(pick)
                self.assertIsNone(row["fair"])
                self.assertEqual(row["market_odds_state"], "invalid")
                picks = _picks()
                picks[3]["odds"] = odds
                block = panel.headline_metrics(picks)
                self._assert_headline_null(block)
                self.assertEqual(block["market_status"], "partial")
                self.assertEqual(block["market_valid"], 3)
                self.assertEqual(block["market_missing"], 0)
                self.assertEqual(block["market_invalid"], 1)
                self.assertEqual(block["market_reason"],
                                 "market_odds_invalid")
                self.assertEqual(block["present_subset_n"], 3)

    def test_complete_block_names_complete_denominator(self):
        block = panel.headline_metrics(_picks())
        self.assertEqual(block["headline"]["logloss_ours"], 0.573654)
        self.assertEqual(block["headline"]["logloss_market"], 0.491778)
        self.assertEqual(block["market_status"], "complete")
        self.assertEqual(block["market_valid"], 4)
        self.assertEqual(block["market_missing"], 0)
        self.assertEqual(block["market_invalid"], 0)
        self.assertIsNone(block["market_reason"])
        self.assertEqual(block["present_subset_n"], 0)
        self.assertIsNone(block["logloss_present_subset_mean"])
        self.assertIsNone(block["brier_present_subset_mean"])
        self.assertEqual(block["present_subset_label"],
                         "complete denominator, no subset mean")

    def test_claimed_partial_and_market_bad_counts_reconcile(self):
        picks = _picks()
        del picks[3]["claimed_probability"]
        picks[2]["odds"] = "1.3"
        block = panel.headline_metrics(picks)
        self._assert_headline_null(block)
        self.assertEqual(block["claimed_denominator"], 4)
        self.assertEqual(block["claimed_present"], 3)
        self.assertEqual(block["claimed_missing"], 1)
        self.assertEqual(block["market_denominator"], 3)
        self.assertEqual(block["market_valid"], 2)
        self.assertEqual(block["market_invalid"], 1)
        self.assertEqual(block["present_subset_n"], 2)
        self.assertEqual(block["present_subset_label"],
                         "partial subset diagnostic only, not headline")

    def test_push_bad_odds_excluded_from_market_denominator(self):
        picks = _picks()
        push = _claimed_pick(5, "P", 0.60, "not-a-price")
        block = panel.headline_metrics(picks + [push])
        self.assertEqual(block["headline"]["logloss_ours"], 0.573654)
        self.assertEqual(block["brier_status"], "complete")
        self.assertEqual(block["claimed_excluded"], 1)
        self.assertEqual(block["market_valid"], 4)
        self.assertEqual(block["market_invalid"], 0)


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
