"""Tests for Batch G + H1 (11 Dec 2026): drift report, scratch
retention list, worktree prune inventory, compression floor/atomicity,
cost not-tracked status, generated docs tables.

Hermetic: tmp dirs and a throwaway git repo; never touches live trees.
Run: python3 -m unittest tests.test_batch_gh_drift_docs -v
"""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import compress_old_runs as cor  # noqa: E402
import drift_report  # noqa: E402
import generate_docs_tables as gdt  # noqa: E402
import run_manifest  # noqa: E402
import scratch_retention_report as srr  # noqa: E402
import worktree_prune_report as wpr  # noqa: E402


class TestDriftReport(unittest.TestCase):
    def test_counts(self):
        with tempfile.TemporaryDirectory() as td:
            live, repo = Path(td) / "live", Path(td) / "repo"
            for root, files in ((live, {"a.py": "1", "b.py": "x",
                                        "only_live.py": "y"}),
                                (repo, {"a.py": "1", "b.py": "z",
                                        "only_repo.py": "w"})):
                root.mkdir()
                for name, text in files.items():
                    (root / name).write_text(text)
            (live / ".env").write_text("secret")
            (live / "x.db").write_text("db")
            result = drift_report.drift(live, repo)
            self.assertEqual(result["identical"], 1)
            self.assertEqual(result["differ"], ["b.py"])
            self.assertEqual(result["only_live"], ["only_live.py"])
            self.assertEqual(result["only_repo"], ["only_repo.py"])
            self.assertEqual(result["drift"], 3)


class TestScratchRetention(unittest.TestCase):
    def test_list_only_old_folders(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old, new = root / "old", root / "new"
            old.mkdir(); new.mkdir()
            (old / "f.txt").write_text("12345")
            past = time.time() - 20 * 86400
            os.utime(old / "f.txt", (past, past))
            os.utime(old, (past, past))
            rows = srr.archive_candidates(root, days=14)
            self.assertEqual([r["name"] for r in rows], ["old"])
            self.assertTrue(old.exists())  # list only, nothing deleted


class TestCompressionFloor(unittest.TestCase):
    def test_today_yesterday_never_eligible(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in ("2026-12-11", "2026-12-10", "2026-12-09",
                         "2026-12-08"):
                (root / name).mkdir()
            got = [d.isoformat() for d, _ in
                   cor.eligible_folders(root, date(2026, 12, 11), 0)]
            self.assertEqual(got, ["2026-12-08", "2026-12-09"])

    def test_cli_rejects_below_floor(self):
        with tempfile.TemporaryDirectory() as td:
            rc = cor.main(["--root", td, "--keep-days", "1", "--dry-run"])
            self.assertEqual(rc, 2)


class TestCostNotTracked(unittest.TestCase):
    def test_absent_cost_is_explicit(self):
        block = run_manifest.build_cost_block(None)
        self.assertEqual(block["status"], "not_tracked")
        self.assertIn("not tracked", block["not_tracked_reason"])

    def test_recorded_cost(self):
        block = run_manifest.build_cost_block(
            {"oddspapi_calls": 3, "oddspapi_calls_month_to_date": 10})
        self.assertEqual(block["status"], "recorded")
        self.assertIsNone(block["not_tracked_reason"])
        self.assertEqual(block["oddspapi"]["status"], "ok")


class TestGeneratedTables(unittest.TestCase):
    def test_register_and_slips_from_code(self):
        whitelist, cut = gdt.family_register()
        self.assertEqual(len(whitelist) + len(cut), 22)
        config = gdt.slip_categories()
        # Audit 18 Dec 2026: 3 new slips take the board to 19
        # approved categories. PR #719 enhanced took it to 21.
        # Test-change-reason: approved P categories (19 Dec 2026)
        # take the board from 21 to 27 approved slips.
        self.assertEqual(len(config["approved_slips"]), 27)
        text = gdt.render(today="2026-12-11")
        self.assertIn("22 keys", text)
        self.assertIn("[20000, 30000)", text)
        self.assertIn("[3, 4)", text)


def _git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git"] + list(args), cwd=cwd, env=env, check=True,
                   capture_output=True, text=True)


class TestWorktreeInventory(unittest.TestCase):
    def test_merged_clean_old_is_candidate_dirty_is_not(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _git(repo, "init", "-b", "main")
            (repo / "a.txt").write_text("a")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")
            _git(repo, "branch", "feat/merged")
            wt = Path(td) / "wt-merged"
            _git(repo, "worktree", "add", str(wt), "feat/merged")
            _git(repo, "branch", "feat/dirty")
            wt2 = Path(td) / "wt-dirty"
            _git(repo, "worktree", "add", str(wt2), "feat/dirty")
            (wt2 / "a.txt").write_text("changed")
            old = time.time() - 3 * 86400
            os.utime(wt, (old, old))
            rows = wpr.inventory(repo, target="main",
                                 now=time.time())
            by_branch = {r["branch"]: r for r in rows}
            # HEAD commit is fresh, so touched_24h keeps it: prove the
            # recency guard, then re-run with now pushed forward.
            self.assertIn("touched <24h",
                          by_branch["feat/merged"]["verdict"])
            rows = wpr.inventory(repo, target="main",
                                 now=time.time() + 2 * 86400)
            by_branch = {r["branch"]: r for r in rows}
            self.assertEqual(by_branch["feat/merged"]["verdict"],
                             "prune_candidate")
            self.assertIn("dirty", by_branch["feat/dirty"]["verdict"])
            self.assertIn("main checkout", by_branch["main"]["verdict"])


if __name__ == "__main__":
    unittest.main()
