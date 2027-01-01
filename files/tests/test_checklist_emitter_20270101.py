"""Checklist emitter slips-state tests, 1 January 2027.

Purpose: pin explicit slips state (present, empty, absent, corrupt)
in the checklist fingerprint and dated validator result, and the
emitter rule that absent is accepted only beside blocking failures
with codes absent and booking absent. Missing never means empty.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import emit_withheld  # noqa: E402
import run_checklist  # noqa: E402


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _item(iid, status, blocking=True):
    return {"id": iid, "stage": "B", "title": "Title " + iid,
            "rule": "blocking rule", "blocking": blocking,
            "status": status, "evidence": "some evidence"}


def _checklist(items, slips_state="absent", slips_sha=None,
               verdicts_name="verdicts.json",
               slips_name="slips.json", verdicts_body=b"[]"):
    fp = {
        "verdicts": {"file": verdicts_name,
                     "sha256": _sha(verdicts_body)},
        "slips": {"file": slips_name, "sha256": slips_sha,
                  "slips_state": slips_state},
        "slips_state": slips_state,
    }
    return {"run_dir": "2027-01-01", "version": "2",
            "validator_exit": 0, "board_fingerprint": fp,
            "slips_state": slips_state,
            "summary": {"PASS": 0, "FAIL": 1, "WARN": 0,
                        "N/A": 0, "PENDING": 0},
            "items": items}


class ChecklistSlipsStateTests(unittest.TestCase):
    def _run_checklist(self, run_dir, extra=()):
        argv = ["run_checklist.py", run_dir, "--final", *extra]
        with mock.patch.object(sys, "argv", argv):
            return run_checklist.main()

    def _read(self, run_dir, name):
        with open(os.path.join(run_dir, name),
                  encoding="utf-8") as handle:
            return json.load(handle)

    def test_01_absent_slips_full_run_blocked_naming_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                fh.write("[]")
            code = self._run_checklist(tmp)
            self.assertEqual(code, 1)
            checklist = self._read(tmp, "checklist.json")
            self.assertEqual(checklist["slips_state"], "absent")
            self.assertTrue(checklist["final_gate"]["blocked"])
            slips_fp = checklist["board_fingerprint"]["slips"]
            self.assertEqual(slips_fp["slips_state"], "absent")
            self.assertIsNone(slips_fp["sha256"])
            validator = self._read(
                tmp, "validator_result_%s.json"
                % run_checklist.validator_result_date(tmp))
            self.assertEqual(validator["slips_state"], "absent")
            self.assertIsNone(validator["slips_sha256"])
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "codes.json")))

    def test_02_empty_slips_stay_empty_and_present_twin(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty_path = os.path.join(tmp, "slips.json")
            with open(empty_path, "w") as fh:
                json.dump({"slips": [{"name": "x", "legs": []}]}, fh)
            doc = run_checklist.write_validator_result(
                tmp, generation_id=None, val_exit=1, complete=True,
                by_rule={}, slips_path=empty_path,
                date_label="2027-01-01")
            self.assertEqual(doc["slips_state"], "empty")
            with open(empty_path, "rb") as fh:
                self.assertEqual(doc["slips_sha256"],
                                 _sha(fh.read()))
            present_path = os.path.join(tmp, "present_slips.json")
            with open(present_path, "w") as fh:
                json.dump({"slips": [{"name": "x", "legs": [
                    {"eventId": "sr:match:1"}]}]}, fh)
            doc = run_checklist.write_validator_result(
                tmp, generation_id=None, val_exit=0, complete=True,
                by_rule={}, slips_path=present_path,
                date_label="2027-01-01")
            self.assertEqual(doc["slips_state"], "present")
            with open(present_path, "rb") as fh:
                self.assertEqual(doc["slips_sha256"],
                                 _sha(fh.read()))

    def test_03_corrupt_slips_record_corrupt_and_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                fh.write("[]")
            body = b"{not json"
            with open(os.path.join(tmp, "slips.json"), "wb") as fh:
                fh.write(body)
            code = self._run_checklist(tmp)
            self.assertEqual(code, 1)
            checklist = self._read(tmp, "checklist.json")
            self.assertEqual(checklist["slips_state"], "corrupt")
            self.assertTrue(checklist["final_gate"]["blocked"])
            slips_fp = checklist["board_fingerprint"]["slips"]
            self.assertEqual(slips_fp["slips_state"], "corrupt")
            self.assertEqual(slips_fp["sha256"], _sha(body))
            validator = self._read(
                tmp, "validator_result_%s.json"
                % run_checklist.validator_result_date(tmp))
            self.assertEqual(validator["slips_state"], "corrupt")
            self.assertEqual(validator["slips_sha256"], _sha(body))

    def test_09_validator_write_failure_leaves_judged_checklist(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                fh.write("[]")
            with mock.patch.object(
                    run_checklist, "write_validator_result",
                    side_effect=OSError("forced validator write fail")):
                code = self._run_checklist(tmp)
            self.assertEqual(code, 1)
            checklist = self._read(tmp, "checklist.json")
            self.assertEqual(checklist["slips_state"], "absent")
            self.assertIn("forced validator write fail",
                          checklist["validator_result_write_failure"])
            self.assertTrue(checklist["final_gate"]["blocked"])


class EmitterAbsentStateTests(unittest.TestCase):
    def _emit(self, run_dir):
        return emit_withheld.main(
            [run_dir, "--run-date", "2027-01-01", "--ledger",
             os.path.join(run_dir, "ledger.json")])

    def _run_dir(self, items, checklist_name="checklist.json",
                 verdicts_name="verdicts.json",
                 slips_name="slips.json", **checklist_kw):
        tmp = tempfile.mkdtemp(prefix="checklist_emitter_")
        self.addCleanup(
            lambda: __import__("shutil").rmtree(tmp,
                                               ignore_errors=True))
        with open(os.path.join(tmp, verdicts_name), "wb") as fh:
            fh.write(b"[]")
        checklist = _checklist(
            items, verdicts_name=verdicts_name,
            slips_name=slips_name, **checklist_kw)
        with open(os.path.join(tmp, checklist_name), "w") as fh:
            json.dump(checklist, fh)
        return tmp

    def test_04_emitter_accepts_absent_beside_blocking_failures(self):
        tmp = self._run_dir([_item("an-dnb", "FAIL")])
        self.assertEqual(self._emit(tmp), 0)
        with open(os.path.join(tmp, "withheld.html"),
                  encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn("an-dnb", page)
        self.assertNotIn("sportybet", page.lower())
        event = json.load(open(os.path.join(
            tmp, "withheld_2027-01-01.json"), encoding="utf-8"))
        self.assertEqual(event["status"], "withheld")
        self.assertEqual(
            [c["id"] for c in event["failing_checks"]], ["an-dnb"])
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "codes.json")))

    def test_05_emitter_refuses_absent_beside_codes_or_booking(self):
        for name, body in (
                ("codes.json",
                 {"slips": [{"category": "x", "code": "ABC123"}]}),
                ("booking.json",
                 {"slips": {"x": {"code": "ABC123"}}})):
            with self.subTest(name=name):
                tmp = self._run_dir([_item("an-dnb", "FAIL")])
                with open(os.path.join(tmp, name), "w") as fh:
                    json.dump(body, fh)
                self.assertEqual(self._emit(tmp), 1)
                self.assertFalse(os.path.exists(
                    os.path.join(tmp, "withheld.html")))
                self.assertFalse(os.path.exists(os.path.join(
                    tmp, "withheld_2027-01-01.json")))

    def test_06_absent_claimed_while_slips_exist_refuses(self):
        tmp = self._run_dir([_item("an-dnb", "FAIL")])
        with open(os.path.join(tmp, "slips.json"), "w") as fh:
            fh.write("{}")
        self.assertEqual(self._emit(tmp), 1)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))

    def test_06b_absent_with_hash_and_present_mismatch_withhold(self):
        tmp = self._run_dir([_item("an-dnb", "FAIL")],
                            slips_sha=_sha(b"{}"))
        self.assertEqual(self._emit(tmp), 1)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))
        tmp = self._run_dir([_item("an-dnb", "FAIL")],
                            slips_state="present",
                            slips_sha=_sha(b"other"))
        with open(os.path.join(tmp, "slips.json"), "w") as fh:
            json.dump({"slips": [{"name": "x", "legs": [
                {"eventId": "sr:match:1"}]}]}, fh)
        self.assertEqual(self._emit(tmp), 0)
        event = json.load(open(os.path.join(
            tmp, "withheld_2027-01-01.json"), encoding="utf-8"))
        self.assertIn("checklist-fingerprint",
                      [c["id"] for c in event["failing_checks"]])
        # Disagreeing state words refuse, never pick a winner.
        tmp = self._run_dir([_item("an-dnb", "FAIL")])
        path = os.path.join(tmp, "checklist.json")
        doc = json.load(open(path, encoding="utf-8"))
        doc["slips_state"] = "present"
        with open(path, "w") as fh:
            json.dump(doc, fh)
        self.assertEqual(self._emit(tmp), 1)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))

    def test_07_clean_checklist_claiming_absent_refuses(self):
        tmp = self._run_dir([_item("acq-count", "PASS")])
        self.assertEqual(self._emit(tmp), 1)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))

    def test_08_early_shape_emits_through_early_checklist_name(self):
        tmp = self._run_dir(
            [_item("an-dnb", "FAIL")],
            checklist_name="early_checklist.json",
            verdicts_name="early_verdicts.json",
            slips_name="early_slips.json")
        self.assertEqual(self._emit(tmp), 0)
        event = json.load(open(os.path.join(
            tmp, "withheld_2027-01-01.json"), encoding="utf-8"))
        self.assertEqual(event["verdict_file"],
                         "early_checklist.json")
        with open(os.path.join(tmp, "withheld.html"),
                  encoding="utf-8") as fh:
            self.assertNotIn("sportybet", fh.read().lower())
        # Prebooking variant: a blocked early prebooking record
        # emits naming the real failure only. The six lawful
        # prebooking pending items never stand as the cause.
        pending = [_item(iid, "PENDING") for iid in (
            "book-live", "book-buffer", "book-verify",
            "postbook-quality", "rep-deliver", "wa-deliver")]
        tmp = self._run_dir(
            [_item("an-dnb", "FAIL")] + pending,
            checklist_name="early_checklist_prebooking.json",
            verdicts_name="early_verdicts.json",
            slips_name="early_slips.json")
        self.assertEqual(self._emit(tmp), 0)
        event = json.load(open(os.path.join(
            tmp, "withheld_2027-01-01.json"), encoding="utf-8"))
        self.assertEqual(event["verdict_file"],
                         "early_checklist_prebooking.json")
        self.assertEqual(
            [c["id"] for c in event["failing_checks"]], ["an-dnb"])



class ReviewRound2Tests(unittest.TestCase):
    """Fresh and security review blocks at head 2fe46b63."""

    _emit = EmitterAbsentStateTests._emit
    _run_dir = EmitterAbsentStateTests._run_dir

    def test_absent_beside_early_booking_records_refuses(self):
        for name in ("early_booking.json",
                     "early_booking_journal.json",
                     "booking_journal.json",
                     "booking_2027-01-01_extra.json"):
            with self.subTest(name=name):
                tmp = self._run_dir([_item("an-dnb", "FAIL")])
                with open(os.path.join(tmp, name), "w") as fh:
                    json.dump({"slips": {"x": {"code": "ABC123"}}}, fh)
                self.assertEqual(self._emit(tmp), 1)
                self.assertFalse(os.path.exists(
                    os.path.join(tmp, "withheld.html")))

    def test_explicit_blocker_cannot_defeat_absent_refusal(self):
        tmp = self._run_dir([_item("an-dnb", "FAIL")])
        with open(os.path.join(tmp, "codes.json"), "w") as fh:
            json.dump({"slips": [{"code": "ABC123"}]}, fh)
        with open(os.path.join(tmp, "hard_blockers.json"), "w") as fh:
            json.dump({"blockers": [{
                "id": "owner-ruling", "title": "Owner ruling",
                "evidence": "waiting"}]}, fh)
        self.assertEqual(self._emit(tmp), 1)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))

    def test_blocked_gate_and_validator_failure_honoured(self):
        tmp = self._run_dir([_item("acq-count", "PASS")],
                            slips_state="present",
                            slips_sha=_sha(json.dumps(
                                {"slips": [{"name": "x", "legs": [
                                    {"eventId": "sr:match:1"}]}]}
                            ).encode()))
        with open(os.path.join(tmp, "slips.json"), "w") as fh:
            json.dump({"slips": [{"name": "x", "legs": [
                {"eventId": "sr:match:1"}]}]}, fh)
        path = os.path.join(tmp, "checklist.json")
        doc = json.load(open(path, encoding="utf-8"))
        doc["final_gate"] = {"blocked": True,
                             "slips_state": "present"}
        doc["validator_result_write_failure"] = "forced failure"
        with open(path, "w") as fh:
            json.dump(doc, fh)
        self.assertEqual(self._emit(tmp), 0)
        event = json.load(open(os.path.join(
            tmp, "withheld_2027-01-01.json"), encoding="utf-8"))
        self.assertIn("checklist-final-gate",
                      [c["id"] for c in event["failing_checks"]])

    def test_wrong_shape_slips_are_corrupt_not_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            for body in ('{"foo": 1}',
                         '{"slips": [{"legs": "bad"}]}',
                         '[1, 2]'):
                path = os.path.join(tmp, "slips.json")
                with open(path, "w") as fh:
                    fh.write(body)
                self.assertEqual(
                    run_checklist.slips_state_for(path), "corrupt",
                    body)

    def test_malformed_state_and_hash_refuse_without_crash(self):
        tmp = self._run_dir([_item("an-dnb", "FAIL")],
                            slips_state=["absent"])
        self.assertEqual(self._emit(tmp), 0)
        tmp = self._run_dir([_item("an-dnb", "FAIL")],
                            slips_state="present", slips_sha=123)
        with open(os.path.join(tmp, "slips.json"), "w") as fh:
            fh.write("{}")
        self.assertEqual(self._emit(tmp), 0)

    def test_absent_broken_symlink_and_bad_name_refuse(self):
        tmp = self._run_dir([_item("an-dnb", "FAIL")])
        os.symlink(os.path.join(tmp, "nowhere.json"),
                   os.path.join(tmp, "slips.json"))
        self.assertEqual(self._emit(tmp), 1)
        tmp = self._run_dir([_item("an-dnb", "FAIL")],
                            slips_name="../slips.json")
        self.assertEqual(self._emit(tmp), 1)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))

    def test_page_lowercase_code_and_link_never_emitted(self):
        item = _item("an-dnb", "FAIL")
        item["evidence"] = "see abc123 at sportybet.example/abc123"
        tmp = self._run_dir([item])
        self.assertEqual(self._emit(tmp), 3)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))

    def test_prebooking_variant_beside_booking_not_used(self):
        body = json.dumps({"slips": [{"name": "x", "legs": [
            {"eventId": "sr:match:1"}]}]}).encode()
        tmp = self._run_dir(
            [_item("an-dnb", "FAIL")],
            checklist_name="checklist_prebooking.json",
            slips_state="present", slips_sha=_sha(body))
        with open(os.path.join(tmp, "slips.json"), "wb") as fh:
            fh.write(body)
        with open(os.path.join(tmp, "booking.json"), "w") as fh:
            json.dump({"slips": {"x": {"code": "ABC123"}}}, fh)
        self.assertNotEqual(self._emit(tmp), 0)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))


class ReviewRound3Tests(unittest.TestCase):
    _emit = EmitterAbsentStateTests._emit
    _run_dir = EmitterAbsentStateTests._run_dir

    def test_pure_letter_lowercase_code_stripped_from_page(self):
        item = _item("an-dnb", "FAIL")
        item["evidence"] = "leaked code abcdef in evidence"
        tmp = self._run_dir([item])
        self.assertEqual(self._emit(tmp), 0)
        page = open(os.path.join(tmp, "withheld.html"),
                    encoding="utf-8").read()
        self.assertNotIn("abcdef", page)

    def test_malformed_final_gate_and_summary_fail_closed(self):
        tmp = self._run_dir([_item("acq-count", "PASS")],
                            slips_state="empty",
                            slips_sha=_sha(b"{}"))
        with open(os.path.join(tmp, "slips.json"), "w") as fh:
            fh.write("{}")
        path = os.path.join(tmp, "checklist.json")
        doc = json.load(open(path, encoding="utf-8"))
        doc["final_gate"] = "blocked"
        doc["summary"] = "clean"
        with open(path, "w") as fh:
            json.dump(doc, fh)
        self.assertEqual(self._emit(tmp), 0)
        event = json.load(open(os.path.join(
            tmp, "withheld_2027-01-01.json"), encoding="utf-8"))
        self.assertIn("checklist-final-gate",
                      [c["id"] for c in event["failing_checks"]])

    def test_malformed_validator_result_is_a_problem(self):
        tmp = self._run_dir([_item("acq-count", "PASS")],
                            slips_state="empty",
                            slips_sha=_sha(b"{}"))
        with open(os.path.join(tmp, "slips.json"), "w") as fh:
            fh.write("{}")
        with open(os.path.join(
                tmp, "validator_result_2027-01-01.json"), "w") as fh:
            json.dump({"slips_state": None}, fh)
        self.assertEqual(self._emit(tmp), 0)

    def test_blocked_prebooking_clean_rows_still_emits(self):
        pending = [_item(iid, "PENDING") for iid in (
            "book-live", "book-buffer", "book-verify",
            "postbook-quality", "rep-deliver", "wa-deliver")]
        tmp = self._run_dir(
            pending,
            checklist_name="early_checklist_prebooking.json",
            verdicts_name="early_verdicts.json",
            slips_name="early_slips.json")
        path = os.path.join(
            tmp, "early_checklist_prebooking.json")
        doc = json.load(open(path, encoding="utf-8"))
        doc["final_gate"] = {"blocked": True,
                             "slips_state": "absent"}
        doc["validator_result_write_failure"] = "forced failure"
        with open(path, "w") as fh:
            json.dump(doc, fh)
        self.assertEqual(self._emit(tmp), 0)
        event = json.load(open(os.path.join(
            tmp, "withheld_2027-01-01.json"), encoding="utf-8"))
        self.assertIn("checklist-final-gate",
                      [c["id"] for c in event["failing_checks"]])

    def test_masked_wrong_shape_slips_are_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            for body in ('{"slips": [{"legs": "bad", "singles": []}]}',
                         '{"slips": [{"legs": [], "singles": "bad"}]}',
                         '{"slips": [{"legs": [123]}]}'):
                path = os.path.join(tmp, "slips.json")
                with open(path, "w") as fh:
                    fh.write(body)
                self.assertEqual(
                    run_checklist.slips_state_for(path), "corrupt",
                    body)

    def test_page_scan_allows_check_id_rule21(self):
        self.assertNotIn(
            "cfska0", emit_withheld._strip_lowercase_codes(
                "checklist_emitter_l_cfska0"))
        emit_withheld._assert_page_code_free(
            "<p>an-rule21 failing</p>")
        with self.assertRaises(
                emit_withheld.WithheldPageUnsafeError):
            emit_withheld._assert_page_code_free(
                "<p>code abc123 here</p>")

    def test_summary_and_id_codes_stripped_from_page(self):
        item = _item("abcdef", "FAIL")
        tmp = self._run_dir([item])
        path = os.path.join(tmp, "checklist.json")
        doc = json.load(open(path, encoding="utf-8"))
        doc["summary"] = {"abcdef": 1, "FAIL": "abcdef"}
        with open(path, "w") as fh:
            json.dump(doc, fh)
        self.assertEqual(self._emit(tmp), 3)
        self.assertFalse(os.path.exists(
            os.path.join(tmp, "withheld.html")))

    def test_resolve_early_proof_refused_for_blocker_event(self):
        event = {"verdict_file": "hard_blockers.json",
                 "fingerprint_files": "bad"}
        checklist = {"board_fingerprint": {
            "verdicts": {"file": "early_verdicts.json"},
            "slips": {"file": "early_slips.json"}}}
        self.assertIsNotNone(
            emit_withheld._resolve_binding_problem(
                event, checklist))
        event = {"verdict_file": "hard_blockers.json"}
        self.assertIsNotNone(
            emit_withheld._resolve_binding_problem(
                event, checklist))

    def test_null_gate_and_summary_are_malformed(self):
        self.assertTrue(
            emit_withheld._final_gate({"final_gate": None})[1])
        self.assertFalse(
            emit_withheld._final_gate({})[1])

    def test_no_code_slips_counts_singles(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "slips.json"), "w") as fh:
                json.dump({"slips": [{
                    "name": "x", "legs": [],
                    "singles": [{"event_id": "1"}],
                    "empty_reason": "none qualified"}]}, fh)
            self.assertEqual(
                emit_withheld._no_code_slips(tmp), (False, None))

    def test_legacy_validator_both_without_state_is_old_rule(self):
        tmp = self._run_dir([_item("acq-count", "PASS")],
                            slips_state=None, slips_sha=_sha(b"{}"))
        with open(os.path.join(tmp, "slips.json"), "w") as fh:
            fh.write("{}")
        path = os.path.join(tmp, "checklist.json")
        doc = json.load(open(path, encoding="utf-8"))
        doc.pop("slips_state", None)
        doc["board_fingerprint"].pop("slips_state", None)
        doc["board_fingerprint"]["slips"].pop("slips_state", None)
        with open(path, "w") as fh:
            json.dump(doc, fh)
        with open(os.path.join(
                tmp, "validator_result_2027-01-01.json"), "w") as fh:
            json.dump({"validator_exit": 0}, fh)
        self.assertIsNone(emit_withheld._validator_state_problem(
            tmp, "2027-01-01", doc))

    def test_uppercase_and_nested_codes_stripped(self):
        self.assertNotIn(
            "ABCDEF", emit_withheld._strip_lowercase_codes(
                "code ABCDEF here"))
        clean = emit_withheld._sanitise_summary(
            {"FAIL": ["abcdef"], "nested": {"x": "ABCDEF"}})
        self.assertNotIn("abcdef", str(clean))
        self.assertNotIn("ABCDEF", str(clean))

    def test_binding_unknown_key_refused(self):
        event = {"verdict_file": "hard_blockers.json",
                 "fingerprint_files": {"unknown": None}}
        checklist = {"board_fingerprint": {
            "verdicts": {"file": "verdicts.json"},
            "slips": {"file": "slips.json"}}}
        self.assertIsNotNone(
            emit_withheld._resolve_binding_problem(
                event, checklist))

    def test_legacy_generation_mismatch_is_problem(self):
        tmp = self._run_dir([_item("acq-count", "PASS")],
                            slips_state=None, slips_sha=_sha(b"{}"))
        with open(os.path.join(
                tmp, "validator_result_2027-01-01.json"), "w") as fh:
            json.dump({"generation_id": "gen-a"}, fh)
        doc = {"generation_id": "gen-b"}
        self.assertIsNotNone(emit_withheld._validator_state_problem(
            tmp, "2027-01-01", doc))

    def test_entity_encoded_code_stripped(self):
        self.assertNotIn(
            "abcdef", emit_withheld._strip_lowercase_codes(
                "code &#97;bcdef here"))

    def test_malformed_event_fields_refused_at_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "withheld_2027-01-01.json")
            with open(path, "w") as fh:
                json.dump({"failing_checks": 3,
                           "fix_attempts": "bad"}, fh)
            with self.assertRaises(ValueError):
                emit_withheld._load_event(path)

    def test_invalid_run_date_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(emit_withheld.main(
                [tmp, "--run-date", "abcdef"]), 1)

    def test_invisible_split_code_stripped(self):
        for splitter in ("\u061c", "\U000e0020", "\u034f",
                         "\ufe0f", "\u180b", "\u17b4",
                         "\u115f", "\ufff0"):
            cleaned = emit_withheld._strip_lowercase_codes(
                "abc" + splitter + "def")
            self.assertNotIn("abcdef", cleaned)


if __name__ == "__main__":
    unittest.main()
