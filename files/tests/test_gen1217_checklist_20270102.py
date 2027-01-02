"""PR1341 replay2 checklist faults, 2 Jan 2027.

Replay2 evidence: checklist an-rule21 failed the eight lawful
phantom named no-bets, and slip-build failed lottery_ticket plus
the four Best 40 rows that carried legs. The phantom exclusion is
lawful only in its exact named shape on a placeholder id. A real
fixture may never borrow that reason. Best 40 rows must keep the
ranking their category names, and the checklist must judge a Best
40 leg on its own fields, never on the final selection verdict
for the same fixture.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import best40_builder  # noqa: E402
import build_report  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402


def phantom(eid="sr:match:111111114210410", **kw):
    row = {
        "eventId": eid,
        "verdict": "NO_BET",
        "no_bet_reason_code": "phantom_11111111",
        "no_bet_reason": (
            "No bet (phantom_11111111): placeholder 11111111 "
            "eventId with no Sportradar record; excluded from "
            "analysis, never booked."),
        "market": None,
        "confidence": None,
        "slip_eligible": False,
    }
    row.update(kw)
    return row


def best40_leg(eid, engine="goat", probability=0.8, **kw):
    leg = {
        "eventId": eid,
        "event_id": eid,
        "engine": engine,
        "engine_origin": engine,
        "sourced_from": "best40:%s" % engine,
        "market": "Over/Under",
        "specifier": "total=1.5",
        "outcome": "Over 1.5",
        "odds": 1.5,
        "probability": probability,
        "confidence": probability * 100.0,
        "raw_prob": probability * 100.0,
        "edge": probability * 1.5 - 1.0,
        "value_edge": 5.0,
        "kickoff_wat": "2027-01-02T18:00:00+01:00",
        "combined_score": None,
        "combined_score_labelled": None,
        "ranking_penalty_pts": 0.0,
        "gate_labels": None,
        "lb_ev": -0.1,
    }
    leg.update(kw)
    return leg


def oracle_best40_leg(eid, tier=0, percentile=0.9, p_stats=0.8,
                      delta=0.1, probability=0.8, **kw):
    return best40_leg(
        eid, engine="oracle", probability=probability,
        data_tier=tier, story_family="goals",
        story_strength=percentile,
        story_strength_percentile=percentile,
        p_stats=p_stats, delta_p=delta, **kw)


def cat(name):
    cfg = slip_builder.load_config()
    return next(c for c in cfg["categories"] if c["name"] == name)


class PhantomRule21Test(unittest.TestCase):
    def test_lawful_phantom_named_no_bet_is_allowed(self):
        rows = [phantom("sr:match:1111111142104%02d" % i)
                for i in range(8)]
        self.assertEqual(run_checklist.bad_no_bet_ids(rows), [])

    def test_hostile_real_id_cannot_use_phantom_reason(self):
        row = phantom("sr:match:73025312")
        self.assertEqual(run_checklist.bad_no_bet_ids([row]),
                         ["sr:match:73025312"])

    def test_placeholder_in_wrong_shape_still_fails(self):
        for kw in ({"market": "Over/Under"},
                   {"confidence": 80.0},
                   {"slip_eligible": True},
                   {"no_bet_reason": "No bet: no data"}):
            with self.subTest(kw=kw):
                row = phantom(**kw)
                self.assertEqual(
                    run_checklist.bad_no_bet_ids([row]),
                    [row["eventId"]])

    def test_other_allowed_and_bad_codes_unchanged(self):
        ok = {"eventId": "sr:match:1", "verdict": "NO_BET",
              "no_bet_reason_code": "kicked_off"}
        bad = {"eventId": "sr:match:2", "verdict": "NO_BET",
               "no_bet_reason_code": "no_positive_edge"}
        self.assertEqual(run_checklist.bad_no_bet_ids([ok, bad]),
                         ["sr:match:2"])


class Best40RankingTest(unittest.TestCase):
    def test_oracle_best40_sorts_by_oracle_rank_not_score(self):
        weak_story = oracle_best40_leg(
            "e1", percentile=0.1, p_stats=0.99, probability=0.99,
            combined_score_labelled=99.0)
        strong_story = oracle_best40_leg(
            "e2", percentile=0.95, p_stats=0.61, probability=0.61,
            combined_score_labelled=-99.0)
        ordered = slip_builder.sort_slip_legs(
            "oracle_best_40", [weak_story, strong_story])
        self.assertEqual([leg["eventId"] for leg in ordered],
                         ["e2", "e1"])

    def test_goat_and_arbiter_best40_sort_by_probability(self):
        low = best40_leg("e1", probability=0.7,
                         combined_score_labelled=99.0)
        high = best40_leg("e2", probability=0.9,
                          combined_score_labelled=-99.0)
        for name in ("goat_best_40", "arbiter_best_40"):
            with self.subTest(name=name):
                ordered = slip_builder.sort_slip_legs(
                    name, [low, high])
                self.assertEqual(
                    [leg["eventId"] for leg in ordered],
                    ["e2", "e1"])

    def test_hybrid_keeps_oracle_half_then_goat_half(self):
        goat = best40_leg("e1", engine="goat", probability=0.99)
        oracle = oracle_best40_leg("e2", percentile=0.1,
                                   probability=0.55)
        ordered = slip_builder.sort_slip_legs(
            "oracle_goat_best_40", [goat, oracle])
        self.assertEqual([leg["eventId"] for leg in ordered],
                         ["e2", "e1"])

    def test_agreement_sorts_by_weaker_probability(self):
        weak = best40_leg(
            "e1", engine="agreement", probability=0.99,
            goat_probability=0.99, oracle_probability=0.60,
            weaker_probability=0.60, mean_probability=0.795)
        strong = best40_leg(
            "e2", engine="agreement", probability=0.80,
            goat_probability=0.80, oracle_probability=0.82,
            weaker_probability=0.80, mean_probability=0.81)
        ordered = slip_builder.sort_slip_legs(
            "agreement_best_40", [weak, strong])
        self.assertEqual([leg["eventId"] for leg in ordered],
                         ["e2", "e1"])

    def test_checklist_never_borrows_final_verdict_for_best40(self):
        leg = oracle_best40_leg("e1")
        verdict = {
            "eventId": "e1", "verdict": "SELECTION",
            "combined_score": 39.89,
            "combined_score_labelled": -60.11,
            "ranking_penalty_pts": 100.0,
            "gate_labels": ["negative_ev", "story_unaligned"],
            "goal_verifier": {"evidence_audit": {
                "verdict": "NOT_SUPPORTED"}},
            "story_disagrees": True,
        }
        with_verdict = run_checklist.category_rank_key(
            cat("oracle_best_40"), leg, verdict)
        leg_only = run_checklist.category_rank_key(
            cat("oracle_best_40"), leg, None)
        self.assertEqual(with_verdict, leg_only)

    def test_rank_fields_survive_generic_leg_and_projection(self):
        engine_leg = {
            "engine": "oracle", "event_id": "e1",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "market_id": "m1",
            "odds": 1.5, "probability": 0.8,
            "implied_prob": 0.75, "lower_bound_ev": -0.05,
            "kickoff": "2027-01-02T18:00:00+01:00",
            "data_tier": 0, "story_family": "goals",
            "story_strength": 0.9,
            "story_strength_percentile": 0.95,
            "p_stats": 0.8, "delta_p": 0.1, "edge": 0.2,
            "weaker_probability": 0.7, "mean_probability": 0.75,
        }
        generic = slip_builder._best40_generic_leg(engine_leg, {})
        for field in ("probability", "data_tier", "story_family",
                      "story_strength",
                      "story_strength_percentile", "p_stats",
                      "delta_p", "edge", "weaker_probability",
                      "mean_probability"):
            self.assertEqual(generic.get(field),
                             engine_leg[field], field)
        for projected in (slip_builder.leg_object(generic),
                          build_report._leg_object(generic)):
            for field in ("probability", "data_tier",
                          "story_family", "story_strength",
                          "story_strength_percentile", "p_stats",
                          "delta_p", "edge",
                          "weaker_probability",
                          "mean_probability"):
                self.assertEqual(projected.get(field),
                                 engine_leg[field], field)

    def test_oracle_builder_stamps_story_percentile(self):
        def oracle(i, strength):
            return {"engine": "oracle", "event_id": "e%d" % i,
                    "market": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5", "market_id": "m1",
                    "booking_identity_fault": None,
                    "odds": 1.5, "probability": 0.8,
                    "implied_prob": 0.75,
                    "lower_bound_ev": -0.05,
                    "kickoff": "2027-01-02T18:00:00",
                    "data_tier": 0, "story_family": "goals",
                    "story_strength": strength, "p_stats": 0.8,
                    "delta_p": 0.1, "rankable": True,
                    "unrankable_reason": None}

        rows = [{"goat": None, "oracle": oracle(1, 0.1),
                 "agreement": {}},
                {"goat": None, "oracle": oracle(2, 0.9),
                 "agreement": {}}]
        out = best40_builder.build_best40(rows, [])
        legs = out["oracle_best_40"]["legs"]
        self.assertEqual([leg["event_id"] for leg in legs],
                         ["e2", "e1"])
        self.assertEqual(
            [leg.get("story_strength_percentile") for leg in legs],
            [0.75, 0.25])


if __name__ == "__main__":
    unittest.main()
