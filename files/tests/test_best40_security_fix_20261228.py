"""Lane 4821: replay hostile identity shapes fail closed.

Unhashable or unbounded identity text counts malformed and
never echoes; non dict rows count in census; replay never
raises on shape and books zero codes.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import best40_replay as replay  # noqa: E402


def leg(**kw):
    base = {"engine": "goat", "event_id": "e1", "market": "M",
            "specifier": "", "outcome": "O", "odds": 2.0,
            "probability": 0.6, "kickoff": "2026-12-28T12:00:00Z"}
    base.update(kw)
    return base


def record(goat_leg):
    return {"fixtures": [{"event_id": "e1",
                          "engine_legs": {"goat": goat_leg}}]}


class SecurityFixTest(unittest.TestCase):
    def test_unhashable_identity_malformed_no_crash(self):
        for bad in (leg(market=["M"]), leg(outcome={"x": 1}),
                    leg(specifier=["s"]), leg(event_id={"a": 1})):
            result = replay.replay_best40(record(bad))
            self.assertEqual(result["codes_booked"], 0)
            self.assertEqual(result["pools"]["goat"], 0)
            self.assertEqual(result["pools"]["goat_malformed"], 1)
            self.assertEqual(
                result["categories"]["goat_best_40"]["legs"], 0)

    def test_unbounded_identity_not_echoed(self):
        big = "A" * 1000000
        result = replay.replay_best40(record(leg(market=big)))
        self.assertEqual(result["pools"]["goat_malformed"], 1)
        self.assertLess(len(json.dumps(result)), 20000)
        self.assertNotIn(big, json.dumps(result))

    def test_non_dict_rows_counted(self):
        result = replay.replay_best40(
            {"fixtures": [42, "x", None],
             "final_picks": [42, "x"]})
        self.assertEqual(result["pools"]["fixtures_malformed"], 3)
        self.assertEqual(
            result["pools"]["arbiter_finals_malformed"], 2)

    def test_non_list_containers_counted_once(self):
        result = replay.replay_best40(
            {"fixtures": "no", "final_picks": {"a": 1}})
        self.assertEqual(result["pools"]["fixtures_malformed"], 1)
        self.assertEqual(
            result["pools"]["arbiter_finals_malformed"], 1)
        self.assertEqual(result["fixtures"], 0)

    def test_comparison_unhashable_skipped(self):
        result = replay.replay_best40(
            record(leg()),
            comparison_sets={"lottery_ticket": [
                {"event_id": "e1", "market": ["M"],
                 "specifier": "", "outcome": "O"}]})
        self.assertEqual(result["codes_booked"], 0)
        self.assertFalse(
            result["comparisons"]["lottery_ticket"]["identical"])

    def test_honest_leg_still_replays(self):
        result = replay.replay_best40(record(leg()))
        self.assertEqual(result["pools"]["goat"], 1)
        self.assertEqual(
            result["categories"]["goat_best_40"]["legs"], 1)


if __name__ == "__main__":
    unittest.main()
