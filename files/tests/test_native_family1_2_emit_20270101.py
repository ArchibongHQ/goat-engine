"""Native families 1 and 2 emit built rows, 1 Jan 2027.

Peter: all slips emit today as built in the 63, bookable, alias,
lawful empty or named exception, no missing, no padding. Family 1
is Stats market rows 4 to 9. Family 2 is Stats Best ranking rows
1, 2, 3, 19 and 25 with the 1.19 step, no 5.00 ceiling, row 25
verbatim labelled. Oracle builders stay verbatim, plumbing only.
"""
import os
import sys
import unittest

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import oracle_native_slips as native  # noqa: E402

FAMILY_KINDS = [
    "STATS_BEST", "STATS_BEST_TOP5", "STATS_BEST_TOP10",
    "STATS_GOALS", "STATS_BTTS", "STATS_TEAM_GOALS",
    "STATS_RESULT_HANDICAP", "STATS_HALVES",
    "STATS_CORRECT_SCORE", "STATS_TOP20", "TOP39_PRICE_ONLY",
]
POSITIONS = {
    "STATS_BEST": 13, "STATS_BEST_TOP5": 14,
    "STATS_BEST_TOP10": 15, "STATS_GOALS": 16,
    "STATS_BTTS": 17, "STATS_TEAM_GOALS": 18,
    "STATS_RESULT_HANDICAP": 19, "STATS_HALVES": 20,
    "STATS_CORRECT_SCORE": 21, "STATS_TOP20": 31,
    "TOP39_PRICE_ONLY": 37,
}


def leg(event, story, odds, chance=0.7, market="Total Goals",
        outcome="Over 2.5", specifier="total=2.5", **kw):
    row = {
        "eventId": event, "fixture": "Home %s v Away %s" % (event, event),
        "home": "Home %s" % event, "away": "Away %s" % event,
        "league": "League", "ko": "2027-01-01T16:00:00+01:00",
        "odds": odds, "mid": "18", "story": story,
        "key": "%s|%s|%s" % (market, specifier, outcome),
        "p_stats": chance, "p_stats_win": chance,
        "p_stats_push": 0.0, "delta_p": 0.05, "data_tier": 0,
        "story_strength": chance, "played_min": 10,
        "senior": True, "thin": False,
        "book_as": {"market_name": market, "specifier": specifier,
                    "selection_desc": outcome},
        "chance_provenance": native.NATIVE_CHANCE_PROVENANCE,
    }
    row.update(kw)
    return row


def build(chosen, legs_all=None, cfg=None):
    return native.build_native_categories(
        chosen, legs_all=legs_all or [], cfg=cfg,
        population_provenance=native.NATIVE_CHANCE_PROVENANCE)


def by_kind(entries):
    return {e["category"]: e for e in entries}


class FamilyEmitStateTest(unittest.TestCase):
    def test_family_rows_carry_position_and_one_state(self):
        chosen = [
            leg("e1", "GOALS", 1.80),
            leg("e2", "BTTS", 1.90, market="Both Teams To Score",
                outcome="Yes", specifier=""),
            leg("e3", "TEAM_GOALS", 1.70, market="Home Team Total",
                outcome="Over 1.5", specifier="total=1.5"),
            leg("e4", "RESULT_HANDICAP", 1.60, market="Double Chance",
                outcome="Home or Draw", specifier=""),
            leg("e5", "HALVES", 1.50, market="1st Half Total",
                outcome="Over 0.5", specifier="total=0.5"),
            leg("e6", "CORRECT_SCORE", 8.00, chance=0.2,
                market="Correct Score", outcome="2:1", specifier=""),
        ]
        entries = by_kind(build(chosen))
        for kind in FAMILY_KINDS:
            self.assertIn(kind, entries, kind)
            entry = entries[kind]
            self.assertEqual(entry["board_position"],
                             POSITIONS[kind], kind)
            self.assertIn(entry["state"],
                          ("bookable", "alias", "lawful_empty",
                           "named_exception"), kind)
            self.assertEqual(entry["achieved_count"],
                             len(entry["legs"]), kind)
        for kind in ("STATS_GOALS", "STATS_BTTS", "STATS_TEAM_GOALS",
                     "STATS_RESULT_HANDICAP", "STATS_HALVES",
                     "STATS_CORRECT_SCORE"):
            self.assertEqual(entries[kind]["state"], "bookable", kind)
            self.assertTrue(entries[kind]["booking_eligible"], kind)

    def test_empty_family_rows_are_lawful_empty_with_reason(self):
        entries = by_kind(build([]))
        for kind in FAMILY_KINDS:
            entry = entries[kind]
            self.assertEqual(entry["state"], "lawful_empty", kind)
            self.assertTrue(entry["empty_reason"], kind)
            self.assertFalse(entry["booking_eligible"], kind)
            self.assertNotIn("alias_of", entry, kind)

    def test_identical_rungs_alias_earliest_never_pad(self):
        # Alias rows retain their legs for display under the
        # 63 row law, with alias_of set and booking
        # eligibility false, so one code is shared and zero
        # extra booking calls happen. The lower bound stamp
        # keeps the legs in the Top 20 clean pool.
        chosen = [leg("e%d" % i, "GOALS", 1.80,
                      chance=0.9 - i * 0.01, lower_bound_ev=0.0)
                  for i in range(3)]
        entries = by_kind(build(chosen))
        self.assertEqual(entries["STATS_BEST"]["state"], "bookable")
        self.assertEqual(entries["STATS_BEST"]["achieved_count"], 3)
        self.assertEqual(entries["STATS_BEST"]["shortfall"], 37)
        for kind in ("STATS_BEST_TOP5", "STATS_BEST_TOP10",
                     "STATS_TOP20"):
            self.assertEqual(entries[kind]["state"], "alias", kind)
            self.assertEqual(entries[kind]["alias_of"],
                             "STATS_BEST", kind)
            self.assertEqual(
                [x["eventId"] for x in entries[kind]["legs"]],
                ["e0", "e1", "e2"], kind)
            self.assertFalse(entries[kind]["booking_eligible"],
                             kind)

    def test_mapped_population_is_named_exception_not_bookable(self):
        mapped = leg("e1", "GOALS", 1.80)
        mapped["chance_provenance"] = (
            "arbiter_final_confidence_mapped, not native stats "
            "story chance")
        entries = by_kind(native.build_native_categories([mapped]))
        self.assertEqual(entries["STATS_GOALS"]["state"],
                         "named_exception")
        self.assertFalse(entries["STATS_GOALS"]["booking_eligible"])


class StatsBestStepTest(unittest.TestCase):
    def test_below_119_steps_to_strongest_other_line_both_print(self):
        chosen = [leg("e1", "GOALS", 1.18, chance=0.95)]
        other = leg("e1", "BTTS", 1.45, chance=0.80,
                    market="Both Teams To Score", outcome="Yes",
                    specifier="")
        weaker = leg("e1", "HALVES", 2.10, chance=0.60,
                     market="1st Half Total", outcome="Over 0.5",
                     specifier="total=0.5")
        entries = by_kind(build(chosen, legs_all=[other, weaker]))
        best = entries["STATS_BEST"]
        self.assertEqual([l["odds"] for l in best["legs"]], [1.45])
        step = best["legs"][0]["stats_best_step"]
        self.assertEqual(step["original"]["odds"], 1.18)
        self.assertEqual(step["stepped"]["odds"], 1.45)
        self.assertIn("1.19", step["rule"])
        self.assertEqual(best["stats_best_census"]["stepped"], 1)
        # Chosen leg still reaches its own story row.
        self.assertEqual(
            [l["odds"] for l in entries["STATS_GOALS"]["legs"]],
            [1.18])

    def test_exactly_119_does_not_step_and_above_5_accepted(self):
        chosen = [leg("e1", "GOALS", 1.19, chance=0.95),
                  leg("e2", "GOALS", 6.50, chance=0.30)]
        entries = by_kind(build(chosen))
        odds = sorted(l["odds"]
                      for l in entries["STATS_BEST"]["legs"])
        self.assertEqual(odds, [1.19, 6.50])
        census = entries["STATS_BEST"]["stats_best_census"]
        self.assertEqual(census["refused_by_5_ceiling"], 0)
        self.assertNotIn("5.00", census["band"])

    def test_all_below_119_out_of_pool_only_reason_printed(self):
        chosen = [leg("e1", "GOALS", 1.10, chance=0.95)]
        other = leg("e1", "BTTS", 1.15, chance=0.90,
                    market="Both Teams To Score", outcome="Yes",
                    specifier="")
        entries = by_kind(build(chosen, legs_all=[other]))
        best = entries["STATS_BEST"]
        self.assertEqual(best["legs"], [])
        census = best["stats_best_census"]
        self.assertEqual(census["no_step_out_of_pool_only"], 1)
        self.assertEqual(
            census["excluded_from_board_for_floor_alone"], 0)
        self.assertTrue(any("1.19" in r["reason"]
                            for r in census["pool_only_exclusions"]))
        self.assertEqual(
            [l["odds"] for l in entries["STATS_GOALS"]["legs"]],
            [1.10])

    def test_banned_direction_never_step_target(self):
        chosen = [leg("e1", "GOALS", 1.18, chance=0.95)]
        banned = leg("e1", "GOALS", 1.90, chance=0.99,
                     outcome="Under 2.5")
        entries = by_kind(build(chosen, legs_all=[banned]))
        self.assertEqual(entries["STATS_BEST"]["legs"], [])

    def test_row25_verbatim_labelled_price_only(self):
        chosen = [leg("e%d" % i, "GOALS", 1.50 + i * 0.1,
                      chance=0.9 - i * 0.05) for i in range(3)]
        entry = by_kind(build(chosen))["TOP39_PRICE_ONLY"]
        self.assertIn("price only", entry["name"].lower())
        self.assertIn("price", entry["ranking_basis"].lower())
        self.assertNotIn("conviction",
                         entry["ranking_basis"].lower())


class SecurityBlockRepairTest(unittest.TestCase):
    def test_identical_set_aliases_across_family_rows(self):
        entries = by_kind(build([leg("e1", "GOALS", 1.80)]))
        self.assertEqual(entries["STATS_BEST"]["state"], "bookable")
        for kind in ("STATS_GOALS", "TOP39_PRICE_ONLY"):
            self.assertEqual(entries[kind]["state"], "alias", kind)
            self.assertEqual(entries[kind]["alias_of"],
                             "STATS_BEST", kind)
            self.assertFalse(entries[kind]["booking_eligible"],
                             kind)

    def test_banned_or_unproven_leg_never_bookable(self):
        banned = leg("e1", "GOALS", 1.90, outcome="Under 2.5")
        entries = by_kind(build([banned]))
        self.assertNotEqual(entries["STATS_GOALS"]["state"],
                            "bookable")
        no_id = leg(None, "GOALS", 1.80)
        entries = by_kind(build([no_id]))
        self.assertNotEqual(entries["STATS_GOALS"]["state"],
                            "bookable")
        bad_chance = leg("e2", "GOALS", 1.80, chance=99)
        entries = by_kind(build([bad_chance]))
        self.assertNotEqual(entries["STATS_GOALS"]["state"],
                            "bookable")

    def test_hostile_shapes_do_not_crash(self):
        chosen = [leg("e1", "GOALS", "1.80"), "junk", None]
        chosen[0]["book_as"] = "junk"
        entries = build(chosen, legs_all=["junk", None,
                                          leg("e1", "BTTS", 1.45)])
        self.assertTrue(entries)


class ReviewRepairTwoTest(unittest.TestCase):
    def test_hostile_odds_named_not_crash(self):
        for odds in (float("nan"), float("inf"), True, None,
                     "junk", [1], {"a": 1}):
            entries = by_kind(build([leg("e1", "GOALS", odds)]))
            self.assertNotEqual(
                entries["STATS_BEST"]["state"], "bookable", odds)

    def test_no_booking_identity_not_bookable(self):
        no_book = leg("e1", "GOALS", 1.80)
        no_book["book_as"] = {}
        no_book["key"] = None
        entries = by_kind(build([no_book]))
        # 2 Jan 2027 review fix: unlawful legs leave the
        # row whether or not a lawful leg remains, so the
        # emptied row ships lawful empty with the exclusion
        # named. It claims and books nothing, exactly as a
        # named exception did, and no unlawful leg remains
        # for the verifier or census to count.
        self.assertEqual(entries["STATS_BEST"]["state"],
                         "lawful_empty")
        self.assertEqual(entries["STATS_BEST"]["legs"], [])
        # Pool pre filtering now removes the unlawful leg
        # before selection, so the builder reason names
        # the empty pool instead of a post builder
        # exclusion count.
        self.assertTrue(
            entries["STATS_BEST"]["empty_reason"])
        # Key is free text, not identity: it neither books
        # nor refuses the lawful book_as identity.
        banned_key = leg("e1", "GOALS", 1.80)
        banned_key["key"] = "Under 2.5"
        entries = by_kind(build([banned_key]))
        self.assertEqual(entries["STATS_BEST"]["state"],
                         "bookable")

    def test_lean_or_gated_step_target_skipped(self):
        chosen = [leg("e1", "GOALS", 1.10)]
        lean = leg("e1", "BTTS", 1.45)
        lean["lean"] = True
        lawful = leg("e1", "HALVES", 2.10)
        entries = by_kind(build(chosen,
                                legs_all=[lean, lawful]))
        best = entries["STATS_BEST"]
        self.assertEqual([l["story"] for l in best["legs"]],
                         ["HALVES"])
        self.assertEqual(best["stats_best_census"]["stepped"], 1)

    def test_no_population_reason_is_honest(self):
        entries = by_kind(build([leg("e1", "GOALS", 1.10)]))
        census = entries["STATS_BEST"]["stats_best_census"]
        reason = census["pool_only_exclusions"][0]["reason"]
        self.assertIn("no analysed leg population", reason)


class ReviewRepairRetainedTest(unittest.TestCase):
    """Genuine repairs retained under structural identity.

    Rounds 3 to 22 selection free-text probe classes are
    retired with the synonym fence they judged: free text
    neither books nor refuses a lawful identity, and
    StructuralIdentityTest below judges identity instead.
    Census, band, alias, hostile shape, specifier type and
    the Both Halves Under 1.5 No exception repairs remain.
    """

    def test_census_counts_printed_steps_only(self):
        chosen = [leg("e%d" % i, "GOALS", 1.80,
                      chance=0.99 - i * 0.001)
                  for i in range(40)]
        chosen.append(leg("e99", "GOALS", 1.10, chance=0.50))
        step = leg("e99", "BTTS", 1.45, chance=0.51)
        entries = by_kind(build(chosen, legs_all=[step]))
        census = entries["STATS_BEST"]["stats_best_census"]
        self.assertEqual(census["printed_count"], 40)
        self.assertEqual(census["stepped"], 0)
        self.assertEqual(census["unstepped"], 40)
        self.assertIn("e99", census["builder_dropped"])

    def test_cfg_market_floor_does_not_bind(self):
        cfg = {"band": {"market_floors": {"goals_over_1_5": 1.5}}}
        entries = by_kind(build([leg("e1", "GOALS", 1.30)],
                                cfg=cfg))
        self.assertEqual(entries["STATS_GOALS"]["state"],
                         "alias")
        self.assertEqual(entries["STATS_GOALS"]["qualified_count"],
                         1)
        self.assertEqual(entries["STATS_BEST"]["state"],
                         "bookable")

    def test_alias_qualified_count_true(self):
        # The lower bound stamp keeps the legs in the Top 20
        # clean pool, so every rung aliases with the true
        # qualified count.
        entries = by_kind(build(
            [leg("e%d" % i, "GOALS", 1.80, lower_bound_ev=0.0)
             for i in range(3)]))
        for kind in ("STATS_BEST_TOP5", "STATS_BEST_TOP10",
                     "STATS_GOALS", "STATS_TOP20",
                     "TOP39_PRICE_ONLY"):
            self.assertEqual(entries[kind]["qualified_count"], 3,
                             kind)
            self.assertEqual(entries[kind]["shortfall"], 0, kind)

    def test_hostile_identity_shapes_named(self):
        bad = leg("e1", "GOALS", 1.80)
        bad["key"] = ["x"]
        self.assertTrue(build([bad]))
        no_id = leg("e1", "GOALS", 1.80)
        del no_id["eventId"]
        entries = by_kind(build([no_id]))
        self.assertNotEqual(entries["STATS_BEST"]["state"],
                            "bookable")
        junk = leg("e2", "GOALS", 1.80)
        junk["story_strength"] = "junk"
        self.assertTrue(build([junk]))

    def test_non_text_specifier_refused(self):
        bad = leg("e1", "GOALS", 1.80)
        bad["book_as"]["specifier"] = ["total=2.5"]
        entries = by_kind(build([bad]))
        self.assertNotEqual(entries["STATS_BEST"]["state"],
                            "bookable")

    def exception_leg(self):
        return leg("e1", "HALVES", 1.80,
                   market="Both Halves Under 1.5",
                   outcome="No", specifier="")

    def test_exception_leg_ships(self):
        entries = by_kind(build([self.exception_leg()]))
        self.assertEqual(entries["STATS_BEST"]["state"],
                         "bookable")


class StructuralIdentityTest(unittest.TestCase):
    """Identity, not free text, judges a family leg.

    Coordinator decision 1 Jan 2027, reversible by Peter in
    exact words, never Peter approval: stop the scoreless
    synonym chase. The SportyBet identity triple market name,
    specifier, outcome, bound to the row story source, is the
    only direction evidence. Free text in selection or key
    neither books nor refuses a lawful identity, and a
    synonym identity that is not a canonical SportyBet
    market and outcome shape never books.
    """

    def state(self, row):
        return by_kind(build([row]))["STATS_BEST"]["state"]

    def test_free_text_synonyms_neither_book_nor_refuse(self):
        for text in ("LowTotalGoals", "NoNetting", "GG No",
                     "Under 2.5", "Correct Score 0-0",
                     "BothHalvesUnder15Yes", "Sunderland"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            good["key"] = text
            self.assertEqual(self.state(good), "bookable", text)

    def test_banned_identity_refused(self):
        cases = [
            leg("e1", "GOALS", 1.80, market="Over/Under",
                outcome="Under 2.5", specifier="total=2.5"),
            leg("e1", "BTTS", 1.80, market="GG/NG",
                outcome="NG", specifier=""),
            leg("e1", "BTTS", 1.80,
                market="Both Teams To Score", outcome="No",
                specifier=""),
            leg("e1", "CORRECT_SCORE", 8.0, chance=0.2,
                market="Correct Score", outcome="0:0",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Both Halves Under X.5", outcome="Yes",
                specifier="total=1.5"),
            leg("e1", "HALVES", 1.80,
                market="Both Halves Under 1.5", outcome="Yes",
                specifier=""),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])

    def test_lawful_identity_ships(self):
        cases = [
            leg("e1", "GOALS", 1.80, market="Over/Under",
                outcome="Over 2.5", specifier="total=2.5"),
            leg("e1", "BTTS", 1.80, market="GG/NG",
                outcome="GG", specifier=""),
            leg("e1", "CORRECT_SCORE", 8.0, chance=0.2,
                market="Correct Score", outcome="2:1",
                specifier=""),
            leg("e1", "CORRECT_SCORE", 8.0, chance=0.2,
                market="Correct Score", outcome="0:1",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Both Halves Under X.5", outcome="No",
                specifier="total=1.5"),
            leg("e1", "HALVES", 1.80,
                market="Both Halves Under 1.5", outcome="No",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Double Chance",
                outcome="Home or Draw", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team Clean Sheet", outcome="Yes",
                specifier=""),
        ]
        for row in cases:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])

    def test_synonym_identity_never_books(self):
        cases = [
            leg("e1", "GOALS", 1.80, market="LowTotalGoals",
                outcome="Yes", specifier=""),
            leg("e1", "GOALS", 1.80, market="Total Goals",
                outcome="LowTotalGoals", specifier=""),
            leg("e1", "GOALS", 1.80, market="Quantum Market",
                outcome="Yes", specifier=""),
            leg("e1", "BTTS", 1.80, market="GG/NG",
                outcome="BothScore", specifier=""),
            leg("e1", "GOALS", 1.80, market="Low Total Goals",
                outcome="Yes", specifier=""),
            leg("e1", "GOALS", 1.80, market="Over/Under",
                outcome="Over 3.5", specifier="total=2.5"),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])

    def test_duplicate_identity_conflict_refused(self):
        row = leg("e1", "BTTS", 1.80,
                  market="Both Teams To Score", outcome="Yes",
                  specifier="")
        row["outcome"] = "No"
        self.assertNotEqual(self.state(row), "bookable")
        row = leg("e1", "GOALS", 1.80)
        row["market"] = "Over/Under"
        row["outcome"] = "Over 2.5"
        row["specifier"] = "total=2.5"
        self.assertNotEqual(self.state(row), "bookable")
        row = leg("e1", "GOALS", 1.80)
        row["market"] = "Total Goals"
        row["outcome"] = "Over 2.5"
        row["specifier"] = "total=2.5"
        self.assertEqual(self.state(row), "bookable")

    def test_unknown_story_source_refused(self):
        row = leg("e1", "GOALS_LOW", 1.80)
        self.assertNotEqual(self.state(row), "bookable")

    def test_structural_rereview_banned_identities(self):
        # Identity shapes, not synonyms: the Both Halves
        # exception is scoped to the 1.5 line, both clean
        # sheets name 0-0, a 0-1 goal bound is Under
        # direction, and a correct score combo of only
        # 0:0 pairs is exact zero.
        cases = [
            leg("e1", "HALVES", 1.80,
                market="Both Halves Under 2.5", outcome="No",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Both Halves Under X.5", outcome="No",
                specifier="total=2.5"),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Both Teams Clean Sheet", outcome="Yes",
                specifier=""),
            leg("e1", "GOALS", 1.80, market="Exact Goals",
                outcome="0-1", specifier=""),
            leg("e1", "GOALS", 1.80, market="Multigoals",
                outcome="0 or 1", specifier=""),
            leg("e1", "CORRECT_SCORE", 8.0, chance=0.2,
                market="Correct Score",
                outcome="0:0 or 0:0", specifier=""),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])
        lawful = [
            leg("e1", "HALVES", 1.80,
                market="Both Halves Under 1.5", outcome="No",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team Clean Sheet", outcome="Yes",
                specifier=""),
            leg("e1", "GOALS", 1.80, market="Multigoals",
                outcome="1-3", specifier=""),
            leg("e1", "CORRECT_SCORE", 8.0, chance=0.2,
                market="Correct Score",
                outcome="0:0 or 1:1", specifier=""),
        ]
        for row in lawful:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])

    def test_structural_rereview2_identity_parity(self):
        # Register parity shapes: low goal bounds, Or Under
        # combos, no-scorer and both-sides clean sheet name
        # banned directions; mixed half GG, multiscores
        # lists and excluded exact counts stay lawful.
        cases = [
            leg("e1", "GOALS", 1.80, market="Goal Bounds",
                outcome="0-2", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Goal Bounds - Away",
                outcome="1-2", specifier=""),
            leg("e1", "GOALS", 1.80, market="Multigoals",
                outcome="1-2", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Home Team Or Under X.5",
                outcome="Over 2.5", specifier="total=2.5"),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer",
                outcome="No Goalscorer", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Each Team Clean Sheet",
                outcome="Yes", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Excluded Goals",
                outcome="5+", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="1X2", outcome="Neither",
                specifier=""),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])
        lawful = [
            leg("e1", "GOALS", 1.80, market="Goal Bounds",
                outcome="0-3", specifier=""),
            leg("e1", "BTTS", 1.80, market="GG/NG",
                outcome="Yes/No", specifier=""),
            leg("e1", "BTTS", 1.80, market="GG/NG",
                outcome="No/Yes", specifier=""),
            leg("e1", "CORRECT_SCORE", 8.0, chance=0.2,
                market="Multiscores",
                outcome="1:0, 2:0 or 3:0", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Excluded Goals",
                outcome="0", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team Clean Sheet",
                outcome="Yes", specifier=""),
        ]
        for row in lawful:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])

    def test_structural_rereview3_identity_shapes(self):
        # Both clean sheets name 0-0 however the two sides
        # are named; a banned outcome cannot ride a 1X2
        # identity; a totals Over needs its line in the
        # outcome or the specifier; Draw No Bet has no Draw
        # selection; an excluded low range settles above it.
        cases = [
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home And Away Clean Sheet",
                outcome="Yes", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team And Away Team Clean Sheets",
                outcome="Yes", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="GG No", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="0:0", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Neither Team", specifier=""),
            leg("e1", "GOALS", 1.80, market="Total Goals",
                outcome="Over", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Draw No Bet", outcome="Draw",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Double Chance",
                outcome="Draw or Draw", specifier=""),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])
        lawful = [
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Both Teams Clean Sheet",
                outcome="No", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Arsenal", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Draw", specifier=""),
            leg("e1", "GOALS", 1.80, market="Total Goals",
                outcome="Over", specifier="total=2.5"),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Draw No Bet", outcome="Home",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Excluded Goals",
                outcome="0-1", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Excluded Goals",
                outcome="1-2", specifier=""),
        ]
        for row in lawful:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])

    def test_structural_rereview4_identity_shapes(self):
        # A result, scorer or handicap identity carries only
        # its own outcome shape: a Yes, GG, Over or Even
        # outcome is not a team, a no-scorer outcome is not
        # a player, and a score pair is not a handicap line.
        # Double Chance covers exactly two results. A
        # reversed range and an Over 0 line are not
        # identities at all.
        cases = [
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Yes", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="GG", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Over 2.5", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Even", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Draw No Bet", outcome="Yes",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer",
                outcome="GG No", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer",
                outcome="Neither Team", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer",
                outcome="0:0", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="0:0",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="No 1",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Double Chance", outcome="Home",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Double Chance",
                outcome="Home or Away or Draw",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Excluded Goals", outcome="2-0",
                specifier=""),
            leg("e1", "GOALS", 1.80, market="Exact Goals",
                outcome="3-1", specifier=""),
            leg("e1", "GOALS", 1.80, market="Total Goals",
                outcome="Over 0", specifier=""),
            leg("e1", "GOALS", 1.80, market="Total Goals",
                outcome="Over", specifier="total=0"),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])
        lawful = [
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Arsenal", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80, market="1X2",
                outcome="Draw", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Draw No Bet", outcome="Arsenal",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer",
                outcome="Player Name", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="Home -1",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="Arsenal +1.5",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Double Chance",
                outcome="Home or Draw", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Double Chance", outcome="1X",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Excluded Goals", outcome="0-1",
                specifier=""),
            leg("e1", "GOALS", 1.80, market="Multigoals",
                outcome="1-3", specifier=""),
            leg("e1", "GOALS", 1.80, market="Total Goals",
                outcome="Over 0.5", specifier="total=0.5"),
        ]
        for row in lawful:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])

    def test_structural_rereview5_identity_shapes(self):
        # A handicap side, a scorer player, a scoring half
        # and a winning side each carry only their own
        # outcome shape. A Yes, GG, Even or Over outcome is
        # none of those identities, and a first or second
        # half outcome is a lawful scoring-half identity.
        cases = [
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="Yes 1",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="GG 1",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="Over 2.5",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="Home 1 2",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer", outcome="Yes",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer", outcome="GG",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer",
                outcome="Over 2.5", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer", outcome="Home",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Highest Scoring Half", outcome="Yes",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Highest Scoring Half", outcome="GG",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Team To Win", outcome="GG",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Team To Win", outcome="0:1",
                specifier=""),
            leg("e1", "CARDS", 1.80, market="Sending Off",
                outcome="GG", specifier=""),
            leg("e1", "CARDS", 1.80, market="Sending Off",
                outcome="Even", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="First Team To Score", outcome="Yes",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="First Team To Score", outcome="Both",
                specifier=""),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])
        lawful = [
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="Home -1",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Handicap", outcome="Draw +1",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Anytime Goalscorer",
                outcome="Player Name", specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Highest Scoring Half",
                outcome="1st Half", specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Highest Scoring Half",
                outcome="2nd Half", specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Highest Scoring Half",
                outcome="Draw", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Team To Win", outcome="Arsenal",
                specifier=""),
            # Cards book only where the pricing basis is
            # proven first, so the lawful identity case
            # carries the proven basis stamp.
            leg("e1", "CARDS", 1.80, market="Sending Off",
                outcome="Yes", specifier="",
                pricing_basis={"proven": True, "story": "CARDS",
                               "eventId": "e1", "sample_home": 12,
                               "sample_away": 11, "rate_home": 2.1,
                               "rate_away": 1.9,
                               "opponent_adjusted": True,
                               "referee_basis": "referee sample 20",
                               "provenance_home": "home counts",
                               "provenance_away": "away counts"}),
            leg("e1", "GOALS", 1.80,
                market="First Team To Score", outcome="Home",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Which Team To Score", outcome="Both",
                specifier=""),
        ]
        for row in lawful:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])

    def test_structural_rereview6_identity_shapes(self):
        # A result, win-to-nil, lead or first/last event
        # identity names a side or team, never Yes or GG.
        # Next team to score names one side only. GG and
        # Even belong to their own classes, not the
        # fallback. A team name is a lawful half result.
        cases = [
            leg("e1", "HALVES", 1.80,
                market="First Half Result", outcome="Yes",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Half Time Result", outcome="GG",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Win To Nil", outcome="GG",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Win To Nil", outcome="GG",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Lead At Half Time", outcome="GG",
                specifier=""),
            leg("e1", "CORNERS", 1.80, market="First Corner",
                outcome="Yes", specifier=""),
            leg("e1", "CORNERS", 1.80, market="Last Corner",
                outcome="GG", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Next Team To Score", outcome="Yes",
                specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Next Team To Score", outcome="Both",
                specifier=""),
            leg("e1", "GOALS", 1.80, market="Posts",
                outcome="GG", specifier=""),
            leg("e1", "GOALS", 1.80, market="Crossbars",
                outcome="Even", specifier=""),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])
        lawful = [
            leg("e1", "HALVES", 1.80,
                market="First Half Result",
                outcome="Arsenal", specifier=""),
            leg("e1", "HALVES", 1.80,
                market="First Half Result", outcome="Draw",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Win To Nil", outcome="Arsenal",
                specifier=""),
            leg("e1", "CORNERS", 1.80, market="First Corner",
                outcome="Home", specifier=""),
            leg("e1", "GOALS", 1.80,
                market="Next Team To Score", outcome="Home",
                specifier=""),
            leg("e1", "GOALS", 1.80, market="Posts",
                outcome="Yes", specifier=""),
            leg("e1", "BTTS", 1.80,
                market="Both Teams To Score", outcome="GG",
                specifier=""),
        ]
        for row in lawful:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])

    def test_side_named_win_to_nil_and_lead_yes_no(self):
        # Real SportyBet names carry the side in the market
        # name, so the outcome is Yes or No, not a side.
        # Catalogue counts: 2nd Half Away to Win to Nil
        # Y/N on 116 fixtures, lead names on 92 fixtures.
        lawful = [
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team Win To Nil", outcome="Yes",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team Win To Nil", outcome="No",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Away Team Win To Nil", outcome="Yes",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="HT Home to Win to Nil Yes/No",
                outcome="Yes", specifier=""),
            leg("e1", "HALVES", 1.80,
                market="2nd Half Away to Win to Nil Y/N",
                outcome="Yes", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team to lead by 1 Goal",
                outcome="Yes", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team to lead by 1 Goal",
                outcome="No", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Away Team to lead by 2 Goals",
                outcome="Yes", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Any Team to lead by 3 Goals",
                outcome="Yes", specifier=""),
        ]
        for row in lawful:
            self.assertEqual(self.state(row), "bookable",
                             row["book_as"])
        cases = [
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Win To Nil", outcome="Yes",
                specifier=""),
            leg("e1", "HALVES", 1.80,
                market="Lead At Half Time", outcome="Yes",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team Win To Nil", outcome="GG",
                specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team Win To Nil",
                outcome="Arsenal", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team to lead by 1 Goal",
                outcome="GG", specifier=""),
            leg("e1", "RESULT_HANDICAP", 1.80,
                market="Home Team to lead by 1 Goal",
                outcome="Draw", specifier=""),
        ]
        for row in cases:
            self.assertNotEqual(self.state(row), "bookable",
                                row["book_as"])


if __name__ == "__main__":
    unittest.main()
