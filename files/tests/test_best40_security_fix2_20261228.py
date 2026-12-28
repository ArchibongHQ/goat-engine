"""Lane 4834: huge integer identity and chosen_engine fail closed.

A huge integer event identity is refused by magnitude before
any text conversion, in leg, fixture, final, and comparison
shapes. An unhashable or oversized chosen_engine on an
Arbiter final never crashes census and never echoes.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import best40_replay as replay  # noqa: E402

HUGE = 10 ** 10000


def leg(**kw):
    base = {"engine": "goat", "event_id": "e1", "market": "M",
            "specifier": "", "outcome": "O", "odds": 2.0,
            "probability": 0.6, "kickoff": "2026-12-28T12:00:00Z"}
    base.update(kw)
    return base


def final(**kw):
    base = {"source": "arbiter_final", "event_id": "e1",
            "market": "M", "specifier": "", "outcome": "O",
            "odds": 2.0, "probability": 0.6}
    base.update(kw)
    return base


class SecurityFix2Test(unittest.TestCase):
    def test_huge_int_leg_malformed_no_crash(self):
        result = replay.replay_best40(
            {"fixtures": [{"event_id": "e1", "engine_legs":
                           {"goat": leg(event_id=HUGE)}}]})
        self.assertEqual(result["pools"]["goat"], 0)
        self.assertEqual(result["pools"]["goat_malformed"], 1)
        self.assertEqual(result["codes_booked"], 0)

    def test_huge_int_fixture_no_crash(self):
        result = replay.replay_best40(
            {"fixtures": [{"event_id": HUGE},
                          {"event_id": HUGE}]})
        self.assertEqual(result["codes_booked"], 0)
        self.assertLess(len(json.dumps(result)), 20000)

    def test_huge_int_card_fixture_no_crash(self):
        card = {"decision": "pick", "engine": "goat", "odds": 2.0,
                "probability": 0.6,
                "leg": {"market_name": "M", "outcome": "O",
                        "specifier": ""}}
        result = replay.replay_best40(
            {"fixtures": [{"event_id": HUGE, "goat_card": card}]})
        self.assertEqual(result["pools"]["goat"], 0)
        self.assertEqual(result["pools"]["goat_malformed"], 1)

    def test_huge_int_final_malformed_no_crash(self):
        result = replay.replay_best40(
            {"fixtures": [], "final_picks": [final(event_id=HUGE)]})
        self.assertEqual(result["pools"]["arbiter_finals"], 0)
        self.assertEqual(
            result["pools"]["arbiter_finals_malformed"], 1)

    def test_huge_int_comparison_skipped_no_crash(self):
        result = replay.replay_best40(
            {"fixtures": [{"event_id": "e1", "engine_legs":
                           {"goat": leg()}}]},
            comparison_sets={"lottery_ticket": [
                {"event_id": HUGE, "market": "M", "specifier": "",
                 "outcome": "O"}]})
        self.assertFalse(
            result["comparisons"]["lottery_ticket"]["identical"])

    def test_chosen_engine_unhashable_no_crash_no_echo(self):
        result = replay.replay_best40(
            {"fixtures": [],
             "final_picks": [final(chosen_engine=["goat"])]})
        self.assertEqual(result["pools"]["arbiter_finals"], 1)
        split = result["categories"]["arbiter_best_40"][
            "census"]["chosen_engine_split"]
        self.assertEqual(split, {"goat": 0, "oracle": 0})

    def test_chosen_engine_oversized_not_echoed(self):
        big = "x" * 100000
        result = replay.replay_best40(
            {"fixtures": [],
             "final_picks": [final(chosen_engine=big)]})
        self.assertNotIn(big, json.dumps(result))
        self.assertLess(len(json.dumps(result)), 20000)

    def test_honest_int_identity_and_chosen_engine(self):
        result = replay.replay_best40(
            {"fixtures": [{"event_id": 12345, "engine_legs":
                           {"goat": leg(event_id=12345)}}],
             "final_picks": [final(event_id=12345,
                                   chosen_engine="goat")]})
        self.assertEqual(result["pools"]["goat"], 1)
        self.assertEqual(result["pools"]["arbiter_finals"], 1)
        split = result["categories"]["arbiter_best_40"][
            "census"]["chosen_engine_split"]
        self.assertEqual(split["goat"], 1)


if __name__ == "__main__":
    unittest.main()
