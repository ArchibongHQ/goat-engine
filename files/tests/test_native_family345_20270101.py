"""Native families 3 to 5 plumbing proof, 1 Jan 2027.

Peter: all slips emit today as built in the 63, bookable, alias,
lawful empty or named exception, player shots census-only named
exception printed, no missing and no padding. Oracle builders stay
verbatim; these tests judge plumbing in oracle_native_slips and
the booking eligibility table only.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import oracle_native_booking as booking  # noqa: E402
import oracle_native_slips as native  # noqa: E402


def leg(event, story="GOALS", ko="2027-01-01T16:00:00", odds=1.8,
        senior=True, thin=False, market="Over/Under", outcome="Over 2.5",
        specifier="total=2.5", mid="18", **extra):
    row = {
        "eventId": event, "fixture": "%s v Away" % event,
        "home": event, "away": "Away", "league": "League",
        "ko": ko, "odds": odds, "mid": mid, "story": story,
        "p_stats": 0.7, "p_stats_win": 0.7, "p_stats_push": 0.0,
        "data_tier": 0, "played_min": 10, "senior": senior,
        "thin": thin,
        "key": "%s|%s|%s" % (market, specifier, outcome),
        "book_as": {"market_name": market, "specifier": specifier,
                    "selection_desc": outcome},
        "chance_provenance": native.NATIVE_CHANCE_PROVENANCE,
    }
    row.update(extra)
    return row


def entries(chosen, legs_all=None, nonsenior=None):
    rows = native.build_native_categories(
        chosen, legs_all=legs_all if legs_all is not None else [],
        nonsenior_chosen=nonsenior or [],
        population_provenance=native.NATIVE_CHANCE_PROVENANCE)
    return {row["category"]: row for row in rows}


FAMILY345 = (
    "STATS_CORNERS", "STATS_CARDS", "STATS_SHOTS", "STATS_FOULS",
    "STATS_OFFSIDES", "STATS_PLAYER_SHOTS", "LADDER_OVER15",
    "LADDER_OVER25", "LADDER_WEH", "STATS_ODDS100",
    "STATS_ODDS1000", "MORNING_KO", "EVENING_KO", "NONSENIOR")


class EmitStates(unittest.TestCase):
    def test_every_family345_row_emits_one_primary_state(self):
        rows = entries([leg("e1")])
        for kind in FAMILY345:
            self.assertIn(kind, rows)
            self.assertIn(rows[kind]["primary_state"],
                          ("bookable", "alias", "lawful_empty",
                           "named_exception"), kind)
            self.assertIn("board_position", rows[kind], kind)
            self.assertLessEqual(len(rows[kind]["legs"]), 50, kind)

    def test_player_shots_census_only_named_exception(self):
        player = leg("p1", story="PLAYER_SHOTS", market="Player Shots",
                     outcome="Over 0.5", specifier="total=0.5")
        rows = entries([player, leg("e1")])
        row = rows["STATS_PLAYER_SHOTS"]
        self.assertEqual(row["primary_state"], "named_exception")
        self.assertEqual(row["legs"], [])
        self.assertIn("census-only", row["empty_reason"])
        self.assertIn("no player model", row["empty_reason"])
        self.assertGreaterEqual(row["census"]["selected"], 1)
        self.assertNotIn("STATS_PLAYER_SHOTS",
                         booking.BOOKING_ELIGIBLE)


class KickoffPopulation(unittest.TestCase):
    def test_even_count_midpoint_split_row_eligible_only(self):
        chosen = [
            leg("a", ko="2027-01-01T13:00:00"),
            leg("b", ko="2027-01-01T15:00:00"),
            leg("c", ko="2027-01-01T17:00:00"),
            leg("d", ko="2027-01-01T19:00:00"),
            # Thin and out-of-band legs must not move the split.
            leg("thin", ko="2027-01-01T23:00:00", thin=True),
            leg("wide", ko="2027-01-01T23:30:00", odds=9.0),
        ]
        rows = entries(chosen)
        morning, evening = rows["MORNING_KO"], rows["EVENING_KO"]
        self.assertEqual(
            [x["eventId"] for x in morning["legs"]], ["a", "b"])
        self.assertEqual(
            [x["eventId"] for x in evening["legs"]], ["c", "d"])
        for row in (morning, evening):
            self.assertEqual(row["median_population"], 4)
            self.assertEqual(row["row_eligible_count"], 4)
            self.assertEqual(row["tie_count"], 0)
            self.assertIn("16:00", row["split_point_wat"])
            self.assertIn("Nigerian time", row["split_point_wat"])

    def test_ties_at_split_all_morning_and_counted(self):
        chosen = [leg("a", ko="2027-01-01T16:00:00"),
                  leg("b", ko="2027-01-01T16:00:00"),
                  leg("c", ko="2027-01-01T16:00:00")]
        rows = entries(chosen)
        self.assertEqual(len(rows["MORNING_KO"]["legs"]), 3)
        self.assertEqual(rows["EVENING_KO"]["legs"], [])
        self.assertEqual(rows["MORNING_KO"]["tie_count"], 3)
        self.assertEqual(rows["EVENING_KO"]["primary_state"],
                         "lawful_empty")

    def test_unparseable_kickoff_refused_by_name(self):
        rows = entries([leg("bad", ko="not-a-time"),
                        leg("good", ko="2027-01-01T16:00:00")])
        refused = rows["MORNING_KO"]["kickoff_refused"]
        self.assertEqual([r["eventId"] for r in refused], ["bad"])


class LaddersAndTargets(unittest.TestCase):
    def test_target_shortfall_named_by_achieved_odds(self):
        rows = entries([leg("a", odds=2.0), leg("b", odds=2.0)])
        row = rows["STATS_ODDS100"]
        self.assertEqual(row["target_odds"], 100)
        self.assertLess(row["achieved_odds"], 100)
        self.assertIn("4.00", row["name"])
        self.assertIn("shortfall", row["name"].lower())
        self.assertIn("joint_probability", row)
        self.assertIn("qualified_pool", row)

    def test_below_floor_leg_never_enters_clean_target(self):
        bad = leg("bad", odds=3.0, p_stats=0.1, p_stats_win=0.1)
        rows = entries([leg("a", odds=2.0), bad])
        ids = [x["eventId"] for x in rows["STATS_ODDS100"]["legs"]]
        self.assertNotIn("bad", ids)

    def test_ladder_banned_direction_never_taken(self):
        under = leg("u", market="Over/Under", outcome="Under 1.5",
                    specifier="total=1.5")
        over = leg("o", outcome="Over 1.5", specifier="total=1.5",
                   p_stats=0.65, p_stats_win=0.65, p_fair=0.60)
        rows = entries([leg("e1")], legs_all=[under, over])
        ids = [x["eventId"] for x in rows["LADDER_OVER15"]["legs"]]
        self.assertEqual(ids, ["o"])


class Specials(unittest.TestCase):
    def test_cards_basis_must_be_proven_first(self):
        unproven = leg("c1", story="CARDS", market="Cards",
                       outcome="Over 3.5", specifier="total=3.5")
        rows = entries([unproven])
        self.assertEqual(rows["STATS_CARDS"]["legs"], [])
        self.assertIn("basis", rows["STATS_CARDS"]["empty_reason"])
        proven = leg(
            "c2", story="CARDS", market="Cards", outcome="Over 3.5",
            specifier="total=3.5",
            pricing_basis={"proven": True, "sample_home": 12,
                           "sample_away": 11,
                           "opponent_adjusted": True,
                           "referee_basis": "referee sample 20",
                           "provenance": "per-side counts"})
        rows = entries([proven])
        self.assertEqual(
            [x["eventId"] for x in rows["STATS_CARDS"]["legs"]],
            ["c2"])

    def test_shots_bookable_and_sot_not_misfiled(self):
        shot = leg("s1", story="SHOTS", market="Shots",
                   outcome="Over 20.5", specifier="total=20.5")
        rows = entries([shot])
        self.assertEqual(
            [x["eventId"] for x in rows["STATS_SHOTS"]["legs"]],
            ["s1"])
        verdict = {
            "verdict": "SELECTION", "arbiter_final": True,
            "home": "H", "away": "A", "eventId": "v1",
            "market": "Shots on Target", "outcome": "Over 4.5",
            "specifier": "total=4.5", "odds": 1.9,
            "confidence": 70, "level": "senior",
            "family": "shots_on_target", "kickoff_wat": "2027-01-01",
        }
        chosen, excluded = native.chosen_from_arbiter_finals([verdict])
        self.assertEqual(chosen, [])
        self.assertTrue(excluded)

    def test_corners_not_promoted_label_never_blocks(self):
        corner = leg("k1", story="CORNERS", market="Corners",
                     outcome="Over 8.5", specifier="total=8.5")
        rows = entries([corner])
        self.assertEqual(
            [x["eventId"] for x in rows["STATS_CORNERS"]["legs"]],
            ["k1"])
        self.assertEqual(rows["STATS_CORNERS"]["proof_label"],
                         "not_promoted")


if __name__ == "__main__":
    unittest.main()
