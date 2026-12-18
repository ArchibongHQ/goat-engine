"""Tomorrow-close wiring (lines 42, 46, 340), 18 Dec 2026.

Pivot reconciliation capture, preview four conditions, and BG-02
trimmer lines in shipped text. Fixtures are synthetic.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tomorrow_close as tc


def pivot_verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "A", "away": "B",
         "verdict": "SELECTION", "market": "Double Chance",
         "outcome": "Home or Draw", "market_family": "double_chance",
         "pivoted": True,
         "pivot_record": {
             "original_under_market": "Over/Under Under 2.5",
             "pivoted_to": "Double Chance Home or Draw",
             "doctrine": {"pivot_landing": "story_aligned_non_handicap"}}}
    v.update(kw)
    return v


class PivotReconciliationTest(unittest.TestCase):
    def test_nested_original_fails_before_normalisation_passes_after(self):
        vs = [pivot_verdict()]
        before = tc.pivot_reconciliation(vs)
        self.assertFalse(before["reconciled"])
        self.assertEqual(before["pivots_missing_original"], 1)
        tc.normalize_verdicts(vs)
        after = tc.pivot_reconciliation(vs)
        self.assertTrue(after["reconciled"], after)
        self.assertEqual(vs[0]["pivot_original_market"],
                         "Over/Under Under 2.5")
        self.assertTrue(vs[0]["pivot_is_best_dominant_market"])
        self.assertFalse(vs[0]["pivot_asian_handicap_used"])
        self.assertTrue(vs[0]["pivot_landing_reason"])

    def test_missing_landing_fails(self):
        v = pivot_verdict(market=None, outcome=None,
                          pivot_record={"original_under_market":
                                        "Over/Under Under 2.5"})
        tc.normalize_verdicts([v])
        rec = tc.pivot_reconciliation([v])
        self.assertFalse(rec["reconciled"])
        self.assertEqual(rec["pivots_missing_landing"], 1)

    def test_asian_handicap_not_best_fails(self):
        v = pivot_verdict(
            market="Handicap", outcome="Home (-1.0)",
            market_family="asian_handicap",
            pivot_record={"original_under_market": "Over/Under Under 2.5",
                          "pivoted_to": "Handicap Home (-1.0)"})
        tc.normalize_verdicts([v])
        rec = tc.pivot_reconciliation([v])
        self.assertFalse(rec["reconciled"])
        self.assertEqual(rec["asian_handicap_not_best_count"], 1)

    def test_gg_no_selection_fails(self):
        v = pivot_verdict(pivoted=False, pivot_record=None,
                          market="GG/NG", outcome="No",
                          market_family="btts")
        rec = tc.pivot_reconciliation([v])
        self.assertEqual(rec["under_or_gg_no_selections"], 1)
        self.assertFalse(rec["reconciled"])


def preview_verdict(eid, found, status="searched", **kw):
    v = {"eventId": eid, "home": "A", "away": "B",
         "verdict": "SELECTION", "combined_score": 50,
         "raw_edge": 10, "thin_data": False,
         "previews_found": found, "preview_status": status}
    v.update(kw)
    return v


class PreviewFourConditionsTest(unittest.TestCase):
    def test_all_four_met(self):
        vs = [preview_verdict("e1", 12), preview_verdict("e2", 3)]
        block = tc.preview_four_conditions(
            vs, searched_ok={"e1": 12, "e2": 3}, retry_owed_count=0,
            top_uncertain_below_10_without_note_count=0)
        self.assertTrue(block["all_four_met"], block)
        self.assertTrue(block["previews_found_agrees"])

    def test_totals_disagree_fails(self):
        vs = [preview_verdict("e1", 12)]
        block = tc.preview_four_conditions(
            vs, searched_ok={"e1": 9}, retry_owed_count=0,
            top_uncertain_below_10_without_note_count=0)
        self.assertFalse(block["previews_found_agrees"])
        self.assertFalse(block["all_four_met"])

    def test_unknown_status_and_retry_owed_fail(self):
        vs = [preview_verdict("e1", 0, status=None)]
        block = tc.preview_four_conditions(
            vs, searched_ok={}, retry_owed_count=1,
            top_uncertain_below_10_without_note_count=1)
        self.assertEqual(block["preview_status_known_count"], 0)
        self.assertFalse(block["all_four_met"])


def leg(i, conf):
    return {"home": "H%d" % i, "away": "A%d" % i, "market": "1X2",
            "outcome": "Home", "odds": 1.5, "c_hat": conf,
            "confidence": conf, "eventId": "e%d" % i}


class Bg02Test(unittest.TestCase):
    def test_long_slip_trim_warning_matches_viewslip_maths(self):
        # Same shape as the slip-tools BG-02 fixture: 6 legs, the
        # trimmed strongest half carries the raised chance.
        slip = {"name": "Long", "legs": [leg(i, c) for i, c in
                enumerate([90, 85, 80, 60, 55, 50])]}
        fields = tc.bg02_fields(slip)
        self.assertEqual(fields["bg02_status"], "ok")
        self.assertLess(fields["full_slip_win_chance_pct"], 25)
        self.assertTrue(fields["trim_warning"].startswith(
            "Trim warning: removing "))
        self.assertIn("H5 v A5", fields["trim_suggested_leg"])
        self.assertGreater(fields["trim_raised_chance_pct"],
                           fields["full_slip_win_chance_pct"])
        lines = tc.bg02_lines(slip, fields)
        self.assertTrue(lines[0].startswith(
            "Full slip win chance: "))
        self.assertIn("percent (all legs win)", lines[0])
        self.assertEqual(lines[1], fields["trim_warning"])

    def test_short_slip_no_trim_line_on_longest(self):
        slip = {"name": "Short", "legs": [leg(1, 80), leg(2, 75)]}
        fields = tc.bg02_fields(slip)
        self.assertEqual(fields["full_slip_win_chance_pct"], 60.0)
        self.assertIsNone(fields["trim_warning"])
        lines = tc.bg02_lines(slip, fields, longest_no_trim=True)
        self.assertIn("Full slip win chance: 60.0 percent "
                      "(all legs win).", lines)
        self.assertIn("Trim check: no trim suggested for this slip.",
                      lines)

    def test_chance_under_one_percent_two_decimals(self):
        slip = {"name": "Lottery",
                "legs": [leg(i, 50) for i in range(8)]}
        fields = tc.bg02_fields(slip)
        lines = tc.bg02_lines(slip, fields)
        self.assertIn("0.39 percent", lines[0])
        self.assertNotIn("0.0 percent", lines[0])

    def test_missing_confidence_unavailable_no_invented_chance(self):
        bad = leg(2, 70)
        del bad["c_hat"]
        del bad["confidence"]
        slip = {"name": "Gap", "legs": [leg(1, 80), bad]}
        fields = tc.bg02_fields(slip)
        self.assertEqual(fields["bg02_status"], "unavailable")
        self.assertIsNone(fields["full_slip_win_chance_pct"])
        self.assertEqual(tc.bg02_lines(slip, fields), [])

    def test_stamp_text_files_idempotent(self):
        with tempfile.TemporaryDirectory() as run:
            slips = [{"name": "Steady 2",
                      "legs": [leg(1, 80), leg(2, 75)]}]
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump({"date": "2026-12-19", "slips": slips}, f)
            with open(os.path.join(run, "codes.json"), "w") as f:
                json.dump({"date": "2026-12-19",
                           "codes": {"Steady 2": "ABC123"},
                           "slips": [{"category": "steady_2",
                                      "code": "ABC123"}]}, f)
            for name in ("report.md", "main_chat_board_delivery.txt"):
                with open(os.path.join(run, name), "w") as f:
                    f.write("board\n")
            tc.stamp_run_dir(run)
            tc.stamp_run_dir(run)
            for name in ("report.md", "main_chat_board_delivery.txt"):
                text = open(os.path.join(run, name)).read()
                self.assertEqual(
                    text.count("Full slip win chance:"), 1, name)
                self.assertEqual(text.count("Trim check:"), 1, name)
            stamped = json.load(open(os.path.join(run, "slips.json")))
            self.assertEqual(
                stamped["slips"][0]["full_slip_win_chance_pct"], 60.0)


if __name__ == "__main__":
    unittest.main()
