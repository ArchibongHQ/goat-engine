"""Lane 123 second review regressions (25 Dec 2026).

The independent review of lane 112 found six ways a governing
record could look current while judging another board, another
suite run, stale booking evidence, or a malformed board. These
tests pin the fixes at cause. A slips only rebuild must not bind
release or Arbiter records. A suite log must be fresh when it is
recorded, and the same log bytes must never be recorded twice.
The pre-booking checklist must leave exactly six named items
pending and must judge the full checklist template. Regeneration
must run and record a fresh suite on the new generation before
booking. The board fingerprint must refuse unknown verdicts, a
no bet without a reason, and slips with no legs at all.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manifest_fixture import write_fresh_manifest  # noqa: E402

import board_generation  # noqa: E402
import release_gate_composition as comp  # noqa: E402
import suite_gate  # noqa: E402

NOW = datetime(2026, 12, 25, 1, 0, tzinfo=timezone.utc)
GEN = "board-2026-12-25-lane123"
HEAD = "d" * 40
LEG = {"eventId": "sr:match:1", "home": "Home FC",
       "away": "Away FC", "kickoff_wat": "2026-12-25T18:00",
       "market": "Over/Under", "specifier": "total=2.5",
       "outcome": "Over 2.5", "market_id": "18",
       "bookAs": {"market_name": "Over/Under",
                  "specifier": "total=2.5",
                  "selection_desc": "Over 2.5"},
       "odds": 1.9}


def _write(run, name, doc):
    with open(os.path.join(run, name), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _read(run, name):
    with open(os.path.join(run, name), encoding="utf-8") as fh:
        return json.load(fh)


def _board_docs(generation=GEN):
    verdicts = {"date": "2026-12-25",
                "generation_id": generation,
                "verdicts": [dict(LEG, verdict="SELECTION")]}
    slips = {"date": "2026-12-25",
             "generation_id": generation,
             "slips": [{"category": "three_odds",
                        "name": "3.15 odds",
                        "legs": [dict(LEG)]}]}
    return verdicts, slips


def _write_board(run, generation=GEN):
    verdicts, slips = _board_docs(generation)
    _write(run, "verdicts.json", verdicts)
    _write(run, "slips.json", slips)
    return verdicts, slips


def _template_items():
    with open(os.path.join(FILES, "run_checklist.json"),
              encoding="utf-8") as fh:
        template = json.load(fh)
    items = []
    for item in template["items"]:
        items.append({
            "id": item["id"],
            "blocking": item["blocking"],
            "status": ("PENDING"
                       if item["id"] in comp.PREBOOKING_PENDING
                       else "PASS"),
            "evidence": "lane 123 fixture evidence",
        })
    return items


def _summary(items):
    counts = {"PASS": 0, "FAIL": 0, "WARN": 0,
              "N/A": 0, "PENDING": 0}
    for item in items:
        counts[item["status"]] += 1
    return counts


def _governing_records(run):
    verdicts, slips = _write_board(run)
    fingerprint = board_generation.board_content_fingerprint(
        verdicts, slips)

    def sha(name):
        with open(os.path.join(run, name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    _write(run, "release_gate.json", {
        "passed": True, "withheld": False,
        "generation_id": GEN,
        "board_content_fingerprint": fingerprint,
        "checks": {"board_content": {"passed": True,
                                      "failures": []}}})
    items = _template_items()
    _write(run, "checklist_prebooking.json", {
        "generation_id": GEN,
        "board_content_fingerprint": fingerprint,
        "validator_exit": 0, "verifier_exit": 0,
        "verifier_result": "PASS",
        "checklist_pass": "pre-booking",
        "final_gate": {"final": True, "pass": "pre-booking",
                       "blocked": False,
                       "nonblocking_fails": [],
                       "ship_with_fail_reason": None},
        "summary": _summary(items),
        "board_fingerprint": {
            "verdicts": {"file": "verdicts.json",
                         "sha256": sha("verdicts.json")},
            "slips": {"file": "slips.json",
                      "sha256": sha("slips.json")}},
        "items": items})
    _write(run, "arbiter_record.json", {
        "generation_id": GEN, "withheld": False,
        "booking_allowed": True,
        "board_content_fingerprint": fingerprint,
        "summary": {"judge_present_class_census": {
            "schema": "arbiter-judge-present-class-census-v2",
            "present_classes": ["disagreement"],
            "distinct_decided_fixtures": 3, "model_decided": 3,
            "minimum_three_met": True, "degraded": 0,
            "uncovered_names": [], "gap_class": "audit_absence_only",
            "ruling_coverable": True,
            "non_audit_present_class_proof_met": True}},
        "board_verification": {
            "ok": True, "withheld": False,
            "booking_allowed": True, "failures": []}})
    completed = NOW - timedelta(minutes=12)
    # Lane 269: manifest.json is a governing record, fresh
    # beside the slips it describes.
    write_fresh_manifest(run)
    _write(run, "suite_result.json", {
        "generation_id": GEN, "status": "PASS", "exit_code": 0,
        "board_content_fingerprint": fingerprint,
        "repo_head": HEAD, "run_date": "2026-12-25",
        "result_line": "OK (skipped=33)",
        "ran_line": "Ran 8909 tests in 4240.273s",
        "log": "main_suite.log",
        "log_completed_at_utc": completed.isoformat(),
        "recorded_at_utc": completed.isoformat()})
    return fingerprint


class Lane123Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-25")
        os.makedirs(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def assess(self):
        return comp.assess_release_composition(
            self.run, expected_head=HEAD, now=NOW)


class SlipsOnlyBinding(Lane123Case):
    def setUp(self):
        super().setUp()
        verdicts, slips = _write_board(self.run)
        self.old = board_generation.board_content_fingerprint(
            verdicts, slips)
        for name in ("release_gate.json", "arbiter_record.json"):
            _write(self.run, name, {
                "generation_id": GEN,
                "board_content_fingerprint": self.old})
        changed = dict(LEG, outcome="Over 3.5")
        changed["bookAs"] = dict(
            LEG["bookAs"], selection_desc="Over 3.5")
        slips["slips"][0]["legs"] = [changed]
        _write(self.run, "slips.json", slips)
        self.current = \
            board_generation.board_content_fingerprint_files(
                self.run)
        self.assertNotEqual(self.old["sha256"],
                            self.current["sha256"])

    def test_slips_only_rebuild_binds_neither_record(self):
        import build_report
        result = build_report._bind_governing_records_after_build(
            self.run, True, {"passed": True, "withheld": False})
        self.assertEqual(
            result, {"release_gate.json": False,
                     "arbiter_record.json": False})
        for name in ("release_gate.json", "arbiter_record.json"):
            record = _read(self.run, name)
            self.assertEqual(
                record["board_content_fingerprint"]["sha256"],
                self.old["sha256"])

    def test_full_pass_binds_both_records(self):
        import build_report
        result = build_report._bind_governing_records_after_build(
            self.run, False, {"passed": True, "withheld": False})
        self.assertEqual(
            result, {"release_gate.json": True,
                     "arbiter_record.json": True})
        for name in ("release_gate.json", "arbiter_record.json"):
            record = _read(self.run, name)
            self.assertEqual(
                record["board_content_fingerprint"]["sha256"],
                self.current["sha256"])

    def test_full_failed_release_binds_arbiter_only(self):
        import build_report
        result = build_report._bind_governing_records_after_build(
            self.run, False, {"passed": False, "withheld": True})
        self.assertEqual(
            result, {"release_gate.json": False,
                     "arbiter_record.json": True})
        release = _read(self.run, "release_gate.json")
        arbiter = _read(self.run, "arbiter_record.json")
        self.assertEqual(
            release["board_content_fingerprint"]["sha256"],
            self.old["sha256"])
        self.assertEqual(
            arbiter["board_content_fingerprint"]["sha256"],
            self.current["sha256"])


class SuiteRecorderFreshness(Lane123Case):
    def _log(self, when, text="Ran 10 tests in 1.000s\n\nOK\n",
             name="main_suite.log"):
        path = os.path.join(self.run, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        stamp = when.timestamp()
        os.utime(path, (stamp, stamp))
        return path

    def test_old_log_records_fail_at_completion_time(self):
        completed = NOW - timedelta(hours=13)
        record = suite_gate.record_suite_result(
            self.run, self._log(completed), 0, FILES, now=NOW)
        self.assertEqual(record["status"], "FAIL", record)
        self.assertEqual(record["log_completed_at_utc"],
                         completed.isoformat())
        self.assertEqual(record["recorded_at_utc"],
                         completed.isoformat())
        self.assertIn("twelve hours",
                      record["suite_log_freshness_error"])
        allowed, reasons = suite_gate.evaluate_suite_gate(
            self.run, now=NOW)
        self.assertFalse(allowed, reasons)

    def test_future_log_records_fail_at_completion_time(self):
        completed = NOW + timedelta(hours=1)
        record = suite_gate.record_suite_result(
            self.run, self._log(completed), 0, FILES, now=NOW)
        self.assertEqual(record["status"], "FAIL", record)
        self.assertEqual(record["recorded_at_utc"],
                         completed.isoformat())
        self.assertIn("future",
                      record["suite_log_freshness_error"])

    def test_same_log_bytes_never_record_twice(self):
        path = self._log(NOW - timedelta(minutes=5))
        first = suite_gate.record_suite_result(
            self.run, path, 0, FILES, now=NOW)
        self.assertEqual(first["status"], "PASS", first)
        record_path = os.path.join(self.run, "suite_result.json")
        with open(record_path, "rb") as fh:
            before = fh.read()
        with self.assertRaises(suite_gate.SuiteRecordRefused):
            suite_gate.record_suite_result(
                self.run, path, 0, FILES,
                now=NOW + timedelta(hours=1))
        exit_code = suite_gate.main([
            "--run-dir", self.run,
            "--record-suite-log", "main_suite.log",
            "--suite-exit-code", "0",
            "--suite-dir", FILES])
        self.assertEqual(exit_code, 2)
        with open(record_path, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_rebind_refuses_bad_result_age_tree_and_red_log(self):
        cases = []

        def bad_result(run):
            doc = _read(run, "suite_result.json")
            doc["result_line"] = "FAILED (failures=1)"
            _write(run, "suite_result.json", doc)
        cases.append(("result", bad_result, NOW, "result line"))

        def old_record(run):
            doc = _read(run, "suite_result.json")
            old = (NOW - timedelta(hours=13)).isoformat()
            doc["recorded_at_utc"] = old
            doc["log_completed_at_utc"] = old
            _write(run, "suite_result.json", doc)
        cases.append(("age", old_record, NOW, "twelve hours"))

        def stale_tree(run):
            doc = _read(run, "suite_result.json")
            doc["suite_dir"] = (
                "/tmp/goals/daily-oracle-report-pipeline/files")
            _write(run, "suite_result.json", doc)
        cases.append(("tree", stale_tree, NOW, "stale live tree"))

        def newer_red(run):
            path = os.path.join(run, "main_regression_suite.log")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("Ran 10 tests in 1.000s\n\n"
                         "FAILED (failures=1)\n")
            stamp = (NOW + timedelta(minutes=10)).timestamp()
            os.utime(path, (stamp, stamp))
        cases.append(("red", newer_red,
                      NOW + timedelta(minutes=15),
                      "red suite log"))

        for name, mutate, when, words in cases:
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as folder:
                    run = os.path.join(folder, "2026-12-25")
                    os.makedirs(run)
                    generation = board_generation.begin_generation(
                        run, run_date="2026-12-25",
                        reason="lane 123 rebind fixture")
                    _write_board(run, generation)
                    path = os.path.join(run, "main_suite.log")
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write("Ran 10 tests in 1.000s\n\nOK\n")
                    stamp = NOW.timestamp()
                    os.utime(path, (stamp, stamp))
                    record = suite_gate.record_suite_result(
                        run, path, 0, FILES, now=NOW)
                    self.assertEqual(record["status"], "PASS",
                                     record)
                    mutate(run)
                    record_path = os.path.join(
                        run, "suite_result.json")
                    with open(record_path, "rb") as fh:
                        before = fh.read()
                    _record, reasons = \
                        suite_gate.rebind_suite_record(
                            run, now=when)
                    self.assertTrue(reasons)
                    self.assertIn(words, " ".join(reasons))
                    with open(record_path, "rb") as fh:
                        self.assertEqual(fh.read(), before)


class ChecklistComposition(Lane123Case):
    def setUp(self):
        super().setUp()
        _governing_records(self.run)

    def _mutate_checklist(self, mutate):
        doc = _read(self.run, "checklist_prebooking.json")
        mutate(doc)
        doc["summary"] = _summary(doc["items"])
        _write(self.run, "checklist_prebooking.json", doc)

    def test_full_template_with_six_pending_allows(self):
        result = self.assess()
        self.assertTrue(result["booking_allowed"],
                        result["failures"])

    def test_six_items_must_be_exactly_pending(self):
        def passed(doc):
            for item in doc["items"]:
                if item["id"] in comp.PREBOOKING_PENDING:
                    item["status"] = "PASS"
        self._mutate_checklist(passed)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("exactly pending",
                      " ".join(result["failures"]))

    def test_seventh_pending_item_refused_whatever_flag(self):
        # Exactly six items may wait. A seventh pending item
        # refuses composition even when the template marks it
        # non-blocking, and the checklist final gate blocks
        # the same record before it is written.
        def seventh(doc):
            for item in doc["items"]:
                if item["id"] == "acq-enrich":
                    self.assertFalse(item["blocking"])
                    item["status"] = "PENDING"
        self._mutate_checklist(seventh)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("acq-enrich",
                      " ".join(result["failures"]))
        self.assertIn("exactly those six",
                      " ".join(result["failures"]))

        import run_checklist
        items = _template_items()
        for item in items:
            if item["id"] == "acq-enrich":
                item["status"] = "PENDING"
        blocked, _fails = run_checklist.final_gate(
            items, True, prebooking=True)
        self.assertTrue(blocked)
        clean = _template_items()
        blocked, _fails = run_checklist.final_gate(
            clean, True, prebooking=True)
        self.assertFalse(blocked)

    def test_missing_duplicate_and_unknown_items_refused(self):
        mutations = (
            ("missing", lambda doc: doc.__setitem__(
                "items", [item for item in doc["items"]
                          if item["id"] != "rep-build"])),
            ("duplicate", lambda doc: doc["items"].append(
                dict(doc["items"][0]))),
            ("unknown", lambda doc: doc["items"].append({
                "id": "made-up-item", "blocking": False,
                "status": "PASS", "evidence": "invented"})),
        )
        for name, mutate in mutations:
            with self.subTest(case=name):
                _governing_records(self.run)
                self._mutate_checklist(mutate)
                result = self.assess()
                self.assertFalse(result["booking_allowed"])
                self.assertIn("template",
                              " ".join(result["failures"]).lower())

    def test_template_blocking_flag_is_authoritative(self):
        def demoted(doc):
            for item in doc["items"]:
                if item["id"] == "rep-build":
                    item["blocking"] = False
                    item["status"] = "FAIL"
            doc["final_gate"]["nonblocking_fails"] = ["rep-build"]
            doc["final_gate"]["ship_with_fail_reason"] = (
                "fixture reason")
        self._mutate_checklist(demoted)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("template blocking",
                      " ".join(result["failures"]))

        _governing_records(self.run)

        def promoted(doc):
            for item in doc["items"]:
                if item["id"] == "acq-enrich":
                    item["blocking"] = True
        self._mutate_checklist(promoted)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("template blocking",
                      " ".join(result["failures"]))

    def test_suite_completion_time_must_be_present_and_fresh(self):
        for name, value in (
                ("missing", None),
                ("old", (NOW - timedelta(hours=13)).isoformat()),
                ("future", (NOW + timedelta(hours=1)).isoformat())):
            with self.subTest(case=name):
                _governing_records(self.run)
                doc = _read(self.run, "suite_result.json")
                if value is None:
                    doc.pop("log_completed_at_utc", None)
                else:
                    doc["log_completed_at_utc"] = value
                _write(self.run, "suite_result.json", doc)
                result = self.assess()
                self.assertFalse(result["booking_allowed"])
                self.assertIn("suite log completion",
                              " ".join(result["failures"]))


class ChecklistProducer(unittest.TestCase):
    def test_force_prebooking_pending_overrides_stale_evidence(self):
        import run_checklist
        items = {item["id"]: dict(item, status="PASS")
                 for item in _template_items()}
        items["book-verify"]["status"] = "FAIL"
        run_checklist.force_prebooking_pending(items)
        for item_id in comp.PREBOOKING_PENDING:
            self.assertEqual(items[item_id]["status"], "PENDING")
            self.assertTrue(items[item_id]["blocking"])
            self.assertIn("pre-booking",
                          items[item_id]["evidence"])
        self.assertEqual(items["slip-merge"]["status"], "PASS")

    def test_prebooking_slip_merge_judges_board_not_booking(self):
        import run_checklist
        verdicts, slips = _board_docs()
        status, evidence = \
            run_checklist.prebooking_slip_merge_status(
                verdicts["verdicts"], slips)
        self.assertEqual(status, "PASS", evidence)

        slips["slips"][0]["legs"] = [
            dict(LEG, eventId="sr:match:missing")]
        status, evidence = \
            run_checklist.prebooking_slip_merge_status(
                verdicts["verdicts"], slips)
        self.assertEqual(status, "FAIL", evidence)

        status, _evidence = \
            run_checklist.prebooking_slip_merge_status(
                verdicts["verdicts"], {"slips": []})
        self.assertEqual(status, "FAIL")

        status, _evidence = \
            run_checklist.prebooking_slip_merge_status(
                verdicts["verdicts"], slips,
                slips_error="broken json")
        self.assertEqual(status, "FAIL")

    def test_prebooking_wiring_ignores_side_records(self):
        with open(os.path.join(FILES, "run_checklist.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        self.assertIn("force_prebooking_pending(items)", source)
        self.assertIn("prebooking_slip_merge_status(", source)
        self.assertIn("if prebooking:", source)
        self.assertIn("booking, bk_err = None, None", source)
        self.assertIn("codes, cd_err = {}, None", source)
        self.assertIn('opt["delivered"] = None', source)


class FingerprintStrictness(unittest.TestCase):
    def _docs(self, verdict, slips=None):
        verdicts = {"verdicts": [verdict]}
        if slips is None:
            slips = {"slips": [{"category": "three_odds",
                                "legs": [dict(LEG)]}]}
        return verdicts, slips

    def test_unknown_verdict_refused_with_or_without_leg(self):
        for verdict in (dict(LEG, verdict="MAYBE"),
                        {"eventId": "sr:match:2",
                         "verdict": "MAYBE"}):
            verdicts, slips = self._docs(verdict)
            self.assertIsNone(
                board_generation.board_content_fingerprint(
                    verdicts, slips))

    def test_no_bet_needs_reason_and_hashes_every_reason_field(self):
        base = {"eventId": "sr:match:2", "verdict": "NO_BET"}
        verdicts, slips = self._docs(base)
        self.assertIsNone(
            board_generation.board_content_fingerprint(
                verdicts, slips))

        coded = dict(base, no_bet_reason_code="thin_data")
        verdicts, slips = self._docs(coded)
        first = board_generation.board_content_fingerprint(
            verdicts, slips)
        self.assertIsNotNone(first)

        changed_code = dict(coded,
                            no_bet_reason_code="no_story")
        verdicts, slips = self._docs(changed_code)
        second = board_generation.board_content_fingerprint(
            verdicts, slips)
        self.assertNotEqual(first["sha256"], second["sha256"])

        with_reason = dict(coded,
                           no_bet_reason="The data is thin.")
        verdicts, slips = self._docs(with_reason)
        third = board_generation.board_content_fingerprint(
            verdicts, slips)
        self.assertNotEqual(first["sha256"], third["sha256"])

    def test_all_zero_leg_slips_refused_but_singles_count(self):
        verdicts, slips = self._docs(
            dict(LEG, verdict="SELECTION"),
            {"slips": [{"category": "three_odds", "legs": []},
                       {"category": "lottery_ticket",
                        "legs": []}]})
        self.assertIsNone(
            board_generation.board_content_fingerprint(
                verdicts, slips))

        verdicts, slips = self._docs(
            dict(LEG, verdict="SELECTION"),
            {"slips": [{"category": "singles_basket",
                        "legs": [],
                        "singles": [{"category": "single",
                                     "legs": [dict(LEG)]}]}]})
        fingerprint = board_generation.board_content_fingerprint(
            verdicts, slips)
        self.assertIsNotNone(fingerprint)
        self.assertEqual(fingerprint["legs"], 1)

    def test_singles_subslips_without_category_keep_legs_and_order(self):
        # Shipped Singles Basket sub-slips carry only legs, metrics
        # and metrics_line, so they inherit the parent category and
        # still count every leg in written order.
        leg2 = dict(LEG, eventId="sr:match:2")
        verdict, slips = self._docs(
            dict(LEG, verdict="SELECTION"),
            {"slips": [{"category": "singles_basket", "legs": [],
                        "singles": [
                            {"legs": [dict(LEG)], "metrics": {},
                             "metrics_line": "first"},
                            {"legs": [dict(leg2)], "metrics": {},
                             "metrics_line": "second"}]}]})
        base = board_generation.board_content_fingerprint(
            verdict, slips)
        self.assertIsNotNone(base)
        self.assertEqual(base["legs"], 2)
        swapped = {"slips": [dict(
            slips["slips"][0],
            singles=list(reversed(slips["slips"][0]["singles"])))]}
        reordered = board_generation.board_content_fingerprint(
            verdict, swapped)
        self.assertIsNotNone(reordered)
        self.assertNotEqual(base["sha256"], reordered["sha256"])


class RegenerationFreshSuite(Lane123Case):
    def setUp(self):
        super().setUp()
        self.generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25",
            reason="lane 123 regeneration fixture")
        _write_board(self.run, self.generation)

    def test_fresh_suite_runs_and_records_on_new_generation(self):
        import regenerate_board
        calls = []

        def runner(command, cwd, env, log_path):
            calls.append((command, cwd, env, log_path))
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write("Ran 10 tests in 1.000s\n\nOK\n")
            return 0

        record = regenerate_board.record_fresh_suite(
            self.run, suite_dir=FILES, runner=runner)
        self.assertEqual(record["status"], "PASS", record)
        self.assertEqual(record["generation_id"], self.generation)
        self.assertEqual(record["log"], "regen_suite.log")
        self.assertIn("board_content_fingerprint", record)
        self.assertEqual(len(calls), 1)
        command, cwd, env, _log_path = calls[0]
        self.assertTrue(command[-1].endswith(
            os.path.join("tests", "run_tests.py")))
        self.assertEqual(cwd, FILES)
        for flag in ("GOAT_PHASE1_NEW_FAMILIES",
                     "GOAT_PHASE2_STORY_FIRST",
                     "GOAT_PHASE3_EDGE_GATE",
                     "GOAT_PHASE4_PRICE_BLIND_RANKING",
                     "GOAT_PHASE5_VERIFIER_FOLDIN",
                     "GOAT_D42_NON_SENIOR_EXCLUSION",
                     "GOAT_PHASE7_OBJECTIVE"):
            self.assertNotIn(flag, env)

    def test_fresh_suite_red_refuses_regeneration_booking(self):
        import regenerate_board

        def runner(_command, _cwd, _env, log_path):
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write("Ran 10 tests in 1.000s\n\n"
                         "FAILED (failures=1)\n")
            return 1

        with self.assertRaises(regenerate_board.RegenError):
            regenerate_board.record_fresh_suite(
                self.run, suite_dir=FILES, runner=runner)
        record = _read(self.run, "suite_result.json")
        self.assertEqual(record["status"], "FAIL")

    def test_staged_layout_finds_home_repository(self):
        # Regeneration is staged into a run folder, where its
        # own directory cannot prove a repository checkout.
        # The known repository files directory under the user
        # home folder is the final candidate, under the same
        # proof checks.
        import regenerate_board
        home_files = os.path.expanduser(
            "~/workspace/goat-engine/files")
        if not os.path.isfile(os.path.join(
                home_files, "tests", "run_tests.py")):
            self.skipTest("home repository checkout absent")
        staged = os.path.join(self.run, "regenerate_board.py")
        old_file = regenerate_board.__file__
        old_env = os.environ.pop("GOAT_SUITE_DIR", None)
        try:
            regenerate_board.__file__ = staged
            resolved = regenerate_board.resolve_suite_dir()
        finally:
            regenerate_board.__file__ = old_file
            if old_env is not None:
                os.environ["GOAT_SUITE_DIR"] = old_env
        self.assertEqual(resolved, home_files)

    def test_suite_record_step_never_rebinds_old_generation(self):
        with open(os.path.join(FILES, "regenerate_board.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        start = source.index('if name == "suite-record":')
        end = source.index('if name == "checklist":', start)
        step = source[start:end]
        self.assertIn("record_fresh_suite", step)
        self.assertNotIn("rebind_suite_record", step)
        self.assertIn("dry-run", step)


class MainCronOrder(unittest.TestCase):
    def test_booking_report_final_delivery_closeout_order(self):
        path = os.path.join(
            ROOT, "crons", "daily",
            "daily-oracle-pipeline__daily@01:00:00.md")
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
        sentence = (
            "Booking first, then the report build rerun with "
            "the booked codes, then the post-booking final "
            "checklist, then delivery, then the closeout "
            "checklist after delivery.")
        self.assertIn(sentence, body)
        self.assertNotIn(
            "post-booking final checklist in item 6 still runs "
            "after delivery", body)


if __name__ == "__main__":
    unittest.main()
