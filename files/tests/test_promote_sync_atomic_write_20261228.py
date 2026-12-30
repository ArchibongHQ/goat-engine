"""Lane 4513: promote_sync atomic_write must not follow planted links.

Lane 4458 hole 8: the dated run-archive script wrote to a fixed
path plus .tmp name with plain open, so a planted hardlink or symlink
at that name truncated the outside file before the replace. The fix
is the lane 4483 shape: exclusive mkstemp temp in the target folder
plus os.replace, existing permission bits preserved.
"""
import importlib.util
import json
import os
import stat
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, "..", "run-archive", "promote_sync.py")


def load_module():
    spec = importlib.util.spec_from_file_location("promote_sync", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PromoteSyncAtomicWriteTest(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = self.tmp.name
        self.target = os.path.join(self.folder, "early_verdicts.json")
        self.outside = os.path.join(self.folder, "outside.txt")
        with open(self.outside, "w", encoding="utf-8") as f:
            f.write("outside bytes stay")

    def outside_bytes(self):
        with open(self.outside, encoding="utf-8") as f:
            return f.read()

    def test_planted_hardlink_at_tmp_name_outside_untouched(self):
        os.link(self.outside, self.target + ".tmp")
        self.mod.atomic_write(self.target, {"verdicts": []})
        self.assertEqual(self.outside_bytes(), "outside bytes stay")
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"verdicts": []})

    def test_planted_symlink_at_target_outside_untouched(self):
        os.symlink(self.outside, self.target)
        self.mod.atomic_write(self.target, {"slips": []})
        self.assertEqual(self.outside_bytes(), "outside bytes stay")
        self.assertFalse(os.path.islink(self.target))
        with open(self.target, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"slips": []})

    def test_lawful_write_exact_bytes_and_mode_preserved(self):
        with open(self.target, "w", encoding="utf-8") as f:
            f.write("old")
        os.chmod(self.target, 0o640)
        self.mod.atomic_write(self.target, {"name": "caf\u00e9"})
        with open(self.target, "rb") as f:
            data = f.read()
        expected = json.dumps(
            {"name": "caf\u00e9"}, ensure_ascii=False, indent=1
        ).encode("utf-8")
        self.assertEqual(data, expected)
        self.assertEqual(stat.S_IMODE(os.stat(self.target).st_mode), 0o640)
        leftovers = [n for n in os.listdir(self.folder)
                     if n not in ("early_verdicts.json", "outside.txt")]
        self.assertEqual(leftovers, [])

    def test_no_fixed_tmp_open_in_source(self):
        with open(MODULE, encoding="utf-8") as f:
            source = f.read()
        self.assertNotIn('path + ".tmp"', source)
        self.assertIn("mkstemp", source)


if __name__ == "__main__":
    unittest.main()
