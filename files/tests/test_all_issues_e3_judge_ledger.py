"""Failing-first regressions for E3 judge ledger (GW appendix).

Per-fixture ledger rows carry identity, kickoff, both engine picks,
route, outcome, attempts, signed final, authority stamp and gate
reason. Counts reconcile from ledger rows, unknown latency and cost are
named unknown and never zero-filled, each degraded cause is named with
no distinct decided increase, and fewer than three distinct decided
fixtures blocks booking by name.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import judge_ledger as jl


def record(event="sr:1", **over):
    row = {
        "event_id": event,
        "decision_cohort": "judge",
        "judge_route": "gemini_testing",
        "judge_route_attempted": "gemini_testing",
        "judge_provider": "gemini_testing",
        "judge_model": "gemini-3.5-flash",
        "judge_degraded": False,
        "judge_error_kind": None,
        "judge_fallback_cause": None,
        "judge_verdict": "A_stands",
        "judge_reason": "premises stand",
        "judge_model_decided": True,
        "judge_attempts": 1,
        "judge_latency_ms": 12.5,
        "judge_cost": None,
    }
    row.update(over)
    return row


def fixture(event="sr:1", rec=None, kickoff=1700000000, **over):
    row = {
        "event_id": event,
        "kickoff_ts": kickoff,
        "goat_card": {"leg": {"market_name": "1X2", "specifier": "",
                              "outcome": "Home"}},
        "oracle_card": {"leg": {"market_name": "1X2", "specifier": "",
                                "outcome": "Draw"}},
        "final_pick": {"market": "1X2", "specifier": "",
                       "outcome": "Home", "chosen_engine": "goat",
                       "odds": 1.9, "probability": 0.6},
        "record": rec if rec is not None else record(event),
    }
    row.update(over)
    return row


def result(fixtures, booking_allowed=True):
    return {
        "booking_allowed": booking_allowed,
        "withheld": not booking_allowed,
        "judge_gate": {"ok": booking_allowed,
                       "reasons": [] if booking_allowed else
                       ["minimum_three_distinct_decided"]},
        "judge_booking_authority": {
            "booking_allowed": booking_allowed,
            "reason": "test authority",
        },
        "fixtures": fixtures,
    }


class LedgerShapeAndRecountTests(unittest.TestCase):
    def test_three_distinct_decided_rows_reconcile_and_pass_minimum(self):
        res = result([fixture("sr:%d" % i) for i in (1, 2, 3)])
        doc = jl.build_ledger(res, generation_id="2026-12-31-main-000001-aaaa")
        self.assertEqual(len(doc["rows"]), 3)
        row = doc["rows"][0]
        for key in ("event_id", "kickoff", "goat_pick", "oracle_pick",
                    "route", "outcome", "attempts", "signed_final",
                    "authority_stamp", "gate_reason", "degraded",
                    "latency_ms", "cost", "route_family",
                    "model_decided"):
            self.assertIn(key, row)
        self.assertEqual(row["event_id"], "sr:1")
        self.assertEqual(row["kickoff"], 1700000000)
        self.assertEqual(row["goat_pick"]["outcome"], "Home")
        self.assertEqual(row["oracle_pick"]["outcome"], "Draw")
        self.assertEqual(row["signed_final"]["chosen_engine"], "goat")
        self.assertEqual(row["route"], "gemini_testing")
        self.assertEqual(row["outcome"], "A_stands")
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["latency_ms"], 12.5)
        self.assertEqual(row["cost"], "unknown")
        self.assertEqual(doc["summary"]["distinct_decided_fixtures"], 3)
        self.assertEqual(doc["summary"]["model_decided"], 3)
        self.assertEqual(doc["summary"]["primary_decided"], 3)
        self.assertEqual(doc["summary"]["fallback_decided"], 0)
        self.assertEqual(doc["summary"]["minimum_required"], 3)
        self.assertTrue(doc["summary"]["minimum_three_met"])
        self.assertEqual(doc["booking_blocked_reasons"], [])
        check = jl.recount_ledger(doc)
        self.assertTrue(check["ok"], check["mismatches"])

    def test_two_distinct_warns_by_named_minimum(self):
        res = result([
            fixture("sr:1"),
            fixture("sr:2"),
            fixture("sr:3", rec=record(
                "sr:3", decision_cohort="no_trigger",
                judge_route="deterministic_fast_path",
                judge_model_decided=False, judge_verdict=None)),
        ], booking_allowed=False)
        doc = jl.build_ledger(res)
        self.assertEqual(doc["summary"]["distinct_decided_fixtures"], 2)
        self.assertFalse(doc["summary"]["minimum_three_met"])
        self.assertIn("minimum_three_distinct_decided",
                      doc["booking_warnings"])
        self.assertNotIn("minimum_three_distinct_decided",
                         doc["booking_blocked_reasons"])
        self.assertEqual(doc["summary"]["minimum_required"], 3)
        self.assertEqual(doc["summary"]["minimum_source"], jl.MINIMUM_SOURCE)

    def test_production_rows_carry_wat_buffer_identity_signing_and_retry(self):
        rec = record("sr:1", judge_fallback_cause="timeout",
                     judge_error_kind="timeout")
        res = result([fixture("sr:1", rec=rec),
                      fixture("sr:2"), fixture("sr:3")])
        res["buffer_exclusions"] = [{"event_id": "sr:2"}]
        res["buffer_excluded_event_ids"] = ["sr:2"]
        doc = jl.build_ledger(res)
        row = doc["rows"][0]
        self.assertEqual(row["kickoff_wat"], "2023-11-14T23:13:20+01:00")
        self.assertEqual(row["buffer_state"], "clear")
        self.assertEqual(row["goat_pick"]["engine"], "goat")
        self.assertEqual(row["oracle_pick"]["engine"], "oracle")
        self.assertEqual(row["signing_route"], row["route"])
        self.assertEqual(row["retry_cause"], "timeout")
        self.assertEqual(doc["rows"][1]["buffer_state"], "buffer_excluded")
        rec_no_cause = record("sr:3", judge_fallback_cause=None,
                              judge_error_kind=None)
        res2 = result([fixture("sr:3", rec=rec_no_cause)],
                      booking_allowed=False)
        doc2 = jl.build_ledger(res2)
        self.assertEqual(doc2["rows"][0]["buffer_state"], "unknown")
        self.assertIsNone(doc2["rows"][0]["retry_cause"])
        self.assertTrue(jl.recount_ledger(doc)["ok"])
        self.assertTrue(jl.recount_ledger(doc2)["ok"])
        for field in ("kickoff_wat", "buffer_state", "signing_route",
                      "retry_cause"):
            self.assertIn(field, jl.REQUIRED_ROW_FIELDS)

    def test_primary_and_fallback_decided_counted_separately(self):
        res = result([
            fixture("sr:1"),
            fixture("sr:2"),
            fixture("sr:3", rec=record(
                "sr:3", judge_route="kimi_judge",
                judge_route_attempted="kimi_judge")),
        ])
        doc = jl.build_ledger(res)
        self.assertEqual(doc["summary"]["distinct_decided_fixtures"], 3)
        self.assertEqual(doc["summary"]["primary_decided"], 2)
        self.assertEqual(doc["summary"]["fallback_decided"], 1)
        self.assertEqual(doc["rows"][2]["route_family"], "fallback")
        self.assertEqual(doc["rows"][0]["route_family"], "primary")


class FaultInjectionTests(unittest.TestCase):
    CASES = (
        ("circuit_open", 1, None),
        ("timeout", 1, None),
        ("rate_limited", 2, None),
        ("invalid_twice", 2, "malformed_response"),
    )

    def test_each_degraded_cause_named_with_no_distinct_increase(self):
        for label, attempts, error_kind in self.CASES:
            with self.subTest(cause=label):
                cause = error_kind or label
                degraded_rec = record(
                    "sr:3", decision_cohort="deterministic_fallback_degraded",
                    judge_route="deterministic_fallback",
                    judge_route_attempted="gemini_testing",
                    judge_degraded=True, judge_verdict=None,
                    judge_model_decided=False, judge_error_kind=cause,
                    judge_fallback_cause=cause, judge_attempts=attempts,
                    judge_latency_ms=0.0 if label == "circuit_open" else 9.0)
                res = result([fixture("sr:1"), fixture("sr:2"),
                              fixture("sr:3", rec=degraded_rec)],
                             booking_allowed=False)
                doc = jl.build_ledger(res)
                row = doc["rows"][2]
                self.assertTrue(row["degraded"])
                self.assertEqual(row["degraded_cause"], cause)
                self.assertFalse(row["model_decided"])
                self.assertEqual(row["gate_reason"], cause)
                self.assertEqual(row["attempts"], attempts)
                self.assertEqual(row["route_family"], "fallback")
                self.assertEqual(doc["summary"]["distinct_decided_fixtures"], 2)
                self.assertEqual(doc["summary"]["degraded"], 1)
                self.assertEqual(doc["summary"]["degraded_causes"][cause], 1)
                self.assertIn("minimum_three_distinct_decided",
                              doc["booking_warnings"])
                self.assertTrue(jl.recount_ledger(doc)["ok"])

    def test_unknown_latency_and_cost_are_named_unknown_never_zero(self):
        res = result([fixture("sr:1", rec=record(
            "sr:1", judge_latency_ms=None, judge_cost=None))])
        doc = jl.build_ledger(res)
        row = doc["rows"][0]
        self.assertEqual(row["latency_ms"], "unknown")
        self.assertEqual(row["cost"], "unknown")
        self.assertNotEqual(row["cost"], 0)
        self.assertNotEqual(row["latency_ms"], 0)

    def test_recount_detects_tampered_summary(self):
        doc = jl.build_ledger(result([fixture("sr:%d" % i) for i in (1, 2, 3)]))
        tampered = copy.deepcopy(doc)
        tampered["summary"]["distinct_decided_fixtures"] = 99
        check = jl.recount_ledger(tampered)
        self.assertFalse(check["ok"])
        self.assertIn("distinct_decided_fixtures", check["mismatches"])


class LedgerWriteTests(unittest.TestCase):
    def test_write_sidecar_and_producer_name_registered(self):
        import arbiter_producer
        self.assertIn("judge_ledger", arbiter_producer.run_names())
        with tempfile.TemporaryDirectory() as tmp:
            res = result([fixture("sr:%d" % i) for i in (1, 2, 3)])
            doc = jl.write_ledger(tmp, res,
                                  generation_id="2026-12-31-main-1-aaaa")
            path = os.path.join(tmp, "judge_ledger.json")
            self.assertTrue(os.path.isfile(path))
            with open(path, encoding="utf-8") as fh:
                on_disk = json.load(fh)
            self.assertEqual(on_disk, doc)
            self.assertTrue(jl.recount_ledger(on_disk)["ok"])
            early = jl.write_ledger(tmp, res, early=True)
            self.assertTrue(os.path.isfile(
                os.path.join(tmp, "early_judge_ledger.json")))
            self.assertEqual(early["schema"], jl.SCHEMA)


if __name__ == "__main__":
    unittest.main()
