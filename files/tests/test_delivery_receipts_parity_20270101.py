"""Delivery receipts parity: atomic claims, generation binding, dashboard."""
import hashlib
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import delivery_ledger as dl


def proof(text):
    return dl.proof_for_text(text)


class DeliveryReceiptsParityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "ledger.json")
        dl.init_ledger(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_concurrent_intents_one_claim_and_no_lost_update(self):
        outcomes = []

        def claim(artifact, chat):
            try:
                outcomes.append(("ok", dl.record_intent(
                    self.path, "2027-01-01", artifact, chat,
                    content=proof(artifact + chat), generation="gen-1")))
            except Exception as exc:  # noqa: BLE001 - assert class below
                outcomes.append((type(exc).__name__, str(exc)))

        threads = [
            threading.Thread(target=claim, args=("report.html", "telegram:a")),
            threading.Thread(target=claim, args=("report.html", "telegram:a")),
            threading.Thread(target=claim, args=("codes_text", "telegram:a")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(sorted(x[0] for x in outcomes),
                         ["UnresolvedAttemptError", "ok", "ok"])
        entries = dl.load_ledger(self.path)["entries"]
        self.assertEqual(len(entries), 2)
        self.assertEqual({e["artifact"] for e in entries.values()},
                         {"report.html", "codes_text"})

    def test_claim_key_binds_generation_kind_and_payload_across_labels(self):
        content = proof("same board payload")
        key = dl.record_intent(
            self.path, "2027-01-01", "report.html", "telegram:alice",
            content=content, generation="gen-1")
        entry = dl.load_ledger(self.path)["entries"][key]
        self.assertEqual(entry["generation"], "gen-1")
        self.assertEqual(entry["channel_kind"], "telegram")
        self.assertEqual(
            entry["claim_key"],
            dl.make_claim_key("2027-01-01", "gen-1", "telegram",
                              content["content_sha256"]))
        with self.assertRaises(dl.UnresolvedAttemptError):
            dl.record_intent(
                self.path, "2027-01-01", "report.html", "telegram:bob",
                content=content, generation="gen-1")
        # A different generation or a different channel kind is a
        # different claim, so neither is refused by this entry.
        dl.record_intent(
            self.path, "2027-01-01", "report.html", "telegram:bob",
            content=content, generation="gen-2")
        dl.record_intent(
            self.path, "2027-01-01", "report.html", "whatsapp:bob",
            content=content, generation="gen-1")

    def test_sent_and_ambiguous_claims_refuse_other_chat_label(self):
        for status in (dl.SENT, dl.AMBIGUOUS):
            path = os.path.join(self.tmp.name, status.lower() + ".json")
            dl.init_ledger(path)
            content = proof("payload " + status)
            key = dl.record_intent(
                path, "2027-01-01", "codes_text", "telegram:alice",
                content=content, generation="gen-1")
            if status == dl.SENT:
                dl.record_result(path, key, ok=True, message_id=215,
                                 content=content)
                error = dl.AlreadyDeliveredError
            else:
                dl.record_result(path, key, ok=None, kind="timeout",
                                 content=content)
                error = dl.UnresolvedAttemptError
            with self.assertRaises(error):
                dl.record_intent(
                    path, "2027-01-01", "codes_text", "telegram:bob",
                    content=content, generation="gen-1")

    def test_channel_delivery_dedupes_across_labels_same_claim(self):
        content = proof("telegram board")
        first = dl.record_channel_delivery(
            self.path, "2027-01-01", "telegram:alice", "report.html",
            "sent ok", content=content, generation="gen-1")
        second = dl.record_channel_delivery(
            self.path, "2027-01-01", "telegram:bob", "report.html",
            "sent ok again", content=content, generation="gen-1")
        self.assertFalse(first["deduplicated"])
        self.assertTrue(second["deduplicated"])
        self.assertEqual(second["key"], first["key"])
        self.assertEqual(len(dl.load_ledger(self.path)["entries"]), 1)

    def test_same_label_artifact_variant_and_hash_spelling_refuse(self):
        content = proof("same payload")
        dl.record_intent(self.path, "2027-01-01", "report.html",
                         "telegram:alice", content=content,
                         generation=" gen-1 ")
        variant = dict(content)
        variant["content_sha256"] = (
            " sha256:" + content["content_sha256"].upper() + " ")
        with self.assertRaises(dl.UnresolvedAttemptError):
            dl.record_intent(self.path, "2027-01-01", "codes_text",
                             "telegram:alice", content=variant,
                             generation="gen-1")

    def test_ambiguous_result_preserves_intent_claim_hash(self):
        content = proof("original payload")
        key = dl.record_intent(self.path, "2027-01-01", "report.html",
                               "telegram:alice", content=content,
                               generation="gen-1")
        dl.record_result(self.path, key, ok=True, message_id=9,
                         content=proof("different payload"))
        entry = dl.load_ledger(self.path)["entries"][key]
        self.assertEqual(entry["content_sha256"],
                         content["content_sha256"])
        with self.assertRaises(dl.UnresolvedAttemptError):
            dl.record_intent(self.path, "2027-01-01", "report.html",
                             "telegram:bob", content=content,
                             generation="gen-1")

    def test_board_claim_requires_hash_and_named_channel_label(self):
        with self.assertRaises(ValueError):
            dl.record_intent(self.path, "2027-01-01", "report.html",
                             "telegram:alice", generation="gen-1")
        with self.assertRaises(ValueError):
            dl.record_channel_delivery(
                self.path, "2027-01-01", "dashboard:", "report.html",
                "readback", content=proof("x"), generation="gen-1")
        self.assertEqual(dl.channel_kind(" dashboard-primary "),
                         "dashboard")
        self.assertEqual(dl.channel_kind("whats-app:1"), "whatsapp")

    def test_dashboard_is_a_channel_kind_with_expected_families(self):
        self.assertEqual(dl.channel_kind("dashboard:primary"), "dashboard")
        self.assertEqual(dl.channel_kind("dashboard"), "dashboard")
        self.assertEqual(dl.expected_families("dashboard:primary"),
                         dl.EXPECTED_FAMILIES)
        report = dl.delivery_completeness(
            self.path, "2027-01-01", expected_channel_kinds=["dashboard"])
        self.assertFalse(report["ok"])
        self.assertEqual(
            {(m["channel"], m["family"], m["status"])
             for m in report["missing"]},
            {("dashboard", family, "NEVER_ATTEMPTED")
             for family in dl.EXPECTED_FAMILIES})

    def test_dashboard_sent_families_satisfy_completeness(self):
        for artifact in ("codes_text", "report.html",
                         "all_fixtures_2027-01-01.html"):
            dl.record_channel_delivery(
                self.path, "2027-01-01", "dashboard:primary", artifact,
                "readback " + artifact, content=proof(artifact),
                generation="gen-1")
        report = dl.delivery_completeness(
            self.path, "2027-01-01", expected_channel_kinds=["dashboard"])
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["channels"]["dashboard:primary"]["sent"],
                         ["all_fixtures", "codes", "report"])

    def test_distinct_main_presentation_records_whole_surface(self):
        dl.record_channel_delivery(
            self.path, "2027-01-01", "main:chat", "codes_text",
            "presented [presentation_id: p1]",
            content=proof("codes_text"), generation="gen-1")
        for artifact in ("codes_text", "report.html",
                         "all_fixtures_2027-01-01.html"):
            out = dl.record_channel_delivery(
                self.path, "2027-01-01", "main:chat", artifact,
                "presented [presentation_id: p2]",
                content=proof(artifact), generation="gen-1")
            self.assertFalse(out["deduplicated"], artifact)
        report = dl.delivery_completeness(
            self.path, "2027-01-01", expected_channel_kinds=["main"])
        self.assertTrue(report["ok"], report)

    def test_distinct_dashboard_surface_records_whole_surface(self):
        dl.record_channel_delivery(
            self.path, "2027-01-01", "dashboard:primary", "codes_text",
            "readback", content=proof("codes_text"),
            generation="gen-1")
        for artifact in ("codes_text", "report.html",
                         "all_fixtures_2027-01-01.html"):
            out = dl.record_channel_delivery(
                self.path, "2027-01-01", "dashboard:mirror", artifact,
                "readback", content=proof(artifact),
                generation="gen-1")
            self.assertFalse(out["deduplicated"], artifact)
        report = dl.delivery_completeness(
            self.path, "2027-01-01", expected_channel_kinds=["dashboard"])
        self.assertTrue(report["ok"], report)

    def test_hashless_sent_not_erased_by_later_not_sent(self):
        ledger = dl.load_ledger(self.path)
        base = dl.make_key("2027-01-01", "codes_text", "123")
        ledger["entries"][base] = {
            "run_date": "2027-01-01", "artifact": "codes_text",
            "chat_id": "123", "status": dl.SENT, "attempts": []}
        ledger["entries"][base + "|attempt-2"] = {
            "run_date": "2027-01-01", "artifact": "codes_text",
            "chat_id": "123", "status": dl.NOT_SENT, "attempts": []}
        dl._save_ledger(self.path, ledger)
        with self.assertRaises(dl.AlreadyDeliveredError):
            dl.record_intent(
                self.path, "2027-01-01", "codes_text", "456",
                content=proof("codes_text"), generation="gen-1")

    def test_spelling_matrix_keeps_kind_and_family(self):
        for label in ("whats app:primary", "whats_app:primary",
                      "whats-app:primary", "WhatsApp:primary"):
            self.assertEqual(dl.channel_kind(label), "whatsapp", label)
        self.assertEqual(dl.channel_kind("dashboard primary"),
                         "dashboard")
        self.assertEqual(dl.artifact_family("all-fixtures.html"),
                         "all_fixtures")
        self.assertEqual(dl.artifact_family("punter-report.html"),
                         "report")
        with self.assertRaises(ValueError):
            dl.record_intent(
                self.path, "2027-01-01", "all-fixtures.html", "123")

    def test_pipe_label_and_artifact_spelling_refuse(self):
        with self.assertRaises(ValueError):
            dl.record_channel_delivery(
                self.path, "2027-01-01", "dashboard:primary|attempt-2",
                "report.html", "readback", content=proof("report.html"),
                generation="gen-1")
        for artifact in (" codes_text", " withheld.html ",
                         "feeling lucky", "all  fixtures"):
            with self.assertRaises(ValueError, msg=artifact):
                dl.record_intent(
                    self.path, "2027-01-01", artifact, "123")

    def test_canonical_identity_variants(self):
        self.assertEqual(dl.channel_kind("dashboard.primary"),
                         "dashboard")
        self.assertEqual(dl.artifact_family("all.fixtures"),
                         "all_fixtures")
        with self.assertRaises(ValueError):
            dl.record_intent(
                self.path, "2027-1-1", "codes_text", "123",
                content=proof("codes_text"))
        with self.assertRaises(ValueError):
            dl.record_intent(
                self.path, "2027-01-01", "withheld.htm", "123")
        first = dl.record_channel_delivery(
            self.path, "2027-01-01", "dashboard:primary",
            "report.html", "readback", content=proof("report.html"),
            generation="gen-1")
        second = dl.record_channel_delivery(
            self.path, "2027-01-01", "Dashboard: primary",
            "report.html", "readback again",
            content=proof("report.html"), generation="gen-1")
        self.assertTrue(second["deduplicated"])
        self.assertEqual(second["key"], first["key"])

    def test_separator_run_and_concatenated_artifact(self):
        self.assertEqual(dl.channel_kind("whats--app:1"), "whatsapp")
        self.assertEqual(dl.artifact_family("allfixtures.html"),
                         "all_fixtures")
        with self.assertRaises(ValueError):
            dl.record_intent(
                self.path, "2027-01-01", "allfixtures.html", "123")

    def test_concatenated_spelling_matrix(self):
        self.assertEqual(dl.channel_kind("dashboardprimary"),
                         "dashboard")
        self.assertEqual(dl.channel_kind("whats+app:1"), "whatsapp")
        self.assertEqual(dl.artifact_family("whatsappboard.html"),
                         "board")
        self.assertEqual(dl.artifact_family("all+fixtures.html"),
                         "all_fixtures")
        with self.assertRaises(ValueError):
            dl.record_intent(
                self.path, "2027-01-01", "withheld-2027-01-01.html",
                "123")

    def test_joined_withheld_board_and_kind_spellings(self):
        self.assertEqual(dl.channel_kind("dash board:primary"),
                         "dashboard")
        self.assertEqual(dl.artifact_family("board20270101.html"),
                         "board")
        with self.assertRaises(ValueError):
            dl.record_intent(
                self.path, "2027-01-01", "withheld20270101.html",
                "123")

    def test_unicode_identity_variants(self):
        self.assertEqual(dl.channel_kind("whats\u0430pp:primary"),
                         "whatsapp")
        self.assertEqual(dl.artifact_family("c\u00f3des_text"),
                         "codes")
        with self.assertRaises(ValueError):
            dl.record_intent(
                self.path, "2027-01-01", "w\u0456thheld.html", "123")

    def test_generation_and_greek_identity(self):
        self.assertEqual(dl._canonical_generation("GEN_1"), "gen-1")
        self.assertEqual(dl.artifact_family("c\u03bfdes_text"),
                         "codes")
        self.assertEqual(dl.channel_kind("dashb\u03bfard:primary"),
                         "dashboard")


if __name__ == "__main__":
    unittest.main()
