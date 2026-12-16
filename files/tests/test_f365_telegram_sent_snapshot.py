#!/usr/bin/env python3
"""F-365: Telegram codes fingerprint must bind the exact sent text.

The sender prepends a cosmetic disclosure and the ledger hashes that
exact text. Health hashed only the raw codes file, so a proven SENT
read FINGERPRINT_MISMATCH once checklist.json was refreshed. The fix
is a send-time snapshot plus manifest binding source sha to sent sha.
A stale manifest must never mask a regenerated source file.
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
DATE = "2026-12-16"
DISCLOSURE = ("Cosmetic checklist failures disclosed "
              "(non-blocking, board not withheld for these): "
              "an-scored-share FAIL")
RAW = "Lottery ticket: KA5KXH\nNONSENIOR: HVU50T\n"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name + "_f365", os.path.join(FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


health = load("pipeline_health")
sender = load("send_telegram")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class SentSnapshotFingerprintTest(unittest.TestCase):
    def write_raw(self, td, text=RAW):
        with open(os.path.join(td, "telegram_codes_message.txt"),
                  "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_disclosed_sent_text_is_expected_fingerprint(self):
        with tempfile.TemporaryDirectory() as td:
            self.write_raw(td)
            sent = sender.with_cosmetic_disclosure(RAW, DISCLOSURE)
            sender.write_sent_snapshot(
                td, "codes_text", "telegram_codes_message.txt",
                RAW, sent, DISCLOSURE)
            wanted = health._expected_fingerprints(td, DATE)
            self.assertEqual(wanted[("telegram", "codes")], sha(sent))
            with open(os.path.join(
                    td, "telegram_codes_sent.txt"),
                    encoding="utf-8") as fh:
                self.assertEqual(fh.read(), sent)
            with open(os.path.join(
                    td, "telegram_sent_manifest.json"),
                    encoding="utf-8") as fh:
                entry = json.load(fh)["codes_text"]
            self.assertEqual(entry["source_sha256"], sha(RAW))
            self.assertEqual(entry["sent_sha256"], sha(sent))
            self.assertEqual(entry["disclosure"], DISCLOSURE)

    def test_regenerated_source_still_mismatches_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            self.write_raw(td)
            sent = sender.with_cosmetic_disclosure(RAW, DISCLOSURE)
            sender.write_sent_snapshot(
                td, "codes_text", "telegram_codes_message.txt",
                RAW, sent, DISCLOSURE)
            regenerated = RAW + "3 odds: NEWCODE\n"
            self.write_raw(td, regenerated)
            wanted = health._expected_fingerprints(td, DATE)
            self.assertEqual(wanted[("telegram", "codes")],
                             sha(regenerated))
            self.assertNotEqual(wanted[("telegram", "codes")],
                                sha(sent))

    def test_tampered_snapshot_or_manifest_falls_back_to_raw(self):
        with tempfile.TemporaryDirectory() as td:
            self.write_raw(td)
            sent = sender.with_cosmetic_disclosure(RAW, DISCLOSURE)
            sender.write_sent_snapshot(
                td, "codes_text", "telegram_codes_message.txt",
                RAW, sent, DISCLOSURE)
            with open(os.path.join(
                    td, "telegram_codes_sent.txt"),
                    "a", encoding="utf-8") as fh:
                fh.write("tampered\n")
            wanted = health._expected_fingerprints(td, DATE)
            self.assertEqual(wanted[("telegram", "codes")], sha(RAW))

    def test_no_disclosure_snapshot_equals_raw(self):
        with tempfile.TemporaryDirectory() as td:
            self.write_raw(td)
            sender.write_sent_snapshot(
                td, "codes_text", "telegram_codes_message.txt",
                RAW, RAW, None)
            wanted = health._expected_fingerprints(td, DATE)
            self.assertEqual(wanted[("telegram", "codes")], sha(RAW))

    def test_forged_snapshot_body_never_trusted(self):
        # Reviewer defect 1: snapshot and manifest changed together
        # must still fall back to raw. The snapshot body after the
        # disclosure must equal the current source file exactly.
        for snapshot, disclosure in (
                (DISCLOSURE + "\n\nLottery ticket: FORGED\n",
                 DISCLOSURE),
                (DISCLOSURE, DISCLOSURE),
                ("totally different codes\n", None),
                (DISCLOSURE + "\n\n" + RAW, None)):
            with tempfile.TemporaryDirectory() as td:
                self.write_raw(td)
                sender.write_sent_snapshot(
                    td, "codes_text", "telegram_codes_message.txt",
                    RAW, snapshot, disclosure)
                wanted = health._expected_fingerprints(td, DATE)
                self.assertEqual(wanted[("telegram", "codes")],
                                 sha(RAW), snapshot)

    def test_malformed_disclosure_falls_back_not_crashes(self):
        # Reviewer defect 2: non-string or unencodable disclosure.
        for bad in (123, 12.5, True, ["x"], {"x": 1}):
            with tempfile.TemporaryDirectory() as td:
                self.write_raw(td)
                sent = sender.with_cosmetic_disclosure(RAW, DISCLOSURE)
                sender.write_sent_snapshot(
                    td, "codes_text", "telegram_codes_message.txt",
                    RAW, sent, DISCLOSURE)
                path = os.path.join(td, "telegram_sent_manifest.json")
                with open(path, encoding="utf-8") as fh:
                    manifest = json.load(fh)
                manifest["codes_text"]["disclosure"] = bad
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(manifest, fh)
                wanted = health._expected_fingerprints(td, DATE)
                self.assertEqual(wanted[("telegram", "codes")],
                                 sha(RAW), bad)

    def test_other_artifact_never_clobbers_codes_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            self.write_raw(td)
            sent = sender.with_cosmetic_disclosure(RAW, DISCLOSURE)
            sender.write_sent_snapshot(
                td, "codes_text", "telegram_codes_message.txt",
                RAW, sent, DISCLOSURE)
            sender.write_sent_snapshot(
                td, "codes", "other.txt", "x\n", "y\n", None)
            wanted = health._expected_fingerprints(td, DATE)
            self.assertEqual(wanted[("telegram", "codes")], sha(sent))


    def test_health_cron_requires_repair_owner_not_alert_only(self):
        repo = os.path.dirname(FILES)
        path = os.path.join(
            repo, "crons", "daily",
            "goat-pipeline-health-check__daily@06:05:00.md")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("dispatch a repair agent", text)
        self.assertIn("never resend", text)
        self.assertIn("FINGERPRINT_MISMATCH", text)


if __name__ == "__main__":
    unittest.main()
