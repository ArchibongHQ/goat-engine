"""Trinity Arbiter judgement routing tests.

The approved triggers route to an injected judge checker. The mocked
transport in this file stands in for the Kimi K3.1 Pro judge, so no key
and no purchase are needed to prove the routing. The Arbiter only
fact-checks and verifies, then chooses the GOAT pick or the Oracle
pick. It never invents, swaps, meddles, or rejects both.
"""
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
            "legs": [LEG_A, LEG_B],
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


def split(**b_over):
    b = card("oracle", leg=LEG_B, story_code="home_win", **b_over)
    b["audit"] = {"status": "SUPPORTED", "leg": LEG_B, "ts": NOW}
    return card(), b


class MockedKimiTransport:
    """Mocked transport that records every judge call it receives."""

    judge_route = "kimi_judge"
    judge_provider = "kimi_token_pass"
    intended_judge_model = "Kimi K3.1 Pro"

    def __init__(self, verdict="A_stands"):
        self.verdict = verdict
        self.calls = []

    def __call__(self, packet, feedback=None, route=None):
        self.calls.append({"packet": packet, "route": route})
        return {"verdict": self.verdict, "killed_premises": [],
                "unsupported_claims": [], "checker_confidence": 0.85,
                "reason": "The bucket evidence supports one premise set.",
                "_meta": {"model": "Kimi K3.1 Pro", "cost": 0.0,
                          "provider": "kimi_token_pass",
                          "route": "kimi_judge",
                          "tokens_in": 10, "tokens_out": 5}}


def run(a, b, checker=None, config=None, seed="seed1"):
    return arb.arbitrate(bucket(), a, b, NOW, BOOK, checker,
                         config=config or arb.DEFAULT_CONFIG, seed=seed)


class ApprovedDefaults(unittest.TestCase):
    def test_defaults_name_kimi_margin_and_sample_rate(self):
        self.assertEqual(arb.DEFAULT_CONFIG["judge_model"], "Kimi K3.1 Pro")
        self.assertEqual(arb.DEFAULT_CONFIG["margin_threshold"], 10)
        self.assertEqual(arb.DEFAULT_CONFIG["agreement_audit_rate"], 0.10)

    def test_margin_and_sample_rate_are_owner_options(self):
        options = arb.OWNER_OPTIONS
        self.assertEqual(options["margin_threshold"]["default"], 10)
        self.assertEqual(options["agreement_audit_rate"]["default"], 0.10)
        for option in options.values():
            self.assertEqual(option["surface"], "dashboard_owner_option")


class JudgeTriggers(unittest.TestCase):
    def assert_judge_ran(self, record, transport, trigger):
        self.assertTrue(transport.calls)
        self.assertEqual(transport.calls[0]["route"]["model"],
                         "Kimi K3.1 Pro")
        self.assertIn(trigger, record["judge_triggers"])
        self.assertEqual(record["judge_route"], "kimi_judge")
        self.assertEqual(record["judge_model"], "Kimi K3.1 Pro")
        self.assertTrue(record["model_fact_check_ran"])
        self.assertIn(record["chosen_leg"], (LEG_A, LEG_B))

    def test_every_disagreement_routes_even_at_clear_margin(self):
        a, b = split(honesty_prior=0.1, story_alignment=0.1, coherence=0.1,
                     coverage={"form": "fresh", "venue": "fresh",
                               "lineups": "fresh"})
        transport = MockedKimiTransport()
        record = run(a, b, checker=transport)
        self.assertGreater(record["margin"], 10)
        self.assert_judge_ran(record, transport, "disagreement")
        self.assertNotIn("low_margin", record["judge_triggers"])

    def test_low_margin_at_ten_points_or_less_routes(self):
        a, b = split()
        transport = MockedKimiTransport()
        record = run(a, b, checker=transport)
        self.assertLessEqual(record["margin"], 10)
        self.assert_judge_ran(record, transport, "low_margin")
        self.assertIn("disagreement", record["judge_triggers"])

    def test_no_bet_against_pick_routes_and_pick_still_stands(self):
        no_bet = card("oracle", verdict="no_bet", no_bet_reason="thin_data")
        transport = MockedKimiTransport(verdict="B_stands")
        record = run(card(), no_bet, checker=transport)
        # The judge ran and stood for the No bet card. That verdict
        # names no usable exact pick, so the stamp is the coherent
        # degraded fallback shape with the attempted Kimi route
        # kept, never a judge decision.
        self.assertTrue(transport.calls)
        self.assertIn("no_bet_vs_pick", record["judge_triggers"])
        self.assertTrue(record["model_fact_check_ran"])
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_route"],
                         "deterministic_fallback")
        self.assertEqual(record["judge_route_attempted"],
                         "kimi_judge")
        self.assertEqual(record["judge_error_kind"],
                         "judge_verdict_unusable")
        self.assertEqual(record["chosen_leg"], LEG_A)

    def test_conflicting_or_unverifiable_evidence_routes(self):
        a, b = split(evidence_ids=["made_up"])
        transport = MockedKimiTransport()
        record = run(a, b, checker=transport)
        self.assert_judge_ran(
            record, transport, "conflicting_or_unverifiable_evidence")

    def test_odds_anomaly_routes(self):
        a, b = split(interim_probability=0.95, fair_probability=0.50)
        transport = MockedKimiTransport()
        record = run(a, b, checker=transport)
        self.assert_judge_ran(record, transport, "odds_anomaly")
        self.assertIn("conflicting_or_unverifiable_evidence",
                      record["judge_triggers"])

    def test_agreement_audit_sample_routes_strong_agreement(self):
        config = dict(arb.DEFAULT_CONFIG, agreement_audit_rate=1.0)
        transport = MockedKimiTransport()
        record = run(card(), card("oracle"), checker=transport,
                     config=config)
        self.assert_judge_ran(record, transport, "agreement_audit_sample")
        self.assertTrue(record["agreement_audit_due"])
        self.assertEqual(record["badge"], "agreement")
        self.assertEqual(record["chosen_leg"], LEG_A)

    def test_default_sample_rate_is_about_ten_percent(self):
        due = [run(card(), card("oracle"), seed="day-%d" % i)
               ["agreement_audit_due"] for i in range(400)]
        self.assertTrue(15 < sum(due) < 70)

    def test_owner_margin_option_changes_low_margin_trigger(self):
        a, b = split(honesty_prior=0.8)
        config = dict(arb.DEFAULT_CONFIG, margin_threshold=1)
        transport = MockedKimiTransport()
        record = run(a, b, checker=transport, config=config)
        self.assertIn("disagreement", record["judge_triggers"])
        self.assertNotIn("low_margin", record["judge_triggers"])


class FastPathAndFallback(unittest.TestCase):
    def test_strong_agreement_fast_path_carries_agreement_badge(self):
        config = dict(arb.DEFAULT_CONFIG, agreement_audit_rate=0.0)
        transport = MockedKimiTransport()
        record = run(card(), card("oracle"), checker=transport,
                     config=config)
        self.assertEqual(transport.calls, [])
        self.assertEqual(record["path"], "agreement")
        self.assertEqual(record["badge"], "agreement")
        self.assertEqual(record["judge_route"], "deterministic_fast_path")
        self.assertEqual(record["judge_triggers"], [])
        self.assertFalse(record["model_fact_check_ran"])
        self.assertIn("No model fact check ran",
                      record["model_fact_check_note"])
        self.assertEqual(record["chosen_leg"], LEG_A)

    def test_judge_unavailable_falls_back_and_says_no_model_ran(self):
        a, b = split()

        def down(packet, feedback=None, route=None):
            raise TimeoutError("down")

        record = run(a, b, checker=down)
        self.assertEqual(record["judge_route"], "deterministic_fallback")
        self.assertEqual(record["judge_model"],
                         "deterministic-evidence-checker-v1")
        self.assertEqual(record["intended_judge_model"], "Kimi K3.1 Pro")
        self.assertFalse(record["model_fact_check_ran"])
        self.assertIn("No model fact check ran",
                      record["model_fact_check_note"])
        self.assertIn(record["chosen_leg"], (LEG_A, LEG_B))

    def test_judge_out_of_token_falls_back_and_says_no_model_ran(self):
        a, b = split()

        def out_of_token(packet, feedback=None, route=None):
            raise RuntimeError("token allowance exhausted")

        record = run(a, b, checker=out_of_token)
        self.assertEqual(record["judge_route"], "deterministic_fallback")
        self.assertFalse(record["model_fact_check_ran"])
        self.assertIn("out of token", record["model_fact_check_note"])
        self.assertIn(record["chosen_leg"], (LEG_A, LEG_B))

    def test_no_injected_judge_falls_back_and_says_no_model_ran(self):
        a, b = split()
        record = run(a, b, checker=None)
        self.assertEqual(record["judge_route"], "deterministic_fallback")
        self.assertFalse(record["model_fact_check_ran"])
        self.assertIn("No model fact check ran",
                      record["model_fact_check_note"])
        self.assertIn(record["chosen_leg"], (LEG_A, LEG_B))

    def test_chosen_leg_is_always_one_of_the_two_engine_legs(self):
        cases = []
        a, b = split()
        cases.append((a, b, MockedKimiTransport("A_stands")))
        cases.append((a, b, MockedKimiTransport("B_stands")))
        cases.append((card(), card("oracle", verdict="no_bet",
                                     no_bet_reason="thin_data"),
                      MockedKimiTransport("B_stands")))
        cases.append((card(), card("oracle"), MockedKimiTransport()))
        for first, second, transport in cases:
            record = run(first, second, checker=transport)
            self.assertIn(record["chosen_leg"], (LEG_A, LEG_B))
            self.assertIn(record["chosen_engine"], ("goat", "oracle"))


if __name__ == "__main__":
    unittest.main()
