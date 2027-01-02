#!/usr/bin/env python3
"""Exact-final capacity, 2 Jan 2027.

The stale 2 Jan simulation left 20 to 22 signed Arbiter finals
uncovered with only exact_final_uncovered, although accumulate
categories carried leg-cap headroom and the Lottery carried
clean legs that had lawful clean homes. A combined-odds target
is a fill target, never a leg cap: Oracle records target_reached
as metadata and an honest note, and overshoot keeps the target
name. A signed final is final, so completion places it into
cap headroom past the target, and displaces a sole exact leg
to its own lawful headroom home to free a full category,
never erasing either final.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slip_builder  # noqa: E402
from test_board_exact_completion_20261230 import (  # noqa: E402
    built_info, exact_row)

CONFIG = os.path.join(STAGE, "slips_config.json")
WAT = timezone(timedelta(hours=1))


class TestExactFinalCapacity(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        self.regen = datetime(2026, 12, 30, 15, 0, tzinfo=WAT)

    def complete(self, built, verdicts):
        return slip_builder._complete_exact_final_coverage(
            built, verdicts, self.cfg, regen_time=self.regen)

    def ids(self, built, name):
        return [leg["eventId"] for leg in built[name]["legs"]]

    def test_target_reached_never_refuses_cap_headroom(self):
        # steady_5 target 5, ceiling 10, cap 8. Five exact legs
        # at 1.4 combine to 5.38, past target, with cap
        # headroom. The uncovered final at 1.5 combines to
        # 8.07, under the ceiling, so it must place.
        legs = [exact_row("sr:match:f%d" % i, odds=1.4)
                for i in range(5)]
        a = exact_row("sr:match:a", odds=1.5)
        built = {"steady_5": built_info(legs)}
        verdicts = [exact_row("sr:match:f%d" % i, odds=1.4)
                    for i in range(5)] + [a]
        record = self.complete(built, verdicts)
        self.assertEqual(record["exact_uncovered"], [], record)
        self.assertIn("sr:match:a", self.ids(built, "steady_5"))
        self.assertEqual(len(built["steady_5"]["legs"]), 6)

    def test_displace_sole_exact_to_headroom_frees_lottery(self):
        # Lottery full at 50 sole exact legs. A below clean
        # floor final is Lottery only. One Lottery leg is
        # clean eligible with a lawful empty clean home, so
        # completion moves that leg to its clean home and
        # places the final in the freed Lottery slot. Neither
        # final is erased.
        legs = [exact_row("sr:match:f%d" % i) for i in range(50)]
        a = exact_row("sr:match:a", lb_ev=-0.30,
                      lower_bound_ev=-0.30)
        built = {
            "lottery_ticket": built_info(legs),
            "steady_5": built_info([]),
        }
        verdicts = [exact_row("sr:match:f%d" % i)
                    for i in range(50)] + [a]
        record = self.complete(built, verdicts)
        self.assertEqual(record["exact_uncovered"], [], record)
        self.assertEqual(record["exact_covered"], 51, record)
        self.assertIn("sr:match:a",
                      self.ids(built, "lottery_ticket"))
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 50)
        self.assertEqual(len(built["steady_5"]["legs"]), 1)
        moved = built["steady_5"]["legs"][0]["eventId"]
        self.assertNotIn(moved, self.ids(built, "lottery_ticket"))

    def test_displacement_ceiling_judged_on_swap_not_add(self):
        # steady_5 full at cap 8, combined 9.41 under ceiling
        # 10, every leg sole exact. The Over final moves
        # lawfully to empty goal_rush, and swapping the
        # uncovered Double Chance final into its slot keeps
        # combined at 9.41. Judging the hypothetical addition
        # on top, combined 14.12, must not refuse the lawful
        # displacement.
        legs = [exact_row("sr:match:f%d" % i, odds=1.3)
                for i in range(7)]
        over = exact_row(
            "sr:match:over", market="Over/Under",
            specifier="total=1.5", outcome="Over 1.5", odds=1.5)
        legs.append(dict(over))
        a = exact_row("sr:match:a", odds=1.5)
        built = {
            "steady_5": built_info(legs),
            "goal_rush": built_info([]),
        }
        verdicts = [exact_row("sr:match:f%d" % i, odds=1.3)
                    for i in range(7)] + [over, a]
        record = self.complete(built, verdicts)
        self.assertEqual(record["exact_uncovered"], [], record)
        self.assertIn("sr:match:a", self.ids(built, "steady_5"))
        self.assertIn("sr:match:over",
                      self.ids(built, "goal_rush"))


if __name__ == "__main__":
    unittest.main()
