"""Batch E2 + I1 + I2 (11 Dec 2026): notice dedup by permanent
business ID, derived artifact labels, AMBIGUOUS escalation/integrity,
acceptance recorded-suite reuse, credential-hygiene quarterly check."""
import datetime
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import acceptance  # noqa: E402
import delivery_ledger as dl  # noqa: E402
import credential_hygiene_check as shc  # noqa: E402


class TestNoticeDedup(unittest.TestCase):
    def test_1464_notice_pattern_dedupes(self):
        # The live pattern: 1,464 notices, ~1,244 duplicates of one
        # withheld event, the rest distinct dates/events.
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            dup = 0
            for _ in range(1245):
                n = dl.record_notice(
                    ledger, "2026-12-02", chat_id="chat",
                    event="withheld_2026-12-02.json",
                    note="WITHHELD page emitted for delivery")
                dup += bool(n["deduplicated"])
            for i in range(219):
                dl.record_notice(
                    ledger, "2026-12-%02d" % (3 + i % 8), chat_id="chat",
                    event="withheld_%d.json" % i, note="notice %d" % i)
            data = dl.load_ledger(ledger)
            self.assertEqual(dup, 1244)
            self.assertEqual(len(data["notices"]), 220)
            report = dl.ledger_integrity_check(ledger)
            self.assertEqual(report["duplicate_notices"], 0)
            self.assertEqual(report["unique_notices"], 220)

    def test_business_id_is_date_channel_artifact_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            page = os.path.join(tmp, "withheld.html")
            with open(page, "w") as f:
                f.write("<html>withheld</html>")
            n = dl.record_notice(ledger, "2026-12-11", chat_id="chat",
                                 source_file=page,
                                 dedupe_content={"failing": ["a"]})
            self.assertEqual(n["artifact"], "withheld.html")
            parts = n["business_id"].split("|")
            # Business identity uses the canonical withheld class,
            # so spelling variants deduplicate to one notice.
            self.assertEqual(parts[:3], ["2026-12-11", "chat",
                                         "withheld"])
            self.assertEqual(len(parts[3]), 64)
            # Same stable content, new timestamp in file: still dedupes.
            with open(page, "w") as f:
                f.write("<html>withheld later</html>")
            again = dl.record_notice(ledger, "2026-12-11", chat_id="chat",
                                     source_file=page,
                                     dedupe_content={"failing": ["a"]})
            self.assertTrue(again["deduplicated"])
            # Different channel or content is a different notice.
            other = dl.record_notice(ledger, "2026-12-11", chat_id="123",
                                     source_file=page,
                                     dedupe_content={"failing": ["a"]})
            self.assertFalse(other["deduplicated"])
            self.assertEqual(len(dl.load_ledger(ledger)["notices"]), 2)

    def test_legacy_duplicates_counted_not_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            legacy = {"run_date": "2026-12-02", "artifact": "withheld.html",
                      "chat_id": "chat", "kind": "notice",
                      "recorded_at_utc": "2026-12-01T18:51:02+00:00",
                      "event": "withheld_2026-12-02.json", "note": "n"}
            with open(ledger, "w") as f:
                json.dump({"version": 1, "entries": {},
                           "notices": [dict(legacy) for _ in range(5)]}, f)
            report = dl.ledger_integrity_check(ledger)
            self.assertEqual(report["duplicate_notices"], 4)
            # A new identical notice dedupes against the legacy rows.
            n = dl.record_notice(ledger, "2026-12-02", chat_id="chat",
                                 event="withheld_2026-12-02.json", note="n")
            self.assertTrue(n["deduplicated"])
            self.assertEqual(len(dl.load_ledger(ledger)["notices"]), 5)


class TestArtifactLabelAndIntegrity(unittest.TestCase):
    def test_record_intent_derives_label_from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            page = os.path.join(tmp, "all_fixtures.html")
            with open(page, "w") as f:
                f.write("fixtures")
            key = dl.record_intent(ledger, "2026-12-11", "report.html",
                                   "123", source_file=page)
            self.assertEqual(key, "2026-12-11|all_fixtures.html|123")
            entry = dl.load_ledger(ledger)["entries"][key]
            self.assertTrue(entry["artifact_label_derived"])
            self.assertIsNotNone(entry["content_sha256"])

    def _ambiguous(self, ledger, note=None):
        key = dl.record_intent(
            ledger, "2026-12-08", "codes_text", "123", note=note,
            content=dl.proof_for_text("codes"))
        dl.record_result(ledger, key, ok=False, kind="timeout",
                         error="timed out",
                         content=dl.proof_for_text("codes"))
        return key

    def test_ambiguous_escalation_append_only_never_resend(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            key = self._ambiguous(ledger)
            with self.assertRaises(ValueError):
                dl.escalate_ambiguous(ledger, key, "")
            dl.escalate_ambiguous(ledger, key,
                                  "operator read-back owed in chat")
            entry = dl.load_ledger(ledger)["entries"][key]
            self.assertEqual(entry["status"], dl.AMBIGUOUS)
            self.assertEqual(len(entry["escalations"]), 1)
            allowed, _, _ = dl.check_before_send(
                dl.load_ledger(ledger), "2026-12-08", "codes_text", "123")
            self.assertFalse(allowed)
            report = dl.ledger_integrity_check(ledger)
            self.assertTrue(report["ok"])  # written reason present
            self.assertEqual(len(report["escalations"]), 1)
            self.assertTrue(report["escalations"][0]["escalated"])

    def test_integrity_fails_without_written_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            key = dl.record_intent(
                ledger, "2026-12-08", "codes_text", "123",
                content=dl.proof_for_text("codes"))
            # Force AMBIGUOUS with no reason anywhere (legacy shape).
            data = dl.load_ledger(ledger)
            data["entries"][key]["status"] = dl.AMBIGUOUS
            data["entries"][key]["attempts"] = []
            with open(ledger, "w") as f:
                json.dump(data, f)
            report = dl.ledger_integrity_check(ledger)
            self.assertFalse(report["ok"])
            self.assertIn("without a written reason", report["problems"][0])
            self.assertEqual(dl.main(["--ledger", ledger, "integrity"]), 1)

    def test_correction_append_only_keeps_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            key = dl.record_intent(
                ledger, "2026-12-07", "report.html", "123",
                content=dl.proof_for_text("report"))
            dl.record_result(ledger, key, ok=True, message_id=15,
                             content=dl.proof_for_text("report"))
            dl.record_correction(ledger, key, "actually all-fixtures",
                                 corrected_artifact="all_fixtures.html")
            entry = dl.load_ledger(ledger)["entries"][key]
            self.assertEqual(entry["artifact"], "report.html")
            self.assertEqual(entry["status"], dl.SENT)
            self.assertEqual(entry["corrections"][0]["corrected_artifact"],
                             "all_fixtures.html")


class TestAcceptanceSuiteReuse(unittest.TestCase):
    def test_recorded_result_reused_only_on_hash_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            gate = os.path.join(tmp, "gate")
            os.makedirs(os.path.join(gate, "tests"))
            with open(os.path.join(gate, "validate_board.py"), "w") as f:
                f.write("# gate\n")
            run = os.path.join(tmp, "2026-12-11")
            os.makedirs(run)
            with open(os.path.join(run, "verdicts.json"), "w") as f:
                f.write("[]")
            h1 = acceptance.board_code_hash(run, gate, ["verdicts.json"])
            path = os.path.join(tmp, "suite_result.json")
            acceptance.record_suite_result(
                path, h1, "FAIL", 124,
                cause="suite timeout after 900s",
                ran_line=None, result_line=None)
            rec = acceptance.load_recorded_suite_result(path, h1)
            self.assertEqual(rec["status"], "FAIL")
            self.assertIn("timeout", rec["cause"])
            # Board change invalidates the record.
            with open(os.path.join(run, "verdicts.json"), "w") as f:
                f.write("[1]")
            h2 = acceptance.board_code_hash(run, gate, ["verdicts.json"])
            self.assertNotEqual(h1, h2)
            self.assertIsNone(
                acceptance.load_recorded_suite_result(path, h2))
            # Corrupt record is not evidence.
            with open(path, "w") as f:
                f.write("not json")
            self.assertIsNone(
                acceptance.load_recorded_suite_result(path, h1))


class TestSecretHygiene(unittest.TestCase):
    def _fixture(self, tmp, mode=0o600, extra_name=None):
        env = os.path.join(tmp, ".env")
        with open(env, "w") as f:
            f.write("TELEGRAM_BOT_TOKEN=placeholder\n")
            if extra_name:
                f.write("%s=placeholder\n" % extra_name)
        os.chmod(env, mode)
        inv = os.path.join(tmp, "credential_inventory.json")
        with open(inv, "w") as f:
            json.dump({"last_quarterly_check": "2026-12-11",
                       "entries": [{"name": "TELEGRAM_BOT_TOKEN",
                                    "location": "<goal-root>/.env",
                                    "rotation_date": "2026-12-05"}]}, f)
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        with open(os.path.join(repo, "README.md"), "w") as f:
            f.write("clean\n")
        return env, inv, repo

    def test_clean_passes_and_never_prints_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            env, inv, repo = self._fixture(tmp)
            problems = shc.run_checks(
                env, repo, inv, today=datetime.date(2026, 12, 11))
            self.assertEqual(problems, [])

    def test_perms_uninventoried_forbidden_and_overdue_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            env, inv, repo = self._fixture(tmp, mode=0o644,
                                           extra_name="NEW_SECRET")
            with open(os.path.join(repo, "notes.md"), "w") as f:
                f.write("the %s name\n" % ("jar" + "vis"))
            problems = shc.run_checks(
                env, repo, inv, today=datetime.date(2027, 6, 1))
            joined = "\n".join(problems)
            self.assertIn("0600", joined)
            self.assertIn("NEW_SECRET", joined)
            self.assertIn("forbidden term", joined)
            self.assertIn("overdue", joined)
            self.assertNotIn("placeholder", joined)

    def test_shipped_inventory_has_no_values(self):
        path = os.path.join(os.path.dirname(HERE),
                            "credential_inventory.json")
        with open(path) as f:
            inv = json.load(f)
        self.assertTrue(inv["entries"])
        for entry in inv["entries"]:
            self.assertNotIn("value", entry)
            self.assertIn("rotation_date", entry)


if __name__ == "__main__":
    unittest.main()
