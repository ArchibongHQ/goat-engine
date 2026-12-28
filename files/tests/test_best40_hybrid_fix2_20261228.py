"""Lane 4831 hybrid fix 2: canonical safety, identity exactness.

Failing first on lane 4821 production: deep nesting and hostile
repr raise out of build_best40, and a non text market coerces
into exact agreement. After the fix shape never raises and
exact identity means exact text identity.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from best40_builder import build_best40  # noqa: E402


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


class Boom:
    """Value whose repr raises, hostile extra field shape."""

    def __repr__(self):
        raise RuntimeError("boom")


class HybridFix2Test(unittest.TestCase):
    """Canonical form and identity gate, lane 4828 blockers."""

    def test_deep_nesting_builds(self):
        deep = cur = {}
        for _ in range(3000):
            cur["n"] = {}
            cur = cur["n"]
        row = {"goat": leg("goat"), "oracle": None, "extra": deep}
        out = build_best40([row], [])
        self.assertEqual(len(out["goat_best_40"]["legs"]), 1)

    def test_hostile_repr_builds(self):
        row = {"goat": leg("goat"), "oracle": None, "extra": Boom()}
        twin = {"goat": leg("goat", probability=0.6),
                "oracle": None}
        out = build_best40([row, twin], [])
        self.assertEqual(len(out["goat_best_40"]["legs"]), 1)

    def test_market_type_never_exact(self):
        row = {"goat": leg("goat", market=123),
               "oracle": leg("oracle", market="123")}
        out = build_best40([row], [])
        self.assertEqual(
            out["agreement_best_40"]["census"]["exact"], 0)
        self.assertEqual(len(out["goat_best_40"]["legs"]), 0)

    def test_outcome_and_specifier_type_never_exact(self):
        for field, bad, good in (("outcome", 1, "1"),
                                 ("specifier", 0, "0")):
            row = {"goat": leg("goat", **{field: bad}),
                   "oracle": leg("oracle", **{field: good})}
            out = build_best40([row], [])
            self.assertEqual(
                out["agreement_best_40"]["census"]["exact"], 0,
                field)
            self.assertEqual(len(out["goat_best_40"]["legs"]), 0,
                             field)

    def test_honest_exact_agreement_still_builds(self):
        row = {"goat": leg("goat"), "oracle": leg("oracle")}
        out = build_best40([row], [])
        self.assertEqual(
            out["agreement_best_40"]["census"]["exact"], 1)
        self.assertEqual(
            len(out["agreement_best_40"]["legs"]), 1)


if __name__ == "__main__":
    unittest.main()
