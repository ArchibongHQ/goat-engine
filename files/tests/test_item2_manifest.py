"""tests/test_item2_manifest.py — standalone tests for ORACLE import item 2
(RunManifest + typed error taxonomy + idempotency keys).

Run from the staging dir:
    python3 -m unittest discover -s tests -v
or:
    python3 tests/test_item2_manifest.py

Builds the manifest from the REAL 1 Dec corrected board files
(verdicts_v6_corrected.json, slips_v6_corrected.json,
booking_v6_corrected.json), copied to a temp dir first — nothing is ever
written into the live run folder. Stdlib only.
"""

import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from ci_skip import requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)
RUN_1DEC = os.path.expanduser("~/workspace/daily-runs/2026-12-01")

sys.path.insert(0, STAGING)

from goat_errors import AgentError, make_error, ERROR_CODES  # noqa: E402
from run_manifest import (  # noqa: E402
    SCHEMA_VERSION, ODDSAPI_MONTHLY_CAP, CostCapExceededError,
    build_manifest, check_cost_cap, idempotency_key, validate_manifest,
    write_manifest_atomic,
)

REAL_FILES = ("verdicts_v6_corrected.json", "slips_v6_corrected.json",
              "booking_v6_corrected.json", "coverage.json",
              "checklist_v6_corrected_fixed2.json")


class RealBoardMixin:
    """Copy the real 1 Dec corrected board into a temp dir (read-only
    source, never written back)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="item2-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        for name in REAL_FILES:
            src = os.path.join(RUN_1DEC, name)
            if os.path.exists(src):
                shutil.copy(src, os.path.join(self.tmp, name))
        with open(os.path.join(
                self.tmp, "verdicts_v6_corrected.json"),
                encoding="utf-8") as f:
            self.verdicts = json.load(f)
        with open(os.path.join(
                self.tmp, "slips_v6_corrected.json"),
                encoding="utf-8") as f:
            self.slips = json.load(f)
        with open(os.path.join(
                self.tmp, "booking_v6_corrected.json"),
                encoding="utf-8") as f:
            self.booking = json.load(f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


@requires_fixture("runs_2026_12_01")
class TestManifestFromRealBoard(RealBoardMixin, unittest.TestCase):
    def test_builds_from_real_1dec_corrected_board(self):
        m = build_manifest(self.tmp, self.verdicts, self.slips,
                           self.booking, calibration="flat-plus-12",
                           run_date="2026-12-01")
        self.assertEqual(validate_manifest(m), [])
        self.assertEqual(m["schema_version"], 1)
        self.assertEqual(m["run_date"], "2026-12-01")
        t = m["totals"]
        # The corrected v6 board is a re-run board: 124 verdicts.
        self.assertEqual(t["fixtures"], 124)
        self.assertEqual(t["selections"], 123)
        self.assertEqual(t["no_bets"], 1)
        self.assertEqual(t["slips"], 2)
        self.assertEqual(t["codes"], 2)
        self.assertEqual(m["codes"], {"top_10": "QV2EF0",
                                      "top_40": "HQS04D"})
        self.assertEqual(t["combined_odds_by_slip"]["top_10"], 72.73)
        self.assertEqual(t["combined_odds_by_slip"]["top_40"], 944590.22)
        # Per-fixture status reconciles with totals.
        pfs = m["per_fixture_status"]
        self.assertEqual(pfs["analysed"], 124)
        self.assertEqual(pfs["selected"], 123)
        self.assertEqual(pfs["no_bet"], 1)
        self.assertEqual(pfs["selected"] + pfs["no_bet"]
                         + pfs["other_verdicts"], pfs["analysed"])

    def test_no_bet_without_reason_code_is_recorded_not_invented(self):
        # The single 1 Dec no-bet (Morocco v Venezuela Women) has no
        # structured no_bet_reason_code. The manifest must count it under
        # the missing-code bucket, never invent a code for it.
        m = build_manifest(self.tmp, self.verdicts, self.slips,
                           self.booking, calibration="flat-plus-12",
                           run_date="2026-12-01")
        by_reason = m["per_fixture_status"]["no_bet_by_reason_code"]
        self.assertEqual(by_reason, {"no_bet_reason_code_missing": 1})
        self.assertEqual(sum(by_reason.values()), 1)

    def test_calibration_snapshot_records_the_map_in_force(self):
        m = build_manifest(self.tmp, self.verdicts, self.slips,
                           self.booking, calibration="flat-plus-12",
                           run_date="2026-12-01")
        self.assertEqual(m["calibration"]["map_version"], "flat-plus-12")
        m2 = build_manifest(self.tmp, self.verdicts, self.slips,
                            self.booking,
                            calibration="interim-backtest-v1",
                            run_date="2026-12-01")
        self.assertEqual(m2["calibration"]["map_version"],
                         "interim-backtest-v1")
        self.assertEqual(m2["calibration"]["band_discounts"]["60-70%"], -9)
        self.assertEqual(m2["calibration"]["corner_extra_discount"], -4)

    def test_missing_cost_figures_are_not_available_not_zero(self):
        m = build_manifest(self.tmp, self.verdicts, self.slips,
                           self.booking, calibration="flat-plus-12",
                           run_date="2026-12-01")
        self.assertEqual(m["cost"]["oddspapi"]["status"], "not_available")
        self.assertIsNone(m["cost"]["oddspapi"]["calls_this_run"])
        self.assertIsNone(m["cost"]["bookie_calls"])
        self.assertEqual(m["cost"]["bookie_calls_status"],
                         "not_available")

    def test_wat_timestamp_is_utc_plus_one(self):
        m = build_manifest(self.tmp, self.verdicts, self.slips,
                           self.booking, calibration="flat-plus-12",
                           run_date="2026-12-01")
        self.assertTrue(m["generated_at_utc"].endswith("+00:00"))
        self.assertTrue(m["generated_at_wat"].endswith("+01:00"))

    def test_write_manifest_atomic_round_trip(self):
        m = build_manifest(self.tmp, self.verdicts, self.slips,
                           self.booking, calibration="flat-plus-12",
                           run_date="2026-12-01")
        out = os.path.join(self.tmp, "manifest.json")
        write_manifest_atomic(out, m)
        with open(out, encoding="utf-8") as f:
            reloaded = json.load(f)
        self.assertEqual(reloaded, m)
        self.assertEqual(validate_manifest(reloaded), [])
        # The live run folder was not touched.
        self.assertFalse(os.path.exists(
            os.path.join(RUN_1DEC, "manifest.json")))


class TestCostCap(unittest.TestCase):
    def test_cap_check_passes_under_cap(self):
        err = check_cost_cap({"oddspapi_calls": 10,
                              "oddspapi_calls_month_to_date": 200})
        self.assertIsNone(err)

    def test_cap_check_fails_when_projection_exceeds_250(self):
        err = check_cost_cap({"oddspapi_calls": 51,
                              "oddspapi_calls_month_to_date": 200})
        self.assertIsNotNone(err)
        self.assertEqual(err.code, "CONFIG_ERROR")
        self.assertEqual(err.subtype, "oddspapi_monthly_cap")
        # Aligned to CALL_COUNTING's "no" at landing (2 Dec 2026):
        # an over-cap raise is not retryable by asking a human.
        self.assertEqual(err.retryable, "no")
        self.assertIn("251", err.message)

    def test_cap_check_fails_at_exactly_251_and_passes_at_250(self):
        self.assertIsNone(check_cost_cap(
            {"oddspapi_calls": 50, "oddspapi_calls_month_to_date": 200}))
        self.assertIsNotNone(check_cost_cap(
            {"oddspapi_calls": 51, "oddspapi_calls_month_to_date": 200}))

    def test_build_manifest_raises_on_cap_breach(self):
        with self.assertRaises(CostCapExceededError) as ctx:
            build_manifest("/tmp", [], {}, None,
                           cost={"oddspapi_calls": 100,
                                 "oddspapi_calls_month_to_date": 200},
                           run_date="2026-12-02")
        self.assertEqual(ctx.exception.error.code, "CONFIG_ERROR")

    def test_build_manifest_records_cost_block_when_within_cap(self):
        m = build_manifest("/tmp", [], {}, None,
                           cost={"oddspapi_calls": 12,
                                 "oddspapi_calls_month_to_date": 40,
                                 "bookie_calls": 183,
                                 "msport_calls": 180},
                           run_date="2026-12-02")
        od = m["cost"]["oddspapi"]
        self.assertEqual(od["projected_month_total"], 52)
        self.assertEqual(od["remaining_after_run"], 198)
        self.assertTrue(od["within_cap"])
        self.assertEqual(od["status"], "ok")
        self.assertEqual(m["cost"]["bookie_calls"], 183)
        self.assertEqual(m["cost"]["msport_calls"], 180)

    def test_missing_cost_figures_do_not_fail_the_cap_check(self):
        # No figures supplied: the cap cannot be checked, so the check
        # returns None (not_available) rather than failing or inventing
        # a zero.
        self.assertIsNone(check_cost_cap({}))
        self.assertIsNone(check_cost_cap(None))


class TestIdempotency(unittest.TestCase):
    def test_keys_stable_across_two_builds_of_same_inputs(self):
        v = [{"eventId": "sr:match:1", "verdict": "SELECTION"}]
        s = {"top_10": {"legs": [{"eventId": "sr:match:1"}]}}
        m1 = build_manifest("/tmp", v, s, None, run_date="2026-12-02")
        m2 = build_manifest("/tmp", v, s, None, run_date="2026-12-02")
        self.assertEqual(m1["idempotency_keys"], m2["idempotency_keys"])

    def test_keys_change_when_inputs_change(self):
        v1 = [{"eventId": "sr:match:1", "verdict": "SELECTION"}]
        v2 = [{"eventId": "sr:match:1", "verdict": "SELECTION",
               "odds": 1.50}]
        m1 = build_manifest("/tmp", v1, {}, None, run_date="2026-12-02")
        m2 = build_manifest("/tmp", v2, {}, None, run_date="2026-12-02")
        self.assertNotEqual(m1["idempotency_keys"]["analyse"],
                            m2["idempotency_keys"]["analyse"])
        # A key for an unaffected stage stays the same.
        self.assertEqual(m1["idempotency_keys"]["acquire"],
                         m2["idempotency_keys"]["acquire"])

    def test_keys_change_with_run_date(self):
        v = [{"eventId": "sr:match:1", "verdict": "SELECTION"}]
        m1 = build_manifest("/tmp", v, {}, None, run_date="2026-12-02")
        m2 = build_manifest("/tmp", v, {}, None, run_date="2026-12-03")
        self.assertNotEqual(m1["idempotency_keys"]["analyse"],
                            m2["idempotency_keys"]["analyse"])

    def test_booking_key_depends_on_legs_not_on_code(self):
        # The same legs re-booked must yield the same key (duplicate
        # detection); the code is the booking's output, not an input.
        legs = [{"eventId": "sr:match:1", "odds": 1.5}]
        s = {"top_10": {"legs": legs}}
        b1 = {"slips": {"top_10": {"code": "AAAAAA", "totalOdds": 1.5}}}
        b2 = {"slips": {"top_10": {"code": "BBBBBB", "totalOdds": 1.5}}}
        m1 = build_manifest("/tmp", [], s, b1, run_date="2026-12-02")
        m2 = build_manifest("/tmp", [], s, b2, run_date="2026-12-02")
        self.assertEqual(m1["idempotency_keys"]["book:top_10"],
                         m2["idempotency_keys"]["book:top_10"])
        # ...but the deliver key, which includes the codes, does change.
        self.assertNotEqual(m1["idempotency_keys"]["deliver"],
                            m2["idempotency_keys"]["deliver"])

    def test_keys_are_64_hex_sha256(self):
        m = build_manifest("/tmp", [], {}, None, run_date="2026-12-02")
        for k, v in m["idempotency_keys"].items():
            self.assertRegex(v, r"^[0-9a-f]{64}$", f"key {k} is not sha256")
        self.assertIn("book:top_10", build_manifest(
            "/tmp", [], {"top_10": {"legs": []}}, None,
            run_date="2026-12-02")["idempotency_keys"])


class TestValidateManifest(unittest.TestCase):
    def _good(self):
        return build_manifest(
            "/tmp",
            [{"eventId": "sr:match:1", "verdict": "SELECTION"},
             {"eventId": "sr:match:2", "verdict": "NO_BET",
              "no_bet_reason_code": "no_markets"}],
            {"top_10": {"legs": [{"eventId": "sr:match:1"}]}},
            {"slips": {"top_10": {"code": "AAAAAA", "totalOdds": 1.5}}},
            run_date="2026-12-02")

    def test_valid_manifest_has_no_problems(self):
        self.assertEqual(validate_manifest(self._good()), [])

    def test_missing_required_field_is_caught(self):
        m = self._good()
        del m["totals"]
        problems = validate_manifest(m)
        self.assertTrue(any("totals" in p for p in problems))

    def test_bad_schema_version_is_caught(self):
        m = self._good()
        m["schema_version"] = 2
        problems = validate_manifest(m)
        self.assertTrue(any("schema_version" in p for p in problems))
        m["schema_version"] = "1"
        self.assertTrue(any("schema_version" in p
                            for p in validate_manifest(m)))

    def test_totals_that_do_not_reconcile_are_caught(self):
        m = self._good()
        m["totals"]["selections"] = 99
        m["per_fixture_status"]["selected"] = 99
        # selected + no_bet (99 + 1) != analysed (2)
        self.assertTrue(validate_manifest(m))

    def test_over_cap_cost_block_is_caught(self):
        m = self._good()
        m["cost"]["oddspapi"] = {
            "calls_this_run": 100, "calls_month_to_date_before_run": 200,
            "projected_month_total": 300, "monthly_cap": 250,
            "remaining_after_run": -50, "within_cap": False,
            "status": "over_cap",
        }
        problems = validate_manifest(m)
        self.assertTrue(any("cap" in p for p in problems))

    def test_missing_idempotency_stage_key_is_caught(self):
        m = self._good()
        del m["idempotency_keys"]["validate"]
        self.assertTrue(any("validate" in p
                            for p in validate_manifest(m)))

    def test_write_refuses_an_invalid_manifest(self):
        m = self._good()
        del m["totals"]
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                write_manifest_atomic(os.path.join(d, "manifest.json"), m)
            self.assertFalse(os.path.exists(
                os.path.join(d, "manifest.json")))


class TestErrorTaxonomy(unittest.TestCase):
    def test_top_level_class_count_is_capped(self):
        self.assertLessEqual(len(ERROR_CODES), 10)
        self.assertGreaterEqual(len(ERROR_CODES), 6)

    def test_every_code_has_a_retryable_and_default_action(self):
        for code, info in ERROR_CODES.items():
            self.assertIn(info["retryable"], ("yes", "no", "ask-human"),
                          code)
            self.assertTrue(info["default_action"], code)
            self.assertTrue(info["description"], code)

    def test_every_agent_error_carries_code_and_retryable(self):
        for code in ERROR_CODES:
            err = make_error(code, "test_subtype", f"test {code}")
            d = err.to_dict()
            self.assertEqual(d["code"], code)
            self.assertIn(d["retryable"], ("yes", "no", "ask-human"))
            self.assertEqual(d["subtype"], "test_subtype")
            self.assertTrue(d["message"])
            self.assertIn("context", d)
            self.assertIn("timestamp", d)
            # Round-trip through the manifest's dict form.
            self.assertEqual(AgentError.from_dict(d).to_dict(), d)

    def test_retryable_defaults_come_from_the_code(self):
        self.assertEqual(make_error(
            "SOURCE_UNAVAILABLE", "x", "y").retryable, "yes")
        self.assertEqual(make_error(
            "VALIDATION_FAILED", "x", "y").retryable, "no")
        self.assertEqual(make_error(
            "BOOKING_AMBIGUOUS", "x", "y").retryable, "ask-human")
        # An explicit override is honoured.
        self.assertEqual(make_error(
            "SOURCE_UNAVAILABLE", "x", "y",
            retryable="ask-human").retryable, "ask-human")

    def test_unknown_code_is_rejected(self):
        with self.assertRaises(ValueError):
            make_error("NOT_A_CODE", "x", "y")

    def test_prose_only_errors_cannot_enter_a_manifest(self):
        # A bare string is not an AgentError and must be rejected by
        # build_manifest, not silently recorded.
        with self.assertRaises(ValueError):
            build_manifest("/tmp", [], {}, None,
                           errors=["something went wrong"],
                           run_date="2026-12-02")

    def test_errors_land_in_the_manifest(self):
        err = make_error("DATA_STALE", "football_data_ligue2",
                         "French Ligue 2 table is 8 days old",
                         context={"league": "Ligue 2", "age_days": 8})
        m = build_manifest("/tmp", [], {}, None, errors=[err],
                           run_date="2026-12-02")
        self.assertEqual(len(m["errors"]), 1)
        self.assertEqual(m["errors"][0]["code"], "DATA_STALE")
        self.assertEqual(validate_manifest(m), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
