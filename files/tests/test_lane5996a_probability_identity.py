"""Lane 5996a: slip leg probability identity, 29 Dec 2026.

The withheld board carried exact final legs stamped from the
signed Arbiter probability while the gated verdict card carried
the coherence probability, Oracle only Best 40 filled by exact
final completion instead of the Oracle engine pool, and a post
selfcheck board gate probability rewrite that did not trigger a
slips rebuild. Each leg must reconcile against its own exact
identity record: the gated verdict card for an exact final leg,
the persisted engine leg for a Best 40 leg. A real mismatch
against that record still fails.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate
import release_gates
import slip_builder
import validate_board


def verdict():
    return {
        "eventId": "sr:match:1", "home": "Home FC",
        "away": "Away FC", "league": "League", "level": "Senior",
        "kickoff_wat": "2026-12-29 20:45:00+01:00",
        "verdict": "SELECTION", "arbiter_final": True,
        "market": "GG/NG", "market_id": "29", "specifier": "",
        "outcome": "Yes", "odds": 1.51, "implied_prob": 63.9,
        "raw_prob": 77.9, "raw_prob_unshrunk": 77.9,
        "confidence": 77.9, "c_hat": 77.9,
        "confidence_calibrated": 77.9, "ev_value": 17.6,
        "raw_edge": 14.0, "value_edge": 14.0,
        "claimed_raw_edge_pts": 14.0,
        "lb_chance": 0.6612, "lb_ev": -0.0015,
        "lb_basis": "push_included_v2", "lb_sd": 0.078,
        "lb_shrink_weight": 0.7, "lb_rank_score": 0.6612,
        "p_win_pct": 77.9, "p_push_pct": 0.0, "p_lose_pct": 22.1,
        "thin_data": False, "odds_age_hours": 1.0,
        "bookAs": {"market_id": "29", "market_name": "GG/NG",
                   "specifier": "", "selection_desc": "Yes"},
        "arbiter": {
            "mode": "live", "chosen_engine": "goat",
            "final_pick": {
                "event_id": "sr:match:1", "market": "GG/NG",
                "specifier": "", "outcome": "Yes", "odds": 1.51,
                "probability": 0.59, "chosen_engine": "goat"},
            "engine_legs": {
                "goat": {
                    "engine": "goat", "event_id": "sr:match:1",
                    "market": "GG/NG", "market_id": "29",
                    "specifier": "", "outcome": "Yes",
                    "odds": 1.51, "probability": 0.59},
                "oracle": {
                    "engine": "oracle", "event_id": "sr:match:1",
                    "market": "GG/NG", "market_id": "29",
                    "specifier": "", "outcome": "Yes",
                    "odds": 1.51, "probability": 0.76},
            },
        },
    }


def exact_leg():
    leg = dict(verdict())
    leg.update({"raw_prob": 59.0, "confidence": 59.0,
                "c_hat": 59.0, "confidence_calibrated": 59.0,
                "ev_value": -10.9, "lb_ev": -0.2})
    return leg


def best40_leg():
    return {
        "eventId": "sr:match:1", "home": "Home FC",
        "away": "Away FC", "market": "GG/NG", "market_id": "29",
        "specifier": "", "outcome": "Yes", "odds": 1.51,
        "raw_prob": 76.0, "confidence": 76.0, "c_hat": 76.0,
        "confidence_calibrated": 76.0,
        "engine_origin": "oracle", "sourced_from": "best40:oracle",
        "bookAs": {"market_id": "29", "market_name": "GG/NG",
                   "specifier": "", "selection_desc": "Yes"},
    }


def engine_leg(engine):
    leg = best40_leg()
    probability = {"goat": 59.0, "oracle": 76.0,
                   "agreement": 76.0, "arbiter": 59.0}[engine]
    leg.update({
        "raw_prob": probability, "confidence": probability,
        "c_hat": probability,
        "confidence_calibrated": probability,
        "engine_origin": engine,
        "sourced_from": "best40:%s" % engine,
    })
    if engine == "agreement":
        leg.update({"goat_probability": 0.59,
                    "oracle_probability": 0.76})
    if engine == "arbiter":
        leg["chosen_engine"] = "goat"
    return leg


class ProbabilityIdentity(unittest.TestCase):
    def test_exact_leg_binds_to_gated_card_probability(self):
        built = {"goal_rush": {"legs": [exact_leg()], "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict()])
        leg = built["goal_rush"]["legs"][0]
        self.assertEqual(leg["raw_prob"], 77.9)
        self.assertEqual(leg["confidence"], 77.9)
        self.assertEqual(leg["c_hat"], 77.9)
        self.assertEqual(leg["lb_ev"], -0.0015)

    def test_best40_leg_keeps_engine_probability_and_origin(self):
        built = {"oracle_best_40": {"legs": [best40_leg()],
                                    "notes": []}}
        slip_builder._assert_exact_signed_odds(built, [verdict()])
        leg = built["oracle_best_40"]["legs"][0]
        self.assertEqual(leg["raw_prob"], 76.0)
        projected = slip_builder.leg_object(leg)
        self.assertEqual(projected["sourced_from"], "best40:oracle")
        self.assertEqual(projected["engine_origin"], "oracle")

    def test_exact_completion_refuses_best40_categories(self):
        cfg = slip_builder.load_config(os.path.join(
            os.path.dirname(__file__), "..", "slips_config.json"))
        cats = {c["name"]: c for c in cfg["categories"]}
        reasons = slip_builder._exact_leg_refusals(
            "oracle_best_40", cats["oracle_best_40"],
            exact_leg(), verdict(), cfg, None)
        self.assertIn("category_shape:best40_engine_pool_only",
                      reasons)

    def test_validator_best40_compares_engine_record(self):
        fails = []
        validate_board._check_slip_leg(
            "Oracle only Best 40", best40_leg(),
            {"sr:match:1": verdict()}, fails.append)
        self.assertEqual(fails, [])
        bad = best40_leg()
        bad["raw_prob"] = 70.0
        fails = []
        validate_board._check_slip_leg(
            "Oracle only Best 40", bad,
            {"sr:match:1": verdict()}, fails.append)
        self.assertTrue(any("R19" in f for f in fails), fails)

    def test_release_gate_best40_compares_engine_record(self):
        self.assertEqual(
            release_gates.best40_leg_reconciliation(
                best40_leg(), verdict()), [])
        bad = best40_leg()
        bad["confidence"] = 70.0
        self.assertIn(
            "best40_probability_mismatch",
            release_gates.best40_leg_reconciliation(bad, verdict()))
        missing = verdict()
        missing["arbiter"]["engine_legs"]["oracle"] = None
        self.assertIn(
            "best40_engine_leg_missing",
            release_gates.best40_leg_reconciliation(
                best40_leg(), missing))

    def test_arbiter_stamp_chosen_engine_is_authority(self):
        # The stamp chose GOAT. A leg copy claiming Oracle, with
        # Oracle probability copied too, must not select the
        # Oracle record in either gate.
        leg = engine_leg("arbiter")
        leg.update({"chosen_engine": "oracle", "raw_prob": 76.0,
                    "confidence": 76.0, "c_hat": 76.0,
                    "confidence_calibrated": 76.0})
        self.assertIn(
            "best40_chosen_engine_mismatch",
            release_gates.best40_leg_reconciliation(
                leg, verdict(), "arbiter_best_40"))
        fails = []
        validate_board._check_slip_leg(
            "Arbiter Best 40", leg,
            {"sr:match:1": verdict()}, fails.append)
        self.assertTrue(
            any("chosen_engine" in f for f in fails), fails)

    def test_best40_category_engine_binding_both_gates(self):
        lawful = {
            "oracle_best_40": ("oracle",),
            "goat_best_40": ("goat",),
            "oracle_goat_best_40": ("oracle", "goat"),
            "agreement_best_40": ("agreement",),
            "arbiter_best_40": ("arbiter",),
        }
        display = {
            "oracle_best_40": "Oracle only Best 40",
            "goat_best_40": "GOAT only Best 40",
            "oracle_goat_best_40": "Oracle and GOAT Best 40",
            "agreement_best_40": "Oracle and GOAT Agreement 40",
            "arbiter_best_40": "Arbiter Best 40",
        }
        for category, engines in lawful.items():
            for engine in engines:
                leg = engine_leg(engine)
                self.assertEqual(
                    release_gates.best40_leg_reconciliation(
                        leg, verdict(), category), [],
                    (category, engine))
                fails = []
                validate_board._check_slip_leg(
                    display[category], leg,
                    {"sr:match:1": verdict()}, fails.append)
                self.assertEqual(fails, [], (category, engine))
            wrong = next(
                engine for engine in
                ("oracle", "goat", "agreement", "arbiter")
                if engine not in engines)
            leg = engine_leg(wrong)
            self.assertIn(
                "best40_category_engine_mismatch",
                release_gates.best40_leg_reconciliation(
                    leg, verdict(), category),
                (category, wrong))
            fails = []
            validate_board._check_slip_leg(
                display[category], leg,
                {"sr:match:1": verdict()}, fails.append)
            self.assertTrue(
                any("category" in f and "engine" in f
                    for f in fails),
                (category, wrong, fails))

    def test_best40_sourcing_refused_outside_five_categories(self):
        # Wrong pool in Oracle only, and a Best 40 leg in a
        # core category, both fail in both gates. The engine
        # origin stamp must equal the sourced engine, present
        # and exact, and an Arbiter leg must carry the stamp
        # chosen_engine exactly.
        cases = [
            ("oracle_best_40", "Oracle only Best 40",
             engine_leg("goat")),
            ("goal_rush", "Goal Rush", engine_leg("oracle")),
        ]
        origin_bad = engine_leg("oracle")
        origin_bad["engine_origin"] = "goat"
        cases.append(("oracle_best_40", "Oracle only Best 40",
                      origin_bad))
        origin_missing = engine_leg("oracle")
        del origin_missing["engine_origin"]
        cases.append(("oracle_best_40", "Oracle only Best 40",
                      origin_missing))
        for category, display, leg in cases:
            self.assertIn(
                "best40_category_engine_mismatch",
                release_gates.best40_leg_reconciliation(
                    leg, verdict(), category),
                (category, leg.get("sourced_from"),
                 leg.get("engine_origin")))
            fails = []
            validate_board._check_slip_leg(
                display, leg, {"sr:match:1": verdict()},
                fails.append)
            self.assertTrue(
                any("category" in f and "engine" in f
                    for f in fails),
                (category, leg.get("sourced_from"),
                 leg.get("engine_origin"), fails))
        chosen_missing = engine_leg("arbiter")
        del chosen_missing["chosen_engine"]
        self.assertIn(
            "best40_chosen_engine_mismatch",
            release_gates.best40_leg_reconciliation(
                chosen_missing, verdict(), "arbiter_best_40"))
        fails = []
        validate_board._check_slip_leg(
            "Arbiter Best 40", chosen_missing,
            {"sr:match:1": verdict()}, fails.append)
        self.assertTrue(
            any("chosen_engine" in f for f in fails), fails)

    def test_empty_best40_claim_fails_both_gate_entries(self):
        # Lane 6032: the best40 prefix is itself a sourcing
        # claim. An empty or malformed suffix names no engine,
        # so it fails closed inside the five Best 40 categories
        # and in a core category. The core leg probability is
        # matched to the verdict card, so only the claim can
        # fail it. The release gate is exercised through its
        # board route, not only the reconciliation helper.
        cases = [
            ("goal_rush", "Goal Rush"),
            ("oracle_best_40", "Oracle only Best 40"),
        ]
        for claim in ("best40:", "best40", "best40foo"):
            for category, display in cases:
                leg = dict(verdict())
                leg["sourced_from"] = claim
                fails = []
                validate_board._check_slip_leg(
                    display, leg, {"sr:match:1": verdict()},
                    fails.append)
                self.assertTrue(
                    any("category" in f and "engine" in f
                        for f in fails),
                    (claim, category, fails))
                gate = release_gates.release_gate({
                    "cards": [verdict()],
                    "slips": {category: {"legs": [leg]}},
                    "booking_time":
                        "2026-12-29 12:00:00+01:00",
                })
                failures = gate["checks"]["reconciliation"][
                    "failures"]
                self.assertTrue(
                    any("best40_engine_missing" in f
                        or "best40_category_engine_mismatch" in f
                        for f in failures),
                    (claim, category, failures))

    def test_gate_probability_rewrite_marks_board_changed(self):
        row = verdict()
        row.update({"raw_prob": 56.0, "confidence": 59.0,
                    "c_hat": 74.4, "confidence_calibrated": 74.4})
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "verdicts.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"verdicts": [row]}, fh)
            report = board_gate.gate_board_file(path, run_dir=tmp)
        self.assertTrue(report["changed"], report)


if __name__ == "__main__":
    unittest.main()
