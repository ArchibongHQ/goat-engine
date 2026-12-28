"""Lane 4887 hybrid fix 5: hostile truthiness shapes.

Failing first on lane 4876 production: a value whose bool
raises escapes the builder and replay wherever truthiness is
tested on supplied data, in booking_identity_fault, in the
fixtures and finals containers, in comparison leg sets and
identity fields, and in card market, outcome, specifier and
story family reads. After the fix plain shape checks run
before any truthiness test, a hostile fault value fails
closed as a named fault, hostile containers read empty or
malformed, and honest exact agreement still builds. Known
field echo from lane 4882 stays fixed by lane 4876.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from best40_builder import build_best40  # noqa: E402
from best40_replay import replay_best40  # noqa: E402


class EvilBool:
    def __bool__(self):
        raise RuntimeError("evil bool")


class EvilList(list):
    def __iter__(self):
        raise RuntimeError("evil iter")

    def __bool__(self):
        raise RuntimeError("evil bool")


def leg(engine="goat", event="1", **kw):
    data = {"engine": engine, "event_id": event, "market": "1X2",
            "specifier": "", "outcome": "Home", "odds": 1.9,
            "probability": 0.6, "kickoff": "2026-12-28T20:00"}
    if engine == "oracle":
        data.update(data_tier=0, story_family="f",
                    p_stats=0.6, delta_p=0.1)
    data.update(kw)
    return data


def row(goat=None, oracle=None):
    return {"goat": goat, "oracle": oracle, "agreement": None}


class TruthinessTest(unittest.TestCase):
    def test_honest_exact_and_known_fields(self):
        out = build_best40([row(leg("goat", 123),
                                leg("oracle", "123"))], [])
        self.assertEqual(
            len(out["agreement_best_40"]["legs"]), 1)
        out = build_best40(
            [row(leg("goat", "1", kickoff=10 ** 5000))], [])
        json.dumps(out)

    def test_builder_hostile_fault_fails_closed(self):
        out = build_best40(
            [row(leg("goat", "1",
                     booking_identity_fault=EvilBool()))], [])
        self.assertEqual(out["goat_best_40"]["legs"], [])
        self.assertEqual(
            out["goat_best_40"]["census"]["identity_fault"], 1)

    def test_builder_hostile_containers(self):
        for fixtures, finals in ((EvilBool(), []),
                                 (EvilList([]), []),
                                 ([], EvilBool()),
                                 ([], EvilList([]))):
            out = build_best40(fixtures, finals)
            self.assertEqual(out["goat_best_40"]["legs"], [])
            self.assertEqual(out["arbiter_best_40"]["legs"], [])

    def test_replay_hostile_fault_and_containers(self):
        fixture = {"event_id": "1", "engine_legs": {
            "goat": leg("goat", "1",
                        booking_identity_fault=EvilBool()),
            "oracle": None, "agreement": {}}}
        out = replay_best40({"fixtures": [fixture],
                             "final_picks": []})
        self.assertEqual(out["pools"]["goat"], 0)
        out = replay_best40({"fixtures": EvilList([]),
                             "final_picks": []})
        self.assertEqual(out["pools"]["fixtures_malformed"], 1)

    def test_replay_comparison_hostile(self):
        for supplied in (EvilList([]), EvilBool()):
            out = replay_best40(
                {"fixtures": [], "final_picks": []},
                {"lottery_ticket": supplied})
            self.assertEqual(
                out["comparisons"]["lottery_ticket"]["state"],
                "compared")
        out = replay_best40(
            {"fixtures": [], "final_picks": []},
            {"lottery_ticket": [{"event_id": EvilBool(),
                                 "market": "1X2", "specifier": "",
                                 "outcome": "Home"}]})
        self.assertEqual(out["codes_booked"], 0)

    def test_replay_card_hostile_fields(self):
        card = {"event_id": "1", "goat_card": {
            "decision": "pick", "engine": "goat", "odds": 1.9,
            "probability": 0.6,
            "leg": {"market_name": EvilBool(),
                    "outcome": "Home", "specifier": EvilBool()}},
            "oracle_card": None}
        out = replay_best40({"fixtures": [card],
                             "final_picks": []})
        self.assertEqual(out["pools"]["goat"], 0)
        self.assertEqual(out["pools"]["goat_malformed"], 1)
        card2 = {"event_id": "1", "goat_card": None,
                 "oracle_card": {
                     "decision": "pick", "engine": "oracle",
                     "odds": 1.9, "probability": 0.6,
                     "leg": {"market_name": "1X2",
                             "outcome": "Home", "specifier": ""},
                     "core": {"oracle_data_tier": 0,
                              "oracle_story_family": EvilBool(),
                              "oracle_story_code": "f",
                              "oracle_p_stats": 0.6,
                              "oracle_delta_p": 0.1}}}
        out = replay_best40({"fixtures": [card2],
                             "final_picks": []})
        self.assertEqual(out["pools"]["oracle"], 1)


if __name__ == "__main__":
    unittest.main()
