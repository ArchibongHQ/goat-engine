"""No bet against pick split Telegram report tests.

Peter approved at 12:51 West Africa Time on 21 December 2026 that
every No bet against pick split is reported to Telegram after the
daily board. These tests prove the report is built from Arbiter
records, is sent only after board delivery receipts are proven,
names the fixture, both engine positions, the Arbiter choice, and
the reason, carries a delivery receipt read back after sending, and
never sends twice on a rerun. The empty split choice is named in
code as the honest no splits message policy.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import delivery_ledger as dl
import no_bet_split_report as report


def fixture(event_id="sr:1", home="Home FC", away="Away FC",
            goat_decision="no_bet", oracle_decision="pick",
            chosen_engine="oracle", reason="judge_factcheck_stands",
            judge_reason="The bucket evidence supports the Oracle pick."):
    def card(engine, decision):
        leg = None
        if decision == "pick":
            leg = {"market_name": "Over/Under", "specifier": "2.5",
                   "outcome": "Over"}
        return {"engine": engine, "event_id": event_id,
                "decision": decision, "leg": leg,
                "odds": 1.9 if decision == "pick" else None,
                "no_bet_reason": ("The story does not support a market."
                                  if decision == "no_bet" else None),
                "rationale": "Plain reasoning for the card."}
    return {
        "event_id": event_id, "home": home, "away": away,
        "record": {"taxonomy": "no_bet_vs_pick",
                   "chosen_engine": chosen_engine,
                   "chosen": "b" if chosen_engine == "oracle" else "a",
                   "reason": reason, "judge_reason": judge_reason,
                   "path": "factcheck"},
        "goat_card": card("goat", goat_decision),
        "oracle_card": card("oracle", oracle_decision),
        "final_pick": {"market": "Over/Under"},
        "booking_code": "SECRETCODE123",
    }


def board(fixtures):
    return {"schema": "arbiter-live-v1", "fixtures": fixtures,
            "booking": {"codes": ["SECRETCODE123"]}}


def ledger_with_board_receipts(path, board_date="2026-12-21",
                               chat_id="42", artifacts=("report.html",
                                                         "codes_text")):
    ledger = {"version": dl.LEDGER_VERSION, "entries": {},
              "notices": []}
    for artifact in artifacts:
        key = dl.make_key(board_date, artifact, chat_id)
        ledger["entries"][key] = {
            "run_date": board_date, "artifact": artifact,
            "chat_id": chat_id, "status": dl.SENT,
            "message_id": 1001, "attempt_number": 1}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh)
    return path


class SplitExtraction(unittest.TestCase):
    def test_every_split_is_extracted_and_agreements_are_not(self):
        splits = report.extract_splits(board([
            fixture(),
            fixture("sr:2", "Alpha", "Beta", goat_decision="pick",
                    oracle_decision="no_bet", chosen_engine="goat"),
            fixture("sr:3", "Gamma", "Delta", goat_decision="pick",
                    oracle_decision="pick"),
            fixture("sr:4", "Epsilon", "Zeta", goat_decision="no_bet",
                    oracle_decision="no_bet"),
        ]))
        self.assertEqual([s["event_id"] for s in splits], ["sr:1", "sr:2"])

    def test_report_names_fixture_positions_choice_and_reason(self):
        text, splits = report.build_report_text(
            board([fixture()]), "2026-12-21")
        self.assertEqual(len(splits), 1)
        for needle in ("Home FC", "Away FC", "GOAT said No bet",
                       "Oracle picked Over/Under",
                       "The Arbiter chose the Oracle pick",
                       "The bucket evidence supports the Oracle pick"):
            self.assertIn(needle, text)
        self.assertNotIn("SECRETCODE123", text)
        self.assertNotIn("\u2014", text)

    def test_empty_split_policy_is_named_and_sends_honest_message(self):
        self.assertEqual(report.EMPTY_SPLIT_POLICY,
                         "send_honest_no_splits_message")
        text, splits = report.build_report_text(board([
            fixture(goat_decision="pick", oracle_decision="pick")]),
            "2026-12-21")
        self.assertEqual(splits, [])
        self.assertIn("no No bet against pick splits", text)


class SendGatingAndJournal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.journal = os.path.join(self.tmp.name, "journal.json")
        self.ledger = os.path.join(self.tmp.name, "ledger.json")
        self.sent = []

    def tearDown(self):
        self.tmp.cleanup()

    def sender(self, text, artifact, board_date):
        self.sent.append((text, artifact, board_date))
        return {"message_ids": [2002], "status": dl.SENT}

    def test_refuses_before_board_receipts_are_proven(self):
        ledger_with_board_receipts(self.ledger,
                                   artifacts=("report.html",))
        outcome = report.send_split_report(
            board([fixture()]), "2026-12-21", journal_path=self.journal,
            ledger_path=self.ledger, chat_id="42", sender=self.sender)
        self.assertEqual(outcome["status"],
                         "refused_board_receipts_not_proven")
        self.assertEqual(self.sent, [])
        self.assertIn("codes_text", outcome["missing_receipts"])

    def test_sends_after_receipts_and_never_twice_on_rerun(self):
        ledger_with_board_receipts(self.ledger)
        first = report.send_split_report(
            board([fixture()]), "2026-12-21", journal_path=self.journal,
            ledger_path=self.ledger, chat_id="42", sender=self.sender)
        self.assertEqual(first["status"], "sent")
        self.assertEqual(first["receipt"]["message_ids"], [2002])
        self.assertTrue(first["receipt_read_back"])
        second = report.send_split_report(
            board([fixture()]), "2026-12-21", journal_path=self.journal,
            ledger_path=self.ledger, chat_id="42", sender=self.sender)
        self.assertEqual(second["status"], "already_sent")
        self.assertEqual(len(self.sent), 1)
        with open(self.journal, encoding="utf-8") as fh:
            journal = json.load(fh)
        key = "2026-12-21|" + first["report_hash"]
        self.assertEqual(journal[key]["status"], "sent")
        self.assertEqual(journal[key]["receipt"]["message_ids"], [2002])

    def test_refusal_does_not_block_a_later_proven_send(self):
        ledger_with_board_receipts(self.ledger, artifacts=())
        refused = report.send_split_report(
            board([fixture()]), "2026-12-21", journal_path=self.journal,
            ledger_path=self.ledger, chat_id="42", sender=self.sender)
        self.assertEqual(refused["status"],
                         "refused_board_receipts_not_proven")
        ledger_with_board_receipts(self.ledger)
        sent = report.send_split_report(
            board([fixture()]), "2026-12-21", journal_path=self.journal,
            ledger_path=self.ledger, chat_id="42", sender=self.sender)
        self.assertEqual(sent["status"], "sent")

    def test_unresolved_intent_is_never_blindly_resent(self):
        ledger_with_board_receipts(self.ledger)
        text, _ = report.build_report_text(board([fixture()]),
                                           "2026-12-21")
        key = "2026-12-21|" + report.report_hash(text)
        with open(self.journal, "w", encoding="utf-8") as fh:
            json.dump({key: {"status": "intended"}}, fh)
        outcome = report.send_split_report(
            board([fixture()]), "2026-12-21", journal_path=self.journal,
            ledger_path=self.ledger, chat_id="42", sender=self.sender)
        self.assertEqual(outcome["status"],
                         "refused_unresolved_intent")
        self.assertEqual(self.sent, [])

    def test_empty_board_sends_the_honest_no_splits_message(self):
        ledger_with_board_receipts(self.ledger)
        outcome = report.send_split_report(
            board([fixture(goat_decision="pick",
                           oracle_decision="pick")]),
            "2026-12-21", journal_path=self.journal,
            ledger_path=self.ledger, chat_id="42", sender=self.sender)
        self.assertEqual(outcome["status"], "sent")
        self.assertEqual(outcome["split_count"], 0)
        self.assertIn("no No bet against pick splits", self.sent[0][0])
        self.assertEqual(self.sent[0][1], report.ARTIFACT)


if __name__ == "__main__":
    unittest.main()
