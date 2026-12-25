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
        # chance times the odds minus one hundred. Lane 110
        # narrowing: the cover verifies only under a stamp
        # bound to the fixture, the exact outcome, the odds
        # snapshot and the Oracle chosen Arbiter final, with
        # the missing split printed and the producer repair
        # queued. An unbound matching number no longer passes.
        row = {
            "eventId": "sr:match:1", "market": "Double Chance",
            "specifier": "", "outcome": "Home or Draw",
            "verdict": "SELECTION", "arbiter_final": True,
            "odds": 1.07, "c_hat": 85.7, "confidence": 85.7,
            "ev_value": round(85.7 * 1.07 - 100.0, 4),
            "rationale": ("Oracle cover story. "
                          + validate_board.DC_MISSING_SPLIT_NOTE),
            "arbiter": {
                "mode": "live", "chosen_engine": "oracle",
                "odds_snapshot_id": "snapshot-1",
                "odds_source": "frozen_bucket",
                "final_pick": {
                    "event_id": "sr:match:1",
                    "market": "Double Chance", "specifier": "",
                    "outcome": "Home or Draw", "odds": 1.07,
                    "probability": 0.857,
                    "chosen_engine": "oracle",
                    "odds_snapshot_id": "snapshot-1",
                    "odds_source": "frozen_bucket"}},
            "double_chance_cover": {
                "event_id": "sr:match:1",
                "market": "Double Chance", "specifier": "",
                "outcome": "Home or Draw",
                "chosen_engine": "oracle",
                "source": "frozen_bucket",
                "snapshot_id": "snapshot-1",
                "binding":
                    "snapshot_interim_no_generation_identity",
                "cover_pct": 85.7, "odds": 1.07, "split_status": "missing",
                "missing_split_note":
                    validate_board.DC_MISSING_SPLIT_NOTE,
                "producer_split_repair": "queued"}}
        self.assertEqual(self._reports(row), [])

    def test_missing_cover_stamp_still_fails_closed(self):
        row = {"outcome": "Home or Draw", "odds": 1.07,
               "c_hat": 85.7, "confidence": 85.7,
               "ev_value": round(85.7 * 1.07 - 100.0, 4)}
        reports = self._reports(row)
        self.assertEqual(len(reports), 1)
        self.assertIn("no bound combined cover stamp",
                      reports[0])

    def test_mismatched_cover_stamp_still_fails_closed(self):
        row = {"outcome": "Home or Draw", "odds": 1.07,
               "p_win_dc": 70.0, "c_hat": 85.7,
               "confidence": 85.7,
               "ev_value": round(85.7 * 1.07 - 100.0, 4)}
        reports = self._reports(row)
        self.assertEqual(len(reports), 1)
        self.assertIn("no bound combined cover stamp",
                      reports[0])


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


class SinglesBasketRankOrder(unittest.TestCase):
    def test_restamp_sorts_singles_by_rank_order(self):
        import slip_builder
        legs = [
            {"eventId": "sr:match:1", "confidence": 55.7,
             "odds": 1.71, "kickoff_wat": "2026-12-25 15:00"},
            {"eventId": "sr:match:2", "confidence": 90.5,
             "odds": 1.10, "kickoff_wat": "2026-12-25 16:00"},
            {"eventId": "sr:match:3", "confidence": 82.7,
             "odds": 1.70, "kickoff_wat": "2026-12-25 17:00"},
        ]
        built = {"singles_basket": {"legs": list(legs)}}
        slip_builder.restamp_final_honesty(built)
        # The category rank key puts the ranking penalty
        # before confidence, so confidence alone need not be
        # monotonic. The checklist verifies this same key.
        cfg = slip_builder.load_config()
        cat = next(c for c in cfg["categories"]
                   if c["name"] == "singles_basket")
        keys = [slip_builder.category_rank_key(cat, leg)
                for leg in built["singles_basket"]["legs"]]
        self.assertEqual(keys, sorted(keys))
