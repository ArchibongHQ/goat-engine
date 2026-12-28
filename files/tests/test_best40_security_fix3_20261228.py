"""Lane 4862 security fix 3: replay number bound, rank echo.

Failing first on lane 4850 production: replay huge integer
odds or probability raises OverflowError in its number check,
in persisted legs, frozen cards and Arbiter finals alike, and
a huge integer data tier, story strength or edge rides through
the builder into output legs where serialising it raises.
After the fix replay counts those legs malformed, the builder
names a huge tier unrankable, and known numeric fields never
echo a huge integer. Lane 4855 blockers closed by lane 4850
stay closed: builder huge event, huge odds, hostile kickoff,
and the settled integer event shape.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from best40_builder import build_best40  # noqa: E402
from best40_replay import replay_best40  # noqa: E402

HUGE = 10 ** 10001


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


def record(fixtures=None, finals=None):
    """Frozen record shape replay reads."""
    return {"fixtures": fixtures or [], "final_picks": finals or []}


def fixture(goat=None, oracle=None):
    """One fixture row with slice 1 engine legs."""
    return {"event_id": "e1",
            "engine_legs": {"goat": goat, "oracle": oracle}}


class ReplayNumberBound(unittest.TestCase):
    """Huge integer numbers count malformed, never raise."""

    def test_persisted_huge_odds_and_probability(self):
        for field in ("odds", "probability"):
            pools = replay_best40(record(
                [fixture(goat=leg(**{field: HUGE}))]))["pools"]
            self.assertEqual(pools["goat"], 0, field)
            self.assertEqual(pools["goat_malformed"], 1, field)

    def test_card_huge_odds_and_rank_fields(self):
        card = {"decision": "pick", "engine": "oracle",
                "leg": {"market_name": "1X2", "outcome": "Home"},
                "odds": HUGE, "probability": 0.6,
                "core": {"oracle_data_tier": 1,
                         "oracle_story_family": "result",
                         "oracle_story_strength": HUGE,
                         "oracle_p_stats": HUGE,
                         "oracle_delta_p": HUGE}}
        pools = replay_best40(record(
            [{"event_id": "e1", "oracle_card": card}]))["pools"]
        self.assertEqual(pools["oracle"], 0)
        self.assertEqual(pools["oracle_malformed"], 1)

    def test_final_huge_odds(self):
        final = leg(engine="arbiter", odds=HUGE)
        final.update(source="arbiter_final", chosen_engine="goat")
        pools = replay_best40(record(finals=[final]))["pools"]
        self.assertEqual(pools["arbiter_finals"], 0)
        self.assertEqual(pools["arbiter_finals_malformed"], 1)

    def test_honest_numbers_still_pool(self):
        pools = replay_best40(record(
            [fixture(goat=leg(), oracle=leg(engine="oracle"))])
        )["pools"]
        self.assertEqual((pools["goat"], pools["oracle"]), (1, 1))


class BuilderRankEcho(unittest.TestCase):
    """Known numeric fields never echo a huge integer."""

    def test_huge_tier_unrankable_named(self):
        row = build_best40(
            [{"goat": None,
              "oracle": leg(engine="oracle", data_tier=HUGE)}],
            [])["oracle_best_40"]
        self.assertEqual(row["census"]["unrankable"], 1)
        self.assertEqual(
            row["census"]["unrankable_reasons"], {"data_tier": 1})
        self.assertEqual(row["legs"], [])

    def test_huge_strength_and_edge_not_echoed(self):
        built = build_best40(
            [{"goat": leg(edge=HUGE),
              "oracle": leg(engine="oracle",
                            story_strength=HUGE)}], [])
        goat = built["goat_best_40"]["legs"][0]
        self.assertNotIn("edge", goat)
        oracle = built["oracle_best_40"]["legs"][0]
        self.assertNotIn("story_strength", oracle)

    def test_huge_rank_numbers_not_echoed(self):
        row = build_best40(
            [{"goat": None,
              "oracle": leg(engine="oracle", p_stats=HUGE,
                            delta_p=HUGE)}],
            [])["oracle_best_40"]
        self.assertEqual(row["census"]["unrankable"], 1)
        self.assertEqual(row["legs"], [])


class Lane4855ClosedStaysClosed(unittest.TestCase):
    """Lane 4850 closures verified on this stack."""

    def test_builder_huge_event_and_odds_malformed(self):
        for hostile in (leg(event=HUGE), leg(odds=HUGE),
                        leg(probability=HUGE)):
            census = build_best40(
                [{"goat": hostile, "oracle": None}],
                [])["goat_best_40"]["census"]
            self.assertEqual(census["malformed"], 1)

    def test_integer_event_settled_shape_exact(self):
        agreement = replay_best40(record([fixture(
            goat=leg(event=123),
            oracle=leg(engine="oracle", event="123"))])
        )["agreement"]
        self.assertEqual(agreement["exact"], 1)


if __name__ == "__main__":
    unittest.main()
