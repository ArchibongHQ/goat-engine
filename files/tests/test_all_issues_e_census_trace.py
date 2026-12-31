"""Failing-first regressions for E1 fixture census trace (GW appendix).

One fixture moves answered -> accepted -> joined -> consumed -> reader
consumed with provenance, generation and hash recorded at every stage.
Invented, stale, conflicting and expired answers are quarantined by
named rule and never consumed, and a census arithmetic mismatch blocks
promotion.
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import census_trace as ct

NOW = 1_800_000_000


def answer(**over):
    row = {
        "value": 1.4,
        "provenance": "understat_fixture_page",
        "generation_id": "gen-fresh-35",
        "content_hash": "sha256:aaa111",
        "computed_hash": "sha256:aaa111",
        "fetched_at": NOW - 60,
        "join_evidence": {
            "event_id": "sr:12345",
            "fixture_hash": "sha256:fixture123",
            "joined_at": NOW - 30,
        },
        "consumption_evidence": {
            "consumer": "board_builder", "at": NOW - 20,
            "output_hash": "sha256:board1",
        },
        "reader_read": {"reader": "second-reader", "at": NOW - 10},
    }
    row.update(over)
    return row


FIXTURE = {
    "event_id": "sr:12345",
    "generation_id": "gen-fresh-35",
    "fixture_hash": "sha256:fixture123",
}


class AcceptedTraceTests(unittest.TestCase):
    def test_one_fixture_end_to_end_with_provenance_generation_and_hash(self):
        doc = ct.build_trace(FIXTURE, [answer()], "second-reader", now=NOW)
        self.assertEqual(doc["schema"], ct.SCHEMA)
        self.assertTrue(doc["arithmetic_ok"])
        self.assertEqual(len(doc["answers"]), 1)
        row = doc["answers"][0]
        self.assertEqual(row["state"], "accepted")
        self.assertEqual(row["stages"], list(ct.STAGES))
        self.assertEqual(row["provenance"], "understat_fixture_page")
        self.assertEqual(row["generation_id"], "gen-fresh-35")
        self.assertEqual(row["content_hash"], "sha256:aaa111")
        self.assertTrue(row["reader_consumed"])
        self.assertTrue(row["joined_hash"])
        self.assertEqual(row["read_by"], "second-reader")
        self.assertEqual(doc["counts"]["answered"], 1)
        for stage in ("accepted", "joined", "consumed", "reader_consumed"):
            self.assertEqual(doc["counts"][stage], 1)
        self.assertEqual(doc["counts"]["quarantined"], 0)

    def test_second_reader_recount_agrees(self):
        doc = ct.build_trace(FIXTURE, [answer()], "second-reader", now=NOW)
        check = ct.recount_trace(doc)
        self.assertTrue(check["ok"], check["mismatches"])
        self.assertEqual(check["counts"], doc["counts"])
        blocked, reasons = ct.promotion_blocked(doc)
        self.assertFalse(blocked, reasons)


class NegativeControlTests(unittest.TestCase):
    def assertQuarantined(self, raw, rule):
        doc = ct.build_trace(FIXTURE, [raw], "reader", now=NOW)
        row = doc["answers"][0]
        self.assertEqual(row["state"], "quarantined")
        self.assertTrue(row["reason"].startswith(rule + ":"), row["reason"])
        self.assertFalse(row["reader_consumed"])
        self.assertEqual(row["stages"], [])
        self.assertEqual(doc["counts"]["consumed"], 0)
        self.assertEqual(doc["quarantined_by_rule"].get(rule), 1)

    def test_invented_answer_refused(self):
        raw = answer()
        del raw["provenance"]
        self.assertQuarantined(raw, "invented")

    def test_non_mapping_answer_refused(self):
        self.assertQuarantined("invented", "invented")

    def test_hash_mismatch_refused(self):
        self.assertQuarantined(answer(computed_hash="sha256:other"), "invented")

    def test_stale_answer_refused(self):
        self.assertQuarantined(
            answer(expected_generation="gen-old"), "stale")

    def test_future_fetch_is_stale(self):
        self.assertQuarantined(answer(fetched_at=NOW + 5), "stale")

    def test_conflicting_answer_quarantined(self):
        self.assertQuarantined(answer(conflict=True), "conflicting")

    def test_expired_answer_quarantined(self):
        self.assertQuarantined(
            answer(fetched_at=NOW - 4000), "expired")

    def test_mixed_accepted_and_quarantined_never_consumes_bad_rows(self):
        doc = ct.build_trace(
            FIXTURE,
            [answer(), answer(provenance=""), answer(conflict=True),
             answer(fetched_at=NOW - 99999)],
            "reader", now=NOW)
        self.assertEqual(doc["counts"]["answered"], 4)
        self.assertEqual(doc["counts"]["accepted"], 1)
        self.assertEqual(doc["counts"]["consumed"], 1)
        self.assertEqual(doc["counts"]["quarantined"], 3)
        self.assertEqual(doc["quarantined_by_rule"],
                         {"invented": 1, "conflicting": 1, "expired": 1})
        self.assertTrue(ct.recount_trace(doc)["ok"])


class ArithmeticBlocksPromotionTests(unittest.TestCase):
    def test_census_arithmetic_mismatch_blocks_promotion(self):
        doc = ct.build_trace(FIXTURE, [answer()], "reader", now=NOW)
        tampered = copy.deepcopy(doc)
        tampered["counts"]["consumed"] = 2
        check = ct.recount_trace(tampered)
        self.assertFalse(check["ok"])
        self.assertIn("consumed", check["mismatches"])
        blocked, reasons = ct.promotion_blocked(tampered)
        self.assertTrue(blocked)
        self.assertTrue(any(
            r.startswith("census_arithmetic_mismatch:") for r in reasons))

    def test_quarantine_rule_mismatch_blocks(self):
        doc = ct.build_trace(FIXTURE, [answer(conflict=True)], "r", now=NOW)
        tampered = copy.deepcopy(doc)
        tampered["quarantined_by_rule"] = {}
        blocked, _ = ct.promotion_blocked(tampered)
        self.assertTrue(blocked)

    def test_accepted_row_missing_joined_hash_blocks(self):
        doc = ct.build_trace(FIXTURE, [answer()], "r", now=NOW)
        tampered = copy.deepcopy(doc)
        tampered["answers"][0]["joined_hash"] = None
        blocked, reasons = ct.promotion_blocked(tampered)
        self.assertTrue(blocked)
        self.assertIn("accepted_row_without_joined_hash", reasons)

    def test_malformed_document_blocks_not_raises(self):
        blocked, reasons = ct.promotion_blocked("not-a-document")
        self.assertTrue(blocked)
        self.assertIn("census_arithmetic_mismatch:not_a_mapping", reasons)

    def test_replay_clone_is_isolated(self):
        doc = ct.build_trace(FIXTURE, [answer()], "r", now=NOW)
        replay = ct.clone(doc)
        replay["counts"]["answered"] = 99
        self.assertEqual(doc["counts"]["answered"], 1)
        self.assertTrue(ct.recount_trace(doc)["ok"])


if __name__ == "__main__":
    unittest.main()
