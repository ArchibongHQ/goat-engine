"""Incremental history loader: unchanged sections skip, failures retry.

17 Dec 2026: three full reloads were killed at 104, 60 and 92 minutes.
Every run redid every day, 364 backfill dates and the external lakes,
so a kill near the end lost the whole run's progress. Sections must
commit with a fingerprint of their inputs and skip while unchanged.
A failed section records nothing, so guards such as the verdicts
shrink refusal still fire on the next run.
"""
import os
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "karpathy-loop", "c-database"))
import load_goat_history as loader


class TestIncrementalSections(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        with open(loader.SCHEMA_PATH, encoding="utf-8") as f:
            self.con.executescript(f.read())
        self.cur = self.con.cursor()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "input.json")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{}")
        os.environ.pop("GOAT_LOADER_FULL", None)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("GOAT_LOADER_FULL", None)

    def test_unchanged_section_skips_second_time(self):
        calls = []
        work = lambda: calls.append(1)
        self.assertTrue(loader.run_section(
            self.con, self.cur, "day:2026-12-01", [self.path], work))
        self.assertFalse(loader.run_section(
            self.con, self.cur, "day:2026-12-01", [self.path], work))
        self.assertEqual(len(calls), 1)

    def test_changed_input_reruns(self):
        calls = []
        work = lambda: calls.append(1)
        loader.run_section(self.con, self.cur, "day:x", [self.path], work)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(" ")
        self.assertTrue(loader.run_section(
            self.con, self.cur, "day:x", [self.path], work))
        self.assertEqual(len(calls), 2)

    def test_failed_section_records_nothing_and_retries(self):
        def boom():
            self.cur.execute(
                "INSERT INTO ingest_log (loaded_at, source) VALUES ('t','x')")
            raise RuntimeError("shrink refused")
        with self.assertRaises(RuntimeError):
            loader.run_section(self.con, self.cur, "day:y", [self.path], boom)
        n = self.cur.execute("SELECT COUNT(*) FROM ingest_log").fetchone()[0]
        self.assertEqual(n, 0, "failed section must roll back")
        calls = []
        self.assertTrue(loader.run_section(
            self.con, self.cur, "day:y", [self.path], lambda: calls.append(1)))
        self.assertEqual(len(calls), 1)

    def test_full_env_forces_rerun(self):
        calls = []
        work = lambda: calls.append(1)
        loader.run_section(self.con, self.cur, "day:z", [self.path], work)
        os.environ["GOAT_LOADER_FULL"] = "1"
        self.assertTrue(loader.run_section(
            self.con, self.cur, "day:z", [self.path], work))
        self.assertEqual(len(calls), 2)

    def test_small_file_content_change_with_preserved_stat_reruns(self):
        calls = []
        work = lambda: calls.append(1)
        loader.run_section(self.con, self.cur, "day:p", [self.path], work)
        st = os.stat(self.path)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("[]")  # same size, different content
        os.utime(self.path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertTrue(loader.run_section(
            self.con, self.cur, "day:p", [self.path], work))
        self.assertEqual(len(calls), 2)

    def test_symlinked_subdir_inputs_are_fingerprinted(self):
        real = os.path.join(self.tmp.name, "real")
        os.makedirs(real)
        inner = os.path.join(real, "a.csv")
        with open(inner, "w", encoding="utf-8") as f:
            f.write("x")
        tree = os.path.join(self.tmp.name, "tree")
        os.makedirs(tree)
        os.symlink(real, os.path.join(tree, "season"))
        calls = []
        work = lambda: calls.append(1)
        loader.run_section(self.con, self.cur, "external:t", [tree], work)
        with open(inner, "a", encoding="utf-8") as f:
            f.write("y")
        self.assertTrue(loader.run_section(
            self.con, self.cur, "external:t", [tree], work))
        self.assertEqual(len(calls), 2)

    def test_backfill_inputs_include_day_results_and_fixtures(self):
        # load_backfill fills HT scores into daily rows, so a day reload
        # must invalidate the backfill section or the fill is lost.
        paths = loader._backfill_input_paths()
        for day in loader.RUN_DAYS:
            self.assertIn(os.path.join(loader.RUNS, day, "results.json"), paths)
            self.assertIn(os.path.join(loader.RUNS, day, "fixtures.json"), paths)
        self.assertIn(loader.BACKFILL_RAW, paths)

    def test_missing_input_appearing_reruns(self):
        missing = os.path.join(self.tmp.name, "later.json")
        calls = []
        work = lambda: calls.append(1)
        loader.run_section(self.con, self.cur, "day:m", [missing], work)
        with open(missing, "w", encoding="utf-8") as f:
            f.write("{}")
        self.assertTrue(loader.run_section(
            self.con, self.cur, "day:m", [missing], work))
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
