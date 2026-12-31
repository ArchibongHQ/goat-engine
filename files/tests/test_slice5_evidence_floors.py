#!/usr/bin/env python3
"""Slice 5 Phase 1 evidence floors (15 Dec 2026 board audit item 9).

D-42 hard gate, preview truth from one field, news delta zero when
verified rows are zero, xG fallback label on every pick, SUPPORTED
share printed, story candidate log complete, argmax story only.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import audit_live_wiring as alw  # noqa: E402
import candidate_log as clog  # noqa: E402
import coherence_gate as cg  # noqa: E402
import data_honesty as dh  # noqa: E402
import doctrine  # noqa: E402
import goat_merge as gm  # noqa: E402


def _v(**kw):
    v = {"eventId": "sr:match:1", "home": "A U21", "away": "B U21",
         "league": "England U21 Premier League", "level": "U21",
         "verdict": "SELECTION", "market": "Handicap",
         "market_family": "handicap_3way", "outcome": "Home (3:0)",
         "odds": 1.30, "confidence": 65.5, "combined_score": 60.0,
         "score_breakdown": {"data": 33.0, "news": 40.0,
                             "weights": {"news": 0.10}},
         "thin_data": True, "previews_found": 2,
         "news_rows_verified": 0, "xg_kind": "none",
         "xg_source": "none"}
    v.update(kw)
    return v


class TestD42Hard(unittest.TestCase):
    def test_env_cannot_disable(self):
        for val in (None, "0", "off", "1"):
            env = {} if val is None else {"GOAT_D42_NON_SENIOR_EXCLUSION": val}
            old = os.environ.pop("GOAT_D42_NON_SENIOR_EXCLUSION", None)
            try:
                os.environ.update(env)
                self.assertTrue(gm.d42_exclusion_on(), val)
            finally:
                os.environ.pop("GOAT_D42_NON_SENIOR_EXCLUSION", None)
                if old is not None:
                    os.environ["GOAT_D42_NON_SENIOR_EXCLUSION"] = old

    def test_thin_non_senior_excluded_rich_kept_senior_kept(self):
        self.assertEqual(gm.d42_exclusion_code(_v(), True),
                         "d42_non_senior")
        rich = _v(score_breakdown={"data": 55.0}, thin_data=False)
        self.assertIsNone(gm.d42_exclusion_code(rich, True))
        senior = _v(league="England Premier League", home="A",
                    away="B", level="Senior")
        self.assertIsNone(gm.d42_exclusion_code(senior, True))
        # Senior thin with no story stays analysed (every-fixture
        # doctrine); D-42 hard arm is non-senior thin only.
        self.assertIsNone(gm.d42_exclusion_code(senior, False))

    def test_apply_converts_to_no_bet(self):
        v = _v(evaluated_families={"handicap": {"selected": True}})
        gm.apply_d42_exclusion(v, "d42_non_senior")
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["no_bet_reason_code"], "d42_non_senior")
        self.assertIsNone(v["market"])


class TestPreviewTruth(unittest.TestCase):
    def test_stale_preview_sentence_never_contradicts_field(self):
        v = _v(previews_found=4,
               rationale_pre_assignment=(
                   "Previews (0 found, 5 Dec 2026): No preview entry "
                   "for this fixture; previews_found=0 recorded. "
                   "Form: home unbeaten in last 5."))
        rat = cg.regenerate_rationale(v)
        self.assertIn("previews found: 4", rat)
        self.assertNotIn("0 found", rat)
        self.assertNotIn("previews_found=0", rat)
        self.assertIn("unbeaten", rat)


class TestNewsDeltaAndXgLabel(unittest.TestCase):
    def test_news_delta_zero_when_verified_zero(self):
        v = _v()
        alw.apply_live([v])
        self.assertEqual(v["news_delta_pts"], 0.0)
        self.assertEqual(v["news_neutral_score"], v["combined_score"])

    def test_news_delta_kept_when_verified(self):
        v = _v(news_rows_verified=3,
               score_breakdown={"data": 55.0, "news": 90.0,
                                "weights": {"news": 0.10}})
        alw.apply_live([v])
        self.assertGreater(v["news_delta_pts"], 0)

    def test_xg_label_on_every_pick(self):
        fallback = _v()
        real = _v(xg_kind="real", xg_source="fotmob")
        alw.apply_live([fallback, real])
        self.assertIn("Not publicly available", fallback["xg_label"])  # canonical shared-builder sentence
        self.assertIn("real from FotMob", real["xg_label"])


class TestSupportedShare(unittest.TestCase):
    def test_board_rates_supported_share(self):
        def sel(audit):
            return {"verdict": "SELECTION",
                    "goal_verifier": {"evidence_audit":
                                      {"verdict": audit}}}
        rates = dh.board_rates([sel("SUPPORTED"),
                                sel("WEAKLY_SUPPORTED"),
                                sel("UNVERIFIABLE"),
                                sel("SUPPORTED"),
                                {"verdict": "NO_BET"}])
        self.assertEqual(rates["evidence_supported"], 2)
        self.assertEqual(rates["evidence_supported_share"], 0.5)
        self.assertEqual(rates["evidence_audit_counts"]["UNVERIFIABLE"], 1)


class TestStoryCandidateLogAndArgmax(unittest.TestCase):
    def test_story_and_selected_logged_even_without_batch_candidate(self):
        events = [{"eventId": "sr:match:1", "odds": {"markets": [
            {"name": "Handicap", "id": 1, "status": 0,
             "outcomes": {"Home (3:0)": 1.30, "Away (0:3)": 3.0}},
            {"name": "1X2", "id": 2, "status": 0,
             "outcomes": {"Home": 2.0, "Draw": 3.0, "Away": 3.5}}]}}]
        v = _v(story_pick={"market": "1X2", "outcome": "Home",
                           "family": "1x2", "odds": 2.0})
        rows, extra = clog.build_rows(events, [], [v], "2026-12-15")
        story = [r for r in rows if r.get("story_candidate")]
        selected = [r for r in rows if r.get("selected")]
        self.assertEqual(len(story), 1)
        self.assertEqual((story[0]["market"], story[0]["outcome"]),
                         ("1X2", "Home"))
        self.assertEqual(len(selected), 1)
        self.assertTrue(selected[0]["priced"])
        self.assertIsNotNone(selected[0]["model_p"])
        self.assertEqual(clog.validate_rows(rows, events, [v]), [])
        summary = clog.summarise(rows, extra)
        self.assertEqual(summary["story_candidates_logged"], 1)
        self.assertEqual(summary["selected_logged"], 1)

    def test_validate_flags_missing_story_candidate(self):
        events = [{"eventId": "sr:match:1", "odds": {"markets": [
            {"name": "Handicap", "id": 1, "status": 0,
             "outcomes": {"Home (3:0)": 1.30}}]}}]
        v = _v(story_pick={"market": "1X2", "outcome": "Home",
                           "family": "1x2"})
        rows, _ = clog.build_rows(events, [], [v], "2026-12-15")
        rows = [r for r in rows if not r.get("story_candidate")]
        problems = clog.validate_rows(rows, events, [v])
        self.assertTrue(any("story candidate" in p for p in problems),
                        problems)

    def test_argmax_story_only_no_global_fallthrough(self):
        verdict = {"story_pick": {"market": "Handicap",
                                  "outcome": "Home (0:1)",
                                  "family": "handicap_3way"}}
        pool = [{"market": "Over/Under", "outcome": "Over 2.5",
                 "family": "totals", "combined_score": 90.0},
                {"market": "1X2", "outcome": "Home",
                 "family": "1x2", "combined_score": 60.0}]
        best, rec = doctrine.choose_pick(pool, verdict,
                                         under_argmax=False)
        self.assertIsNone(best)
        self.assertEqual(rec["selector"],
                         "story_first_no_aligned_candidate")

    def test_under_pivot_still_lands_non_under_labelled(self):
        verdict = {"story_pick": {"market": "Handicap",
                                  "outcome": "Home (0:1)",
                                  "family": "handicap_3way"}}
        pool = [{"market": "Over/Under", "outcome": "Over 2.5",
                 "family": "totals", "combined_score": 90.0}]
        best, rec = doctrine.choose_pick(pool, verdict,
                                         under_argmax=True)
        self.assertIsNotNone(best)
        self.assertEqual(rec["selector"],
                         "story_first_fallthrough_global_argmax")


if __name__ == "__main__":
    unittest.main()
