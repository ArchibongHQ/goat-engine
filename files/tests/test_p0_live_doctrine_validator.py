"""P0 LIVE slice A: checklist/doctrine/validator (14 Dec 2026).

Constrained global argmax goes LIVE; rule 17 never-Under preserved
(Under argmax pivots to best non-Under). Pins:
- R17 Under = HARD FAIL, exit 1, labelled or not;
- R29 story deviation labelled/doctrine-marked = WARN, unlabelled =
  FAIL (12-unlabelled root cause), untruthful always FAIL;
- R19 pivoted defects: parenthetical annotation, pivot_record-only
  original; no original anywhere still FAILs (HARD not weakened);
- classification: sync clean, an-no-under stays HARD, no HARD
  reclassified, every item owner+dated;
- story_validator: non-object verdict fails closed (no NameError),
  global-argmax/no-story pick is not V-S1, retired story still FAILs.
"""
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
import checklist_classification as cc  # noqa: E402
import story_validator as sv  # noqa: E402
import validate_board as vb  # noqa: E402


def verdict(**kw):
    v = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "level": "Senior",
         "verdict": "SELECTION", "market": "Over/Under",
         "market_family": "totals", "market_id": "18", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 80,
         "raw_edge": 5.0, "confidence": 85, "implied_prob": 0.77,
         # Slice A proof fields, derived from confidence/odds.
         "c_hat": 85.0, "confidence_calibrated": 85.0,
         "ev_value": 10.5, "lb_chance": 0.80, "lb_ev": 0.04,
         "combined_score": 70.0,
         "score_breakdown": {"edge": 70, "confidence": 70, "data": 70,
                             "lowvar": 70, "news": 70},
         "evaluated_families": {"1x2": "H 45.0 / D 25.0 / A 30.0"},
         "pivoted": False, "gate_labels": [], "slip_eligible": True,
         "story_pick": {"market": "Over/Under", "outcome": "Over 1.5"},
         "story_disagrees": False,
         # Slice C item 6: one snapshot repriced this selection.
         "odds_snapshot_id": "snap-test",
         "odds_check": {"checked": True, "book_odds": 1.30,
                        "checked_at": "2026-12-02T00:20:00Z",
                        "snapshot_id": "snap-test"}}
    v.update(kw)
    return v


def run(verdicts, slips=None):
    with tempfile.TemporaryDirectory() as d:
        vp = os.path.join(d, "verdicts.json")
        with open(vp, "w") as f:
            json.dump(verdicts, f)
        argv = ["validate_board.py", vp]
        if slips is not None:
            sp = os.path.join(d, "slips.json")
            with open(sp, "w") as f:
                json.dump(slips, f)
            argv += ["--slips", sp]
        old, sys.argv = sys.argv, argv
        buf = StringIO()
        try:
            with redirect_stdout(buf):
                code = vb.main()
        finally:
            sys.argv = old
        return code, buf.getvalue()


def story_deviating(**kw):
    # Shipped leg is not the story pick; flag truthful.
    return verdict(story_pick={"market": "1X2", "outcome": "Home"},
                   story_disagrees=True, **kw)


class TestUnderLive(unittest.TestCase):
    def test_under_selection_hard_fail_exit1(self):
        v = verdict(outcome="Under 2.5",
                    story_pick={"market": "Over/Under",
                                "outcome": "Under 2.5"})
        code, out = run([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)
        self.assertNotIn("WARN R17", out)

    def test_under_selection_labelled_still_hard_fail(self):
        v = verdict(outcome="Under 2.5",
                    gate_labels=["global_argmax"],
                    p0_live={"selector": "global_argmax_constrained_non_under",
                             "under_direction": True},
                    story_pick={"market": "Over/Under",
                                "outcome": "Under 2.5"})
        code, out = run([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)

    def test_over_selection_no_r17(self):
        code, out = run([verdict()])
        self.assertEqual(code, 0, out)
        self.assertNotIn("R17", out)


class TestR29Labelling(unittest.TestCase):
    def test_unlabelled_story_deviation_fails(self):
        code, out = run([story_deviating()])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R29", out)
        self.assertIn("[unlabelled violation]", out)

    def test_labelled_story_deviation_warns(self):
        code, out = run([story_deviating(gate_labels=["story_unaligned"])])
        self.assertEqual(code, 0, out)
        self.assertIn("WARN R29", out)

    def test_doctrine_marker_spellings_warn(self):
        for kw in ({"gate_labels": ["global_argmax"]},
                   {"gate_labels": ["doctrine:global_argmax"]},
                   {"doctrine": "global_argmax"},
                   {"selection_doctrine": "global-argmax"},
                   {"global_argmax": True},
                   {"argmax_rank": 1},
                   {"p0_live": {"selector": "global_argmax",
                                "under_direction": False}}):
            with self.subTest(kw=kw):
                code, out = run([story_deviating(**kw)])
                self.assertEqual(code, 0, out)
                self.assertIn("WARN R29", out)

    def test_untruthful_always_fails_even_labelled(self):
        v = verdict(story_disagrees=True,  # shipped leg IS story pick
                    gate_labels=["global_argmax"])
        code, out = run([v])
        self.assertEqual(code, 1, out)
        self.assertIn("story_disagrees_untruthful", out)


class TestR19Pivot(unittest.TestCase):
    def _slips(self, v):
        # Shipped leg carries the verdict proof/snapshot fields
        # (slices A/C); stripping them would trip parity, not R19.
        leg = dict(v)
        leg["pivoted"] = True
        return {"top_10": {"legs": [leg]}}

    def test_parenthetical_annotation_original_passes(self):
        v = verdict(pivoted=True,
                    original_under_market=
                    "Home To Win Either Half No (Under-direction)")
        code, out = run([v], self._slips(v))
        self.assertEqual(code, 0, out)
        self.assertNotIn("FAIL R19", out)

    def test_pivot_record_only_original_passes(self):
        v = verdict(pivoted=True, pivot_record={
            "original_under_market": "Over/Under Under 2.5"})
        code, out = run([v], self._slips(v))
        self.assertEqual(code, 0, out)

    def test_no_original_anywhere_still_fails(self):
        v = verdict(pivoted=True)
        code, out = run([v], self._slips(v))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R19", out)
        self.assertIn("records no original Under market", out)

    def test_annotation_alone_not_under(self):
        self.assertFalse(vb.is_under_text("Over 2.5 (Under-direction)"))
        self.assertTrue(vb.is_under_text(
            "Home To Win Either Half No (Under-direction)"))
        self.assertTrue(vb.is_under_text(
            "Home To Win Either Half No (Under direction) @1.80"))


class TestClassification(unittest.TestCase):
    def test_sync_clean_and_hard_intact(self):
        self.assertEqual(cc.check_sync(), [])
        c = cc.load()
        by = {i["id"]: i for i in c["items"]}
        self.assertEqual(by["an-no-under"]["class"], "HARD")
        self.assertTrue(by["an-no-under"]["blocking"])
        self.assertEqual(
            c["doctrine_change_2026_12_14"]["hard_items_reclassified"], [])
        hard = [i for i in c["items"] if i["class"] == "HARD"]
        # 22 since postbook-quality joined on 23 Dec 2026 as the
        # approved hard gate on the booked board before delivery.
        self.assertEqual(len(hard), 23)
        self.assertEqual(by["postbook-quality"]["class"], "HARD")
        self.assertTrue(by["postbook-quality"]["blocking"])
        for i in c["items"]:
            self.assertTrue(i.get("owner") and i.get("dated"), i)


class TestStoryValidatorDoctrine(unittest.TestCase):
    def _v(self, **kw):
        v = {"eventId": "sr:match:100", "story": "GOALS",
             "selection": {"story": "GOALS", "market": "Over/Under",
                           "outcome": "Over 1.5", "direction": "over"}}
        v.update(kw)
        return v

    def test_non_object_verdict_fails_closed_no_crash(self):
        fails, _w = sv.check_story_rules(["not-a-dict"])
        self.assertTrue(any(f.startswith("V-S1") for f in fails))

    def test_argmax_no_story_not_vs1_but_under_fails_vs2(self):
        v = self._v(story=None, global_argmax=True)
        v["selection"] = {"market": "Over/Under", "outcome": "Under 2.5",
                          "direction": "under"}
        fails, warns = sv.check_story_rules([v])
        self.assertFalse(any(f.startswith("V-S1") for f in fails), fails)
        self.assertTrue(any(f.startswith("V-S2") for f in fails), fails)

    def test_retired_story_still_fails(self):
        v = self._v(story="CARDS")
        v["selection"]["story"] = "CARDS"
        fails, _w = sv.check_story_rules([v])
        self.assertTrue(any(f.startswith("V-S1") for f in fails))


if __name__ == "__main__":
    unittest.main()
