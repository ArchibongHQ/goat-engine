"""Tests for cap_reports.py (staged).

Run from the CAP_REPORTS staging dir:
    python3 -m unittest discover -s tests -v
or:
    python3 tests/test_cap_reports.py

The 1 Dec regression tests read the real corrected board in
~/workspace/daily-runs/2026-12-01/ (slips_v6_corrected.json +
booking_v6_corrected.json + codes_v6_corrected.json). If the fixture
files are absent the regression tests fail loudly — they are the anchor
for this module, not optional.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from ci_skip import requires_fixture

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cap_reports  # noqa: E402

STAGING_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Live layout: files/tests -> files -> goals/... ; the 1 Dec run folder is
# NOT reachable by a fixed relative climb from here, so pin it absolutely
# (same convention as test_golden_master_e7.py's RUN_DIR).
RUN_FOLDER_2026_12_01 = "/home/hatch/workspace/daily-runs/2026-12-01"


def legs(n, prefix="sr:match:1000000"):
    """n synthetic legs as bare eventId strings (unique)."""
    return ["%s%02d" % (prefix, i) for i in range(n)]


def leg_dicts(n):
    """n synthetic legs as leg dicts with eventId + market."""
    return [{"eventId": "sr:match:2000000%02d" % i,
             "market": "1X2", "outcome": "Home"} for i in range(n)]


class TestSplitParts(unittest.TestCase):
    def test_zero_is_no_parts(self):
        self.assertEqual(cap_reports.split_parts(0), [])

    def test_under_ceiling_is_one_part(self):
        self.assertEqual(cap_reports.split_parts(1), [1])
        self.assertEqual(cap_reports.split_parts(39), [39])

    def test_at_ceiling_is_one_part(self):
        self.assertEqual(cap_reports.split_parts(40), [40])

    def test_one_over_ceiling_splits(self):
        self.assertEqual(cap_reports.split_parts(41), [40, 1])

    def test_55_splits_40_plus_15(self):
        # The task's synthetic case.
        self.assertEqual(cap_reports.split_parts(55), [40, 15])

    def test_50_splits_40_plus_10(self):
        # 50 fits the site cap but not the internal ceiling.
        self.assertEqual(cap_reports.split_parts(50), [40, 10])

    def test_80_and_81(self):
        self.assertEqual(cap_reports.split_parts(80), [40, 40])
        self.assertEqual(cap_reports.split_parts(81), [40, 40, 1])

    def test_120_is_three_equal_parts(self):
        self.assertEqual(cap_reports.split_parts(120), [40, 40, 40])

    def test_parts_never_exceed_ceiling_and_sum_to_total(self):
        for n in range(0, 201):
            parts = cap_reports.split_parts(n)
            self.assertEqual(sum(parts), n)
            self.assertTrue(all(1 <= p <= 40 for p in parts))

    def test_custom_ceiling(self):
        self.assertEqual(cap_reports.split_parts(55, ceiling=50), [50, 5])
        self.assertEqual(cap_reports.split_parts(55, ceiling=25),
                         [25, 25, 5])

    def test_negative_and_non_int_rejected(self):
        for bad in (-1, 1.5, "55", True, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                cap_reports.split_parts(bad)
        with self.assertRaises(ValueError):
            cap_reports.split_parts(55, ceiling=0)


class TestSlipsByName(unittest.TestCase):
    def test_daily_shape(self):
        data = {"date": "2026-12-01",
                "slips": [{"name": "top_10", "legs": legs(10)},
                          {"name": "goals", "legs": leg_dicts(3)}]}
        out = cap_reports.slips_by_name(data)
        self.assertEqual(sorted(out), ["goals", "top_10"])
        self.assertEqual(len(out["top_10"]), 10)

    def test_rerun_shape(self):
        data = {"top_10": {"legs": legs(10), "mean_combined_score": 80},
                "top_40": {"legs": legs(40)}}
        out = cap_reports.slips_by_name(data)
        self.assertEqual(len(out["top_40"]), 40)

    def test_bare_list_shape(self):
        out = cap_reports.slips_by_name(
            [{"name": "a", "legs": legs(2)}, {"name": "b", "legs": []}])
        self.assertEqual(len(out["a"]), 2)
        self.assertEqual(out["b"], [])

    def test_bare_leg_list_value(self):
        out = cap_reports.slips_by_name({"x": legs(5)})
        self.assertEqual(len(out["x"]), 5)

    def test_metadata_keys_are_skipped_not_counted(self):
        # Re-run shape: slip entries sit beside metadata keys. The
        # metadata is skipped, never counted as a slip.
        data = {"date": "2026-12-01", "version": 6,
                "generated_at_utc": "2026-12-01T13:00:00Z",
                "ranking": "combined_score",
                "corrections_applied": ["fixed DNB edges"],
                "top_10": {"legs": legs(10), "mean_combined_score": 80}}
        out = cap_reports.slips_by_name(data)
        self.assertEqual(list(out), ["top_10"])
        self.assertEqual(len(out["top_10"]), 10)

    def test_dict_with_no_slips_raises_in_build_not_silently_empty(self):
        # A non-empty dict that yields no slips is a wrong file, not an
        # empty board — the report refuses it instead of reporting zero.
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report(
                {"date": "2026-12-01", "version": 6})
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"top_10": {"mean": 80}})
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"top_10": [1, 2, 3]})
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report("nope")

    def test_list_shape_malformed_entry_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.slips_by_name({"slips": [{"foo": 1}]})
        with self.assertRaises(ValueError):
            cap_reports.slips_by_name([{"foo": 1}])


class TestBuildCapReportSynthetic(unittest.TestCase):
    def test_55_leg_slip_reports_split_40_plus_15(self):
        report = cap_reports.build_cap_report(
            {"oversize": {"legs": legs(55)}})
        self.assertEqual(report["status"], "split_required")
        entry = report["slips"][0]
        self.assertEqual(entry["category"], "oversize")
        self.assertEqual(entry["leg_count"], 55)
        self.assertEqual(entry["internal_ceiling"], 40)
        self.assertEqual(entry["site_cap"], 50)
        self.assertFalse(entry["within_internal_ceiling"])
        # 55 as a single code could not even load on the site.
        self.assertFalse(entry["within_site_cap"])
        self.assertTrue(entry["split_required"])
        self.assertEqual(entry["parts"], 2)
        self.assertEqual(entry["part_leg_counts"], [40, 15])
        self.assertTrue(entry["parts_within_site_cap"])
        # No booking file: the cap figures are still real, and the
        # booking cross-check says so honestly instead of inventing.
        self.assertEqual(entry["booked_leg_count"], None)
        self.assertEqual(entry["booking_status"], "unbooked")
        self.assertIsNone(entry["booking_matches_slips"])
        self.assertEqual(report["totals"]["splits_required"], 1)
        self.assertEqual(report["totals"]["legs_over_internal_ceiling"], 15)
        self.assertEqual(report["totals"]["parts_total"], 2)

    def test_45_leg_slip_fits_site_cap_but_not_ceiling(self):
        entry = cap_reports.build_cap_report(
            {"mid": {"legs": legs(45)}})["slips"][0]
        self.assertTrue(entry["within_site_cap"])
        self.assertFalse(entry["within_internal_ceiling"])
        self.assertEqual(entry["part_leg_counts"], [40, 5])

    def test_empty_slip(self):
        report = cap_reports.build_cap_report({"empty": {"legs": []}})
        entry = report["slips"][0]
        self.assertEqual(entry["status"], "empty")
        self.assertEqual(entry["parts"], 0)
        self.assertEqual(entry["part_leg_counts"], [])
        self.assertEqual(report["status"], "empty")

    def test_no_slips_at_all(self):
        report = cap_reports.build_cap_report({})
        self.assertEqual(report["status"], "empty")
        self.assertEqual(report["slips"], [])
        self.assertEqual(report["totals"]["slips"], 0)

    def test_booking_mismatch_is_reported_not_hidden(self):
        report = cap_reports.build_cap_report(
            {"top_40": {"legs": legs(40)}},
            booking={"slips": {"top_40": {
                "code": "XXXXXX", "requested": 40, "booked": 38,
                "booked_legs": leg_dicts(38)}}})
        entry = report["slips"][0]
        self.assertEqual(entry["status"], "booking_mismatch")
        self.assertEqual(entry["booked_leg_count"], 38)
        self.assertEqual(entry["requested_leg_count"], 40)
        self.assertEqual(entry["legs_dropped_at_booking"], 2)
        self.assertFalse(entry["booking_matches_slips"])
        self.assertEqual(entry["code"], "XXXXXX")
        self.assertEqual(entry["code_source"], "booking")

    def test_code_mismatch_between_booking_and_codes_files(self):
        report = cap_reports.build_cap_report(
            {"top_10": {"legs": legs(10)}},
            booking={"slips": {"top_10": {
                "code": "AAAAAA", "requested": 10, "booked": 10,
                "booked_legs": leg_dicts(10)}}},
            codes={"slips": [{"category": "top_10", "code": "BBBBBB",
                              "legs": 10}]})
        entry = report["slips"][0]
        self.assertTrue(entry["code_mismatch"])
        self.assertEqual(entry["code"], "AAAAAA")  # booking wins
        self.assertEqual(entry["status"], "booking_mismatch")

    def test_booking_without_booked_legs_list_uses_booked_field(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(7)}},
            booking={"slips": {"s": {"code": "C", "requested": 7,
                                     "booked": 7}}})["slips"][0]
        self.assertEqual(entry["booked_leg_count"], 7)
        self.assertEqual(entry["booking_status"], "booked")

    def test_unique_event_count_and_missing_event_ids(self):
        legs_mixed = [{"eventId": "sr:match:1"}, {"eventId": "sr:match:1"},
                      {"market": "1X2"}, "sr:match:2"]
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs_mixed}})["slips"][0]
        self.assertEqual(entry["leg_count"], 4)
        self.assertEqual(entry["unique_event_count"], 2)
        self.assertEqual(entry["legs_missing_event_id"], 1)

    def test_overall_status_pairwise_ordering(self):
        # The full precedence, one pair at a time: split_required >
        # booking_mismatch > ok, and "empty" only when every slip is
        # empty (a board with one empty slip and one ok slip is "ok").
        mismatch_booking = {"slips": {"b": {"code": "A", "requested": 10,
                                            "booked": 9,
                                            "booked_legs": leg_dicts(9)}}}
        self.assertEqual(
            cap_reports.build_cap_report(
                {"a": {"legs": legs(10)}, "b": {"legs": legs(55)}})
            ["status"], "split_required")
        self.assertEqual(
            cap_reports.build_cap_report(
                {"a": {"legs": legs(10)}},
                booking={"slips": {"a": {"code": "A", "requested": 10,
                                         "booked": 9,
                                         "booked_legs": leg_dicts(9)}}}
                )["status"], "booking_mismatch")
        self.assertEqual(
            cap_reports.build_cap_report(
                {"a": {"legs": legs(55)}, "b": {"legs": legs(10)}},
                booking=mismatch_booking)["status"],
            "split_required")  # split beats mismatch
        self.assertEqual(
            cap_reports.build_cap_report(
                {"a": {"legs": []}, "b": {"legs": legs(10)}})["status"],
            "ok")  # one empty slip + one ok slip is "ok", not "empty"
        self.assertEqual(
            cap_reports.build_cap_report(
                {"a": {"legs": []}, "b": {"legs": []}})["status"],
            "empty")  # every slip empty -> "empty"
        self.assertEqual(
            cap_reports.build_cap_report(
                {"a": {"legs": []}},
                booking={"slips": {"a": {"code": "A", "requested": 0,
                                         "booked": 1,
                                         "booked_legs": leg_dicts(1)}}}
                )["status"],
            "booking_mismatch")  # mismatch beats empty

    def test_overall_status_worst_wins(self):
        report = cap_reports.build_cap_report({
            "a": {"legs": legs(10)},
            "b": {"legs": legs(55)},
        })
        self.assertEqual(report["status"], "split_required")
        self.assertEqual(report["totals"]["legs"], 65)
        self.assertEqual(report["totals"]["parts_total"], 3)


@requires_fixture("runs_2026_12_01")
class TestDec1Regression(unittest.TestCase):
    """The 1 Dec corrected board is the regression fixture: Top 40
    HQS04D has exactly 40 legs, Top 10 QV2EF0 has 10. Both must report
    40/40/50 and 10/40/50 with no split, and the booking cross-check
    must match the real booking + codes files."""

    @classmethod
    def setUpClass(cls):
        cls.slips_path = os.path.join(RUN_FOLDER_2026_12_01,
                                      "slips_v6_corrected.json")
        cls.booking_path = os.path.join(RUN_FOLDER_2026_12_01,
                                        "booking_v6_corrected.json")
        cls.codes_path = os.path.join(RUN_FOLDER_2026_12_01,
                                      "codes_v6_corrected.json")
        for path in (cls.slips_path, cls.booking_path, cls.codes_path):
            if not os.path.exists(path):
                # Fail loudly, never skip: the regression fixture is the
                # anchor for this module, not optional.
                raise AssertionError("regression fixture missing: %s" % path)
        cls.report = cap_reports.build_cap_report_from_files(
            RUN_FOLDER_2026_12_01, "slips_v6_corrected.json",
            "booking_v6_corrected.json", "codes_v6_corrected.json")
        cls.by_name = {e["category"]: e for e in cls.report["slips"]}

    def test_two_slips_fifty_legs_total(self):
        self.assertEqual(self.report["totals"]["slips"], 2)
        self.assertEqual(self.report["totals"]["legs"], 50)
        self.assertEqual(self.report["status"], "ok")
        self.assertEqual(self.report["totals"]["splits_required"], 0)
        self.assertEqual(self.report["totals"]["booking_mismatches"], 0)
        self.assertEqual(self.report["totals"]["unbooked_slips"], 0)

    def test_top40_hqs04d_reports_40_40_50_no_split(self):
        e = self.by_name["top_40"]
        self.assertEqual(e["leg_count"], 40)
        self.assertEqual(e["internal_ceiling"], 40)
        self.assertEqual(e["site_cap"], 50)
        self.assertTrue(e["within_internal_ceiling"])
        self.assertTrue(e["within_site_cap"])
        self.assertFalse(e["split_required"])
        self.assertEqual(e["parts"], 1)
        self.assertEqual(e["part_leg_counts"], [40])
        self.assertEqual(e["code"], "HQS04D")
        self.assertEqual(e["booked_leg_count"], 40)
        self.assertEqual(e["requested_leg_count"], 40)
        self.assertEqual(e["legs_dropped_at_booking"], 0)
        self.assertTrue(e["booking_matches_slips"])
        self.assertEqual(e["status"], "ok")
        self.assertEqual(e["unique_event_count"], 40)

    def test_top10_qv2ef0_reports_10_40_50_no_split(self):
        e = self.by_name["top_10"]
        self.assertEqual(e["leg_count"], 10)
        self.assertEqual(e["internal_ceiling"], 40)
        self.assertEqual(e["site_cap"], 50)
        self.assertFalse(e["split_required"])
        self.assertEqual(e["parts"], 1)
        self.assertEqual(e["part_leg_counts"], [10])
        self.assertEqual(e["code"], "QV2EF0")
        self.assertEqual(e["booked_leg_count"], 10)
        self.assertEqual(e["status"], "ok")

    def test_text_summary_names_both_codes_and_no_splits(self):
        text = cap_reports.render_cap_report_text(self.report)
        self.assertIn("top_40: 40 legs, ok (at ceiling) — HQS04D.", text)
        self.assertIn("top_10: 10 legs, ok — QV2EF0.", text)
        self.assertIn("No splits required.", text)


class TestFromFilesAndCLI(unittest.TestCase):
    def test_missing_slips_file_is_a_clear_error(self):
        with self.assertRaises(ValueError) as cm:
            cap_reports.build_cap_report_from_files(
                RUN_FOLDER_2026_12_01, "does_not_exist.json")
        self.assertIn("not found", str(cm.exception))

    def test_corrupt_json_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "slips.json")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("{not json")
            with self.assertRaises(ValueError) as cm:
                cap_reports.build_cap_report_from_files(tmp, "slips.json")
            self.assertIn("not valid JSON", str(cm.exception))

    @requires_fixture("runs_2026_12_01")
    def test_run_date_defaults_to_folder_basename(self):
        report = cap_reports.build_cap_report_from_files(
            RUN_FOLDER_2026_12_01, "slips_v6_corrected.json")
        self.assertEqual(report["run_date"], "2026-12-01")

    def test_cli_writes_atomic_report_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            slips = {"big": {"legs": legs(55)},
                     "small": {"legs": legs(10)}}
            with open(os.path.join(tmp, "slips.json"), "w",
                      encoding="utf-8") as f:
                json.dump(slips, f)
            out = os.path.join(tmp, "cap_enforcement.json")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(STAGING_DIR, "cap_reports.py"),
                 tmp, "--slips", "slips.json", "--out", out,
                 "--run-date", "2026-12-01"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with open(out, encoding="utf-8") as f:
                report = json.load(f)
            self.assertEqual(report["status"], "split_required")
            by_name = {e["category"]: e for e in report["slips"]}
            self.assertEqual(by_name["big"]["part_leg_counts"], [40, 15])
            self.assertEqual(by_name["small"]["part_leg_counts"], [10])
            self.assertNotIn("No splits required.", proc.stderr)
            self.assertIn("1 slip(s) require splitting.", proc.stderr)

    def test_cli_missing_slips_exits_two(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(STAGING_DIR, "cap_reports.py"),
             RUN_FOLDER_2026_12_01, "--slips", "does_not_exist.json"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not found", proc.stderr)


class TestLegValidation(unittest.TestCase):
    def test_int_leg_raises_not_crashes(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"s": {"legs": [123]}})

    def test_bare_string_without_event_prefix_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"s": {"legs": ["hello"]}})

    def test_dict_leg_with_non_string_event_id_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report(
                {"s": {"legs": [{"eventId": ["x"]}]}})
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report(
                {"s": {"legs": [{"eventId": 42}]}})

    def test_empty_string_event_id_counts_as_missing(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": [{"eventId": ""}]}})["slips"][0]
        self.assertEqual(entry["unique_event_count"], 0)
        self.assertEqual(entry["legs_missing_event_id"], 1)

    def test_leg_event_id_is_defensive(self):
        self.assertEqual(cap_reports.leg_event_id("sr:match:1"),
                         "sr:match:1")
        self.assertIsNone(cap_reports.leg_event_id({}))
        self.assertIsNone(cap_reports.leg_event_id({"eventId": None}))
        self.assertIsNone(cap_reports.leg_event_id(123))

    def test_duplicate_slip_names_raise(self):
        with self.assertRaises(ValueError):
            cap_reports.slips_by_name(
                {"slips": [{"name": "a", "legs": legs(1)},
                           {"name": "a", "legs": legs(5)}]})
        with self.assertRaises(ValueError):
            cap_reports.slips_by_name(
                [{"name": "a", "legs": legs(1)},
                 {"name": "a", "legs": legs(2)}])
        # Two unnamed entries used to collapse onto "?" — now an error.
        with self.assertRaises(ValueError):
            cap_reports.slips_by_name(
                [{"legs": legs(2)}, {"legs": legs(3)}])

    def test_non_string_or_empty_name_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.slips_by_name(
                {"slips": [{"name": 5, "legs": legs(2)}]})
        with self.assertRaises(ValueError):
            cap_reports.slips_by_name(
                {"slips": [{"name": "", "legs": legs(2)}]})


class TestLegsFromValueEdges(unittest.TestCase):
    def test_dict_with_non_list_legs_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"bad": {"legs": 55}})

    def test_bare_list_with_non_leg_items_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"bad": [1, 2, 3]})
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"bad": [legs(1)[0], 2]})

    def test_unknown_key_with_empty_list_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"x": []})

    def test_metadata_empty_list_is_skipped(self):
        out = cap_reports.slips_by_name(
            {"corrections_applied": [], "top_10": {"legs": legs(10)}})
        self.assertEqual(list(out), ["top_10"])

    def test_unknown_key_with_scalar_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"x": 5})

    def test_dict_without_legs_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"bad": {"mean": 80}})


class TestBookingAndCodesReaders(unittest.TestCase):
    def test_booking_bare_dict_shape(self):
        out = cap_reports.booking_by_name(
            {"s": {"code": "A", "requested": 2, "booked": 2}})
        self.assertEqual(list(out), ["s"])

    def test_codes_bare_dict_shape(self):
        # codes_by_name accepts a bare {name: {...}} dict, symmetric
        # with booking_by_name.
        out = cap_reports.codes_by_name({"s": {"code": "A"}})
        self.assertEqual(list(out), ["s"])

    def test_codes_slips_dict_shape(self):
        out = cap_reports.codes_by_name(
            {"slips": {"s": {"code": "A", "legs": 2}}})
        self.assertEqual(out["s"]["code"], "A")

    def test_non_dict_booking_or_codes_entry_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.booking_by_name({"slips": {"s": "oops"}})
        with self.assertRaises(ValueError):
            cap_reports.booking_by_name({"slips": ["oops"]})
        with self.assertRaises(ValueError):
            cap_reports.booking_by_name({"s": [1, 2]})
        with self.assertRaises(ValueError):
            cap_reports.codes_by_name({"s": "oops"})
        with self.assertRaises(ValueError):
            cap_reports.codes_by_name({"slips": [{"name": "s"}, "oops"]})

    def test_duplicate_booking_name_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.booking_by_name(
                {"slips": [{"name": "s", "code": "A"},
                           {"name": "s", "code": "B"}]})

    def test_none_is_empty(self):
        self.assertEqual(cap_reports.booking_by_name(None), {})
        self.assertEqual(cap_reports.codes_by_name(None), {})


class TestBookingCounts(unittest.TestCase):
    def test_ticket_legs_fallback(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(5)}},
            booking={"slips": {"s": {"code": "C", "requested": 5,
                                     "ticket_legs": 5}}})["slips"][0]
        self.assertEqual(entry["booked_leg_count"], 5)
        self.assertEqual(entry["booking_status"], "booked")
        self.assertIsNone(entry["booking_counts_agree"])

    def test_bool_or_non_int_count_is_malformed(self):
        for bad in (True, "5", 1.5, [5]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                cap_reports.build_cap_report(
                    {"s": {"legs": legs(5)}},
                    booking={"slips": {"s": {"requested": bad}}})
            with self.assertRaises(ValueError, msg=repr(bad)):
                cap_reports.build_cap_report(
                    {"s": {"legs": legs(5)}},
                    booking={"slips": {"s": {"booked": bad}}})
            with self.assertRaises(ValueError, msg=repr(bad)):
                cap_reports.build_cap_report(
                    {"s": {"legs": legs(5)}},
                    booking={"slips": {"s": {"ticket_legs": bad}}})

    def test_partial_when_booking_has_no_comparable_field(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(10)}},
            booking={"slips": {"s": {}}})["slips"][0]
        self.assertEqual(entry["booking_status"], "partial")
        self.assertIsNone(entry["booking_matches_slips"])
        self.assertEqual(entry["status"], "ok")

    def test_code_fallback_from_codes_file(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(5)}},
            booking={"slips": {"s": {"requested": 5, "booked": 5,
                                     "booked_legs": leg_dicts(5)}}},
            codes={"slips": [{"category": "s", "code": "CODE99",
                              "legs": 5}]})["slips"][0]
        self.assertEqual(entry["code"], "CODE99")
        self.assertEqual(entry["code_source"], "codes")
        self.assertIsNone(entry["code_mismatch"])

    def test_equal_codes_do_not_mismatch(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": leg_dicts(5)}},
            booking={"slips": {"s": {"code": "AAAAAA", "requested": 5,
                                     "booked": 5,
                                     "booked_legs": leg_dicts(5)}}},
            codes={"slips": [{"category": "s", "code": "AAAAAA",
                              "legs": 5}]})["slips"][0]
        self.assertFalse(entry["code_mismatch"])
        self.assertTrue(entry["booking_matches_slips"])

    def test_one_code_absent_is_not_a_mismatch(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(5)}},
            booking={"slips": {"s": {"code": "AAAAAA", "requested": 5,
                                     "booked": 5}}})["slips"][0]
        self.assertIsNone(entry["code_mismatch"])
        self.assertEqual(entry["booking_status"], "booked")

    def test_non_string_code_raises(self):
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report(
                {"s": {"legs": legs(5)}},
                booking={"slips": {"s": {"code": 123456}}})
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report(
                {"s": {"legs": legs(5)}},
                codes={"slips": [{"category": "s", "code": ""}]})

    def test_legs_excess_when_booked_more_than_requested(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(5)}},
            booking={"slips": {"s": {"requested": 3, "booked": 5,
                                     "booked_legs": leg_dicts(5)}}}
            )["slips"][0]
        self.assertEqual(entry["legs_dropped_at_booking"], 0)
        self.assertEqual(entry["legs_excess_at_booking"], 2)
        self.assertEqual(entry["status"], "booking_mismatch")

    def test_single_count_mismatch(self):
        # booked agrees with the slip but requested does not — still a
        # mismatch, not "ok".
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(10)}},
            booking={"slips": {"s": {"requested": 9, "booked": 10,
                                     "booked_legs": leg_dicts(10)}}}
            )["slips"][0]
        self.assertFalse(entry["booking_matches_slips"])
        self.assertEqual(entry["status"], "booking_mismatch")

    def test_booking_counts_agree_false_when_fields_disagree(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(10)}},
            booking={"slips": {"s": {"requested": 10, "booked": 9,
                                     "booked_legs": leg_dicts(10)}}}
            )["slips"][0]
        self.assertFalse(entry["booking_counts_agree"])
        self.assertEqual(entry["booked_leg_count"], 10)  # list wins
        self.assertEqual(entry["status"], "booking_mismatch")

    def test_event_ids_mismatch_even_when_counts_agree(self):
        # Counts-only matching would call this a match; the event-ID
        # multiset comparison catches it.
        entry = cap_reports.build_cap_report(
            {"s": {"legs": legs(10)}},
            booking={"slips": {"s": {"requested": 10, "booked": 10,
                                     "booked_legs": leg_dicts(10)}}}
            )["slips"][0]
        self.assertFalse(entry["event_ids_match"])
        self.assertFalse(entry["booking_matches_slips"])
        self.assertEqual(entry["status"], "booking_mismatch")

    def test_event_ids_match_when_same_ids(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": leg_dicts(10)}},
            booking={"slips": {"s": {"requested": 10, "booked": 10,
                                     "booked_legs": leg_dicts(10)}}}
            )["slips"][0]
        self.assertTrue(entry["event_ids_match"])
        self.assertTrue(entry["booking_matches_slips"])

    def test_event_ids_match_none_when_ids_incomplete(self):
        slip_legs = leg_dicts(5)
        slip_legs[0] = {"market": "1X2"}  # no eventId
        entry = cap_reports.build_cap_report(
            {"s": {"legs": slip_legs}},
            booking={"slips": {"s": {"requested": 5, "booked": 5,
                                     "booked_legs": leg_dicts(5)}}}
            )["slips"][0]
        self.assertIsNone(entry["event_ids_match"])
        self.assertTrue(entry["booking_matches_slips"])


class TestGhostRows(unittest.TestCase):
    def test_unknown_booking_and_codes_categories_reported(self):
        report = cap_reports.build_cap_report(
            {"s": {"legs": legs(5)}},
            booking={"slips": {"ghost": {"requested": 99, "booked": 99}}},
            codes={"slips": [{"category": "ghost2", "code": "ZZZZZZ"}]})
        self.assertEqual(report["unknown_booking_categories"], ["ghost"])
        self.assertEqual(report["unknown_codes_categories"], ["ghost2"])
        self.assertEqual(report["totals"]["slips"], 1)


class TestStatusPrecedence(unittest.TestCase):
    def test_split_beats_mismatch_and_totals_count_both(self):
        report = cap_reports.build_cap_report(
            {"big": {"legs": legs(55)}},
            booking={"slips": {"big": {"requested": 55, "booked": 50,
                                       "booked_legs": leg_dicts(50)}}})
        entry = report["slips"][0]
        self.assertEqual(entry["status"], "split_required")
        self.assertEqual(entry["booking_status"], "mismatch")
        self.assertEqual(report["totals"]["splits_required"], 1)
        self.assertEqual(report["totals"]["booking_mismatches"], 1)

    def test_mismatch_beats_empty_per_slip(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": []}},
            booking={"slips": {"s": {"requested": 0, "booked": 1,
                                     "booked_legs": leg_dicts(1)}}}
            )["slips"][0]
        self.assertEqual(entry["status"], "booking_mismatch")

    def test_empty_slip_has_no_parts_to_check(self):
        entry = cap_reports.build_cap_report(
            {"s": {"legs": []}})["slips"][0]
        self.assertIsNone(entry["parts_within_site_cap"])

    def test_worst_status_ordering(self):
        self.assertEqual(cap_reports._worst_status({"ok"}), "ok")
        self.assertEqual(cap_reports._worst_status({"empty", "ok"}),
                         "empty")
        self.assertEqual(
            cap_reports._worst_status({"booking_mismatch", "empty", "ok"}),
            "booking_mismatch")
        self.assertEqual(
            cap_reports._worst_status(
                {"split_required", "booking_mismatch", "empty", "ok"}),
            "split_required")


class TestTotalsMixed(unittest.TestCase):
    def test_mixed_board_totals(self):
        report = cap_reports.build_cap_report(
            {"big": {"legs": legs(55)},
             "bad": {"legs": legs(10)},
             "small": {"legs": legs(5)},
             "empty": {"legs": []}},
            booking={"slips": {"bad": {"requested": 10, "booked": 8,
                                       "booked_legs": leg_dicts(8)}}})
        totals = report["totals"]
        self.assertEqual(totals["slips"], 4)
        self.assertEqual(totals["legs"], 70)
        self.assertEqual(totals["splits_required"], 1)
        self.assertEqual(totals["legs_over_internal_ceiling"], 15)
        self.assertEqual(totals["parts_total"], 4)
        self.assertEqual(totals["booking_mismatches"], 1)
        self.assertEqual(totals["unbooked_slips"], 3)
        self.assertEqual(report["status"], "split_required")


class TestRenderText(unittest.TestCase):
    def test_split_rendering_over_site_cap(self):
        text = cap_reports.render_cap_report_text(
            cap_reports.build_cap_report({"big": {"legs": legs(55)}}))
        self.assertIn(
            "big: 55 legs — over the 40-leg ceiling (and over the "
            "50-leg site cap as a single code); split into 2 parts: "
            "40+15.", text)

    def test_split_rendering_within_site_cap(self):
        text = cap_reports.render_cap_report_text(
            cap_reports.build_cap_report({"mid": {"legs": legs(45)}}))
        self.assertIn(
            "mid: 45 legs — over the 40-leg ceiling (and within the "
            "50-leg site cap as a single code); split into 2 parts: "
            "40+5.", text)

    def test_mismatch_rendering_never_says_ok(self):
        report = cap_reports.build_cap_report(
            {"s": {"legs": legs(10)}},
            booking={"slips": {"s": {"code": "AAAAAA", "requested": 10,
                                     "booked": 8,
                                     "booked_legs": leg_dicts(8)}}})
        text = cap_reports.render_cap_report_text(report)
        line = [ln for ln in text.splitlines()
                if ln.startswith("s:")][0]
        self.assertIn("booking mismatch: booked 8, requested 10 against "
                      "10 slip legs — AAAAAA.", line)
        # The mismatch line must not carry the ok label ("booked"
        # contains the substring "ok", so test the label, not the
        # substring).
        self.assertNotIn("legs, ok", line)
        self.assertIn("1 slip(s) disagree with the booking file.", text)

    def test_partial_and_unbooked_rendering(self):
        partial = cap_reports.render_cap_report_text(
            cap_reports.build_cap_report(
                {"s": {"legs": legs(10)}},
                booking={"slips": {"s": {}}}))
        self.assertIn("s: 10 legs, ok — booking record has no counts "
                      "to check.", partial)
        unbooked = cap_reports.render_cap_report_text(
            cap_reports.build_cap_report({"s": {"legs": legs(10)}}))
        self.assertIn("s: 10 legs, ok — not booked yet.", unbooked)
        self.assertIn("1 slip(s) have no booking record.", unbooked)

    def test_empty_slip_and_empty_report_rendering(self):
        text = cap_reports.render_cap_report_text(
            cap_reports.build_cap_report({"s": {"legs": []}}))
        self.assertIn("s: 0 legs (empty slip).", text)
        empty = cap_reports.render_cap_report_text(
            cap_reports.build_cap_report({}))
        self.assertIn("Cap enforcement (internal ceiling 40, site cap "
                      "50): 0 slips, 0 legs total.", empty)
        self.assertIn("No splits required.", empty)

    def test_unknown_categories_rendering(self):
        text = cap_reports.render_cap_report_text(
            cap_reports.build_cap_report(
                {"s": {"legs": legs(5)}},
                booking={"slips": {"ghost": {"requested": 99}}}))
        self.assertIn("Booking rows with no matching slip: ghost.", text)


class TestFromFilesExtra(unittest.TestCase):
    def _write(self, tmp, name, content):
        path = os.path.join(tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_missing_booking_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "slips.json",
                        json.dumps({"s": {"legs": legs(5)}}))
            with self.assertRaises(ValueError) as cm:
                cap_reports.build_cap_report_from_files(
                    tmp, "slips.json", "nope.json")
            self.assertIn("not found", str(cm.exception))

    def test_missing_codes_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "slips.json",
                        json.dumps({"s": {"legs": legs(5)}}))
            with self.assertRaises(ValueError):
                cap_reports.build_cap_report_from_files(
                    tmp, "slips.json", None, "nope.json")

    def test_absolute_and_dotdot_filenames_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "slips.json",
                        json.dumps({"s": {"legs": legs(5)}}))
            with self.assertRaises(ValueError):
                cap_reports.build_cap_report_from_files(
                    tmp, "/tmp/slips.json")
            with self.assertRaises(ValueError):
                cap_reports.build_cap_report_from_files(
                    tmp, "../slips.json")
            with self.assertRaises(ValueError):
                cap_reports.build_cap_report_from_files(
                    tmp, "slips.json", "../booking.json")

    def test_duplicate_json_keys_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "slips.json",
                        '{"s": {"legs": []}, "s": {"legs": []}}')
            with self.assertRaises(ValueError) as cm:
                cap_reports.build_cap_report_from_files(tmp, "slips.json")
            self.assertIn("duplicate", str(cm.exception))

    def test_non_utf8_bytes_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "slips.json"), "wb") as f:
                f.write(b"\xff\xfe{not json")
            with self.assertRaises(ValueError) as cm:
                cap_reports.build_cap_report_from_files(tmp, "slips.json")
            self.assertIn("not valid UTF-8", str(cm.exception))

    def test_deeply_nested_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "slips.json", "[" * 2000 + "]" * 2000)
            with self.assertRaises(ValueError):
                cap_reports.build_cap_report_from_files(tmp, "slips.json")

    def test_run_date_non_date_folder_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            for folder in ("abcd-ef-gh", "2026-13-99"):
                sub = os.path.join(tmp, folder)
                os.mkdir(sub)
                self._write(sub, "slips.json",
                            json.dumps({"s": {"legs": legs(5)}}))
                report = cap_reports.build_cap_report_from_files(
                    sub, "slips.json")
                self.assertIsNone(report["run_date"], folder)

    @requires_fixture("runs_2026_12_01")
    def test_run_date_explicit_override_wins(self):
        report = cap_reports.build_cap_report_from_files(
            RUN_FOLDER_2026_12_01, "slips_v6_corrected.json",
            run_date="2026-12-02")
        self.assertEqual(report["run_date"], "2026-12-02")

    def test_scalar_json_slips_fails_downstream(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "slips.json", "123")
            with self.assertRaises(ValueError):
                cap_reports.build_cap_report_from_files(tmp, "slips.json")

    def test_directory_as_slips_file_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "slips.json"))
            with self.assertRaises(ValueError) as cm:
                cap_reports.build_cap_report_from_files(tmp, "slips.json")
            self.assertIn("cannot read", str(cm.exception))

    def test_empty_list_vs_empty_daily_shape(self):
        self.assertEqual(cap_reports.build_cap_report([])["status"],
                         "empty")
        self.assertEqual(
            cap_reports.build_cap_report({"slips": []})["status"], "empty")
        with self.assertRaises(ValueError):
            cap_reports.build_cap_report({"date": "2026-12-01"})


class TestWriteAtomic(unittest.TestCase):
    def test_roundtrip_replaces_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "report.json")
            report = cap_reports.build_cap_report(
                {"s": {"legs": legs(5)}})
            cap_reports.write_cap_report_atomic(out, report)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["totals"]["legs"], 5)
            report2 = cap_reports.build_cap_report(
                {"s": {"legs": legs(6)}})
            cap_reports.write_cap_report_atomic(out, report2)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["totals"]["legs"], 6)
            leftovers = [n for n in os.listdir(tmp)
                         if n.startswith(".cap-report-")]
            self.assertEqual(leftovers, [])

    def test_failure_preserves_destination_and_leaves_no_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "report.json")
            with open(out, "w", encoding="utf-8") as f:
                f.write("sentinel")
            with self.assertRaises(TypeError):
                cap_reports.write_cap_report_atomic(out, {"bad": object()})
            with open(out, encoding="utf-8") as f:
                self.assertEqual(f.read(), "sentinel")
            leftovers = [n for n in os.listdir(tmp)
                         if n.startswith(".cap-report-")]
            self.assertEqual(leftovers, [])

    def test_non_regular_destination_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                cap_reports.write_cap_report_atomic(
                    tmp, cap_reports.build_cap_report({}))


class TestLoadJsonLimits(unittest.TestCase):
    def test_size_cap_rejects_oversize(self):
        old = cap_reports._MAX_INPUT_BYTES
        cap_reports._MAX_INPUT_BYTES = 100
        try:
            with tempfile.TemporaryDirectory() as tmp:
                with open(os.path.join(tmp, "slips.json"), "w",
                          encoding="utf-8") as f:
                    f.write(" " * 200)
                with self.assertRaises(ValueError) as cm:
                    cap_reports.build_cap_report_from_files(
                        tmp, "slips.json")
                self.assertIn("too large", str(cm.exception))
        finally:
            cap_reports._MAX_INPUT_BYTES = old


class TestSplitPartsCeiling(unittest.TestCase):
    def test_non_int_ceiling_rejected(self):
        for bad in ("40", 1.5, True, None, 0, -1):
            with self.assertRaises(ValueError, msg=repr(bad)):
                cap_reports.split_parts(55, ceiling=bad)


class TestCLIExtra(unittest.TestCase):
    def _write_slips(self, tmp, slips):
        with open(os.path.join(tmp, "slips.json"), "w",
                  encoding="utf-8") as f:
            json.dump(slips, f)

    def test_cli_stdout_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_slips(tmp, {"s": {"legs": legs(10)}})
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(STAGING_DIR, "cap_reports.py"),
                 tmp, "--slips", "slips.json"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["totals"]["legs"], 10)
            self.assertIsNone(report["run_date"])  # tmp name is not a date
            self.assertIn("Cap enforcement", proc.stderr)
            self.assertIn("No splits required.", proc.stderr)
            leftovers = [n for n in os.listdir(tmp)
                         if n.startswith(".cap-report-")]
            self.assertEqual(leftovers, [])

    def test_cli_booking_and_codes_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_slips(tmp, {"s": {"legs": leg_dicts(5)}})
            with open(os.path.join(tmp, "booking.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"slips": {"s": {"code": "AAAAAA",
                                           "requested": 5, "booked": 5,
                                           "booked_legs": leg_dicts(5)}}}, f)
            with open(os.path.join(tmp, "codes.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"slips": [{"category": "s", "code": "AAAAAA",
                                      "legs": 5}]}, f)
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(STAGING_DIR, "cap_reports.py"),
                 tmp, "--slips", "slips.json", "--booking", "booking.json",
                 "--codes", "codes.json"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["slips"][0]["code"], "AAAAAA")
            self.assertTrue(report["slips"][0]["booking_matches_slips"])

    def test_cli_corrupt_booking_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_slips(tmp, {"s": {"legs": legs(5)}})
            with open(os.path.join(tmp, "booking.json"), "w",
                      encoding="utf-8") as f:
                f.write("{not json")
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(STAGING_DIR, "cap_reports.py"),
                 tmp, "--slips", "slips.json", "--booking", "booking.json"],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("not valid JSON", proc.stderr)

    def test_cli_out_to_directory_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_slips(tmp, {"s": {"legs": legs(5)}})
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(STAGING_DIR, "cap_reports.py"),
                 tmp, "--slips", "slips.json", "--out", tmp],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)

    def test_main_return_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_slips(tmp, {"s": {"legs": legs(5)}})
            self.assertEqual(
                cap_reports.main([tmp, "--slips", "slips.json", "--out",
                                  os.path.join(tmp, "out.json")]), 0)
            self.assertEqual(
                cap_reports.main([tmp, "--slips", "nope.json"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
