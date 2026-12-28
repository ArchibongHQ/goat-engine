"""Lane 4873 hybrid fix 4: subclass shapes never raise or lie.

Failing first on lane 4862 production: hostile int, float and
str subclasses raise in event, odds, probability, market and
hash paths, and a lying int subclass invents identity text.
After the fix only plain int, float, str and dict shapes read
as lawful values. A subclass counts malformed or unrankable
with the reason named, and honest plain values still build.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from best40_builder import build_best40  # noqa: E402
from best40_replay import replay_best40  # noqa: E402


class EvilInt(int):
    """Integer whose text form raises."""

    def __str__(self):
        raise RuntimeError("evil str")

    __repr__ = __str__


class LyingInt(int):
    """Integer whose magnitude and text form lie."""

    def __abs__(self):
        return 1

    def __str__(self):
        return "x" * 5000


class EvilAbs(int):
    """Integer whose magnitude raises."""

    def __abs__(self):
        raise RuntimeError("evil abs")


class EvilFloat(float):
    """Float whose comparisons raise."""

    def __lt__(self, other):
        raise RuntimeError("evil lt")

    def __le__(self, other):
        raise RuntimeError("evil le")


class EvilStr(str):
    """Text whose hash raises."""

    def __hash__(self):
        raise RuntimeError("evil hash")


class EvilDict(dict):
    """Dict whose reads raise."""

    def get(self, *args):
        raise RuntimeError("evil get")


def leg(engine="goat", event="e1", **kw):
    """One honest engine leg, hostile fields by keyword."""
    data = {"engine": engine, "event_id": event, "market": "1X2",
            "specifier": "", "outcome": "Home", "odds": 2.0,
            "probability": 0.6, "kickoff": "2026-12-28T12:00:00Z"}
    if engine == "oracle":
        data.update(data_tier=1, story_family="result",
                    story_strength=0.8, p_stats=0.7, delta_p=0.05)
    data.update(kw)
    return data


def row(goat=None, oracle=None):
    """One fixture row in builder shape."""
    return {"goat": goat, "oracle": oracle, "agreement": None}


class BuilderSubclassShapes(unittest.TestCase):
    """Subclass identity and number shapes count malformed."""

    def test_evil_int_event_malformed_never_exact(self):
        built = build_best40(
            [row(leg(event=EvilInt(123)),
                 leg(engine="oracle", event="123"))], [])
        self.assertEqual(
            built["agreement_best_40"]["census"]["exact"], 0)
        self.assertEqual(
            built["goat_best_40"]["census"]["malformed"], 1)

    def test_lying_and_evil_abs_int_event_malformed(self):
        for event in (LyingInt(123), EvilAbs(5)):
            census = build_best40(
                [row(leg(event=event))], []
            )["goat_best_40"]["census"]
            self.assertEqual(census["malformed"], 1)

    def test_evil_number_shapes_malformed(self):
        for field, value in (("odds", EvilAbs(2)),
                             ("odds", EvilFloat(1.9)),
                             ("probability", EvilFloat(0.6)),
                             ("probability", EvilAbs(1))):
            census = build_best40(
                [row(leg(**{field: value}))], []
            )["goat_best_40"]["census"]
            self.assertEqual(census["malformed"], 1, field)

    def test_evil_str_identity_malformed(self):
        for field in ("event_id", "market", "outcome",
                      "specifier", "engine"):
            census = build_best40(
                [row(leg(**{field: EvilStr("123")}),
                     leg(engine="oracle", event="123"))], []
            )["goat_best_40"]["census"]
            self.assertTrue(
                census["malformed"] + census["unknown_origin"],
                field)

    def test_evil_dict_leg_malformed(self):
        census = build_best40(
            [row(EvilDict(leg()))], []
        )["goat_best_40"]["census"]
        self.assertEqual(census["malformed"], 1)

    def test_evil_rank_shapes_unrankable_named(self):
        built = build_best40(
            [row(None, leg(engine="oracle",
                           data_tier=EvilAbs(1),
                           story_family=EvilStr("result")))], [])
        oracle = built["oracle_best_40"]
        self.assertEqual(oracle["census"]["unrankable"], 1)
        self.assertEqual(
            oracle["census"]["unrankable_reasons"],
            {"data_tier": 1, "story_family": 1})
        self.assertEqual(oracle["legs"], [])

    def test_honest_plain_values_still_exact(self):
        built = build_best40(
            [row(leg(event=123),
                 leg(engine="oracle", event="123"))], [])
        self.assertEqual(
            built["agreement_best_40"]["census"]["exact"], 1)


class ReplaySubclassShapes(unittest.TestCase):
    """Replay applies the same plain shape rule."""

    def test_subclass_leg_counts_malformed(self):
        record = {"fixtures": [{
            "event_id": "e1",
            "engine_legs": {
                "goat": leg(event=EvilInt(123)),
                "oracle": leg(engine="oracle",
                              odds=EvilFloat(1.9))}}],
            "final_picks": []}
        pools = replay_best40(record)["pools"]
        self.assertEqual(
            (pools["goat"], pools["goat_malformed"]), (0, 1))
        self.assertEqual(
            (pools["oracle"], pools["oracle_malformed"]), (0, 1))

    def test_subclass_final_counts_malformed(self):
        final = leg(engine="arbiter", market=EvilStr("1X2"))
        final.update(source="arbiter_final", chosen_engine="goat")
        pools = replay_best40(
            {"fixtures": [], "final_picks": [final]})["pools"]
        self.assertEqual(pools["arbiter_finals"], 0)
        self.assertEqual(pools["arbiter_finals_malformed"], 1)


if __name__ == "__main__":
    unittest.main()
