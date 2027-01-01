#!/usr/bin/env python3
"""Midday guard checker tests.

The guard proves a delivered board before any midday booking, reissue,
withheld emit or resend path can run. A refusal is a complete withheld
outcome, never incomplete work.

Run targeted only:
  cd files && python3 -m unittest tests.test_midday_guard -v
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import midday_guard as guard

DATE = "2027-01-01"
GEN = "2027-01-01-main-011425-55f5eabd"


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _rows(state="lawful_empty"):
    return [{"position": i + 1, "row_id": "row_%d" % (i + 1),
             "state": state, "reason": "thin pool, never padded"}
            for i in range(63)]


class MiddayGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, DATE)
        os.makedirs(self.run)
        self.ledger = os.path.join(self.tmp.name, "delivery_ledger.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, data):
        path = os.path.join(self.run, name)
        mode = "wb" if isinstance(data, bytes) else "w"
        with open(path, mode) as fh:
            if isinstance(data, (dict, list)):
                json.dump(data, fh)
            else:
                fh.write(data)
        return path

    def _delivered(self):
        slips = self._write("slips.json", {"date": DATE, "generation": GEN,
                                           "rows": _rows()})
        codes = self._write("codes.json", _rows())
        report = self._write("report.html",
                             "<html>%s %s</html>" % (DATE, GEN))
        self._write("booking_receipt_%s.json" % DATE, {
            "board_date": DATE, "generation": GEN, "rows": _rows(),
            "hashes": {"slips.json": _sha(slips), "codes.json": _sha(codes),
                       "report.html": _sha(report)}})
        with open(self.ledger, "w") as fh:
            json.dump({"version": 1, "notices": [], "entries": {
                "%s|report.html|chat" % DATE: {
                    "run_date": DATE, "artifact": "report.html",
                    "status": "SENT", "generation": GEN, "chat_id": "chat", "message_id": 215,
                    "source_sha256": _sha(report)}}}, fh)

    def _refresh_receipt(self):
        self._write("booking_receipt_%s.json" % DATE, {
            "board_date": DATE, "generation": GEN, "rows": _rows(),
            "hashes": {
                name: _sha(os.path.join(self.run, name))
                for name in ("slips.json", "codes.json", "report.html")}})

    def _check(self):
        return guard.check_midday_allowed(self.run, DATE,
                                          ledger_path=self.ledger)

    def test_delivered_board_allows_midday(self):
        self._delivered()
        result = self._check()
        self.assertTrue(result["allowed"], result)
        self.assertFalse(result["withheld_complete"])
        self.assertEqual(result["generation"], GEN)
        self.assertEqual(result["reasons"], [])

    def test_missing_board_is_complete_withheld_refusal(self):
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertTrue(result["withheld_complete"])
        self.assertIn("missing_slips", result["reasons"])
        self.assertIn("missing_codes", result["reasons"])
        self.assertIn("missing_report", result["reasons"])
        self.assertIn("missing_booking_receipt", result["reasons"])
        self.assertEqual(result["actions_allowed"], [])
        for action in ("book", "reissue", "emit_withheld", "resend"):
            self.assertIn(action, result["actions_forbidden"])

    def test_wrong_row_counts_refuse_by_name(self):
        self._delivered()
        self._write("slips.json", {"date": DATE, "generation": GEN,
                                   "rows": _rows()[:26]})
        self._write("codes.json", _rows()[:51])
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertIn("slips_not_63_rows", result["reasons"])
        self.assertIn("codes_not_63_entries", result["reasons"])

    def test_generation_mismatch_refuses(self):
        self._delivered()
        self._write("slips.json", {"date": DATE,
                                   "generation": "2027-01-01-other-000000",
                                   "rows": _rows()})
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertIn("generation_mismatch", result["reasons"])

    def test_stale_date_refuses(self):
        self._delivered()
        result = guard.check_midday_allowed(self.run, "2027-01-02",
                                            ledger_path=self.ledger)
        self.assertFalse(result["allowed"])
        self.assertIn("run_folder_date_mismatch", result["reasons"])

    def test_receipt_hash_mismatch_refuses(self):
        self._delivered()
        self._write("report.html", "<html>tampered</html>")
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertIn("receipt_hash_mismatch:report.html", result["reasons"])

    def test_malformed_json_refuses_by_name(self):
        self._delivered()
        self._write("codes.json", "{not json")
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertIn("malformed_codes", result["reasons"])

    def test_notice_only_ledger_never_counts_as_delivery(self):
        self._delivered()
        with open(self.ledger, "w") as fh:
            json.dump({"version": 1, "entries": {}, "notices": [
                {"run_date": DATE, "artifact": "withheld.html",
                 "status": "SENT"}]}, fh)
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertIn("no_delivered_board_ledger_record", result["reasons"])

    def test_symlinked_artefact_refuses(self):
        self._delivered()
        target = os.path.join(self.tmp.name, "elsewhere.json")
        with open(target, "w") as fh:
            json.dump(_rows(), fh)
        os.remove(os.path.join(self.run, "codes.json"))
        os.symlink(target, os.path.join(self.run, "codes.json"))
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertIn("symlinked_codes", result["reasons"])

    def test_empty_rows_refuse(self):
        self._delivered()
        self._write("codes.json", [{} for _ in range(63)])
        result = self._check()
        self.assertFalse(result["allowed"])

    def test_row_identity_mismatch_refuses(self):
        self._delivered()
        rows = _rows()
        rows[0]["row_id"] = "someone_else"
        self._write("codes.json", rows)
        result = self._check()
        self.assertFalse(result["allowed"])
        self.assertIn("row_identity_mismatch", result["reasons"])

    def test_ledger_entry_without_report_hash_never_proves_delivery(self):
        self._delivered()
        with open(self.ledger) as fh:
            ledger = json.load(fh)
        entry = next(iter(ledger["entries"].values()))
        del entry["source_sha256"]
        with open(self.ledger, "w") as fh:
            json.dump(ledger, fh)
        result = self._check()
        self.assertFalse(result["allowed"], result)
        self.assertIn("no_delivered_board_ledger_record", result["reasons"])

    def test_ledger_entry_without_generation_never_proves_delivery(self):
        self._delivered()
        with open(self.ledger) as fh:
            ledger = json.load(fh)
        entry = next(iter(ledger["entries"].values()))
        del entry["generation"]
        with open(self.ledger, "w") as fh:
            json.dump(ledger, fh)
        result = self._check()
        self.assertFalse(result["allowed"], result)
        self.assertIn("no_delivered_board_ledger_record", result["reasons"])

    def test_codes_must_be_exact_list_not_dict(self):
        self._delivered()
        self._write("codes.json", {"date": DATE, "generation": GEN,
                                   "rows": _rows()})
        self._refresh_receipt()
        result = self._check()
        self.assertFalse(result["allowed"], result)
        self.assertIn("codes_not_63_entries", result["reasons"])

    def test_row_state_mismatch_across_artefacts_refuses(self):
        self._delivered()
        rows = _rows()
        rows[0]["state"] = "booked"
        self._write("codes.json", rows)
        self._refresh_receipt()
        result = self._check()
        self.assertFalse(result["allowed"], result)
        self.assertIn("row_state_mismatch", result["reasons"])

    def test_cli_withheld_exit_is_named_complete(self):
        code = guard.main(["--run-dir", self.run, "--date", DATE,
                           "--ledger", self.ledger])
        self.assertEqual(code, guard.EXIT_WITHHELD_COMPLETE)


if __name__ == "__main__":
    unittest.main()
