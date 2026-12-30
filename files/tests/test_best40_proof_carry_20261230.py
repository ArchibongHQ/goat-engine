"""Best 40 proof carry, 30 Dec 2026 board blockers.

The 30 Dec board shipped oracle_best_40, goat_best_40,
oracle_goat_best_40 and agreement_best_40 empty. In slips.json
the pool never arrived (no engine legs supplied) and the funnel
alarmed empty_without_lawful_reason, while arbiter_best_40
escaped only because its note mentions an identical leg set.
In arbiter_record.json the pools existed (oracle 11, goat 42)
but every engine leg lacked lower bound proof, admission
removed all of them, and the shortfall text read as a lawful
short slip. Proof fields must carry through the persisted
engine leg, the Best 40 builder, both admission probes and
the generic slip leg, and an empty row is lawful only when
truly no eligible leg remains after the fences. A missing
proof empty and a pool absent empty are defects, named.
Nothing pads.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_live  # noqa: E402
import arbiter_slips  # noqa: E402
import best40_builder  # noqa: E402
import funnel_census  # noqa: E402
import leg_parity  # noqa: E402
import slip_builder  # noqa: E402

PROOF = {"lower_bound_ev": -0.05, "lb_ev": -0.05,
         "lb_basis": "push_included_v2", "p_push": 0.0,
         "implied_prob": 0.75}


def goat_leg(i=0, **kw):
    leg = {"engine": "goat", "event_id": "e%d" % i,
           "market": "Over/Under", "specifier": "total=1.5",
           "outcome": "Over 1.5", "market_id": "m1",
           "booking_identity_fault": None, "odds": 1.5,
           "probability": 0.80, "kickoff": "2026-12-30T18:00:00"}
    leg.update(PROOF)
    leg.update(kw)
    return leg


def oracle_leg(i=0, **kw):
    leg = goat_leg(i, engine="oracle", data_tier=0,
                   story_family="goals", story_strength=0.9,
                   p_stats=0.80, delta_p=0.05, rankable=True)
    leg.update(kw)
    return leg


def row(goat=None, oracle=None):
    return {"goat": goat, "oracle": oracle,
            "agreement": {"exact": True, "stamped": True,
                          "strong": True}}


def assert_proof(test, leg, source):
    test.assertEqual(leg["lb_ev"], -0.05)
    test.assertEqual(leg["lower_bound_ev"], -0.05)
    test.assertEqual(leg["lb_basis"], "push_included_v2")
    test.assertEqual(leg["p_push"], 0.0)
    test.assertEqual(leg["probability"], 0.80)
    test.assertEqual(leg["odds"], 1.5)
    test.assertEqual(leg["source"], source)
    test.assertEqual(
        (leg["event_id"], leg["market"], leg["specifier"],
         leg["outcome"]),
        (leg["event_id"], "Over/Under", "total=1.5", "Over 1.5"))


class BuilderProofCarryTest(unittest.TestCase):
    def test_all_five_categories_carry_proof(self):
        final = goat_leg(9)
        final.pop("engine")
        final.update(source="arbiter_final", chosen_engine="goat",
                     slip_score=50.0, tags=[])
        out = best40_builder.build_best40(
            [row(goat_leg(), oracle_leg())], [final])
        assert_proof(self, out["goat_best_40"]["legs"][0], "goat")
        assert_proof(self, out["oracle_best_40"]["legs"][0],
                     "oracle")
        combined = out["oracle_goat_best_40"]["legs"]
        self.assertEqual(len(combined), 1)  # one leg per fixture
        assert_proof(self, combined[0], combined[0]["engine"])
        assert_proof(self, out["agreement_best_40"]["legs"][0],
                     "agreement")
        assert_proof(self, out["arbiter_best_40"]["legs"][0],
                     "arbiter_final")

    def test_lb_ev_spelling_alone_carries_both_spellings(self):
        leg = goat_leg()
        del leg["lower_bound_ev"]
        out = best40_builder.build_best40([row(goat=leg)], [])
        assert_proof(self, out["goat_best_40"]["legs"][0], "goat")


class ProbeProofCarryTest(unittest.TestCase):
    def test_arbiter_slips_probe_knows_market_push_basis(self):
        # Draw No Bet: stamped lb -0.30 omits the push, p_draw
        # 0.20 corrects it to -0.10, inside the clean floor.
        # A probe without the market name cannot apply the
        # DNB push rule and refuses a lawful leg.
        leg = goat_leg(market="Draw No Bet", specifier="",
                       outcome="Home", lower_bound_ev=-0.30,
                       lb_ev=-0.30, lb_basis=None, p_push=None,
                       p_draw=0.20)
        slips = arbiter_slips.build_slips(
            [], engine_legs=[row(goat=leg)])
        goat = [s for s in slips if s["key"] == "goat_best_40"][0]
        self.assertEqual(len(goat["legs"]), 1, goat)
        shipped = goat["legs"][0]
        self.assertEqual(shipped["lb_ev"], -0.30)
        self.assertEqual(shipped["lower_bound_ev"], -0.30)
        self.assertEqual(shipped["p_draw"], 0.20)
        self.assertEqual(shipped["source"], "goat")
        self.assertEqual(shipped["market"], "Draw No Bet")

    def test_generic_leg_carries_proof_and_source(self):
        leg = best40_builder._clean_leg(
            goat_leg(), "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        generic = slip_builder._best40_generic_leg(leg, {})
        self.assertEqual(generic["lb_ev"], -0.05)
        self.assertEqual(generic["lower_bound_ev"], -0.05)
        self.assertEqual(generic["lb_basis"], "push_included_v2")
        self.assertEqual(generic["probability"], 0.80)
        self.assertEqual(generic["event_id"], "e0")
        self.assertEqual(generic["odds"], 1.5)
        self.assertEqual(generic["source"], "goat")
        self.assertTrue(leg_parity.slip_admission_ok(
            "goat_best_40", generic))

    def test_persisted_engine_leg_carries_source_and_lb(self):
        fixture = {
            "event_id": "sr:1", "home": "Home FC",
            "away": "Away FC", "kickoff": "2026-12-30T18:00:00",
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
                 "odds": 1.5, "probability": 0.80}
        core = {"fair_probability": 0.75,
                "lower_bound_ev": -0.05,
                "lb_basis": "push_included_v2", "p_push": 0.0}
        legs = arbiter_live.engine_legs(clean, core, None, {},
                                        fixture, {})
        goat = legs["goat"]
        self.assertEqual(goat["source"], "goat")
        self.assertEqual(goat["lb_ev"], -0.05)
        self.assertEqual(goat["lower_bound_ev"], -0.05)
        self.assertEqual(goat["lb_basis"], "push_included_v2")

    def test_ensure_lb_fields_keeps_lower_bound_spelling(self):
        leg = {"lower_bound_ev": -0.05,
               "lb_basis": "push_included_v2", "p_push": 0.10,
               "odds": 1.5, "probability": 0.80}
        leg_parity.ensure_lb_fields(leg)
        self.assertEqual(leg["lb_ev"], -0.05)
        self.assertEqual(leg["lb_basis"], "push_included_v2")
        # Push already in the stamp: never added twice.
        self.assertEqual(leg_parity.push_corrected_lb_ev(leg),
                         -0.05)


class LawfulEmptyTest(unittest.TestCase):
    def _verdicts(self, legs):
        return [{"eventId": leg["event_id"], "home": "H",
                 "away": "A", "verdict": "SELECTION",
                 "arbiter": {"chosen_engine": "goat",
                             "engine_legs": row(goat=leg)}}
                for leg in legs]

    def test_missing_lb_proof_empty_names_defect_not_lawful(self):
        leg = goat_leg()
        for key in ("lower_bound_ev", "lb_ev", "lb_basis",
                    "p_push"):
            del leg[key]
        rows, _ = slip_builder._best40_rows_from_verdicts(
            self._verdicts([leg]))
        goat = rows["goat_best_40"]
        self.assertEqual(goat["legs"], [])
        self.assertIn("lb_proof_missing", goat["shortfall"])
        self.assertEqual(
            goat["census"]["admission_reasons"],
            {"lb_proof_missing": 1})

    def test_below_floor_empty_is_lawful_no_eligible(self):
        leg = goat_leg(lower_bound_ev=-0.30, lb_ev=-0.30)
        rows, _ = slip_builder._best40_rows_from_verdicts(
            self._verdicts([leg]))
        goat = rows["goat_best_40"]
        self.assertEqual(goat["legs"], [])
        self.assertIn("no eligible leg after admission fences",
                      goat["shortfall"])
        self.assertIn("below_clean_floor_lottery_only",
                      goat["shortfall"])

    def test_funnel_pool_absent_and_proof_missing_are_defects(self):
        cards = [{"eventId": "e%d" % i, "verdict": "SELECTION",
                  "slip_eligible": True} for i in range(12)]
        slips = [
            {"category": "arbiter_best_40", "legs": [],
             "qualified": 0,
             "empty_reason": "no engine legs supplied: Best 40 "
                             "pool absent, empty with reason named",
             "note": "Identical leg set with Lottery ticket "
                     "aliases to one code",
             "pool_counts": {"eligible": 12}},
            {"category": "goat_best_40", "legs": [],
             "qualified": 42,
             "empty_reason": "GOAT only Best 40 empty: no "
                             "eligible leg after admission fences "
                             "(lb_proof_missing=42); qualified "
                             "pool 42, none padded",
             "note": "", "pool_counts": {"eligible": 12}},
            {"category": "agreement_best_40", "legs": [],
             "qualified": 0,
             "empty_reason": "Oracle and GOAT Agreement 40 "
                             "empty: no eligible leg after "
                             "admission fences; exact agreement "
                             "pool 0, none padded",
             "note": "", "pool_counts": {"eligible": 12}},
        ]
        census = funnel_census.build_funnel_census(
            {"cards": cards, "slips": slips})
        by_cat = {}
        for alarm in census["alarms"]:
            by_cat.setdefault(alarm.get("category"), []).append(
                alarm["code"])
        self.assertIn("defect_empty_category",
                      by_cat.get("arbiter_best_40", []))
        self.assertIn("defect_empty_category",
                      by_cat.get("goat_best_40", []))
        self.assertNotIn("agreement_best_40", by_cat)


if __name__ == "__main__":
    unittest.main()
