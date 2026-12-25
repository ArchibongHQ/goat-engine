"""Lane 212: a manifest must never describe a different slips file.

Replay of 25 Dec 2026 generation 2026-12-25-main-134957-470e9ec4.
manifest.json was written 13:53 Nigerian time with 3 odds combined
odds null. slips.json was rebuilt 14:16 Nigerian time under the same
generation identity with 3 odds carrying four legs at 1.35, 1.19,
1.52 and 1.42, combined about 3.47. Nothing flagged the manifest as
stale, so the board record said 3 odds empty while the lawful pool
and the slip itself were filled. Free Trial depends on that code.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import run_manifest


def _slips_doc():
    legs = [{"eventId": "sr:match:%d" % i, "odds": o}
            for i, o in enumerate((1.35, 1.19, 1.52, 1.42))]
    return {"generation_id": "2026-12-25-main-134957-470e9ec4",
            "slips": [
                {"category": "three_odds", "name": "3 odds",
                 "legs": legs, "combined_odds": 3.4674696},
                {"category": "three_odds_enhanced",
                 "name": "3.0 Odds Enhanced", "legs": [],
                 "combined_odds": None,
                 "empty_reason": "identical leg set to three_odds, "
                                 "not booked separately"},
            ]}


class ManifestStaleThreeOddsTest(unittest.TestCase):
    def test_legacy_manifest_null_three_odds_is_stale(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(_slips_doc(), f)
            manifest = {"totals": {
                "slips": 2, "slip_legs_total": 0, "codes": 0,
                "combined_odds_by_slip": {
                    "3 odds": None, "3.0 Odds Enhanced": None}},
                "codes": {}}
            problems = run_manifest.check_manifest_against_run(
                manifest, run)
            self.assertTrue(
                any("3 odds" in p and "stale" in p for p in problems),
                problems)

    def test_built_manifest_binds_slips_and_detects_rebuild(self):
        with tempfile.TemporaryDirectory() as run:
            slips_path = os.path.join(run, "slips.json")
            with open(slips_path, "w") as f:
                json.dump(_slips_doc(), f)
            manifest = run_manifest.build_manifest(
                run, [], _slips_doc(), None)
            binding = manifest.get("artefact_binding") or {}
            self.assertEqual(
                binding.get("generation_id"),
                "2026-12-25-main-134957-470e9ec4")
            self.assertTrue(binding.get("slips_sha256"))
            self.assertEqual(
                run_manifest.check_manifest_against_run(manifest, run),
                [])
            doc = _slips_doc()
            doc["slips"][0]["legs"] = []
            doc["slips"][0]["combined_odds"] = None
            with open(slips_path, "w") as f:
                json.dump(doc, f)
            problems = run_manifest.check_manifest_against_run(
                manifest, run)
            self.assertTrue(
                any("stale" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
