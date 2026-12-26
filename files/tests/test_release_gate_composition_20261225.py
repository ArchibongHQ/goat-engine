"""Release gate composition (lane 107, 25 Dec 2026).

Incident shape: release_gate.json passed at 01:45 Nigerian time
while the Arbiter record withheld the board, the post-refresh
validator failed, no checklist record existed, and the exact-head
suite was red. A release pass alone must never authorise booking.
Booking authority is the composition of the final validator, the
Arbiter board verification, the checklist, the exact-head suite
record and the release gate, all present, all passing, and all
stamped with the same board generation identity. Missing, stale,
mismatched or failing records fail closed and are named
superseded until a fresh same-generation record replaces them.
Diagnostic assessment is explicit and never grants booking.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)

import board_generation  # noqa: E402
import release_gate_composition as comp  # noqa: E402
import run_manifest  # noqa: E402

GEN = "board-2026-12-25-gen107"
NOW = datetime(2026, 12, 25, 1, 0, tzinfo=timezone.utc)
HEAD = "d" * 40


def _write(run, name, doc):
    with open(os.path.join(run, name), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _template_items():
    with open(os.path.join(FILES, "run_checklist.json"),
              encoding="utf-8") as fh:
        template = json.load(fh)
    return [{
        "id": item["id"], "blocking": item["blocking"],
        "status": ("PENDING"
                   if item["id"] in comp.PREBOOKING_PENDING
                   else "PASS"),
        "evidence": "fixture evidence",
    } for item in template["items"]]


def _summary(items):
    counts = {"PASS": 0, "FAIL": 0, "WARN": 0,
              "N/A": 0, "PENDING": 0}
    for item in items:
        counts[item["status"]] += 1
    return counts


def _passing_records(run):
    leg = {"eventId": "sr:match:1", "home": "Home FC",
           "away": "Away FC", "kickoff_wat": "2026-12-25T18:00",
           "market": "Over/Under", "specifier": "total=2.5",
           "outcome": "Over 2.5", "market_id": "18",
           "bookAs": {"market_name": "Over/Under",
                      "specifier": "total=2.5",
                      "selection_desc": "Over 2.5"},
           "odds": 1.9}
    verdicts = {"date": "2026-12-25", "generation_id": GEN,
                "verdicts": [dict(leg, verdict="SELECTION")]}
    slips = {"date": "2026-12-25", "generation_id": GEN,
             "slips": [{"category": "three_odds",
                        "name": "3.15 odds", "legs": [leg]}]}
    _write(run, "verdicts.json", verdicts)
    _write(run, "slips.json", slips)
    fingerprint = board_generation.board_content_fingerprint(
        verdicts, slips)

    def sha(name):
        with open(os.path.join(run, name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    _write(run, "release_gate.json",
           {"passed": True, "withheld": False,
            "generation_id": GEN,
            "board_content_fingerprint": fingerprint,
            "checks": {"board_content": {"passed": True,
                                          "failures": []}}})
    items = _template_items()
    _write(run, "checklist_prebooking.json", {
        "generation_id": GEN,
        "board_content_fingerprint": fingerprint,
        "validator_exit": 0,
        "verifier_exit": 0,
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
                      "sha256": sha("slips.json")},
            "verdicts_count": 1, "slips_count": 0},
        "items": items})
    _write(run, "arbiter_record.json", {
        "generation_id": GEN, "withheld": False,
        "board_content_fingerprint": fingerprint,
        "booking_allowed": True,
        "board_verification": {"ok": True, "withheld": False,
                               "booking_allowed": True,
                               "failures": []},
        "summary": {"chosen": 1, "reject_both": 0},
        "final_picks": [{"event_id": "sr:match:1"}]})
    _write(run, "suite_result.json", {
        "generation_id": GEN, "status": "PASS", "exit_code": 0,
        "board_content_fingerprint": fingerprint,
        "repo_head": HEAD, "run_date": "2026-12-25",
        "result_line": "OK (skipped=33)",
        "ran_line": "Ran 8909 tests in 4240.273s",
        "log_completed_at_utc": "2026-12-25T00:48:00+00:00",
        "recorded_at_utc": "2026-12-25T00:48:00+00:00"})
    # Lane 269: manifest.json is a governing record bound to the
    # exact slips object; a stale one refuses booking by name.
    manifest = run_manifest.build_manifest(
        run, verdicts, slips, None, on_cap_breach="record")
    run_manifest.write_manifest_atomic(
        os.path.join(run, "manifest.json"), manifest)


class ReleaseGateComposition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-25")
        os.makedirs(self.run)
        _passing_records(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def assess(self, **kw):
        kw.setdefault("expected_head", HEAD)
        kw.setdefault("now", NOW)
        return comp.assess_release_composition(self.run, **kw)

    def test_all_records_passing_same_generation_allows(self):
        result = self.assess()
        self.assertTrue(result["passed"], result["failures"])
        self.assertTrue(result["booking_allowed"])
        self.assertFalse(result["withheld"])
        self.assertEqual(result["generation_id"], GEN)
        self.assertEqual(result["mode"], "authoritative")

    def test_incident_shape_release_pass_alone_never_books(self):
        # 25 Dec 2026, 01:45 Nigerian time: release passed while
        # Arbiter withheld, validator failed, checklist and suite
        # records absent or red.
        _write(self.run, "arbiter_record.json", {
            "generation_id": GEN, "withheld": True,
            "booking_allowed": False,
            "board_verification": {
                "ok": False, "withheld": True,
                "booking_allowed": False,
                "failures": ["repetition collapse"]}})
        os.remove(os.path.join(self.run, "checklist_prebooking.json"))
        _write(self.run, "suite_result.json", {
            "generation_id": GEN, "status": "FAIL",
            "exit_code": 1, "repo_head": HEAD,
            "run_date": "2026-12-25",
            "result_line": "FAILED (failures=1, skipped=33)",
            "log_completed_at_utc": "2026-12-25T00:48:00+00:00",
        "recorded_at_utc": "2026-12-25T00:48:00+00:00"})
        result = self.assess()
        self.assertFalse(result["passed"])
        self.assertFalse(result["booking_allowed"])
        self.assertTrue(result["withheld"])
        text = "\n".join(result["failures"]).lower()
        self.assertIn("arbiter", text)
        self.assertIn("checklist", text)
        self.assertIn("suite", text)
        self.assertIn("superseded", text)

    def test_missing_each_required_record_fails_closed(self):
        for name in ("release_gate.json", "checklist_prebooking.json",
                     "arbiter_record.json", "suite_result.json"):
            with self.subTest(record=name):
                path = os.path.join(self.run, name)
                with open(path, encoding="utf-8") as fh:
                    saved = fh.read()
                os.remove(path)
                try:
                    result = self.assess()
                finally:
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(saved)
                self.assertFalse(result["booking_allowed"])
                self.assertIn(name, "\n".join(result["failures"]))

    def test_validator_failure_blocks_despite_release_pass(self):
        with open(os.path.join(self.run, "checklist_prebooking.json"),
                  encoding="utf-8") as fh:
            checklist = json.load(fh)
        checklist["validator_exit"] = 1
        _write(self.run, "checklist_prebooking.json", checklist)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("validator", "\n".join(result["failures"]))

    def test_checklist_blocked_and_blocking_fail_block(self):
        with open(os.path.join(self.run, "checklist_prebooking.json"),
                  encoding="utf-8") as fh:
            checklist = json.load(fh)
        checklist["final_gate"]["blocked"] = True
        checklist["items"].append(
            {"id": "slip-validate", "blocking": True,
             "status": "FAIL", "evidence": "do not book"})
        _write(self.run, "checklist_prebooking.json", checklist)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("checklist", "\n".join(result["failures"]))

    def test_generation_mismatch_named_superseded(self):
        with open(os.path.join(self.run, "arbiter_record.json"),
                  encoding="utf-8") as fh:
            arbiter = json.load(fh)
        arbiter["generation_id"] = "board-2026-12-25-older"
        _write(self.run, "arbiter_record.json", arbiter)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        text = "\n".join(result["failures"])
        self.assertIn("generation", text)
        self.assertIn("superseded", text)

    def test_missing_generation_stamp_fails_closed(self):
        with open(os.path.join(self.run, "release_gate.json"),
                  encoding="utf-8") as fh:
            gate = json.load(fh)
        del gate["generation_id"]
        _write(self.run, "release_gate.json", gate)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("generation", "\n".join(result["failures"]))

    def test_stale_checklist_fingerprint_fails_closed(self):
        # Slips rebuilt after the checklist ran: the checklist
        # judged other bytes and is superseded.
        _write(self.run, "slips.json",
               {"date": "2026-12-25", "generation_id": GEN,
                "slips": [{"name": "lottery_ticket", "legs": []}]})
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        text = "\n".join(result["failures"])
        self.assertIn("fingerprint", text)
        self.assertIn("superseded", text)

    def test_suite_wrong_head_and_red_result_block(self):
        with open(os.path.join(self.run, "suite_result.json"),
                  encoding="utf-8") as fh:
            suite = json.load(fh)
        suite["repo_head"] = "a" * 40
        _write(self.run, "suite_result.json", suite)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("suite", "\n".join(result["failures"]))

    def test_corrupt_record_fails_closed(self):
        with open(os.path.join(self.run, "checklist_prebooking.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{broken")
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("checklist_prebooking.json", "\n".join(result["failures"]))

    def _rewrite(self, name, mutate):
        path = os.path.join(self.run, name)
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        mutate(doc)
        _write(self.run, name, doc)

    def test_hollow_checklist_empty_items_refused(self):
        def hollow(doc):
            doc["items"] = []
            doc["summary"] = {"PASS": 0, "FAIL": 0, "WARN": 0,
                              "N/A": 0, "PENDING": 0}
        self._rewrite("checklist_prebooking.json", hollow)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("checklist_prebooking.json", result["superseded"])

    def test_blocking_pending_before_booking_refused(self):
        def pending(doc):
            for item in doc["items"]:
                if item["id"] == "slip-validate":
                    item["status"] = "PENDING"
                    item["evidence"] = "not run"
            doc["summary"] = _summary(doc["items"])
        self._rewrite("checklist_prebooking.json", pending)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertIn("slip-validate",
                      "\n".join(result["failures"]))

    def test_named_prebooking_pending_items_allowed(self):
        def pending(doc):
            for item in doc["items"]:
                if item["id"] in comp.PREBOOKING_PENDING:
                    item["status"] = "PENDING"
                    item["evidence"] = "codes do not exist yet"
            doc["summary"] = _summary(doc["items"])
        self._rewrite("checklist_prebooking.json", pending)
        result = self.assess()
        self.assertTrue(result["booking_allowed"],
                        result["failures"])

    def test_release_failed_check_beside_pass_refused(self):
        def failed(doc):
            doc["checks"]["board_content"]["passed"] = False
        self._rewrite("release_gate.json", failed)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertEqual(result["superseded"],
                         ["release_gate.json"])

    def test_verifier_refusal_text_containing_pass_refused(self):
        def refused(doc):
            doc["verifier_result"] = "NOT PASS_LABELLED"
        self._rewrite("checklist_prebooking.json", refused)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])

    def test_suite_result_word_beginning_ok_refused(self):
        def nonsense(doc):
            doc["result_line"] = "OKAY"
        self._rewrite("suite_result.json", nonsense)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])
        self.assertEqual(result["superseded"],
                         ["suite_result.json"])

    def test_summary_disagreeing_with_items_refused(self):
        def lying(doc):
            doc["summary"]["PASS"] = 20
        self._rewrite("checklist_prebooking.json", lying)
        result = self.assess()
        self.assertFalse(result["booking_allowed"])

    def test_diagnostic_mode_never_grants_booking(self):
        result = self.assess(diagnostic=True)
        self.assertEqual(result["mode"], "diagnostic")
        self.assertFalse(result["booking_allowed"])
        self.assertIn("diagnostic", "\n".join(result["failures"]))

    def test_booker_refuses_release_pass_without_composition(self):
        import book_slips_api
        os.remove(os.path.join(self.run, "checklist_prebooking.json"))
        with self.assertRaises(SystemExit) as ctx:
            book_slips_api.refuse_if_withheld(self.run)
        self.assertEqual(ctx.exception.code, 2)

    def test_booker_allows_only_full_composition(self):
        import book_slips_api
        self.assertIsNone(
            book_slips_api.refuse_if_withheld(
                self.run, expected_head=HEAD, now=NOW))


if __name__ == "__main__":
    unittest.main()
