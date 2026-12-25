"""Board gate alignment regression, 25 December 2026.

Three faults withheld the Christmas morning board while the
slips themselves were healthy. First, the below clean floor
label carried shorthand that the board writing scan bans, so
twenty eight cards failed the scan the label was written for.
The label now uses full words everywhere it is generated or
checked. Second, an Arbiter final chosen from the Oracle
Double Chance pick carries the combined cover probability as
a structured stamp and no win and draw split, because the
evidence holds no split. The validator now verifies the edge
claim from that combined probability, which is the only
quantity the expected value depends on, and still fails
closed when the stamp is missing or mismatched. Third, the
repetition ratio above its ceiling is a named warning, since
Peter discarded the overlap cap as a fence; a true coverage
collapse still withholds.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_board_verifier as verifier
import leg_parity
import validate_board


class DoubleChanceCoverStamp(unittest.TestCase):
    def _reports(self, row):
        reports = []
        validate_board._check_dc(
            row, "Home v Away (sr:match:1)", True,
            lambda msg, in_slip: reports.append(msg))
        return reports

    def test_cover_stamp_verifies_edge_without_split(self):
        # Combined cover chance 85.7 percent at odds 1.07.
        # Expected value on the declared basis is the claimed
        # chance times the odds minus one hundred.
        row = {"outcome": "Home or Draw", "odds": 1.07,
               "p_win_dc": 85.7, "c_hat": 85.7,
               "confidence": 85.7,
               "ev_value": round(85.7 * 1.07 - 100.0, 4)}
        self.assertEqual(self._reports(row), [])

    def test_missing_cover_stamp_still_fails_closed(self):
        row = {"outcome": "Home or Draw", "odds": 1.07,
               "c_hat": 85.7, "confidence": 85.7,
               "ev_value": round(85.7 * 1.07 - 100.0, 4)}
        reports = self._reports(row)
        self.assertEqual(len(reports), 1)
        self.assertIn("lacks structured", reports[0])

    def test_mismatched_cover_stamp_still_fails_closed(self):
        row = {"outcome": "Home or Draw", "odds": 1.07,
               "p_win_dc": 70.0, "c_hat": 85.7,
               "confidence": 85.7,
               "ev_value": round(85.7 * 1.07 - 100.0, 4)}
        reports = self._reports(row)
        self.assertEqual(len(reports), 1)
        self.assertIn("lacks structured", reports[0])


class FullWordsFloorLabel(unittest.TestCase):
    def test_label_uses_full_words_and_passes_writing_scan(self):
        legs = [{"lb_ev": -0.40}, {"lb_ev": 0.05}]
        label = leg_parity.lottery_label("lottery_ticket", legs)
        self.assertIsNotNone(label)
        self.assertIn("cautious value margin below", label)
        self.assertNotIn("lb_ev", label)
        failures = verifier.writing_scan({"slip note": label})
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
