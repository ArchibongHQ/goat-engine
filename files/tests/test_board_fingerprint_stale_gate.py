"""Stale board fingerprint gate (17 Dec 2026 board proof).

The checklist fingerprint bound verdicts.json and slips.json at
generation time. A later rebook rewrote slips.json and delivery
still went out on the stale checklist. Delivery must withhold
until run_checklist.py is re-run against the current files.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import run_manifest  # noqa: E402
import withheld_page  # noqa: E402

ITEMS = [{"id": "rep-build", "status": "PASS", "blocking": True,
          "title": "Report built", "evidence": "ok"}]


def sha(data):
    return hashlib.sha256(data).hexdigest()


class FingerprintGateTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for name, data in (("verdicts.json", b'{"v": 1}'),
                           ("slips.json", b'{"s": 1}')):
            with open(os.path.join(self.dir, name), "wb") as f:
                f.write(data)
        self.checklist = {
            "validator_exit": 0,
            "board_fingerprint": {
                "verdicts": {"file": "verdicts.json",
                             "sha256": sha(b'{"v": 1}')},
                "slips": {"file": "slips.json",
                          "sha256": sha(b'{"s": 1}')},
                "verdicts_count": 1, "slips_count": 1}}
        # Lane 269: delivery also refuses a stale manifest, so the
        # fixture carries the real manifest bound to these slips.
        manifest = run_manifest.build_manifest(
            self.dir, {"verdicts": []}, {"s": 1}, None,
            run_date="2026-12-25", on_cap_breach="record")
        run_manifest.write_manifest_atomic(
            os.path.join(self.dir, "manifest.json"), manifest)

    def decide(self):
        return withheld_page.delivery_decision(
            ITEMS, checklist=self.checklist, run_dir=self.dir)

    def test_fresh_fingerprint_delivers(self):
        self.assertFalse(self.decide()["withhold"])

    def test_rebooked_slips_withhold(self):
        with open(os.path.join(self.dir, "slips.json"), "wb") as f:
            f.write(b'{"s": 2}')
        decision = self.decide()
        self.assertTrue(decision["withhold"])
        # Lane 269: rewritten slips stale the manifest too, so
        # both governing records block by name.
        self.assertEqual([i["id"] for i in decision["blocking"]],
                         ["board-fingerprint", "manifest-stale"])
        self.assertIn("slips.json", decision["blocking"][0]["evidence"])
        self.assertIn("run_checklist.py",
                      decision["blocking"][0]["evidence"])

    def test_missing_file_withholds(self):
        os.remove(os.path.join(self.dir, "verdicts.json"))
        self.assertTrue(self.decide()["withhold"])

    def test_missing_fingerprint_withholds(self):
        # Test-change-reason: the send-boundary bypass fix made a
        # missing fingerprint fail closed. A checklist that cannot
        # prove it checked the files being delivered withholds,
        # exactly like a stale one.
        del self.checklist["board_fingerprint"]
        decision = self.decide()
        self.assertTrue(decision["withhold"])
        self.assertEqual([i["id"] for i in decision["blocking"]],
                         ["board-fingerprint"])

    def test_path_traversal_name_withholds(self):
        self.checklist["board_fingerprint"]["slips"]["file"] = "../x.json"
        self.assertTrue(self.decide()["withhold"])

    def test_no_run_dir_keeps_legacy_behaviour(self):
        decision = withheld_page.delivery_decision(
            ITEMS, checklist=self.checklist)
        self.assertFalse(decision["withhold"])


if __name__ == "__main__":
    unittest.main()
