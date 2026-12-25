"""Replacement board audit, 21 December 2026.

The audit found one final record read four different ways. The
Arbiter final said thin for every future fixture. The eligibility
stamp was true on kicked off No bet rows and missing on selection
rows. The written headline named a different market from the final
pick. The board cards counted a stale first board beside the
replacement final picks.

Peter ruling, 17:50 West Africa Time on 21 December 2026: ranking
labels such as negative value, story unaligned, weakly supported
and a thin stamp alone must not route an Arbiter selection final
to watchlist only or block clean category consideration. They rank
cleanest first and are labelled honestly. The clean value floor,
the overlap cap of three, banned markets and no padding stay.
Hard blocks stay for kicked off, no markets, banned direction,
not supported audit on an unsigned row, and stale audit. On
the exact signed final that audit label ranks and prints,
lane 213 and lane 229 on 25 December 2026.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer
import board_presentation as bp
import leg_parity
import slip_builder

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 21, 16, 20, tzinfo=WAT)


def chelsea_row():
    """A full data fixture shaped like Chelsea against Aston Villa.

    The data score is ninety out of one hundred, which is full
    data. The written analysis headline names Both Halves. The
    Arbiter final names Double Chance, Home or Away.
    """
    return {
        "eventId": "sr:match:72221504", "home": "Chelsea",
        "away": "Aston Villa", "league": "Premier League",
        "level": "Senior",
        "kickoff_wat": "2026-12-21T21:00:00+01:00",
        "verdict": "SELECTION", "market": "Double Chance",
        "specifier": "", "outcome": "Home or Away", "odds": 1.28,
        "market_family": "both_halves", "confidence": 75.1,
        "implied_prob": 78.1, "ev_value": -3.8, "lb_ev": -0.1251,
        "thin_data": False, "data_tier": "full",
        "story_thin_data": False, "story_data_100": 90.0,
        "data_score_published": 90.0, "slip_eligible": None,
        "story_disagrees": True,
        "gate_labels": ["negative_ev", "story_unaligned",
                        "audit_weakly_supported"],
        "rationale": "Analysis pick: Both Halves Under X.5 No @ 1.34. "
                     "Confidence 74.2 percent.",
        "story_pick": {"family": "both_halves",
                       "market": "Both Halves Under X.5",
                       "outcome": "No", "odds": 1.34,
                       "confidence": 74.2, "story": "HALVES"},
        "evaluated_families": {
            "double_chance": {"best_line": {
                "market": "Double Chance", "specifier": "",
                "outcome": "Home or Away", "odds": 1.28,
                "confidence": 76.2, "combined_score": 53.0,
                "implied_prob": 73.9}},
            "both_halves": {"best_line": {
                "market": "Both Halves Under X.5",
                "specifier": "total=1.5", "outcome": "No",
                "odds": 1.34, "confidence": 80.0,
                "combined_score": 63.8, "implied_prob": 71.1}},
        },
        "goal_verifier": {"evidence_audit": {
            "verdict": "SUPPORTED", "audited_market": "Double Chance",
            "audited_specifier": "",
            "audited_outcome": "Home or Away", "audited_odds": 1.28}},
    }


def kicked_off_no_bet():
    row = chelsea_row()
    row.update(eventId="sr:match:1", home="Started FC",
               kickoff_wat="2026-12-21T15:00:00+01:00",
               verdict="NO_BET", slip_eligible=True,
               no_bet_reason_code="kicked_off")
    return row


class ArbiterFinalRecord(unittest.TestCase):
    def build_applied(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
                json.dump({"verdicts": rows}, fh)
            result, raw, _selected = producer.build(tmp, now=NOW)
        return result, producer.apply_to_verdicts(result, raw, now=NOW)

    def test_full_data_verdict_thin_and_tier_reach_final(self):
        result, applied = self.build_applied([chelsea_row()])
        final = result["final_picks"][0]
        self.assertFalse(final["thin_data"])
        self.assertEqual(final["data_tier"], "full")
        self.assertFalse(applied[0]["thin_data"])
        self.assertEqual(applied[0]["data_tier"], "full")

    def test_eligibility_stamp_one_place_selection_and_no_bet(self):
        _result, applied = self.build_applied(
            [chelsea_row(), kicked_off_no_bet()])
        by_home = {r["home"]: r for r in applied}
        self.assertIs(by_home["Chelsea"]["slip_eligible"], True)
        self.assertIs(by_home["Started FC"]["slip_eligible"], False)
        for row in applied:
            self.assertIsInstance(row["slip_eligible"], bool)

    def test_headline_equals_final_and_divergence_is_named(self):
        _result, applied = self.build_applied([chelsea_row()])
        row = applied[0]
        self.assertEqual(row["headline_market"], row["market"])
        self.assertEqual(row["headline_outcome"], row["outcome"])
        self.assertIn("Arbiter final: Double Chance", row["rationale"])
        self.assertIn("headline differed", row["rationale"])
        self.assertIn("Both Halves Under X.5 No",
                      row["headline_divergence"])

    def test_board_cards_rebuilt_from_same_final_record(self):
        _result, applied = self.build_applied(
            [chelsea_row(), kicked_off_no_bet()])
        data = bp.board_data(applied, NOW)
        counts = data["header"]["counts"]
        self.assertEqual(counts["fixtures"], 2)
        self.assertEqual(counts["slip_eligible"], 1)
        self.assertEqual(counts["watchlist"], 0)
        self.assertEqual(counts["started"], 1)
        card = [c for c in data["cards"]
                if c["fixture_id"] == "sr:match:72221504"][0]
        self.assertEqual(card["card_label"], "Slip-eligible")
        self.assertEqual(card["market"], "Double Chance")
        self.assertEqual(card["outcome"], "Home or Away")
        self.assertFalse(card["thin_data"])
        self.assertEqual(card["data_tier"], "full")
        recon = data["header"]["reconciliation"]
        self.assertEqual(recon["fixtures"], 2)
        self.assertEqual(recon["arbiter_finals"], 1)
        self.assertEqual(recon["thin_mismatches"], 0)
        self.assertEqual(recon["headline_divergences"], 1)
        self.assertEqual(recon["unstamped_eligibility"], 0)

    def test_ranking_labels_do_not_fence_arbiter_final(self):
        _result, applied = self.build_applied([chelsea_row()])
        row = applied[0]
        self.assertTrue(bp.gate_pass(row, NOW))
        self.assertEqual(bp.pick_label(row, NOW), "Slip-eligible")
        self.assertEqual(leg_parity.admission_reasons(
            "single_pick", row), [])
        ok, reasons = slip_builder.slip_admission(
            row, None, "single_pick", verdict=row)
        self.assertTrue(ok, reasons)
        eligible, why = slip_builder.eligibility(row, {})
        self.assertTrue(eligible, why)

    def test_thin_stamp_alone_does_not_fence_arbiter_final(self):
        row = chelsea_row()
        # Test-change-reason: lane 229, 25 December 2026.
        # Signed detection reads the explicit stamp only,
        # because mode live alone also rides No bet rows and
        # refused finals. Production applied rows carry
        # arbiter_final true, so this row now carries it too.
        row.update(thin_data=True, data_tier="thin",
                   story_thin_data=True, story_data_100=35.0,
                   data_score_published=35.0, arbiter_final=True,
                   arbiter={"mode": "live", "chosen_engine": "oracle"},
                   slip_eligible=True)
        self.assertTrue(bp.gate_pass(row, NOW))
        self.assertNotIn("thin_data", leg_parity.admission_reasons(
            "single_pick", row))
        ok, reasons = slip_builder.slip_admission(
            row, None, "single_pick", verdict=row)
        self.assertTrue(ok, reasons)

    def test_hard_blocks_still_fence_arbiter_final(self):
        base = chelsea_row()
        base.update(arbiter={"mode": "live",
                             "chosen_engine": "oracle"},
                    arbiter_final=True, slip_eligible=True)
        below_floor = dict(base, lb_ev=-0.30)
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Below the former clean floor is a
        # ranking penalty and a label, never a fence. The
        # hard blocks below still fence.
        self.assertTrue(bp.gate_pass(below_floor, NOW))
        self.assertTrue(leg_parity.below_clean_floor(below_floor))
        not_supported = json.loads(json.dumps(base))
        not_supported["goal_verifier"]["evidence_audit"][
            "verdict"] = "NOT_SUPPORTED"
        # Test-change-reason: lane 213 and lane 229, 25
        # December 2026. NOT_SUPPORTED on the exact signed
        # final ranks behind cleaner legs and never watchlists
        # it, on the card exactly as in slip admission. The
        # same label on an unsigned row still fences, and
        # synthetic legs keep the parity fence pending
        # Peter's ruling.
        self.assertTrue(bp.gate_pass(not_supported, NOW))
        unsigned = json.loads(json.dumps(not_supported))
        unsigned["arbiter_final"] = False
        unsigned.pop("arbiter", None)
        self.assertFalse(bp.gate_pass(unsigned, NOW))
        banned = dict(base, market="Over/Under", outcome="Under 2.5")
        self.assertFalse(bp.gate_pass(banned, NOW))
        started = dict(base,
                       kickoff_wat="2026-12-21T16:25:00+01:00")
        self.assertEqual(bp.pick_label(started, NOW),
                         "Started, not bookable")


if __name__ == "__main__":
    unittest.main()
