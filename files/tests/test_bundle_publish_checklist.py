#!/usr/bin/env python3
"""Bundle publish checklist item, slice DD, 19 Dec 2026 WAT.

The shipped run checklist must read bundle_publish_record.json and
fail closed for bundle proof on a missing, rejected, unsigned or
no key ID bundle. The board may still ship labelled ungated, so
the item is non-blocking and its FAIL is disclosed, never a PASS.

Run targeted only:
    cd files && python3 -m unittest tests.test_bundle_publish_checklist -v
"""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location(
    "run_checklist", os.path.join(STAGE, "run_checklist.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


def write(run, name, obj):
    with open(os.path.join(run, name), "w", encoding="utf-8") as f:
        json.dump(obj, f)


class TestBundlePublishStatus(unittest.TestCase):
    def status(self, record=None, envelope=None):
        with tempfile.TemporaryDirectory() as run:
            if record is not None:
                write(run, "bundle_publish_record.json", record)
            if envelope is not None:
                write(run, "bundle_envelope.json", envelope)
            return rc.bundle_publish_status(run)

    def test_missing_record_fails_closed(self):
        status, evidence = self.status()
        self.assertEqual(status, "FAIL")
        self.assertIn("missing", evidence)

    def test_rejected_unsigned_record_fails_closed(self):
        status, evidence = self.status(record={
            "gate_result": "rejected", "key_id": None, "sequence": None,
            "fingerprint": None, "reasons": ["signing_key_unavailable"]})
        self.assertEqual(status, "FAIL")
        self.assertIn("signing_key_unavailable", evidence)

    def test_published_without_key_id_fails_closed(self):
        status, evidence = self.status(
            record={"gate_result": "published", "key_id": None,
                    "sequence": 3, "fingerprint": "abc"},
            envelope={"keyId": None, "sequence": 3, "fingerprint": "abc",
                      "algorithm": "Ed25519", "signature": "sig"})
        self.assertEqual(status, "FAIL")
        self.assertIn("key", evidence)

    def test_fingerprint_mismatch_fails_closed(self):
        status, evidence = self.status(
            record={"gate_result": "published", "key_id": "k1",
                    "sequence": 3, "fingerprint": "abc"},
            envelope={"keyId": "k1", "sequence": 3, "fingerprint": "xyz",
                      "algorithm": "Ed25519", "signature": "sig"})
        self.assertEqual(status, "FAIL")
        self.assertIn("fingerprint", evidence)

    def test_signed_published_record_passes(self):
        status, evidence = self.status(
            record={"gate_result": "published", "key_id": "k1",
                    "sequence": 3, "fingerprint": "abc",
                    "expires_at": "2026-12-20T23:00:00Z",
                    "empty_categories": ["Bold 10"]},
            envelope={"keyId": "k1", "sequence": 3, "fingerprint": "abc",
                      "algorithm": "Ed25519", "signature": "sig"})
        self.assertEqual(status, "PASS")
        self.assertIn("k1", evidence)
        self.assertIn("sequence 3", evidence)

    def test_template_item_non_blocking(self):
        with open(os.path.join(STAGE, "run_checklist.json"),
                  encoding="utf-8") as f:
            items = json.load(f)["items"]
        item = [i for i in items if i["id"] == "bundle-publish"]
        self.assertEqual(len(item), 1)
        self.assertFalse(item[0]["blocking"])

    def test_final_gate_discloses_but_does_not_block_board(self):
        items = [{"id": "bundle-publish", "status": "FAIL",
                  "blocking": False}]
        blocked, fails = rc.final_gate(items, final=True)
        self.assertFalse(blocked)
        self.assertEqual(fails, ["bundle-publish"])


if __name__ == "__main__":
    unittest.main()
