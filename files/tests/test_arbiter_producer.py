"""Live Arbiter producer: must pick GOAT or Oracle, never No bet."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_judge as judge
import arbiter_producer as producer
import arbiter_producers
import oracle_adapter

WAT = timezone(timedelta(hours=1))


def build(tmp, checker=None):
    # Imported Oracle returns its own honest no pick here. The
    # real imported run through this seam is proven in
    # test_arbiter_oracle_contract.
    oracle_no_pick = [{
        "status": "no_bet", "chosen": None,
        "no_bet_reason": "insufficient stats: venue matches home 0",
        "reason": "insufficient stats: venue matches home 0",
        "story_scores": {}, "story_unscored": {}, "coverage": {},
        "stats_src": None, "fixture_class": "senior",
        "priced_market_keys": [], "missing_features": [],
        "warnings": [],
        "oracle_version": oracle_adapter.ORACLE_VERSION}]
    with mock.patch.object(
            arbiter_producers.oracle_adapter, "run_oracle_many",
            return_value=oracle_no_pick):
        return producer.build(tmp, checker=checker)


def row(event="sr:1", verdict="NO_BET"):
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    return {
        "eventId": event, "home": "Home FC", "away": "Away FC",
        "kickoff_wat": kickoff.isoformat(), "verdict": verdict,
        "market": None, "outcome": None, "odds": None, "confidence": None,
        "data_score_published": 65, "gate_labels": [],
        "story_pick": {"family": "totals", "market": "Over/Under",
                       "outcome": "Over 1.5", "odds": 1.40,
                       "confidence": 72.0, "story": "GOALS"},
        "evaluated_families": {
            "totals": {"best_line": {
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
                "combined_score": 50, "implied_prob": 68.0}},
            "btts": {"best_line": {
                "market": "Both Teams To Score", "specifier": "",
                "outcome": "Yes", "odds": 1.85, "confidence": 58.0,
                "combined_score": 45, "implied_prob": 52.0}},
            "under": {"best_line": {
                "market": "Over/Under", "specifier": "total=2.5",
                "outcome": "Under 2.5", "odds": 1.70, "confidence": 60.0,
                "combined_score": 99, "implied_prob": 56.0}},
        },
    }


class Producer(unittest.TestCase):
    def test_no_bet_verdict_still_gets_arbiter_final_pick(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"verdicts": [row()]}, fh)
            result, rows, selected = build(tmp)
            self.assertEqual(result["mode"], "live")
            self.assertEqual(result["summary"]["chosen"], 1)
            self.assertEqual(result["summary"]["producer_faults"], 0)
            final = result["fixtures"][0]["final_pick"]
            self.assertIn(final["chosen_engine"], ("goat", "oracle"))
            self.assertNotIn("Under", final["outcome"])
            applied = producer.apply_to_verdicts(result, rows)
            # The Arbiter record still chooses one engine pick for the
            # fixture, but the board verdict keeps the GOAT no bet gate.
            # A story pick behind a no bet verdict is never promoted
            # into a board selection by the Arbiter stamp.
            self.assertEqual(applied[0]["verdict"], "NO_BET")
            self.assertIsNone(applied[0]["market"])
            self.assertEqual(applied[0]["arbiter"]["mode"], "live")
            self.assertTrue(applied[0]["arbiter"]["goat_pick"])
            self.assertEqual(
                applied[0]["arbiter"]["oracle_decision"], "no_bet")
            self.assertEqual(
                applied[0]["arbiter"]["oracle_engine_version"],
                oracle_adapter.ORACLE_VERSION)

    def test_selection_keeps_board_slip_eligibility(self):
        # The Arbiter record eligibility is its own audit gate. It must
        # never overwrite the board slip eligibility that the engine
        # gates already decided for the same exact leg, or every slip
        # builds empty even though the selections passed their gates.
        r = row(verdict="SELECTION")
        r.update({"market": "Over/Under", "specifier": "total=1.5",
                  "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
                  "slip_eligible": True, "gate_labels": ["clean"],
                  "thin_data": False, "implied_prob": 64.0,
                  "ev_value": -2.0})
        result = {"fixtures": [{
            "event_id": "sr:1",
            "final_pick": {"market": "Over/Under", "specifier": "total=1.5",
                           "outcome": "Over 1.5", "odds": 1.42,
                           "probability": 0.72, "chosen_engine": "goat",
                           "agreement": True, "thin_data": True,
                           "data_tier": "full"},
            "record": {"slip_eligible": False, "path": "deterministic",
                       "reason": "chosen_a",
                       "gate_failures": {"a": ["audit_not_supported"]}},
            "goat_card": {"leg": {"market_name": "Over/Under",
                                  "specifier": "total=1.5",
                                  "outcome": "Over 1.5"}, "core": {}},
            "oracle_card": {"leg": {"market_name": "Over/Under",
                                    "specifier": "total=1.5",
                                    "outcome": "Over 1.5"}, "core": {}},
            "presentation": None}]}
        applied = producer.apply_to_verdicts(result, [r])
        self.assertEqual(applied[0]["verdict"], "SELECTION")
        self.assertIs(applied[0]["slip_eligible"], True)
        self.assertEqual(applied[0]["gate_labels"], ["clean"])
        self.assertIs(applied[0]["arbiter"]["record_slip_eligible"], False)
        # The board row for the same exact leg keeps its thin
        # flag and gate labels; the Arbiter card thin flag must
        # never overwrite them. The odds are the signed final
        # odds, though, and the implied chance and value
        # restamp from that price: preserving the row price
        # shipped a Lottery leg at 2.88 beside the signed
        # final at 2.94 on 30 Dec 2026 (St Johnstone against
        # Hearts) and withheld the board.
        self.assertIs(applied[0]["thin_data"], False)
        self.assertAlmostEqual(
            applied[0]["implied_prob"], 64.0 * 1.40 / 1.42,
            places=4)
        self.assertAlmostEqual(
            applied[0]["ev_value"], 72.0 * 1.42 - 100.0,
            places=4)
        self.assertEqual(applied[0]["odds"], 1.42)

    def test_no_bet_keeps_reason_and_eligibility(self):
        r = row()
        r.update({"slip_eligible": None,
                  "no_bet_reason": "thin youth fixture",
                  "no_bet_reason_code": "nonsenior_thin",
                  "gate_labels": ["data_thin"]})
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"verdicts": [r]}, fh)
            result, rows, selected = build(tmp)
            applied = producer.apply_to_verdicts(result, rows)
        self.assertEqual(applied[0]["verdict"], "NO_BET")
        self.assertEqual(applied[0]["no_bet_reason_code"], "nonsenior_thin")
        self.assertEqual(applied[0]["no_bet_reason"], "thin youth fixture")
        # Eligibility derives in one place for selection and
        # No bet rows alike: a No bet row stamps not eligible,
        # never undecided. The undecided stamp read as
        # unstamped to the board verifier on Jordan against
        # Lebanon, 30 Dec 2026, and withheld the board.
        self.assertIs(applied[0]["slip_eligible"], False)
        self.assertEqual(applied[0]["gate_labels"], ["data_thin"])
        self.assertTrue(applied[0]["arbiter"]["chosen_engine"])

    def test_kicked_off_no_bet_stamp_is_decided_false(self):
        # Regression, 24 Dec 2026: a kicked-off fixture restored
        # after the Arbiter pass carries no final pick, and its
        # undecided eligibility stamp failed the board verifier
        # as unstamped, withholding the whole board. A hard
        # No bet reason stamps explicitly not eligible.
        r = row()
        r.update({"slip_eligible": None,
                  "no_bet_reason": "kickoff passed",
                  "no_bet_reason_code": "kicked_off"})
        producer._stamp_eligibility(
            r, datetime.now(WAT))
        self.assertIs(r["slip_eligible"], False)

    def test_oracle_pick_is_exact_offered_not_invented(self):
        # There is no producer oracle_pick ranking GOAT candidates
        # into a copied card. The Oracle card comes from Oracle
        # exactly as imported, and its no pick travels unchanged.
        self.assertFalse(hasattr(producer, "oracle_pick"))
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"verdicts": [row()]}, fh)
            result, _rows, _selected = build(tmp)
        oracle = result["fixtures"][0]["oracle_card"]
        self.assertEqual(oracle["core"]["engine_version"],
                         oracle_adapter.ORACLE_VERSION)
        self.assertNotIn("copied producer",
                         oracle["rationale"].lower())
        self.assertEqual(
            result["oracle_contract"]["copied_producer_cards"], 0)

    def test_proof_spin_checker_build_never_promotes(self):
        # Regression: booking off was once only a flag on the
        # checker that the producer never read, so a proof spin
        # verdict could promote as bookable. Through the real
        # producer build path the result must end booking off
        # and withheld, and the promotion decision main uses
        # must refuse even with zero faults and built slips.
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"verdicts": [row()]}, fh)
            checker = judge._proof_spin_checker(
                lambda packet, feedback=None, route=None: {
                    "verdict": "A_stands"},
                environ={judge.PROOF_SPIN_STATE_ENV: os.path.join(
                    tmp, "proof_spin.json")})
            result, _rows, _selected = build(tmp, checker=checker)
        self.assertIs(result["booking_allowed"], False)
        self.assertIs(result["withheld"], True)
        self.assertIs(
            result["board_verification"]["booking_allowed"],
            False)
        self.assertEqual(
            result["judge_booking_authority"]["authority_scope"],
            "proof_spin_only")
        result["summary"]["producer_faults"] = 0
        self.assertFalse(
            producer.promotion_allowed(result, slips_built=True))
        clean = {"summary": {
                     "producer_faults": 0,
                     "judge_present_class_census": {
                         "schema": "arbiter-judge-present-class-census-v2",
                         "present_classes": [],
                         "distinct_decided_fixtures": 0,
                         "model_decided": 0,
                         "minimum_three_met": False,
                         "degraded": 0,
                         "uncovered_names": [],
                         "gap_class": "no_present_classes",
                         "ruling_coverable": False,
                         "non_audit_present_class_proof_met": False}},
                 "booking_allowed": True, "withheld": False}
        self.assertTrue(
            producer.promotion_allowed(clean, slips_built=True))
        self.assertFalse(
            producer.promotion_allowed(clean, slips_built=False))


if __name__ == "__main__":
    unittest.main()
