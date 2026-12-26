import io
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
HUGE = 10 ** 5000


class Lane2641HugeIntegerTest(unittest.TestCase):
    # Lane 2627 block: a huge integer must get a named refusal,
    # never a traceback. The facts JSON parse sat outside the
    # refusal handling, and the refusal message printed the full
    # value, which breaks on the integer digit limit.
    def test_command_line_huge_integer_refuses_by_name(self):
        raw = '{"expected_goals_consumed": ' + "9" * 5000 + "}"
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                main(["--facts-json", raw, "--profile", "channel",
                      os.devnull])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("facts", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_huge_negative_count_refuses_by_name(self):
        with self.assertRaises(ValueError) as caught:
            lint_report(CONSUMED,
                        facts={"expected_goals_consumed": -HUGE})
        self.assertIn("expected_goals_consumed", str(caught.exception))
        self.assertIn("finite", str(caught.exception))
        self.assertLess(len(str(caught.exception)), 300)

    def test_lawful_counts_unchanged(self):
        zero = lint_report(CONSUMED, facts={"expected_goals_consumed": 0})
        self.assertIn("CONTRADICTION_ZERO_CONSUMED",
                      [f["code"] for f in zero["findings"]])
        result = lint_report(CONSUMED,
                             facts={"expected_goals_consumed": HUGE})
        self.assertNotIn("CONTRADICTION_ZERO_CONSUMED",
                         [f["code"] for f in result["findings"]])


if __name__ == "__main__":
    unittest.main()
