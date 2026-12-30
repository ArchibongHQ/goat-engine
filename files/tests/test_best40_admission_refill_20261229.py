"""Best 40 admission refill, lane 5996 child B, 29 Dec 2026.

29 Dec 2026 board: GOAT Best 40, Oracle and GOAT Best 40 and
Arbiter Best 40 shipped empty. The builder sliced the first 40
ranked legs, the slip admission gate then removed all 40 for
coherence quarantine, and nothing refilled from the remaining
qualified pool. Root cause has two halves. First, the persisted
engine leg never carried the de-vigged implied probability, so
coherence read unproven and admission failed closed on every
Best 40 leg, however sound its chance. Second, the take happened
before admission, so lawful removals shipped short or empty with
qualified legs still in the pool.

The fix carries the fair implied probability from the producer
through the builder allowlist into the generic leg, and judges
admission before the take, so refill walks the ranked pool in
order until forty admitted legs or the pool runs out. Forty is
still a cap, never a quota. A truly quarantined leg, chance more
than 25 points from implied, still never ships. Nothing pads.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_live  # noqa: E402
import arbiter_slips  # noqa: E402
import best40_builder  # noqa: E402
import leg_parity  # noqa: E402
import slip_builder  # noqa: E402


def goat_leg(i, p, implied):
    return {"engine": "goat", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "market_id": "m1",
            "booking_identity_fault": None, "odds": 1.5,
            "probability": p, "implied_prob": implied,
            "lower_bound_ev": -0.05,
            "kickoff": "2026-12-29T18:00:00"}


def oracle_leg(i, p, implied, strength=0.9):
    return {"engine": "oracle", "event_id": "e%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "market_id": "m1",
            "booking_identity_fault": None, "odds": 1.5,
            "probability": p, "implied_prob": implied,
            "lower_bound_ev": -0.05,
            "kickoff": "2026-12-29T18:00:00",
            "data_tier": 0, "story_family": "goals",
            "story_strength": strength, "p_stats": p,
            "delta_p": 0.05, "rankable": True,
            "unrankable_reason": None}


def verdict(i, goat=None, oracle=None, chosen="goat"):
    return {"eventId": "e%d" % i, "home": "Home %d" % i,
            "away": "Away %d" % i, "verdict": "SELECTION",
            "kickoff_wat": "2026-12-29 18:00",
            "arbiter": {"chosen_engine": chosen,
                        "engine_legs": {
                            "goat": goat, "oracle": oracle,
                            "agreement": {"exact": False,
                                          "stamped": False,
                                          "strong": False}}}}


def ids(row):
    return [leg["event_id"] for leg in row["legs"]]


class RefillAfterAdmissionTest(unittest.TestCase):
    def test_goat_and_arbiter_refill_past_quarantined_top_40(self):
        # Top 40 by probability are truly quarantined: chance
        # 95 against implied 60 is a 35 point gap. The next
        # five are clean and must refill in rank order.
        verdicts = [verdict(i, goat=goat_leg(i, 0.95, 0.60))
                    for i in range(40)]
        verdicts += [verdict(i, goat=goat_leg(i, 0.80, 0.75))
                     for i in range(40, 45)]
        rows, _by_event = slip_builder._best40_rows_from_verdicts(
            verdicts)
        self.assertEqual(ids(rows["goat_best_40"]),
                         ["e40", "e41", "e42", "e43", "e44"])
        self.assertEqual(
            rows["goat_best_40"]["census"]["admission_removed"], 40)
        self.assertEqual(ids(rows["arbiter_best_40"]),
                         ["e40", "e41", "e42", "e43", "e44"])
        self.assertEqual(
            rows["arbiter_best_40"]["census"]["admission_removed"],
            40)

    def test_missing_implied_still_fails_closed_and_refills(self):
        # A leg with no implied probability recorded is
        # coherence unproven. It never ships, and the clean
        # leg behind it refills its place.
        blocked = goat_leg(0, 0.95, None)
        del blocked["implied_prob"]
        verdicts = [verdict(0, goat=blocked),
                    verdict(1, goat=goat_leg(1, 0.80, 0.75))]
        rows, _by_event = slip_builder._best40_rows_from_verdicts(
            verdicts)
        self.assertEqual(ids(rows["goat_best_40"]), ["e1"])

    def test_pool_exhausted_ships_empty_never_padded(self):
        verdicts = [verdict(i, goat=goat_leg(i, 0.95, 0.60))
                    for i in range(3)]
        rows, _by_event = slip_builder._best40_rows_from_verdicts(
            verdicts)
        self.assertEqual(rows["goat_best_40"]["legs"], [])
        self.assertEqual(
            rows["goat_best_40"]["census"]["admission_removed"], 3)

    def test_combined_refills_each_half_from_its_own_pool(self):
        verdicts = []
        for i in range(25):
            verdicts.append(verdict(
                100 + i,
                oracle=oracle_leg(100 + i, 0.80, 0.75,
                                  strength=0.9 - i * 0.01),
                chosen="oracle"))
        for i in range(20):
            verdicts.append(verdict(i, goat=goat_leg(i, 0.95, 0.60)))
        for i in range(20, 40):
            verdicts.append(verdict(i, goat=goat_leg(i, 0.80, 0.75)))
        rows, _by_event = slip_builder._best40_rows_from_verdicts(
            verdicts)
        combined = rows["oracle_goat_best_40"]
        self.assertEqual(len(combined["legs"]), 40)
        self.assertEqual(
            combined["census"]["admission_removed"],
            {"oracle": 0, "goat": 20})
        events = [leg["event_id"] for leg in combined["legs"]]
        self.assertEqual(len(set(events)), 40)

    def test_agreement_refills_past_quarantined_exact_leg(self):
        verdicts = [
            verdict(0, goat=goat_leg(0, 0.95, 0.60),
                    oracle=oracle_leg(0, 0.95, 0.60)),
            verdict(1, goat=goat_leg(1, 0.80, 0.75),
                    oracle=oracle_leg(1, 0.80, 0.75)),
        ]
        rows, _by_event = slip_builder._best40_rows_from_verdicts(
            verdicts)
        self.assertEqual(ids(rows["agreement_best_40"]), ["e1"])
        self.assertEqual(
            rows["agreement_best_40"]["census"]["admission_removed"],
            1)

    def test_arbiter_slips_path_also_refills(self):
        engine_legs = []
        finals = []
        for i in range(41):
            p, implied = (0.95, 0.60) if i < 40 else (0.80, 0.75)
            leg = goat_leg(i, p, implied)
            engine_legs.append({"goat": leg, "oracle": None,
                                "agreement": {"exact": False}})
            final = dict(leg)
            final.pop("engine")
            final.update({"source": "arbiter_final",
                          "chosen_engine": "goat",
                          "slip_score": 50.0, "tags": []})
            finals.append(final)
        slips = arbiter_slips.build_slips(
            finals, engine_legs=engine_legs)
        goat = [s for s in slips if s["key"] == "goat_best_40"][0]
        self.assertEqual(
            [leg["event_id"] for leg in goat["legs"]], ["e40"])


class ImpliedStampTest(unittest.TestCase):
    def test_producer_persists_fair_implied_probability(self):
        fixture = {
            "event_id": "sr:1", "home": "Home FC",
            "away": "Away FC", "kickoff": "2026-12-29T18:00:00",
            "raw_markets": [{
                "market_name": "Over/Under",
                "specifier": "total=1.5", "id": "mkt-18",
                "outcomes": [{"outcome": "Over 1.5", "odds": 1.5},
                             {"outcome": "Under 1.5",
                              "odds": 2.5}]}]}
        clean = {"engine": "goat", "event_id": "sr:1",
                 "decision": "pick",
                 "leg": {"market_name": "Over/Under",
                         "specifier": "total=1.5",
                         "outcome": "Over 1.5"},
                 "odds": 1.5, "probability": 0.65}
        legs = arbiter_live.engine_legs(clean, {}, None, {},
                                        fixture, {})
        # De-vigged: (1/1.5) / (1/1.5 + 1/2.5) = 0.625.
        self.assertAlmostEqual(legs["goat"]["implied_prob"], 0.625)

    def test_generic_leg_carries_implied_percent_and_admits(self):
        leg = best40_builder._clean_leg(
            goat_leg(0, 0.80, 0.75), "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        self.assertEqual(leg["implied_prob"], 0.75)
        generic = slip_builder._best40_generic_leg(leg, {})
        self.assertEqual(generic["implied_prob"], 75.0)
        self.assertTrue(
            leg_parity.slip_admission_ok("goat_best_40", generic))

    def test_generic_leg_quarantine_still_blocks(self):
        leg = best40_builder._clean_leg(
            goat_leg(0, 0.95, 0.60), "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        generic = slip_builder._best40_generic_leg(leg, {})
        self.assertFalse(
            leg_parity.slip_admission_ok("goat_best_40", generic))


if __name__ == "__main__":
    unittest.main()
