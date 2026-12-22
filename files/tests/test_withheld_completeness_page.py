"""22 Dec 2026: the board withheld at the completeness check, before
any checklist existed, and the withheld page program emitted no page.
The completeness record is gate evidence and must produce the page."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import emit_withheld  # noqa: E402


class WithheldCompletenessPageTest(unittest.TestCase):
    def test_completeness_problems_emit_page_without_checklist(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "2026-12-22")
            os.makedirs(run_dir)
            record = {
                "acquired_fixture_count": 65,
                "verdict_row_count": 65,
                "unique_slip_fixture_count": 1,
                "problems": [
                    "the count of unique fixtures across all slip "
                    "legs is 1, which is six or fewer while the "
                    "acquired fixture count is 65"],
            }
            with open(os.path.join(
                    run_dir, "completeness_coverage_record.json"),
                    "w", encoding="utf-8") as fh:
                json.dump(record, fh)
            code = emit_withheld.cmd_emit(
                run_dir, "2026-12-22", "report.html", None,
                ledger_path=os.path.join(tmp, "ledger.json"))
            self.assertEqual(code, 0)
            self.assertTrue(os.path.isfile(
                os.path.join(run_dir, "withheld.html")))
            event = json.load(open(os.path.join(
                run_dir, "withheld_2026-12-22.json")))
            self.assertEqual(event["verdict_file"],
                             "completeness_coverage_record.json")
            self.assertEqual(len(event["failing_checks"]), 1)

    def test_clean_completeness_record_emits_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "2026-12-22")
            os.makedirs(run_dir)
            with open(os.path.join(
                    run_dir, "completeness_coverage_record.json"),
                    "w", encoding="utf-8") as fh:
                json.dump({"problems": []}, fh)
            code = emit_withheld.cmd_emit(
                run_dir, "2026-12-22", "report.html", None,
                ledger_path=os.path.join(tmp, "ledger.json"))
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "withheld.html")))


if __name__ == "__main__":
    unittest.main()
