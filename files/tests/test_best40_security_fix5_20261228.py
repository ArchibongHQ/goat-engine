"""Lane 4894 security fix 5: rankable and chosen_engine echo.

Failing first on lane 4887 production: rankable and
chosen_engine are read by the rank gate and Arbiter census
but never cleaned in leg cleaning, so a huge integer,
hostile, long or infinity value echoes into Oracle,
agreement and Arbiter legs and strict json serialising
raises. After the fix only a plain boolean rankable and
only exact goat or oracle chosen_engine text travel, every
other shape drops at the shared root, and honest values
keep their meaning.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from best40_builder import build_best40  # noqa: E402

HUGE = 10 ** 10001


class Bad:
    def __repr__(self):
        raise RuntimeError("boom")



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


def strict(out):
    json.dumps(out, allow_nan=False)


class RankableChosenTest(unittest.TestCase):
    def test_unclean_rankable_drops_oracle_and_agreement(self):
        for value in (HUGE, Bad(), "x" * 100000, float("inf"),
                      float("nan"), 1, 0, "true", ["yes"], None):
            out = build_best40(
                [row(leg("goat"),
                     leg("oracle", rankable=value))], [])
            strict(out)
            for key in ("oracle_best_40", "agreement_best_40"):
                legs = out[key]["legs"]
                self.assertEqual(len(legs), 1, (key, value))
                self.assertNotIn("rankable", legs[0])

    def test_honest_rankable_kept_and_gate_names_false(self):
        out = build_best40(
            [row(None, leg("oracle", rankable=True))], [])
        strict(out)
        self.assertIs(
            out["oracle_best_40"]["legs"][0]["rankable"], True)
        out = build_best40(
            [row(None, leg("oracle", rankable=False))], [])
        strict(out)
        self.assertEqual(out["oracle_best_40"]["legs"], [])
        reasons = out["oracle_best_40"]["census"].get(
            "unrankable_reasons", {})
        self.assertEqual(reasons.get("rankable_flag"), 1)

    def test_unclean_chosen_engine_drops_arbiter(self):
        for value in (HUGE, Bad(), "x" * 100000, float("inf"),
                      ["oracle"], "GOAT", "arbiter", 1, None):
            final = leg("arbiter", chosen_engine=value)
            final["source"] = "arbiter_final"
            out = build_best40([], [final])
            strict(out)
            legs = out["arbiter_best_40"]["legs"]
            self.assertEqual(len(legs), 1, value)
            self.assertNotIn("chosen_engine", legs[0])
            split = out["arbiter_best_40"]["census"][
                "chosen_engine_split"]
            self.assertEqual(split, {"goat": 0, "oracle": 0})

    def test_honest_chosen_engine_kept_and_counted(self):
        finals = []
        for index, engine in enumerate(("goat", "oracle")):
            final = leg("arbiter", event=str(index + 1),
                        chosen_engine=engine)
            final["source"] = "arbiter_final"
            finals.append(final)
        out = build_best40([], finals)
        strict(out)
        kept = sorted(leg_["chosen_engine"] for leg_ in
                      out["arbiter_best_40"]["legs"])
        self.assertEqual(kept, ["goat", "oracle"])
        split = out["arbiter_best_40"]["census"][
            "chosen_engine_split"]
        self.assertEqual(split, {"goat": 1, "oracle": 1})

    def test_unclean_rankable_on_goat_and_arbiter_paths(self):
        out = build_best40([row(leg("goat", rankable=HUGE))], [])
        strict(out)
        self.assertNotIn(
            "rankable", out["goat_best_40"]["legs"][0])
        final = leg("arbiter", rankable=HUGE,
                    chosen_engine="oracle")
        final["source"] = "arbiter_final"
        out = build_best40([], [final])
        strict(out)
        arbiter_leg = out["arbiter_best_40"]["legs"][0]
        self.assertNotIn("rankable", arbiter_leg)
        self.assertEqual(arbiter_leg["chosen_engine"], "oracle")


if __name__ == "__main__":
    unittest.main()
