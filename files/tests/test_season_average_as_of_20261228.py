"""Lane 4501: season average as-of date, lane 4459 item 5.

A season average fetched at or after kickoff can contain matches
played after kickoff. These tests pin the stamp arithmetic, the
producer stamp shape, and stale refusal in all three consumers.
"""
import ast
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from prior_cutoff import season_average_as_of  # noqa: E402

KO = 1_767_225_600  # 2026-01-01T00:00:00Z
FILES = os.path.join(os.path.dirname(__file__), "..")


def _source(name):
    with open(os.path.join(FILES, name)) as fh:
        return fh.read()


class GuardTest(unittest.TestCase):
    def test_before_kickoff_is_lawful(self):
        out = season_average_as_of("2025-12-31T23:59:59Z", KO)
        self.assertEqual(out["status"], "before_kickoff")
        self.assertEqual(out["as_of_uts"], KO - 1)

    def test_at_kickoff_is_stale(self):
        out = season_average_as_of(KO, KO)
        self.assertEqual(out["status"], "stale_at_or_after_kickoff")

    def test_after_kickoff_is_stale_replay_leakage(self):
        out = season_average_as_of("2026-06-01T00:00:00Z", KO)
        self.assertEqual(out["status"], "stale_at_or_after_kickoff")

    def test_missing_or_unparseable_is_unknown_never_guessed(self):
        for bad in (None, "", "not a date", True):
            out = season_average_as_of(bad, KO)
            self.assertEqual(out["status"], "as_of_unknown", bad)
        self.assertEqual(
            season_average_as_of(KO - 5, None)["status"], "as_of_unknown")


class ProducerStampTest(unittest.TestCase):
    def test_season_avg_fallback_stamps_as_of(self):
        # enrich runs its pipeline at import, so extract the function
        # by syntax tree and run it alone, as lane 4492 did.
        tree = ast.parse(_source("enrich_v2.py"))
        node = next(n for n in tree.body
                    if isinstance(n, ast.FunctionDef)
                    and n.name == "season_avg_fallback")
        families = next(n for n in tree.body
                        if isinstance(n, ast.Assign)
                        and getattr(n.targets[0], "id", "")
                        == "SEASON_AVG_UTS_FAMILIES")
        mod = ast.Module(body=[families, node], type_ignores=[])
        ns = {"_season_average_as_of": season_average_as_of}
        exec(compile(mod, "enrich_v2.py", "exec"), ns)
        entry = {"corner_kicks": {"average": 5.5, "total": 110,
                                   "matches": 20}}
        fresh = ns["season_avg_fallback"](
            entry, as_of=KO - 3600, ko_uts=KO,
            as_of_source="stats_retrieved_at")
        self.assertEqual(fresh["as_of_status"], "before_kickoff")
        self.assertEqual(fresh["as_of_source"], "stats_retrieved_at")
        self.assertEqual(fresh["corner_kicks"]["avg"], 5.5)
        stale = ns["season_avg_fallback"](
            entry, as_of=KO + 86400, ko_uts=KO,
            as_of_source="stats_retrieved_at")
        self.assertEqual(stale["as_of_status"],
                         "stale_at_or_after_kickoff")
        unstamped = ns["season_avg_fallback"](entry)
        self.assertEqual(unstamped["as_of_status"], "as_of_unknown")

    def test_caller_passes_retrieved_at_and_kickoff(self):
        src = _source("enrich_v2.py")
        self.assertIn('as_of=_as_of or RUN_TS, ko_uts=ko_uts', src)
        self.assertIn('"stats_retrieved_at"', src)


class ConsumerRefusalTest(unittest.TestCase):
    def test_all_three_consumers_refuse_stale(self):
        for name in ("story_selector.py", "corners_pricing.py",
                     "goat_scoring.py"):
            self.assertIn("stale_at_or_after_kickoff", _source(name),
                          name)

    def test_selector_prints_unknown_legacy_stamp(self):
        self.assertIn("season_average_as_of_status",
                      _source("story_selector.py"))


if __name__ == "__main__":
    unittest.main()
