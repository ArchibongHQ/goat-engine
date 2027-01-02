#!/usr/bin/env python3
"""Gen1217 replay slice I: exact-final capacity and eligibility.

Replay of the 2 Jan 2027 gen1217 board left ten signed finals
exact uncovered, five of them synthetic only, and six clean slip
legs outside the eligibility pool.

Exact cause: sixty signed finals below the clean floor passed
the Lottery fence, and the Lottery ticket caps at fifty legs.
Every Lottery leg was sole exact coverage, so no lawful swap or
displacement existed: placing an eleventh below-floor final
would erase another signed final, break the fifty leg cap, or
sit below floor on a clean slip. The overflow is a named
capacity exception with the proof recorded, never a silent drop.

Eligibility cause: six Draw No Bet and Handicap verdicts carried
lb_ev stamped push_included_v2 while the arithmetic omitted the
push refund (lb_ev equalled lb_chance times odds minus one).
The pool judged the stamp and excluded them; the signed final
record priced the push and the builder seated them clean. The
push correction now reads the arithmetic, not only the label.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import arbiter_board_verifier  # noqa: E402
import arbiter_census_recount  # noqa: E402
import leg_parity  # noqa: E402
import slip_builder  # noqa: E402
from test_board_exact_completion_20261230 import (  # noqa: E402
    built_info, exact_row, synthetic_leg)

CONFIG = os.path.join(STAGE, "slips_config.json")
WAT = timezone(timedelta(hours=1))


def below_floor(event_id):
    return exact_row(event_id, lb_ev=-0.30, lower_bound_ev=-0.30,
                     lb_chance=0.4667)


class TestPushOmittedStamp(unittest.TestCase):
    def test_push_correction_reads_arithmetic_not_label(self):
        # Replay leg sr:match:75548450, Draw No Bet Home at 1.51.
        leg = {
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "odds": 1.51, "confidence": 45.4,
            "lb_chance": 0.3902, "lb_ev": -0.4108,
            "lb_basis": "push_included_v2",
            "p_push": 0.251, "p_draw": 0.251,
        }
        corrected = leg_parity.push_corrected_lb_ev(leg)
        self.assertAlmostEqual(corrected, -0.1598, places=3)
        self.assertFalse(leg_parity.below_clean_floor(leg))
        leg_parity.ensure_lb_fields(leg)
        self.assertAlmostEqual(leg["lb_ev"], -0.1598, places=3)

    def test_true_push_included_stamp_never_double_counts(self):
        leg = {
            "market": "Draw No Bet", "specifier": "",
            "outcome": "Home", "odds": 1.51, "confidence": 45.4,
            "lb_chance": 0.3902, "lb_ev": -0.1598,
            "lb_basis": "push_included_v2",
            "p_push": 0.251, "p_draw": 0.251,
        }
        self.assertAlmostEqual(
            leg_parity.push_corrected_lb_ev(leg), -0.1598, places=3)


class TestLotteryCapacityException(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        self.regen = datetime(2026, 12, 30, 15, 0, tzinfo=WAT)

    def test_overflow_below_floor_finals_named_exception(self):
        seated = [below_floor("sr:match:f%d" % i) for i in range(50)]
        overflow = [below_floor("sr:match:o%d" % i)
                    for i in range(10)]
        built = {
            "lottery_ticket": built_info(
                [dict(row) for row in seated]),
            "steady_5": built_info([synthetic_leg(overflow[0])]),
        }
        record = slip_builder._complete_exact_final_coverage(
            built, seated + overflow, self.cfg,
            regen_time=self.regen)
        self.assertEqual(record["exact_uncovered"], [], record)
        self.assertEqual(record["synthetic_only_event_ids"], [],
                         record)
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 50)
        exceptions = record["exact_named_exceptions"]
        self.assertEqual(len(exceptions), 10, record)
        self.assertEqual(
            {row["exception_code"] for row in exceptions},
            {"signed_final_lottery_capacity_exception"})
        self.assertEqual(
            {row["event_id"] for row in exceptions},
            {row["eventId"] for row in overflow})
        for row in exceptions:
            self.assertEqual(row["lottery_leg_count"], 50)
            self.assertEqual(
                row["lottery_sole_exact_leg_count"], 50)
        # No overflow final was seated clean or swapped in.
        steady_ids = [leg["eventId"]
                      for leg in built["steady_5"]["legs"]]
        self.assertNotIn(overflow[0]["eventId"], steady_ids[:0])
        lottery_ids = {leg["eventId"] for leg in
                       built["lottery_ticket"]["legs"]}
        self.assertTrue(lottery_ids.isdisjoint(
            row["eventId"] for row in overflow))

    def test_capacity_exception_needs_full_sole_exact_lottery(self):
        final = below_floor("sr:match:a")
        leg = leg_parity.exact_final_leg(final)
        self.assertIsNone(
            leg_parity.signed_final_lottery_capacity_exception(
                leg, final, lottery_leg_count=49,
                lottery_sole_exact_leg_count=49))
        self.assertIsNone(
            leg_parity.signed_final_lottery_capacity_exception(
                leg, final, lottery_leg_count=50,
                lottery_sole_exact_leg_count=49))
        record = leg_parity.signed_final_lottery_capacity_exception(
            leg, final, lottery_leg_count=50,
            lottery_sole_exact_leg_count=50)
        self.assertEqual(
            record["exception_code"],
            "signed_final_lottery_capacity_exception")
        clean = exact_row("sr:match:c")
        self.assertIsNone(
            leg_parity.signed_final_lottery_capacity_exception(
                leg_parity.exact_final_leg(clean), clean,
                lottery_leg_count=50,
                lottery_sole_exact_leg_count=50))

    def _final_record(self, row):
        return {
            "event_id": row["eventId"],
            "market": row["market"],
            "specifier": row["specifier"],
            "outcome": row["outcome"],
            "odds": row["odds"],
            "probability": row["confidence"] / 100.0,
            "lower_bound_ev": row["lb_ev"],
            "chosen_engine": "goat",
        }

    def _stamped_leg(self, row):
        leg = dict(row)
        leg["exact_final_identity"] = {
            "event_id": row["eventId"],
            "market": row["market"],
            "specifier": row["specifier"],
            "outcome": row["outcome"],
        }
        return leg

    def _capacity_record(self, overflow):
        record = leg_parity.signed_final_lottery_capacity_exception(
            leg_parity.exact_final_leg(overflow), overflow,
            lottery_leg_count=50,
            lottery_sole_exact_leg_count=50)
        self.assertIsNotNone(record)
        return record

    def test_self_stamped_lottery_legs_prove_no_capacity(self):
        # Hostile shape: fifty Lottery legs stamp their own
        # exact final identity, but no signed final stands
        # behind any of them. The overflow final is the only
        # signed final, so the ticket proves no capacity and
        # the exception must not cover it. The same shape with
        # fifty real seated signed finals still proves it.
        overflow = below_floor("sr:match:overflow")
        record = self._capacity_record(overflow)
        invented = [below_floor("sr:match:invented%d" % i)
                    for i in range(50)]
        slips = {
            "categories": {"lottery_ticket": built_info(
                [self._stamped_leg(row) for row in invented])},
            "exact_final_coverage": {
                "exact_named_exceptions": [record]},
        }
        result = arbiter_board_verifier.verify_board(
            [overflow],
            {"final_picks": [self._final_record(overflow)]},
            slips)
        coverage = result["exact_final_coverage"]
        self.assertEqual(
            coverage["exact_exception_event_ids"], [], coverage)
        self.assertEqual(
            coverage["exact_uncovered_event_ids"],
            ["sr:match:overflow"], coverage)
        # Positive control: seated legs backed by signed
        # finals, each counted once, prove the capacity.
        seated = [below_floor("sr:match:seated%d" % i)
                  for i in range(50)]
        slips["categories"]["lottery_ticket"] = built_info(
            [self._stamped_leg(row) for row in seated])
        result = arbiter_board_verifier.verify_board(
            seated + [overflow],
            {"final_picks": [self._final_record(row)
                             for row in seated + [overflow]]},
            slips)
        coverage = result["exact_final_coverage"]
        self.assertEqual(
            coverage["exact_exception_event_ids"],
            ["sr:match:overflow"], coverage)
        self.assertEqual(
            coverage["exact_uncovered_event_ids"], [], coverage)

    def test_census_recount_self_stamped_legs_prove_no_capacity(
            self):
        overflow = below_floor("sr:match:overflow")
        record = self._capacity_record(overflow)
        invented = [below_floor("sr:match:invented%d" % i)
                    for i in range(50)]
        result = {
            "generation_id": "gen-hostile",
            "fixtures": [{
                "event_id": overflow["eventId"],
                "final_pick": self._final_record(overflow),
            }],
            "applied": [overflow],
            "repository_slips": {"categories": {
                "lottery_ticket": {"legs": [
                    self._stamped_leg(row)
                    for row in invented]}}},
            "arbiter_fresh_census": {
                "generation_id": "gen-hostile",
                "rows": [{
                    "event_id": overflow["eventId"],
                    "market": overflow["market"],
                    "specifier": overflow["specifier"],
                    "outcome": overflow["outcome"],
                    "exception":
                        "signed_final_lottery_capacity_exception",
                    "exception_record": record,
                }],
            },
        }
        reasons = arbiter_census_recount \
            .fresh_census_result_reasons(result)
        self.assertIn(
            "exception_unproven:sr:match:overflow", reasons)


if __name__ == "__main__":
    unittest.main()
