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
                     "market": "Over/Under", "specifier": "total=2.5",
                     "outcome": "Over 2.5",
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
                         "specifier": "total=2.5", "outcome": "Over 2.5",
                         "odds": 1.8,
                         "chosen_engine": "goat" if i < 4 else "oracle",
                         "odds_retrieved_at": "2026-12-24T02:24:24+01:00",
                         "odds_snapshot_id": "snap-test"}
                        for i in range(1, 5)]},
        "suite": {"status": "PASS", "exit_code": 0, "repo_head": "a" * 40},
        "enrichment": {"coverage": {"xg": [4, 4], "weather": [4, 4],
                                    "football_data": [4, 4]}},
        "file_times": {"booking": 100, "report": 101},
        "expected_head": "a" * 40,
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
        board["suite"]["repo_head"] = "b" * 40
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
        board["booking"]["slips"]["steady_2"]["booked_legs"] = [
            booked_leg("e3"), booked_leg("e4")]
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

    def test_negated_verifier_supported_disclosure_passes(self):
        # Regression, 24 Dec 2026: the report's honest sentence
        # "this board is not described as verifier-supported"
        # failed the substring check as if it were the claim.
        board = good_board()
        board["report_html"] += (
            " This board is not described as verifier-supported.")
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        board["report_html"] += " A verifier supported board."
        self.assert_fails(board, "described as verifier-supported")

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

    def test_shared_banned_classifier_both_halves_yes_banned_no_allowed(self):
        board = good_board()
        board["verdicts"]["verdicts"][0].update(
            market="Both Halves Under 1.5", specifier="total=1.5",
            outcome="No")
        board["arbiter"]["final_picks"][0].update(
            market="Both Halves Under X.5", specifier="total=1.50",
            outcome="No")
        result = self.assess(board)
        self.assertTrue(result["passed"], result)

        board["arbiter"]["final_picks"][0]["outcome"] = "Yes"
        board["verdicts"]["verdicts"][0]["outcome"] = "Yes"
        self.assert_fails(board, "banned final leg")

        board = good_board()
        board["arbiter"]["final_picks"][0].update(
            market="GG/NG", specifier="", outcome="No")
        board["verdicts"]["verdicts"][0].update(
            market="GG/NG", specifier="", outcome="No")
        self.assert_fails(board, "banned final leg")

    def test_below_half_scope_only_named_four(self):
        for category in ("steady_5", "three_odds", "steady_2",
                         "three_odds_enhanced"):
            board = good_board()
            entry = board["booking"]["slips"].pop("banker_treble")
            entry.update(category=category, totalOdds=2.0,
                         booked_legs=[booked_leg("e1", 1.42),
                                      booked_leg("e2", 1.42)])
            board["booking"]["slips"][category] = entry
            result = self.assess(board)
            self.assertFalse(
                any("below half" in x for x in result["failures"]),
                (category, result["failures"]))
        for category in ("bold_10", "bold_20", "long_50", "long_100"):
            board = good_board()
            entry = board["booking"]["slips"].pop("banker_treble")
            entry.update(category=category, totalOdds=2.0,
                         booked_legs=[booked_leg("e1", 1.42),
                                      booked_leg("e2", 1.42)])
            board["booking"]["slips"][category] = entry
            self.assert_fails(board, "below half")

    def test_arbiter_identity_provenance_required(self):
        for mutate, text in (
                (lambda p: p.pop("chosen_engine"), "chosen engine"),
                (lambda p: p.update(chosen_engine="house"), "chosen engine"),
                (lambda p: p.pop("specifier"), "specifier"),
                (lambda p: p.pop("odds"), "odds"),
                (lambda p: (p.pop("odds_retrieved_at"),
                            p.pop("odds_snapshot_id")), "odds provenance")):
            board = good_board()
            mutate(board["arbiter"]["final_picks"][0])
            with self.subTest(text=text):
                self.assert_fails(board, text)

        board = good_board()
        board["verdicts"]["verdicts"][0]["specifier"] = "total=3.5"
        self.assert_fails(board, "locked Arbiter final")

    def _delivery(self, **changes):
        receipts = [
            {"channel": channel, "kind": "board", "status": "sent",
             "correction_id": "corr-24dec", "sequence": index + 1,
             "text": "Corrected board supersedes withheld message 205. "
                     "Cancelled code OLDCODE1 do not use."}
            for index, channel in enumerate(
                ("telegram", "whatsapp", "main"))]
        receipts[0]["supersedes_message_id"] = 205
        receipts.append({"channel": "whatsapp", "kind": "feeling_lucky",
                         "status": "sent", "sequence": 4,
                         "correction_id": "corr-24dec",
                         "code": "LUCKY1"})
        delivery = {"receipts": receipts, "correction_id": "corr-24dec",
                    "prior_withheld_message_id": 205,
                    "cancelled_codes": ["OLDCODE1"]}
        delivery.update(changes)
        return delivery

    def test_delivery_correction_supersede_cancelled_and_lucky_last(self):
        board = good_board()
        board["report_html"] += " Cancelled code OLDCODE1: do not use."
        result = self.assess(board, stage="delivered",
                             delivery=self._delivery())
        self.assertTrue(result["passed"], result)

        delivery = self._delivery()
        del delivery["receipts"][0]["supersedes_message_id"]
        delivery["receipts"][0]["text"] = "Corrected board."
        result = self.assess(board, stage="delivered", delivery=delivery)
        self.assertTrue(any("supersede" in x and "205" in x
                            for x in result["failures"]), result)

        delivery = self._delivery()
        delivery["receipts"][1]["correction_id"] = "other-correction"
        result = self.assess(board, stage="delivered", delivery=delivery)
        self.assertTrue(any("same correction" in x
                            for x in result["failures"]), result)

        delivery = self._delivery(cancelled_codes=["CODE00"])
        result = self.assess(board, stage="delivered", delivery=delivery)
        self.assertTrue(any("cancelled code" in x
                            for x in result["failures"]), result)

        board2 = good_board()
        result = self.assess(board2, stage="delivered",
                             delivery=self._delivery())
        self.assertTrue(any("do not use" in x
                            for x in result["failures"]), result)

        delivery = self._delivery()
        delivery["receipts"][-1]["sequence"] = 2
        result = self.assess(board, stage="delivered", delivery=delivery)
        self.assertTrue(any("Feeling Lucky" in x and "last" in x
                            for x in result["failures"]), result)

    def test_final_board_invocation_not_opt_in_for_final_artefacts(self):
        import acceptance
        self.assertTrue(acceptance.final_board_required(
            claim_proper_board=False, final_board=False,
            artefact_names={"booking_2026-12-24.json", "codes.json"}))
        self.assertTrue(acceptance.final_board_required(
            claim_proper_board=True, final_board=False,
            artefact_names=set()))
        self.assertFalse(acceptance.final_board_required(
            claim_proper_board=False, final_board=False,
            artefact_names={"verdicts.json"}))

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


class TombstoneCrossCheckCallerTests(unittest.TestCase):
    """Lane727 c6: assess_run_dir itself calls the receipts and
    tombstone cross-check over the three standard journals, so
    the check is production behaviour and not a helper alone."""

    def test_acceptance_gate_calls_tombstone_cross_check(self):
        import hashlib
        import json
        import tempfile

        import delivery_receipts

        code = "CANCELLED1"
        generation = "2026-12-26-main-010000-abcdef12"
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-26")
            os.makedirs(run)
            doc = delivery_receipts.empty_doc()
            doc["generation_id"] = generation
            doc["cancelled_codes"] = [code]
            with open(os.path.join(run, "delivery_receipts.json"),
                      "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            result = gate.assess_run_dir(
                run, stage="pre_delivery",
                expected_head="a" * 40)
            tombstone_failures = [
                failure for failure in result["failures"]
                if "tombstone_cross_check" in failure]
            self.assertTrue(tombstone_failures, result["failures"])
            joined = " ".join(tombstone_failures)
            for name in ("early_booking_journal.json",
                         "feeling_lucky_journal.json",
                         "booking_2026-12-26_journal.json"):
                self.assertIn(name, joined)
            self.assertNotIn(code, joined)
            # A matching tombstone in any one of the three
            # standard journals clears that check.
            tombstone = {
                "code_hash": hashlib.sha256(
                    code.encode()).hexdigest(),
                "category": "feeling_lucky",
                "generation_id": generation,
                "leg_set_hash": "b" * 64,
                "cancelled_at_utc": "2026-12-26T01:00:00+00:00",
                "reason": "cancelled; do not use"}
            with open(os.path.join(
                    run, "feeling_lucky_journal.json"),
                    "w", encoding="utf-8") as fh:
                json.dump({"slips": {},
                           "cancelled_tombstones": [tombstone]},
                          fh)
            result = gate.assess_run_dir(
                run, stage="pre_delivery",
                expected_head="a" * 40)
            self.assertEqual(
                [failure for failure in result["failures"]
                 if "tombstone_cross_check" in failure], [])
