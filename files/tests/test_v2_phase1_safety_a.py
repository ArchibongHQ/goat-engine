#!/usr/bin/env python3
"""GOAT v2 Phase 1 slices 1 to 4 seeded drill tests.

Slice 1 scoring caller, slice 2 fair price arm logging,
slice 3 coverage manifest, slice 4 heartbeat arrival with
one alert per problem per day and rerun once.

Decisions: D15A fair price scored arm nightly, D17A one alert
per problem per day plus healed note, D27A closing coverage
alarm below 0.90, D30A append hash, D34A rerun once.
No stakes, no odds floors, no calibrated claim.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import alert_dedupe
import coverage_manifest
import fair_price_arm
import heartbeat_arrival
import scoring_caller

WAT = timezone(timedelta(hours=1))


def pick(market="Over 2.5", specifier="2.5", outcome="Over"):
    return {"market": market, "specifier": specifier, "outcome": outcome}


class ScoringCallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = os.path.join(self.tmp.name, "2026-12-18")
        os.makedirs(self.run_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, obj):
        with open(os.path.join(self.run_dir, name), "w") as fh:
            json.dump(obj, fh)

    def test_wrong_date_refused_no_artifact(self):
        self.write("manifest.json", {"run_date": "2026-12-17"})
        calls = []
        with self.assertRaises(scoring_caller.ScoringFault):
            scoring_caller.run_scoring(
                "2026-12-18", self.run_dir,
                runner=lambda argv: calls.append(argv) or 0)
        self.assertEqual(calls, [])
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir, "scoring_artifact.json")))

    def test_bad_date_format_refused(self):
        for bad in ("18-12-2026", "2026-13-01", "", None):
            with self.assertRaises(scoring_caller.ScoringFault):
                scoring_caller.run_scoring(bad, self.run_dir,
                                           runner=lambda argv: 0)

    def test_corrupt_manifest_fails_closed(self):
        with open(os.path.join(self.run_dir, "manifest.json"), "w") as fh:
            fh.write("{not json")
        with self.assertRaises(scoring_caller.ScoringFault):
            scoring_caller.run_scoring("2026-12-18", self.run_dir,
                                       runner=lambda argv: 0)

    def test_closing_coverage_alarm_below_d27(self):
        picks = [pick(outcome="Over"), pick(outcome="Under X"),
                 pick(market="BTTS", specifier="", outcome="Yes")]
        closing = [dict(picks[0], closing_odds=1.9)]
        cov = scoring_caller.closing_coverage(picks, closing)
        self.assertEqual(cov["covered"], 1)
        self.assertEqual(cov["total"], 3)
        self.assertTrue(cov["alarm"])
        self.assertEqual(cov["alarm_below_fraction"], 0.90)

    def test_closing_coverage_no_picks_alarms_not_full(self):
        cov = scoring_caller.closing_coverage([], [])
        self.assertTrue(cov["alarm"])
        self.assertIsNone(cov["fraction"])

    def test_identity_needs_market_specifier_outcome(self):
        with self.assertRaises(scoring_caller.ScoringFault):
            scoring_caller.pick_identity({"market": "Over 2.5"})

    def test_unread_ledger_row_fails_and_names_source(self):
        rows = [{"source": "fixtures", "consumer": "board"},
                {"source": "weather_feed"}]
        with self.assertRaises(scoring_caller.ScoringFault) as ctx:
            scoring_caller.check_data_ledger(rows)
        self.assertIn("weather_feed", str(ctx.exception))
        ok = [{"source": "weather_feed", "diagnostics": True}]
        self.assertTrue(scoring_caller.check_data_ledger(ok))

    def test_artifact_written_only_after_runner_success(self):
        self.write("manifest.json", {"run_date": "2026-12-18"})
        picks = [pick()]
        self.write("codes.json", {"date": "2026-12-18", "codes":
                                  {"3 odds": "ABC123"}})
        self.write("verdicts.json", picks)
        self.write("closing_prices.json",
                   [dict(picks[0], closing_odds=1.9)])
        seen = {}

        def runner(argv):
            seen["argv"] = argv
            return 0

        art = scoring_caller.run_scoring("2026-12-18", self.run_dir,
                                         runner=runner)
        self.assertEqual(art["date"], "2026-12-18")
        self.assertEqual(art["closing_coverage"]["fraction"], 1.0)
        self.assertFalse(art["closing_coverage"]["alarm"])
        self.assertIn("2026-12-18", " ".join(seen["argv"]))
        with open(os.path.join(self.run_dir,
                               "scoring_artifact.json")) as fh:
            self.assertEqual(json.load(fh)["date"], "2026-12-18")

    def test_real_verdicts_shape_no_bet_and_duplicate_market(self):
        # Real board shape, 22 Dec 2026: verdicts.json is an object
        # with a verdicts list. No bet rows carry no market or
        # outcome. The same market on two fixtures is two picks,
        # not a duplicate. Closing prices are keyed by eventId
        # with market_id and odds.
        self.write("manifest.json", {"run_date": "2026-12-22"})
        self.write("codes.json", {"date": "2026-12-22", "codes":
                                  {"3 odds": "ABC123"}})
        sel = {"eventId": "sr:match:1", "market": "Home Team Or Over X.5",
               "market_id": "548", "specifier": "total=2.5",
               "outcome": "Yes"}
        sel2 = dict(sel, eventId="sr:match:2")
        no_bet = {"eventId": "sr:match:3", "market": None,
                  "specifier": "", "outcome": None,
                  "no_bet_reason_code": "data_void"}
        self.write("verdicts.json",
                   {"date": "2026-12-22",
                    "verdicts": [sel, sel2, no_bet]})
        self.write("closing_prices.json",
                   {"date": "2026-12-22", "prices": {
                       "sr:match:1": [{"market_id": "548",
                                       "specifier": "total=2.5",
                                       "outcome": "Yes",
                                       "odds": 1.9,
                                       "retrieved_at":
                                           "2026-12-22T10:00:00Z"}]}})
        art = scoring_caller.run_scoring("2026-12-22", self.run_dir,
                                         runner=lambda argv: 0)
        cov = art["closing_coverage"]
        self.assertEqual(cov["total"], 2)
        self.assertEqual(cov["covered"], 1)
        self.assertEqual(cov["fraction"], 0.5)
        self.assertTrue(cov["alarm"])

    def test_runner_failure_writes_no_artifact(self):
        self.write("manifest.json", {"run_date": "2026-12-18"})
        with self.assertRaises(scoring_caller.ScoringFault):
            scoring_caller.run_scoring("2026-12-18", self.run_dir,
                                       runner=lambda argv: 3)
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir, "scoring_artifact.json")))


class FairPriceArmTests(unittest.TestCase):
    def rows(self):
        return [
            {"date": "2026-12-18", **pick(), "pick_outcome": "Over",
             "live_prob": 0.60,
             "model_prob": 0.62, "blend_prob": 0.61,
             "fair_odds": 1.80, "outcome": 1},
            {"date": "2026-12-18", **pick(outcome="Yes", market="BTTS",
                                          specifier=""),
             "pick_outcome": "Yes", "live_prob": 0.55, "model_prob": 0.50, "blend_prob": 0.53,
             "fair_odds": 2.00, "outcome": 0},
            {"date": "2026-12-19", **pick(market="Home Win", specifier="",
                                          outcome="Home"),
             "pick_outcome": "Home", "live_prob": 0.70, "model_prob": 0.68, "blend_prob": 0.69,
             "fair_odds": 1.50, "outcome": None},
        ]

    def test_nightly_brier_all_arms_with_sample_dates(self):
        report = fair_price_arm.nightly_report(self.rows())
        self.assertEqual(report["sample_dates"],
                         ["2026-12-18", "2026-12-18"])
        self.assertEqual(report["pending"], 1)
        for arm in ("live", "model", "blend", "fair_price"):
            self.assertEqual(report["arms"][arm]["n"], 2)
            self.assertIsNotNone(report["arms"][arm]["brier"])
            self.assertIsNotNone(report["arms"][arm]["log_loss"])
        # fair price arm prob is 1 / fair_odds, live scored arm
        self.assertAlmostEqual(
            report["arms"]["fair_price"]["brier"],
            ((1 / 1.8 - 1) ** 2 + (0.5 - 0) ** 2) / 2)

    def test_live_arm_never_mutates_live_picks(self):
        rows = self.rows()
        before = copy.deepcopy(rows)
        logged = fair_price_arm.log_arm_rows(rows)
        self.assertEqual(rows, before)
        self.assertTrue(all(r["live"] for r in logged))
        self.assertTrue(all(r["mode"] == "live_scored_arm" for r in logged))

    def test_bad_prob_and_duplicate_refused(self):
        bad = self.rows()
        bad[0]["live_prob"] = 1.0
        with self.assertRaises(fair_price_arm.FairPriceFault):
            fair_price_arm.nightly_report(bad)
        dup = self.rows() + [self.rows()[0]]
        with self.assertRaises(fair_price_arm.FairPriceFault):
            fair_price_arm.nightly_report(dup)
        bad2 = self.rows()
        bad2[0]["fair_odds"] = 1.0
        with self.assertRaises(fair_price_arm.FairPriceFault):
            fair_price_arm.nightly_report(bad2)

    def test_no_calibrated_or_staking_words_in_report(self):
        text = json.dumps(fair_price_arm.nightly_report(self.rows()))
        for word in ("calibrated", "kelly", "stake", "staking"):
            self.assertNotIn(word, text.lower())


class CoverageManifestTests(unittest.TestCase):
    def now(self):
        return datetime(2026, 12, 19, 6, 0, tzinfo=WAT)

    def sources(self):
        return [
            {"name": "fixtures", "rows": 40, "fixtures_covered": 40,
             "fetched_at": "2026-12-19T05:30:00+01:00"},
            {"name": "weather_feed", "rows": 0, "fixtures_covered": 0,
             "fetched_at": "2026-12-19T05:30:00+01:00",
             "error": "empty response"},
            {"name": "referee_feed", "rows": 10, "fixtures_covered": 10,
             "fetched_at": "2026-12-17T05:30:00+01:00"},
        ]

    def test_dead_source_named_percent_matches_fixtures(self):
        man = coverage_manifest.build_manifest(
            self.sources(), fixtures_total=40, now=self.now(),
            stale_after_hours=12)
        by_name = {s["name"]: s for s in man["sources"]}
        self.assertEqual(by_name["weather_feed"]["status"], "dead")
        self.assertEqual(by_name["referee_feed"]["status"], "stale")
        self.assertEqual(by_name["fixtures"]["status"], "ok")
        self.assertEqual(by_name["fixtures"]["coverage_percent"], 100.0)
        self.assertEqual(by_name["referee_feed"]["coverage_percent"],
                         25.0)
        header = coverage_manifest.render_header(man)
        self.assertIn("weather_feed", header)
        self.assertIn("stale", header.lower())

    def test_fail_closed_inputs(self):
        with self.assertRaises(coverage_manifest.CoverageFault):
            coverage_manifest.build_manifest([], 0, now=self.now())
        over = [dict(self.sources()[0], fixtures_covered=41)]
        with self.assertRaises(coverage_manifest.CoverageFault):
            coverage_manifest.build_manifest(over, 40, now=self.now())
        no_time = [dict(self.sources()[0])]
        del no_time[0]["fetched_at"]
        with self.assertRaises(coverage_manifest.CoverageFault):
            coverage_manifest.build_manifest(no_time, 40, now=self.now())
        dup = self.sources() + [self.sources()[0]]
        with self.assertRaises(coverage_manifest.CoverageFault):
            coverage_manifest.build_manifest(dup, 40, now=self.now())

    def test_validate_recomputes_percent(self):
        man = coverage_manifest.build_manifest(
            self.sources(), 40, now=self.now(), stale_after_hours=12)
        self.assertTrue(coverage_manifest.validate_manifest(man))
        man["sources"][0]["coverage_percent"] = 99.0
        with self.assertRaises(coverage_manifest.CoverageFault):
            coverage_manifest.validate_manifest(man)


class HeartbeatArrivalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = os.path.join(self.tmp.name, "alerts.jsonl")
        self.state = os.path.join(self.tmp.name, "heartbeat_state.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_alert_per_problem_per_day_then_healed_once(self):
        d = alert_dedupe.AlertDedupe(self.store)
        first = d.decide("2026-12-19", "board_missing", "alert")
        self.assertEqual(first["action"], "send")
        d.mark_sent(first["id"], receipt="msg-1")
        again = d.decide("2026-12-19", "board_missing", "alert")
        self.assertEqual(again["action"], "suppress")
        self.assertEqual(again["repeat_count"], 1)
        healed = d.decide("2026-12-19", "board_missing", "healed")
        self.assertEqual(healed["action"], "send")
        healed2 = d.decide("2026-12-19", "board_missing", "healed")
        self.assertEqual(healed2["action"], "suppress")
        next_day = d.decide("2026-12-20", "board_missing", "alert")
        self.assertEqual(next_day["action"], "send")

    def test_alert_not_sent_without_receipt(self):
        d = alert_dedupe.AlertDedupe(self.store)
        first = d.decide("2026-12-19", "board_missing", "alert")
        with self.assertRaises(alert_dedupe.AlertFault):
            d.mark_sent(first["id"], receipt="")
        self.assertFalse(d.is_sent(first["id"]))

    def test_corrupt_store_is_named_fault_not_fresh_start(self):
        with open(self.store, "w") as fh:
            fh.write("{broken\n")
        with self.assertRaises(alert_dedupe.AlertFault):
            alert_dedupe.AlertDedupe(self.store).decide(
                "2026-12-19", "board_missing", "alert")

    def test_missing_board_reruns_once_no_duplicate(self):
        arrivals = []
        reruns = []

        def rerun():
            reruns.append(1)
            arrivals.append({"date": "2026-12-19", "hash": "abc",
                             "verdict": "delivered"})
            return True

        hb = heartbeat_arrival.HeartbeatArrival(self.state, self.store)
        result = hb.check_and_rerun(
            date="2026-12-19", expected_hash="abc",
            arrival=lambda: arrivals[-1] if arrivals else None,
            rerun=rerun)
        self.assertEqual(result["verdict"], "delivered")
        self.assertEqual(result["reruns"], 1)
        self.assertEqual(len(reruns), 1)
        # Second check: already delivered, no second rerun, no duplicate.
        result2 = hb.check_and_rerun(
            date="2026-12-19", expected_hash="abc",
            arrival=lambda: arrivals[-1], rerun=rerun)
        self.assertEqual(result2["reruns"], 0)
        self.assertEqual(len(reruns), 1)

    def test_still_missing_after_one_rerun_alerts_once_no_second(self):
        reruns = []
        hb = heartbeat_arrival.HeartbeatArrival(self.state, self.store)
        result = hb.check_and_rerun(
            date="2026-12-19", expected_hash="abc",
            arrival=lambda: None,
            rerun=lambda: reruns.append(1) or True)
        self.assertEqual(result["verdict"], "missing")
        self.assertEqual(result["reruns"], 1)
        self.assertEqual(result["alert"]["action"], "send")
        result2 = hb.check_and_rerun(
            date="2026-12-19", expected_hash="abc",
            arrival=lambda: None,
            rerun=lambda: reruns.append(1) or True)
        self.assertEqual(result2["reruns"], 0)
        self.assertEqual(len(reruns), 1)
        self.assertEqual(result2["alert"]["action"], "suppress")

    def test_hash_mismatch_is_withheld_not_delivered(self):
        hb = heartbeat_arrival.HeartbeatArrival(self.state, self.store)
        result = hb.check_and_rerun(
            date="2026-12-19", expected_hash="abc",
            arrival=lambda: {"date": "2026-12-19", "hash": "xyz",
                             "verdict": "delivered"},
            rerun=lambda: True)
        self.assertEqual(result["verdict"], "withheld")
        self.assertEqual(result["reruns"], 0)

    def test_attempts_ledger_shows_both_attempts_hash_chained(self):
        hb = heartbeat_arrival.HeartbeatArrival(self.state, self.store)
        hb.check_and_rerun(date="2026-12-19", expected_hash="abc",
                           arrival=lambda: None, rerun=lambda: True)
        records = hb.attempts()
        kinds = [r["kind"] for r in records]
        self.assertIn("check_missing", kinds)
        self.assertIn("rerun", kinds)
        for prev, cur in zip(records, records[1:]):
            self.assertEqual(cur["prev_hash"], prev["hash"])


if __name__ == "__main__":
    unittest.main()
