"""Shadow books P0-4 tests (14 Dec 2026): synthetic pairing, settlement,
and the no-live-mutation contract. Record-only: story-first + No-Under
stay live; shadows never touch the board."""
import copy
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import shadow_books as sb  # noqa: E402


def _candidates():
    return [
        # Live story pick: Over, story-aligned, not the argmax.
        {"market": "Over/Under", "outcome": "Over 2.5", "specifier": "total=2.5",
         "family": "totals", "direction": "over", "odds": 1.90,
         "raw_prob": 58.0, "implied_prob": 52.0, "combined_score": 61.0},
        # Best Under displaced by the No-Under pivot (ineligible live).
        {"market": "Over/Under", "outcome": "Under 2.5", "specifier": "total=2.5",
         "family": "totals", "direction": "under", "eligible": False,
         "odds": 1.95, "p_win": 0.55, "p_fair": 0.48, "combined_score": 66.0},
        # Weaker Under: must not win the no_under book.
        {"market": "Over/Under", "outcome": "Under 3.5", "specifier": "total=3.5",
         "family": "totals", "direction": "under", "eligible": False,
         "odds": 1.40, "p_win": 0.74, "p_fair": 0.70, "combined_score": 55.0},
        # Unrestricted argmax: beats live and both Unders on rank.
        {"market": "Home Team Total Goals", "outcome": "Over 0.5",
         "family": "team_totals", "direction": "over", "odds": 2.10,
         "p_win": 0.52, "p_fair": 0.45, "combined_score": 70.0},
        # Unrankable noise: never wins either book.
        {"market": "1X2", "outcome": "Home", "odds": 2.50},
    ]


def _live():
    return _candidates()[0]


class PairingTest(unittest.TestCase):
    def test_two_books_paired_against_live(self):
        rows = sb.build_shadow_rows("fx1", "2026-12-14", _candidates(), _live())
        self.assertEqual([r["book"] for r in rows],
                         ["no_under", "global_argmax"])
        no_under, argmax = rows
        self.assertEqual(no_under["shadow"]["outcome"], "Under 2.5")
        self.assertEqual(argmax["shadow"]["outcome"], "Over 0.5")
        for row in rows:
            self.assertEqual(row["live"]["outcome"], "Over 2.5")
            self.assertFalse(row["same_as_live"])
            self.assertTrue(row["settleable"])
            self.assertEqual(row["status"], "recorded")

    def test_argmax_can_equal_live_and_no_under_absent_is_visible(self):
        cands = [_live()]
        rows = sb.build_shadow_rows("fx2", "2026-12-14", cands, _live())
        self.assertEqual(rows[0]["status"], "no_candidate")
        self.assertIsNone(rows[0]["shadow"])
        self.assertTrue(rows[1]["same_as_live"])

    def test_under_detection_both_shapes(self):
        self.assertTrue(sb.is_under_direction(
            {"market": "Over/Under", "outcome": "Under 1.5"}))
        self.assertTrue(sb.is_under_direction(
            {"market": "BTTS", "outcome": "No"}))
        self.assertTrue(sb.is_under_direction(
            {"market": "Both Halves Under 1.5", "outcome": "Yes",
             "direction": "under"}))
        self.assertFalse(sb.is_under_direction(
            {"market": "Over/Under", "outcome": "Over 2.5"}))
        self.assertFalse(sb.is_under_direction(
            {"market": "1X2", "outcome": "Home"}))

    def test_engine_candidate_probability_scale(self):
        row = sb.build_shadow_rows("fx3", "2026-12-14", _candidates(),
                                   _live())[1]
        self.assertAlmostEqual(row["live"]["model_p"], 0.58)
        self.assertAlmostEqual(row["live"]["market_p"], 0.52)


class NoLiveMutationTest(unittest.TestCase):
    def test_board_and_inputs_unchanged(self):
        board = {"fixtures": [{"fixture_id": "fx1", "selection": _live(),
                               "slips": [{"code": "ABC", "legs": [_live()]}]}],
                 "checklist": {"story_first": True, "no_under": True}}
        before = copy.deepcopy(board)
        cands, live = _candidates(), _live()
        cands_before, live_before = copy.deepcopy(cands), copy.deepcopy(live)
        rows = sb.build_shadow_rows("fx1", "2026-12-14", cands, live)
        settled = sb.settle_rows(rows, {
            ("fx1", "Over/Under", "Under 2.5"):
                {"result": "win", "closing_odds": 1.80},
            ("fx1", "Home Team Total Goals", "Over 0.5"): {"result": "lose", "closing_odds": 2.00},
            ("fx1", "Over/Under", "Over 2.5"):
                {"result": "lose", "closing_odds": 2.00},
        })
        sb.evaluate(settled)
        self.assertEqual(board, before)
        self.assertEqual(cands, cands_before)
        self.assertEqual(live, live_before)
        # Rows hold copies: mutating a row cannot reach the board.
        settled[0]["live"]["outcome"] = "MUTATED"
        self.assertEqual(board, before)

    def test_kill_switch_records_nothing(self):
        for off in ("0", "off", "false", "no", ""):
            self.assertFalse(sb.enabled({sb.FLAG_ENV: off}))
            self.assertEqual(sb.build_shadow_rows(
                "fx1", "2026-12-14", _candidates(), _live(),
                env={sb.FLAG_ENV: off}), [])
        self.assertTrue(sb.enabled({}))
        self.assertTrue(sb.enabled({sb.FLAG_ENV: "1"}))


class SettlementTest(unittest.TestCase):
    def _settled(self):
        rows = sb.build_shadow_rows("fx1", "2026-12-14", _candidates(), _live())
        return sb.settle_rows(rows, {
            ("fx1", "Over/Under", "Under 2.5"):
                {"result": "win", "closing_odds": 1.80, "market_p_close": 0.53},
            ("fx1", "Home Team Total Goals", "Over 0.5"): {"result": "push", "closing_odds": 2.00},
            ("fx1", "Over/Under", "Over 2.5"):
                {"result": "lose", "closing_odds": 2.00, "market_p_close": 0.47},
        })

    def test_paired_settlement_at_closing(self):
        no_under, argmax = self._settled()
        self.assertEqual(no_under["status"], "settled_paired")
        s = no_under["shadow_settlement"]
        self.assertAlmostEqual(s["profit_closing"], 0.80)
        self.assertAlmostEqual(s["clv"], 1.95 / 1.80 - 1.0)
        self.assertTrue(s["market_p_close_devigged"])
        live = no_under["live_settlement"]
        self.assertEqual(live["profit_closing"], -1.0)
        self.assertEqual(argmax["shadow_settlement"]["profit_closing"], 0.0)

    def test_unsettled_and_unpaired_stay_visible(self):
        rows = sb.build_shadow_rows("fx9", "2026-12-14", _candidates(), _live())
        out = sb.settle_rows(rows, {
            ("fx9", "Over/Under", "Over 2.5"):
                {"result": "win", "closing_odds": 1.70}})
        self.assertTrue(all(r["status"] == "settled_unpaired" for r in out))
        out = sb.settle_rows(rows, {})
        self.assertTrue(all(r["status"] == "recorded" for r in out))


class EvaluationTest(unittest.TestCase):
    def _synthetic(self, days=30, per_day=110):
        """Shadow model_p beats market and live by construction."""
        rows = []
        for d in range(days):
            date = "2026-12-%02d" % (d % 28 + 1) if d < 28 else \
                "2027-01-%02d" % (d - 27)
            for i in range(per_day):
                win = (i % 10) < 6  # 60% hit
                rows.append({
                    "book": "no_under", "fixture_id": "f%d-%d" % (d, i),
                    "date": date, "status": "settled_paired",
                    "shadow": {"family": ("totals", "btts", "team_totals", "halves")[i % 4],
                               "model_p": 0.60},
                    "live": {"family": "totals", "model_p": 0.50},
                    "shadow_settlement": {
                        "result": "win" if win else "lose",
                        "profit_closing": 0.9 if win else -1.0,
                        "clv": 0.02, "market_p_close": 0.52},
                    "live_settlement": {
                        "result": "win" if (i % 10) < 5 else "lose",
                        "profit_closing": 0.9 if (i % 10) < 5 else -1.0,
                        "clv": -0.01, "market_p_close": 0.52},
                })
        return rows

    def test_paired_metrics_and_bar(self):
        report = sb.evaluate(self._synthetic())
        entry = report["books"]["no_under"]
        self.assertEqual(entry["paired_rows"], 3300)
        self.assertEqual(entry["scored_days"], 30)
        self.assertAlmostEqual(entry["shadow_hit_rate"], 0.60)
        self.assertAlmostEqual(entry["live_hit_rate"], 0.50)
        self.assertLess(entry["diffs"]["brier_vs_market"]["ci95"][1], 0)
        self.assertLess(entry["diffs"]["logloss_vs_live"]["ci95"][1], 0)
        verdict = sb.doctrine_ready(report, "no_under")
        self.assertTrue(verdict["bar_cleared"], verdict)
        self.assertTrue(verdict["owner_approval_required"])
        self.assertFalse(verdict["roi_is_gate"])
        self.assertFalse(verdict["clv_is_gate"])

    def test_small_sample_never_clears_bar(self):
        report = sb.evaluate(self._synthetic(days=7, per_day=50))
        verdict = sb.doctrine_ready(report, "no_under")
        self.assertFalse(verdict["bar_cleared"])
        self.assertTrue(any("scored_days" in r for r in verdict["reasons"]))
        self.assertTrue(any("paired_rows" in r for r in verdict["reasons"]))

    def test_preregistration_hash_pinned(self):
        blob = json.dumps(sb.PREREGISTRATION, sort_keys=True).encode()
        self.assertEqual(hashlib.sha256(blob).hexdigest(),
                         sb.PREREGISTRATION_SHA256)
        self.assertEqual(sb.PREREGISTRATION["registered"], "2026-12-14")
        self.assertEqual(sb.PREREGISTRATION["min_paired_rows"], 3000)
        self.assertEqual(sb.PREREGISTRATION["min_scored_days"], 28)
        self.assertTrue(sb.evaluate([])["hash_valid"])


if __name__ == "__main__":
    unittest.main()
