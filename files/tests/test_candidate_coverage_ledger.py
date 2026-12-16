"""Candidate-coverage ledger tests (13 Dec 2026 P0 slice 1).

The ledger is a funnel per family, per fixture and per board:

    offered -> priced -> candidate -> selectable

- offered:    the book offered >=1 market name in the family.
- priced:     the engine priced the family (best_line recorded, a
              positive combined_score, or an explicit priced_families
              override from a candidate builder).
- candidate:  a concrete candidate line exists (non-empty best_line,
              selected, a candidates/candidate_families input, or the
              priced_families override, whose contract is "a candidate
              was built").
- selectable: candidate AND the family register stage is selectable.
              Shadow families are priced/recorded only -- a shadow
              candidate is never selectable, however strong.

Price stage (priced / partial / not priced) and register stage
(selectable / shadow / record_only) are two different axes and both
must be explicit per family. Any contradiction between the funnel,
the stages, a selected family, or a checklist claim is a FAIL, never
a PASS with false evidence (the an-checklist "every offered family
priced" PASS that only checked evaluated_families key presence).
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import market_coverage as mc  # noqa: E402
import market_register as mr  # noqa: E402


def _fx(**kw):
    base = {"markets_offered": [], "evaluated_families": {}}
    base.update(kw)
    return base


class ExplicitFamilySetsTest(unittest.TestCase):
    def test_every_family_has_both_stages_explicit(self):
        self.assertEqual(set(mc.FAMILY_MARKETS), set(mc.FAMILY_STAGE))
        self.assertEqual(set(mc.FAMILY_MARKETS),
                         set(mc.FAMILY_REGISTER_STAGE))
        for fam, stage in mc.FAMILY_REGISTER_STAGE.items():
            self.assertIn(stage, ("selectable", "shadow", "record_only"),
                          fam)

    def test_price_and_shadow_sets_partition_the_register(self):
        priced = mc.PRICED_FAMILIES | mc.PARTIAL_PRICED_FAMILIES
        self.assertFalse(priced & mc.NOT_PRICED_FAMILIES)
        self.assertEqual(priced | mc.NOT_PRICED_FAMILIES,
                         set(mc.FAMILY_MARKETS))
        reg = (mc.SELECTABLE_FAMILIES | mc.SHADOW_FAMILIES
               | mc.RECORD_ONLY_FAMILIES)
        self.assertEqual(reg, set(mc.FAMILY_MARKETS))
        self.assertFalse(mc.SELECTABLE_FAMILIES & mc.SHADOW_FAMILIES)
        self.assertFalse(mc.SHADOW_FAMILIES & mc.RECORD_ONLY_FAMILIES)

    def test_shadow_and_not_priced_families_named(self):
        # Shadow = priced/recorded for proof, never ships.
        # Test-change-reason: clean_sheet selectable since Peter
        # 16 Dec 2026 (offered 119/120, chosen 0 while shadow).
        self.assertEqual(mc.SHADOW_FAMILIES,
                         {"corners", "shots_on_target"})
        self.assertEqual(mc.NOT_PRICED_FAMILIES,
                         {"anytime_goalscorer",
                          "cards_shots_fouls_offsides"})
        self.assertEqual(mc.RECORD_ONLY_FAMILIES,
                         mc.NOT_PRICED_FAMILIES)
        # A shadow family must have a pricing path (partial or priced);
        # a not-priced family must be record_only. No silent overlap.
        for fam in mc.SHADOW_FAMILIES:
            self.assertIn(mc.FAMILY_STAGE[fam], ("priced", "partial"))
        self.assertIn("double_chance_total", mc.PARTIAL_PRICED_FAMILIES)
        for fam in mc.NOT_PRICED_FAMILIES:
            self.assertEqual(mc.FAMILY_REGISTER_STAGE[fam], "record_only")

    def test_register_stage_agrees_with_market_register(self):
        # Where every book name in the family classifies to one stage,
        # the explicit stage must match the register. Mixed families
        # are pinned explicitly instead of derived from the first name.
        mixed = {"cards_shots_fouls_offsides", "clean_sheet"}
        for fam, names in mc.FAMILY_MARKETS.items():
            if fam in mixed:
                continue
            stages = {mr.classify_market(n)["stage"] for n in names}
            self.assertEqual(stages, {mc.FAMILY_REGISTER_STAGE[fam]}, fam)
        self.assertEqual(
            mc.FAMILY_REGISTER_STAGE["cards_shots_fouls_offsides"],
            "record_only")  # cut family F-226, despite Shots names
        self.assertEqual(mc.FAMILY_REGISTER_STAGE["clean_sheet"],
                         "selectable")  # incl. win-to-nil names


class FunnelTest(unittest.TestCase):
    def test_fixture_funnel_offered_priced_candidate_selectable(self):
        cov = mc.fixture_coverage(
            ["1X2", "Corners - Over/Under", "Anytime Goalscorer"],
            {"1x2": {"best_line": {"market": "1X2", "outcome": "Home",
                                   "odds": 1.9},
                     "combined_score": 12.0},
             "corners": {"best_line": {"market": "Corners - Over/Under",
                                       "outcome": "Over 9.5",
                                       "odds": 1.85},
                         "combined_score": 9.0},
             "anytime_goalscorer": {"selected": False,
                                    "combined_score": 0.0,
                                    "reason": "no player model"}})
        self.assertTrue(cov["1x2"]["offered"])
        self.assertTrue(cov["1x2"]["priced"])
        self.assertTrue(cov["1x2"]["candidate"])
        self.assertTrue(cov["1x2"]["selectable"])
        # Shadow family, NB Over line: candidate on the selectable
        # path, and still counted shadow-priced (proof pending).
        self.assertTrue(cov["corners"]["candidate"])
        self.assertTrue(cov["corners"]["selectable"])
        self.assertTrue(cov["corners"]["shadow_priced"])
        self.assertEqual(cov["corners"]["register_stage"], "shadow")
        # Offered, not priced, record_only: explicit, not silent zero.
        ag = cov["anytime_goalscorer"]
        self.assertTrue(ag["offered"])
        self.assertFalse(ag["priced"] or ag["candidate"]
                         or ag["selectable"])
        self.assertEqual(ag["status"], "not priced")
        self.assertEqual(ag["register_stage"], "record_only")

    def test_priced_without_candidate_is_not_selectable(self):
        # Score recorded but no concrete line: priced, no candidate,
        # so nothing can ship from this family on this fixture.
        cov = mc.fixture_coverage(
            ["1X2"], {"1x2": {"combined_score": 7.5, "best_line": None}})
        self.assertTrue(cov["1x2"]["priced"])
        self.assertFalse(cov["1x2"]["candidate"])
        self.assertFalse(cov["1x2"]["selectable"])

    def test_candidate_input_and_priced_override(self):
        cov = mc.fixture_coverage(
            ["Over/Under", "GG/NG"], {},
            priced_families={"totals"},
            candidate_families={"btts"})
        # priced_families contract: a candidate was built.
        self.assertTrue(cov["totals"]["candidate"])
        self.assertTrue(cov["totals"]["selectable"])
        self.assertTrue(cov["btts"]["priced"])
        self.assertTrue(cov["btts"]["candidate"])
        self.assertTrue(cov["btts"]["selectable"])

    def test_board_ledger_counts_and_monotonic_funnel(self):
        board = mc.board_coverage([
            _fx(markets_offered=["1X2", "Corners - Over/Under"],
                evaluated_families={
                    "1x2": {"best_line": {"market": "1X2"}},
                    "corners": {"best_line": {"market": "Corners"}}},
                selected_family="1x2"),
            _fx(markets_offered=["1X2"],
                evaluated_families={"1x2": {"combined_score": 3.0}}),
            _fx(markets_offered=["Anytime Goalscorer"],
                evaluated_families={}),
        ])
        one = board["families"]["1x2"]
        self.assertEqual((one["offered"], one["priced"],
                          one["candidate"], one["selectable"]),
                         (2, 2, 1, 1))
        corn = board["families"]["corners"]
        # best_line market "Corners" names no NB Over line, so the
        # candidate is shadow-only: selectable stays 0.
        self.assertEqual((corn["offered"], corn["priced"],
                          corn["candidate"], corn["selectable"],
                          corn["shadow_priced"]), (1, 1, 1, 0, 1))
        self.assertEqual(board["contradictions"], [])
        self.assertEqual(board["checklist"]["status"], "PASS")
        for fam, row in board["families"].items():
            self.assertGreaterEqual(row["priced"], row["candidate"], fam)
            self.assertGreaterEqual(row["candidate"],
                                    row["selectable"], fam)

    def test_render_table_columns_align_with_ledger(self):
        board = mc.board_coverage([_fx(
            markets_offered=["1X2", "Corners - Over/Under"],
            evaluated_families={
                "1x2": {"best_line": {"market": "1X2"}},
                "corners": {"best_line": {"market": "Corners"}}})])
        table = mc.render_coverage_table(board)
        lines = [l for l in table.splitlines() if l.startswith("|")]
        header = [c.strip() for c in lines[0].strip("|").split("|")]
        for line in lines[2:]:
            cells = [c.strip() for c in line.strip("|").split("|")]
            self.assertEqual(len(cells), len(header), line)
        rows = {l.split("|")[1].strip(): l for l in lines[2:]}
        # 1x2 selectable is 1/1 -- the old table printed
        # offered_not_priced (0) under the selectable header.
        self.assertIn("| 1/1 | 1/1 | 1/1 | 1/1 |", rows["1x2"])
        self.assertIn("shadow", table)
        self.assertIn("candidate", table)


class ContradictionFailTest(unittest.TestCase):
    def test_priced_in_not_priced_family_fails(self):
        board = mc.board_coverage([_fx(
            markets_offered=["Anytime Goalscorer"],
            evaluated_families={
                "anytime_goalscorer": {"best_line": {"market": "Anytime"
                                                     " Goalscorer"}}})])
        self.assertEqual(board["checklist"]["status"], "FAIL")
        self.assertTrue(any("anytime_goalscorer" in c
                            for c in board["contradictions"]))

    def test_selected_clean_sheet_no_longer_contradicts(self):
        # Test-change-reason: clean_sheet selectable since Peter
        # 16 Dec 2026, so a selected pick is consistent now.
        board = mc.board_coverage([_fx(
            markets_offered=["Home Team Clean Sheet"],
            evaluated_families={
                "clean_sheet": {"best_line": {
                    "market": "Home Team Clean Sheet"}, "selected": True}},
            selected_family="clean_sheet")])
        self.assertFalse(any("clean_sheet" in c and "selected" in c
                             for c in board["contradictions"]))

    def test_corners_nb_over_path_is_the_only_shadow_exception(self):
        # Corners register stage is shadow (extended types record-only,
        # F-328) but NB total/team Over lines are selectable-path
        # (F-313). The ledger must say so explicitly, per line.
        board = mc.board_coverage([
            _fx(markets_offered=["Corners - Over/Under"],
                evaluated_families={"corners": {"best_line": {
                    "market": "Corners - Over/Under",
                    "outcome": "Over 9.5"}, "selected": True}},
                selected_family="corners"),
            _fx(markets_offered=["Corner Handicap"],
                evaluated_families={"corners": {"best_line": {
                    "market": "Corner Handicap",
                    "outcome": "Home (-1.5)"}}}),
        ])
        corn = board["families"]["corners"]
        self.assertEqual(corn["candidate"], 2)
        self.assertEqual(corn["selectable"], 1)
        self.assertEqual(corn["shadow_priced"], 2)
        self.assertEqual(board["checklist"]["status"], "PASS")
        self.assertIn("corners", mc.SELECTABLE_PATH_FAMILIES)

    def test_selected_without_candidate_fails(self):
        board = mc.board_coverage([_fx(
            markets_offered=["1X2"],
            evaluated_families={"1x2": {"combined_score": 0.0}},
            selected_family="1x2")])
        self.assertEqual(board["checklist"]["status"], "FAIL")

    def test_candidate_in_record_only_family_fails(self):
        board = mc.board_coverage([_fx(
            markets_offered=["Anytime Goalscorer"],
            evaluated_families={},
            candidate_families={"anytime_goalscorer"})])
        self.assertEqual(board["checklist"]["status"], "FAIL")
        self.assertTrue(any("anytime_goalscorer" in c
                            for c in board["contradictions"]))

    def test_checklist_claim_contradiction_fails(self):
        # The an-checklist disease: evidence claims every offered
        # family was priced while the ledger shows offered-not-priced.
        fixtures = [_fx(markets_offered=["1X2", "Anytime Goalscorer"],
                        evaluated_families={
                            "1x2": {"best_line": {"market": "1X2"}},
                            "anytime_goalscorer": {
                                "selected": False,
                                "combined_score": 0.0}})]
        status, evidence = mc.checklist_coverage_check(
            fixtures, claimed="every offered family priced")
        self.assertEqual(status, "FAIL")
        self.assertIn("anytime_goalscorer", evidence)
        # Without the false claim the same board is honest coverage:
        # offered-not-priced record_only is labelled, not a failure.
        status, _ = mc.checklist_coverage_check(fixtures)
        self.assertEqual(status, "PASS")

    def test_selected_corners_without_best_line_uses_pick_market(self):
        # Live 13 Dec shape: selected corners, best_line None, pick
        # market is an NB Over market -- selectable-path, not a FAIL.
        board = mc.board_coverage([_fx(
            markets_offered=["Away Team Total Corners"],
            evaluated_families={"corners": {"best_line": None,
                                            "selected": True,
                                            "combined_score": 40.0}},
            selected_family="corners",
            selected_market="Away Team Total Corners")])
        self.assertEqual(board["families"]["corners"]["selectable"], 1)
        self.assertEqual(board["checklist"]["status"], "PASS")

    def test_priced_not_offered_arithmetic(self):
        # Priced where the offered-name register missed the market:
        # offered + not_offered must still equal fixtures.
        board = mc.board_coverage([_fx(
            markets_offered=[],
            evaluated_families={"corners": {"best_line": {
                "market": "Corners - Over/Under"}}})])
        corn = board["families"]["corners"]
        self.assertEqual(corn["offered"] + corn["not_offered"], 1)
        self.assertEqual(board["contradictions"], [])

    def test_validate_ledger_catches_doctored_counts(self):
        board = mc.board_coverage([_fx(
            markets_offered=["1X2"],
            evaluated_families={"1x2": {"best_line": {"market": "1X2"}}})])
        board["families"]["corners"]["selectable"] = 1  # shadow ships
        board["families"]["1x2"]["candidate"] = 0       # funnel breaks
        problems = mc.validate_coverage_ledger(board)
        self.assertTrue(any("corners" in p for p in problems))
        self.assertTrue(any("1x2" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
