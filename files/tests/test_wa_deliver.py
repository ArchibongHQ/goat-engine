"""Tests for the wa-deliver checklist item (standing fix, 9 Dec 2026:
the corrected board reached Telegram + main chat but never WhatsApp
because the recovery path had no WhatsApp step).

Reuses the minimal-board harness from test_run_checklist.py. The
runonce directory under check is GOAT_WA_CRONS_DIR — a temp dir — so
no test touches the live crons directory or the live 2026-12-10 jobs.
"""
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

from tests.test_run_checklist import ChecklistCase  # noqa: E402


class WaDeliverCase(ChecklistCase):
    def setUp(self):
        super().setUp()
        self.crons = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.crons, ignore_errors=True)
        self._old_env = os.environ.get("GOAT_WA_CRONS_DIR")
        os.environ["GOAT_WA_CRONS_DIR"] = self.crons
        self.run_date = os.path.basename(self.dir)

    def tearDown(self):
        if self._old_env is None:
            os.environ.pop("GOAT_WA_CRONS_DIR", None)
        else:
            os.environ["GOAT_WA_CRONS_DIR"] = self._old_env

    def _job(self, kind):
        name = (f"goat-{kind}-whatsapp-{self.run_date}"
                f"__runonce@2026-12-10T06:10:00.md")
        with open(os.path.join(self.crons, name), "w", encoding="utf-8") as f:
            f.write(f"---\nid: goat-{kind}-whatsapp-{self.run_date}\n---\n")
        return name

    def test_pending_before_delivery(self):
        _, items = self.check()
        self.assertEqual(items["wa-deliver"]["status"], "PENDING")

    def test_close_without_jobs_fails_naming_missing(self):
        _, items = self.check(extra=["--delivered", "delivered in chat"])
        wa = items["wa-deliver"]
        self.assertEqual(wa["status"], "FAIL")
        self.assertIn("board", wa["evidence"])
        self.assertIn("all-fixtures", wa["evidence"])

    def test_close_with_both_jobs_passes(self):
        self._job("board")
        self._job("all-fixtures")
        _, items = self.check(extra=["--delivered", "delivered in chat"])
        self.assertEqual(items["wa-deliver"]["status"], "PASS")

    def test_close_with_only_board_job_fails_naming_fixtures(self):
        self._job("board")
        _, items = self.check(extra=["--delivered", "delivered in chat"])
        wa = items["wa-deliver"]
        self.assertEqual(wa["status"], "FAIL")
        self.assertIn("all-fixtures", wa["evidence"])

    def test_final_exempts_pending_wa_deliver(self):
        """--final exits 0 on an otherwise-clean board whose only
        blocking PENDINGs are rep-deliver and wa-deliver (both PENDING
        by design at checklist time)."""
        self.booking = self.booking_for([self.vs[0]])
        self.codes = self.codes_for()
        # Test-change-reason: checklist final gate (18 Dec 2026)
        # blocks --final on any non-blocking FAIL except the
        # all-fixtures file, unless a ship-with-fail reason is
        # recorded. This test pins the pending-delivery exemption
        # on an otherwise-clean board, so supply the xG join and
        # scored-share census the minimal harness omits.
        with open(os.path.join(self.dir, "xg_join_2026-12-02.json"),
                  "w") as f:
            json.dump({"date": "2026-12-02", "status": "ok",
                       "freshness": {"failures": []},
                       "coverage": {"verdicts": 1,
                                    "verdicts_with_xg": 1,
                                    "selections": 1,
                                    "selections_with_xg": 1,
                                    "teams_with_rows": 2,
                                    "teams_requested": 2}}, f)
        with open(os.path.join(self.dir, "scored_share.json"), "w") as f:
            json.dump({"markets_scored": 10, "markets_offered": 10,
                       "markets_logged_only": 0, "scored_share": 1.0,
                       "floor": 0.95, "fixtures_analysed": 1,
                       "residue": []}, f)
        with open(os.path.join(self.dir, "verifier_result.json"), "w") as f:
            json.dump({"verdict": "PASS",
                       "legs": [{"eventId": "sr:match:100"}],
                       "summary": {"swaps": 0}}, f)
        code, items = self.check(extra=["--verifier", "verifier_result.json",
                                        "--final"])
        blocking_pending = sorted(i for i, x in items.items()
                                  if x["blocking"] and x["status"] == "PENDING")
        self.assertEqual(blocking_pending, ["rep-deliver", "wa-deliver"])
        self.assertEqual(items["acq-xg-fresh"]["status"], "PASS")
        self.assertEqual(items["an-scored-share"]["status"], "PASS")
        # Only the exempt all-fixtures and bundle-publish FAILs may
        # remain: both ship disclosed and non-blocking, never PASS.
        self.assertEqual(
            [i for i, x in items.items()
             if x["status"] == "FAIL"
             and i not in ("rep-fixtures", "bundle-publish")], [])
        self.assertEqual(items["bundle-publish"]["status"], "FAIL")
        self.assertFalse(items["bundle-publish"]["blocking"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
