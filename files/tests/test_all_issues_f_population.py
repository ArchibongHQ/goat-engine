"""Failing-first regressions for F population: Featured 12 plus 51.

The 63-row population is reconciled in fixed board order with exactly
one state per row, aliases share one code with no second booking call,
thin slips stay short, every selected fixture and signed final is
covered or named, and the diagnostic run keeps booker calls and codes
at zero.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import population_reconciliation as pr


def leg(event, market="Match Result", outcome="Home", specifier=""):
    return {"event_id": event, "market": market, "specifier": specifier,
            "outcome": outcome}


def full_entries():
    entries = {}
    for index, key in enumerate(pr.CATEGORY_KEYS):
        entries[key] = {
            "legs": [leg("sr:%d" % (index + 1))],
            "code": "CODE%02d" % index,
            "link": "https://sporty.example/%02d" % index,
        }
    return entries


class LayoutTests(unittest.TestCase):
    def test_layout_is_63_rows_in_fixed_board_order(self):
        self.assertEqual(len(pr.ROW_LAYOUT), 63)
        self.assertEqual(pr.ROW_LAYOUT[0][0], "featured_1")
        self.assertEqual(pr.ROW_LAYOUT[11][0], "featured_12")
        self.assertEqual(pr.ROW_LAYOUT[12][0], "oracle_native_1")
        self.assertEqual(pr.ROW_LAYOUT[36][0], "oracle_native_25")
        self.assertEqual(pr.ROW_LAYOUT[37][0], "single_pick")
        self.assertEqual(pr.ROW_LAYOUT[50][0], "three_odds_enhanced")
        self.assertEqual(pr.ROW_LAYOUT[57][0], "xg_10")
        self.assertEqual(pr.ROW_LAYOUT[58][0], "oracle_best_40")
        self.assertEqual(pr.ROW_LAYOUT[62][0], "arbiter_best_40")
        self.assertEqual(len(pr.CORE_KEYS), 13)
        self.assertEqual(len(pr.OPTIONAL_KEYS), 8)
        self.assertEqual(len(pr.BEST40_KEYS), 5)
        self.assertNotIn("feeling_lucky", [r[0] for r in pr.ROW_LAYOUT])


class DiagnosticTests(unittest.TestCase):
    def test_63_rows_diagnostic_with_booker_calls_zero(self):
        entries = full_entries()
        selected = ["sr:%d" % (i + 1) for i in range(len(pr.CATEGORY_KEYS))]
        signed = [{"event_id": "sr:%d" % (i + 1)}
                  for i in range(len(pr.CATEGORY_KEYS))]
        result = pr.diagnostic_run(entries, signed_finals=signed,
                                   selected_fixtures=selected)
        self.assertTrue(result["ok"], result["faults"])
        self.assertEqual(result["counts"]["rows"], 63)
        self.assertEqual(result["counts"]["bookable"],
                         len(pr.CATEGORY_KEYS))
        self.assertEqual(result["counts"]["lawful_empty"], 63 -
                         len(pr.CATEGORY_KEYS))
        self.assertEqual(sum(result["counts"][s] for s in pr.STATES), 63)
        self.assertEqual(result["booker_calls"], 0)
        self.assertEqual(result["codes"], 0)
        self.assertTrue(result["diagnostic"])
        self.assertEqual(len(result["row_hash"]), 64)

    def test_missing_rows_become_lawful_empty_never_padded(self):
        result = pr.reconcile({})
        self.assertTrue(result["ok"], result["faults"])
        self.assertEqual(result["counts"]["lawful_empty"], 63)
        self.assertEqual(result["counts"]["bookable"], 0)
        for row in result["rows"]:
            self.assertEqual(row["leg_count"], 0)
            self.assertEqual(row["state"], "lawful_empty")
            self.assertIn("lawful empty", row["reason"])


class AliasTests(unittest.TestCase):
    def test_identical_leg_sets_alias_to_one_code_no_second_call(self):
        entries = full_entries()
        same = entries["steady_2"]["legs"]
        entries["steady_5"] = {"legs": list(same)}
        result = pr.reconcile(entries)
        rows = {row["key"]: row for row in result["rows"]}
        self.assertEqual(rows["steady_5"]["state"], "alias")
        self.assertEqual(rows["steady_5"]["code"], rows["steady_2"]["code"])
        self.assertEqual(rows["steady_5"]["alias_of"], rows["steady_2"]["row"])
        self.assertEqual(result["counts"]["bookable"],
                         len(pr.CATEGORY_KEYS) - 1)
        self.assertEqual(result["counts"]["alias"], 1)
        self.assertEqual(result["counts"]["planned_booking_calls"],
                         result["counts"]["bookable"])

    def test_alias_minting_second_code_is_a_fault(self):
        entries = full_entries()
        entries["steady_5"] = {
            "legs": list(entries["steady_2"]["legs"]),
            "code": "OTHER", "link": "https://sporty.example/x"}
        result = pr.reconcile(entries)
        self.assertFalse(result["ok"])
        self.assertTrue(any("alias_minted_second_code" in f
                            for f in result["faults"]))


class GuardFaultTests(unittest.TestCase):
    def test_short_thin_slip_never_padded(self):
        entries = full_entries()
        entries["bold_20"] = {"legs": [leg("sr:900")], "code": "C900",
                              "link": "https://sporty.example/900",
                              "short": True}
        result = pr.reconcile(entries)
        row = [r for r in result["rows"] if r["key"] == "bold_20"][0]
        self.assertTrue(row["short"])
        self.assertEqual(row["leg_count"], 1)
        self.assertTrue(result["ok"], result["faults"])

    def test_over_50_legs_is_a_fault(self):
        entries = full_entries()
        entries["long_100"] = {
            "legs": [leg("sr:x%d" % i) for i in range(51)],
            "code": "C51", "link": "https://sporty.example/51"}
        result = pr.reconcile(entries)
        self.assertTrue(any("over_50_legs" in f for f in result["faults"]))

    def test_named_exception_carries_no_code_and_needs_closed_list(self):
        entries = full_entries()
        entries["bold_10"] = {"exception": "made_up", "code": "C1"}
        result = pr.reconcile(entries)
        faults = result["faults"]
        self.assertTrue(any("unknown_exception" in f for f in faults))
        self.assertTrue(any("non_bookable_carries_code" in f for f in faults))

    def test_uncovered_selected_fixture_stops(self):
        entries = full_entries()
        result = pr.reconcile(entries, selected_fixtures=["sr:missing"])
        self.assertFalse(result["ok"])
        self.assertIn("selected_fixture_uncovered:sr:missing",
                      result["faults"])

    def test_signed_final_coverage_uncovered_unstamped_mismatched(self):
        entries = full_entries()
        signed = [
            {"event_id": "sr:missing"},
            {"event_id": "sr:1", "stamped": False},
            {"event_id": "sr:2", "mismatched": True},
        ]
        result = pr.reconcile(entries, signed_finals=signed)
        counts = result["counts"]
        self.assertEqual(counts["uncovered_finals"], 1)
        self.assertEqual(counts["unstamped_finals"], 1)
        self.assertEqual(counts["mismatched_finals"], 1)
        self.assertFalse(result["ok"])

    def test_closed_lottery_fence_exception_is_lawful(self):
        entries = full_entries()
        signed = [{"event_id": "sr:missing",
                   "exception_code":
                       "signed_final_lottery_fence_exception"}]
        result = pr.reconcile(entries, signed_finals=signed)
        self.assertTrue(result["ok"], result["faults"])

    def test_exception_with_legs_is_a_fault(self):
        entries = full_entries()
        entries["steady_2"] = {
            "legs": [leg("sr:77")],
            "exception": {"exception_code": "market_gone_proven"}}
        result = pr.reconcile(entries)
        self.assertTrue(any("exception_with_legs" in f
                            for f in result["faults"]))


if __name__ == "__main__":
    unittest.main()
