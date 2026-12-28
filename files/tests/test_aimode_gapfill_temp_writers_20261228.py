"""Lane 4602: aimode_gapfill writers must not follow planted links.

Purpose: GapfillCache.save and the main queue writer used fixed
path-plus-.tmp names. A planted hardlink or symlink at that name
truncated an outside file. Both writers now go through an exclusive
mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links. Outputs: assertions on the
outside file, the target bytes and modes, and the census ratchet.
Failure behaviour: any regression fails by name here.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import aimode_gapfill as gapfill
import fixed_temp_census as census


class GapfillTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def plant_hardlink(self, fixed_name):
        outside = self.root / "outside.txt"
        outside.write_text("do not touch", encoding="utf-8")
        os.link(outside, fixed_name)
        return outside

    def test_cache_save_never_writes_through_planted_hardlink(self):
        target = self.root / "cache.json"
        outside = self.plant_hardlink(str(target) + ".tmp")
        cache = gapfill.GapfillCache(str(target))
        cache.entries = {"k": {"status": "accepted"}}
        cache.save()
        self.assertEqual(outside.read_text(encoding="utf-8"), "do not touch")
        self.assertEqual(
            target.read_bytes(),
            json.dumps({"entries": cache.entries},
                       ensure_ascii=False).encode("utf-8"))

    def test_queue_writer_never_writes_through_planted_hardlink(self):
        events = self.root / "events.json"
        events.write_text("[]", encoding="utf-8")
        out = self.root / "queue.json"
        outside = self.plant_hardlink(str(out) + ".tmp")
        rc = gapfill.main(["--events", str(events), "--out", str(out)])
        self.assertEqual(rc, 0)
        self.assertEqual(outside.read_text(encoding="utf-8"), "do not touch")
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["fixtures"], 0)
        self.assertEqual(payload["gaps"], 0)

    def test_symlink_at_target_is_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("do not touch", encoding="utf-8")
        target = self.root / "cache.json"
        os.symlink(outside, target)
        cache = gapfill.GapfillCache(str(self.root / "fresh.json"))
        cache.path = str(target)
        cache.entries = {}
        cache.save()
        self.assertEqual(outside.read_text(encoding="utf-8"), "do not touch")
        self.assertFalse(target.is_symlink())

    def test_mode_preserved_and_new_file_0644(self):
        target = self.root / "cache.json"
        target.write_text("{}", encoding="utf-8")
        os.chmod(target, 0o640)
        cache = gapfill.GapfillCache(str(target))
        cache.entries = {}
        cache.save()
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)
        fresh = self.root / "fresh.json"
        cache2 = gapfill.GapfillCache(str(fresh))
        cache2.entries = {}
        cache2.save()
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o644)

    def test_failure_keeps_old_target_and_leaves_no_temp(self):
        target = self.root / "cache.json"
        target.write_text("old", encoding="utf-8")
        cache = gapfill.GapfillCache(str(target))
        cache.entries = {"bad": object()}
        with self.assertRaises(TypeError):
            cache.save()
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        leftovers = [p.name for p in self.root.iterdir()
                     if p.name != "cache.json"]
        self.assertEqual(leftovers, [])

    def test_census_entry_removed_and_total_93(self):
        self.assertNotIn("aimode_gapfill.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 93)


if __name__ == "__main__":
    unittest.main()
