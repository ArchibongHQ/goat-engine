"""Guard: pipeline cron body calls the AI Mode acquisition owner.

Purpose: lane 4577 wired the owner stage in code, but the daily cron
body never named it, so a run could still analyse with nobody driving
acquisition, the 28 December 2026 failure. These tests pin the caller
wording: every missing field, not expected goals alone, for all
fixtures, before analysis, with a per field census and a waiting gate.
Inputs: the pipeline cron markdown in the repo. Outputs: pass or a
named missing clause. No network, no run folder writes.
"""

import os
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
CRON = os.path.join(
    ROOT, "crons", "daily", "daily-oracle-pipeline__daily@01:00:00.md")


def body():
    with open(CRON, encoding="utf-8") as handle:
        return handle.read()


class OwnerCronCallerTest(unittest.TestCase):
    def test_owner_stage_before_analysis(self):
        text = body()
        self.assertIn("AI MODE OWNER STEP", text)
        owner = text[text.index("AI MODE OWNER STEP"):]
        self.assertIn("before slimming for story, batch split", owner)
        self.assertIn("before analysis", text)

    def test_every_missing_field_named(self):
        text = body()
        for field in ("expected goals", "referee", "injuries",
                      "stats", "rate fields"):
            self.assertIn(field, text.lower())
        self.assertIn("all fixtures", text.lower())
        self.assertIn("not expected goals alone", text.lower())

    def test_per_field_census_and_gate(self):
        text = body()
        for state in ("queued", "answered", "accepted", "joined",
                      "consumed", "unavailable", "expired", "pending"):
            self.assertIn(state, text.lower())
        self.assertIn("per field", text.lower())
        self.assertIn("answered is not consumed", text.lower())
        self.assertIn("analysis gate waits", text.lower())

    def test_agent_agnostic_resume(self):
        text = body()
        self.assertIn("any available active agent", text.lower())
        self.assertIn("lease", text.lower())
        self.assertIn("resumes the same saved job", text.lower())


if __name__ == "__main__":
    unittest.main()
