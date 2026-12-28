"""Lane 4936: Best 40 allowlist security fix.

Failing first on lane 4913 production, lane 4932 blockers:
kept text fields echo bidi, control, zero width and default
ignorable shapes verbatim, and finite numeric fields have no
sane upper bound, so odds 1e308 builds and combined odds
overflow to infinity. After the fix leg cleaning refuses
display spoofing text at the shared root and bounds every
kept numeric field by a named range. Honest accented and
decomposed text stays lawful.
"""
import json
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import best40_replay  # noqa: E402
from best40_builder import build_best40  # noqa: E402

SPOOFS = ["\u202e", "\u200b", "\u00ad", "\n", "\u2028",
          "\u034f", "\ufe0f", "\u17b4", "\U000e0100", "\u3164",
          "\u2800", "\x01", "\u2066"]


def leg(engine="goat", event="1", **kw):
    data = {"engine": engine, "event_id": event, "market": "1X2",
            "specifier": "", "outcome": "Home", "odds": 1.9,
            "probability": 0.6, "market_id": "m1",
            "kickoff": "2026-12-28T20:00",
            "booking_identity_fault": None}
    if engine == "oracle":
        data.update(data_tier=0, story_family="f",
                    story_strength=0.7, p_stats=0.6, delta_p=0.1,
                    rankable=True, unrankable_reason=None)
    data.update(kw)
    return data


def row(goat=None, oracle=None):
    return {"goat": goat, "oracle": oracle,
            "agreement": {"stamped": True, "strong": True}}


def final(**kw):
    data = leg("arbiter", **kw)
    data.update(source="arbiter_final", chosen_engine="goat")
    return data


class TextSpoofTest(unittest.TestCase):
    def test_identity_spoof_excludes_counted(self):
        for spoof in SPOOFS:
            for field in ("market", "outcome", "specifier",
                          "event_id"):
                value = "Home" + spoof if field != "specifier" \
                    else "1.5" + spoof
                out = build_best40(
                    [row(leg("goat", **{field: value}))], [])
                self.assertEqual(
                    out["goat_best_40"]["legs"], [],
                    (field, repr(spoof)))
                self.assertGreaterEqual(
                    out["goat_best_40"]["census"]["malformed"], 1)

    def test_market_id_spoof_identity_fault(self):
        for spoof in SPOOFS:
            out = build_best40(
                [row(leg("goat", market_id="m" + spoof))], [])
            self.assertEqual(out["goat_best_40"]["legs"], [])
            self.assertGreaterEqual(
                out["goat_best_40"]["census"]["identity_fault"], 1)

    def test_kickoff_and_family_spoof_drop_not_echo(self):
        for spoof in SPOOFS:
            out = build_best40([row(
                leg("goat", kickoff="2026" + spoof),
                leg("oracle", story_family="f" + spoof))], [])
            goat = out["goat_best_40"]["legs"]
            self.assertTrue(goat)
            self.assertNotIn("kickoff", goat[0])
            # Family dropped, Oracle leg unrankable named.
            self.assertEqual(out["oracle_best_40"]["legs"], [])
            json.dumps(out, allow_nan=False)

    def test_honest_accented_decomposed_kept(self):
        out = build_best40([row(leg(
            "goat", market="Cafe\u0301 \u00c9quipe",
            outcome="Z\u00fcrich"))], [])
        legs = out["goat_best_40"]["legs"]
        self.assertEqual(len(legs), 1)
        self.assertEqual(legs[0]["outcome"], "Z\u00fcrich")


class NumericBoundTest(unittest.TestCase):
    def test_odds_cap_and_combined_finite(self):
        out = build_best40([row(leg("goat", odds=1e308))], [])
        self.assertEqual(out["goat_best_40"]["legs"], [])
        rows = [row(leg("goat", str(i), odds=1_000_000.0))
                for i in range(40)]
        legs = build_best40(rows, [])["goat_best_40"]["legs"]
        self.assertEqual(len(legs), 40)
        combined = math.prod(item["odds"] for item in legs)
        self.assertTrue(math.isfinite(combined))

    def test_edge_and_lower_bound_dropped(self):
        out = build_best40(
            [row(leg("goat", edge=1e308))],
            [final(lower_bound_ev=1e308)])
        self.assertNotIn("edge",
                         out["goat_best_40"]["legs"][0])
        self.assertNotIn("lower_bound_ev",
                         out["arbiter_best_40"]["legs"][0])

    def test_oracle_rank_numbers_bounded_agreement_too(self):
        out = build_best40([row(
            leg("goat"),
            leg("oracle", p_stats=1e308, delta_p=1e308,
                story_strength=1e308, data_tier=10 ** 200))], [])
        self.assertEqual(out["oracle_best_40"]["legs"], [])
        agreement = out["agreement_best_40"]["legs"]
        self.assertTrue(agreement)
        for name in ("p_stats", "delta_p", "story_strength",
                     "data_tier"):
            self.assertNotIn(name, agreement[0], name)
        json.dumps(out, allow_nan=False)

    def test_honest_numbers_kept(self):
        out = build_best40([row(leg("goat", edge=0.14),
                                leg("oracle"))],
                           [final(lower_bound_ev=-0.1)])
        self.assertEqual(
            out["goat_best_40"]["legs"][0]["edge"], 0.14)
        self.assertEqual(
            out["oracle_best_40"]["legs"][0]["p_stats"], 0.6)
        self.assertEqual(
            out["arbiter_best_40"]["legs"][0]["lower_bound_ev"],
            -0.1)


class ReplayMirrorTest(unittest.TestCase):
    def test_replay_pool_mirrors_spoof_and_odds(self):
        record = {"fixtures": [{
            "event_id": "1",
            "engine_legs": {
                "goat": leg("goat", market="1X2\u202e"),
                "oracle": leg("oracle", odds=1e308)},
            "agreement": {"stamped": True}}],
            "final_picks": []}
        out = best40_replay.replay_best40(record)
        self.assertEqual(out["pools"]["goat"], 0)
        self.assertEqual(out["pools"]["oracle"], 0)
        self.assertEqual(out["codes_booked"], 0)


if __name__ == "__main__":
    unittest.main()
