"""22 Dec 2026: the board withheld at the completeness check, before
any checklist existed, and the withheld page program emitted no page.
The completeness record is gate evidence and must produce the page."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
# Clear any stale shared module another test loaded from a
# copied tree, then load the repository modules by path order.
for _stale in ("emit_withheld", "send_telegram"):
    sys.modules.pop(_stale, None)
import emit_withheld  # noqa: E402
import send_telegram  # noqa: E402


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

    def test_design_checker_failure_emits_page_without_checklist(self):
        # 22 Dec 2026 shape: completeness clean, no checklist yet,
        # all fixtures page phone sideways overflow failed by six
        # pixels. The withheld page must name that check.
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "2026-12-22")
            os.makedirs(run_dir)
            with open(os.path.join(
                    run_dir, "completeness_coverage_record.json"),
                    "w", encoding="utf-8") as fh:
                json.dump({"problems": []}, fh)
            record = {"stage": "proof", "failed_count": 1, "checks": [
                {"check": "phone sideways overflow", "passed": False,
                 "detail": "The phone layout scroll width is 396 "
                           "pixels and the window inner width is "
                           "390 pixels, so the sideways overflow "
                           "is 6 pixels and must be zero."},
                {"check": "brand colours", "passed": True,
                 "detail": "The brand colours are present."}]}
            with open(os.path.join(
                    run_dir,
                    "report_design_proof_check_all_fixtures.json"),
                    "w", encoding="utf-8") as fh:
                json.dump(record, fh)
            code = emit_withheld.cmd_emit(
                run_dir, "2026-12-22", "report.html", None,
                ledger_path=os.path.join(tmp, "ledger.json"))
            self.assertEqual(code, 0)
            page = open(os.path.join(
                run_dir, "withheld.html"), encoding="utf-8").read()
            self.assertIn("phone sideways overflow", page)
            event = json.load(open(os.path.join(
                run_dir, "withheld_2026-12-22.json")))
            self.assertEqual(len(event["failing_checks"]), 1)

    def test_withheld_notice_is_exact_and_never_a_board(self):
        # The Telegram exemption is exact: the withheld notice
        # may send while the gate is failed, a board artefact
        # may never borrow that exemption.
        self.assertTrue(send_telegram.is_exact_withheld_notice(
            "all_fixtures_withheld",
            "all_fixtures_withheld_board_2026-12-22.txt"))
        self.assertTrue(send_telegram.is_exact_withheld_notice(
            "withheld.html", "withheld.html"))
        self.assertFalse(send_telegram.is_exact_withheld_notice(
            "codes_text", "telegram_codes_message.txt"))
        self.assertFalse(send_telegram.is_exact_withheld_notice(
            "all_fixtures_withheld", "report.html"))
        self.assertFalse(send_telegram.is_exact_withheld_notice(
            "report.html", "withheld.html"))


if __name__ == "__main__":
    unittest.main()
