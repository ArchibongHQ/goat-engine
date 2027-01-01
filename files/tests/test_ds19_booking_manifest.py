"""Q17 booking manifest and checker wiring, fixtures only.

No network, no live booking, no stakes. Booked legs come from
the booking record shape (codes and booking), not slips.json.
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
import slip_contract as sc  # noqa: E402


def load_booker():
    path = os.path.join(FILES, "book_slips_api.py")
    spec = importlib.util.spec_from_file_location(
        "book_slips_api_ds19", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BSA = load_booker()


def booked_leg(eid, conf, analysed, bound):
    return {"eventId": eid, "match": "A v B",
            "bound_market": "Over/Under",
            "bound_specifier": "1.5", "bound_outcome": "Over 1.5",
            "bound_odds": bound, "analysed_odds": analysed,
            "confidence": conf, "drift_flag": None,
            "kickoff_wat": "2026-12-19 20:00",
            "kickoff_minutes_from_booking": 120}


class TestBookingManifest(unittest.TestCase):
    def test_singles_basket_expands_to_separate_codes(self):
        slip = {"name": "Singles Basket (separate codes)",
                "category": "singles_basket",
                "legs": [{"eventId": str(i), "market": "Over/Under",
                          "specifier": "total=2.5", "outcome": "Over"}
                         for i in range(10)]}
        out = BSA.expand_singles_basket([slip])
        self.assertEqual(len(out), 10)
        self.assertTrue(all(len(s["legs"]) == 1 for s in out))
        self.assertEqual([s["slip_id"] for s in out],
                         [f"singles_basket_{i:02d}"
                          for i in range(1, 11)])
        self.assertTrue(all(s["p_category"] == "P7" for s in out))

    def test_empty_basket_mints_nothing_combined(self):
        out = BSA.expand_singles_basket(
            [{"name": "Singles Basket (separate codes)",
              "category": "singles_basket", "legs": []}])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["legs"], [])

    def test_stamp_prints_bound_odds_figures(self):
        entry = {"category": "top_3_slip_score", "code": "ABC",
                 "requested": 2, "booked": 2,
                 "booked_legs": [booked_leg("1", 80.0, 1.20, 1.25),
                                 booked_leg("2", 75.0, 1.30, 1.30)],
                 "unmatched": []}
        BSA.stamp_booking_integrity(entry, "Top 3 by Slip Score")
        self.assertEqual(entry["slip_id"], "top_3_slip_score")
        self.assertEqual(entry["p_category"], "P3")
        self.assertAlmostEqual(entry["joint_p"], 0.60)
        self.assertAlmostEqual(entry["one_in_n"], 1 / 0.60)
        self.assertAlmostEqual(entry["implied_p"], 1 / 1.625)
        self.assertAlmostEqual(entry["ev"], 0.60 * 1.625 - 1)
        self.assertIn("1-in-", entry["metrics_line"])
        codes = BSA.codes_slip_entry(entry, "top_3_slip_score",
                                     "Top 3 by Slip Score")
        self.assertEqual(codes["slip_id"], "top_3_slip_score")
        self.assertEqual(codes["joint_p"], entry["joint_p"])
        self.assertEqual(
            codes["booked_leg_records"][0]["bound_odds"], 1.25)

    def test_top8_not_default(self):
        entry = {"category": "top_8_slip_score", "code": "X",
                 "requested": 1, "booked": 1,
                 "booked_legs": [booked_leg("1", 80.0, 1.2, 1.2)],
                 "unmatched": []}
        BSA.stamp_booking_integrity(
            entry, "Top 8 by Slip Score (step-up only)")
        self.assertFalse(entry["is_default"])
        self.assertEqual(entry["p_category"], "P5")

    def test_manifest_keyed_by_slip_id_and_hashed(self):
        log = {"slips": {
            "Top 3 by Slip Score": {
                "category": "top_3_slip_score", "code": "ABC",
                "display_name": "Top 3 by Slip Score",
                "requested": 2, "booked": 1,
                "booked_legs": [booked_leg("1", 80.0, 1.2, 1.5)],
                "unmatched": [{"eventId": "2",
                               "analysed_odds": 1.3,
                               "bound_odds": 1.0,
                               "reason": "bind_drift"}]}}}
        manifest = BSA.booking_manifest_for_log(
            log, date="2026-12-19", booker="book_slips_api.py")
        self.assertTrue(sc.verify_manifest(manifest))
        one = {e["slip_id"]: e for e in manifest["slips"]}[
            "top_3_slip_score"]
        self.assertEqual(one["p_category"], "P3")
        self.assertEqual(one["legs"][0]["bound_odds"], 1.5)
        self.assertEqual(one["legs"][0]["analysed_odds"], 1.2)
        self.assertEqual(one["dropped"][0]["reason"], "bind_drift")
        self.assertIsNotNone(one["joint_p"])
        manifest["slips"][0]["code"] = "TAMPERED"
        self.assertFalse(sc.verify_manifest(manifest))


class TestSyncReleaseRecordExtra(unittest.TestCase):
    """Lane702 c3: release_sha.json syncs as one named extra.

    It never joins the manifest union, because it carries the
    manifest digest and would otherwise depend on itself.
    Missing live record fails before any write. Check-only
    names a missing or drifted run folder copy and writes
    nothing.
    """

    def setUp(self):
        import sync_run_folder
        self.sync_mod = sync_run_folder
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.live = os.path.join(self.tmp.name, "live")
        self.run = os.path.join(self.tmp.name, "run")
        os.makedirs(self.live)
        os.makedirs(self.run)
        self.manifest = os.path.join(self.tmp.name, "manifest.json")
        with open(self.manifest, "w", encoding="utf-8") as f:
            json.dump({"modules": ["a.py"], "import_closure": []}, f)
        self.write(self.live, "a.py", "VALUE = 1\n")

    def write(self, folder, name, text):
        with open(os.path.join(folder, name), "w",
                  encoding="utf-8") as f:
            f.write(text)

    def write_release(self, folder, sha="c" * 40):
        self.write(folder, "release_sha.json", json.dumps(
            {"sha": sha, "manifest_digest": "d" * 64}) + "\n")

    def inventory(self, folder):
        snap = {}
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    snap[name] = hashlib.sha256(f.read()).hexdigest()
        return snap

    def test_sync_copies_release_record_extra(self):
        self.write_release(self.live)
        ok, failures, copied = self.sync_mod.sync(
            self.live, self.run, self.manifest)
        self.assertTrue(ok, failures)
        self.assertIn("release_sha.json", copied)
        self.assertEqual(
            self.inventory(self.run)["release_sha.json"],
            self.inventory(self.live)["release_sha.json"])
        names = self.sync_mod.load_manifest(self.manifest)
        self.assertEqual(names, ["a.py"])
        self.assertNotIn("release_sha.json", names)
        with open(os.path.join(
                FILES, "gate_modules_manifest.json"),
                encoding="utf-8") as f:
            real = json.load(f)
        union = set(real["modules"]) | set(real["import_closure"])
        self.assertNotIn("release_sha.json", union)

    def test_sync_check_only_names_record_fault(self):
        self.write_release(self.live)
        ok, failures, _ = self.sync_mod.sync(
            self.live, self.run, self.manifest)
        self.assertTrue(ok, failures)
        os.remove(os.path.join(self.run, "release_sha.json"))
        before = self.inventory(self.run)
        ok, failures, copied = self.sync_mod.sync(
            self.live, self.run, self.manifest, check_only=True)
        self.assertFalse(ok)
        self.assertEqual(copied, [])
        self.assertTrue(any("release_sha.json" in f
                            for f in failures), failures)
        self.assertEqual(self.inventory(self.run), before)
        self.write_release(self.run, sha="e" * 40)
        before = self.inventory(self.run)
        ok, failures, copied = self.sync_mod.sync(
            self.live, self.run, self.manifest, check_only=True)
        self.assertFalse(ok)
        self.assertEqual(copied, [])
        self.assertTrue(any("release_sha.json" in f
                            for f in failures), failures)
        self.assertEqual(self.inventory(self.run), before)

    def test_sync_missing_live_record_fails_before_write(self):
        self.write(self.run, "keep.txt", "pre-existing\n")
        before = self.inventory(self.run)
        ok, failures, copied = self.sync_mod.sync(
            self.live, self.run, self.manifest)
        self.assertFalse(ok)
        self.assertEqual(copied, [])
        self.assertTrue(any("release_sha.json" in f
                            and "missing" in f
                            for f in failures), failures)
        self.assertEqual(self.inventory(self.run), before)



if __name__ == "__main__":
    unittest.main()
