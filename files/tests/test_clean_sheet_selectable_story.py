"""CLEAN_SHEET and WIN_TO_NIL must be selectable in selector and validator.

Market breadth order (16 Dec 2026): BTTS, goal bounds, half goals and
clean sheet price and compete everywhere. The clean sheet leg is built
and grid priced in story_selector and the register marks the family
selectable, but CLEAN_SHEET was missing from both SELECTABLE_STORIES
lists, so a clean sheet pick would trip validator rule V-S1 as a story
outside the adapted list. The live pipeline copy already carries the
name in both lists; this pins it in the repo so the two agree.

WIN_TO_NIL is the same shape: the leg is built and grid priced and the
register marks the family selectable, so the story name belongs in both
lists, right after CLEAN_SHEET. Without it, a win to nil pick trips
validator rule V-S1 the same way.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import story_selector
import story_validator


class TestCleanSheetSelectableStory(unittest.TestCase):
    def test_selector_lists_clean_sheet(self):
        self.assertIn("CLEAN_SHEET", story_selector.SELECTABLE_STORIES)

    def test_validator_lists_clean_sheet(self):
        self.assertIn("CLEAN_SHEET", story_validator.SELECTABLE_STORIES)

    def test_selector_and_validator_lists_agree(self):
        self.assertEqual(set(story_selector.SELECTABLE_STORIES),
                         set(story_validator.SELECTABLE_STORIES))

    def test_clean_sheet_verdict_passes_v_s1(self):
        verdict = {
            "eventId": "evt-clean-sheet",
            "story": "CLEAN_SHEET",
            "selection": {
                "story": "CLEAN_SHEET",
                "market": "Clean Sheet",
                "outcome": "Yes",
                "direction": "over",
            },
            "legs": [],
        }
        fails, warns = story_validator.check_story_rules([verdict])
        v_s1 = [m for m in fails + warns if m.startswith("V-S1")]
        self.assertEqual(v_s1, [])

    def test_selector_lists_win_to_nil_after_clean_sheet(self):
        stories = story_selector.SELECTABLE_STORIES
        self.assertIn("WIN_TO_NIL", stories)
        self.assertEqual(stories.index("WIN_TO_NIL"),
                         stories.index("CLEAN_SHEET") + 1)

    def test_validator_lists_win_to_nil_after_clean_sheet(self):
        stories = story_validator.SELECTABLE_STORIES
        self.assertIn("WIN_TO_NIL", stories)
        self.assertEqual(stories.index("WIN_TO_NIL"),
                         stories.index("CLEAN_SHEET") + 1)

    def test_win_to_nil_verdict_passes_v_s1(self):
        verdict = {
            "eventId": "evt-win-to-nil",
            "story": "WIN_TO_NIL",
            "selection": {
                "story": "WIN_TO_NIL",
                "market": "Win To Nil",
                "outcome": "Yes",
                "direction": "over",
            },
            "legs": [],
        }
        fails, warns = story_validator.check_story_rules([verdict])
        v_s1 = [m for m in fails + warns if m.startswith("V-S1")]
        self.assertEqual(v_s1, [])


if __name__ == "__main__":
    unittest.main()
