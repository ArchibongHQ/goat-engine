"""F-336 (12 Dec 2026): permanent delivery fix.

12 Dec board: Telegram all-fixtures withheld notice refused (send-text
hardcoded codes_text, already SENT) -> NEVER_ATTEMPTED; WhatsApp
board/all-fixtures/feeling-lucky delivered but never ledger-recorded
-> NEVER_ATTEMPTED; deliver stage recorded ok with gaps discovered
only at 06:05 health; all-fixtures withheld 8/9 because determinism
check 9 demanded a second build that OOM-killed.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

import create_whatsapp_jobs as cw  # noqa: E402
import delivery_ledger as dl  # noqa: E402
from manifest_fixture import write_fresh_manifest  # noqa: E402
import pipeline_health as health  # noqa: E402
import send_telegram as st  # noqa: E402

DATE = "2026-12-12"


class ArtifactTest(unittest.TestCase):
    def test_resolve_artifact_default_and_override(self):
        self.assertEqual(st.resolve_artifact(None, "codes_text"),
                         "codes_text")
        self.assertEqual(
            st.resolve_artifact("all_fixtures_withheld", "codes_text"),
            "all_fixtures_withheld")

    def test_resolve_artifact_rejects_paths_and_pipes(self):
        for bad in ("../x", "a|b", "a/b", ""):
            if bad == "":
                continue  # empty flag = default
            with self.assertRaises(st.TelegramError):
                st.resolve_artifact(bad, "codes_text")

    def test_withheld_artifact_family_is_all_fixtures(self):
        self.assertEqual(dl.artifact_family("all_fixtures_withheld"),
                         "all_fixtures")

    def test_send_text_withheld_does_not_clash_codes(self):
        # Ledger with codes_text SENT: withheld artifact still allowed.
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            key = dl.record_intent(ledger, DATE, "codes_text", 111,
                               content=dl.proof_for_text("codes"))
            dl.record_result(ledger, key, ok=True, message_id=50,
                         content=dl.proof_for_text("codes"))
            allowed, _r, _s = dl.check_before_send(
                dl.load_ledger(ledger), DATE, "all_fixtures_withheld", 111)
            self.assertTrue(allowed)
            allowed2, _r2, status = dl.check_before_send(
                dl.load_ledger(ledger), DATE, "codes_text", 111)
            self.assertFalse(allowed2)
            self.assertEqual(status, dl.SENT)


class WhatsAppSelfRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        os.makedirs(self.run)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.crons)
        json.dump({"codes": {"3 odds": "ABC123"},
                   "slips": [{"category": "3 odds", "code": "ABC123",
                              "legs": 5, "combined_odds": 3.4}]},
                  open(os.path.join(self.run, "codes.json"), "w"))
        json.dump({"verdicts": [{"eventId": "sr:match:1",
                                 "verdict": "SELECTION"}]},
                  open(os.path.join(self.run, "verdicts.json"), "w"))
        json.dump([{"eventId": "sr:match:1"}],
                  open(os.path.join(self.run, "fixtures.json"), "w"))
        open(os.path.join(self.run, "report.html"), "w").write("<html/>")
        open(os.path.join(self.run, f"all_fixtures_{DATE}.html"),
             "w").write("<html/>")
        open(os.path.join(self.run, "feeling_lucky_message.txt"),
             "w").write("Feeling Lucky\n")
        # Slice 3: board delivery requires a passing checklist.
        # Fingerprint gate: checklist must bind current files.
        json.dump({"slips": []},
                  open(os.path.join(self.run, "slips.json"), "w"))
        def _fp(name):
            data = open(os.path.join(self.run, name), "rb").read()
            return {"file": name,
                    "sha256": hashlib.sha256(data).hexdigest()}
        json.dump({"validator_exit": 0,
                   "board_fingerprint": {
                       "verdicts": _fp("verdicts.json"),
                       "slips": _fp("slips.json")},
                   "items": [{"id": "book-verify", "status": "PASS",
                              "blocking": True}]},
                  open(os.path.join(self.run, "checklist.json"), "w"))
        # Lane 269: a passed board also carries the fresh
        # manifest run_checklist.py writes beside the checklist.
        write_fresh_manifest(self.run)
        # Rebook proof (17 Dec 2026): delivery also requires the
        # bundle ledger commitment to describe the current board,
        # else the gate refreshes proof and withholds on failure.
        import p0_live
        p0_live.bundle_commit(
            [{"eventId": "sr:match:1", "verdict": "SELECTION"}],
            DATE, self.run)

    def _job(self, prefix):
        names = [n for n in os.listdir(self.crons)
                 if n.startswith(prefix)]
        self.assertEqual(len(names), 1, names)
        return open(os.path.join(self.crons, names[0])).read()

    def test_jobs_self_record_and_feeling_lucky_created(self):
        rc = cw.main(["--run-dir", self.run, "--crons-dir", self.crons])
        self.assertEqual(rc, 0)
        board = self._job(f"goat-board-whatsapp-{DATE}")
        self.assertIn("record-delivery", board)
        self.assertIn("--artifact whatsapp_board", board)
        fx = self._job(f"goat-all-fixtures-whatsapp-{DATE}")
        self.assertIn("--artifact all_fixtures", fx)
        fl = self._job(f"goat-feeling-lucky-whatsapp-{DATE}")
        self.assertIn("--artifact feeling_lucky", fl)
        self.assertIn("whatsapp:63900d8c", fl)

    def test_withheld_variant_job(self):
        open(os.path.join(self.run, f"all_fixtures_withheld_{DATE}.txt"),
             "w").write("All-fixtures withheld: determinism unverified.")
        rc = cw.main(["--run-dir", self.run, "--crons-dir", self.crons,
                      "--fixtures-withheld", "determinism unverified"])
        self.assertEqual(rc, 0)
        fx = self._job(f"goat-all-fixtures-whatsapp-{DATE}")
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        self.assertIn("determinism unverified",
                      specs["jobs"][1]["delivery_text"])
        self.assertIn("--artifact all_fixtures_withheld", fx)
        self.assertNotIn(f"all_fixtures_{DATE}.html attached", fx)


class DeliverValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        os.makedirs(self.run)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.crons)
        self.ledger = os.path.join(self.tmp, "ledger.json")
        dl.init_ledger(self.ledger)

    def _sent(self, artifact, chat=111):
        # Slice G (16 Dec 2026): SENT binds to the current
        # artefact fingerprint, so the fixture writes the
        # artefact and records its proof.
        source = {
            "codes_text": "telegram_codes_message.txt",
            "report.html": "report.html",
            "all_fixtures_withheld":
                f"all_fixtures_withheld_{DATE}.txt",
            "all_fixtures": f"all_fixtures_{DATE}.html",
        }[artifact]
        path = os.path.join(self.run, source)
        with open(path, "w") as f:
            f.write(artifact)
        proof = dl.proof_for_file(path)
        key = dl.record_intent(self.ledger, DATE, artifact, chat,
                               content=proof)
        dl.record_result(self.ledger, key, ok=True, message_id=1,
                         content=proof)

    def _dashboard_sent(self):
        # Dashboard parity: codes, report and all-fixtures read back
        # SENT, bound to the current artefact fingerprints.
        for artifact, source in (
                ("codes_text", "codes.json"),
                ("report.html", "report.html"),
                ("all_fixtures", f"all_fixtures_{DATE}.html")):
            path = os.path.join(self.run, source)
            if not os.path.exists(path):
                with open(path, "w") as f:
                    f.write(artifact)
            dl.record_channel_delivery(
                self.ledger, DATE, "dashboard:primary", artifact,
                "dashboard readback " + artifact,
                content=dl.proof_for_file(path), generation="test-gen")

    def test_gaps_named(self):
        plan = health.validate_delivery_plan(
            self.run, ledger_path=self.ledger, crons_dir=self.crons)
        self.assertFalse(plan["ok"])
        self.assertTrue(any("telegram/codes" in g for g in plan["gaps"]))
        self.assertTrue(any("whatsapp/board" in g for g in plan["gaps"]))
        self.assertTrue(any("main/package" in g for g in plan["gaps"]))

    def test_complete_plan_ok_and_stage_records_ok(self):
        for artifact in ("codes_text", "report.html",
                         "all_fixtures_withheld"):
            self._sent(artifact)
        self._dashboard_sent()
        # F-362: unparseable stamps no longer cover forever, so the
        # fixture uses real fire times and evaluates before them.
        for prefix, hhmm in (("goat-board-whatsapp-", "06:10:00"),
                             ("goat-all-fixtures-whatsapp-", "07:15:00"),
                             ("goat-feeling-lucky-whatsapp-", "06:12:00")):
            open(os.path.join(
                self.crons,
                f"{prefix}{DATE}__runonce@{DATE}T{hhmm}.md"),
                "w").write("x")
        open(os.path.join(self.run, "main_chat_board_delivery.txt"),
             "w").write("codes")
        from datetime import datetime, timedelta, timezone
        before = datetime(2026, 12, 12, 5, 50,
                          tzinfo=timezone(timedelta(hours=1)))
        plan = health.validate_delivery_plan(
            self.run, ledger_path=self.ledger, crons_dir=self.crons,
            now=before)
        self.assertTrue(plan["ok"], plan)
        self.assertTrue(health.record_stage(
            self.run, "deliver", "ok", validate_delivery=True,
            ledger_path=self.ledger, crons_dir=self.crons, now=before))
        doc = health.load_stage_results(self.run)
        self.assertEqual(doc["stages"]["deliver"]["status"], "ok")

    def test_incomplete_plan_downgrades_deliver_stage(self):
        self.assertTrue(health.record_stage(
            self.run, "deliver", "ok", validate_delivery=True,
            ledger_path=self.ledger, crons_dir=self.crons))
        doc = health.load_stage_results(self.run)
        self.assertEqual(doc["stages"]["deliver"]["status"], "failed")
        self.assertIn("delivery plan incomplete",
                      doc["stages"]["deliver"]["detail"])


class DeterminismManifestTest(unittest.TestCase):
    def test_manifest_written_and_verifies_without_rebuild(self):
        import build_fixtures_file as bff
        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, DATE)
            os.makedirs(os.path.join(run, "football_data"))
            for rel in ("events.json", "fixtures.json",
                        "enrichment_v2.json", "verdicts.json",
                        "msport_comparison.json", "football_data.json",
                        "football_data/derived.json",
                        f"consensus_{DATE}.json"):
                path = os.path.join(run, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "w").write("{}")
            out = os.path.join(run, f"all_fixtures_{DATE}.html")
            open(out, "w").write("<html>fixtures</html>")
            manifest = bff.write_determinism_manifest(
                run, DATE, f"{DATE} 06:00 WAT", [out], {"fixtures": 1})
            self.assertTrue(os.path.exists(manifest))
            doc = json.load(open(manifest))
            self.assertEqual(doc["generated_at"], f"{DATE} 06:00 WAT")
            self.assertIn("events.json", doc["inputs_sha256"])
            self.assertIn(os.path.basename(out), doc["outputs"])
            # Tampered input breaks the proof.
            open(os.path.join(run, "events.json"), "w").write('{"x":1}')
            self.assertNotEqual(
                bff._sha256_file(os.path.join(run, "events.json")),
                doc["inputs_sha256"]["events.json"])


if __name__ == "__main__":
    unittest.main()


class F354PostFireWhatsAppGapTest(DeliverValidationTest):
    """F-354: a WhatsApp job FILE is not a scheduled job. After its
    fire time + grace with no ledger SENT, validate must name a gap
    instead of 'job scheduled (self-records)' forever."""

    def test_past_fire_job_file_without_ledger_is_gap(self):
        from datetime import datetime, timedelta, timezone
        wat = timezone(timedelta(hours=1))
        for artifact in ("codes_text", "report.html", "all_fixtures"):
            self._sent(artifact)
        self._dashboard_sent()
        open(os.path.join(self.crons,
                          f"goat-board-whatsapp-{DATE}"
                          f"__runonce@{DATE}T06:10:00.md"), "w").write("x")
        open(os.path.join(self.crons,
                          f"goat-all-fixtures-whatsapp-{DATE}"
                          f"__runonce@{DATE}T07:15:00.md"), "w").write("x")
        open(os.path.join(self.run, "main_chat_board_delivery.txt"),
             "w").write("codes")
        y, m, d = map(int, DATE.split("-"))
        before = datetime(y, m, d, 5, 50, tzinfo=wat)
        plan = health.validate_delivery_plan(
            self.run, ledger_path=self.ledger, crons_dir=self.crons,
            now=before)
        self.assertTrue(plan["ok"], plan)
        after = datetime(y, m, d, 8, 0, tzinfo=wat)
        plan = health.validate_delivery_plan(
            self.run, ledger_path=self.ledger, crons_dir=self.crons,
            now=after)
        self.assertFalse(plan["ok"], plan)
        self.assertTrue(any("whatsapp/board" in g and "no ledger" in g
                            for g in plan["gaps"]), plan)
        self.assertTrue(any("whatsapp/all_fixtures" in g
                            for g in plan["gaps"]), plan)
