import io
import math
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from report_claim_linter import lint_report, main


STAGES = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no."
)
CONSUMED = "Expected goals were consumed in the analysis. " + STAGES


def codes(result):
    return [finding["code"] for finding in result["findings"]]


class Lane2617NonFiniteExpectedGoalsTest(unittest.TestCase):
    # Lane 2592 block: a non-finite count is not a count. It must
    # refuse by name, never pass a consumed claim as no truth.
    def test_nonfinite_and_negative_counts_refuse_by_name(self):
        for value in (math.nan, math.inf, -math.inf, -1, -0.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    lint_report(
                        CONSUMED,
                        facts={"expected_goals_consumed": value})
                self.assertIn("expected_goals_consumed",
                              str(caught.exception))
                self.assertIn("finite", str(caught.exception))

    def test_command_line_facts_refuse_nonfinite_spellings(self):
        for raw in ('{"expected_goals_consumed": NaN}',
                    '{"expected_goals_consumed": Infinity}',
                    '{"expected_goals_consumed": -Infinity}',
                    '{"expected_goals_consumed": 1e999}',
                    '{"expected_goals_consumed": -2}'):
            with self.subTest(raw=raw):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    with self.assertRaises(SystemExit) as caught:
                        main(["--facts-json", raw, "--profile", "channel",
                              os.devnull])
                self.assertEqual(caught.exception.code, 2)
                self.assertIn("expected_goals_consumed", err.getvalue())

    def test_lawful_zero_and_positive_counts_unchanged(self):
        zero = lint_report(CONSUMED, facts={"expected_goals_consumed": 0})
        self.assertIn("CONTRADICTION_ZERO_CONSUMED", codes(zero))
        for value in (1, 27, 0.5, 10 ** 400):
            with self.subTest(value=value):
                result = lint_report(
                    CONSUMED, facts={"expected_goals_consumed": value})
                self.assertNotIn("CONTRADICTION_ZERO_CONSUMED",
                                 codes(result))


if __name__ == "__main__":
    unittest.main()
