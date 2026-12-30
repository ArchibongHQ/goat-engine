"""Best 40 slice 5: replay proof on a frozen board record.

Lane 4659 bound slice 5. The replay rebuilds the five Best 40
categories from a frozen arbiter record exactly as recorded,
names every pool, agreement identity, shortfall and identical
pair, and books no code. A frozen record that predates slice 1
carries no Oracle rank fields, so its Oracle legs are
unrankable and excluded with the reason named, never ranked on
probability to fill the slip.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import best40_replay


def card(engine, event, market="Over/Under", specifier="total=1.5",
         outcome="Over 1.5", odds=1.40, probability=0.70,
         decision="pick", core=None):
    return {
        "engine": engine, "event_id": event, "decision": decision,
        "leg": ({"market_name": market, "specifier": specifier,
                 "outcome": outcome} if decision == "pick" else None),
        "odds": odds if decision == "pick" else None,
        "probability": probability if decision == "pick" else None,
        "core": core or {},
    }


def frozen_record():
    """80 fixtures shaped like 28 December 2026.

    GOAT picks on all 80, Oracle picks on 42 with 38 No bet,
    exact agreement on 3 of which 2 stamped and the third a
    wide chance gap, Arbiter finals 80. No Oracle rank fields,
    as the real frozen record carries none.
    """
    fixtures = []
    finals = []
    for i in range(80):
        event = "sr:%d" % i
        goat_p = 0.50 + (i % 40) / 100.0
        if i < 3:
            # Exact agreement legs. Third is the wide gap leg.
            goat = card("goat", event, probability=(0.84, 0.80, 0.40)[i])
            oracle = card("oracle", event,
                          probability=(0.83, 0.82, 0.69)[i])
            taxonomy = "agreement" if i < 2 else "same_leg_different_claim"
        elif i < 42:
            goat = card("goat", event, probability=goat_p)
            oracle = card("oracle", event, market="Double Chance",
                          specifier="", outcome="Home or Away",
                          odds=1.25, probability=0.72)
            taxonomy = "different_story"
        else:
            goat = card("goat", event, probability=goat_p)
            oracle = card("oracle", event, decision="no_bet")
            taxonomy = "no_bet_vs_pick"
        fixtures.append({
            "event_id": event, "home": "Home %d" % i,
            "away": "Away %d" % i,
            "kickoff": "2026-12-28 20:00:00+01:00",
            "goat_card": goat, "oracle_card": oracle,
            "record": {"agreement_case": i < 2,
                       "strong_agreement": False,
                       "taxonomy": taxonomy,
                       "chosen_engine": "goat" if i < 54 else "oracle"},
        })
        finals.append({
            "source": "arbiter_final", "event_id": event,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.40,
            "probability": 0.50 + (i % 40) / 100.0,
            "kickoff": "2026-12-28 20:00:00+01:00",
            "chosen_engine": "goat" if i < 54 else "oracle",
            "booking_identity_fault": None,
        })
    return {"fixtures": fixtures, "final_picks": finals, "slips": []}


class Best40Replay(unittest.TestCase):
    def test_frozen_pools_and_category_counts(self):
        replay = best40_replay.replay_best40(frozen_record())
        self.assertEqual(replay["fixtures"], 80)
        self.assertEqual(replay["pools"]["goat"], 80)
        self.assertEqual(replay["pools"]["oracle"], 42)
        self.assertEqual(replay["pools"]["oracle_no_bet"], 38)
        self.assertEqual(replay["pools"]["arbiter_finals"], 80)
        cats = replay["categories"]
        # No rank fields on the frozen record: every Oracle leg
        # is unrankable, named, never ranked on probability.
        self.assertEqual(cats["oracle_best_40"]["legs"], 0)
        self.assertEqual(
            cats["oracle_best_40"]["census"]["unrankable"], 42)
        # Empty wording, fresh review block 2, 30 Dec 2026:
        # missing Oracle rank proof is a defect exclusion, so
        # the empty names the unrankable count as a defect
        # and never borrows the lawful fence wording.
        self.assertIn("empty: defect exclusions",
                      cats["oracle_best_40"]["shortfall"])
        self.assertIn("unrankable=42",
                      cats["oracle_best_40"]["shortfall"])
        self.assertNotIn("no eligible leg after admission fences",
                         cats["oracle_best_40"]["shortfall"])
        self.assertEqual(cats["goat_best_40"]["legs"], 40)
        self.assertIsNone(cats["goat_best_40"]["shortfall"])
        self.assertEqual(cats["oracle_goat_best_40"]["legs"], 20)
        self.assertEqual(
            cats["oracle_goat_best_40"]["census"]["oracle_half"], 0)
        self.assertEqual(
            cats["oracle_goat_best_40"]["census"]["goat_half"], 20)
        self.assertIn("oracle half short",
                      cats["oracle_goat_best_40"]["shortfall"])
        self.assertEqual(cats["agreement_best_40"]["legs"], 3)
        self.assertEqual(cats["arbiter_best_40"]["legs"], 40)

    def test_agreement_identities_reconcile_exact_and_stamped(self):
        replay = best40_replay.replay_best40(frozen_record())
        agreement = replay["agreement"]
        self.assertEqual(agreement["exact"], 3)
        self.assertEqual(agreement["stamped"], 2)
        self.assertEqual(agreement["near_excluded"], 39)
        identities = agreement["identities"]
        self.assertEqual(len(identities), 3)
        wide = [row for row in identities if not row["stamped"]]
        self.assertEqual(len(wide), 1)
        self.assertEqual(wide[0]["event_id"], "sr:2")
        self.assertAlmostEqual(wide[0]["goat_probability"], 0.40)
        self.assertAlmostEqual(wide[0]["oracle_probability"], 0.69)
        self.assertAlmostEqual(wide[0]["gap"], 0.29)

    def test_no_code_booked_and_no_link_anywhere(self):
        replay = best40_replay.replay_best40(frozen_record())
        self.assertEqual(replay["codes_booked"], 0)

        def walk(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    self.assertNotIn(key, ("code", "sportybet_link",
                                           "load_url", "link"))
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(replay)

    def test_identical_pairs_and_absent_comparison_named(self):
        record = frozen_record()
        replay = best40_replay.replay_best40(record)
        # No Lottery or Stats set supplied: both named absent,
        # never claimed identical or different.
        self.assertEqual(
            replay["comparisons"]["lottery_ticket"]["state"], "absent")
        self.assertEqual(
            replay["comparisons"]["stats_best_40"]["state"], "absent")
        self.assertEqual(replay["identical_pairs"], [])
        # Supply a Lottery set identical to Arbiter Best 40.
        arbiter_ids = replay["categories"]["arbiter_best_40"][
            "leg_identities"]
        record["slips"] = [{
            "key": "lottery_ticket",
            "legs": [{"event_id": row[0], "market": row[1],
                      "specifier": row[2], "outcome": row[3]}
                     for row in arbiter_ids],
        }]
        replay = best40_replay.replay_best40(record)
        self.assertEqual(
            replay["comparisons"]["lottery_ticket"]["state"], "compared")
        self.assertIs(
            replay["comparisons"]["lottery_ticket"]["identical"], True)
        self.assertIn(["arbiter_best_40", "lottery_ticket"],
                      replay["identical_pairs"])

    def test_rank_fields_present_rank_oracle(self):
        # A future frozen record carrying slice 1 rank fields
        # replays Oracle legs ranked, proving the unrankable
        # reading above is the frozen record shape, not a
        # builder refusal.
        record = frozen_record()
        for fixture in record["fixtures"][:42]:
            fixture["oracle_card"]["core"] = {
                "oracle_data_tier": 0,
                "oracle_story_family": "GOALS",
                "oracle_story_strength": 0.90,
                "oracle_p_stats": 0.69,
                "oracle_delta_p": 0.05,
            }
        replay = best40_replay.replay_best40(record)
        self.assertEqual(
            replay["categories"]["oracle_best_40"]["legs"], 40)
        self.assertEqual(
            replay["categories"]["oracle_goat_best_40"]["legs"], 40)

    def test_malformed_frozen_rows_invent_nothing(self):
        record = {"fixtures": [None, "junk", {"event_id": "sr:x"},
                               {"goat_card": card("goat", "sr:y"),
                                "oracle_card": card("oracle", "sr:y")},
                               {"event_id": "sr:z",
                                "engine_legs": {"goat": "junk",
                                                "oracle": 7,
                                                "agreement": "junk"}}],
                  "final_picks": [None, {"source": "goat"}],
                  "slips": "junk"}
        replay = best40_replay.replay_best40(record)
        self.assertEqual(replay["codes_booked"], 0)
        for row in replay["categories"].values():
            self.assertEqual(row["legs"], 0)


def persisted_leg(engine, event, probability=0.80):
    return {"engine": engine, "event_id": event, "market": "M",
            "specifier": "", "outcome": "O", "odds": 1.50,
            "probability": probability,
            "kickoff": "2026-12-28T12:00:00"}


class CensusHonestyFixTest(unittest.TestCase):
    """Lane 4779 blockers: duplicates, pool shape, stamped cap."""

    def test_duplicate_fixture_and_final_rows_count_once(self):
        fixture = {"event_id": "e1", "engine_legs": {
            "goat": persisted_leg("goat", "e1"), "oracle": None}}
        final = {"source": "arbiter_final",
                 **persisted_leg("goat", "e1"),
                 "chosen_engine": "goat"}
        replay = best40_replay.replay_best40(
            {"fixtures": [fixture] * 5, "final_picks": [final] * 5})
        self.assertEqual(replay["fixtures"], 1)
        self.assertEqual(replay["pools"]["goat"], 1)
        self.assertEqual(replay["pools"]["arbiter_finals"], 1)
        self.assertEqual(
            replay["categories"]["goat_best_40"]["legs"], 1)
        self.assertEqual(
            replay["categories"]["arbiter_best_40"]["legs"], 1)
        self.assertEqual(replay["duplicates"],
                         {"fixtures": 4, "finals": 4,
                          "leg_events": 0})

    def test_malformed_persisted_legs_count_in_no_pool(self):
        record = {"fixtures": [
            {"event_id": "e1", "engine_legs": {
                "goat": "BAD", "oracle": 123, "agreement": "x"}},
            {"event_id": "e2", "engine_legs": {
                "goat": persisted_leg("goat", "e2"), "oracle": None}},
        ], "final_picks": []}
        replay = best40_replay.replay_best40(record)
        self.assertEqual(replay["pools"]["goat"], 1)
        self.assertEqual(replay["pools"]["oracle"], 0)
        self.assertEqual(replay["pools"]["oracle_no_bet"], 1)
        self.assertEqual(replay["pools"]["goat_malformed"], 1)
        self.assertEqual(replay["pools"]["oracle_malformed"], 1)

    def test_stamped_count_reconciles_above_the_cap(self):
        fixtures = []
        for i in range(50):
            event = "e%d" % i
            fixtures.append({"event_id": event, "engine_legs": {
                "goat": persisted_leg("goat", event),
                "oracle": persisted_leg("oracle", event, 0.79),
                "agreement": {"stamped": True, "strong": False}}})
        replay = best40_replay.replay_best40(
            {"fixtures": fixtures, "final_picks": []})
        self.assertEqual(replay["agreement"]["exact"], 50)
        self.assertEqual(replay["agreement"]["stamped"], 50)
        self.assertEqual(len(replay["agreement"]["identities"]), 40)

class CensusHonestyFix2Test(unittest.TestCase):
    """Lane 4793 gaps: card malformed, finals pool, leg event dup."""

    def test_malformed_pick_card_is_not_no_bet(self):
        bad_oracle = card("oracle", "e5")
        bad_oracle["leg"] = {"outcome": "Over"}
        bad_goat = card("goat", "e6")
        bad_goat["leg"] = {"market_name": "Over 1.5"}
        record = {"fixtures": [
            {"event_id": "e5", "goat_card": card("goat", "e5"),
             "oracle_card": bad_oracle, "record": {}},
            {"event_id": "e6", "goat_card": bad_goat,
             "oracle_card": card("oracle", "e6",
                                 decision="no_bet"),
             "record": {}},
        ], "final_picks": []}
        replay = best40_replay.replay_best40(record)
        self.assertEqual(replay["pools"]["oracle"], 0)
        self.assertEqual(replay["pools"]["oracle_no_bet"], 1)
        self.assertEqual(replay["pools"]["oracle_malformed"], 1)
        self.assertEqual(replay["pools"]["goat"], 1)
        self.assertEqual(replay["pools"]["goat_malformed"], 1)

    def test_malformed_finals_count_in_no_pool(self):
        replay = best40_replay.replay_best40(
            {"fixtures": [], "final_picks": [
                {"event_id": "x1"},
                {"event_id": "x2", "engine": "goat",
                 "source": "arbiter_final"}]})
        self.assertEqual(replay["pools"]["arbiter_finals"], 0)
        self.assertEqual(
            replay["pools"]["arbiter_finals_malformed"], 2)
        self.assertEqual(
            replay["categories"]["arbiter_best_40"]["legs"], 0)

    def test_same_leg_event_under_two_fixtures_counts_once(self):
        def fixture(row_event):
            return {"event_id": row_event, "engine_legs": {
                "goat": persisted_leg("goat", "same"),
                "oracle": None}}
        replay = best40_replay.replay_best40(
            {"fixtures": [fixture("a1"), fixture("a2")],
             "final_picks": []})
        self.assertEqual(replay["pools"]["goat"], 1)
        self.assertEqual(replay["pools"]["goat_malformed"], 1)
        self.assertEqual(replay["duplicates"]["leg_events"], 1)
        self.assertEqual(
            replay["categories"]["goat_best_40"]["legs"], 1)


if __name__ == "__main__":
    unittest.main()
