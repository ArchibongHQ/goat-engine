#!/usr/bin/env python3
"""Regression tests for D-30: append-only delivery ledger with content
hashes (10 Dec 2026).

One entry = the record of ONE send. A re-send creates a new entry
under ``base|attempt-N``; a completed entry is never rewritten; every
send records the byte length + SHA-256 of exactly what went out.

Stdlib only (unittest). No network, no Telegram sends, no live files
except test 6, which reads a COPY of the live ledger (never the live
file itself) and skips when the live ledger is not present.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import delivery_ledger as dl


class TestD30AppendOnlyLedger(unittest.TestCase):
    """D-30: re-sends are new entries; completed entries are immutable."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = os.path.join(self.tmp.name, "ledger.json")
        dl.init_ledger(self.ledger)
        self.chat = "1115144531"
        self.date = "2026-12-10"

    def tearDown(self):
        self.tmp.cleanup()

    def _entry(self, key):
        return dl.load_ledger(self.ledger)["entries"][key]

    def test_make_key_parse_key_round_trip(self):
        base = dl.make_key(self.date, dl.ARTIFACT_CODES_TEXT, self.chat)
        self.assertEqual(base, "%s|%s|%s"
                         % (self.date, dl.ARTIFACT_CODES_TEXT, self.chat))
        self.assertEqual(dl.parse_key(base),
                         (self.date, dl.ARTIFACT_CODES_TEXT, self.chat, 1))
        key2 = dl.make_key(self.date, dl.ARTIFACT_CODES_TEXT, self.chat,
                           attempt=2)
        self.assertEqual(key2, base + "|attempt-2")
        self.assertEqual(dl.parse_key(key2),
                         (self.date, dl.ARTIFACT_CODES_TEXT, self.chat, 2))
        with self.assertRaises(ValueError):
            dl.parse_key("not-a-key")
        with self.assertRaises(ValueError):
            dl.parse_key(base + "|attempt-1")  # attempt 1 is the base key

    def test_resend_after_not_sent_creates_new_entry(self):
        # First attempt: intent, then the operator verifies nothing went
        # out (read-back) and resolves it not-sent.
        key = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_CODES_TEXT, self.chat,
            content=dl.proof_for_text("codes"))
        self.assertEqual(key, dl.make_key(self.date,
                                          dl.ARTIFACT_CODES_TEXT, self.chat))
        dl.resolve_attempt(self.ledger, key, "not-sent")
        before = json.dumps(self._entry(key), sort_keys=True)
        # A fresh intent creates a NEW entry; the old one is untouched.
        key2 = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_CODES_TEXT, self.chat,
            content=dl.proof_for_text("codes"))
        self.assertNotEqual(key2, key)
        self.assertTrue(key2.endswith("|attempt-2"))
        status = dl.record_result(
            self.ledger, key2, ok=True, message_id=3001,
            content=dl.proof_for_text("codes"))
        self.assertEqual(status, dl.SENT)
        after = json.dumps(self._entry(key), sort_keys=True)
        self.assertEqual(after, before)
        self.assertEqual(self._entry(key)["status"], dl.NOT_SENT)
        new_entry = self._entry(key2)
        self.assertEqual(new_entry["status"], dl.SENT)
        self.assertEqual(new_entry["message_id"], 3001)
        self.assertEqual(new_entry["attempt_number"], 2)
        self.assertEqual(new_entry["prior_key"], key)
        self.assertEqual(len(new_entry["attempts"]), 2)  # intent + result
        # The family has 2 entries; the latest is SENT, so no more sends.
        family = dl._family_entries(
            dl.load_ledger(self.ledger), self.date,
            dl.ARTIFACT_CODES_TEXT, self.chat)
        self.assertEqual(len(family), 2)
        allowed, _, existing = dl.check_before_send(
            dl.load_ledger(self.ledger), self.date,
            dl.ARTIFACT_CODES_TEXT, self.chat)
        self.assertFalse(allowed)
        self.assertEqual(existing, dl.SENT)

    def test_resend_after_superseded_keeps_old_entry(self):
        text = "GOAT AI codes\nStrongest 5 — P7ZY29 — 5 legs @8.09\n"
        proof = dl.proof_for_text(text)
        key = dl.record_intent(self.ledger, self.date,
                               dl.ARTIFACT_CODES_TEXT, self.chat,
                               content=proof)
        dl.record_result(self.ledger, key, ok=True, message_id=2828,
                         content=proof)
        note = ("Peter Archibong authorised 10 Dec 2026: re-send for the "
                "D-30 test")
        dl.record_override(self.ledger, self.date, dl.ARTIFACT_CODES_TEXT,
                           self.chat, note)
        before = json.dumps(self._entry(key), sort_keys=True)
        key2 = dl.record_intent(self.ledger, self.date,
                                dl.ARTIFACT_CODES_TEXT, self.chat,
                                content=proof)
        self.assertNotEqual(key2, key)
        dl.record_result(self.ledger, key2, ok=True, message_id=2901,
                         content=proof)
        # The old entry is byte-identical: SUPERSEDED, message_id and
        # digest intact.
        after = json.dumps(self._entry(key), sort_keys=True)
        self.assertEqual(after, before)
        old = self._entry(key)
        self.assertEqual(old["status"], dl.SUPERSEDED)
        self.assertEqual(old["message_id"], 2828)
        self.assertEqual(old["content_sha256"], proof["content_sha256"])
        self.assertEqual(old["byte_length"], proof["byte_length"])
        self.assertEqual(self._entry(key2)["attempt_number"], 2)
        self.assertEqual(self._entry(key2)["prior_key"], key)

    def test_overwrite_refused(self):
        # record_result on a non-INTENDED entry raises.
        key = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_CODES_TEXT, self.chat,
            content=dl.proof_for_text("codes"))
        dl.record_result(self.ledger, key, ok=True, message_id=2828,
                         content=dl.proof_for_text("codes"))
        with self.assertRaises(dl.LedgerError):
            dl.record_result(self.ledger, key, ok=True, message_id=9999)
        # resolve_attempt on an already-resolved entry raises.
        with self.assertRaises(dl.LedgerError):
            dl.resolve_attempt(self.ledger, key, "delivered",
                               message_id=2828)
        # record_intent on SENT raises AlreadyDeliveredError.
        with self.assertRaises(dl.AlreadyDeliveredError):
            dl.record_intent(
                self.ledger, self.date, dl.ARTIFACT_CODES_TEXT,
                self.chat, content=dl.proof_for_text("codes"))
        # A NOT_SENT entry cannot be re-resolved to SENT (history flip).
        key2 = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_REPORT, self.chat,
            content=dl.proof_for_text("report"))
        dl.resolve_attempt(self.ledger, key2, "not-sent")
        with self.assertRaises(dl.LedgerError):
            dl.resolve_attempt(self.ledger, key2, "delivered",
                               message_id=1234)
        # AMBIGUOUS refuses a fresh intent (mirror of the 8 Dec codes
        # case: a scratch AMBIGUOUS entry, 0 attempts resolved).
        key3 = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_CODES_TEXT, "999",
            content=dl.proof_for_text("codes for 999"))
        dl.record_result(self.ledger, key3, ok=False, http_code=500,
                         kind="http_5xx",
                         content=dl.proof_for_text("codes for 999"))
        self.assertEqual(self._entry(key3)["status"], dl.AMBIGUOUS)
        with self.assertRaises(dl.UnresolvedAttemptError):
            dl.record_intent(
                self.ledger, self.date, dl.ARTIFACT_CODES_TEXT, "999",
                content=dl.proof_for_text("codes for 999"))
        # ... but resolve_attempt is its ONLY settlement path, exactly
        # once: not-sent, then a fresh intent is allowed.
        dl.resolve_attempt(self.ledger, key3, "not-sent")
        self.assertEqual(self._entry(key3)["status"], dl.NOT_SENT)
        key4 = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_CODES_TEXT, "999",
            content=dl.proof_for_text("codes for 999"))
        self.assertNotEqual(key4, key3)

    def test_content_hash_and_length(self):
        text = "GOAT AI — Wednesday 10 Dec 2026\nSlip codes — QV2EF0\n"
        proof = dl.proof_for_text(text)
        # The hash recomputes from the source bytes.
        self.assertEqual(proof["byte_length"], len(text.encode("utf-8")))
        self.assertEqual(proof["content_sha256"],
                         hashlib.sha256(text.encode("utf-8")).hexdigest())
        self.assertEqual(proof["chunks"], 1)
        key = dl.record_intent(self.ledger, self.date,
                               dl.ARTIFACT_CODES_TEXT, self.chat,
                               content=proof)
        entry = self._entry(key)
        self.assertEqual(entry["content_sha256"], proof["content_sha256"])
        self.assertEqual(entry["byte_length"], proof["byte_length"])
        self.assertEqual(entry["attempts"][0]["kind"], "intent")
        self.assertEqual(entry["attempts"][0]["content"], proof)
        status = dl.record_result(self.ledger, key, ok=True,
                                  message_id=3100, content=proof)
        self.assertEqual(status, dl.SENT)
        self.assertEqual(self._entry(key)["attempts"][1]["content"], proof)
        # A mismatched digest at result time is AMBIGUOUS, never SENT —
        # even with ok:true and a message_id.
        other = dl.proof_for_text("different text entirely\n")
        key2 = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_REPORT, self.chat,
            content=dl.proof_for_text("report bytes"))
        status = dl.record_result(self.ledger, key2, ok=True,
                                  message_id=3101, content=other)
        self.assertEqual(status, dl.AMBIGUOUS)
        self.assertEqual(self._entry(key2)["attempts"][1]["kind"],
                         "content-mismatch")
        self.assertIsNone(self._entry(key2)["message_id"])
        # A missing result digest when the intent had one is AMBIGUOUS.
        key3 = dl.record_intent(
            self.ledger, self.date, dl.ARTIFACT_REPORT, "777",
            content=dl.proof_for_text("report bytes for 777"))
        status = dl.record_result(self.ledger, key3, ok=True,
                                  message_id=3102)
        self.assertEqual(status, dl.AMBIGUOUS)
        self.assertEqual(self._entry(key3)["attempts"][1]["kind"],
                         "content-digest-missing")
        # proof_for_file: digest recomputes from the file bytes; the
        # caption proof appears only when a caption is present.
        path = os.path.join(self.tmp.name, "report.html")
        with open(path, "wb") as f:
            f.write(b"<html>board</html>")
        file_proof = dl.proof_for_file(path)
        self.assertEqual(file_proof["byte_length"], 18)
        self.assertEqual(file_proof["content_sha256"],
                         hashlib.sha256(b"<html>board</html>").hexdigest())
        self.assertNotIn("caption_sha256", file_proof)
        captioned = dl.proof_for_file(path, caption="codes: QV2EF0")
        self.assertEqual(captioned["caption_sha256"],
                         hashlib.sha256(
                             "codes: QV2EF0".encode("utf-8")).hexdigest())
        self.assertEqual(captioned["caption_byte_length"], 13)

    def test_legacy_compatibility(self):
        # An entry without any D-30 fields loads, and check_before_send
        # behaves as before (SENT refuses, NOT_SENT allows).
        legacy = dl._empty_ledger()
        legacy["entries"]["2026-12-09|report.html|123"] = {
            "run_date": "2026-12-09",
            "artifact": "report.html",
            "chat_id": "123",
            "status": dl.SENT,
            "message_id": 2801,
            "message_ids": [2801],
            "created_at_utc": "2026-12-09T04:00:00+00:00",
            "updated_at_utc": "2026-12-09T04:00:01+00:00",
            "note": None,
            "attempts": [{"at_utc": "2026-12-09T04:00:01+00:00",
                          "ok": True, "http_code": 200,
                          "error_code": None, "kind": None, "error": None,
                          "message_ids": [2801], "status": dl.SENT}],
        }
        # The D-10 rebuilt file shape (version 1 + verification block)
        # still loads.
        legacy["verification"] = {"verified": 43, "unverifiable": 18,
                                  "missing": 1}
        dl._save_ledger(self.ledger, legacy)
        loaded = dl.load_ledger(self.ledger)
        self.assertEqual(loaded["verification"]["verified"], 43)
        allowed, _, existing = dl.check_before_send(
            loaded, "2026-12-09", "report.html", "123")
        self.assertFalse(allowed)
        self.assertEqual(existing, dl.SENT)
        # A legacy NOT_SENT entry allows a fresh intent — as attempt 2.
        legacy["entries"]["2026-12-09|report.html|123"]["status"] = \
            dl.NOT_SENT
        dl._save_ledger(self.ledger, legacy)
        allowed, _, _ = dl.check_before_send(
            dl.load_ledger(self.ledger), "2026-12-09", "report.html",
            "123")
        self.assertTrue(allowed)
        key2 = dl.record_intent(
            self.ledger, "2026-12-09", "report.html", "123",
            content=dl.proof_for_text("report"))
        self.assertTrue(key2.endswith("|attempt-2"))

    def test_live_ledger_fixture_copy(self):
        # Mirror of the D-10 verify-script checks 4–5, run against a
        # COPY of the live ledger, never the live file itself.
        live = dl.DEFAULT_LEDGER_PATH
        if not os.path.exists(live):
            self.skipTest("live ledger not present at %s" % live)
        copy_path = os.path.join(self.tmp.name, "ledger-copy.json")
        shutil.copyfile(live, copy_path)
        ledger = dl.load_ledger(copy_path)
        sent_keys = [k for k, e in ledger["entries"].items()
                     if e.get("status") == dl.SENT]
        self.assertTrue(sent_keys, "live ledger has no SENT entries")
        for key in sent_keys:
            run_date, artifact, chat_id, _ = dl.parse_key(key)
            allowed, _, _ = dl.check_before_send(ledger, run_date,
                                                 artifact, chat_id)
            self.assertFalse(allowed, "SENT key %s must refuse" % key)
        # The 8 Dec codes send was AMBIGUOUS until the 11 Dec
        # read-back resolved it NOT_SENT (F-317: it was never
        # attempted). Resolution is append-only: attempts recorded,
        # original note intact, fresh intent now allowed.
        ambiguous_key = "2026-12-08|codes_text|1115144531"
        entry = ledger["entries"].get(ambiguous_key)
        self.assertIsNotNone(entry, "8 Dec codes entry missing")
        self.assertEqual(entry.get("status"), dl.NOT_SENT)
        self.assertGreaterEqual(len(entry.get("attempts", [])), 1)
        self.assertIn("AMBIGUOUS", entry.get("note", ""))
        allowed, _, existing = dl.check_before_send(
            ledger, "2026-12-08", "codes_text", "1115144531")
        self.assertTrue(allowed)
        self.assertEqual(existing, dl.NOT_SENT)


if __name__ == "__main__":
    unittest.main()
