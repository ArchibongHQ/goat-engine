"""Acceptance failures of 23 Dec 2026, root causes pinned.

The morning acceptance run failed three steps at once:

- checklist-final died ENOSPC copying the whole run folder (about
  940 MB) into the 512 MB system temp, because the temp pre-flight
  only demanded a flat 400 MB free. The demand must cover the actual
  copy: run folder size plus headroom.
- mutant-red could not build its mutant: no Draw No Bet selection sat
  in a slip that morning, and the builder only looked in slips. The
  validator only FAILs an in-slip R25 edge error (out of slip it
  WARNs), so the mutant must place its Draw No Bet leg into the mutant
  slips copy when the board has none in a slip. It must also mutate
  ev_value, the field the validator checks since the basis change,
  not only the older raw_edge field.
- checklist-final printed only status counts, so the one failing item
  in the temp copy was invisible. The step must name every FAIL and
  PENDING item with its evidence.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import acceptance  # noqa: E402


class _Usage:
    def __init__(self, free_mb):
        self.free = free_mb * 1024 * 1024


def _dnb(event_id):
    # p_win 0.50, p_draw 0.25, odds 2.20: fair 1.50, EV edge +35.0,
    # banned not-lose edge +65.0. The gap is wide, so a correct mutant
    # is far outside the validator tolerance.
    return {
        "eventId": event_id, "verdict": "SELECTION",
        "home": "Home", "away": "Away", "market": "Draw No Bet",
        "market_family": "draw_no_bet", "outcome": "Home",
        "p_win": 0.50, "p_draw": 0.25, "odds": 2.20,
        "raw_edge": 35.0, "ev_value": 35.0,
    }


def _over(event_id):
    return {
        "eventId": event_id, "verdict": "SELECTION",
        "home": "Home", "away": "Away", "market": "Over/Under",
        "market_family": "totals", "outcome": "Over 2.5", "odds": 1.90,
    }


def _write_board(td, verdicts, legs):
    vp = os.path.join(td, "verdicts.json")
    sp = os.path.join(td, "slips.json")
    with open(vp, "w", encoding="utf-8") as f:
        json.dump(verdicts, f)
    with open(sp, "w", encoding="utf-8") as f:
        json.dump({"slips": [{"name": "test", "legs": legs}]}, f)
    return vp, sp


class TempRootCoversCopyTest(unittest.TestCase):
    def test_roomy_but_too_small_system_temp_falls_back(self):
        # System temp has 491 MB free, above the old flat 400 MB floor,
        # but the run folder copy needs about 600 MB. The old check
        # passed and the copy died mid-write. It must fall back.
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-23")
            os.makedirs(run)
            with open(os.path.join(run, "events.json"), "wb") as f:
                f.truncate(600 * 1024 * 1024)

            def usage(path):
                return _Usage(491 if path == "/tmp" else 50000)

            with mock.patch.object(acceptance.tempfile, "gettempdir",
                                   return_value="/tmp"), \
                    mock.patch.object(acceptance.shutil, "disk_usage",
                                      usage):
                ok, free_mb, root, fell_back = \
                    acceptance.resolve_temp_root(run)
            self.assertTrue(ok)
            self.assertTrue(fell_back)
            self.assertNotEqual(root, "/tmp")

    def test_needed_mb_covers_run_folder(self):
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-23")
            os.makedirs(run)
            with open(os.path.join(run, "events.json"), "wb") as f:
                f.truncate(600 * 1024 * 1024)
            self.assertGreaterEqual(acceptance.temp_needed_mb(run), 600)


class MutantBoardTest(unittest.TestCase):
    def test_no_in_slip_dnb_still_builds_and_enters_mutant_slips(self):
        with tempfile.TemporaryDirectory() as td:
            vp, sp = _write_board(td, [_dnb("e1"), _over("e2")], [])
            out = os.path.join(td, "mutant")
            info = acceptance.build_mutant_board(vp, sp, out)
            self.assertEqual(info["dnb"]["eventId"], "e1")
            self.assertEqual(info["under"]["eventId"], "e2")
            mutant_ids = acceptance.slip_ids(
                os.path.join(out, "slips_mutant.json"))
            self.assertIn("e1", mutant_ids)
            vs = acceptance.load_verdicts(
                os.path.join(out, "verdicts_mutant.json"))
            dnb = [x for x in vs if x["eventId"] == "e1"][0]
            # ev_value is the field the validator checks now. It must
            # carry the banned not-lose edge, far from the true EV edge.
            self.assertAlmostEqual(dnb["ev_value"], 65.0, places=1)
            self.assertAlmostEqual(dnb["raw_edge"], 65.0, places=1)
            under = [x for x in vs if x["eventId"] == "e2"][0]
            self.assertEqual(under["outcome"], "Under 2.5")

    def test_in_slip_dnb_mutates_ev_value_not_only_raw_edge(self):
        with tempfile.TemporaryDirectory() as td:
            vp, sp = _write_board(
                td, [_dnb("e1"), _over("e2")],
                [{"eventId": "e1"}, {"eventId": "e2"}])
            out = os.path.join(td, "mutant")
            acceptance.build_mutant_board(vp, sp, out)
            vs = acceptance.load_verdicts(
                os.path.join(out, "verdicts_mutant.json"))
            dnb = [x for x in vs if x["eventId"] == "e1"][0]
            self.assertAlmostEqual(dnb["ev_value"], 65.0, places=1)

    def test_weak_not_lose_gap_still_kills(self):
        # Low draw chance: not-lose edge sits close to the EV edge, so
        # the old builder skipped the only Draw No Bet selection and
        # failed construction. The mutant edge must still land far
        # outside the validator tolerance.
        weak = _dnb("e1")
        weak.update({"p_win": 0.78, "p_draw": 0.14, "odds": 1.02,
                     "raw_edge": -6.7, "ev_value": -6.7})
        with tempfile.TemporaryDirectory() as td:
            vp, sp = _write_board(
                td, [weak, _over("e2")],
                [{"eventId": "e1"}, {"eventId": "e2"}])
            out = os.path.join(td, "mutant")
            acceptance.build_mutant_board(vp, sp, out)
            vs = acceptance.load_verdicts(
                os.path.join(out, "verdicts_mutant.json"))
            dnb = [x for x in vs if x["eventId"] == "e1"][0]
            self.assertGreater(abs(dnb["ev_value"] - (-6.7)), 5)


class ChecklistEvidenceTest(unittest.TestCase):
    def test_fail_and_pending_items_are_named(self):
        items = [
            {"id": "a-ok", "status": "PASS", "evidence": "fine"},
            {"id": "wa-deliver", "status": "FAIL",
             "evidence": "jobs missing"},
            {"id": "rep-deliver", "status": "PENDING",
             "evidence": "confirmed on delivery"},
        ]
        lines = acceptance.checklist_problem_lines(items)
        text = "\n".join(lines)
        self.assertIn("wa-deliver", text)
        self.assertIn("jobs missing", text)
        self.assertIn("rep-deliver", text)
        self.assertNotIn("a-ok", text)


class SuiteLoadWaitTest(unittest.TestCase):
    def test_waits_for_quiet_box_then_starts(self):
        loads = iter([12.0, 9.5, 4.0])
        clock = [0.0]
        ok, load = acceptance.wait_for_load(
            max_load=8.0, timeout_s=300,
            read_load=lambda: next(loads),
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
            now=lambda: clock[0])
        self.assertTrue(ok)
        self.assertEqual(load, 4.0)

    def test_busy_box_fails_closed_without_starting(self):
        clock = [0.0]
        ok, load = acceptance.wait_for_load(
            max_load=8.0, timeout_s=60,
            read_load=lambda: 12.0,
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
            now=lambda: clock[0])
        self.assertFalse(ok)
        self.assertEqual(load, 12.0)


class CopyRunFolderTest(unittest.TestCase):
    def test_vanished_file_skipped_and_mtime_preserved(self):
        # The run folder is live while acceptance copies it. A file
        # renamed away mid-copy must not kill the checklist step, and
        # copied files must keep their times: the checklist binds
        # WhatsApp jobs to the codes file time, so a fresh copy time
        # makes real jobs look stale.
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "2026-12-23")
            dst = os.path.join(td, "copy", "2026-12-23")
            os.makedirs(src)
            codes = os.path.join(src, "codes.json")
            with open(codes, "w", encoding="utf-8") as f:
                f.write("{}")
            old = 1700000000
            os.utime(codes, (old, old))
            os.symlink(os.path.join(src, "gone.json"),
                       os.path.join(src, "early_slips.json"))
            skipped = acceptance.copy_run_folder(src, dst)
            self.assertTrue(os.path.exists(os.path.join(dst, "codes.json")))
            self.assertEqual(
                int(os.path.getmtime(os.path.join(dst, "codes.json"))), old)
            self.assertTrue(any("early_slips" in s for s in skipped))


class ChecklistWiringTest(unittest.TestCase):
    def test_verifier_and_delivered_evidence_are_passed(self):
        # Live proof 23 Dec 2026: the temp checklist failed
        # an-verifier because acceptance never passed --verifier,
        # while the real folder checklist passed with it. Acceptance
        # must mirror the real final invocation.
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-23")
            os.makedirs(run)
            with open(os.path.join(
                    run, "verifier_result_2026-12-23.json"), "w") as f:
                f.write("{}")
            with open(os.path.join(run, "checklist.json"), "w") as f:
                json.dump({"items": [
                    {"id": "rep-deliver", "status": "PASS",
                     "evidence": "Telegram messages 189 190 191"}]}, f)
            args = acceptance.checklist_extra_args(run, "2026-12-23")
            self.assertIn("--verifier", args)
            self.assertIn("verifier_result_2026-12-23.json", args)
            self.assertIn("--delivered", args)
            self.assertIn("Telegram messages 189 190 191", args)

    def test_no_verifier_file_no_flag(self):
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-23")
            os.makedirs(run)
            self.assertEqual(
                acceptance.checklist_extra_args(run, "2026-12-23"), [])


class SuiteCapTest(unittest.TestCase):
    def test_cap_covers_measured_suite(self):
        # Measured 23 Dec 2026: 7772 tests, 764s in one run, 1017s
        # contended, and a live acceptance timeout at the old 900s
        # cap. The cap must cover the measured suite with headroom,
        # while staying fail-closed.
        self.assertGreaterEqual(acceptance.SUITE_TIMEOUT_S, 1500)


class LiveSyncTestsTest(unittest.TestCase):
    def test_live_sync_carries_tests_and_removes_stale(self):
        # Live proof 23 Dec 2026: acceptance ran the suite in the
        # live files dir, where tests were stale against live code
        # (494 test files against 570 in the repo, 138 failures).
        # Live sync must carry the tests with the code and remove
        # stale test files the repo no longer has.
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        import sync_live_from_repo
        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "repo")
            live = os.path.join(td, "live")
            os.makedirs(os.path.join(repo, "tests", "fixtures"))
            os.makedirs(os.path.join(live, "tests"))
            with open(os.path.join(repo, "tests", "test_new.py"),
                      "w") as f:
                f.write("# new\n")
            with open(os.path.join(repo, "tests", "run_tests.py"),
                      "w") as f:
                f.write("# runner\n")
            with open(os.path.join(repo, "tests", "fixtures", "a.json"),
                      "w") as f:
                f.write("{}")
            with open(os.path.join(live, "tests", "test_stale.py"),
                      "w") as f:
                f.write("# stale\n")
            copied, removed = sync_live_from_repo.sync_tests(repo, live)
            self.assertTrue(os.path.exists(
                os.path.join(live, "tests", "test_new.py")))
            self.assertTrue(os.path.exists(
                os.path.join(live, "tests", "fixtures", "a.json")))
            self.assertFalse(os.path.exists(
                os.path.join(live, "tests", "test_stale.py")))
            self.assertIn("tests/test_stale.py", removed)


class SuiteGateDirTest(unittest.TestCase):
    def test_suite_runs_in_repo_checkout_when_present(self):
        # Live proof 23 Dec 2026: even with tests synced, the live
        # files dir holds stale non-manifest code (328 Python files
        # against 362 in the repo), so the suite there failed 37
        # tests with 69 errors that said nothing about the board.
        # The repo is the source of truth; the suite runs there.
        with tempfile.TemporaryDirectory() as td:
            live = os.path.join(td, "live")
            repo = os.path.join(td, "repo")
            os.makedirs(os.path.join(live, "tests"))
            os.makedirs(os.path.join(repo, "tests"))
            for d in (live, repo):
                with open(os.path.join(d, "tests", "run_tests.py"),
                          "w") as f:
                    f.write("# runner\n")
            with mock.patch.dict(os.environ,
                                 {"GOAT_REPO_FILES_DIR": repo}):
                self.assertEqual(
                    acceptance.suite_gate_dir(live), repo)
            with mock.patch.dict(os.environ,
                                 {"GOAT_REPO_FILES_DIR": live}):
                self.assertEqual(
                    acceptance.suite_gate_dir(live), live)


class StepTimeoutTest(unittest.TestCase):
    def test_checklist_and_validator_caps_cover_load(self):
        # Live proof 23 Dec 2026: checklist counts were 20 PASS,
        # 10 WARN, 3 N/A, but the step timed out at 300s under box
        # load over 12. Caps must cover contended runs and stay
        # fail-closed.
        self.assertGreaterEqual(acceptance.CHECKLIST_TIMEOUT_S, 900)
        self.assertGreaterEqual(acceptance.VALIDATOR_TIMEOUT_S, 600)


class ManifestSyncTest(unittest.TestCase):
    def test_acceptance_is_in_gate_manifest(self):
        # acceptance.py is executed, not imported, so it sat outside
        # the sync manifest and the live copy drifted unseen from the
        # repo (23 Dec 2026). It must sync with the gate set.
        path = os.path.join(os.path.dirname(__file__), "..",
                            "gate_modules_manifest.json")
        with open(path, encoding="utf-8") as f:
            manifest = json.load(f)
        names = list(manifest.get("modules", [])) + list(
            manifest.get("import_closure", []))
        self.assertIn("acceptance.py", names)


if __name__ == "__main__":
    unittest.main()
