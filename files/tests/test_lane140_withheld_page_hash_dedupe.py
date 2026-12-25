"""Lane 140: withheld dedupe keys the current page hash.

The 25 December 2026 declaration named the current withheld
page hash in note text while the ledger business identity
hashed stable fields. A second declaration or send attempt
for the same exact page bytes must be refused or returned
as the existing record, per channel kind, while the same
page may still go once to each approved channel kind.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import delivery_ledger as dl  # noqa: E402

RUN_DATE = "2026-12-25"
PAGE = b"<html>Board withheld. No codes.</html>\n"
PAGE_HASH = hashlib.sha256(PAGE).hexdigest()


class TestWithheldPageHashDedupe(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lane140_dedupe_")
        self.ledger = os.path.join(self.dir, "ledger.json")
        self.page = os.path.join(self.dir, "withheld.html")
        with open(self.page, "wb") as f:
            f.write(PAGE)
        dl.init_ledger(self.ledger)

    def _notices(self):
        with open(self.ledger) as f:
            return json.load(f).get("notices", [])

    def test_legacy_note_hash_declaration_dedupes_same_page(self):
        first = dl.record_notice(
            self.ledger, RUN_DATE, artifact="withheld.html",
            chat_id="chat", event="withheld_2026-12-25.json",
            note="Current page hash %s declared before send."
                 % PAGE_HASH,
            dedupe_content={"stable": "first"})
        again = dl.record_notice(
            self.ledger, RUN_DATE, artifact="withheld.html",
            chat_id="chat", event="withheld_2026-12-25.json",
            note="Watcher repeat with different words.",
            dedupe_content={"stable": "second"},
            source_file=self.page)
        self.assertFalse(first["deduplicated"])
        self.assertTrue(again["deduplicated"])
        self.assertEqual(again["business_id"], first["business_id"])
        self.assertEqual(len(self._notices()), 1)

    def test_second_telegram_intent_same_page_hash_refused(self):
        proof = dl.proof_for_file(self.page)
        key = dl.record_intent(
            self.ledger, RUN_DATE, "withheld.html", "12345",
            content=proof, source_file=self.page)
        dl.record_result(
            self.ledger, key, ok=True, message_id=210,
            content=proof)
        with self.assertRaises(dl.AlreadyDeliveredError):
            dl.record_intent(
                self.ledger, RUN_DATE, "withheld.html",
                "telegram:other", content=proof,
                source_file=self.page)
        # The same exact page may still go once to a different
        # approved channel kind.
        other = dl.record_intent(
            self.ledger, RUN_DATE, "withheld.html",
            "whatsapp:side-chat", content=proof,
            source_file=self.page)
        self.assertTrue(other)

    def test_channel_receipt_same_page_hash_dedupes_by_kind(self):
        first = dl.record_channel_delivery(
            self.ledger, RUN_DATE, "main:one", "withheld.html",
            "message main-1 page sha256:%s" % PAGE_HASH,
            source_file=self.page)
        again = dl.record_channel_delivery(
            self.ledger, RUN_DATE, "main:two", "withheld.html",
            "message main-2 page sha256:%s" % PAGE_HASH,
            source_file=self.page)
        self.assertFalse(first["deduplicated"])
        self.assertTrue(again["deduplicated"])
        self.assertEqual(again["key"], first["key"])
        other = dl.record_channel_delivery(
            self.ledger, RUN_DATE, "whatsapp:side-chat",
            "withheld.html",
            "message wa-1 page sha256:%s" % PAGE_HASH,
            source_file=self.page)
        self.assertFalse(other["deduplicated"])


if __name__ == "__main__":
    unittest.main()
