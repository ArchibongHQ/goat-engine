"""Fixed temp writer census ratchet tests, lane 4530.

The census freezes every remaining fixed temp writer from lane 4458.
New sites fail by name. Removed sites must shrink the frozen list in
the same change. Synthetic trees prove the detector without touching
the live tree, and one test runs the census over the real files tree.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fixed_temp_census as census_mod


class DetectorTest(unittest.TestCase):
    def test_fixed_suffix_assignment_is_a_site(self):
        self.assertTrue(census_mod.is_fixed_temp_line('tmp = path + ".tmp"'))
        self.assertTrue(census_mod.is_fixed_temp_line(
            'tmp_path = events_path + ".fd_tmp"'))

    def test_unique_names_are_not_sites(self):
        self.assertFalse(census_mod.is_fixed_temp_line(
            'tmp = "%s.tmp.%d" % (path, os.getpid())'))
        self.assertFalse(census_mod.is_fixed_temp_line(
            'fd, tmp = tempfile.mkstemp(suffix=".tmp")'))
        self.assertFalse(census_mod.is_fixed_temp_line(
            'tmp = os.path.join(run_dir, ".promote-%s.tmp" % os.urandom(4).hex())'))

    def test_comments_and_reads_are_not_sites(self):
        self.assertFalse(census_mod.is_fixed_temp_line('# tmp = path + ".tmp"'))
        self.assertFalse(census_mod.is_fixed_temp_line('with open(tmp, "rb") as fh:'))

    def test_synthetic_tree_census_and_exclusions(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "writer.py").write_text('tmp = p + ".tmp"\n', encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_x.py").write_text(
                'tmp = p + ".tmp"\n', encoding="utf-8")
            (root / "oracle_imported").mkdir()
            (root / "oracle_imported" / "supplied.py").write_text(
                'tmp = p + ".tmp"\n', encoding="utf-8")
            (root / "analyse_batch4.py").write_text(
                'tmp = p + ".tmp"\n', encoding="utf-8")
            self.assertEqual(census_mod.census(root), {"writer.py": 1})

    def test_new_site_grows_and_removed_site_shrinks(self):
        grown, shrunk = census_mod.ratchet_diff(
            {"new_writer.py": 1, "arbiter_live.py": 1})
        self.assertEqual(grown, {"new_writer.py": 1})
        self.assertIn("post_delivery_audit.py", shrunk)


class RealTreeTest(unittest.TestCase):
    def test_real_tree_matches_frozen_census(self):
        files_dir = Path(__file__).resolve().parents[1]
        counts = census_mod.census(files_dir)
        grown, shrunk = census_mod.ratchet_diff(counts)
        self.assertEqual(grown, {}, f"new fixed temp writers: {grown}")
        self.assertEqual(
            shrunk, {},
            f"fixed temp writers removed, shrink FROZEN_COUNTS: {shrunk}")
        self.assertEqual(sum(counts.values()), sum(census_mod.FROZEN_COUNTS.values()))


if __name__ == "__main__":
    unittest.main()
