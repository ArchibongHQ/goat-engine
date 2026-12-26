"""Seeded fault tests for the live Arbiter core.

Peter order 20 Dec 2026: live, must choose GOAT or Oracle, never
reject both as No bet, never invent or swap.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_core as arb

NOW, BOOK, KICK = 1_000_000, 1_000_000, 1_000_000 + 7200
LEG_A = {"market": "Over/Under", "specifier": "2.5", "outcome": "Over"}
LEG_B = {"market": "1X2", "specifier": "", "outcome": "Home"}


def bucket():
    return {"event_id": "sr:1", "home": "Home FC", "away": "Away FC",
            "kickoff_ts": KICK, "bucket_hash": "hash1",
            "legs": [LEG_A, LEG_B,
                     {"market": "Over/Under", "specifier": "2.5", "outcome": "Under"},
                     {"market": "Both Teams To Score", "specifier": "", "outcome": "No"}],
            "evidence_ids": ["ev1", "ev2"]}


def card(engine="goat", leg=None, **over):
    leg = leg or LEG_A
    c = {"engine": engine, "engine_version": "1", "event_id": "sr:1",
         "home": "Home FC", "away": "Away FC", "kickoff_ts": KICK,
         "bucket_hash": "hash1", "verdict": "pick", "leg": leg,
         "odds": 1.9, "odds_age_s": 60, "raw_probability": 0.62,
         "interim_probability": 0.60, "fair_probability": 0.58,
         "story_code": "goals", "story_alignment": 0.9, "coherence": 0.9,
         "honesty_prior": 0.9, "pick_stable": True,
         "coverage": {"form": "fresh", "venue": "fresh", "lineups": "proxy"},
         "evidence_ids": ["ev1"],
         "audit": {"status": "SUPPORTED", "leg": leg, "ts": NOW - 60}}
    c.update(over)
    return c


def run(a, b, checker=None, bk=None, booking=BOOK, **kw):
    return arb.arbitrate(bk or bucket(), a, b, NOW, booking, checker, **kw)


class Gates(unittest.TestCase):
    def test_agreement_fast_path_badge_confidence_not_raised(self):
        r = run(card(), card("oracle"))
        self.assertEqual((r["path"], r["badge"]), ("agreement", "agreement"))
        self.assertEqual(r["confidence"], 0.60)
        self.assertTrue(r["booking_allowed"])
        self.assertEqual(r["mode"], "live")

    def test_bucket_hash_mismatch_rejects_that_card(self):
        r = run(card(), card("oracle", bucket_hash="other"))
        self.assertEqual(r["chosen"], "a")
        self.assertIn("bucket_hash_mismatch", r["gate_failures"]["b"])

    def test_identity_and_exact_leg_faults(self):
        bad = card("oracle", event_id="sr:2")
        self.assertTrue(any("event_id" in f for f in run(card(), bad)["gate_failures"]["b"]))
        invented = card("oracle", leg={"market": "Corners", "specifier": "9.5", "outcome": "Over"})
        invented["audit"] = {"status": "SUPPORTED", "leg": invented["leg"], "ts": NOW}
        r = run(card(), invented)
        self.assertIn("exact_leg_not_offered", r["gate_failures"]["b"])
        self.assertEqual(r["chosen_leg"], LEG_A)  # never a third pick

    def test_kickoff_exactly_600_not_bookable_601_bookable(self):
        r = run(card(), card("oracle"), booking=KICK - 600)
        self.assertIsNotNone(r["chosen"])
        self.assertFalse(r["booking_allowed"])
        self.assertIn("kickoff_cutoff", r["gate_failures"]["a"])
        r = run(card(), card("oracle"), booking=KICK - 601)
        self.assertEqual(r["path"], "agreement")
        self.assertTrue(r["booking_allowed"])

    def test_never_under_or_gg_no_and_pivot_record(self):
        under = {"market": "Over/Under", "specifier": "2.5", "outcome": "Under"}
        ggno = {"market": "Both Teams To Score", "specifier": "", "outcome": "No"}
        # 23 Dec 2026 revised board: these passed Arbiter and then
        # hard-failed board validation R17, so Arbiter must ban
        # every under-direction shape the validator bans.
        both_halves_over_no = {"market": "Both Halves Over X.5",
                               "specifier": "total=0.5", "outcome": "No"}
        both_halves_under_yes = {"market": "Both Halves Under X.5",
                                 "specifier": "total=1.5", "outcome": "Yes"}
        goal_bounds_low = {"market": "Goal Bounds - Away",
                           "specifier": "", "outcome": "0-2"}
        or_under = {"market": "Home Team Or Under X.5",
                    "specifier": "total=2.5", "outcome": "Yes"}
        for leg in (under, ggno, both_halves_over_no,
                    both_halves_under_yes, goal_bounds_low, or_under):
            c = card("oracle", leg=leg)
            c["audit"] = {"status": "SUPPORTED", "leg": leg, "ts": NOW}
            self.assertIn("banned_direction", run(card(), c)["gate_failures"]["b"])
        pivoted = card("oracle", pivot_from="under")
        self.assertIn("pivot_record_missing", run(card(), pivoted)["gate_failures"]["b"])
        pivoted["pivot_record"] = "under pivoted to over 1.5"
        self.assertEqual(run(card(), pivoted)["path"], "agreement")

    def test_fresh_audit_exact_leg_and_quarantine(self):
        stale = card("oracle")
        stale["audit"] = {"status": "SUPPORTED", "leg": LEG_B, "ts": NOW - 99999}
        fails = run(card(), stale)["gate_failures"]["b"]
        self.assertIn("audit_leg_mismatch", fails)
        self.assertIn("stale_input:audit", fails)
        loud = card("oracle", ev_pct=150, raw_edge_points=40)
        fails = run(card(), loud)["gate_failures"]["b"]
        self.assertIn("quarantine:ev_over_100", fails)
        self.assertIn("quarantine:raw_edge_over_25", fails)

    def test_unsupported_evidence_id_fails(self):
        c = card("oracle", evidence_ids=["made_up"])
        self.assertTrue(any("unsupported_premise" in f
                            for f in run(card(), c)["gate_failures"]["b"]))


class ScoreAndPaths(unittest.TestCase):
    def test_weights_and_missing_named(self):
        s = arb.score_card(card())
        self.assertLessEqual(s["total"], 100)
        bare = card()
        for k in ("honesty_prior", "coverage", "story_alignment", "coherence"):
            bare.pop(k)
        s = arb.score_card(bare)
        self.assertEqual(set(s["missing"]), {"honesty", "coverage", "story", "coherence"})

    def test_clear_margin_disagreement_routes_and_falls_back_honestly(self):
        # Approved Trinity routing changed this behaviour on
        # 21 December 2026. Every disagreement routes to the judge,
        # even at a clear margin. With no judge checker injected, the
        # deterministic evidence checker decides and the record says
        # plainly that no model fact check ran.
        weak = card("oracle", leg=LEG_B, honesty_prior=0.1, story_alignment=0.1,
                    coherence=0.1, coverage={"form": "missing"})
        weak["audit"] = {"status": "SUPPORTED", "leg": LEG_B, "ts": NOW}
        r = run(card(), weak)
        self.assertGreater(r["margin"], 10)
        self.assertIn("disagreement", r["judge_triggers"])
        self.assertEqual((r["chosen"], r["path"]),
                         ("a", "deterministic_fallback"))
        self.assertEqual(r["judge_route"], "deterministic_fallback")
        self.assertFalse(r["model_fact_check_ran"])
        self.assertIn("No model fact check ran", r["model_fact_check_note"])
        self.assertIsNotNone(r["factcheck"])

    def test_low_evidence_still_must_pick_one(self):
        thin = dict(honesty_prior=0.0, story_alignment=0.0, coherence=0.0,
                    coverage={"form": "missing"}, odds_age_s=14000)
        r = run(card(**thin), card("oracle", **thin))
        self.assertIn(r["chosen"], ("a", "b"))
        self.assertFalse(r["booking_allowed"])

    def test_taxonomy_codes(self):
        b = card("oracle", leg=LEG_B, story_code="home_win")
        b["audit"] = {"status": "SUPPORTED", "leg": LEG_B, "ts": NOW}
        self.assertEqual(arb.taxonomy(card(), b), "different_story")
        nb = card("oracle", verdict="no_bet", no_bet_reason="thin_data")
        self.assertEqual(arb.taxonomy(card(), nb), "no_bet_vs_pick")


class Factcheck(unittest.TestCase):
    def split(self):
        b = card("oracle", leg=LEG_B, story_code="home_win")
        b["audit"] = {"status": "SUPPORTED", "leg": LEG_B, "ts": NOW}
        return card(), b

    def test_low_margin_checker_down_scorecard_picks_one(self):
        a, b = self.split()
        r = run(a, b, checker=None)
        self.assertIn(r["chosen"], ("a", "b"))
        self.assertEqual(r["path"], "deterministic_fallback")

        def down(packet, feedback=None, route=None):
            raise TimeoutError("down")
        r = run(a, b, checker=down)
        self.assertIn(r["chosen"], ("a", "b"))
        self.assertEqual(r["path"], "deterministic_fallback")

    def test_abstain_twice_scorecard_picks_one(self):
        a, b = self.split()
        calls = []

        def abstain(packet, feedback=None, route=None):
            calls.append(1)
            return {"verdict": "abstain", "killed_premises": [],
                    "unsupported_claims": [], "checker_confidence": 0.4,
                    "reason": "Cannot tell from the packet."}
        r = run(a, b, checker=abstain)
        self.assertEqual(len(calls), 2)
        self.assertIn(r["chosen"], ("a", "b"))
        self.assertEqual(r["path"], "deterministic_fallback")

    def test_blinded_packet_and_stands_mapping_cost_logged(self):
        a, b = self.split()
        a["api_key"] = "must-not-leak"
        seen = {}

        def checker(packet, feedback=None, route=None):
            seen.update(packet)
            return {"verdict": "A_stands",
                    "killed_premises": [{"candidate": "B", "claim": "x",
                                         "evidence_id": "ev1",
                                         "taxonomy": "contradicted_premise"}],
                    "unsupported_claims": [], "checker_confidence": 0.8,
                    "reason": "One premise is contradicted by ev1.",
                    "_meta": {"model": "checker-1", "cost": 0.01,
                              "tokens_in": 100, "tokens_out": 20}}
        r = run(a, b, checker=checker, seed="seed1")
        self.assertNotIn("must-not-leak", str(seen))
        self.assertNotIn("goat", str(seen["candidates"]).lower())
        self.assertIn(r["chosen_leg"], (LEG_A, LEG_B))
        self.assertEqual(r["path"], "factcheck")
        self.assertEqual(r["factcheck"]["cost"], 0.01)
        self.assertEqual(r["factcheck"]["model"], "checker-1")

    def test_uncited_kill_and_third_leg_output_invalid(self):
        packet, _ = arb.build_factcheck_packet(bucket(), card(), card("oracle"), "s")
        bad = {"verdict": "abstain",
               "killed_premises": [{"candidate": "A", "claim": "x",
                                    "evidence_id": "nope",
                                    "taxonomy": "contradicted_premise"}],
               "unsupported_claims": [], "checker_confidence": 0.9,
               "reason": "Killed.", "leg": LEG_B}
        errors = arb.validate_checker_output(bad, packet)
        self.assertIn("uncited_kill", errors)
        self.assertIn("unexpected_key", errors)

    def test_no_bet_vs_pick_pick_stands(self):
        nb = card("oracle", verdict="no_bet", no_bet_reason="thin_data")
        r = run(card(), nb, checker=None)
        self.assertEqual(r["chosen"], "a")
        self.assertEqual(r["taxonomy"], "no_bet_vs_pick")

    def test_both_no_bet_is_producer_fault_not_arbiter_no_bet(self):
        a = card(verdict="no_bet", no_bet_reason="thin_data")
        b = card("oracle", verdict="no_bet", no_bet_reason="thin_data")
        r = run(a, b)
        self.assertTrue(r["producer_fault"])
        self.assertEqual(r["path"], "producer_fault")
        self.assertNotEqual(r["reason"], "both_no_bet")

    def test_model_routing_cheapest_clearing_bar(self):
        routes = [{"model": "cheap", "cost_per_check": 0.001, "bar": 0.8,
                   "accuracy": {"different_story": 0.7}},
                  {"model": "mid", "cost_per_check": 0.005, "bar": 0.8,
                   "accuracy": {"different_story": 0.85}}]
        self.assertEqual(arb.choose_model("different_story", routes)["model"], "mid")

    def test_sampled_agreement_audit_hook_deterministic(self):
        due = [run(card(), card("oracle"), seed="s%d" % i)["agreement_audit_due"]
               for i in range(200)]
        self.assertTrue(0 < sum(due) < 40)  # about 10 percent

    def test_checker_failure_never_withholds_live_board(self):
        fixtures = []
        for i in range(5):
            a, b = self.split()
            fixtures.append({"bucket": bucket(), "a": a, "b": b,
                             "now_ts": NOW, "booking_ts": BOOK, "seed": str(i)})
        board = arb.arbitrate_board(fixtures, checker=None)
        self.assertFalse(board["withheld"])
        self.assertEqual(board["chosen"], 5)
        self.assertTrue(board["booking_allowed"])
        self.assertEqual(board["mode"], "live")
        # Present-class census rides beside judge_census over
        # every board record. These five synthetic fixtures
        # share one event identity, so identity unknown blocks
        # proof instead of counting five distinct fixtures.
        present = board["judge_present_class_census"]
        self.assertEqual(
            present["schema"],
            "arbiter-judge-present-class-census-v2")
        self.assertEqual(present["records"], 5)
        self.assertEqual(present["duplicate_event_rows"], 5)
        self.assertEqual(present["unknown"], 5)
        self.assertFalse(
            present["non_audit_present_class_proof_met"])
        self.assertEqual(present["caller_record_scope_required"],
                         "every_board_record")

    def test_live_mode_enforced(self):
        cfg = dict(arb.DEFAULT_CONFIG, mode="shadow")
        with self.assertRaises(AssertionError):
            arb.arbitrate(bucket(), card(), card("oracle"), NOW, BOOK, config=cfg)


class EvidenceAlignment(unittest.TestCase):
    """24 Dec 2026: Arbiter compared unlike definitions.

    GOAT coverage counted data buckets such as expected goals,
    weather and news, mostly missing. Oracle coverage counted
    its own scored and logged markets, all present. Oracle won
    twenty three of the twenty four fixtures where it had a
    pick. Honesty was measured on one card only and scored
    zero on the other. Story was a constant on one card and a
    measured strength on the other. The deterministic checker
    also let a No bet card stand over a pick because a No bet
    has fewer premises to fault, and the record stored the
    blinded A or B label with no mapping back to an engine.
    """

    def test_unlike_coverage_and_missing_inputs_are_neutralised(self):
        goat = card(
            honesty_prior=0.27, story_alignment=None, coherence=None,
            coverage={"form": "proxy", "markets": "fresh",
                      "xg": "missing", "weather": "missing",
                      "elo": "missing", "news": "missing"})
        oracle = card(
            "oracle", leg=LEG_B, honesty_prior=None,
            story_alignment=0.74, coherence=0.74,
            interim_probability=0.90, fair_probability=0.58,
            coverage={"total": "fresh", "n_scored": "fresh",
                      "n_logged_only": "fresh"})
        oracle["audit"] = {"status": "SUPPORTED", "leg": LEG_B,
                           "ts": NOW}
        r = run(goat, oracle)
        self.assertEqual(r["chosen_engine"], "goat")
        for name in ("coverage", "honesty", "story", "coherence"):
            self.assertEqual(
                r["scores"]["a"]["components"][name],
                r["scores"]["b"]["components"][name], name)
            self.assertIn(name, r["normalized_components"])
        self.assertEqual(r["judge_verdict_engine"], "goat")

    def test_no_bet_card_never_stands_over_a_pick_in_checker(self):
        goat = card(interim_probability=0.90, fair_probability=0.58,
                    coverage={"form": "proxy", "xg": "missing",
                              "weather": "missing", "news": "missing"})
        oracle = card("oracle", verdict="no_bet", leg=None,
                      no_bet_reason="insufficient stats",
                      coverage={"total": "fresh",
                                "n_scored": "fresh"})
        packet, order = arb.build_factcheck_packet(
            bucket(), goat, oracle, "seed-no-bet")
        out = arb.deterministic_evidence_checker(packet)
        self.assertEqual(out["verdict"], "abstain")
        r = run(goat, oracle)
        self.assertEqual(r["chosen_engine"], "goat")
        self.assertNotEqual(r.get("judge_verdict_engine"), "oracle")

    def test_judge_verdict_records_engine_mapping(self):
        a, b = Factcheck().split()

        def checker(packet, feedback=None, route=None):
            return {"verdict": "A_stands", "killed_premises": [],
                    "unsupported_claims": [],
                    "checker_confidence": 0.8,
                    "reason": "Candidate A premises stand.",
                    "_meta": {"model": "checker-1"}}
        r = run(a, b, checker=checker)
        self.assertIn(r["packet_order"], (["a", "b"], ["b", "a"]))
        self.assertEqual(r["judge_verdict_engine"],
                         r["chosen_engine"])


if __name__ == "__main__":
    unittest.main()
