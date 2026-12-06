"""tests/test_a7_ratify.py — staged tests for the A7 ratification.

Runs against the STAGING copies in this directory (shadow.py with
patch P-A7-1 applied, promotion_report.py, shadow_feed.py,
story_shadow.py). The live files are NOT touched. Run from this dir:
  python3 -m unittest discover -s tests -v
All scored history here is SYNTHETIC and labelled as such.

Covers:
* P-A7-1: filter_slips_by_flags keeps legs whose family cannot be
  resolved (mutation: the pre-patch code silently dropped them).
* P-A7-2: shadow_feed maps A5 learning rows to promotion rows
  (outcome words, p_raw as p, track passthrough, ROI-only fallback
  when no de-vigged fair_prob is available, non-pick skipping).
* Mutation tests for the promotion gates: a below-bar family cannot
  promote (each bar failing on its own), and a shadow pick cannot leak
  into a slip (guard + exclusion + flag filter, including the
  trackless-leg-via-verdict-lookup path).
* B1 story layer: per-story promotion vs the v3 path, suspension on
  ECE / claim gap, first-week kill switch — and the below-bar mutation
  (a story that loses to v3 on log-loss cannot promote).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow
from shadow import FLAG_DISABLED, FLAG_LIVE, FLAG_SHADOW, ShadowError
import shadow_feed
import story_shadow


# ---------------------------------------------------------------------------
# Synthetic builders (deterministic, labelled SYNTHETIC)
# ---------------------------------------------------------------------------
def synth_rows(n, p_win, p_model, fair_prob, odds, family="corners",
               track="shadow", start_day=1, span_days=1):
    """SYNTHETIC settled rows, wins spread evenly (Bresenham-style)."""
    rows = []
    n_win = int(round(n * p_win))
    for i in range(n):
        day = start_day + (i % span_days)
        win = ((i + 1) * n_win // n) > (i * n_win // n)
        rows.append({
            "eventId": f"sr:match:9000000{i}",
            "family": family, "track": track,
            "p": p_model, "fair_prob": fair_prob, "odds": odds,
            "outcome": "win" if win else "loss",
            "date": f"2026-12-{day:02d}",
        })
    return rows


def good_rows(n, family="corners", **kw):
    """SYNTHETIC rows clearing every bar: p=0.75 vs fair 0.65, 72% wins."""
    return synth_rows(n, 0.72, 0.75, 0.65, 1.45, family=family, **kw)


def story_rows(n, p_win, p_story, p_v3, odds, story="GOALS",
               claimed=None, start_day=1):
    """SYNTHETIC per-story rows for story_shadow tests."""
    rows = []
    n_win = int(round(n * p_win))
    for i in range(n):
        win = ((i + 1) * n_win // n) > (i * n_win // n)
        rows.append({
            "eventId": f"sr:match:9100000{i}",
            "story": story, "track": "shadow",
            "p": p_story, "p_v3": p_v3,
            "p_claimed": claimed if claimed is not None else p_story,
            "odds": odds, "outcome": "win" if win else "loss",
            "date": f"2026-12-{start_day + (i % 7):02d}",
        })
    return rows


def learning_row(event_id="sr:match:1", outcome=1, p_raw=0.75, p_cal=0.68,
                 odds=1.45, family="corners", track="shadow",
                 is_pick=True, date="2026-12-01"):
    r = {
        "date": date, "eventId": event_id,
        "type_key": f"{family}_over15", "market_type": f"{family}_over15",
        "is_pick": is_pick,
        "p_raw": p_raw, "p_cal": p_cal,
        "fair": 1.0 / odds, "fair_is_raw_implied": True,
        "odds": odds, "outcome": outcome,
    }
    if family is not None:
        r["family"] = family
    if track is not None:
        r["track"] = track
    return r


class TestPatchA71UnresolvableLeg(unittest.TestCase):
    def test_filter_keeps_leg_with_unresolvable_family(self):
        # MUTATION (pre-patch behaviour): this leg was silently dropped
        # because flag_for(None) returns "shadow". Post-patch it is kept.
        slips = {"slips": [{"name": "top_10", "legs": [
            {"eventId": "sr:match:1"},
            {"eventId": "sr:match:2", "market_family": "totals",
             "track": "live"}]}]}
        out = shadow.filter_slips_by_flags(slips, shadow.default_flags())
        got = [l["eventId"] for l in out["slips"][0]["legs"]]
        self.assertEqual(got, ["sr:match:1", "sr:match:2"])

    def test_filter_still_drops_known_shadow_and_disabled_families(self):
        slips = {"slips": [{"name": "top_10", "legs": [
            {"eventId": "sr:match:1", "market_family": "corners"},
            {"eventId": "sr:match:2", "market_family": "totals"},
            {"eventId": "sr:match:3", "market_family": "btts"}]}]}
        flags = shadow.set_flag(
            shadow.set_flag(shadow.default_flags(), "corners", "shadow"),
            "btts", "disabled")
        out = shadow.filter_slips_by_flags(slips, flags)
        got = [l["eventId"] for l in out["slips"][0]["legs"]]
        self.assertEqual(got, ["sr:match:2"])

    def test_filter_and_exclude_agree_on_unresolvable_legs(self):
        # The two filters differ by design elsewhere (filter is
        # flag-based, exclude is track-based), but they must AGREE on
        # unresolvable legs: both keep them.
        slips = {"slips": [{"name": "top_10", "legs": [
            {"eventId": "sr:match:1"},
            {"eventId": "sr:match:2", "market_family": "corners",
             "track": "shadow"}]}]}
        flags = shadow.default_flags()
        f_kept = [l["eventId"] for l in
                  shadow.filter_slips_by_flags(slips, flags)["slips"][0]["legs"]]
        e_kept = [l["eventId"] for l in
                  shadow.exclude_shadow_legs(slips)["slips"][0]["legs"]]
        self.assertIn("sr:match:1", f_kept)
        self.assertIn("sr:match:1", e_kept)


class TestShadowFeedAdapter(unittest.TestCase):
    def test_maps_learning_row_to_promotion_row(self):
        rows, skipped = shadow_feed.to_promotion_rows(
            [learning_row()], fair_probs={"sr:match:1": 0.65})
        self.assertEqual(skipped, 0)
        r = rows[0]
        self.assertEqual(r["family"], "corners")
        self.assertEqual(r["track"], "shadow")
        self.assertEqual(r["p"], 0.75)          # p_raw, not p_cal
        self.assertEqual(r["p_claimed"], 0.68)
        self.assertEqual(r["fair_prob"], 0.65)
        self.assertEqual(r["outcome"], "win")
        self.assertEqual(r["odds"], 1.45)

    def test_no_fair_prob_means_roi_only_row(self):
        # Without a de-vigged feed the row still maps, but fair_prob is
        # None: family_stats excludes it from log-loss and from n, so
        # the gate fails closed (it can never promote on ROI alone).
        rows, _ = shadow_feed.to_promotion_rows([learning_row()])
        self.assertIsNone(rows[0]["fair_prob"])
        stats = shadow.family_stats(rows)
        self.assertEqual(stats["n"], 0)
        self.assertEqual(stats["n_settled"], 1)

    def test_never_uses_raw_implied_fair(self):
        # The learning row's "fair" (1/odds = 0.6897) must NOT become
        # fair_prob: it still carries the book margin.
        rows, _ = shadow_feed.to_promotion_rows([learning_row()])
        self.assertNotEqual(rows[0]["fair_prob"], 1.0 / 1.45)

    def test_numeric_outcome_mapping_and_ungraded_skip(self):
        rows, skipped = shadow_feed.to_promotion_rows([
            learning_row("sr:match:1", outcome=0),
            learning_row("sr:match:2", outcome="push"),
            learning_row("sr:match:3", outcome="half_win"),
            learning_row("sr:match:4", outcome="half_loss"),
            learning_row("sr:match:5", outcome=None),
        ])
        self.assertEqual([r["outcome"] for r in rows],
                         ["loss", "push", "half_win", "half_loss"])
        self.assertEqual(skipped, 1)

    def test_grade_letter_mapping(self):
        rows, _ = shadow_feed.to_promotion_rows([
            learning_row("sr:match:1", outcome=None),
        ])
        # grade-letter path: a row carrying grade V/U maps to half outcomes
        r2 = learning_row("sr:match:2", outcome=None)
        r2["grade"] = {"outcome": "V"}
        r3 = learning_row("sr:match:3", outcome=None)
        r3["grade"] = {"outcome": "U"}
        rows, _ = shadow_feed.to_promotion_rows([r2, r3])
        self.assertEqual([r["outcome"] for r in rows],
                         ["half_win", "half_loss"])

    def test_non_picks_skipped_by_default(self):
        rows, skipped = shadow_feed.to_promotion_rows(
            [learning_row(is_pick=False)])
        self.assertEqual(rows, [])
        self.assertEqual(skipped, 1)

    def test_missing_track_defaults_shadow_fail_closed(self):
        rows, _ = shadow_feed.to_promotion_rows(
            [learning_row(track=None)])
        self.assertEqual(rows[0]["track"], "shadow")

    def test_adapter_rows_feed_promotion_end_to_end(self):
        # 160 good learning rows + a de-vigged fair feed -> promote.
        lrows = [learning_row(f"sr:match:9{i:05d}", outcome=(1 if i < 115 else 0),
                              p_raw=0.75, p_cal=0.68, odds=1.45)
                 for i in range(160)]
        fair = {r["eventId"]: 0.65 for r in lrows}
        prows, _ = shadow_feed.to_promotion_rows(lrows, fair_probs=fair)
        dec = shadow.promote("corners", prows)
        self.assertEqual(dec["decision"], "promote")


class TestShadowCannotLeakIntoSlip(unittest.TestCase):
    def _slips_with_shadow(self):
        return {"slips": [{"name": "top_40", "legs": [
            {"eventId": "sr:match:1", "market_family": "corners",
             "track": "live"},
            {"eventId": "sr:match:2", "market_family": "corners",
             "track": "shadow"},
            {"eventId": "sr:match:3", "market_family": "totals",
             "track": "live"}]}]}

    def test_guard_blocks_booking_shape(self):
        with self.assertRaises(shadow.ShadowLegInSlipError):
            shadow.assert_no_shadow_in_slips(self._slips_with_shadow())

    def test_exclude_then_guard_passes(self):
        cleaned = shadow.exclude_shadow_legs(self._slips_with_shadow())
        self.assertTrue(shadow.assert_no_shadow_in_slips(cleaned))
        got = [l["eventId"] for l in cleaned["slips"][0]["legs"]]
        self.assertEqual(got, ["sr:match:1", "sr:match:3"])

    def test_trackless_leg_caught_via_verdict_lookup(self):
        slips = {"slips": [{"name": "top_10", "legs": ["sr:match:9"]}]}
        by_id = {"sr:match:9": {"eventId": "sr:match:9",
                                "market_family": "corners",
                                "track": "shadow",
                                "verdict": "SELECTION"}}
        with self.assertRaises(shadow.ShadowLegInSlipError):
            shadow.assert_no_shadow_in_slips(slips, by_id)
        cleaned = shadow.exclude_shadow_legs(slips, by_id)
        self.assertEqual(cleaned["slips"][0]["legs"], [])

    def test_below_bar_family_cannot_promote_each_bar(self):
        # MUTATION: n=149 good rows -> hold (n bar).
        self.assertEqual(
            shadow.promote("corners", good_rows(149))["decision"], "hold")
        # MUTATION: 160 rows, model worse than fair -> hold (log-loss).
        self.assertEqual(
            shadow.promote("corners",
                           synth_rows(160, 0.72, 0.55, 0.65, 1.45))["decision"],
            "hold")
        # MUTATION: 160 rows, log-loss passes, ROI fails -> hold.
        self.assertEqual(
            shadow.promote("corners",
                           synth_rows(160, 0.40, 0.40, 0.65, 1.45))["decision"],
            "hold")
        # MUTATION: interim at n=49 -> hold; interim ROI +0% -> hold.
        self.assertEqual(
            shadow.promote("to_qualify",
                           synth_rows(49, 0.80, 0.80, 0.65, 1.45),
                           days_to_150=103.0)["decision"], "hold")
        self.assertEqual(
            shadow.promote("to_qualify",
                           synth_rows(60, 0.80, 0.80, 0.65, 1.25),
                           days_to_150=103.0)["decision"], "hold")


class TestStoryShadow(unittest.TestCase):
    def test_promote_when_beats_v3_at_n50(self):
        # Story p=0.72 (true rate) vs v3 p=0.60: story log-loss wins.
        dec = story_shadow.promote_story(
            "GOALS", story_rows(60, 0.72, 0.72, 0.60, 1.45))
        self.assertEqual(dec["decision"], "promote")
        self.assertTrue(dec["owner_approval_required"])

    def test_below_bar_story_cannot_promote(self):
        # MUTATION: n=49 -> hold.
        dec = story_shadow.promote_story(
            "GOALS", story_rows(49, 0.72, 0.72, 0.60, 1.45))
        self.assertEqual(dec["decision"], "hold")
        # MUTATION: story log-loss worse than v3 -> hold.
        dec = story_shadow.promote_story(
            "GOALS", story_rows(60, 0.72, 0.55, 0.65, 1.45))
        self.assertEqual(dec["decision"], "hold")
        # MUTATION: story ties v3 exactly -> hold (strict win required).
        dec = story_shadow.promote_story(
            "GOALS", story_rows(60, 0.72, 0.65, 0.65, 1.45))
        self.assertEqual(dec["decision"], "hold")

    def test_suspension_on_claim_gap(self):
        # 120 legs, claimed 0.72, hit rate 0.60: gap 12 pts > 5.
        dec = story_shadow.suspension_check(
            "GOALS", story_rows(120, 0.60, 0.72, 0.60, 1.45, claimed=0.72))
        self.assertEqual(dec["decision"], "suspend")
        self.assertTrue(dec["owner_approval_required"])

    def test_suspension_below_100_legs_cannot_fire(self):
        dec = story_shadow.suspension_check(
            "GOALS", story_rows(90, 0.50, 0.72, 0.60, 1.45, claimed=0.72))
        self.assertEqual(dec["decision"], "keep")

    def test_suspension_keeps_healthy_story(self):
        dec = story_shadow.suspension_check(
            "GOALS", story_rows(120, 0.72, 0.72, 0.60, 1.45))
        self.assertEqual(dec["decision"], "keep")

    def test_first_week_kill_switch_fires(self):
        dec = story_shadow.kill_switch_check(
            "GOALS", story_rows(60, 0.55, 0.72, 0.60, 1.45, claimed=0.72))
        self.assertEqual(dec["decision"], "kill")

    def test_first_week_kill_switch_keeps_healthy(self):
        dec = story_shadow.kill_switch_check(
            "GOALS", story_rows(60, 0.72, 0.72, 0.60, 1.45))
        self.assertEqual(dec["decision"], "keep")

    def test_first_week_kill_switch_cannot_fire_below_min_n(self):
        dec = story_shadow.kill_switch_check(
            "GOALS", story_rows(10, 0.30, 0.72, 0.60, 1.45, claimed=0.72))
        self.assertEqual(dec["decision"], "keep")
        self.assertTrue(any("min_n" in r for r in dec["reasons"]))

    def test_report_groups_by_story_and_flags_unknown(self):
        rows = (story_rows(60, 0.72, 0.72, 0.60, 1.45, story="GOALS")
                + story_rows(60, 0.72, 0.55, 0.65, 1.45, story="BTTS")
                + [{"eventId": "sr:match:1", "p": 0.7, "p_v3": 0.6,
                    "odds": 1.4, "outcome": "win", "date": "2026-12-01"}])
        rep = story_shadow.build_story_report(rows, report_date="2026-12-02")
        by_story = {e["story"]: e for e in rep["stories"]}
        self.assertEqual(by_story["GOALS"]["promotion"], "promote")
        self.assertEqual(by_story["BTTS"]["promotion"], "hold")
        self.assertEqual(by_story["unknown"]["recommendation"], "hold")


if __name__ == "__main__":
    unittest.main(verbosity=2)
