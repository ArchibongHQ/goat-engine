#!/usr/bin/env python3
"""Agent6 regression: learning health + closing capture (23 Dec 2026).

Yesterday learning health failed because closing coverage was zero:
all three closing capture jobs were disabled in the saved schedules
while the board pipeline was restored. The repo copies said
enabled then. On 25 Dec 2026 the three jobs were disabled again
on purpose, after that date closing summary was final, and they
restore only for a later authorised board date closing window,
then disable again with readback. The repo record must now say
disabled, matching live state, so cron sync refuses any drift
instead of reporting a stale enabled record as in sync.
Learning health also crashed with a traceback when scores.json did
not exist yet; it must report a named failure instead.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import learning_health_check as lhc  # noqa: E402

CLOSING_CRONS = (
    "goat-closing-snapshot-t30__interval@5m.md",
    "goat-closing-sweep-t20__interval@5m.md",
    "goat-closing-retry-t10__interval@5m.md",
)


class TestClosingCaptureEnabled(unittest.TestCase):
    def test_all_closing_crons_disabled_in_repo_record(self):
        # Test-change-reason: closing jobs disabled live on
        # 25 Dec 2026 after final summary, restore only for a
        # later authorised board date window. Repo enabled
        # records reconciled to live state 29 Dec 2026.
        for name in CLOSING_CRONS:
            path = os.path.join(REPO, "crons", "minutely", name)
            with open(path) as f:
                frontmatter = f.read().split("---", 2)[1]
            self.assertIn("\nenabled: false\n", frontmatter, name)


class TestLearningHealthMissingScores(unittest.TestCase):
    def test_missing_scores_is_named_failure_not_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = lhc.run_health(os.path.join(tmp, "scores.json"))
        self.assertEqual(report["exit_code"], 2)
        names = {c["name"]: c for c in report["checks"]}
        self.assertEqual(names["scores_file"]["status"], "fail")
        self.assertIn("missing", names["scores_file"]["detail"])

    def test_corrupt_scores_is_named_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "scores.json")
            with open(path, "w") as f:
                f.write("{not json")
            report = lhc.run_health(path)
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(report["checks"][0]["name"], "scores_file")


if __name__ == "__main__":
    unittest.main()
