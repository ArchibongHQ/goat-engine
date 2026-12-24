"""24 Dec 2026 main board: promotion dropped the chosen leg stamps.

The Arbiter chose a different leg on twenty fixtures. Promotion
replaced the market, outcome, odds and confidence, then cleared
the gate labels to one regate tag, cleared the push split and
the lower bound chance, and left the printed expected value,
the live edge, the story flag, the family and the reason text
judging the old board leg. The validator failed seventy four
label findings, thirty story findings, twenty one slip proof
findings, sixteen edge proof findings and four eligibility
findings on stamps the source records already carried or the
existing lawful mechanisms recompute.

These tests pin the carry through: labels and story truth are
recomputed for the chosen leg, pricing is repaired by the one
canonical repair, the lower bound proof is recomputed, family
is inferred from the chosen market, eligibility follows the
C-plus rule, and a slips rebuild from promoted finals keeps
the promoted flag with a true generated time.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer  # noqa: E402

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 24, 3, 38, tzinfo=WAT)


def board_row(**over):
    row = {
        "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
        "league": "Premier League", "level": "Senior",
        "kickoff_wat": "2026-12-24 21:00:00+01:00",
        "verdict": "SELECTION", "market": "1X2", "specifier": "",
        "outcome": "Away", "odds": 1.41, "confidence": 70.0,
        "c_hat": 70.0, "confidence_calibrated": 70.0,
        "raw_prob": 70.0, "implied_prob": 66.0,
        "value_edge": 4.0, "raw_edge": 4.0,
        "claimed_raw_edge_pts": 4.0, "edge_live_pts": 4.0,
        "ev_value": -1.3, "ev_printed_pts": -1.3,
        "p_push_pct": 0.0, "p_push": 0.0, "push_split_known": True,
        "p_win": 0.63, "p_draw": 0.22,
        "slip_eligible": True, "gate_labels": ["negative_ev"],
        "thin_data": False, "data_score_published": 65,
        "story_data_100": 65, "story_thin_data": False,
        "combined_score": 50.0, "market_family": "1x2",
        "family": "1x2",
        "story_pick": {"market": "1X2", "outcome": "Away",
                       "family": "1x2"},
        "story_disagrees": False,
        "story_exact_match": True,
        "story_aligned_fallthrough": False,
        "rationale": "Analysis pick: 1X2 Away @ 1.41. Confidence "
                     "(c_hat) 70.0% is interim confidence.",
        "decision_reason": "Assigned 1X2 Away @ 1.41; labels: "
                           "negative_ev",
        "evaluated_families": {
            "1x2": {"selected": True,
                    "reason": "Selected: 1X2 Away.",
                    "best_line": {"market": "1X2",
                                  "outcome": "Away",
                                  "odds": 1.41}},
            "double_chance": {
                "selected": False,
                "reason": "EV method (rule 25). DC X2 @1.10 "
                          "P 85.0% imp 82.6%; DC 12 @1.18 "
                          "P 78.6% imp 77.0%; DC 1X @2.25 "
                          "P 36.5% imp 40.4% Not selected: no "
                          "DC line outscores the pick.",
                "best_line": {"market": "Double Chance",
                              "outcome": "Draw or Away",
                              "odds": 1.10}},
            "asian_handicap": {
                "selected": False,
                "reason": "Not selected: Handicap Home "
                          "(+0.5) shipped instead.",
                "best_line": {"market": "Handicap",
                              "outcome": "Home (+0.5)",
                              "odds": 1.90}},
        },
        "bookAs": {"market_name": "1X2", "specifier": "",
                   "selection_desc": "Away", "market_id": "1"},
    }
    row.update(over)
    return row


def result_for(market, outcome, odds, probability, family,
               fair=None, specifier=""):
    core = {"audit": {"status": "SUPPORTED",
                      "method": "rederived_from_bucket_evidence"}}
    if fair is not None:
        core["fair_probability"] = fair
        core["raw_probability"] = probability
    return {"fixtures": [{
        "event_id": "sr:1",
        "final_pick": {"market": market, "specifier": specifier,
                       "outcome": outcome, "odds": odds,
                       "probability": probability,
                       "chosen_engine": "oracle",
                       "agreement": False, "thin_data": False,
                       "data_tier": "full",
                       "market_family": family,
                       "lower_bound_ev": probability * odds - 1.0,
                       "slip_score": 40.0},
        "record": {"slip_eligible": True, "path": "deterministic",
                   "reason": "chosen_b", "gate_failures": {}},
        "goat_card": {"leg": {"market_name": "1X2",
                              "specifier": "",
                              "outcome": "Away"},
                      "core": {}, "decision": "pick"},
        "oracle_card": {"leg": {"market_name": market,
                                "specifier": specifier,
                                "outcome": outcome},
                        "core": core, "decision": "pick"},
        "presentation": None}]}


class DifferentLegStampCarryTest(unittest.TestCase):
    def apply(self, row, result):
        return producer.apply_to_verdicts(
            result, [row], now=NOW)[0]

    def test_double_chance_leg_carries_every_stamp(self):
        row = self.apply(board_row(), result_for(
            "Double Chance", "Draw or Away", 1.10, 0.824643,
            "asian_handicap", fair=0.8546964193))
        self.assertEqual(row["market_family"], "double_chance")
        self.assertEqual(row["family"], "double_chance")
        for label in ("arbiter_chosen_leg_regate",
                      "negative_value_edge",
                      "raw_edge_nonpositive", "negative_ev",
                      "story_unaligned"):
            self.assertIn(label, row["gate_labels"])
        self.assertTrue(row["story_disagrees"])
        self.assertFalse(row["story_exact_match"])
        self.assertEqual(row["p_push_pct"], 0.0)
        self.assertAlmostEqual(
            row["ev_printed_pts"],
            round(row["c_hat"] * row["odds"] - 100.0, 1),
            places=1)
        self.assertAlmostEqual(row["edge_live_pts"],
                               row["raw_edge"], places=3)
        self.assertIsInstance(row["lb_chance"], float)
        self.assertAlmostEqual(
            row["lb_ev"],
            row["lb_chance"] * row["odds"] - 1.0, places=3)
        self.assertIs(row["slip_eligible"], True)
        # Structured split from the evaluated cover record:
        # home 36.5 + 78.6 - 85.0 over two, draw from 1X.
        self.assertAlmostEqual(row["p_draw"], 0.2145, places=3)
        self.assertAlmostEqual(row["p_win"], 0.6355, places=3)
        self.assertEqual(row["dc_odds"],
                         {"1X": 2.25, "12": 1.18, "X2": 1.10})
        self.assertEqual(row["devig_method_live"],
                         "dc_margin_removed")
        fams = row["evaluated_families"]
        self.assertTrue(fams["double_chance"]["selected"])
        self.assertIn("Selected: Double Chance Draw or Away.",
                      fams["double_chance"]["reason"])
        self.assertFalse(fams["1x2"]["selected"])
        self.assertIn("Double Chance Draw or Away",
                      row["decision_reason"])

    def test_goal_bounds_fair_overlap_never_quarantines(self):
        # Fair stamp normalised across overlapping bounds
        # outcomes read 9.6 percent at odds 1.05 and made an
        # 82.9 point raw edge. The implied fallback prices it.
        row = self.apply(board_row(), result_for(
            "Goal Bounds", "1-5+", 1.05, 0.925566, "totals",
            fair=0.0962865009))
        self.assertEqual(row["market_family"], "goal_bounds")
        self.assertAlmostEqual(row["implied_prob"],
                               100.0 / 1.05, places=3)
        self.assertNotIn("raw_edge_quarantine",
                         row["gate_labels"])
        self.assertIn("negative_ev", row["gate_labels"])
        self.assertIn("story_unaligned", row["gate_labels"])
        self.assertIsInstance(row["lb_chance"], float)
        self.assertIs(row["slip_eligible"], True)
        self.assertEqual(row["p_push_pct"], 0.0)

    def test_low_confidence_leg_stays_eligible_labelled(self):
        # C-plus: labels rank by penalty, eligibility stays
        # true. The clean pool fence is the builder's job.
        row = self.apply(board_row(), result_for(
            "Multiscores", "1:2, 1:3 or 1:4", 8.69, 0.085615,
            "asian_handicap", fair=0.0876160612))
        self.assertIsNone(row["market_family"])
        self.assertIsNone(row["family"])
        self.assertIn("below_confidence_floor",
                      row["gate_labels"])
        self.assertIn("negative_ev", row["gate_labels"])
        self.assertIs(row["slip_eligible"], True)
        self.assertIsInstance(row["lb_chance"], float)

    def test_same_leg_row_is_unchanged_but_for_labels(self):
        row = board_row()
        before = dict(row)
        applied = self.apply(row, result_for(
            "1X2", "Away", 1.41, 0.70, "1x2", fair=0.66))
        for key in ("market", "outcome", "odds", "confidence",
                    "ev_printed_pts", "p_push_pct",
                    "slip_eligible", "market_family"):
            self.assertEqual(applied[key], before[key], key)
        self.assertIn("negative_ev", applied["gate_labels"])


class EnrichFamilyTest(unittest.TestCase):
    def enrich(self, market, outcome, story_code, event=None):
        card = {"engine": "oracle",
                "leg": {"market_name": market, "specifier": "",
                        "outcome": outcome},
                "core": {"story_code": story_code}}
        producer._enrich_card(card, board_row(), event or {},
                              {"family": "1x2"}, NOW.timestamp())
        return card["core"]

    def test_oracle_family_inferred_from_market_name(self):
        core = self.enrich("Double Chance", "Draw or Away",
                           "RESULT_HANDICAP")
        self.assertEqual(core["market_family"], "double_chance")

    def test_unmapped_market_gets_no_invented_family(self):
        core = self.enrich("Multiscores", "1:2, 1:3 or 1:4",
                           "CORRECT_SCORE")
        self.assertIsNone(core["market_family"])

    def test_dc_triple_stamped_from_event_markets(self):
        event = {"odds": {"markets": [{
            "desc": "Double Chance", "specifier": "",
            "outcomes": [
                {"desc": "Home or Draw", "odds": 2.25},
                {"desc": "Home or Away", "odds": 1.18},
                {"desc": "Draw or Away", "odds": 1.10}]}]}}
        core = self.enrich("Double Chance", "Draw or Away",
                           "RESULT_HANDICAP", event=event)
        self.assertEqual(core["dc_odds"],
                         {"1X": 2.25, "12": 1.18, "X2": 1.10})


class SlipsEnvelopeTest(unittest.TestCase):
    def test_promoted_rebuild_keeps_flag_and_true_time(self):
        import build_report
        verdicts_data = {
            "date": "2026-12-24",
            "generated_at_utc": "2026-12-24T01:23:01Z",
            "arbiter_promoted": True,
            "arbiter_promoted_at_wat":
                "2026-12-24T03:37:58+01:00",
            "arbiter_source": "verdicts_pre_arbiter.json",
        }
        flags = build_report._slips_envelope_flags(
            verdicts_data,
            now=datetime(2026, 12, 24, 2, 40,
                         tzinfo=timezone.utc))
        self.assertIs(flags["arbiter_promoted"], True)
        self.assertEqual(flags["arbiter_promoted_at_wat"],
                         "2026-12-24T03:37:58+01:00")
        self.assertEqual(flags["arbiter_source"],
                         "verdicts_pre_arbiter.json")
        self.assertEqual(flags["pool"],
                         "arbiter_final_picks_only")
        self.assertEqual(flags["generated_at"],
                         "2026-12-24T02:40:00+00:00")

    def test_unpromoted_shape_unchanged(self):
        import build_report
        flags = build_report._slips_envelope_flags(
            {"generated_at_utc": "2026-12-24T01:23:01Z"},
            now=datetime(2026, 12, 24, 2, 40,
                         tzinfo=timezone.utc))
        self.assertEqual(
            flags, {"generated_at": "2026-12-24T01:23:01Z"})


if __name__ == "__main__":
    unittest.main()


class BannedDirectionParityTest(unittest.TestCase):
    """Slip builder and board presentation fence copies missed
    the Dodoma shape on 24 Dec 2026: Home To Score In Both
    Halves No reached a Bold 20 slip although the validator
    bans it. Both copies must judge the validator shape set,
    with lawful Yes, mixed half and Goal Bounds 0-3 shapes
    staying lawful. The producer lane fence lives on its own
    branch; this local parity helper is the one home both
    copies delegate to here, and it can delegate to the
    producer fence when the branches meet.
    """

    BANNED = [
        ("Home To Score In Both Halves", "No", "both_halves"),
        ("Away To Score In Both Halves", "No", "both_halves"),
        ("Home To Win Either Half", "No", "both_halves"),
        ("Goal Bounds", "0-2", "goal_bounds"),
        ("Goal Bounds", "1-2", "goal_bounds"),
        ("Goal Bounds - Away", "0", "goal_bounds"),
        ("Both Halves Under 1.5", "Yes", "both_halves"),
        ("Both Halves Over 0.5", "No", "both_halves"),
        ("GG/NG", "No", "btts"),
        ("Both Teams To Score", "No", "btts"),
        ("Over/Under", "Under 2.5", "totals"),
        ("Home Team Or Under 2.5", "Yes", "result_and_totals"),
        ("2nd Half - Total", "Under 1.5", "halves"),
    ]
    LAWFUL = [
        ("GG/NG", "Yes", "btts"),
        ("Both Teams To Score", "Yes", "btts"),
        ("1st Half - GG/NG", "Yes/No", "halves"),
        ("1st Half - GG/NG", "No/Yes", "halves"),
        ("Goal Bounds", "0-3", "goal_bounds"),
        ("Goal Bounds", "1-5+", "goal_bounds"),
        ("Home To Score In Both Halves", "Yes", "both_halves"),
        ("Home To Win Both Halves", "No", "both_halves"),
        ("Over/Under", "Over 0.5", "totals"),
        ("Double Chance", "Draw or Away", "double_chance"),
    ]

    def test_slip_and_presentation_match_validator_shapes(self):
        import board_presentation
        import slip_builder
        import validate_board
        for market, outcome, family in self.BANNED:
            row = {"market": market, "outcome": outcome,
                   "market_family": family}
            self.assertTrue(validate_board.is_under(row), row)
            self.assertTrue(
                slip_builder.is_under_direction(row), row)
            self.assertTrue(
                board_presentation._under_direction(row), row)
        for market, outcome, family in self.LAWFUL:
            row = {"market": market, "outcome": outcome,
                   "market_family": family}
            self.assertFalse(validate_board.is_under(row), row)
            self.assertFalse(
                slip_builder.is_under_direction(row), row)
            self.assertFalse(
                board_presentation._under_direction(row), row)
