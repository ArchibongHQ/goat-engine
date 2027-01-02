"""Judge pacing: bounded cooldown waits, deadline guard, census.

Fake clock, fake sleep and scripted sender only. No credential, no
provider call and no real waiting. Deterministic degraded fallback
stays the shipping state wherever the judge decides nothing, and
pacing never counts degraded fallback as decided.
"""
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_core as arb
import arbiter_judge

NOW = 1_000_000
KICK = NOW + 7200
LEG_A = {"market": "Over/Under", "specifier": "total=2.5",
         "outcome": "Over"}
LEG_B = {"market": "1X2", "specifier": "", "outcome": "Home"}


def packet():
    bucket = {"event_id": "sr:1", "home": "Home FC",
              "away": "Away FC", "kickoff_ts": KICK,
              "bucket_hash": "hash1", "legs": [LEG_A, LEG_B],
              "evidence_ids": ["ev1", "ev2"]}

    def card(engine, leg):
        return {"engine": engine, "engine_version": "1",
                "event_id": "sr:1", "home": "Home FC",
                "away": "Away FC", "kickoff_ts": KICK,
                "bucket_hash": "hash1", "verdict": "pick",
                "leg": leg, "odds": 1.9, "odds_age_s": 60,
                "raw_probability": 0.62,
                "interim_probability": 0.60,
                "fair_probability": 0.58, "story_code": "goals",
                "story_alignment": 0.9, "coherence": 0.9,
                "honesty_prior": 0.9, "pick_stable": True,
                "coverage": {"form": "fresh", "venue": "fresh",
                             "lineups": "proxy"},
                "evidence_ids": ["ev1"],
                "audit": {"status": "SUPPORTED", "leg": leg,
                          "ts": NOW - 60}}

    made, _order = arb.build_factcheck_packet(
        bucket, card("goat", LEG_A), card("oracle", LEG_B),
        "seed", arb.DEFAULT_CONFIG)
    return made


def ok_reply():
    return {"text": json.dumps(
        {"verdict": "A_stands", "killed_premises": [],
         "unsupported_claims": [], "checker_confidence": 0.85,
         "reason": "Candidate premises stand."}),
        "model": "test-model", "provider": "fake"}


class Harness:
    """Scripted sender with a fake clock advanced only by sleep."""

    def __init__(self, outcomes, **checker_over):
        self.now = [1000.0]
        self.sleeps = []
        self.calls = 0
        self.outcomes = list(outcomes)

        def sender(request):
            self.calls += 1
            outcome = self.outcomes.pop(0) if self.outcomes else "ok"
            if outcome == "ok":
                return ok_reply()
            if isinstance(outcome, Exception):
                raise outcome
            raise arbiter_judge.JudgeUnavailable(
                outcome, retryable=False)

        def sleep(seconds):
            self.sleeps.append(seconds)
            self.now[0] += seconds

        options = {"sender": sender, "max_transport_attempts": 1,
                   "circuit_failure_threshold": 3,
                   "circuit_cooldown_s": 60.0,
                   "clock": lambda: self.now[0], "sleep": sleep}
        options.update(checker_over)
        self.checker = arbiter_judge.make_judge_checker(**options)
        self.packet = packet()

    def call(self):
        return self.checker(
            self.packet, route={"triggers": ["disagreement"]})

    def call_kind(self):
        try:
            self.call()
        except arbiter_judge.JudgeUnavailable as error:
            return error.kind
        return "ok"

    def census(self):
        return self.checker.judge_pacing_census()


class JudgePacingTest(unittest.TestCase):
    def test_1_fourth_waits_one_cooldown_as_half_open_trial(self):
        harness = Harness(
            ["provider_unavailable"] * 3 + ["ok"] * 29)
        kinds = [harness.call_kind() for _ in range(32)]
        self.assertEqual(kinds[:3], ["provider_unavailable"] * 3)
        self.assertEqual(kinds[3:], ["ok"] * 29)
        self.assertEqual(harness.calls, 32)
        census = harness.census()
        self.assertEqual(census["cooldown_waits"], 1)
        self.assertEqual(census["half_open_trials"], 1)
        self.assertGreaterEqual(census["pacing_seconds"], 60.0)

    def test_2_half_open_success_closes_and_spaces_the_rest(self):
        harness = Harness(
            ["provider_unavailable"] * 3 + ["ok"] * 5,
            pacing_spacing_s=2.0)
        kinds = [harness.call_kind() for _ in range(8)]
        self.assertEqual(kinds, ["provider_unavailable"] * 3
                         + ["ok"] * 5)
        census = harness.census()
        self.assertEqual(census["half_open_successes"], 1)
        self.assertEqual(census["half_open_failures"], 0)
        self.assertGreaterEqual(census["spacing_waits"], 1)
        self.assertGreaterEqual(census["spacing_seconds"], 2.0)

    def test_3_second_wait_only_inside_budget_then_degrades(self):
        harness = Harness(["provider_unavailable"] * 40)
        kinds = [harness.call_kind() for _ in range(10)]
        # Three opening failures, one trial after each of the two
        # allowed waits, then the remainder degrades at once.
        self.assertEqual(harness.calls, 5)
        self.assertEqual(kinds[:5], ["provider_unavailable"] * 5)
        self.assertEqual(kinds[5:], ["circuit_open"] * 5)
        census = harness.census()
        self.assertEqual(census["cooldown_waits"], 2)
        self.assertEqual(census["max_cooldown_waits"], 2)
        self.assertEqual(census["half_open_trials"], 2)
        self.assertEqual(census["half_open_failures"], 2)
        self.assertEqual(census["half_open_successes"], 0)
        self.assertEqual(census["circuit_open_after_budget"], 5)

    def test_4_concurrent_callers_admit_one_trial_only(self):
        entered = threading.Event()
        release = threading.Event()
        state = {"calls": 0}
        now = [1000.0]

        def sender(request):
            state["calls"] += 1
            if state["calls"] <= 3:
                raise arbiter_judge.JudgeUnavailable(
                    "provider_unavailable", retryable=False)
            entered.set()
            release.wait(5)
            return ok_reply()

        def sleep(seconds):
            now[0] += seconds

        checker = arbiter_judge.make_judge_checker(
            sender=sender, max_transport_attempts=1,
            circuit_failure_threshold=3, circuit_cooldown_s=60.0,
            clock=lambda: now[0], sleep=sleep)
        made = packet()
        for _ in range(3):
            with self.assertRaises(arbiter_judge.JudgeUnavailable):
                checker(made, route={"triggers": ["disagreement"]})
        trial = threading.Thread(
            target=lambda: checker(
                made, route={"triggers": ["disagreement"]}))
        trial.start()
        self.assertTrue(entered.wait(5))
        with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
            checker(made, route={"triggers": ["disagreement"]})
        self.assertEqual(caught.exception.kind, "circuit_open")
        release.set()
        trial.join(5)
        self.assertFalse(trial.is_alive())
        self.assertEqual(checker.judge_pacing_census()
                         ["half_open_trials"], 1)
        # A stale generation cannot close a reopened circuit.
        breaker = arbiter_judge._CircuitBreaker(
            1, 60.0, clock=lambda: now[0])
        stale = breaker.before_call()
        breaker.failure(token=stale)
        now[0] += 61
        owner = breaker.before_call()
        breaker.success(token=stale)
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            breaker.before_call()
        breaker.success(token=owner)

    def test_5_latched_auth_never_sleeps(self):
        harness = Harness(["authentication_failed"] * 5)
        kinds = [harness.call_kind() for _ in range(4)]
        self.assertEqual(kinds, ["authentication_failed"] * 4)
        self.assertEqual(harness.calls, 1)
        self.assertEqual(harness.sleeps, [])
        self.assertEqual(harness.census()["cooldown_waits"], 0)

    def test_6_retry_after_caps_and_reconciles_in_census(self):
        harness = Harness(
            [arbiter_judge.JudgeUnavailable(
                "rate_limited", retryable=True, retry_after_s=999.0),
             "ok"],
            max_transport_attempts=2)
        self.assertEqual(harness.call_kind(), "ok")
        self.assertEqual(harness.sleeps, [30.0])
        census = harness.census()
        self.assertEqual(census["retry_after_seconds"], 30.0)
        self.assertEqual(
            census["total_supply_wait_seconds"],
            census["pacing_seconds"] + census["retry_after_seconds"])

    def test_6b_timeout_never_retries(self):
        harness = Harness(
            [TimeoutError("slow"), "ok"], max_transport_attempts=2)
        self.assertEqual(harness.call_kind(), "timeout")
        self.assertEqual(harness.calls, 1)
        self.assertEqual(harness.sleeps, [])

    def test_7_deadline_guard_stops_pacing(self):
        harness = Harness(
            ["provider_unavailable"] * 3 + ["ok"] * 5,
            board_deadline=1000.0 + 30.0)
        kinds = [harness.call_kind() for _ in range(6)]
        self.assertEqual(kinds[:3], ["provider_unavailable"] * 3)
        self.assertEqual(kinds[3:], ["circuit_open"] * 3)
        self.assertEqual(harness.calls, 3)
        self.assertEqual(harness.sleeps, [])
        census = harness.census()
        self.assertEqual(census["cooldown_waits"], 0)
        self.assertEqual(census["circuit_open_after_budget"], 3)

    def test_8_census_denial_and_degraded_never_decided(self):
        for result in ({}, {"summary": {}},
                       {"summary": {"judge_present_class_census":
                                    {"schema": "forged"}}},
                       {"summary": {"judge_present_class_census":
                                    "malformed"}}):
            decision = arbiter_judge.judge_gate_decision(result)
            self.assertFalse(decision["ok"])
            self.assertFalse(decision.get("judge_claim_allowed"))
        harness = Harness(["provider_unavailable"] * 10)
        for _ in range(6):
            harness.call_kind()
        census = harness.census()
        self.assertEqual(census["half_open_successes"], 0)
        self.assertNotIn("decided", census)


if __name__ == "__main__":
    unittest.main()


class JudgePacingSecurityRepairTest(unittest.TestCase):
    def test_huge_cooldown_never_sleeps_unbounded(self):
        harness = Harness(["provider_unavailable"] * 6,
                          circuit_cooldown_s=100000.0)
        kinds = [harness.call_kind() for _ in range(5)]
        self.assertEqual(kinds[3:], ["circuit_open"] * 2)
        self.assertLessEqual(sum(harness.sleeps), 150.0)
        self.assertLessEqual(
            harness.census()["pacing_seconds"], 150.0)

    def test_malformed_pacing_inputs_degrade_not_crash(self):
        for over in ({"pacing_max_cooldown_waits": float("inf")},
                     {"pacing_max_cooldown_waits": True},
                     {"pacing_spacing_s": True},
                     {"board_deadline": 10 ** 400},
                     {"circuit_cooldown_s": float("nan")}):
            harness = Harness(["provider_unavailable"] * 6, **over)
            kinds = [harness.call_kind() for _ in range(5)]
            self.assertTrue(all(
                kind in ("provider_unavailable", "circuit_open")
                for kind in kinds), (over, kinds))

    def test_forged_pacing_census_prints_none(self):
        forged = {"cooldown_waits": 1, "pacing_seconds": 10.0,
                  "retry_after_seconds": 0.0,
                  "total_supply_wait_seconds": 999.0,
                  "half_open_trials": 1, "half_open_successes": 5,
                  "half_open_failures": 0,
                  "circuit_open_after_budget": 0,
                  "spacing_waits": 0, "spacing_seconds": 0.0,
                  "max_cooldown_waits": 2}
        checker = lambda packet, feedback=None, route=None: {}
        checker.judge_pacing_census = lambda: dict(forged)
        result = arb.arbitrate_board([], checker=checker)
        self.assertIsNone(result["judge_pacing_census"])

    def test_latched_trial_stops_queued_waiter(self):
        sleep_entered = threading.Event()
        release_sleep = threading.Event()
        state = {"calls": 0}
        now = [1000.0]
        sleeps = []

        def sender(request):
            state["calls"] += 1
            if state["calls"] <= 3:
                raise arbiter_judge.JudgeUnavailable(
                    "provider_unavailable", retryable=False)
            raise arbiter_judge.JudgeUnavailable(
                "authentication_failed", retryable=False)

        def sleep(seconds):
            sleeps.append(seconds)
            sleep_entered.set()
            release_sleep.wait(5)
            now[0] += seconds

        checker = arbiter_judge.make_judge_checker(
            sender=sender, max_transport_attempts=1,
            circuit_failure_threshold=3, circuit_cooldown_s=60.0,
            clock=lambda: now[0], sleep=sleep)
        made = packet()
        for _ in range(3):
            with self.assertRaises(arbiter_judge.JudgeUnavailable):
                checker(made, route={"triggers": ["disagreement"]})
        outcomes = []

        def run():
            try:
                checker(made, route={"triggers": ["disagreement"]})
                outcomes.append("ok")
            except arbiter_judge.JudgeUnavailable as error:
                outcomes.append(error.kind)

        trial = threading.Thread(target=run)
        trial.start()
        self.assertTrue(sleep_entered.wait(5))
        queued = threading.Thread(target=run)
        queued.start()
        release_sleep.set()
        trial.join(5)
        queued.join(5)
        self.assertFalse(trial.is_alive())
        self.assertFalse(queued.is_alive())
        self.assertEqual(sorted(outcomes),
                         ["authentication_failed"] * 2)
        self.assertEqual(state["calls"], 4)
        self.assertEqual(len(sleeps), 1)


class JudgePacingReReviewRepairTest(unittest.TestCase):
    def test_spacing_deadline_proceeds_unspaced(self):
        harness = Harness(
            ["provider_unavailable"] * 3 + ["ok"] * 4,
            pacing_spacing_s=2.0, board_deadline=1061.5)
        kinds = [harness.call_kind() for _ in range(7)]
        self.assertEqual(kinds[3:], ["ok"] * 4)
        self.assertEqual(
            harness.census()["circuit_open_after_budget"], 0)

    def test_retry_after_respects_deadline_and_total_cap(self):
        outcomes = []
        for _ in range(10):
            outcomes.append(arbiter_judge.JudgeUnavailable(
                "rate_limited", retryable=True, retry_after_s=999.0))
            outcomes.append("ok")
        harness = Harness(outcomes, max_transport_attempts=2,
                          board_deadline=1010.0)
        kinds = [harness.call_kind() for _ in range(10)]
        self.assertLessEqual(harness.now[0], 1010.0)
        self.assertLessEqual(
            harness.census()["total_supply_wait_seconds"], 150.0)
        self.assertIn("rate_limited", kinds)

    def test_forged_census_trials_bounded_by_routed(self):
        forged = {"cooldown_waits": 2, "pacing_seconds": 120.0,
                  "retry_after_seconds": 0.0,
                  "total_supply_wait_seconds": 120.0,
                  "half_open_trials": 999,
                  "half_open_successes": 999,
                  "half_open_failures": 0,
                  "circuit_open_after_budget": 0,
                  "spacing_waits": 999, "spacing_seconds": 0.0,
                  "max_cooldown_waits": 2}
        checker = lambda packet, feedback=None, route=None: {}
        checker.judge_pacing_census = lambda: dict(forged)
        result = arb.arbitrate_board([], checker=checker)
        self.assertIsNone(result["judge_pacing_census"])

    def test_malformed_threshold_and_retry_after_degrade(self):
        harness = Harness(
            [arbiter_judge.JudgeUnavailable(
                "rate_limited", retryable=True,
                retry_after_s="soon"), "ok"],
            max_transport_attempts=2,
            circuit_failure_threshold=None)
        self.assertIn(harness.call_kind(),
                      ("ok", "rate_limited", "unavailable"))


class JudgePacingReservationRepairTest(unittest.TestCase):
    def test_retry_then_cooldown_shares_total_cap(self):
        outcomes = []
        for _ in range(6):
            outcomes.append(arbiter_judge.JudgeUnavailable(
                "rate_limited", retryable=True, retry_after_s=25.0))
            outcomes.append("ok")
        outcomes += ["provider_unavailable"] * 4
        harness = Harness(outcomes, max_transport_attempts=2)
        for _ in range(9):
            harness.call_kind()
        self.assertLessEqual(
            harness.census()["total_supply_wait_seconds"], 150.0)

    def test_concurrent_retry_after_reserves_before_sleep(self):
        now = [1000.0]
        entered = []
        release = threading.Event()
        lock = threading.Lock()

        def sender(request):
            with lock:
                entered.append(1)
                count = len(entered)
            if count <= 8:
                raise arbiter_judge.JudgeUnavailable(
                    "rate_limited", retryable=True,
                    retry_after_s=999.0)
            return ok_reply()

        def sleep(seconds):
            release.wait(5)
            with lock:
                now[0] += seconds

        checker = arbiter_judge.make_judge_checker(
            sender=sender, max_transport_attempts=2,
            circuit_failure_threshold=99,
            clock=lambda: now[0], sleep=sleep)
        made = packet()
        threads = [threading.Thread(
            target=lambda: checker(
                made, route={"triggers": ["disagreement"]}))
            for _ in range(8)]
        for thread in threads:
            thread.start()
        release.set()
        for thread in threads:
            thread.join(5)
        census = checker.judge_pacing_census()
        self.assertLessEqual(
            census["total_supply_wait_seconds"], 150.0)

    def test_forged_census_empty_board_all_zero(self):
        forged = {"cooldown_waits": 0, "pacing_seconds": 150.0,
                  "retry_after_seconds": 0.0,
                  "total_supply_wait_seconds": 150.0,
                  "half_open_trials": 0, "half_open_successes": 0,
                  "half_open_failures": 0,
                  "circuit_open_after_budget": 999,
                  "spacing_waits": 999, "spacing_seconds": 1.0,
                  "max_cooldown_waits": 2}
        checker = lambda packet, feedback=None, route=None: {}
        checker.judge_pacing_census = lambda: dict(forged)
        result = arb.arbitrate_board([], checker=checker)
        self.assertIsNone(result["judge_pacing_census"])
