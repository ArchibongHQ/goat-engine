"""Authenticity fix 2: strict apply trace, unique fixtures.

Purpose: lane 4742 round 7 proved a forged apply record plus
invented evidence opens the gate, because truthy stage values
sufficed and no validator stamp is verified, and proven empty
counted duplicate event ids. No signing secret exists for these
records, so authenticity against a writer who can replace every
file in the run folder is a named trusted producer limit, not a
claim. What code can enforce, it now does: stage values are the
exact 0 or 1 the apply path stamps, the funnel nests, a consumed
record never claims still missing, and fixture counts are unique
event ids in both the pack producer and the caller recount.
Inputs: temp run folders built in each test. Outputs: pass or
fail. Failure behaviour: any contract drift fails by name.
"""

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Dummy test fixture only; real secret lives in Secure Vault.
os.environ.setdefault("GOAT_AIMODE_HMAC_SECRET",
                      "test-only-hmac-secret-value-0123456789")

from aimode_consumed_producer import produce_consumed  # noqa: E402
from aimode_owner_caller import main as caller_main  # noqa: E402
from aimode_owner_pipeline import tasks_from_tiers  # noqa: E402
from aimode_pack_producer import produce_pack  # noqa: E402

PACK = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
    {"event_id": "e1", "field": "xg", "side": "home",
     "query": "q xg home"},
]}]}
EVIDENCE = {"q xg home": "1.42 verbatim"}
BASE = {"field": "expected_goals", "eventId": "e1", "side": "home",
        "accepted": 1, "joined_bucket": 1, "consumed": 1}


class AuthenticityFix2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = Path(self.tmp.name)
        self.pack_path = self.run / "pack.json"
        self.pack_path.write_text(json.dumps(PACK))
        (self.run / "aimode_owner_evidence.json").write_text(
            json.dumps(EVIDENCE))
        self.task_id = tasks_from_tiers(PACK)[0]["task_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def produce(self, record):
        (self.run / "aimode_apply_records.json").write_text(
            json.dumps({"records": [record]}))
        return produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")

    def cron_call(self):
        return caller_main([
            "--run-dir", str(self.run), "--date", "2026-12-28",
            "--generation", "main", "--pack", str(self.pack_path),
            "--agent", "any-agent",
            "--evidence",
            str(self.run / "aimode_owner_evidence.json"),
            "--consumed",
            str(self.run / "aimode_owner_consumed.json"),
            "--now", "1000"])

    def test_truthy_stage_values_refuse(self):
        for key, value in (("accepted", "yes"),
                           ("joined_bucket", 2),
                           ("consumed", "1"),
                           ("consumed", 1.0)):
            record = dict(BASE, **{key: value})
            with self.assertRaisesRegex(
                    ValueError, "stage|accepted|joined|consumed"):
                self.produce(record)

    def test_funnel_must_nest(self):
        for record in (
                dict(BASE, accepted=0),
                dict(BASE, joined_bucket=0),
                dict(BASE, accepted=0, consumed=0)):
            with self.assertRaisesRegex(
                    ValueError, "nest|without|inconsistent"):
                self.produce(record)

    def test_consumed_still_missing_refuses(self):
        with self.assertRaisesRegex(ValueError, "still_missing"):
            self.produce(dict(BASE, still_missing=1))

    def test_consumed_verdict_mismatch_refuses(self):
        with self.assertRaisesRegex(ValueError, "consumed_verdict"):
            self.produce(dict(BASE, consumed_verdict=0))

    def test_honest_record_still_opens_and_names_signing(self):
        result = self.produce(dict(BASE, still_missing=0,
                                   consumed_verdict=1))
        self.assertEqual(self.cron_call(), 0)
        self.assertIn("HMAC-SHA256", result["authenticity"])

    def test_proven_empty_duplicate_event_ids_refuse(self):
        events_raw = json.dumps(
            {"events": [{"eventId": "same"}] * 5}).encode()
        (self.run / "events.json").write_bytes(events_raw)
        pack = {"tiers": [], "producer": {
            "board_date": "2026-12-28", "generation": "main",
            "proven_empty": True, "fixture_count": 5,
            "total_queries": 0, "task_count": 0,
            "events_file": "events.json",
            "events_sha256": hashlib.sha256(
                events_raw).hexdigest()}}
        self.pack_path.write_text(json.dumps(pack))
        (self.run / "aimode_owner_evidence.json").write_text("{}")
        produce_consumed(str(self.run), str(self.pack_path),
                                board_date="2026-12-28",
                                generation_id="main")
        with self.assertRaisesRegex(
                ValueError, "fixture_count|unique"):
            self.cron_call()

    def test_pack_producer_counts_unique_fixtures(self):
        events = {"events": [{"eventId": "same"}] * 5
                  + [{"eventId": "other"}]}
        (self.run / "events.json").write_text(json.dumps(events))
        result = produce_pack(
            str(self.run), "2026-12-28", "main",
            pack_builder=lambda ev, date, folder: {"tiers": []})
        self.assertEqual(result["fixture_count"], 2)
        self.assertTrue(result["proven_empty"])


if __name__ == "__main__":
    unittest.main()
