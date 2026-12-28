"""Lane 4850 hybrid fix 3: event key, kickoff, canonical order.

Failing first on lane 4834 production: a huge integer event
raises ValueError on string conversion before the length
bound, a hostile kickoff raises in ranking, canonical form
for two deep keys depends on insertion order, and a huge
integer odds raises on float conversion. After the fix the
builder never raises on these shapes. Event identity keeps
the settled frozen record shape: a bounded integer event and
its text form are the same event, normalised once, while
market, outcome and specifier stay exact text.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from best40_builder import _canonical, build_best40  # noqa: E402


def leg(engine, event="E1", **kw):
    """One honest engine leg, hostile fields by keyword."""
    data = {"engine": engine, "event_id": event, "market": "1X2",
            "specifier": "", "outcome": "Home", "odds": 1.8,
            "probability": 0.7, "kickoff": "2026-12-28T12:00:00"}
    if engine == "oracle":
        data.update(data_tier=1, story_family="result",
                    story_strength=0.8, p_stats=0.7, delta_p=0.05)
    data.update(kw)
    return data


class BoomStr:
    """Value whose text conversion raises, hostile kickoff."""

    def __str__(self):
        raise RuntimeError("boom")

    __repr__ = __str__


def deep_tuple(depth):
    """Nested empty tuple, canonical form hits the depth bound."""
    value = ()
    for _ in range(depth):
        value = (value,)
    return value


class HybridFix3Test(unittest.TestCase):
    """Lane 4845 blockers, one test each plus honest shapes."""

    def test_huge_integer_event_counts_malformed_never_raises(self):
        huge = 10 ** 5000
        out = build_best40(
            [{"goat": leg("goat", event=huge), "oracle": None},
             {"goat": None, "oracle": leg("oracle", event=huge)}],
            [{"source": "arbiter_final", "engine": "arbiter",
              "event_id": huge, "market": "1X2", "specifier": "",
              "outcome": "Home", "odds": 1.8, "probability": 0.7,
              "kickoff": "2026-12-28T12:00:00"}])
        self.assertEqual(out["goat_best_40"]["legs"], [])
        self.assertEqual(out["goat_best_40"]["census"]["malformed"], 1)
        self.assertEqual(out["oracle_best_40"]["legs"], [])
        self.assertEqual(
            out["oracle_best_40"]["census"]["malformed"], 1)
        self.assertEqual(out["arbiter_best_40"]["legs"], [])
        self.assertEqual(out["agreement_best_40"]["census"]["exact"], 0)

    def test_integer_event_and_text_form_are_one_event(self):
        # Settled frozen record shape, named in the header: the
        # integer form normalises to its text form once, so the
        # pair is one exact agreement, never two fixtures.
        out = build_best40(
            [{"goat": leg("goat", event=123),
              "oracle": leg("oracle", event="123")}], [])
        self.assertEqual(out["agreement_best_40"]["census"]["exact"], 1)
        self.assertEqual(
            out["agreement_best_40"]["legs"][0]["event_id"], "123")
        self.assertEqual(
            out["goat_best_40"]["legs"][0]["event_id"], "123")

    def test_non_text_market_still_never_exact(self):
        out = build_best40(
            [{"goat": leg("goat", market=123),
              "oracle": leg("oracle", market="123")}], [])
        self.assertEqual(out["agreement_best_40"]["census"]["exact"], 0)
        self.assertEqual(out["goat_best_40"]["legs"], [])

    def test_hostile_kickoff_ranks_last_never_raises(self):
        out = build_best40(
            [{"goat": leg("goat", event="E1", kickoff=BoomStr()),
              "oracle": None},
             {"goat": leg("goat", event="E2"), "oracle": None}], [])
        events = [row["event_id"]
                  for row in out["goat_best_40"]["legs"]]
        self.assertEqual(events, ["E2", "E1"])

    def test_canonical_deep_keys_order_under_shuffle(self):
        key_a, key_b = deep_tuple(40), deep_tuple(41)
        row_a = {"goat": leg("goat"), "oracle": None,
                 "extra": {key_a: "A", key_b: "B"}}
        row_b = {"goat": leg("goat"), "oracle": None,
                 "extra": {key_b: "B", key_a: "A"}}
        self.assertEqual(_canonical(row_a), _canonical(row_b))
        first = build_best40([row_a, row_b], [])
        second = build_best40([row_b, row_a], [])
        self.assertEqual(
            first["goat_best_40"]["census"]["duplicate_fixtures"], 1)
        self.assertEqual(first["goat_best_40"]["legs"],
                         second["goat_best_40"]["legs"])

    def test_huge_integer_odds_counts_malformed_never_raises(self):
        out = build_best40(
            [{"goat": leg("goat", odds=10 ** 5000), "oracle": None},
             {"goat": leg("goat", event="E2",
                          probability=10 ** 5000),
              "oracle": None}], [])
        self.assertEqual(out["goat_best_40"]["legs"], [])
        self.assertEqual(out["goat_best_40"]["census"]["malformed"], 2)


if __name__ == "__main__":
    unittest.main()
