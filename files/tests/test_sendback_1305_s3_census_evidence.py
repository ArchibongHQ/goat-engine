"""Send-back 1305 S3: census stages advance only on recorded evidence.

Failing-first regressions against head e19c4eff. build_trace stamped
every accepted answer through all five stages and claimed reader
consumption even with no reader name. Stages must follow recorded join,
consumption and reader evidence, and a named reader is required.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import census_trace as ct

NOW = 1_800_000_000
FIXTURE = {"event_id": "sr:12345", "generation_id": "gen-fresh-35",
           "fixture_hash": "sha256:fixture123"}


def answer(**over):
    row = {
        "value": 1.4,
        "provenance": "understat_fixture_page",
        "generation_id": "gen-fresh-35",
        "content_hash": "sha256:aaa111",
        "computed_hash": "sha256:aaa111",
        "fetched_at": NOW - 60,
    }
    row.update(over)
    return row


def join_ev():
    return {"event_id": "sr:12345", "fixture_hash": "sha256:fixture123",
            "joined_at": NOW - 30}


def consume_ev():
    return {"consumer": "board_builder", "at": NOW - 20,
            "output_hash": "sha256:board1"}


def read_ev():
    return {"reader": "second-reader", "at": NOW - 10}


class StageEvidenceTests(unittest.TestCase):
    def test_accepted_without_join_evidence_stays_at_accepted(self):
        doc = ct.build_trace(FIXTURE, [answer()], "second-reader",
                             now=NOW)
        row = doc["answers"][0]
        self.assertEqual(row["stages"], ["answered", "accepted"])
        self.assertFalse(row["reader_consumed"])
        self.assertEqual(doc["counts"]["accepted"], 1)
        self.assertEqual(doc["counts"]["joined"], 0)
        self.assertEqual(doc["counts"]["consumed"], 0)
        self.assertEqual(doc["counts"]["reader_consumed"], 0)
        self.assertEqual(doc["counts"]["pending"], 1)
        self.assertTrue(ct.recount_trace(doc)["ok"])

    def test_joined_without_consumption_evidence_does_not_count_consumed(self):
        doc = ct.build_trace(
            FIXTURE,
            [answer(join_evidence=join_ev())],
            "second-reader", now=NOW)
        row = doc["answers"][0]
        self.assertIn("joined", row["stages"])
        self.assertNotIn("consumed", row["stages"])
        self.assertEqual(doc["counts"]["joined"], 1)
        self.assertEqual(doc["counts"]["consumed"], 0)
        self.assertEqual(doc["counts"]["reader_consumed"], 0)
        self.assertIsNotNone(row["joined_hash"])
        self.assertTrue(ct.recount_trace(doc)["ok"])

    def test_consumption_without_join_evidence_never_advances(self):
        doc = ct.build_trace(
            FIXTURE,
            [answer(consumption_evidence=consume_ev(),
                    reader_read=read_ev())],
            "second-reader", now=NOW)
        row = doc["answers"][0]
        self.assertEqual(row["stages"], ["answered", "accepted"])
        self.assertEqual(doc["counts"]["joined"], 0)
        self.assertEqual(doc["counts"]["consumed"], 0)
        self.assertEqual(doc["counts"]["reader_consumed"], 0)

    def test_reader_consumed_requires_named_reader_and_recorded_read(self):
        base = answer(join_evidence=join_ev(),
                      consumption_evidence=consume_ev())
        no_reader = ct.build_trace(FIXTURE, [dict(base)], None, now=NOW)
        self.assertEqual(no_reader["counts"]["joined"], 1)
        self.assertEqual(no_reader["counts"]["consumed"], 1)
        self.assertEqual(no_reader["counts"]["reader_consumed"], 0)
        self.assertFalse(no_reader["answers"][0]["reader_consumed"])
        no_read = ct.build_trace(FIXTURE, [dict(base)],
                                 "second-reader", now=NOW)
        self.assertEqual(no_read["counts"]["consumed"], 1)
        self.assertEqual(no_read["counts"]["reader_consumed"], 0)
        wrong_reader = ct.build_trace(
            FIXTURE,
            [dict(base, reader_read={"reader": "someone-else",
                                     "at": NOW - 5})],
            "second-reader", now=NOW)
        self.assertEqual(wrong_reader["counts"]["reader_consumed"], 0)

    def test_full_recorded_path_counts_each_stage_once(self):
        doc = ct.build_trace(
            FIXTURE,
            [answer(join_evidence=join_ev(),
                    consumption_evidence=consume_ev(),
                    reader_read=read_ev())],
            "second-reader", now=NOW)
        row = doc["answers"][0]
        self.assertEqual(row["stages"], list(ct.STAGES))
        self.assertTrue(row["reader_consumed"])
        self.assertEqual(row["read_by"], "second-reader")
        self.assertEqual(doc["counts"], {
            "answered": 1, "accepted": 1, "joined": 1, "consumed": 1,
            "reader_consumed": 1, "quarantined": 0, "pending": 0})
        self.assertTrue(doc["arithmetic_ok"])
        self.assertTrue(ct.recount_trace(doc)["ok"])
        blocked, reasons = ct.promotion_blocked(doc)
        self.assertFalse(blocked, reasons)

    def test_pending_never_claimed_consumed_and_blocks_promotion(self):
        doc = ct.build_trace(FIXTURE, [answer()], "second-reader",
                             now=NOW)
        blocked, reasons = ct.promotion_blocked(doc)
        self.assertTrue(blocked)
        self.assertIn("pending_unjoined_rows", reasons)
        self.assertNotIn("consumed", doc["answers"][0]["stages"])


if __name__ == "__main__":
    unittest.main()
