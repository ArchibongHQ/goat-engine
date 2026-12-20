"""Phase 6 (story-first rebuild, 10 Dec 2026) — LLM check scaffolding.

Design + scaffolding ONLY: the step, the short list, the advisory
application, the record fields, the board line, and the time-limit
mechanism — with a FAKE LLM, never a real call. No live LLM call is
wired anywhere in this repo yet (see files/llm_check.py and
docs/phase6-llm-check-design.md).

Flag: GOAT_PHASE6_LLM_CHECK, default OFF. Every test below runs in
both flag states where the behaviour must differ, and asserts the
flag-OFF behaviour is identical to the pre-Phase-6 code.

Proof bar (plan §8, adapted to scaffolding — the real-LLM tests
cannot run until Peter confirms the LLM and the connection):
(a) fake LLM recommends a modify with verifiable facts -> the engine
    takes it, change + facts recorded;
(b) fake LLM recommends a modify with unverifiable facts -> the engine
    keeps its pick, decline recorded;
(c) LLM unavailable -> the run completes, board records
    "LLM check did not run";
(d) slow fake LLM -> the time limit fires and the run is not stalled.

Run:  python3 -m unittest tests.test_phase6_llm_check -v   (from files/)
"""
import copy
import json
import os
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import llm_check as lc
import build_report as br


def _verdict(event_id="sr:match:1", market="1X2", outcome="Home",
             odds=1.82, value_edge=18.9, confidence=70.0,
             verdict="SELECTION"):
    """One board verdict in the recorded shape (numbers native in
    memory; the module also accepts the JSON string form)."""
    return {
        "eventId": event_id, "home": "Home FC", "away": "Away FC",
        "league": "Test League", "kickoff_wat": "2026-12-10 18:45",
        "market": market, "outcome": outcome, "specifier": "",
        "odds": odds, "value_edge": value_edge, "confidence": confidence,
        "implied_prob": 51.3, "raw_prob": 81.2,
        "p_win": 0.572, "p_draw": 0.258, "previews_found": 10,
        "thin_data": False,
        "rationale": "Home FC v Away FC. Model rates the home win "
                     "57.2% vs margin-removed implied 43.7%.",
        "evaluated_families": {"1x2": {"combined_score": 53.0},
                               "double_chance": {"combined_score": 41.0}},
        "verdict": verdict,
    }


def _story(event_id="sr:match:1"):
    """One story verdict for the fixture (story_verdicts.json shape)."""
    return {"eventId": event_id, "story": "HOME_WIN",
            "mu_home": 2.0, "mu_away": 1.2, "mu_total": 3.2,
            "mu_corners": 9.5,
            "selection": {"market": "1X2", "outcome": "Home",
                          "odds": 1.82, "final_p": 0.57}}


def _candidates():
    """The engine's own priced pool for the fixture: the markets the
    engine priced, with the engine's own numbers. The LLM never
    supplies these."""
    return [
        {"market": "1X2", "outcome": "Home", "odds": 1.82,
         "value_edge": 18.9, "confidence": 70.0, "raw_prob": 81.2,
         "implied_prob": 51.3},
        {"market": "Double Chance", "outcome": "Home or Draw",
         "odds": 1.25, "value_edge": 12.4, "confidence": 66.0,
         "raw_prob": 88.0, "implied_prob": 74.0},
    ]


class _FakeAdvisors:
    """Fake LLM advisors. Each takes (payload, timeout_s) and returns
    a recommendation dict — or misbehaves, as named."""

    @staticmethod
    def keep(payload, timeout_s):
        return {"verdict": "keep", "facts": []}

    @staticmethod
    def modify_verifiable(payload, timeout_s):
        # Facts the engine can verify: value_edge 18.9 and mu_total
        # 3.2 are the engine's own numbers for this pick.
        return {"verdict": "modify", "market": "Double Chance",
                "outcome": "Home or Draw",
                "facts": [
                    {"claim": "calibrated edge is 18.9 points",
                     "field": "value_edge", "value": 18.9},
                    {"claim": "central total goals is 3.2",
                     "field": "mu_total", "value": 3.2}]}

    @staticmethod
    def modify_unverifiable(payload, timeout_s):
        # The edge fact is wrong (engine says 18.9) and the field
        # does not exist in the engine's evidence at all.
        return {"verdict": "modify", "market": "Double Chance",
                "outcome": "Home or Draw",
                "facts": [
                    {"claim": "calibrated edge is 4.0 points",
                     "field": "value_edge", "value": 4.0},
                    {"claim": "pressing intensity is high",
                     "field": "ppda", "value": 8.1}]}

    @staticmethod
    def modify_unknown_market(payload, timeout_s):
        return {"verdict": "modify", "market": "Corners Over 9.5",
                "outcome": "Yes",
                "facts": [
                    {"claim": "calibrated edge is 18.9 points",
                     "field": "value_edge", "value": 18.9}]}

    @staticmethod
    def unavailable(payload, timeout_s):
        raise ConnectionError("simulated LLM outage")

    @staticmethod
    def slow(payload, timeout_s):
        # Event.wait, not time.sleep: earlier suite files assign
        # module.time.sleep = lambda s: None, mutating stdlib time
        # process-wide; the fake must really block regardless.
        threading.Event().wait(0.6)
        return {"verdict": "keep", "facts": []}

    @staticmethod
    def unusable(payload, timeout_s):
        return {"verdict": "maybe", "market": "1X2"}


class Phase6FlagTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop("GOAT_PHASE6_LLM_CHECK", None)
        self._saved_timeout = os.environ.pop(
            "GOAT_PHASE6_LLM_TIMEOUT_S", None)
        self._saved_budget = os.environ.pop(
            "GOAT_PHASE6_LLM_BUDGET_S", None)

    def tearDown(self):
        for name, saved in (
                ("GOAT_PHASE6_LLM_CHECK", self._saved),
                ("GOAT_PHASE6_LLM_TIMEOUT_S", self._saved_timeout),
                ("GOAT_PHASE6_LLM_BUDGET_S", self._saved_budget)):
            if saved is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = saved

    def test_flag_default_off(self):
        self.assertFalse(lc.phase6_llm_check())

    def test_flag_on_values(self):
        for val in ("1", "true", "yes", "TRUE", "Yes"):
            os.environ["GOAT_PHASE6_LLM_CHECK"] = val
            self.assertTrue(lc.phase6_llm_check())

    def test_flag_off_values(self):
        for val in ("0", "false", "no", ""):
            os.environ["GOAT_PHASE6_LLM_CHECK"] = val
            self.assertFalse(lc.phase6_llm_check())

    def test_timeout_defaults(self):
        self.assertEqual(lc.per_call_timeout_s(),
                         lc.DEFAULT_PER_CALL_TIMEOUT_S)
        self.assertEqual(lc.total_budget_s(),
                         lc.DEFAULT_TOTAL_BUDGET_S)

    def test_timeout_env_parsing(self):
        os.environ["GOAT_PHASE6_LLM_TIMEOUT_S"] = "5"
        os.environ["GOAT_PHASE6_LLM_BUDGET_S"] = "120"
        self.assertEqual(lc.per_call_timeout_s(), 5.0)
        self.assertEqual(lc.total_budget_s(), 120.0)
        os.environ["GOAT_PHASE6_LLM_TIMEOUT_S"] = "not-a-number"
        os.environ["GOAT_PHASE6_LLM_BUDGET_S"] = "-3"
        self.assertEqual(lc.per_call_timeout_s(),
                         lc.DEFAULT_PER_CALL_TIMEOUT_S)
        self.assertEqual(lc.total_budget_s(),
                         lc.DEFAULT_TOTAL_BUDGET_S)


class ShortListTests(unittest.TestCase):
    def test_gated_selection_is_short_listed(self):
        self.assertEqual(len(lc.select_short_list([_verdict()])), 1)

    def test_no_bet_is_not_short_listed(self):
        v = _verdict(verdict="NO_BET")
        self.assertEqual(lc.select_short_list([v]), [])

    def test_zero_or_negative_edge_is_not_short_listed(self):
        self.assertEqual(
            lc.select_short_list([_verdict(value_edge=0.0)]), [])
        self.assertEqual(
            lc.select_short_list([_verdict(value_edge=-2.5)]), [])

    def test_string_edge_from_json_round_trip(self):
        v = _verdict()
        v["value_edge"] = "18.9"
        self.assertEqual(len(lc.select_short_list([v])), 1)
        v["value_edge"] = "-1.0"
        self.assertEqual(lc.select_short_list([v]), [])

    def test_order_preserved(self):
        vs = [_verdict(event_id="sr:match:%d" % i) for i in range(3)]
        self.assertEqual(
            [v["eventId"] for v in lc.select_short_list(vs)],
            ["sr:match:0", "sr:match:1", "sr:match:2"])


class FlagOffTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop("GOAT_PHASE6_LLM_CHECK", None)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("GOAT_PHASE6_LLM_CHECK", None)
        else:
            os.environ["GOAT_PHASE6_LLM_CHECK"] = self._saved

    def test_flag_off_leaves_verdicts_byte_identical(self):
        # The byte-identical bar: with the flag OFF the step must not
        # add, remove or change a single field — even when an advisor
        # is passed in (it must never be called).
        vs = [_verdict(), _verdict(event_id="sr:match:2", value_edge=-1.0),
              _verdict(event_id="sr:match:3", verdict="NO_BET")]
        before = copy.deepcopy(vs)
        calls = []
        summary = lc.run_llm_checks(
            vs, story_verdicts={"sr:match:1": _story()},
            advisor=lambda p, t: calls.append(p) or {"verdict": "keep"})
        self.assertFalse(summary["flag_on"])
        self.assertEqual(summary["short_listed"], 0)
        self.assertEqual(vs, before)
        self.assertEqual(calls, [])
        self.assertTrue(all("llm_check" not in v for v in vs))

    def test_flag_off_summary_counts_zero(self):
        summary = lc.run_llm_checks([_verdict()])
        self.assertEqual(summary, {
            "flag_on": False, "short_listed": 0, "ran": 0, "taken": 0,
            "declined": 0, "not_run": 0, "timed_out": 0,
            "unavailable": 0, "unusable": 0,
            "per_call_timeout_s": lc.DEFAULT_PER_CALL_TIMEOUT_S,
            "total_budget_s": lc.DEFAULT_TOTAL_BUDGET_S,
            "elapsed_s": summary["elapsed_s"]})
        self.assertLess(summary["elapsed_s"], 1.0)


class AdvisoryTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop("GOAT_PHASE6_LLM_CHECK", None)
        os.environ["GOAT_PHASE6_LLM_CHECK"] = "1"

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("GOAT_PHASE6_LLM_CHECK", None)
        else:
            os.environ["GOAT_PHASE6_LLM_CHECK"] = self._saved

    def _run(self, verdicts, advisor, **kw):
        return lc.run_llm_checks(
            verdicts, story_verdicts={"sr:match:1": _story()},
            advisor=advisor, candidates_by_event={"sr:match:1": _candidates()},
            **kw)

    def test_no_advisor_records_did_not_run(self):
        # (c) shape, without an advisor at all: the run completes and
        # the board records "LLM check did not run" for the pick.
        vs = [_verdict(), _verdict(event_id="sr:match:2", value_edge=-1.0)]
        summary = lc.run_llm_checks(
            vs, story_verdicts={"sr:match:1": _story()}, advisor=None)
        self.assertEqual(summary["short_listed"], 1)
        self.assertEqual(summary["not_run"], 1)
        rec = vs[0]["llm_check"]
        self.assertEqual(rec["status"], "not_run")
        self.assertIn("not configured", rec["reason"])
        self.assertIsNone(rec["taken"])
        self.assertNotIn("llm_check", vs[1])  # ungated pick untouched
        self.assertEqual(br.render_llm_check_line(vs[0]),
                         "<p class='llm-check-line'>LLM check did not run "
                         "(LLM check is not configured (no approved "
                         "connection))</p>")

    def test_keep_is_taken_and_pick_unchanged(self):
        vs = [_verdict()]
        summary = self._run(vs, _FakeAdvisors.keep)
        self.assertEqual(summary["ran"], 1)
        self.assertEqual(summary["taken"], 1)
        rec = vs[0]["llm_check"]
        self.assertEqual(rec["status"], "ran")
        self.assertEqual(rec["recommendation"], "keep")
        self.assertTrue(rec["taken"])
        self.assertEqual(rec["action"], "kept")
        self.assertEqual(vs[0]["market"], "1X2")
        self.assertEqual(br.render_llm_check_line(vs[0]),
                         "<p class='llm-check-line'>LLM check: keep</p>")

    def test_modify_verifiable_facts_is_taken(self):
        # (a) proof: verifiable facts + a market the engine priced ->
        # the engine takes it, with the change + the facts recorded.
        # The new odds/edge come from the ENGINE's candidate, never
        # from the LLM.
        vs = [_verdict()]
        summary = self._run(vs, _FakeAdvisors.modify_verifiable)
        self.assertEqual(summary["ran"], 1)
        self.assertEqual(summary["taken"], 1)
        self.assertEqual(summary["declined"], 0)
        self.assertEqual(vs[0]["market"], "Double Chance")
        self.assertEqual(vs[0]["outcome"], "Home or Draw")
        self.assertEqual(vs[0]["odds"], 1.25)
        self.assertEqual(vs[0]["value_edge"], 12.4)
        self.assertEqual(vs[0]["confidence"], 66.0)
        rec = vs[0]["llm_check"]
        self.assertEqual(rec["status"], "ran")
        self.assertEqual(rec["recommendation"], "modify")
        self.assertTrue(rec["taken"])
        self.assertEqual(rec["action"], "modified")
        self.assertTrue(rec["facts_verified"])
        self.assertEqual(len(rec["facts"]), 2)
        self.assertEqual(rec["changed_from"],
                         {"market": "1X2", "outcome": "Home",
                          "market_id": None, "specifier": "",
                          "odds": 1.82, "value_edge": 18.9,
                          "confidence": 70.0, "raw_prob": 81.2,
                          "implied_prob": 51.3})
        line = br.render_llm_check_line(vs[0])
        # Test-change-reason: board renders plain selections, never
        # AGREE/MODIFY/REJECT labels (standing rule); the internal
        # recommendation stays "modify", the rendered line says
        # "change to". Pin both halves so the label cannot return.
        self.assertIn("change to Double Chance Home or Draw", line)
        self.assertNotIn("modify", line.lower())
        self.assertIn("taken", line)

    def test_modify_unverifiable_facts_is_declined(self):
        # (b) proof: the facts do not check out -> the engine keeps
        # its pick and records the decline and why.
        vs = [_verdict()]
        summary = self._run(vs, _FakeAdvisors.modify_unverifiable)
        self.assertEqual(summary["ran"], 1)
        self.assertEqual(summary["taken"], 0)
        self.assertEqual(summary["declined"], 1)
        self.assertEqual(vs[0]["market"], "1X2")
        self.assertEqual(vs[0]["outcome"], "Home")
        self.assertEqual(vs[0]["odds"], 1.82)
        rec = vs[0]["llm_check"]
        self.assertEqual(rec["status"], "ran")
        self.assertFalse(rec["taken"])
        self.assertEqual(rec["action"], "kept")
        self.assertFalse(rec["facts_verified"])
        self.assertEqual(len(rec["unverifiable_facts"]), 2)
        self.assertIn("value_edge", rec["decline_reason"])
        self.assertIn("ppda", rec["decline_reason"])
        line = br.render_llm_check_line(vs[0])
        self.assertIn("declined", line)
        self.assertIn("not verifiable", line)

    def test_modify_unknown_market_is_declined(self):
        # The facts verify, but the market was never priced by the
        # engine -> the LLM cannot invent it. Decline, pick unchanged.
        vs = [_verdict()]
        summary = self._run(vs, _FakeAdvisors.modify_unknown_market)
        self.assertEqual(summary["declined"], 1)
        self.assertEqual(vs[0]["market"], "1X2")
        rec = vs[0]["llm_check"]
        self.assertFalse(rec["taken"])
        self.assertIn("not in the engine's priced pool",
                      rec["decline_reason"])

    def test_modify_without_priced_pool_is_declined(self):
        # The merge hook today passes no candidates: a modify is
        # declined (not taken on trust) until the follow-up wires
        # the priced pool in.
        vs = [_verdict()]
        summary = lc.run_llm_checks(
            vs, story_verdicts={"sr:match:1": _story()},
            advisor=_FakeAdvisors.modify_verifiable,
            candidates_by_event=None)
        self.assertEqual(summary["declined"], 1)
        self.assertEqual(vs[0]["market"], "1X2")
        self.assertIn("no priced pool supplied",
                      vs[0]["llm_check"]["decline_reason"])

    def test_unavailable_llm_completes_and_records_did_not_run(self):
        # (c) proof: the advisor raises -> the run completes, the
        # pick stands, the board records "LLM check did not run".
        vs = [_verdict(), _verdict(event_id="sr:match:2")]
        summary = lc.run_llm_checks(
            vs, story_verdicts={"sr:match:1": _story()},
            advisor=_FakeAdvisors.unavailable,
            candidates_by_event={"sr:match:1": _candidates()})
        self.assertEqual(summary["unavailable"], 2)
        self.assertEqual(summary["ran"], 0)
        for v in vs:
            rec = v["llm_check"]
            self.assertEqual(rec["status"], "unavailable")
            self.assertIn("ConnectionError", rec["reason"])
            self.assertEqual(v["market"], "1X2")  # pick stands
            line = br.render_llm_check_line(v)
            self.assertIn(lc.NOT_RUN_TEXT, line)
            self.assertIn("ConnectionError", line)

    def test_slow_llm_times_out_and_run_is_not_stalled(self):
        # (d) proof: the fake LLM sleeps 0.6s per call with a 0.05s
        # limit -> the limit fires on every pick and the whole step
        # finishes in well under a second.
        vs = [_verdict(), _verdict(event_id="sr:match:2")]
        started = time.monotonic()
        summary = lc.run_llm_checks(
            vs, story_verdicts={"sr:match:1": _story()},
            advisor=_FakeAdvisors.slow,
            candidates_by_event={"sr:match:1": _candidates()},
            per_call_timeout_s=0.05, total_budget_s=60.0)
        elapsed = time.monotonic() - started
        self.assertEqual(summary["timed_out"], 2)
        self.assertEqual(summary["ran"], 0)
        # Margin for loaded CI runners: the timed_out counts above
        # are the proof; this bound only shows the run is not stalled
        # behind the 0.6s-per-call fake.
        self.assertLess(elapsed, 3.0)
        for v in vs:
            self.assertEqual(v["llm_check"]["status"], "timed_out")
            self.assertEqual(v["market"], "1X2")
            self.assertIn(lc.NOT_RUN_TEXT,
                          br.render_llm_check_line(v))

    def test_unusable_recommendation_is_recorded_not_taken(self):
        vs = [_verdict()]
        summary = self._run(vs, _FakeAdvisors.unusable)
        self.assertEqual(summary["unusable"], 1)
        self.assertEqual(summary["ran"], 0)
        rec = vs[0]["llm_check"]
        self.assertEqual(rec["status"], "unusable")
        self.assertIn("not keep or modify", rec["reason"])
        self.assertEqual(vs[0]["market"], "1X2")
        self.assertIn(lc.NOT_RUN_TEXT, br.render_llm_check_line(vs[0]))

    def test_total_budget_exhausted_marks_rest_did_not_run(self):
        vs = [_verdict(event_id="sr:match:%d" % i) for i in range(3)]
        summary = lc.run_llm_checks(
            vs, story_verdicts={}, advisor=_FakeAdvisors.keep,
            per_call_timeout_s=5.0, total_budget_s=0.0)
        self.assertEqual(summary["not_run"], 3)
        self.assertEqual(summary["ran"], 0)
        for v in vs:
            self.assertEqual(v["llm_check"]["status"], "not_run")
            self.assertIn("budget exhausted", v["llm_check"]["reason"])

    def test_advisor_receives_the_per_call_timeout(self):
        seen = {}

        def advisor(payload, timeout_s):
            seen["timeout_s"] = timeout_s
            return {"verdict": "keep", "facts": []}

        self._run([_verdict()], advisor, per_call_timeout_s=7.5)
        self.assertEqual(seen["timeout_s"], 7.5)

    def test_advisor_receives_one_pick_at_a_time(self):
        seen = []

        def advisor(payload, timeout_s):
            seen.append(payload)
            return {"verdict": "keep", "facts": []}

        vs = [_verdict(), _verdict(event_id="sr:match:2")]
        self._run(vs, advisor)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0]["eventId"], "sr:match:1")
        self.assertEqual(seen[1]["eventId"], "sr:match:2")
        self.assertEqual(seen[0]["market"], "1X2")
        self.assertEqual(seen[0]["story"], "HOME_WIN")
        self.assertEqual(seen[0]["mu_total"], 3.2)
        self.assertEqual(seen[0]["value_edge"], 18.9)
        self.assertIn("1x2", seen[0]["data_sources"]["evaluated_families"])

    def test_record_is_json_safe(self):
        vs = [_verdict()]
        self._run(vs, _FakeAdvisors.modify_verifiable)
        dumped = json.dumps(vs[0]["llm_check"])
        self.assertEqual(json.loads(dumped), vs[0]["llm_check"])


class FactVerificationTests(unittest.TestCase):
    def test_numeric_fact_within_tolerance_verifies(self):
        ev = {"value_edge": 18.9, "mu_total": 3.2}
        self.assertTrue(lc.default_verify_fact(
            {"claim": "edge 18.9", "field": "value_edge", "value": 18.9}, ev))
        self.assertTrue(lc.default_verify_fact(
            {"claim": "edge ~18.93", "field": "value_edge", "value": 18.93},
            ev))
        self.assertFalse(lc.default_verify_fact(
            {"claim": "edge 19.5", "field": "value_edge", "value": 19.5}, ev))

    def test_string_fact_matches_case_insensitively(self):
        ev = {"story": "HOME_WIN"}
        self.assertTrue(lc.default_verify_fact(
            {"claim": "story home win", "field": "story", "value": "home_win"},
            ev))
        self.assertFalse(lc.default_verify_fact(
            {"claim": "story draw", "field": "story", "value": "DRAW"}, ev))

    def test_unknown_field_or_malformed_fact_never_verifies(self):
        ev = {"value_edge": 18.9}
        self.assertFalse(lc.default_verify_fact(
            {"claim": "ppda 8.1", "field": "ppda", "value": 8.1}, ev))
        self.assertFalse(lc.default_verify_fact(
            {"claim": "no field"}, ev))
        self.assertFalse(lc.default_verify_fact("not a dict", ev))
        self.assertFalse(lc.default_verify_fact(
            {"claim": "x", "field": "value_edge", "value": True}, ev))


class PayloadTests(unittest.TestCase):
    def test_payload_without_story_marks_fields_not_available(self):
        payload = lc.build_llm_check_input(_verdict(), None)
        self.assertEqual(payload["story"], "not available")
        self.assertIsNone(payload["mu_total"])
        self.assertEqual(payload["market"], "1X2")
        self.assertEqual(payload["odds"], 1.82)

    def test_payload_is_json_safe(self):
        payload = lc.build_llm_check_input(_verdict(), _story())
        self.assertEqual(json.loads(json.dumps(payload)), payload)


class RenderTests(unittest.TestCase):
    def test_no_record_renders_nothing(self):
        # Flag OFF / old boards: no line at all — byte-identical board.
        self.assertEqual(br.render_llm_check_line(_verdict()), "")
        self.assertEqual(br.render_llm_check_line({}), "")

    def test_unknown_status_renders_nothing(self):
        v = _verdict()
        v["llm_check"] = {"status": "something-else"}
        self.assertEqual(br.render_llm_check_line(v), "")

    def test_modify_taken_line(self):
        v = _verdict()
        v["llm_check"] = {
            "status": "ran", "recommendation": "modify",
            "recommended_market": "Double Chance",
            "recommended_outcome": "Home or Draw",
            "taken": True, "action": "modified"}
        line = br.render_llm_check_line(v)
        # Test-change-reason: as above, plain "change to" on the
        # board, no MODIFY label.
        self.assertIn("change to Double Chance Home or Draw", line)
        self.assertNotIn("modify", line.lower())
        self.assertIn("taken", line)


if __name__ == "__main__":
    unittest.main()
