"""tests/test_item7_shadow.py — standalone tests for item 7 (shadow picks,
promotion gates, interim bar, kill switches, demotion).

Stdlib only (unittest). Run from the item7 directory:
  python3 -m unittest discover -s tests -v
  or: python3 tests/test_item7_shadow.py
No live calls, no network, no real board data — all scored history here is
SYNTHETIC and labelled as such.
"""
import copy
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow
from shadow import (
    FLAG_DISABLED,
    FLAG_LIVE,
    FLAG_SHADOW,
    ShadowError,
    ShadowLegInSlipError,
)
import promotion_report


# ---------------------------------------------------------------------------
# Synthetic scored-history builders (deterministic, labelled SYNTHETIC)
# ---------------------------------------------------------------------------
def synth_rows(n, p_win, p_model, fair_prob, odds, family="corners",
               track="shadow", start_day=1, span_days=1):
    """SYNTHETIC rows: n settled rows, the first round(n*p_win) wins, the
    rest losses, all with the same model/fair probabilities and odds.
    Dates spread over span_days days starting at start_day (so a thin
    family can be modelled as accruing slowly). Deterministic — no
    randomness anywhere in this file."""
    rows = []
    n_win = int(round(n * p_win))
    for i in range(n):
        day = start_day + (i % span_days)
        # Wins spread evenly through the list (Bresenham-style), so a
        # "last 100 rows" window sees the same win rate as the whole set
        # — wins-first ordering would make every trailing window all-losses.
        win = ((i + 1) * n_win // n) > (i * n_win // n)
        rows.append({
            "eventId": f"sr:match:9000000{i}",
            "family": family,
            "track": track,
            "p": p_model,
            "fair_prob": fair_prob,
            "odds": odds,
            "outcome": "win" if win else "loss",
            "date": f"2026-12-{day:02d}",
        })
    return rows


def interim_good_rows(n, family="to_qualify", **kw):
    """SYNTHETIC rows that clear the INTERIM bar: 80% wins, model
    p=0.80 vs fair 0.65 (log-loss edge ~0.054 nats >= 0.05), odds 1.45
    (ROI +16% >= +5%)."""
    return synth_rows(n, 0.80, 0.80, 0.65, 1.45, family=family, **kw)


def good_rows(n, family="corners", **kw):
    """SYNTHETIC rows that clear every bar: model beats fair on log-loss
    (p=0.75 vs fair 0.65) and ROI is positive (72% wins at 1.45)."""
    return synth_rows(n, 0.72, 0.75, 0.65, 1.45, family=family, **kw)


def bad_rows(n, family="corners", **kw):
    """SYNTHETIC rows that fail every bar: model worse than fair on
    log-loss (p=0.55 vs fair 0.65) and ROI negative (40% wins at 1.45)."""
    return synth_rows(n, 0.40, 0.55, 0.65, 1.45, family=family, **kw)


def verdict(event_id, family, track="live", market="Over/Under",
            outcome="Over 1.5"):
    return {"eventId": event_id, "home": "H", "away": "A",
            "verdict": "SELECTION", "market": market,
            "market_family": family, "market_id": "18", "specifier": "1.5",
            "outcome": outcome, "odds": 1.40, "track": track}


def leg(event_id, family=None, track=None):
    d = {"eventId": event_id, "market_id": "18", "specifier": "1.5",
         "outcome": "Over 1.5"}
    if family is not None:
        d["market_family"] = family
    if track is not None:
        d["track"] = track
    return d


class TestTrackTagging(unittest.TestCase):
    def setUp(self):
        shadow.reset_tracks()

    def test_tag_verdict_defaults_live_for_canonical_family(self):
        v = verdict("sr:match:1", "corners")
        del v["track"]
        shadow.tag_verdict(v)
        self.assertEqual(v["track"], "live")

    def test_tag_family_shadow_then_verdict_tagged_shadow(self):
        shadow.tag_family("corners", "shadow")
        v = verdict("sr:match:1", "corners")
        del v["track"]
        shadow.tag_verdict(v)
        self.assertEqual(v["track"], "shadow")
        self.assertTrue(shadow.is_shadow(v))

    def test_unknown_family_defaults_shadow(self):
        self.assertEqual(shadow.track_for("brand_new_family"), "shadow")

    def test_tag_family_rejects_bad_track(self):
        with self.assertRaises(ShadowError):
            shadow.tag_family("corners", "banana")

    def test_is_shadow_false_for_live_and_for_bare_string(self):
        self.assertFalse(shadow.is_shadow(verdict("sr:match:1", "corners")))
        self.assertFalse(shadow.is_shadow("sr:match:1"))
        self.assertFalse(shadow.is_shadow(None))

    def test_tag_board_stamps_every_verdict(self):
        vs = [verdict("sr:match:1", "corners"),
              verdict("sr:match:2", "totals")]
        for v in vs:
            del v["track"]
        shadow.tag_family("totals", "shadow")
        shadow.tag_board(vs)
        self.assertEqual([v["track"] for v in vs], ["live", "shadow"])

    def test_no_bet_verdict_carries_no_track(self):
        v = verdict("sr:match:1", "corners")
        v["verdict"] = "NO_BET"
        del v["track"]
        shadow.tag_verdict(v)
        self.assertNotIn("track", v)

    def test_retag_follows_registry_after_flag_change(self):
        v = verdict("sr:match:1", "corners")  # tagged live
        self.assertEqual(v["track"], "live")
        shadow.tag_family("corners", "shadow")
        shadow.tag_verdict(v)  # fill-only: must NOT overwrite
        self.assertEqual(v["track"], "live")
        shadow.retag_verdict(v)  # force: follows the registry
        self.assertEqual(v["track"], "shadow")


class TestExcludeAndGuard(unittest.TestCase):
    def setUp(self):
        shadow.reset_tracks()

    def test_exclude_removes_shadow_legs_keeps_live(self):
        slips = {"date": "2026-12-01", "slips": [
            {"name": "top_10", "legs": [
                leg("sr:match:1", "corners", "live"),
                leg("sr:match:2", "corners", "shadow"),
                leg("sr:match:3", "totals", "live")]}]}
        cleaned = shadow.exclude_shadow_legs(slips)
        got = [l["eventId"] for l in cleaned["slips"][0]["legs"]]
        self.assertEqual(got, ["sr:match:1", "sr:match:3"])
        # input untouched, shape preserved
        self.assertEqual(len(slips["slips"][0]["legs"]), 3)
        self.assertEqual(cleaned["date"], "2026-12-01")

    def test_exclude_preserves_rerun_shape(self):
        slips = {"top_10": {"legs": [leg("sr:match:1", "corners", "shadow")]},
                 "top_40": {"legs": [leg("sr:match:2", "corners", "live")]}}
        cleaned = shadow.exclude_shadow_legs(slips)
        self.assertEqual(cleaned["top_10"]["legs"], [])
        self.assertEqual(len(cleaned["top_40"]["legs"]), 1)

    def test_exclude_uses_verdict_lookup_for_trackless_legs(self):
        slips = {"slips": [{"name": "top_10",
                            "legs": [leg("sr:match:1"), "sr:match:2"]}]}
        by_id = {"sr:match:1": verdict("sr:match:1", "corners", "shadow"),
                 "sr:match:2": verdict("sr:match:2", "corners", "live")}
        cleaned = shadow.exclude_shadow_legs(slips, by_id)
        self.assertEqual(cleaned["slips"][0]["legs"], ["sr:match:2"])

    def test_guard_raises_on_shadow_leg(self):
        slips = {"slips": [{"name": "top_40", "legs": [
            leg("sr:match:1", "corners", "live"),
            leg("sr:match:2", "corners", "shadow")]}]}
        with self.assertRaises(ShadowLegInSlipError) as ctx:
            shadow.assert_no_shadow_in_slips(slips)
        self.assertIn("sr:match:2", str(ctx.exception))
        self.assertIn("top_40", str(ctx.exception))

    def test_guard_raises_via_verdict_lookup(self):
        slips = {"slips": [{"name": "top_10", "legs": ["sr:match:9"]}]}
        by_id = {"sr:match:9": verdict("sr:match:9", "corners", "shadow")}
        with self.assertRaises(ShadowLegInSlipError):
            shadow.assert_no_shadow_in_slips(slips, by_id)

    def test_guard_passes_on_clean_slips(self):
        slips = {"slips": [{"name": "top_10",
                            "legs": [leg("sr:match:1", "corners", "live")]}]}
        self.assertTrue(shadow.assert_no_shadow_in_slips(slips))

    def test_find_shadow_legs_lists_offenders(self):
        slips = {"top_10": {"legs": [leg("sr:match:5", "btts", "shadow")]}}
        found = shadow.find_shadow_legs(slips)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["eventId"], "sr:match:5")
        self.assertEqual(found[0]["family"], "btts")


class TestFamilyStats(unittest.TestCase):
    def test_hand_computed_logloss_and_roi(self):
        rows = [
            {"family": "corners", "p": 0.8, "fair_prob": 0.75,
             "odds": 1.25, "outcome": "win", "date": "2026-12-01"},
            {"family": "corners", "p": 0.6, "fair_prob": 0.55,
             "odds": 1.8, "outcome": "loss", "date": "2026-12-01"},
        ]
        s = shadow.family_stats(rows)
        self.assertEqual(s["n"], 2)
        self.assertAlmostEqual(s["logloss_model"],
                               (-math.log(0.8) - math.log(0.4)) / 2, places=6)
        self.assertAlmostEqual(s["logloss_fair"],
                               (-math.log(0.75) - math.log(0.45)) / 2, places=6)
        self.assertAlmostEqual(s["roi"], (0.25 - 1.0) / 2, places=6)

    def test_push_excluded_from_logloss_kept_for_roi(self):
        rows = [
            {"family": "corners", "p": 0.7, "fair_prob": 0.65,
             "odds": 1.4, "outcome": "push", "date": "2026-12-01"},
            {"family": "corners", "p": 0.7, "fair_prob": 0.65,
             "odds": 1.4, "outcome": "win", "date": "2026-12-01"},
        ]
        s = shadow.family_stats(rows)
        self.assertEqual(s["n"], 1)            # push drops out of log-loss
        self.assertEqual(s["n_settled"], 2)    # but counts for ROI
        self.assertAlmostEqual(s["roi"], 0.4 / 2, places=6)
        self.assertEqual(s["n_logloss_excluded"], 1)

    def test_row_missing_fair_prob_excluded_from_n(self):
        rows = [{"family": "corners", "p": 0.7, "odds": 1.4,
                 "outcome": "win", "date": "2026-12-01"}]
        s = shadow.family_stats(rows)
        self.assertEqual(s["n"], 0)
        self.assertEqual(s["n_settled"], 1)


class TestPromotionFullBar(unittest.TestCase):
    def test_promote_when_all_three_bars_pass(self):
        dec = shadow.promote("corners", good_rows(160))
        self.assertEqual(dec["decision"], "promote")
        self.assertEqual(dec["bar"], "full")
        self.assertFalse(dec["interim"])
        # owner approval is ALWAYS required, even on a pass
        self.assertTrue(dec["owner_approval_required"])

    def test_each_bar_failing_individually_blocks_promotion(self):
        # (a) n bar: 149 good rows — log-loss and ROI both pass, n fails.
        dec = shadow.promote("corners", good_rows(149))
        self.assertEqual(dec["decision"], "hold")
        self.assertTrue(any("n=149 < 150" in r for r in dec["reasons"]))
        # (b) log-loss bar: 160 rows, model worse than fair, ROI passes.
        rows = synth_rows(160, 0.72, 0.55, 0.65, 1.45)
        dec = shadow.promote("corners", rows)
        self.assertEqual(dec["decision"], "hold")
        self.assertTrue(any("log-loss" in r for r in dec["reasons"]))
        # (c) ROI bar: 160 rows, log-loss passes (p=0.40 is exactly the
        # win rate, so the model beats fair), ROI fails (-42%).
        rows = synth_rows(160, 0.40, 0.40, 0.65, 1.45)
        dec = shadow.promote("corners", rows)
        self.assertEqual(dec["decision"], "hold")
        self.assertTrue(any("ROI" in r for r in dec["reasons"]))

    def test_logloss_tie_does_not_beat_fair(self):
        rows = synth_rows(160, 0.72, 0.65, 0.65, 1.45)
        dec = shadow.promote("corners", rows)
        self.assertEqual(dec["decision"], "hold")


class TestPromotionInterimBar(unittest.TestCase):
    def test_interim_promotes_at_n50_with_tighter_bars(self):
        rows = interim_good_rows(60)
        dec = shadow.promote("to_qualify", rows, days_to_150=103.0)
        self.assertEqual(dec["decision"], "promote_interim")
        self.assertTrue(dec["interim"])
        self.assertEqual(dec["bar"], "interim")
        self.assertTrue(dec["owner_approval_required"])
        self.assertTrue(any("must clear the full bar by n=150" in r
                            for r in dec["reasons"]))

    def test_interim_fails_when_roi_below_plus5(self):
        # Same well-calibrated rows, but odds 1.25 -> ROI 0% < +5%.
        rows = synth_rows(60, 0.80, 0.80, 0.65, 1.25)
        dec = shadow.promote("to_qualify", rows, days_to_150=103.0)
        self.assertEqual(dec["decision"], "hold")

    def test_interim_fails_when_logloss_edge_below_005(self):
        # p=0.68 vs fair 0.65: edge ~0.007 nats — beats fair, not by 0.05.
        rows = synth_rows(60, 0.72, 0.68, 0.65, 1.60)
        dec = shadow.promote("to_qualify", rows, days_to_150=103.0)
        self.assertEqual(dec["decision"], "hold")

    def test_interim_fails_below_n50(self):
        rows = interim_good_rows(49)
        dec = shadow.promote("to_qualify", rows, days_to_150=103.0)
        self.assertEqual(dec["decision"], "hold")

    def test_interim_unavailable_for_fast_family(self):
        rows = interim_good_rows(60)
        dec = shadow.promote("corners", rows, days_to_150=10.0)
        self.assertEqual(dec["decision"], "hold")
        self.assertTrue(any("not a thin family" in r for r in dec["reasons"]))

    def test_interim_unavailable_when_projection_unknown(self):
        rows = interim_good_rows(60)
        dec = shadow.promote("to_qualify", rows, days_to_150=None)
        self.assertEqual(dec["decision"], "hold")
        self.assertTrue(any("fail closed" in r for r in dec["reasons"]))


class TestKillSwitches(unittest.TestCase):
    def setUp(self):
        shadow.reset_tracks()

    def _board_and_slips(self):
        board = [verdict("sr:match:1", "corners"),
                 verdict("sr:match:2", "corners"),
                 verdict("sr:match:3", "totals")]
        slips = {"slips": [{"name": "top_10", "legs": [
            leg("sr:match:1", "corners", "live"),
            leg("sr:match:2", "corners", "live"),
            leg("sr:match:3", "totals", "live")]}]}
        return board, slips

    def test_flags_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "flags.json")
            flags = shadow.load_flags(path)  # missing file -> defaults
            self.assertEqual(flags["corners"], "live")
            new = shadow.set_flag(flags, "corners", "shadow")
            self.assertEqual(flags["corners"], "live")  # input untouched
            shadow.write_flags(path, new, by="tester",
                               reason="unit test flip")
            back = shadow.load_flags(path)
            self.assertEqual(back["corners"], "shadow")
            with self.assertRaises(ShadowError):
                shadow.set_flag(flags, "corners", "banana")
            with self.assertRaises(ShadowError):
                shadow.write_flags(path, new, by="tester", reason="")

    def test_unknown_flag_value_in_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "flags.json")
            with open(path, "w") as f:
                json.dump({"flags": {"corners": "banana"}}, f)
            with self.assertRaises(ShadowError):
                shadow.load_flags(path)

    def test_disable_flip_drops_family_from_board_and_slips(self):
        board, slips = self._board_and_slips()
        flags = shadow.load_flags("/nonexistent-flags.json")
        flipped = shadow.set_flag(flags, "corners", "disabled")
        board2, actions = shadow.apply_flags_to_board(board, flipped)
        quarantined = [v for v in board2 if v.get("needs_repick")]
        self.assertEqual(len(quarantined), 2)
        self.assertTrue(all(v.get("excluded_by_flag") == "disabled"
                            for v in quarantined))
        # a disabled family is NEVER silently turned into a no-bet
        self.assertTrue(all(v["verdict"] == "SELECTION" for v in quarantined))
        by_id = {v["eventId"]: v for v in board}
        slips2 = shadow.filter_slips_by_flags(slips, flipped, by_id)
        got = [l["eventId"] for l in slips2["slips"][0]["legs"]]
        self.assertEqual(got, ["sr:match:3"])
        # inputs untouched
        self.assertEqual(len(slips["slips"][0]["legs"]), 3)

    def test_shadow_flag_tags_board_shadow_and_drops_from_slips(self):
        board, slips = self._board_and_slips()
        flags = shadow.set_flag(shadow.default_flags(), "corners", "shadow")
        board2, _ = shadow.apply_flags_to_board(board, flags)
        self.assertEqual([v["track"] for v in board2],
                         ["shadow", "shadow", "live"])
        by_id = {v["eventId"]: v for v in board}
        slips2 = shadow.filter_slips_by_flags(slips, flags, by_id)
        self.assertEqual(len(slips2["slips"][0]["legs"]), 1)

    def test_flip_proves_switch_and_writes_nothing(self):
        board, slips = self._board_and_slips()
        flags = shadow.default_flags()
        by_id = {v["eventId"]: v for v in board}
        report = shadow.test_flip(flags, "corners", board, slips, by_id)
        self.assertEqual(report["result"], "PASS")
        self.assertEqual(report["slip_legs_before"], 2)
        self.assertEqual(report["slip_legs_after"], 0)
        self.assertEqual(report["board_quarantined"], 2)
        self.assertEqual(flags["corners"], "live")  # original untouched


class TestDemotion(unittest.TestCase):
    def test_demote_on_roi_breach_last_100(self):
        rows = good_rows(120, family="totals", track="live") + \
            bad_rows(100, family="totals", track="live")
        dec = shadow.demote("totals", rows)
        self.assertEqual(dec["decision"], "demote")
        self.assertTrue(dec["owner_approval_required"])
        self.assertTrue(any("ROI" in r for r in dec["reasons"]))

    def test_demote_on_logloss_breach_even_when_roi_ok(self):
        # last 100 rows: model overconfident (p=0.75 vs a 55% win rate),
        # so log-loss is worse than fair — but odds 1.82 keep ROI +0.1%.
        rows = good_rows(120, family="totals", track="live") + \
            synth_rows(100, 0.55, 0.75, 0.65, 1.82, family="totals",
                       track="live")
        dec = shadow.demote("totals", rows)
        self.assertEqual(dec["decision"], "demote")
        self.assertTrue(any("log-loss" in r for r in dec["reasons"]))

    def test_keep_when_healthy(self):
        dec = shadow.demote("totals", good_rows(200, family="totals",
                                                track="live"))
        self.assertEqual(dec["decision"], "keep")

    def test_no_demotion_below_50_rows(self):
        dec = shadow.demote("totals", bad_rows(30, family="totals",
                                              track="live"))
        self.assertEqual(dec["decision"], "keep")
        self.assertTrue(any("too little data" in r for r in dec["reasons"]))

    def test_demotion_uses_last_100_not_all_history(self):
        # 200 bad rows followed by 100 good rows: the window is good.
        rows = bad_rows(200, family="totals", track="live") + \
            good_rows(100, family="totals", track="live")
        dec = shadow.demote("totals", rows)
        self.assertEqual(dec["decision"], "keep")


class TestPromotionReport(unittest.TestCase):
    def test_end_to_end_on_synthetic_history(self):
        # SYNTHETIC scored history: a thin shadow family clearing the
        # interim bar, a live family breaching demotion, a family holding.
        rows = []
        # Thin shadow family, 60 good rows accrued slowly (2/day over 30
        # days -> 45 days to 150, so the interim bar applies).
        rows += synth_rows(60, 0.80, 0.80, 0.65, 1.45,
                           family="to_qualify", track="shadow",
                           span_days=30)
        rows += good_rows(120, family="totals", track="live", start_day=1)
        rows += bad_rows(100, family="totals", track="live", start_day=1)
        rows += good_rows(40, family="btts", track="shadow", start_day=1)
        flags = shadow.default_flags()
        flags = shadow.set_flag(flags, "to_qualify", "shadow")
        flags = shadow.set_flag(flags, "btts", "shadow")
        with tempfile.TemporaryDirectory() as d:
            scores = os.path.join(d, "scores.json")
            with open(scores, "w") as f:
                json.dump({"date": "2026-12-02", "rows": rows}, f)
            flags_path = os.path.join(d, "flags.json")
            shadow.write_flags(flags_path, flags, by="unit-test",
                               reason="synthetic history test")
            rc = promotion_report.main(
                [scores, "--date", "2026-12-02", "--out-dir", d,
                 "--flags", flags_path])
            self.assertEqual(rc, 0)
            with open(os.path.join(d, "promotion_report.json")) as f:
                report = json.load(f)
            by_fam = {e["family"]: e for e in report["families"]}
            # thin family, 60 good rows over 30 days -> 45 days to 150
            self.assertEqual(by_fam["to_qualify"]["recommendation"],
                             "promote_interim")
            self.assertIn("OWNER FLIP REQUIRED",
                          by_fam["to_qualify"]["action_required"])
            self.assertEqual(by_fam["totals"]["recommendation"], "demote")
            # btts: 40 rows is below even the interim n=50
            self.assertEqual(by_fam["btts"]["recommendation"], "hold")
            # a family with no rows at all is listed, not dropped
            self.assertEqual(by_fam["asian_totals"]["recommendation"],
                             "collect")
            with open(os.path.join(d, "promotion_report.md")) as f:
                md = f.read()
            self.assertIn("to_qualify", md)
            self.assertIn("Recommendations only", md)
            # the report never flips a flag: flags.json is byte-identical
            with open(flags_path) as f:
                after = json.load(f)
            self.assertEqual(after["flags"]["to_qualify"], "shadow")
            self.assertEqual(after["flags"]["btts"], "shadow")

    def test_days_to_150_projection(self):
        # 60 rows in 1 day -> 90 more rows at 60/day = 1.5 days.
        rows = synth_rows(60, 0.72, 0.75, 0.65, 1.60, start_day=1)
        self.assertAlmostEqual(promotion_report.days_to_150(60, rows), 1.5)
        # Same 60 rows spread over 30 days (2/day) -> 45 days.
        rows = synth_rows(60, 0.72, 0.75, 0.65, 1.60, span_days=30)
        self.assertAlmostEqual(promotion_report.days_to_150(60, rows), 45.0)
        self.assertIsNone(promotion_report.days_to_150(0, []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
