"""Claimed numerator writer tests, lane 4532 slice 1.

The numerator block is the calibration window input: decisive
denominator W, L, V, U, present only where the landed claimed
object validates for the exact identity, share null at zero
denominator, every exclusion and fault named.
"""
import copy
import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import claimed_probability as cp  # noqa: E402
import morning_scoring as ms  # noqa: E402


def claim(event="ev1", fraction=0.7):
    identity = {"event_id": event, "market": "1X2",
                "specifier": "", "outcome": "Home"}
    return cp.build_claimed_probability(
        fraction, "goat", identity, "2026-12-28", "gen-1", None,
        "2026-12-28T04:00:00+01:00", "clean_card.probability",
        "verdict")


def pick(event="ev1", outcome="W", obj="valid", **extra):
    row = {"eventId": event, "market": "1X2", "specifier": "",
           "outcome": "Home", "chosen_engine": "goat",
           "grade": {"outcome": outcome}}
    if obj == "valid":
        row["claimed_probability"] = claim(event)
    elif obj is not None:
        row["claimed_probability"] = obj
    row.update(extra)
    return row


class ClaimedNumeratorTests(unittest.TestCase):
    def test_decisive_denominator_includes_half_outcomes(self):
        block = ms.claimed_numerator_block([
            pick("ev1", "W"), pick("ev2", "L"),
            pick("ev3", "V"), pick("ev4", "U")])
        self.assertEqual(block["decisive_denominator"], 4)
        self.assertEqual(block["present"], 4)
        self.assertEqual(block["present_share"], 1.0)
        self.assertTrue(block["reconciled"])

    def test_excluded_outcomes_named(self):
        block = ms.claimed_numerator_block([
            pick("ev1", "W"), pick("ev2", "P"),
            pick("ev3", "no_result"), pick("ev4", "not_gradeable")])
        self.assertEqual(block["decisive_denominator"], 1)
        self.assertEqual(block["excluded_by_outcome"],
                         {"P": 1, "no_result": 1, "not_gradeable": 1})

    def test_share_null_at_zero_denominator(self):
        block = ms.claimed_numerator_block([pick("ev1", "P")])
        self.assertEqual(block["decisive_denominator"], 0)
        self.assertEqual(block["present"], 0)
        self.assertIsNone(block["present_share"])

    def test_missing_and_substitute_count_missing_named(self):
        block = ms.claimed_numerator_block([
            pick("ev1", "W", obj=None),
            pick("ev2", "L", obj=None, confidence=71.0)])
        self.assertEqual(block["present"], 0)
        self.assertEqual(block["missing"], 2)
        self.assertEqual(
            block["missing_reasons"],
            {"claimed_probability_absent": 2})
        self.assertEqual(block["present_share"], 0.0)

    def test_boolean_and_above_one_fraction_invalid(self):
        bool_obj = claim("ev1")
        bool_obj["probability_fraction"] = True
        bool_obj["claimed_probability_sha256"] = cp.claimed_hash(bool_obj)
        pct_obj = claim("ev2")
        pct_obj["probability_fraction"] = 70.0
        pct_obj["confidence_pct"] = 7000.0
        pct_obj["claimed_probability_sha256"] = cp.claimed_hash(pct_obj)
        block = ms.claimed_numerator_block([
            pick("ev1", "W", obj=bool_obj),
            pick("ev2", "L", obj=pct_obj)])
        self.assertEqual(block["present"], 0)
        self.assertEqual(block["invalid"], 2)
        self.assertEqual(
            block["invalid_reasons"],
            {"claimed_probability_fraction_invalid": 2})

    def test_corrupt_non_record_invalid_named(self):
        block = ms.claimed_numerator_block([
            pick("ev1", "W", obj="not-a-record")])
        self.assertEqual(block["invalid"], 1)
        self.assertEqual(
            block["invalid_reasons"],
            {"claimed_probability_not_a_record": 1})

    def test_stale_counts_missing_named(self):
        block = ms.claimed_numerator_block([
            pick("ev1", "W",
                 claimed_probability_stale_reason=
                 "identity_changed_after_signing")])
        self.assertEqual(block["present"], 0)
        self.assertEqual(block["missing"], 1)
        self.assertEqual(
            block["missing_reasons"],
            {"identity_changed_after_signing": 1})

    def test_duplicate_identity_second_row_invalid(self):
        block = ms.claimed_numerator_block([
            pick("ev1", "W"), pick("ev1", "L")])
        self.assertEqual(block["present"], 1)
        self.assertEqual(block["invalid"], 1)
        self.assertEqual(
            block["invalid_reasons"],
            {"claimed_probability_duplicate_identity": 1})

    def test_identity_mismatch_invalid_named(self):
        block = ms.claimed_numerator_block([
            pick("ev1", "W", obj=claim("ev-other"))])
        self.assertEqual(block["present"], 0)
        self.assertEqual(
            block["invalid_reasons"],
            {"claimed_probability_identity_mismatch": 1})

    def test_claimed_block_embeds_numerator_unchanged_fields(self):
        picks = [pick("ev1", "W"), pick("ev2", "V"),
                 pick("ev3", "P")]
        block = ms.claimed_block(picks, 0.5)
        self.assertEqual(block["denominator"], 1)
        self.assertEqual(block["present"], 1)
        numerator = block["claimed_numerator"]
        self.assertEqual(numerator["decisive_denominator"], 2)
        self.assertEqual(numerator["present"], 2)
        self.assertEqual(numerator["excluded_by_outcome"], {"P": 1})

    def test_input_not_mutated(self):
        picks = [pick("ev1", "W"), pick("ev2", "L", obj=None)]
        before = copy.deepcopy(picks)
        ms.claimed_numerator_block(picks)
        self.assertEqual(picks, before)


if __name__ == "__main__":
    unittest.main()
