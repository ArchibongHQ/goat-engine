#!/usr/bin/env python3
"""stage_early_board.no_bet_families() must cover every family key.

Regression test for the D-27 follow-up (10 Dec 2026): the repo's
reasons dict in no_bet_families() lacked entries for clean_sheet and
the three Phase 1 families (anytime_goalscorer, shots_on_target,
draw_or_btts), while FAMILIES had already grown to 22 keys. Any early
NO_BET fixture for one of those families raised KeyError in the repo
code path (live was fixed by the D-27 sync; the repo was not).

The test loads the REPO modules by file path (D-14 pattern) so it
exercises the repo code no matter which module imported first, and
restores whatever was cached before.
"""

import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, FILES_DIR)

_PREV_MODULES = {name: sys.modules.get(name) for name in (
    "merge_early", "stage_early_board")}


def _load_repo_module(name):
    path = os.path.join(FILES_DIR, name + ".py")
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def tearDownModule():
    for name, prev in _PREV_MODULES.items():
        if prev is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = prev


# The four keys the reasons dict lacked before this fix: clean_sheet
# (D-27, 10 Dec 2026) plus the three Phase 1 families (PR #95).
# clean_sheet wording is verbatim the live entry fixed by the D-27
# sync (live stage_early_board.py line 65); the other three follow
# the same "No X market offered on this fixture." style.
PREVIOUSLY_MISSING = {
    "clean_sheet":
        "No Clean Sheet / Win to Nil market offered on this fixture.",
    "anytime_goalscorer":
        "No Anytime Goalscorer market offered on this fixture.",
    "shots_on_target":
        "No Shots on Target market offered on this fixture.",
    "draw_or_btts":
        "No Draw or BTTS market offered on this fixture.",
}


class TestNoBetFamilies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.me = _load_repo_module("merge_early")
        cls.seb = _load_repo_module("stage_early_board")

    def test_covers_every_family_key(self):
        """no_bet_families() returns one entry per FAMILIES key, each
        with a non-empty reason and the NO_BET shape (null pick fields,
        0.0 score). Fails with KeyError on the pre-fix code."""
        result = self.seb.no_bet_families()
        self.assertEqual(set(result), set(self.me.FAMILIES))
        for k in self.me.FAMILIES:
            entry = result[k]
            self.assertIsNone(entry["best_line"], k)
            self.assertEqual(entry["combined_score"], 0.0, k)
            self.assertIsNone(entry["selected"], k)
            reason = entry["reason"]
            self.assertIsInstance(reason, str, k)
            self.assertTrue(reason.strip(), f"{k} has an empty reason")

    def test_previously_missing_keys_have_reasons(self):
        """The four keys the dict used to lack now carry their exact
        reasons (clean_sheet wording verbatim from the live fix)."""
        result = self.seb.no_bet_families()
        for k, reason in PREVIOUSLY_MISSING.items():
            self.assertEqual(result[k]["reason"], reason, k)


if __name__ == "__main__":
    unittest.main()
