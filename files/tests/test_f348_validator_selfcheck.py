"""F-348 consolidation tests: validator + selfcheck severity.

Peter approved A (12 Dec 2026): every fixture carries a market,
gates are labels, slip eligibility is separate, labelled selections
are scored separately. Gate findings on labelled board-only
selections WARN; the same findings on eligible/in-slip selections
FAIL; eligibility incoherence (R30) always FAILs.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if FILES not in sys.path:
    sys.path.insert(0, FILES)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vb = _load("validate_board_f348", os.path.join(FILES, "validate_board.py"))
sv = _load("story_validator_f348", os.path.join(FILES, "story_validator.py"))
esc = _load("engine_selfcheck_f348",
            os.path.join(FILES, "engine_selfcheck.py"))
from engine import phase5_checks as p5  # noqa: E402


def verdict(**kw):
    v = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "level": "Senior",
         "kickoff_wat": "2026-12-12 18:00:00+01:00",
         "verdict": "SELECTION", "market": "Over/Under",
         "market_family": "totals", "market_id": "18", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 80,
         "raw_edge": 5.0, "confidence": 70, "value_edge": 5.0,
         "ev_value": 5.0, "implied_prob": 0.77,
         "combined_score": 70.0,
         "score_breakdown": {"edge": 70, "confidence": 70, "data": 70,
                             "lowvar": 70, "news": 70},
         "story_pick": {"market": "Over/Under", "outcome": "Over 1.5"},
         "story_disagrees": False, "pivoted": False,
         # Slice C item 6: one snapshot repriced this selection.
         "odds_snapshot_id": "snap-test",
         "odds_check": {"checked": True, "book_odds": 1.30,
                        "checked_at": "2026-12-02T00:20:00Z",
                        "snapshot_id": "snap-test"}}
    v.update(kw)
    return v


def run_validator(verdicts, slips=None):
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
        old = sys.argv
        sys.argv = argv
        buf = StringIO()
        try:
            with redirect_stdout(buf):
                code = vb.main()
        finally:
            sys.argv = old
        return code, buf.getvalue()


STALE = {"combined_score": 10.0}  # R22 recompute mismatch vs breakdown


class TestLabelledSeverity(unittest.TestCase):
    def test_labelled_board_only_r22_warns(self):
        v = verdict(slip_eligible=True, gate_labels=["negative_ev"],
                    slip_ineligible_reason="gate_labels:negative_ev",
                    **STALE)
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)
        self.assertIn("WARN R22", out)
        self.assertIn("labelled", out)

    def test_eligible_r22_still_fails(self):
        v = verdict(slip_eligible=True, gate_labels=[], **STALE)
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R22", out)

    def test_legacy_no_eligibility_r22_still_fails(self):
        code, out = run_validator([verdict(**STALE)])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R22", out)

    def test_labelled_in_slip_r22_warns_r30_fails_ineligible(self):  # C-plus
        v = verdict(slip_eligible=False, gate_labels=["negative_ev"],
                    slip_ineligible_reason="gate_labels:negative_ev",
                    **STALE)
        slips = {"slips": [{"name": "3 odds", "legs": [dict(v)]}]}
        code, out = run_validator([v], slips)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R30", out)
        self.assertIn("WARN R22", out)

    def test_eligible_with_labels_passes_r30(self):  # C-plus F-350
        v = verdict(slip_eligible=True, gate_labels=["negative_ev"])
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)

    def test_ineligible_without_label_or_reason_fails_r30(self):
        v = verdict(slip_eligible=False, gate_labels=[])
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R30", out)

    def test_clean_eligible_passes(self):
        v = verdict(slip_eligible=True, gate_labels=[])
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)


def story_verdict(eid="sr:match:100"):
    return {"eventId": eid, "story": "GOALS", "no_bet": False,
            "thin_data": False, "data_100": 80,
            "selection": {"story": "GOALS", "market": "Over/Under",
                          "outcome": "Over 2.5", "direction": "over",
                          "line_distance": 4.5, "line_selected": 2.5},
            "legs": []}


class TestStoryValidatorBoardContext(unittest.TestCase):
    def test_vl_off_board_warns(self):
        fails, warns = sv.check_story_rules(
            [story_verdict("sr:match:999")],
            board_ids={"sr:match:100"}, labelled_ids=set())
        self.assertEqual(fails, [])
        self.assertTrue(any(w.startswith("V-L1") for w in warns), warns)
        self.assertTrue(any(w.startswith("V-L2") for w in warns), warns)

    def test_vl_labelled_warns(self):
        fails, warns = sv.check_story_rules(
            [story_verdict()], board_ids={"sr:match:100"},
            labelled_ids={"sr:match:100"})
        self.assertEqual(fails, [])
        self.assertTrue(any(w.startswith("V-L1") for w in warns), warns)

    def test_vl_on_board_eligible_fails(self):
        fails, _warns = sv.check_story_rules(
            [story_verdict()], board_ids={"sr:match:100"},
            labelled_ids=set())
        self.assertTrue(any(f.startswith("V-L1") for f in fails), fails)
        self.assertTrue(any(f.startswith("V-L2") for f in fails), fails)

    def test_vl_standalone_still_fails(self):
        fails, _warns = sv.check_story_rules([story_verdict()])
        self.assertTrue(any(f.startswith("V-L1") for f in fails), fails)

    def test_under_labelled_board_only_warns_f348(self):
        # F-348: labelled board-only fixture WARNs; an on-board
        # unlabelled Under FAILs V-S2/R17 (rule 17 HARD).
        v = story_verdict()
        v["selection"]["direction"] = "under"
        v["selection"]["outcome"] = "Under 2.5"
        fails, warns = sv.check_story_rules(
            [v], board_ids={"sr:match:100"},
            labelled_ids={"sr:match:100"})
        self.assertFalse(any(f.startswith("V-S2") for f in fails), fails)
        self.assertTrue(any(w.startswith("V-S2") for w in warns), warns)


def leg_result(eid, hard=True):
    checks = {"D2": {"status": "DISAGREE" if hard else "AGREE"}}
    return {"eventId": eid, "verdict": "MISMATCH", "checks": checks,
            "goal_verifier": {"action": "KEEP"},
            "fixture": "A v B", "market": "Over/Under",
            "outcome": "Over 1.5"}


class TestPhase5LabelledAccounting(unittest.TestCase):
    def test_labelled_hard_legs_do_not_withhold(self):
        results = [leg_result("sr:match:%d" % i) for i in range(10)]
        ids = [r["eventId"] for r in results]
        summary = p5.board_integrity_summary(
            results, ids, labelled_ids=set(ids))
        self.assertEqual(summary["selections"], 0)
        self.assertEqual(summary["labelled_selections"], 10)
        self.assertEqual(len(summary["labelled_hard_legs"]), 10)
        self.assertEqual(summary["shipping_hard_legs"], [])
        withhold, _reason = p5.hard_block_decision(summary)
        self.assertFalse(withhold)

    def test_unlabelled_hard_legs_still_withhold(self):
        results = [leg_result("sr:match:%d" % i) for i in range(10)]
        ids = [r["eventId"] for r in results]
        summary = p5.board_integrity_summary(results, ids)
        withhold, _reason = p5.hard_block_decision(summary)
        self.assertTrue(withhold)


class TestVerifyBookedCodesIneligible(unittest.TestCase):
    def test_ineligible_booked_leg_is_problem(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        v = verdict(slip_eligible=False, gate_labels=["negative_ev"])
        with open(os.path.join(d, "verdicts.json"), "w") as f:
            json.dump({"verdicts": [v]}, f)
        with open(os.path.join(d, "slips.json"), "w") as f:
            json.dump({"slips": [{"name": "3 odds", "category": "3_odds",
                                  "legs": [{"eventId": v["eventId"],
                                            "market": v["market"],
                                            "outcome": v["outcome"]}]}]}, f)
        with open(os.path.join(d, "codes.json"), "w") as f:
            json.dump({"codes": {"3 odds": "ABC123"},
                       "slips": [{"category": "3_odds",
                                  "display_name": "3 odds",
                                  "code": "ABC123"}]}, f)
        ok, problems, _detail = esc.verify_booked_codes(d, "2026-12-12")
        self.assertFalse(ok)
        self.assertTrue(any("slip-ineligible" in p for p in problems),
                        problems)


if __name__ == "__main__":
    unittest.main()
