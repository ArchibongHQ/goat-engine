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
        chosen = [leg("e%d" % i, "GOALS", 1.80, chance=0.9 - i * 0.01)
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
            self.assertEqual(entries[kind]["legs"], [], kind)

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
        self.assertEqual(entries["STATS_BEST"]["state"],
                         "named_exception")
        banned_key = leg("e1", "GOALS", 1.80)
        banned_key["key"] = "Under 2.5"
        entries = by_kind(build([banned_key]))
        self.assertNotEqual(entries["STATS_BEST"]["state"],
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


class ReviewRepairThreeTest(unittest.TestCase):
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
        entries = by_kind(build(
            [leg("e%d" % i, "GOALS", 1.80) for i in range(3)]))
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

    def test_banned_btts_no_text_refused(self):
        bad = leg("e1", "GOALS", 1.80)
        bad["selection"] = "Both Teams To Score No"
        entries = by_kind(build([bad]))
        self.assertNotEqual(entries["STATS_BEST"]["state"],
                            "bookable")


class ReviewRepairFourTest(unittest.TestCase):
    def test_bare_no_beside_btts_yes_refused(self):
        for field in ("outcome", "key", "selection"):
            bad = leg("e1", "BTTS", 1.80,
                      market="Both Teams To Score",
                      outcome="Yes", specifier="")
            bad[field] = "No"
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", field)

    def test_correct_score_zero_spellings_refused(self):
        for text in ("Correct Score 0-0", "Correct Score nil-nil",
                     "Correct Score 0 : 0"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_non_text_specifier_refused(self):
        bad = leg("e1", "GOALS", 1.80)
        bad["book_as"]["specifier"] = ["total=2.5"]
        entries = by_kind(build([bad]))
        self.assertNotEqual(entries["STATS_BEST"]["state"],
                            "bookable")


class ReviewRepairFiveTest(unittest.TestCase):
    def exception_leg(self):
        return leg("e1", "HALVES", 1.80,
                   market="Both Halves Under 1.5",
                   outcome="No", specifier="")

    def test_exception_leg_ships(self):
        entries = by_kind(build([self.exception_leg()]))
        self.assertEqual(entries["STATS_BEST"]["state"],
                         "bookable")

    def test_banned_beside_exception_refused(self):
        for field, text in (
                ("selection",
                 "Both Halves Under 1.5 Both Teams To Score No"),
                ("outcome",
                 "Both Halves Both Teams To Score No"),
                ("key",
                 "Both Halves Under 1.5|Both Teams To Score|No")):
            bad = self.exception_leg()
            bad[field] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", field)

    def test_correct_score_spaced_spellings_refused(self):
        for text in ("Correct Score 0 - 0",
                     "Correct Score nil - nil",
                     "Correct Score 0/0"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)


class ReviewRepairSixTest(unittest.TestCase):
    def test_banned_split_around_exception_refused(self):
        base = leg("e1", "HALVES", 1.80,
                   market="Both Halves Under 1.5",
                   outcome="No", specifier="")
        for field, text in (
                ("selection",
                 "Both Teams To Score Both Halves Under 1.5 No"),
                ("outcome",
                 "Both Teams To Score Both Halves Under 1.5 No"),
                ("key",
                 "Both Teams To Score|Both Halves Under 1.5|No")):
            bad = dict(base)
            bad[field] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", field)
        entries = by_kind(build([base]))
        self.assertEqual(entries["STATS_BEST"]["state"],
                         "bookable")

    def test_correct_score_tab_spelling_refused(self):
        bad = leg("e1", "GOALS", 1.80)
        bad["selection"] = "Correct Score 0\t-\t0"
        entries = by_kind(build([bad]))
        self.assertNotEqual(entries["STATS_BEST"]["state"],
                            "bookable")


class ReviewRepairSevenTest(unittest.TestCase):
    def test_correct_score_name_spacing_refused(self):
        for text in ("Correct  Score 0-0", "Correct\tScore 0-0",
                     "Correct-Score 0-0"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)


class ReviewRepairEightTest(unittest.TestCase):
    def test_correct_score_punctuation_and_nil_refused(self):
        for text in ("Correct.Score 0-0", "Correct_Score 0-0",
                     "Correct/Score 0-0", "Correct:Score 0-0",
                     "Correct Score 0.0", "Correct Score nil:nil",
                     "Correct Score nil/nil", "Correct Score 0-nil",
                     "Correct Score nil-0", "Win.Either.Half No"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_correct_score_ships(self):
        for text in ("Correct Score 2:1", "Correct Score 10-0",
                     "Correct Score 0-10", "Correct Score 1:0"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairNineTest(unittest.TestCase):
    def test_joined_and_plain_banned_spellings_refused(self):
        for text in ("GG No", "BTTSNo", "GGNG",
                     "BothTeamsToScore No", "WinEitherHalf No",
                     "EitherHalf No", "Correct Score 0 to 0",
                     "Correct Score 000-000", "CorrectScore0-0",
                     "Under25", "BothHalvesUnder15Yes"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_joined_neighbours_ship(self):
        for text in ("BTTS Yes", "GG Yes", "Correct Score 00-10",
                     "Correct Score 10-00", "Sunderland",
                     "BothHalvesUnder15No"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairTenTest(unittest.TestCase):
    def test_joined_under_variants_refused(self):
        for text in ("Under25Yes", "Under25No", "TotalUnder25",
                     "GoalsUnder3Yes", "UnderTwoFiveYes",
                     "BothHalvesUnder15YesNo",
                     "BothHalvesUnder15No Under25",
                     "BothHalvesUnder15No GG No"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_under_neighbours_ship(self):
        for text in ("Sunderland", "Sunderland No",
                     "BothHalvesUnder15No",
                     "BothHalvesUnder25No", "Over25"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairElevenTest(unittest.TestCase):
    def test_joined_under_word_numbers_and_suffixes_refused(self):
        for text in ("UnderSixYes", "UnderSeven", "UnderEightNo",
                     "UnderNine", "UnderTenYes", "UnderEleven",
                     "UnderTwelveYes", "UnderTwentyFive",
                     "UnderPointFiveYes", "UnderHalfYes",
                     "UnderGoalsYes", "UnderTotal", "UnderWin",
                     "UnderYes", "UnderNo",
                     "BothHalvesUnder15NoNo",
                     "BothHalvesUnder15NoYes",
                     "BothHalvesUnder15NoUnderSix",
                     "SunderlandUnderSixYes", "OverUnder25Yes"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_complements_and_sunderland_ship(self):
        for text in ("Sunderland", "SunderlandNo", "SunderlandYes",
                     "SunderlandOver25", "BothHalvesUnder15No",
                     "BothHalvesUnderOneFiveNo",
                     "BothHalvesUnder1Point5No",
                     "SunderlandBothHalvesUnder15No",
                     "OverUnder25No", "Over25Yes"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairTwelveTest(unittest.TestCase):
    def test_lawful_word_number_complements_ship(self):
        for text in ("BothHalvesUnderThirteenNo",
                     "BothHalvesUnderFourteenNo",
                     "BothHalvesUnderFifteenNo",
                     "BothHalvesUnderSixteenNo",
                     "BothHalvesUnderSeventeenNo",
                     "BothHalvesUnderEighteenNo",
                     "BothHalvesUnderNineteenNo",
                     "OverUnderFifteenNo",
                     "BothHalvesUnderOneAndHalfNo",
                     "BothHalvesUnder15NoOver25",
                     "SunderlandUnderdogYes"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)

    def test_trailing_directions_after_complement_refused(self):
        for text in ("BothHalvesUnderFifteenYes",
                     "BothHalvesUnder15NoUnderFifteen",
                     "BothHalvesUnder15NoYesGoals",
                     "OverUnderFifteenNoUnder25Yes",
                     "SunderlandUnderFifteenYes"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)


class ReviewRepairThirteenTest(unittest.TestCase):
    def test_removal_cannot_join_banned_spelling(self):
        for text in ("GGSunderlandNo", "BTTSUnderdogNo",
                     "EitherHalfSunderlandNo",
                     "WinEitherHalfUnderdogNo",
                     "BothTeamsToScoreSunderlandNo",
                     "CorrectScoreUnderdog00",
                     "CorrectScoreSunderland0Underdog0",
                     "BothHalvesUnder15NoGGSunderlandNo"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_word_number_lines_ship(self):
        for text in ("Sunderland", "Underdog",
                     "SunderlandUnderdogYes",
                     "BothHalvesUnderThousandNo",
                     "BothHalvesUnderOneThousandNo",
                     "OverUnderDozenNo",
                     "BothHalvesUnderQuarterNo",
                     "BothHalvesUnderThreeQuartersNo",
                     "BothHalvesUnder15NoSunderland",
                     "BothHalvesUnder15NoUnderdog"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairFourteenTest(unittest.TestCase):
    def test_joined_ng_and_zero_spellings_refused(self):
        for text in ("BTTSNG", "BothTeamsToScoreNG",
                     "BTTSSunderlandNG",
                     "BothTeamsToScoreUnderdogNG",
                     "CorrectScore0to0", "CorrectScore0vs0",
                     "CorrectScoreNilToNil",
                     "CorrectScoreZeroToZero",
                     "CorrectScoreSunderland0to0",
                     "NoGoal", "NoGoals", "ZeroGoals",
                     "NoSunderlandGoal"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_word_lines_with_a_ship(self):
        for text in ("BothHalvesUnderOneAndAHalfNo",
                     "OverUnderHalfADozenNo",
                     "BothHalvesUnderAHalfNo",
                     "SunderlandBothHalvesUnderOneAndAHalfNo",
                     "UnderdogOverUnderTwoAndAQuarterNo",
                     "CorrectScore10to0", "CorrectScore0to10",
                     "BTTSYes", "GGYes"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairFifteenTest(unittest.TestCase):
    def test_zero_synonyms_and_a_an_splits_refused(self):
        for text in ("ZeroGoal", "NilGoal", "NilGoals",
                     "Goalless", "NoScore", "ZeroScore",
                     "ZeroSunderlandGoal", "NilUnderdogGoals",
                     "BTTSANG", "BTTSANNG", "GGANG", "GGANNG",
                     "BothTeamsToScoreANG",
                     "BothTeamsToScoreANNG",
                     "NoAGoal", "ZeroAGoals",
                     "CorrectScore0A0", "CorrectScoreZeroANil",
                     "CorrectScoreNilAnZero"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_a_an_neighbours_ship(self):
        for text in ("BothHalvesUnderAQuarterNo",
                     "OverUnderOneAndAQuarterNo",
                     "SunderlandOverUnderAQuarterNo",
                     "UnderdogBothHalvesUnderOneAndAHalfNo",
                     "Sunderland", "Underdog",
                     "CorrectScore1A0", "CorrectScore0A1",
                     "BTTSYes", "GGYes"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairSixteenTest(unittest.TestCase):
    def test_zero_synonym_neighbours_refused(self):
        for text in ("Scoreless", "ScorelessDraw", "NilNil",
                     "ZeroZero", "BlankScore", "NilAnGoal",
                     "ZeroAnGoal", "NoAnGoal",
                     "CorrectScoreBlank", "CorrectScoreScoreless",
                     "WinEitherHalfANo", "EitherHalfANo",
                     "ScorelessUnderdog", "NilSunderlandNil"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_neighbours_ship(self):
        for text in ("ScoreDraw", "GoalDraw", "CleanSheetYes",
                     "CorrectScoreNilAOne", "CorrectScoreOneANil",
                     "BothHalvesUnderAQuarterNo", "BTTSYes"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairSeventeenTest(unittest.TestCase):
    def test_scoreless_synonym_neighbours_refused(self):
        for text in ("NilAll", "ZeroAll", "BlankDraw",
                     "NeitherTeamScores", "NeitherScores",
                     "BothFailToScore", "NoOneScored",
                     "NoneScored", "NoughtNought",
                     "CorrectScoreNilAll",
                     "CorrectScoreZeroAll",
                     "NilSunderlandAll", "ZeroUnderdogAll"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_neighbours_ship(self):
        for text in ("ScoreDraw", "GoalDraw", "CleanSheetYes",
                     "CorrectScoreNilAOne", "CorrectScoreOneANil",
                     "BothHalvesUnderAQuarterNo", "BTTSYes",
                     "BothScore", "EachTeamScores"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairEighteenTest(unittest.TestCase):
    def test_scoreless_concept_neighbours_refused(self):
        for text in ("NoTeamScores", "NeitherSideScores",
                     "BothTeamsFailToScore", "NobodyScored",
                     "EmptyScore", "VoidScore", "ScoreBlank",
                     "DrawBlank", "NilDraw", "ZeroDraw",
                     "NoughtAll", "AllNil", "AllZero",
                     "CorrectScoreAllNil"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_neighbours_ship(self):
        for text in ("ScoreDraw", "GoalDraw", "CleanSheetYes",
                     "BothScore", "EachTeamScores", "NoDraw",
                     "DrawNoBet"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairNineteenTest(unittest.TestCase):
    """Concept neighbours: inability, without, free, zero pairs."""

    def test_scoreless_concept_neighbours_refused(self):
        for text in ("FailingToScore", "UnableToScore",
                     "CannotScore", "CantScore", "GoalsBlank",
                     "ZeroNil", "NilZero", "NoughtNil",
                     "ScoreNil", "GoalNil", "DrawNil",
                     "DrawZero", "WithoutGoal", "WithoutGoals",
                     "WithoutScore", "GoalFree", "ScoreFree",
                     "BlankNil", "EmptyNil", "VoidNil",
                     "BTTSBlank", "GGBlank", "BothTeamsBlank",
                     "BothUnableToScore"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_neighbours_ship(self):
        for text in ("ScoreDraw", "GoalDraw", "CleanSheetYes",
                     "BothScore", "EachTeamScores", "NoDraw",
                     "DrawNoBet", "BlanketScore", "VoidBet",
                     "EmptyNetGoal", "BTTSYes", "GGYes"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairTwentyTest(unittest.TestCase):
    """Concept neighbours: negated scorer, absence, under words."""

    def test_banned_concept_neighbours_refused(self):
        for text in ("NotScoring", "WontScore", "WillNotScore",
                     "DoesNotScore", "NeverScores", "NoScoring",
                     "IncapableOfScoring", "PowerlessToScore",
                     "UnableToFindGoal", "FailsToFindGoal",
                     "WithoutAGoal", "WithoutAnyGoals",
                     "WithoutAScore", "FreeOfGoals",
                     "DevoidOfGoals", "GoalsAbsent",
                     "AbsentGoals", "LackingGoals",
                     "GoalDrought", "WithoutScoring",
                     "BTTSZero", "GGZero", "BothTeamsZero",
                     "BothTeamsNil", "BothTeamsNone",
                     "BTTSNil", "GGNil", "BarrenGoals",
                     "BarrenDraw", "ZilchGoals", "NadaGoals",
                     "LoveAll", "LoveDraw",
                     "CorrectScoreLoveLove",
                     "CorrectScoreNothingNothing",
                     "EmptyEmpty", "VoidVoid",
                     "BelowTwoGoals", "FewerThanTwoGoals",
                     "AtMostOneGoal", "MaxOneGoal",
                     "OneGoalMaximum", "LowScoring",
                     "FewGoals", "LessThanTwoGoals",
                     "MaximumOneGoal", "OneOrFewerGoals",
                     "0-0", "0:0", "00-00",
                     "WithoutSunderlandAGoal",
                     "NotUnderdogScoring",
                     "BTTSSunderlandZero"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_neighbours_ship(self):
        for text in ("ScoreDraw", "GoalDraw", "CleanSheetYes",
                     "ShutoutYes", "BothScore",
                     "EachTeamScores", "NoDraw", "DrawNoBet",
                     "Sunderland", "Underdog", "BTTSYes",
                     "GGYes", "CorrectScoreNilAOne",
                     "CorrectScoreOneANil",
                     "CorrectScore10to0", "CorrectScore0to10",
                     "BlanketScore", "VoidBet",
                     "EmptyNetGoal", "FreeKickGoal",
                     "AtLeastTwoGoals", "MinimumTwoGoals",
                     "HighScoring", "ManyGoals",
                     "MoreThanTwoGoals", "AboveTwoGoals",
                     "CorrectScore1-0", "CorrectScore0-1",
                     "HomeScores", "TeamToScoreYes"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairTwentyOneTest(unittest.TestCase):
    """Concept neighbours: mutual blank, caps, negated netting."""

    def test_banned_concept_neighbours_refused(self):
        for text in ("BothSidesBlank", "EachSideBlank",
                     "TeamsBlank", "MutualCleanSheet",
                     "BothCleanSheets", "DoubleCleanSheet",
                     "DoubleShutout", "ShutoutDraw",
                     "GoalsNone", "ScoreNone", "DrawNone",
                     "NilEach", "ZeroEach", "NothingEach",
                     "BlankEach", "EachTeamNil",
                     "HomeNilAwayNil", "NilApiece",
                     "ZeroApiece", "BlankApiece",
                     "TwoOrLessGoals", "OneOrLessGoal",
                     "2OrLessGoals", "CappedAtOneGoal",
                     "GoalCapOne", "GoalsCappedAtTwo",
                     "UpToOneGoal", "UpToTwoGoals",
                     "AintScoring", "IsntScoring",
                     "ArentScoring", "UnableToNet",
                     "FailToNet", "ScoresheetBlank",
                     "StalemateNil", "DeadlockNil",
                     "NilDeadlock"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_neighbours_ship(self):
        for text in ("ScoreDraw", "GoalDraw", "CleanSheetYes",
                     "ShutoutYes", "HomeCleanSheet",
                     "OneCleanSheet", "AtLeastOneGoal",
                     "AtLeastTwoGoals", "TwoOrMoreGoals",
                     "OverTwoGoals", "BothScore",
                     "EachTeamScores", "NoDraw", "DrawNoBet",
                     "Sunderland", "Underdog", "BTTSYes",
                     "GGYes", "CorrectScoreNilAOne",
                     "CorrectScore10to0", "BlanketScore",
                     "VoidBet", "EmptyNetGoal", "HighScoring",
                     "ManyGoals", "HomeScores",
                     "TeamToScoreYes", "DoubleChance",
                     "OneNilWin"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


class ReviewRepairTwentyTwoTest(unittest.TestCase):
    """Concept neighbours: low totals, twin sheets, negated net."""

    def test_banned_concept_neighbours_refused(self):
        for text in ("LowTotalGoals", "SmallTotalGoals",
                     "TinyTotalGoals", "MinimalGoals",
                     "ScarceGoals", "SparseGoals",
                     "GoalScarce", "GoalShy", "NetShy",
                     "BothKeepCleanSheet",
                     "EachKeepsCleanSheet",
                     "BothSidesKeepCleanSheets",
                     "TwinCleanSheets", "TwinShutouts",
                     "PairOfCleanSheets", "BlankStalemate",
                     "EmptyStalemate", "VoidStalemate",
                     "NoPlayerScores", "WontBeScoring",
                     "NotGoingToScore", "NeverGoingToScore",
                     "NoChanceOfScoring", "ZeroChanceScoring",
                     "BTTSNegative", "GGNegative",
                     "BothTeamsNegative", "BTTSFalse",
                     "GGFalse", "HomeBlankAwayBlank",
                     "BlankHomeBlankAway", "NoneNone",
                     "NoneEach", "NoneApiece", "FewestGoals",
                     "LeastGoals", "LowestScoring",
                     "MaximumOfTwoGoals", "GoalLimitTwo",
                     "LimitOfTwoGoals", "CeilingTwoGoals",
                     "TwoGoalCeiling", "CappedGoalsTwo",
                     "UnableToHitNet", "FailsToHitNet",
                     "NeverNets", "WontNet", "NoNetting"):
            bad = leg("e1", "GOALS", 1.80)
            bad["selection"] = text
            entries = by_kind(build([bad]))
            self.assertNotEqual(entries["STATS_BEST"]["state"],
                                "bookable", text)

    def test_lawful_neighbours_ship(self):
        for text in ("ScoreDraw", "CleanSheetYes",
                     "HomeCleanSheet", "OneCleanSheet",
                     "OneSideBlank", "OneTeamBlank",
                     "SingleSideBlank", "SingleTeamBlank",
                     "HomeSideBlank", "AwayTeamBlank",
                     "BothScore", "Sunderland", "Underdog",
                     "BTTSYes", "GGYes",
                     "CorrectScoreNilAOne", "BlanketScore",
                     "EmptyNetGoal", "HighScoring",
                     "ManyGoals", "DoubleChance",
                     "OneNilWin", "LowTotalFouls",
                     "MinimalCards", "TwinWins",
                     "PairOfWins", "NoPlayerBooked",
                     "ShallScore", "WontConcede",
                     "BTTSPositive", "GGTrue"):
            good = leg("e1", "GOALS", 1.80)
            good["selection"] = text
            entries = by_kind(build([good]))
            self.assertEqual(entries["STATS_BEST"]["state"],
                             "bookable", text)


if __name__ == "__main__":
    unittest.main()
