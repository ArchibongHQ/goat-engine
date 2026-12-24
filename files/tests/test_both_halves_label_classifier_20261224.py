"""Both Halves label and ban classifier (Peter, 24 Dec 2026 07:08 WAT).

The market is "Both Halves Under 1.5 - No". The raw Sportradar
template name is "Both Halves Under X.5" with the line carried in
the specifier (total=1.5, market_id 59); the template placeholder
must never reach a reader surface. "Both Halves Under 1.5 - Yes"
is banned Under direction. "Both Halves Under 1.5 - No" is not
banned and is allowed: it wins when at least one half has two or
more goals. Allowed in general does not make it a Tier 1 Over 1.5
leg for the 3 odds or Enhanced slips.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_gate
import build_report
import board_presentation
import book_slips_api
import build_feeling_lucky
import build_telegram_codes_message
import candidate_log
import directive_trace_gate
import exposure_cap
import market_register as mr
import merge_main
import release_gates
import safety_gates
import shadow_books
import slip_contract
import slip_gate
import story_selector
import story_validator
import tomorrow_close
import validate_board
import verify_board
from board_proof import evaluator as board_proof_evaluator
from engine import goat_verifier_rederive

# (market, specifier, outcome, family, banned)
MATRIX = [
    # Both Halves: Yes on Under banned, No allowed (Peter 24 Dec).
    ("Both Halves Under X.5", "total=1.5", "Yes", "both_halves", True),
    ("Both Halves Under X.5", "total=1.5", "No", "both_halves", False),
    ("Both Halves Under 1.5", "total=1.5", "Yes", "both_halves", True),
    ("Both Halves Under 1.5", "total=1.5", "No", "both_halves", False),
    ("Both Halves Over X.5", "total=1.5", "No", "both_halves", True),
    ("Both Halves Over X.5", "total=1.5", "Yes", "both_halves", False),
    ("Both Halves Over 0.5", "", "Yes", "both_halves", False),
    # GG/BTTS No banned, Yes allowed.
    ("GG/NG", "", "No", "btts", True),
    ("GG/NG", "", "Yes", "btts", False),
    ("BTTS", "", "No", "btts", True),
    ("Both Teams To Score", "", "No", "btts", True),
    # Totals: Over side lawful, Under side banned, any name shape.
    ("Over/Under", "total=2.5", "Over 2.5", "totals", False),
    ("Over/Under", "total=2.5", "Under 2.5", "totals", True),
    ("Over or Under", "total=2.5", "Over 2.5", "totals", False),
    ("Over or Under", "total=2.5", "Under 2.5", "totals", True),
    ("1st Half - Over/Under", "total=0.5", "Over 0.5", "halves", False),
    ("2nd Half - Total", "total=1.5", "Under 1.5", "halves", True),
    # Or Under combos win on the Under leg alone: banned any outcome.
    ("Home Team Or Under X.5", "total=2.5", "Yes", "result_and_totals", True),
    ("Home Team Or Under X.5", "total=2.5", "No", "result_and_totals", True),
    ("Away Team Or Under 2.5", "total=2.5", "Yes", "result_and_totals", True),
    ("Draw Or Under X.5", "total=2.5", "Yes", "result_and_totals", True),
    # Or Over combos: Yes is the goals side, allowed.
    ("Home Team Or Over X.5", "total=2.5", "Yes", "result_and_totals", False),
    ("Draw Or Over X.5", "total=2.5", "Yes", "result_and_totals", False),
    # Low Goal Bounds banned, goals-happen ranges allowed.
    ("Goal Bounds", "", "0-2", "goal_bounds", True),
    ("Goal Bounds", "", "0-3", "goal_bounds", False),
    # Low-goals No shapes banned.
    ("Home To Score In Both Halves", "", "No", "halves", True),
    ("Away To Score In Both Halves", "", "Yes", "halves", False),
    ("Home To Win Either Half", "", "No", "halves", True),
    ("Home To Win Either Half", "", "Yes", "halves", False),
]


def _leg(market, specifier, outcome, family):
    return {"market": market, "market_name": market,
            "specifier": specifier, "outcome": outcome,
            "market_family": family, "family": family,
            "verdict": "SELECTION"}


class TestDisplayLabel(unittest.TestCase):
    def test_x5_template_substitutes_specifier_line(self):
        cases = [
            ("Both Halves Under X.5", "total=1.5",
             "Both Halves Under 1.5"),
            ("Both Halves Over X.5", "total=0.5",
             "Both Halves Over 0.5"),
            ("Home Team Or Over X.5", "total=2.5",
             "Home Team Or Over 2.5"),
            ("Draw Or Under X.5", "total=3.5", "Draw Or Under 3.5"),
            ("Away Team Or Over X.5", "total=1.5&x=1",
             "Away Team Or Over 1.5"),
        ]
        for market, spec, want in cases:
            self.assertEqual(mr.display_market_name(market, spec), want)

    def test_bare_line_specifier_substitutes(self):
        self.assertEqual(
            mr.display_market_name("Both Halves Under X.5", "1.5"),
            "Both Halves Under 1.5")
        self.assertEqual(
            mr.display_market_name("Draw Or Over X.5", 2.5),
            "Draw Or Over 2.5")

    def test_no_line_never_invented(self):
        self.assertEqual(
            mr.display_market_name("Both Halves Under X.5", ""),
            "Both Halves Under X.5")
        self.assertEqual(
            mr.display_market_name("Both Halves Under X.5", None),
            "Both Halves Under X.5")

    def test_non_template_unchanged(self):
        self.assertEqual(mr.display_market_name("Over/Under", "total=2.5"),
                         "Over/Under")
        self.assertEqual(mr.display_market_name("", "total=2.5"), "")

    def test_selection_label_is_peter_wording(self):
        self.assertEqual(
            mr.selection_display_label(
                "Both Halves Under X.5", "total=1.5", "No"),
            "Both Halves Under 1.5 - No")
        self.assertEqual(
            mr.selection_display_label(
                "Both Halves Under 1.5", "total=1.5", "Yes"),
            "Both Halves Under 1.5 - Yes")
        self.assertEqual(
            mr.selection_display_label("Over/Under", "total=1.5",
                                       "Over 1.5"),
            "Over/Under Over 1.5")

    def test_canonical_identity_alias_equal(self):
        self.assertEqual(
            mr.canonical_market_identity("Both Halves Under X.5",
                                         "total=1.5"),
            mr.canonical_market_identity("Both Halves Under 1.5",
                                         "total=1.5"))
        self.assertNotEqual(
            mr.canonical_market_identity("Both Halves Under X.5",
                                         "total=1.5"),
            mr.canonical_market_identity("Both Halves Under 1.5",
                                         "total=2.5"))

    def test_card_surfaces_print_line_not_template(self):
        v = {"verdict": "SELECTION", "market": "Both Halves Under X.5",
             "specifier": "total=1.5", "outcome": "No", "odds": 1.95,
             "confidence": 55.0, "implied_prob": 51.3,
             "value_edge": 3.7, "lb_ev": 0.0}
        for text in (board_presentation.card_headline(v),
                     board_presentation.card_text(v)):
            self.assertIn("Both Halves Under 1.5", text)
            self.assertNotIn("X.5", text)


class TestClassifierParity(unittest.TestCase):
    def test_shared_classifier_matrix(self):
        for market, spec, outcome, family, banned in MATRIX:
            self.assertEqual(
                mr.is_under_direction(market, outcome, family), banned,
                (market, spec, outcome))

    def test_every_copy_agrees_with_shared(self):
        copies = [
            ("board_gate", lambda m, s, o, f:
                board_gate._is_under_market(m, o)),
            ("slip_contract", lambda m, s, o, f:
                slip_contract.is_under_direction(_leg(m, s, o, f))),
            ("safety_gates", lambda m, s, o, f:
                safety_gates.is_under_direction(m, o)),
            ("merge_main", lambda m, s, o, f:
                merge_main.is_under_direction(_leg(m, s, o, f))),
            ("telegram", lambda m, s, o, f:
                build_telegram_codes_message.is_under_direction(
                    _leg(m, s, o, f))),
            ("tomorrow_close", lambda m, s, o, f:
                tomorrow_close.is_under_or_gg_no(m, o, f)),
            ("verify_board", lambda m, s, o, f:
                verify_board._is_under_direction(_leg(m, s, o, f))),
            ("exposure_cap", lambda m, s, o, f:
                exposure_cap.is_under_direction(f, m, o)),
            ("directive_trace", lambda m, s, o, f:
                directive_trace_gate._under_leg(_leg(m, s, o, f))),
            ("release_gates", lambda m, s, o, f:
                release_gates._is_under_or_gg_no(_leg(m, s, o, f))),
            ("feeling_lucky", lambda m, s, o, f:
                build_feeling_lucky._is_under_direction(
                    _leg(m, s, o, f))),
            ("candidate_log", lambda m, s, o, f:
                candidate_log._row_banned(_leg(m, s, o, f))),
            ("shadow_books", lambda m, s, o, f:
                shadow_books.is_under_direction(_leg(m, s, o, f))),
            ("story_selector", lambda m, s, o, f:
                story_selector._leg_banned(_leg(m, s, o, f))),
            ("story_validator", lambda m, s, o, f:
                story_validator._is_under_leg(_leg(m, s, o, f))),
            ("board_proof", lambda m, s, o, f:
                board_proof_evaluator._is_forbidden(_leg(m, s, o, f))),
            ("validate_board", lambda m, s, o, f:
                validate_board.is_under(_leg(m, s, o, f))),
            ("verifier_rederive", lambda m, s, o, f:
                goat_verifier_rederive.is_under_direction(f, m, o)),
            ("board_presentation", lambda m, s, o, f:
                board_presentation._under_direction(_leg(m, s, o, f))),
        ]
        for name, fn in copies:
            for market, spec, outcome, family, banned in MATRIX:
                self.assertEqual(bool(fn(market, spec, outcome, family)),
                                 banned, (name, market, outcome))


class TestBookingIdentity(unittest.TestCase):
    def test_template_and_display_name_one_identity(self):
        canon = book_slips_api._canonical_market_name
        self.assertEqual(canon("Both Halves Under X.5", "total=1.5"),
                         "Both Halves Under 1.5")
        self.assertEqual(canon("Both Halves Under X.5", "total=1.5"),
                         canon("Both Halves Under 1.5", "total=1.5"))
        self.assertEqual(canon("Home Team Or Over X.5", "total=2.5"),
                         canon("Home Team Or Over 2.5", "total=2.5"))

    def test_specifier_and_outcome_still_exact(self):
        canon = book_slips_api._canonical_market_name
        want = (canon("Both Halves Under X.5", "total=1.5"),
                "total=1.5", "No")
        other_line = (canon("Both Halves Under 1.5", "total=2.5"),
                      "total=2.5", "No")
        other_outcome = (canon("Both Halves Under 1.5", "total=1.5"),
                         "total=1.5", "Yes")
        self.assertNotEqual(want, other_line)
        self.assertNotEqual(want, other_outcome)


class TestTier1GatePreserved(unittest.TestCase):
    def test_both_halves_no_is_not_a_tier1_leg(self):
        leg = _leg("Both Halves Under X.5", "total=1.5", "No",
                   "both_halves")
        for category in ("three_odds", "three_odds_enhanced"):
            self.assertFalse(
                slip_gate.leg_definition_ok(category, leg, {}),
                category)

    def test_over_15_is_the_tier1_leg(self):
        leg = _leg("Over/Under", "total=1.5", "Over 1.5", "totals")
        for category in ("three_odds", "three_odds_enhanced"):
            self.assertTrue(
                slip_gate.leg_definition_ok(category, leg, {}),
                category)


class TestInventoryRowsDisplayLabel(unittest.TestCase):
    def test_inventory_resolves_template_line(self):
        event = {"odds": {"markets": [
            {"name": "Both Halves Over X.5", "specifier": "total=1.5",
             "outcomes": {"Yes": 2.2, "No": 1.63}},
            {"name": "Home Team Or Over X.5", "specifier": "total=2.5",
             "outcomes": {"Yes": 1.04, "No": 7.8}},
            {"name": "1X2", "specifier": "",
             "outcomes": {"Home": 2.0}},
        ]}}
        rows = build_report.inventory_rows(event, {})
        self.assertEqual([row[0] for row in rows],
                         ["Both Halves Over 1.5",
                          "Home Team Or Over 2.5", "1X2"])
        self.assertNotIn("X.5", " ".join(row[0] for row in rows))


class TestTemplateScrub(unittest.TestCase):
    def test_scrub_names_line_never_invents(self):
        self.assertEqual(
            mr.scrub_template_text("Both Halves Under X.5 No"),
            "Both Halves Under line No")
        self.assertEqual(
            mr.scrub_template_text("Away Team Or Over X.5"),
            "Away Team Or Over line")

    def test_gv_pick_resolves_line(self):
        pick = {"market": "Both Halves Under X.5",
                "specifier": "total=1.5", "outcome": "No",
                "odds": 1.43}
        self.assertIn("Both Halves Under 1.5 No",
                      build_report._gv_pick(pick))


if __name__ == "__main__":
    unittest.main()
