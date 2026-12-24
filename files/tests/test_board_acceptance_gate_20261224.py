import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import board_acceptance_gate as gate
import empty_majority_gate


def leg(event, odds=1.8, market="Over/Under", outcome="Over 2.5"):
    return {"eventId": event, "market": market, "specifier": "total=2.5",
            "outcome": outcome, "odds": odds,
            "gate_labels": ["audit_weakly_supported"]}


def booked_leg(event, odds=1.8):
    return {"eventId": event, "bound_market": "Over/Under",
            "bound_specifier": "total=2.5", "bound_outcome": "Over 2.5",
            "bound_odds": odds}


def good_board():
    verdicts = {"fixture_universe_event_ids": ["e1", "e2", "e3", "e4"],
                "arbiter_promoted": True, "verdicts": [
                    {"eventId": "e%d" % i, "verdict": "SELECTION",
                     "market": "Over/Under", "outcome": "Over 2.5",
                     "slip_eligible": True} for i in range(1, 5)]}
    slips = {"slips": []}
    for category in empty_majority_gate.ACTIVE_CATEGORIES:
        row = {"name": category, "category": category, "legs": [],
               "empty_reason": "lawful pool cannot fill this slip honestly"}
        slips["slips"].append(row)
    for category, odds in (("three_odds", 3.24), ("lottery_ticket", 5.83),
                           ("steady_2", 2.25), ("banker_treble", 5.83)):
        row = next(r for r in slips["slips"] if r["category"] == category)
        row["legs"] = [leg("e1", 1.8), leg("e2", 1.8)]
        row["empty_reason"] = ""
    booking = {"slips": {}}
    codes = []
    for index, (category, total) in enumerate((
            ("three_odds", 3.24), ("lottery_ticket", 3.24),
            ("steady_2", 3.24), ("banker_treble", 3.24))):
        code = "CODE%02d" % index
        codes.append(code)
        booking["slips"][category] = {
            "category": category, "code": code, "verified": True,
            "booked_count": 2, "totalOdds": total,
            "booked_legs": [booked_leg("e1"), booked_leg("e2")]}
    return {
        "verdicts": verdicts, "slips": slips, "booking": booking,
        "codes": {"codes": codes, "drops": []},
        "report_html": ("Support composition: weakly supported legs are "
                        "labelled. Codes " + " ".join(codes)),
        "checklist": {"validator_exit": 0, "verifier_result": "PASS_LABELLED",
                      "final_gate": {"blocked": False,
                                     "nonblocking_fails": []},
                      "items": []},
        "release_gate": {"passed": True, "withheld": False},
        "arbiter": {"booking_allowed": True, "withheld": False,
                    "summary": {"chosen": 4, "chosen_goat": 3,
                                "chosen_oracle": 1, "reject_both": 0,
                                "deterministic_fallbacks": 0},
                    "final_picks": [
                        {"event_id": "e%d" % i, "market": "Over/Under",
                         "specifier": "total=2.5", "outcome": "Over 2.5"}
                        for i in range(1, 5)]},
        "suite": {"status": "PASS", "exit_code": 0, "head": "abc123"},
        "enrichment": {"coverage": {"xg": [4, 4], "weather": [4, 4],
                                    "football_data": [4, 4]}},
        "file_times": {"booking": 100, "report": 101},
        "expected_head": "abc123",
    }


class FinalBoardGateTests(unittest.TestCase):
    def assess(self, board=None, **changes):
        data = copy.deepcopy(board or good_board())
        data.update(changes)
        return gate.assess_final_board(**data)

    def assert_fails(self, board, text):
        result = self.assess(board)
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(text in failure for failure in result["failures"]),
                        result["failures"])

    def test_good_final_board_passes_with_count_reconciliation(self):
        result = self.assess()
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["metrics"]["fixtures"], 4)
        self.assertEqual(result["metrics"]["coded_core_categories"], 4)
        self.assertEqual(result["metrics"]["support_counts"]
                         ["audit_weakly_supported"], 8)

    def test_error_injected_failure_classes_all_fail_closed(self):
        cases = []

        board = good_board()
        board["suite"]["head"] = "stale"
        cases.append((board, "does not equal executing head"))

        board = good_board()
        board["arbiter"]["final_picks"][0].update(
            market="Home To Score In Both Halves", outcome="No")
        cases.append((board, "banned final leg"))

        board = good_board()
        del board["booking"]["slips"]["lottery_ticket"]["booked_legs"][0][
            "bound_specifier"]
        cases.append((board, "lacks booking identity"))

        board = good_board()
        entry = board["booking"]["slips"]["lottery_ticket"]
        entry["verified"] = False
        entry["error"] = "STILL trimmed on reload: Asian Handicap alias"
        cases.append((board, "not reload verified"))

        board = good_board()
        board["codes"]["drops"] = [{"slip": "3 odds",
                                    "reason": "slip_definition"}]
        cases.append((board, "3 odds legs were removed"))

        board = good_board()
        board["file_times"] = {"booking": 200, "report": 100}
        cases.append((board, "report was built before booking"))

        board = good_board()
        board["booking"]["slips"]["mystery"] = {
            "category": "mystery", "code": "MYSTERY", "verified": True,
            "booked_count": 1, "totalOdds": 1.8,
            "booked_legs": [booked_leg("e3")]}
        board["report_html"] += " MYSTERY"
        cases.append((board, "unknown category"))

        board = good_board()
        entry = board["booking"]["slips"]["banker_treble"]
        entry["category"] = "bold_10"
        board["booking"]["slips"]["bold_10"] = entry
        del board["booking"]["slips"]["banker_treble"]
        cases.append((board, "below half"))

        board = good_board()
        board["verdicts"]["verdicts"][0]["market"] = "Double Chance"
        cases.append((board, "locked Arbiter final"))

        board = good_board()
        board["booking"]["slips"]["steady_2"]["code"] = "CODE00"
        cases.append((board, "duplicate code"))

        board = good_board()
        board["enrichment"]["coverage"]["xg"] = [0, 4]
        cases.append((board, "expected goals coverage 0/4 is not disclosed"))

        board = good_board()
        board["checklist"]["final_gate"]["blocked"] = True
        cases.append((board, "final checklist gate is blocked"))

        for board, text in cases:
            with self.subTest(text=text):
                self.assert_fails(board, text)

    def test_delivered_stage_requires_receipts_and_lucky_privacy(self):
        board = good_board()
        result = self.assess(board, stage="delivered", delivery={"receipts": []})
        self.assertFalse(result["passed"])
        self.assertTrue(any("no sent telegram receipt" in x
                            for x in result["failures"]))

        receipts = [
            {"channel": channel, "kind": "board", "status": "sent"}
            for channel in ("telegram", "whatsapp", "main")]
        receipts.append({"channel": "telegram", "kind": "feeling_lucky",
                         "status": "sent", "code": "LUCKY1"})
        result = self.assess(board, stage="delivered",
                             delivery={"receipts": receipts})
        self.assertTrue(any("Feeling Lucky receipt is not WhatsApp only" in x
                            for x in result["failures"]))

    def test_scored_stage_reconciles_settlement_counts(self):
        receipts = [
            {"channel": channel, "kind": "board", "status": "sent"}
            for channel in ("telegram", "whatsapp", "main")]
        result = self.assess(
            stage="scored", delivery={"receipts": receipts},
            scoring={"headline_legs": 28,
                     "settled": {"won": 16, "lost": 11, "push": 1}})
        self.assertTrue(result["passed"], result)

    def test_bad_day_replays_fail_for_the_named_reason(self):
        # 23 Dec fresh: below-half long slip and repeated small pool.
        board = good_board()
        entry = board["booking"]["slips"].pop("banker_treble")
        entry.update(category="long_50", totalOdds=1.31, booked_count=1,
                     booked_legs=[booked_leg("e1", 1.31)])
        board["booking"]["slips"]["long_50"] = entry
        self.assert_fails(board, "below half")

        # 23 Dec revised and 24 Dec early: honest empty majority cannot
        # be dressed as a coded proper board.
        board = good_board()
        board["booking"]["slips"] = {}
        board["report_html"] = "Support composition printed. No codes."
        self.assert_fails(board, "only 0 core categories")

        # 24 Dec alignment: report before booking, trimmed Lottery,
        # unknown categories, Bold 10 below half and 3 odds removed.
        board = good_board()
        board["file_times"] = {"booking": 300, "report": 200}
        board["booking"]["slips"]["lottery_ticket"].update(
            verified=False, error="STILL trimmed on reload")
        board["codes"]["drops"] = [{"slip": "3 odds",
                                    "reason": "slip_definition"}]
        result = self.assess(board)
        joined = "\n".join(result["failures"])
        self.assertIn("report was built before booking", joined)
        self.assertIn("not reload verified", joined)
        self.assertIn("3 odds legs were removed", joined)


if __name__ == "__main__":
    unittest.main()
