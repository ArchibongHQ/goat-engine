"""Guard: early-pass cron body calls the AI Mode acquisition owner.

Purpose: lane 4579 named the owner in the 01:00 pipeline cron body,
but the 22:00 early-pass body had no AI Mode step at all, so early
fixtures could be analysed with nobody driving missing-data
acquisition. These tests pin the caller wording: every missing
field, not expected goals alone, for all early fixtures, before
analysis, per field census, waiting gate, resume, main-pass carry.
Inputs: the early-pass cron markdown in the repo. Outputs: pass or
a named missing clause. No network, no run folder writes.
"""

import os
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
CRON = os.path.join(
    ROOT, "crons", "daily", "daily-oracle-early-pass__daily@22:00:00.md")


def body():
    with open(CRON, encoding="utf-8") as handle:
        return handle.read()


class EarlyOwnerCronTest(unittest.TestCase):
    def test_owner_step_before_pinned_analysis(self):
        text = body()
        self.assertIn("ENRICHMENT OWNER SEQUENCE", text)
        self.assertLess(text.index("ENRICHMENT OWNER SEQUENCE"),
                        text.index("PINNED PIPELINE STEPS"))

    def test_every_field_not_expected_goals_alone(self):
        text = body()
        self.assertIn("every missing field", text)
        self.assertIn("expected goals first", text)
        self.assertIn("uncapped", text)

    def test_per_field_census_and_gate(self):
        text = body()
        for state in ("answered", "consumed", "pending", "census"):
            self.assertIn(state, text.lower())
        self.assertIn("Answered is never consumed", text)
        self.assertIn("analysis never starts on unnamed pending", text)

    def test_lease_resume_and_main_carry(self):
        text = body()
        self.assertIn("live lease", text)
        self.assertIn("duplicate writes nothing", text)
        self.assertIn("deterministic driver", text)
        self.assertIn("one claim path only", text)


if __name__ == "__main__":
    unittest.main()
