"""F-227 regression tests: whole-word dev markers + team-name-aware level.

- ``classify_fixture`` substring-matched the dev marker "junior" in the
  team name "Boca Juniors", so sr:match:77358556 (Rosario Central v Boca
  Juniors, Primera LPF) was classified development with routing
  senior_eligible=false. The fixture is genuinely senior.
- ``level`` was derived from the league name only, so U21 fixtures in
  "Premier League Cup" (no U21 marker in the league name) were labelled
  Senior.

Run (targeted):  python3 -m unittest tests.test_f227_classifier -v
from the pipeline files dir. The full suite runs via tests/run_tests.py.
"""
import ast
import importlib.util
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
SELECTOR_PATH = os.path.join(PARENT, "story_selector.py")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector", SELECTOR_PATH)

BATCH_LEVEL_FILES = (
    "analyse_batch1.py",
    "analyse_batch2.py",
    "analyse_batch3.py",
    "analyse_batch4.py",
    "build_batch5.py",
)


def _level_of_from_source(filename):
    """Extract the ``level_of`` def from a batch script and exec it in
    isolation (the scripts run their full analysis on import, so they
    cannot be imported). The def only needs ``re``."""
    src = open(os.path.join(PARENT, filename))
    with src:
        text = src.read()
    tree = ast.parse(text)
    node = next(n for n in tree.body
                if isinstance(n, ast.FunctionDef) and n.name == "level_of")
    ns = {"re": re}
    exec(compile(ast.Module(body=[node], type_ignores=[]),
                 filename, "exec"), ns)
    return ns["level_of"]


class TestClassifyFixtureWholeWord(unittest.TestCase):
    def test_boca_juniors_is_senior(self):
        # F-227 fixture: sr:match:77358556, Rosario Central v Boca Juniors.
        event = {"eventId": "sr:match:77358556",
                 "league": "Primera LPF",
                 "home": "Rosario Central", "away": "Boca Juniors"}
        self.assertEqual(ss.classify_fixture(event)["class"], "senior")
        routing = ss.slip_routing(ss.classify_fixture(event), 80)
        self.assertTrue(routing["senior_eligible"])
        self.assertEqual(routing["slips"], ["all"])

    def test_u21_team_name_still_development(self):
        # A genuine U21 team name must still be caught even when the
        # league name carries no age marker.
        event = {"league": "Premier League Cup",
                 "home": "Arsenal U21", "away": "Chelsea U21"}
        self.assertEqual(ss.classify_fixture(event)["class"],
                         "development")

    def test_league_marker_still_development(self):
        event = {"league": "Premier League 2",
                 "home": "Arsenal U21", "away": "Chelsea U21"}
        self.assertEqual(ss.classify_fixture(event)["class"],
                         "development")

    def test_plain_senior_unchanged(self):
        event = {"league": "Premier League",
                 "home": "Arsenal", "away": "Chelsea"}
        self.assertEqual(ss.classify_fixture(event)["class"], "senior")

    def test_multiword_marker_still_matches(self):
        event = {"league": "EFL Trophy", "home": "A", "away": "B"}
        self.assertEqual(ss.classify_fixture(event)["class"],
                         "development")


class TestLevelOfTeamNameAware(unittest.TestCase):
    def test_premier_league_cup_u21_team_is_u21(self):
        # The league name has no U21 marker; the team names must decide.
        for filename in BATCH_LEVEL_FILES:
            with self.subTest(batch=filename):
                level_of = _level_of_from_source(filename)
                self.assertEqual(
                    level_of("Premier League Cup",
                             "Arsenal U21", "Chelsea U21"), "U21")

    def test_boca_juniors_is_senior_level(self):
        for filename in BATCH_LEVEL_FILES:
            with self.subTest(batch=filename):
                level_of = _level_of_from_source(filename)
                self.assertEqual(
                    level_of("Primera LPF",
                             "Rosario Central", "Boca Juniors"), "Senior")

    def test_single_arg_calls_still_work(self):
        # home/away default to '' so old single-arg calls keep working.
        for filename in BATCH_LEVEL_FILES:
            with self.subTest(batch=filename):
                level_of = _level_of_from_source(filename)
                self.assertEqual(level_of("Premier League"), "Senior")
                self.assertEqual(level_of("Premier League U21"), "U21")


class TestInlineLevelDerivations(unittest.TestCase):
    def test_batch6_level_consults_team_names(self):
        with open(os.path.join(PARENT, "analyze_batch6.py")) as fh:
            src = fh.read()
        self.assertIn(
            '_level_text = " ".join([lg, NAMES[eid][\'home\'], '
            'NAMES[eid][\'away\']])', src)
        self.assertIn('re.search(r"\\bu21\\b", _level_text', src)

    def test_merge_main_level_consults_team_names(self):
        # Both derivation sites (main batches + early verdicts).
        with open(os.path.join(PARENT, "merge_main.py")) as fh:
            src = fh.read()
        self.assertEqual(
            src.count('" ".join([v.get(\'league\') or \'\', '
                      'v.get(\'home\') or \'\','), 2)
        self.assertEqual(src.count('re.search(r"\\bu-?(1[5-9]|2[0-3])\\b", _text)'), 2)  # F-351 youth ages


if __name__ == "__main__":
    unittest.main()
