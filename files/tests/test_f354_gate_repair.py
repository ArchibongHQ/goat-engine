"""F-354: gate repair — 13 Dec checklist FAILs root-caused.

Mocked binder only -- no live booking calls.
"""
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import goat_scoring  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
import story_selector  # noqa: E402
import story_validator  # noqa: E402


def leg(eid, odds=1.5, penalty=0, edge=5.0, family="totals",
        kickoff="2026-12-14T21:00:00+01:00", market="Over/Under",
        outcome="Over 1.5", market_id="18", specifier="total=1.5"):
    return {
        "eventId": eid, "home": f"H{eid}", "away": f"A{eid}",
        "league": "League", "level": "Senior", "kickoff_wat": kickoff,
        "verdict": "SELECTION", "market": market, "market_family": family,
        "market_id": market_id, "specifier": specifier, "outcome": outcome,
        "odds": odds, "confidence": 70.0, "raw_prob": 70.0,
        "value_edge": edge, "raw_edge": edge,
        "combined_score": 50.0 + edge,
        "ranking_penalty_pts": float(penalty),
        "combined_score_labelled": 50.0 + edge - penalty,
        "gate_labels": ["negative_ev"] * int(penalty // 25),
        "score_breakdown": {"edge": edge * 5, "confidence": 70.0,
                            "data": 55.0, "lowvar": 70.0, "news": 40.0,
                            "total": 50.0 + edge},
    }


def sel(l):
    return {"eventId": l["eventId"], "odds": l["odds"],
            "_match": f"{l['home']} v {l['away']}",
            "_market": l["market"], "_outcome": l["outcome"],
            "_market_id": str(l["market_id"]),
            "_kickoff_wat": l["kickoff_wat"]}


class TestRefillNoDuplicateDrop(unittest.TestCase):
    def test_original_drop_not_retried_or_redropped(self):
        # 13 Dec NONSENIOR: 2 bind drops were re-tried from the
        # backfill pool and recorded again (stage=backfill), so
        # unmatched=4 against requested+backfilled-booked=2.
        current = [(leg("e1"), sel(leg("e1")))]
        pool = [leg("e2"), leg("e3")]
        calls = []

        def binder(l):
            calls.append(l["eventId"])
            if l["eventId"] == "e2":
                return None, "BOOK_AS_NOT_OFFERED", {}
            return sel(l), None, {}

        # Pin now before the fixture kickoff (2026-12-14T21:00+01:00):
        # unpinned, the test time-bombed once that kickoff passed and
        # e3 was correctly dropped kickoff_too_close.
        out = booker.refill_slip(
            current, pool, binder, want_legs=2, max_legs=5,
            exclude_event_ids={"e2"},
            now=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc))
        self.assertNotIn("e2", calls)
        self.assertEqual(out["drops"], [])
        self.assertEqual([l["eventId"] for l, _ in out["legs"]],
                         ["e1", "e3"])


class TestStoryListSync(unittest.TestCase):
    def test_draw_or_btts_selectable_in_both_lists(self):
        self.assertIn("DRAW_OR_BTTS", story_selector.SELECTABLE_STORIES)
        self.assertIn("DRAW_OR_BTTS", story_validator.SELECTABLE_STORIES)
        self.assertEqual(story_selector.SELECTABLE_STORIES,
                         story_validator.SELECTABLE_STORIES)


class TestScoreWeightsStamped(unittest.TestCase):
    def test_breakdown_carries_weights_used(self):
        total, bd = goat_scoring.combined_score(
            calibrated_edge_pts=5.0, confidence_pct=70.0, data=55.0,
            lowvar=70.0, news=40.0)
        self.assertIn("weights", bd)
        w = bd["weights"]
        recomputed = (w["edge"] * bd["edge"]
                      + w["confidence"] * bd["confidence"]
                      + w["data"] * bd["data"]
                      + w["lowvar"] * bd["lowvar"]
                      + w["news"] * bd["news"])
        self.assertAlmostEqual(recomputed, total, places=1)


class TestCategoryRankKey(unittest.TestCase):
    # Penalty-then-edge is the adopted (Phase 4 ON) key; flag OFF
    # keeps legacy combined-score order (a5afb9a), so pin the flag.
    def test_edge_category_ranks_penalty_then_haircut_edge(self):
        with mock.patch.dict(os.environ,
                             {"GOAT_PHASE4_PRICE_BLIND_RANKING": "1"}):
            cfg = slip_builder.load_config()
            cat = next(c for c in cfg["categories"]
                       if c["name"] == "lottery_ticket")
            clean_low = leg("e1", penalty=0, edge=1.0)
            labelled_high = leg("e2", penalty=25, edge=99.0)
            keys = [run_checklist.category_rank_key(cat, x)
                    for x in (clean_low, labelled_high)]
            self.assertEqual(keys, sorted(keys))

    def test_builder_final_sort_matches_checklist_key(self):
        with mock.patch.dict(os.environ,
                             {"GOAT_PHASE4_PRICE_BLIND_RANKING": "1"}):
            cfg = slip_builder.load_config()
            legs = [leg("e2", penalty=25, edge=99.0),
                    leg("e1", penalty=0, edge=1.0),
                    leg("e3", penalty=0, edge=50.0)]
            ordered = slip_builder.sort_slip_legs(
                "lottery_ticket", legs, cfg)
            self.assertEqual([l["eventId"] for l in ordered],
                             ["e3", "e1", "e2"])
            cat = next(c for c in cfg["categories"]
                       if c["name"] == "lottery_ticket")
            keys = [run_checklist.category_rank_key(cat, x)
                    for x in ordered]
            self.assertEqual(keys, sorted(keys))

    def test_leg_projection_carries_ranking_edge(self):
        out = slip_builder.leg_object(leg("e1"))
        self.assertIn("ranking_edge", out)
        self.assertIsNotNone(out["ranking_edge"])


class TestXgDisclosedUnavailable(unittest.TestCase):
    def test_failed_xg_join_is_warn_not_fail(self):
        status, _ev = run_checklist.xg_fresh_status(
            {"status": "failed",
             "freshness": {"failures": ["prep status 'refused'"]}},
            None, "2026-12-13")
        self.assertEqual(status, "WARN")

    def test_missing_xg_join_stays_fail(self):
        status, _ev = run_checklist.xg_fresh_status(
            None, None, "2026-12-13")
        self.assertEqual(status, "FAIL")


if __name__ == "__main__":
    unittest.main()
