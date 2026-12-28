"""Tests for create_whatsapp_jobs.py (standing fix, 9 Dec 2026: the
WhatsApp jobs are created by the delivery step itself, not by hand in
recovery). One test per failure mode; all fixtures are temp dirs — no
live crons, no sends, no booking."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

import create_whatsapp_jobs as cw  # noqa: E402
import daily_bundle_ledger as ledger  # noqa: E402
from manifest_fixture import write_fresh_manifest  # noqa: E402

DATE = "2026-12-10"


class JobsCase(unittest.TestCase):
    def setUp(self):
        # Test-change-reason (lane 4524): verify_jobs now requires a
        # future fire time, so the fixture pins Nigerian time before
        # the 06:10 and 07:15 jobs. Assertions are unchanged.
        from datetime import datetime
        self._real_now = getattr(cw, "_now_lagos", None)
        cw._now_lagos = lambda: datetime(2026, 12, 10, 5, 0, 0)
        self.addCleanup(setattr, cw, "_now_lagos", self._real_now)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        os.makedirs(self.run)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.crons)
        with open(os.path.join(self.run, "codes.json"), "w") as f:
            json.dump({"date": DATE,
                       "codes": {"3 odds": "J01G9U", "100 odds": "TH43UT",
                                 "xG 10": ""},
                       "slips": [{"category": "3 odds", "code": "J01G9U",
                                  "status": "booked", "legs": 5,
                                  "combined_odds": 2.42},
                                 {"category": "100 odds", "code": "TH43UT",
                                  "status": "booked", "legs": 11,
                                  "combined_odds": 56.99}]}, f)
        with open(os.path.join(self.run, "verdicts.json"), "w") as f:
            json.dump({"verdicts": [
                {"eventId": "sr:match:1", "verdict": "SELECTION"},
                {"eventId": "sr:match:2", "verdict": "SELECTION"},
                {"eventId": "sr:match:3", "verdict": "NO_BET",
                 "no_bet_reason_code": "kicked_off"}]}, f)
        with open(os.path.join(self.run, "fixtures.json"), "w") as f:
            json.dump([{"eventId": "sr:match:1"}, {"eventId": "sr:match:2"},
                       {"eventId": "sr:match:3"}], f)
        with open(os.path.join(self.run, "slips_config.json"), "w") as f:
            json.dump({"global": {"board_order": ["3 odds", "100 odds", "xG 10"]}},
                      f)
        with open(os.path.join(self.run, "booking_2026-12-10.json"), "w") as f:
            json.dump({"slips": {"xG 10": {"code": None,
                                           "error": "booking failed, not retried"}}}, f)
        with open(os.path.join(self.run, "slips.json"), "w") as f:
            json.dump({"slips": [
                {"name": "3 odds", "category": "three_odds",
                 "legs": [1, 2, 3, 4, 5], "combined_odds": 2.42},
                {"name": "100 odds", "category": "hundred_odds",
                 "legs": list(range(11)), "combined_odds": 56.99}]}, f)
        # Slice 3: delivery requires a checklist with no blocking
        # FAIL/PENDING (cosmetic disclosed, never withholding).
        # Test-change-reason: the send-boundary gate now fails closed
        # when the checklist carries no board fingerprint, so the
        # fixture binds the checklist to verdicts.json and slips.json
        # the way run_checklist.py does on a real board.
        def sha(name):
            with open(os.path.join(self.run, name), "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()
        with open(os.path.join(self.run, "checklist.json"), "w") as f:
            json.dump({"validator_exit": 0,
                       "board_fingerprint": {
                           "verdicts": {"file": "verdicts.json",
                                        "sha256": sha("verdicts.json")},
                           "slips": {"file": "slips.json",
                                     "sha256": sha("slips.json")}},
                       "items": [
                {"id": "book-verify", "blocking": True,
                 "status": "PASS"},
                {"id": "rep-deliver", "blocking": True,
                 "status": "PENDING"},
                {"id": "wa-deliver", "blocking": True,
                 "status": "PENDING"}]}, f)
        # A full board also carries a bundle ledger commitment for
        # its selections, or the rebook proof gate refreshes it and
        # withholds when the checklist re-run cannot pass.
        ledger.append_commitment(
            os.path.join(self.run, "bundle_ledger.jsonl"),
            {"date": DATE,
             "selector": "p0_live_global_argmax_constrained_non_under",
             "picks": [{"eventId": "sr:match:1", "market": None,
                        "outcome": None, "odds": None},
                       {"eventId": "sr:match:2", "market": None,
                        "outcome": None, "odds": None}]},
            committed_at="2026-12-10T04:00:00+00:00",
            env={"GOAT_BUNDLE_LEDGER": "on"},
            earliest_kickoff="2026-12-10 20:00:00+01:00")
        # Lane 269: a passed board also carries the fresh
        # manifest run_checklist.py writes beside the checklist.
        write_fresh_manifest(self.run)
        open(os.path.join(self.run, "report.html"), "w").write("<html/>\n")
        open(os.path.join(self.run, f"all_fixtures_{DATE}.html"), "w").write("<html/>\n")

    def args(self, *extra):
        return ["--run-dir", self.run, "--crons-dir", self.crons, *extra]

    def test_creates_both_jobs_with_correct_ids_and_body(self):
        self.assertEqual(cw.main(self.args()), 0)
        board = os.path.join(self.crons, f"goat-board-whatsapp-{DATE}"
                             "__runonce@2026-12-10T06:10:00.md")
        fx = os.path.join(self.crons, f"goat-all-fixtures-whatsapp-{DATE}"
                          "__runonce@2026-12-10T07:15:00.md")
        self.assertTrue(os.path.exists(board))
        self.assertTrue(os.path.exists(fx))
        text = open(board, encoding="utf-8").read()
        self.assertIn(f"id: goat-board-whatsapp-{DATE}", text)
        self.assertIn("chat_id: 63900d8c-9e95-41f7-9cae-791f1141a763", text)
        # 17 Dec 2026: delivery text is structured data in specs.
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        text = specs["jobs"][0]["delivery_text"]
        # Test-change-reason (lane 119): WhatsApp delivery text
        # cleans whole at the producer, so the banned dash
        # prints as a plain hyphen and the expected goals slip
        # name prints in full words. Exact codes and load
        # links below stay byte for byte.
        self.assertIn("Board for Thursday 10 Dec - 3 fixtures, 2 selections, 1 no-bets.", text)
        self.assertIn("- 3 odds: SportyBet code: J01G9U - Load: https://www.sportybet.com/ng/?shareCode=J01G9U - 5 legs @2.42", text)
        self.assertIn("- 100 odds: SportyBet code: TH43UT - Load: https://www.sportybet.com/ng/?shareCode=TH43UT - 11 legs @56.99", text)
        self.assertIn("- expected goals 10: unbooked - no code (booking failed, not retried)", text)
        self.assertIn("Do not include the Feeling Lucky code",
                      specs["jobs"][0]["body"])
        self.assertIn("G.O.A.T. All Fixtures - Thursday - 10-12-2026.html",
                      specs["jobs"][1]["attachment_path"])
        self.assertIn("G.O.A.T. Punter Report - Thursday - 10-12-2026.html",
                      specs["jobs"][0]["attachment_path"])
        self.assertNotIn("/report.html", text)

    def test_corrected_board_text_supersedes_withheld(self):
        self.assertEqual(cw.main(self.args("--corrected")), 0)
        board = os.path.join(self.crons, f"goat-board-whatsapp-{DATE}"
                             "__runonce@2026-12-10T06:10:00.md")
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        text = specs["jobs"][0]["delivery_text"]
        self.assertIn("Corrected board for Thursday 10 Dec", text)
        self.assertIn("supersedes the WITHHELD page", text)

    def test_refuses_to_overwrite_existing_job(self):
        self.assertEqual(cw.main(self.args()), 0)
        board = os.path.join(self.crons, f"goat-board-whatsapp-{DATE}"
                             "__runonce@2026-12-10T06:10:00.md")
        before = open(board, encoding="utf-8").read()
        self.assertEqual(cw.main(self.args()), 1)
        self.assertEqual(before, open(board, encoding="utf-8").read())

    def test_force_overwrites_unfired_job(self):
        self.assertEqual(cw.main(self.args()), 0)
        self.assertEqual(cw.main(self.args("--force", "--corrected")), 0)
        board = os.path.join(self.crons, f"goat-board-whatsapp-{DATE}"
                             "__runonce@2026-12-10T06:10:00.md")
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        self.assertIn("Corrected board", specs["jobs"][0]["delivery_text"])

    def test_missing_fixtures_file_partial_exit_2(self):
        os.unlink(os.path.join(self.run, f"all_fixtures_{DATE}.html"))
        self.assertEqual(cw.main(self.args()), 2)
        board = os.path.join(self.crons, f"goat-board-whatsapp-{DATE}"
                             "__runonce@2026-12-10T06:10:00.md")
        fx = os.path.join(self.crons, f"goat-all-fixtures-whatsapp-{DATE}"
                          "__runonce@2026-12-10T07:15:00.md")
        self.assertTrue(os.path.exists(board))
        self.assertFalse(os.path.exists(fx))
        # Re-running once the file lands creates just the missing job.
        open(os.path.join(self.run, f"all_fixtures_{DATE}.html"), "w").write("<html/>\n")
        self.assertEqual(cw.main(self.args("--force")), 0)
        self.assertTrue(os.path.exists(fx))

    def test_verify_only(self):
        self.assertEqual(cw.main(self.args("--verify-only")), 1)
        self.assertEqual(cw.main(self.args()), 0)
        self.assertEqual(cw.main(self.args("--verify-only")), 0)

    def test_missing_codes_json_fails_without_creating_jobs(self):
        os.unlink(os.path.join(self.run, "codes.json"))
        self.assertEqual(cw.main(self.args()), 1)
        self.assertEqual(os.listdir(self.crons), [])


if __name__ == "__main__":
    unittest.main()


class F354DeliveryRegistration(JobsCase):
    """F-354 (13 Dec 2026): job files written to crons/runonce/ are NOT
    registered with the scheduler (read-only copies); the 06:10/07:15
    WhatsApp jobs never fired. Also snake_case slip categories vs
    display-name codes keys duplicated every slip line, and no
    main_chat package was written, failing the deliver stage."""

    def _snake_case_codes(self):
        with open(os.path.join(self.run, "codes.json"), "w") as f:
            json.dump({"date": DATE,
                       "codes": {"3 odds": "J01G9U", "100 odds": "TH43UT",
                                 "xG 10": ""},
                       "slips": [{"category": "three_odds",
                                  "display_name": "3 odds",
                                  "code": "J01G9U", "status": "booked",
                                  "legs": 5, "combined_odds": 2.42},
                                 {"category": "hundred_odds",
                                  "display_name": "100 odds",
                                  "code": "TH43UT", "status": "booked",
                                  "legs": 11, "combined_odds": 56.99}]}, f)

    def test_snake_case_categories_do_not_duplicate_slip_lines(self):
        self._snake_case_codes()
        lines = cw.slip_lines(self.run, DATE)
        self.assertEqual(lines.count("- 3 odds: SportyBet code: J01G9U - Load: https://www.sportybet.com/ng/?shareCode=J01G9U - 5 legs @2.42"), 1)
        self.assertFalse(any("? legs" in ln for ln in lines), lines)
        self.assertTrue(any(ln.startswith("- xG 10:") for ln in lines))

    def test_main_chat_package_and_job_specs_written(self):
        self.assertEqual(cw.main(self.args()), 0)
        pkg = os.path.join(self.run, "main_chat_board_delivery.txt")
        self.assertTrue(os.path.exists(pkg))
        text = open(pkg, encoding="utf-8").read()
        self.assertIn("J01G9U", text)
        self.assertIn("G.O.A.T. Punter Report - Thursday - 10-12-2026.html", text)
        self.assertNotIn("/report.html", text)
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        ids = [s["id"] for s in specs["jobs"]]
        self.assertEqual(ids, [f"goat-board-whatsapp-{DATE}",
                               f"goat-all-fixtures-whatsapp-{DATE}"])
        for s in specs["jobs"]:
            self.assertEqual(s["delivery_chat_id"],
                             "63900d8c-9e95-41f7-9cae-791f1141a763")
            self.assertIn("body", s)
        self.assertFalse(specs["registered"])

    def test_specs_delivery_text_is_structured_data_not_instructions(self):
        # 17 Dec 2026: specs mixed imperative instructions with the
        # delivery text, so reading the file tripped a safety check
        # and delayed delivery. Delivery text, attachment and ledger
        # fields are pure data; the cron body only references them.
        self.assertEqual(cw.main(self.args()), 0)
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        board, fx = specs["jobs"]
        self.assertIn("J01G9U", board["delivery_text"])
        self.assertTrue(board["attachment_path"].endswith(
            "G.O.A.T. Punter Report - Thursday - 10-12-2026.html"))
        self.assertEqual(board["ledger"]["artifact"], "whatsapp_board")
        self.assertEqual(board["ledger"]["run_date"], DATE)
        self.assertIn("all-fixtures file", fx["delivery_text"])
        self.assertEqual(fx["ledger"]["artifact"], "all_fixtures")
        for s in specs["jobs"]:
            self.assertNotIn("Send exactly this text", s["body"])
            self.assertNotIn("J01G9U", s["body"])
            self.assertIn("delivery_text", s["body"])
            self.assertIn("record-delivery", s["body"])
        self.assertNotIn("Register each job", specs["note"])


class TimingGuard(JobsCase):
    """Slice E2 (19 Dec 2026): a job firing before the pipeline
    finishes must not send a premature missing line. Board waits
    until 07:05 WAT, all-fixtures until 07:30 WAT, rechecking every
    5 minutes; a withheld notice always sends at once."""

    def _bodies(self):
        self.assertEqual(cw.main(self.args()), 0)
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        return specs["jobs"][0]["body"], specs["jobs"][1]["body"]

    def test_board_body_waits_until_0705_rechecking(self):
        board, _fx = self._bodies()
        self.assertIn("07:05", board)
        self.assertIn("Africa/Lagos", board)
        self.assertIn("every 5 minutes", board)
        self.assertIn("Do not send a missing", board)
        self.assertIn("before 2026-12-10T07:05:00", board)

    def test_fixtures_body_waits_until_0730_rechecking(self):
        _board, fx = self._bodies()
        self.assertIn("07:30", fx)
        self.assertIn("Africa/Lagos", fx)
        self.assertIn("every 5 minutes", fx)
        self.assertIn("Do not send a missing", fx)
        self.assertIn("before 2026-12-10T07:30:00", fx)
        self.assertNotIn("07:05", fx)

    def test_withheld_sends_at_once_in_both_bodies(self):
        board, fx = self._bodies()
        for body in (board, fx):
            self.assertIn("withheld.html", body)
            self.assertIn(f"withheld_{DATE}.json", body)
            self.assertIn(f"all_fixtures_withheld_{DATE}.txt", body)
            self.assertIn("send the withheld notice at once", body)

    def test_feeling_lucky_body_has_no_timing_guard(self):
        body = cw.build_feeling_lucky_body(self.run, DATE)
        self.assertNotIn("Timing guard", body)


class VerifyJobsContent(JobsCase):
    """Lane 4524: verify_jobs reads content, not just filenames.

    An empty file with the right name passed the wa-deliver check
    before this slice. Each test breaks one named fact and expects
    that job, and only that job, to read not ready.
    """

    def _paths(self):
        board = os.path.join(
            self.crons,
            f"goat-board-whatsapp-{DATE}__runonce@2026-12-10T06:10:00.md")
        fx = os.path.join(
            self.crons,
            f"goat-all-fixtures-whatsapp-{DATE}"
            "__runonce@2026-12-10T07:15:00.md")
        return board, fx

    def _verify(self):
        return cw.verify_jobs(self.crons, DATE, run_dir=self.run)

    def test_empty_files_with_right_names_fail(self):
        board, fx = self._paths()
        open(board, "w").close()
        open(fx, "w").close()
        self.assertEqual(self._verify(), (False, False))
        self.assertEqual(cw.main(self.args("--verify-only")), 1)

    def test_created_jobs_verify_by_content(self):
        self.assertEqual(cw.main(self.args()), 0)
        self.assertEqual(self._verify(), (True, True))
        self.assertEqual(cw.main(self.args("--verify-only")), 0)

    def test_wrong_chat_id_fails_board_only(self):
        self.assertEqual(cw.main(self.args()), 0)
        board, _fx = self._paths()
        text = open(board, encoding="utf-8").read()
        with open(board, "w", encoding="utf-8") as f:
            f.write(text.replace(cw.WHATSAPP_CHAT_ID,
                                 "00000000-0000-4000-8000-000000000000"))
        self.assertEqual(self._verify(), (False, True))

    def test_disabled_job_fails(self):
        self.assertEqual(cw.main(self.args()), 0)
        _board, fx = self._paths()
        text = open(fx, encoding="utf-8").read()
        with open(fx, "w", encoding="utf-8") as f:
            f.write(text.replace("enabled: true", "enabled: false"))
        self.assertEqual(self._verify(), (True, False))

    def test_past_fire_time_fails_both(self):
        self.assertEqual(cw.main(self.args()), 0)
        from datetime import datetime
        cw._now_lagos = lambda: datetime(2026, 12, 10, 8, 0, 0)
        self.assertEqual(self._verify(), (False, False))

    def test_missing_board_code_in_specs_fails_board(self):
        self.assertEqual(cw.main(self.args()), 0)
        specs_path = os.path.join(self.run, "whatsapp_job_specs.json")
        specs = json.load(open(specs_path, encoding="utf-8"))
        specs["jobs"][0]["delivery_text"] = specs["jobs"][0][
            "delivery_text"].replace("J01G9U", "XXXXXX")
        with open(specs_path, "w", encoding="utf-8") as f:
            json.dump(specs, f)
        self.assertEqual(self._verify(), (False, True))

    def test_duplicate_board_file_fails_board(self):
        self.assertEqual(cw.main(self.args()), 0)
        board, _fx = self._paths()
        later = board.replace("T06:10:00", "T06:20:00")
        shutil.copyfile(board, later)
        self.assertEqual(self._verify(), (False, True))

    def test_symlinked_job_file_fails(self):
        self.assertEqual(cw.main(self.args()), 0)
        board, fx = self._paths()
        os.unlink(fx)
        os.symlink(board, fx)
        self.assertEqual(self._verify(), (True, False))


class ExclusiveTempWriters(unittest.TestCase):
    """Lane 4539: a planted hardlink or symlink at the old fixed
    .tmp name must never be written through."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.outside = os.path.join(self.tmp, "outside.txt")
        with open(self.outside, "w", encoding="utf-8") as f:
            f.write("outside original\n")

    def _outside_intact(self):
        with open(self.outside, encoding="utf-8") as f:
            self.assertEqual(f.read(), "outside original\n")

    def test_write_job_planted_tmp_hardlink_not_written_through(self):
        crons = os.path.join(self.tmp, "crons")
        os.makedirs(crons)
        path = cw.job_file(crons, "goat-board-whatsapp-2026-12-10",
                           "2026-12-10T06:10:00")
        os.link(self.outside, path + ".tmp")
        cw.write_job(crons, "goat-board-whatsapp-2026-12-10",
                     "2026-12-10T06:10:00", "Board", "body text", False)
        self._outside_intact()
        with open(path, encoding="utf-8") as f:
            self.assertIn("body text", f.read())

    def test_write_job_planted_tmp_symlink_not_written_through(self):
        crons = os.path.join(self.tmp, "crons")
        os.makedirs(crons)
        path = cw.job_file(crons, "goat-board-whatsapp-2026-12-10",
                           "2026-12-10T06:10:00")
        os.symlink(self.outside, path + ".tmp")
        cw.write_job(crons, "goat-board-whatsapp-2026-12-10",
                     "2026-12-10T06:10:00", "Board", "body text", False)
        self._outside_intact()
        self.assertFalse(os.path.islink(path))

    def test_write_job_specs_planted_tmp_hardlink_not_written_through(self):
        run = os.path.join(self.tmp, "run")
        os.makedirs(run)
        os.link(self.outside,
                os.path.join(run, "whatsapp_job_specs.json.tmp"))
        cw.write_job_specs(run, DATE, [{"id": "job-1"}])
        self._outside_intact()
        with open(os.path.join(run, "whatsapp_job_specs.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(doc["jobs"], [{"id": "job-1"}])

    def test_write_job_preserves_existing_mode(self):
        crons = os.path.join(self.tmp, "crons")
        os.makedirs(crons)
        path = cw.job_file(crons, "goat-board-whatsapp-2026-12-10",
                           "2026-12-10T06:10:00")
        with open(path, "w", encoding="utf-8") as f:
            f.write("old\n")
        os.chmod(path, 0o640)
        cw.write_job(crons, "goat-board-whatsapp-2026-12-10",
                     "2026-12-10T06:10:00", "Board", "body text", True)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o640)

    def test_no_fixed_tmp_writer_remains_in_module(self):
        src = open(os.path.join(FILES, "create_whatsapp_jobs.py"),
                   encoding="utf-8").read()
        self.assertNotIn('+ ".tmp"', src)
        self.assertNotIn("path + '.tmp'", src)
