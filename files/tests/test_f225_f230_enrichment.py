#!/usr/bin/env python3
"""F-230 (7 Dec 2026): season attack data absent slate-wide.

`goals_scored_per_match` occurred 0 times in the 7 Dec enrichment_v2.json
because the attacking block in enrich_v2.py / early_enrich_v2.py never
wrote the key — the gismo stats_season_uniqueteamstats payload always
carried goals_scored.average (1799 team entries on the 7 Dec run; the
defensive goals_conceded_per_match entry, read from the same payload,
was populated). Every season lambda was therefore None and the split
fell back to halves-only data (n=5 on Al Sadd).

The fix restores the key (mirroring the defensive entry), records its
coverage, and fails the run when it is absent slate-wide.

D-28 (10 Dec 2026) changes the last clause: a slate-wide absence is now
recorded in enrichment_summary.json (the enrichment_standard step goes
partial, missing_inputs names the family) and the chain completes with
exit 0 instead of raising SystemExit. The gate (gate_enrichment_v2.py
check 8, season_attack_coverage) still blocks analysis when season
attack is absent slate-wide, so the board stays protected — the failure
moved from the enricher to the gate, where it belongs.

Run targeted only (the coordinator runs the full suite serialized):
    cd files && python3 -m unittest tests.test_f225_f230_enrichment -v
"""
import ast
import os
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENRICH = os.path.join(STAGE, "enrich_v2.py")
EARLY_ENRICH = os.path.join(STAGE, "early_enrich_v2.py")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _helper(path):
    """Exec only the pure season_goals_per_match helper out of the
    enricher source (the enricher is a script: importing it would run
    the whole enrichment). Same pattern as tests.test_fix2_f8."""
    tree = ast.parse(_read(path))
    node = next(n for n in tree.body
                if isinstance(n, ast.FunctionDef)
                and n.name == "season_goals_per_match")
    ns = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), path, "exec"), ns)
    return ns["season_goals_per_match"]


def _attacking_block(source):
    start = source.index("att[side] = {")
    end = source.index('fam["attacking"] = att', start)
    return source[start:end]


class TestSeasonGoalsPerMatchHelper(unittest.TestCase):
    """The extraction itself, on both enrichers."""

    def test_real_payload_shape(self):
        # Espanyol on the 7 Dec run: goals_scored average 1.07 over 15.
        entry = {"goals_scored": {"average": 1.07, "total": 16, "matches": 15},
                 "goals_conceded": {"average": 1.07, "total": 16, "matches": 15}}
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                self.assertEqual(_helper(path)(entry), 1.07)

    def test_missing_key_is_none_not_zero(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                fn = _helper(path)
                self.assertIsNone(fn({}))
                self.assertIsNone(fn({"goals_conceded": {"average": 1.0}}))
                self.assertIsNone(fn({"goals_scored": {}}))
                self.assertIsNone(fn({"goals_scored": None}))
                self.assertIsNone(fn({"goals_scored": "1.07"}))

    def test_bad_entry_is_none(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                fn = _helper(path)
                self.assertIsNone(fn(None))
                self.assertIsNone(fn("goals_scored"))
                self.assertIsNone(fn(1.07))


class TestEnrichmentWriterRestoresKey(unittest.TestCase):
    """Structural guards: the key cannot silently disappear again."""

    def test_attacking_block_writes_goals_scored_per_match(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                block = _attacking_block(_read(path))
                self.assertIn('"goals_scored_per_match"', block)
                self.assertIn("season_goals_per_match", block)
                self.assertIn("sportradar gismo stats_season_uniqueteamstats", block)

    def test_defensive_sibling_untouched(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                source = _read(path)
                self.assertIn('"goals_conceded_per_match"', source)
                # The defensive entry still reads the average directly;
                # the restore mirrors it, it does not replace it.
                self.assertIn('(uq.get("goals_conceded") or {}).get("average")', source)

    def test_coverage_family_recorded(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                source = _read(path)
                self.assertIn('cov_families["season_goals_scored_per_match"]', source)
                self.assertIn('"count_any_team"', source)
                self.assertIn('"count_both_teams"', source)

    def test_slate_wide_absence_recorded_not_fatal(self):
        # D-28 (10 Dec 2026): a slate-wide absence is recorded in the
        # enrichment summary (partial step, family named) instead of
        # failing the run. The enricher must NOT raise SystemExit for
        # F-230 any more; the gate still blocks analysis (check 8).
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                source = _read(path)
                self.assertIn('cov_families["season_goals_scored_per_match"]["count_any_team"] == 0',
                              source)
                self.assertIn("F-230", source)
                self.assertNotIn("raise SystemExit", source)
                self.assertIn('"missing_inputs"', source)
                self.assertIn('"season_goals_scored_per_match"', source)
                self.assertIn("enrichment_summary", source)

    def test_gate_still_blocks_on_slate_wide_absence(self):
        # D-28 moved the failure, it did not remove it: the gate's
        # season_attack_coverage check (check 8) still fails the run
        # when no fixture carries a season attack value. The behavioural
        # proof lives in tests/gate_matrix_test.py case (i); this is the
        # structural guard that the check still exists and is hard.
        source = _read(os.path.join(STAGE, "gate_enrichment_v2.py"))
        self.assertIn('"season_attack_coverage"', source)
        self.assertIn("if n_gs == 0:", source)
        self.assertIn('check("season_attack_coverage", False,', source)
        self.assertIn("return False, results, results[-1]", source)


if __name__ == "__main__":
    unittest.main()
