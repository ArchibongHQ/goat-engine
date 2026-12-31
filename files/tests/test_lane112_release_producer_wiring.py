"""Lane 112 release composition producer wiring (25 Dec 2026).

Lane 107 composed the governing records and lane 64 stamped one
generation, but no producer stamped a board content fingerprint,
the suite recorder could record before any generation existed,
the checklist had no named pre-booking pass, regeneration booked
before its checklist step, and the early booker read its suite
record alone. These tests pin the producer wiring in pipeline
order: generation minted first, final board bytes, Arbiter and
release and pre-booking checklist records carrying that
generation and the same content fingerprint, suite result
recorded after the board is final, and only then the booker gate
reached. Booking is reached in test only; nothing mints.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manifest_fixture import write_fresh_manifest  # noqa: E402

import board_generation  # noqa: E402
import release_gate_composition as comp  # noqa: E402
import suite_gate  # noqa: E402

NOW = datetime(2026, 12, 25, 1, 0, tzinfo=timezone.utc)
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


def _board(run, generation, early=False):
    verdicts = {"date": "2026-12-25", "generation_id": generation,
                "verdicts": [dict(LEG, verdict="SELECTION")]}
    slips = {"date": "2026-12-25", "generation_id": generation,
             "slips": [{"category": "three_odds",
                        "name": "3.15 odds",
                        "legs": [dict(LEG)]}]}
    prefix = "early_" if early else ""
    _write(run, prefix + "verdicts.json", verdicts)
    _write(run, prefix + "slips.json", slips)
    return verdicts, slips


def _checklist(run, generation, fingerprint, early=False):
    prefix = "early_" if early else ""

    def sha(name):
        with open(os.path.join(run, name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    with open(os.path.join(FILES, "run_checklist.json"),
              encoding="utf-8") as fh:
        template = json.load(fh)
    items = [{
        "id": item["id"], "blocking": item["blocking"],
        "status": ("PENDING"
                   if item["id"] in comp.PREBOOKING_PENDING
                   else "PASS"),
        "evidence": "fixture evidence",
    } for item in template["items"]]
    summary = {"PASS": 0, "FAIL": 0, "WARN": 0,
               "N/A": 0, "PENDING": 0}
    for item in items:
        summary[item["status"]] += 1
    _write(run, ("early_checklist_prebooking.json" if early
                 else "checklist_prebooking.json"), {
        "generation_id": generation,
        "checklist_pass": "pre-booking",
        "validator_exit": 0, "verifier_exit": 0,
        "verifier_result": "PASS",
        "final_gate": {"final": True, "pass": "pre-booking",
                       "blocked": False, "nonblocking_fails": [],
                       "ship_with_fail_reason": None},
        "summary": summary,
        "board_fingerprint": {
            "verdicts": {"file": prefix + "verdicts.json",
                         "sha256": sha(prefix + "verdicts.json")},
            "slips": {"file": prefix + "slips.json",
                      "sha256": sha(prefix + "slips.json")}},
        "board_content_fingerprint": fingerprint,
        "items": items})


class Fingerprint(unittest.TestCase):
    def test_semantic_fingerprint_ignores_volatile_stamps(self):
        verdicts, slips = _board_docs()
        first = board_generation.board_content_fingerprint(
            verdicts, slips)
        verdicts["generated_at"] = "later"
        slips["generated_at"] = "later"
        slips["slips"][0]["legs"][0]["odds"] = 2.1
        second = board_generation.board_content_fingerprint(
            verdicts, slips)
        self.assertEqual(first["sha256"], second["sha256"])
        slips["slips"][0]["legs"][0]["outcome"] = "Under 2.5"
        third = board_generation.board_content_fingerprint(
            verdicts, slips)
        self.assertNotEqual(first["sha256"], third["sha256"])


def _board_docs():
    verdicts = {"generation_id": "gen-1", "verdicts": [
        dict(LEG, verdict="SELECTION")]}
    slips = {"generation_id": "gen-1", "slips": [
        {"category": "three_odds", "name": "3.15 odds",
         "legs": [dict(LEG)]}]}
    return verdicts, slips


class ProducerOrderFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-25")
        os.makedirs(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def _suite_log(self, name="main_suite.log"):
        path = os.path.join(self.run, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("Ran 10 tests in 1.000s\n\nOK\n")
        stamp = NOW.timestamp()
        os.utime(path, (stamp, stamp))
        return path

    def test_pipeline_order_reaches_booker_gate_in_test_only(self):
        # Generation minted before every governing record and
        # before the suite result is recorded.
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25",
            reason="lane112 fixture")
        verdicts, slips = _board(self.run, generation)
        fingerprint = board_generation.board_content_fingerprint(
            verdicts, slips)
        _write(self.run, "arbiter_record.json", {
            "generation_id": generation, "withheld": False,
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
        _write(self.run, "release_gate.json", {
            "passed": True, "withheld": False,
            "generation_id": generation,
            "board_content_fingerprint": fingerprint,
            "checks": {"board_content": {"passed": True,
                                          "failures": []}}})
        _checklist(self.run, generation, fingerprint)
        # Lane 269: manifest.json is a governing record, fresh
        # beside the slips it describes.
        write_fresh_manifest(self.run)
        # Suite result recorded last, after the board is final,
        # through the real recorder.
        record = suite_gate.record_suite_result(
            self.run, self._suite_log(), 0, FILES, now=NOW)
        self.assertEqual(record["status"], "PASS", record)
        self.assertEqual(record["generation_id"], generation)
        self.assertEqual(
            record["board_content_fingerprint"]["sha256"],
            fingerprint["sha256"])
        result = comp.assess_release_composition(
            self.run, expected_head=record["repo_head"], now=NOW)
        self.assertTrue(result["booking_allowed"],
                        result["failures"])
        import book_slips_api
        self.assertIsNone(book_slips_api.refuse_if_withheld(
            self.run, expected_head=record["repo_head"], now=NOW))

    def test_copied_record_with_old_fingerprint_refused(self):
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25")
        verdicts, slips = _board(self.run, generation)
        fingerprint = board_generation.board_content_fingerprint(
            verdicts, slips)
        _write(self.run, "arbiter_record.json", {
            "generation_id": generation, "withheld": False,
            "booking_allowed": True,
            "board_content_fingerprint": fingerprint,
            "board_verification": {
                "ok": True, "withheld": False,
                "booking_allowed": True, "failures": []}})
        _write(self.run, "release_gate.json", {
            "passed": True, "withheld": False,
            "generation_id": generation,
            "board_content_fingerprint": dict(
                fingerprint, sha256="0" * 64),
            "checks": {"board_content": {"passed": True,
                                          "failures": []}}})
        _checklist(self.run, generation, fingerprint)
        record = suite_gate.record_suite_result(
            self.run, self._suite_log(), 0, FILES, now=NOW)
        result = comp.assess_release_composition(
            self.run, expected_head=record["repo_head"], now=NOW)
        self.assertFalse(result["booking_allowed"])
        self.assertIn("release_gate.json", result["superseded"])
        self.assertIn("fingerprint",
                      "\n".join(result["failures"]))

    def test_missing_content_fingerprint_refused(self):
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25")
        verdicts, slips = _board(self.run, generation)
        fingerprint = board_generation.board_content_fingerprint(
            verdicts, slips)
        _write(self.run, "arbiter_record.json", {
            "generation_id": generation, "withheld": False,
            "booking_allowed": True,
            "board_verification": {
                "ok": True, "withheld": False,
                "booking_allowed": True, "failures": []}})
        _write(self.run, "release_gate.json", {
            "passed": True, "withheld": False,
            "generation_id": generation,
            "board_content_fingerprint": fingerprint,
            "checks": {"board_content": {"passed": True,
                                          "failures": []}}})
        _checklist(self.run, generation, fingerprint)
        record = suite_gate.record_suite_result(
            self.run, self._suite_log(), 0, FILES, now=NOW)
        result = comp.assess_release_composition(
            self.run, expected_head=record["repo_head"], now=NOW)
        self.assertFalse(result["booking_allowed"])
        self.assertIn("arbiter_record.json",
                      result["superseded"])

    def test_suite_recorder_mints_generation_before_record(self):
        # Suite recorded before enrichment begins a generation:
        # the recorder mints the provisional generation first so
        # later producers adopt the same identity, and the record
        # carries it. No board documents exist yet, so no content
        # fingerprint can be stamped and composition still
        # refuses until the board and its records exist.
        record = suite_gate.record_suite_result(
            self.run, self._suite_log(), 0, FILES, now=NOW)
        self.assertTrue(record.get("generation_id"), record)
        self.assertEqual(
            board_generation.current_generation(self.run),
            record["generation_id"])
        adopted = board_generation.begin_generation(
            self.run, run_date="2026-12-25")
        self.assertEqual(adopted, record["generation_id"])
        result = comp.assess_release_composition(
            self.run, expected_head=record["repo_head"], now=NOW)
        self.assertFalse(result["booking_allowed"])

    def test_suite_recorder_never_lauders_unstamped_board(self):
        verdicts, slips = _board(self.run, None)
        for doc in (verdicts, slips):
            doc.pop("generation_id", None)
        _write(self.run, "verdicts.json", verdicts)
        _write(self.run, "slips.json", slips)
        record = suite_gate.record_suite_result(
            self.run, self._suite_log(), 0, FILES, now=NOW)
        self.assertEqual(record["status"], "FAIL", record)
        self.assertIn("generation", json.dumps(record).lower())


class EarlyRecordSet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-25")
        os.makedirs(self.run)
        self.generation = board_generation.begin_generation(
            self.run, early=True, run_date="2026-12-25")
        verdicts, slips = _board(
            self.run, self.generation, early=True)
        self.fingerprint = \
            board_generation.board_content_fingerprint(
                verdicts, slips)
        _write(self.run, "early_arbiter_record.json", {
            "generation_id": self.generation, "withheld": False,
            "booking_allowed": True,
            "board_content_fingerprint": self.fingerprint,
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
        _checklist(self.run, self.generation, self.fingerprint,
                   early=True)
        log = os.path.join(self.run, "early_suite.log")
        with open(log, "w", encoding="utf-8") as fh:
            fh.write("Ran 10 tests in 1.000s\n\nOK\n")
        stamp = NOW.timestamp()
        os.utime(log, (stamp, stamp))
        self.record = suite_gate.record_suite_result(
            self.run, log, 0, FILES, now=NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def test_early_composition_allows_only_early_set(self):
        self.assertEqual(self.record["generation_id"],
                         self.generation)
        result = comp.assess_release_composition(
            self.run, expected_head=self.record["repo_head"],
            now=NOW, early=True)
        self.assertTrue(result["booking_allowed"],
                        result["failures"])
        self.assertEqual(result["mode"], "authoritative-early")
        # The main composition must not accept the early set.
        main = comp.assess_release_composition(
            self.run, expected_head=self.record["repo_head"],
            now=NOW)
        self.assertFalse(main["booking_allowed"])

    def test_early_missing_checklist_refused(self):
        os.remove(os.path.join(
            self.run, "early_checklist_prebooking.json"))
        result = comp.assess_release_composition(
            self.run, expected_head=self.record["repo_head"],
            now=NOW, early=True)
        self.assertFalse(result["booking_allowed"])
        self.assertIn("early_checklist_prebooking.json",
                      result["superseded"])

    def test_early_booker_wired_to_early_composition(self):
        with open(os.path.join(FILES, "book_early_slips.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        self.assertIn("assess_release_composition", source)
        self.assertIn("early=True", source)


class PrebookingChecklistAndOrder(unittest.TestCase):
    def test_final_gate_prebooking_pending_set(self):
        import run_checklist
        items = [{"id": item_id, "blocking": True,
                  "status": "PENDING"}
                 for item_id in sorted(comp.PREBOOKING_PENDING)]
        blocked, _ = run_checklist.final_gate(
            items, True, prebooking=True)
        self.assertFalse(blocked)
        items.append({"id": "slip-validate", "blocking": True,
                      "status": "PENDING"})
        blocked, _ = run_checklist.final_gate(
            items, True, prebooking=True)
        self.assertTrue(blocked)
        # Post-booking final gate still blocks on the same six.
        blocked, _ = run_checklist.final_gate(
            items[:-1], True)
        self.assertTrue(blocked)

    def test_regeneration_order_prebooking_before_book(self):
        import regenerate_board
        names = [name for name, _ in regenerate_board.STEPS]
        self.assertLess(names.index("report"),
                        names.index("prebooking-checklist"))
        self.assertLess(names.index("prebooking-checklist"),
                        names.index("suite-record"))
        self.assertLess(names.index("suite-record"),
                        names.index("book"))
        self.assertLess(names.index("book"),
                        names.index("checklist"))

    def test_main_cron_order_named_prebooking(self):
        path = os.path.join(
            ROOT, "crons", "daily",
            "daily-oracle-pipeline__daily@01:00:00.md")
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
        self.assertIn("PRE-BOOKING CHECKLIST", body)
        self.assertIn("--pre-booking", body)
        self.assertLess(body.index("7B. Report build"),
                        body.index("PRE-BOOKING CHECKLIST"))
        self.assertLess(body.index("PRE-BOOKING CHECKLIST"),
                        body.index("8. Booking"))


class ReviewBlockerRegressions(unittest.TestCase):
    """Permanent tests for the independent review blockers."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-25")
        os.makedirs(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fingerprint_binds_booking_identity_and_category(self):
        verdicts, slips = _board_docs()
        base = board_generation.board_content_fingerprint(
            verdicts, slips)["sha256"]
        # Achieved-odds display rename keeps the identity.
        slips["slips"][0]["name"] = "2.90 odds"
        renamed = board_generation.board_content_fingerprint(
            verdicts, slips)["sha256"]
        self.assertEqual(base, renamed)
        # Category change under one display name changes it.
        slips["slips"][0]["category"] = "steady_5"
        changed = board_generation.board_content_fingerprint(
            verdicts, slips)["sha256"]
        self.assertNotEqual(base, changed)
        # Booking triple change changes it.
        verdicts, slips = _board_docs()
        slips["slips"][0]["legs"][0]["bookAs"][
            "selection_desc"] = "Over 3.5"
        booked = board_generation.board_content_fingerprint(
            verdicts, slips)["sha256"]
        self.assertNotEqual(base, booked)
        # Standing-code slip present in the file stays in.
        verdicts, slips = _board_docs()
        slips["slips"].append(
            {"category": "overnight", "standing_code": "ABC123",
             "legs": [dict(LEG)]})
        standing = board_generation.board_content_fingerprint(
            verdicts, slips)["sha256"]
        self.assertNotEqual(base, standing)

    def test_fingerprint_refuses_empty_and_malformed_boards(self):
        self.assertIsNone(
            board_generation.board_content_fingerprint(
                {"verdicts": []}, {"slips": []}))
        self.assertIsNone(
            board_generation.board_content_fingerprint(
                {"verdicts": {"sr:match:1": {}}},
                {"slips": [{"category": "x", "legs": []}]}))
        verdicts, slips = _board_docs()
        slips["slips"][0]["legs"] = [{"eventId": "sr:match:9"}]
        self.assertIsNone(
            board_generation.board_content_fingerprint(
                verdicts, slips))
        verdicts, slips = _board_docs()
        verdicts["verdicts"] = [{"verdict": "SELECTION"}]
        self.assertIsNone(
            board_generation.board_content_fingerprint(
                verdicts, slips))

    def test_bind_record_requires_one_generation(self):
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25",
            reason="lane112 bind fixture")
        _board(self.run, generation)
        _write(self.run, "arbiter_record.json",
               {"generation_id": "another-generation",
                "withheld": False, "booking_allowed": True})
        self.assertFalse(
            board_generation.bind_record_to_final_board(
                self.run, "arbiter_record.json"))
        record = _read(self.run, "arbiter_record.json")
        self.assertNotIn("board_content_fingerprint", record)
        record["generation_id"] = generation
        _write(self.run, "arbiter_record.json", record)
        self.assertTrue(
            board_generation.bind_record_to_final_board(
                self.run, "arbiter_record.json"))
        record = _read(self.run, "arbiter_record.json")
        current = board_generation.board_content_fingerprint_files(
            self.run)
        self.assertEqual(
            record["board_content_fingerprint"]["sha256"],
            current["sha256"])

    def test_rebind_preserves_time_and_refuses_changed_log(self):
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25",
            reason="lane112 rebind fixture")
        log_path = os.path.join(self.run, "main_suite.log")
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write("Ran 10 tests in 1.000s\n\nOK\n")
        stamp = NOW.timestamp()
        os.utime(log_path, (stamp, stamp))
        # Suite recorded before the board exists: generation
        # carried, no fingerprint yet.
        record = suite_gate.record_suite_result(
            self.run, log_path, 0, FILES, now=NOW)
        self.assertEqual(record["status"], "PASS", record)
        self.assertNotIn("board_content_fingerprint", record)
        _board(self.run, generation)
        rebound, reasons = suite_gate.rebind_suite_record(
            self.run, now=NOW)
        self.assertEqual(reasons, [])
        self.assertEqual(rebound["recorded_at_utc"],
                         record["recorded_at_utc"])
        self.assertIn("board_content_fingerprint", rebound)
        self.assertIn("rebound_at_utc", rebound)
        # Changed log bytes refuse the next rebind.
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write("tampered\n")
        _, reasons = suite_gate.rebind_suite_record(self.run, now=NOW)
        self.assertTrue(
            any("log bytes" in reason for reason in reasons),
            reasons)

    def test_rebind_refuses_changed_manifest_digest(self):
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25",
            reason="lane112 manifest fixture")
        _board(self.run, generation)
        log_path = os.path.join(self.run, "main_suite.log")
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write("Ran 10 tests in 1.000s\n\nOK\n")
        stamp = NOW.timestamp()
        os.utime(log_path, (stamp, stamp))
        record = suite_gate.record_suite_result(
            self.run, log_path, 0, FILES, now=NOW)
        self.assertEqual(record["status"], "PASS", record)
        original = suite_gate.suite_provenance
        suite_gate.suite_provenance = lambda suite_dir: {
            "repo_head": record["repo_head"],
            "manifest_digest": "0" * 64}
        try:
            _, reasons = suite_gate.rebind_suite_record(
                self.run, now=NOW)
        finally:
            suite_gate.suite_provenance = original
        self.assertTrue(
            any("manifest digest" in reason
                for reason in reasons), reasons)

    def test_wrong_checklist_pass_never_governs_booking(self):
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25",
            reason="lane112 pass fixture")
        _board(self.run, generation)
        fingerprint = \
            board_generation.board_content_fingerprint_files(
                self.run)
        _checklist(self.run, generation, fingerprint)
        doc = _read(self.run, "checklist_prebooking.json")
        doc["checklist_pass"] = "final"
        doc["final_gate"]["pass"] = "final"
        _write(self.run, "checklist_prebooking.json", doc)
        result = comp.assess_release_composition(
            self.run, now=NOW)
        self.assertFalse(result["booking_allowed"])
        self.assertTrue(
            any("not the named pre-booking pass" in failure
                for failure in result["failures"]),
            result["failures"])

    def test_unstamped_canonical_board_refused(self):
        generation = board_generation.begin_generation(
            self.run, run_date="2026-12-25",
            reason="lane112 unstamped fixture")
        verdicts, slips = _board(self.run, generation)
        fingerprint = \
            board_generation.board_content_fingerprint_files(
                self.run)
        _checklist(self.run, generation, fingerprint)
        # Strip the generation from the canonical slips only.
        slips.pop("generation_id")
        _write(self.run, "slips.json", slips)
        result = comp.assess_release_composition(
            self.run, now=NOW)
        self.assertFalse(result["booking_allowed"])
        self.assertTrue(
            any("slips.json generation identity" in failure
                for failure in result["failures"]),
            result["failures"])


if __name__ == "__main__":
    unittest.main()
