"""Failing-first regressions for inventory A (appendix GP).

Producer odds freshness preflight, driver step order, Best 40 generic
leg proof shape, identity guard and provisional slips protection.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_FILES = os.path.dirname(HERE)
if REPO_FILES not in sys.path:
    sys.path.insert(0, REPO_FILES)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import arbiter_producer
import arbiter_producers
import oracle_adapter
import slip_builder

WAT = arbiter_producer.WAT
DATE = "2026-12-31"


def _selection_row(event_id="sr:match:1", age=12.0, repriced=False,
                   market="Over/Under", specifier="total=1.5",
                   outcome="Over 1.5", odds=1.40):
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    row = {
        "eventId": event_id, "home": "Home FC", "away": "Away FC",
        "league": "Premier League", "level": "Senior",
        "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
        "market": market, "specifier": specifier, "outcome": outcome,
        "odds": odds, "confidence": 72.0, "raw_prob": 72,
        "implied_prob": 64.0, "combined_score": 60.0,
        "value_edge": 8.0, "ev_value": 0.8, "lb_ev": 0.05,
        "thin_data": False, "slip_eligible": True,
        "gate_labels": ["clean"], "data_score_published": 65,
        "odds_retrieved_at": "2026-12-30T21:12:00+00:00",
        "odds_age_hours": age,
        "evaluated_families": {
            "totals": {"best_line": {
                "market": market, "specifier": specifier,
                "outcome": outcome, "odds": odds,
                "confidence": 72.0, "combined_score": 60.0,
                "implied_prob": 64.0}},
        },
    }
    if repriced:
        row["repriced_at_booking"] = "2026-12-31T10:30:00+00:00"
    return row


class _ExplodingChecker(object):
    called = 0

    def __call__(self, *args, **kwargs):
        type(self).called += 1
        raise AssertionError("judge checker must not be called")


class ProducerPreflightTest(unittest.TestCase):
    def test_stale_verdicts_abort_named_before_judge(self):
        _ExplodingChecker.called = 0
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "verdicts.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"verdicts": [_selection_row(age=12.0)]}, fh)
            oracle_no_pick = [{
                "status": "no_bet", "chosen": None,
                "no_bet_reason": "no pick", "reason": "no pick",
                "story_scores": {}, "story_unscored": {}, "coverage": {},
                "stats_src": None, "fixture_class": "senior",
                "priced_market_keys": [], "missing_features": [],
                "warnings": [],
                "oracle_version": oracle_adapter.ORACLE_VERSION}]
            with mock.patch.object(
                    arbiter_producers.oracle_adapter, "run_oracle_many",
                    return_value=oracle_no_pick):
                with self.assertRaises(
                        arbiter_producer.NeedsOddsRefresh) as caught:
                    arbiter_producer.build(
                        run, checker=_ExplodingChecker())
            exc = caught.exception
            self.assertIn("needs_odds_refresh", str(exc))
            self.assertGreaterEqual(exc.details["stale_count"], 1)
            self.assertGreaterEqual(exc.details["oldest_age_hours"], 11.9)
            self.assertTrue(exc.details["oldest_odds_retrieved_at"])
            self.assertEqual(exc.details["codes"], 0)
            self.assertEqual(_ExplodingChecker.called, 0)

    def test_boundary_exactly_four_hours_passes(self):
        verdicts = [_selection_row(age=4.0)]
        report = arbiter_producer.odds_refresh_preflight(verdicts)
        self.assertEqual(report["stale_count"], 0)
        self.assertEqual(report["missing_age_count"], 0)

    def test_over_four_hours_with_reprice_stamp_passes(self):
        verdicts = [_selection_row(age=12.0, repriced=True)]
        report = arbiter_producer.odds_refresh_preflight(verdicts)
        self.assertEqual(report["stale_count"], 0)

    def test_missing_age_without_reprice_stops_named(self):
        row = _selection_row(age=None)
        row.pop("odds_retrieved_at", None)
        with self.assertRaises(arbiter_producer.NeedsOddsRefresh) as caught:
            arbiter_producer.odds_refresh_preflight([row])
        self.assertIn("needs_odds_refresh", str(caught.exception))
        self.assertGreaterEqual(
            caught.exception.details["missing_age_count"], 1)


class DriverOrderTest(unittest.TestCase):
    def test_preverify_then_verify_then_producer_final_refresh(self):
        import regenerate_board as rb
        names = [n for n, _ in rb.STEPS]
        self.assertLess(names.index("preverify-odds-refresh"),
                        names.index("verify"))
        src = open(os.path.join(REPO_FILES, "regenerate_board.py"),
                   encoding="utf-8").read()
        self.assertLess(src.index("apply_preverify_odds_refresh("),
                        src.index("def apply_post_verify_gate("))
        gate = src.index("board gate (post-self-check swaps)")
        producer = src.index("arbiter (promote finals)")
        final_refresh = src.index("odds refresh (Arbiter finals)")
        audit = src.index("apply_bound_audit_refresh(",
                          final_refresh)
        rebuild = src.index("build_slips_file(", audit)
        self.assertLess(gate, producer)
        self.assertLess(producer, final_refresh)
        self.assertLess(final_refresh, audit)
        self.assertLess(audit, rebuild)

    def test_sequencing_home_declared_and_source_order_verified(self):
        import regenerate_board as rb
        self.assertEqual(
            rb.SEQUENCING_HOME,
            ("preflight", "refresh", "producer", "slips", "gate"))
        self.assertEqual(rb.sequencing_home_faults(), [])
        reordered = ("apply_preverify_odds_refresh(\n"
                     "odds refresh (Arbiter finals)\n"
                     "board gate (post-self-check swaps)\n"
                     "odds_refresh_preflight\n"
                     "arbiter (promote finals)\n"
                     "apply_bound_audit_refresh(run_dir, env_extra)\n"
                     "build_slips_file(run_dir, env_extra, board_type)\n"
                     "checklist (pre-booking gate)\n")
        faults = rb.sequencing_home_faults(reordered)
        self.assertIn("sequencing_home_reordered", faults)
        self.assertIn("missing_marker:preflight:odds_refresh_preflight",
                      rb.sequencing_home_faults("nothing here"))
        with self.assertRaises(rb.RegenError):
            with mock.patch.object(rb, "sequencing_home_faults",
                                   return_value=["sequencing_home_reordered"]):
                rb._main(["--run-dir", "x"])


class Best40GenericLegTest(unittest.TestCase):
    def _leg(self, **extra):
        leg = {
            "event_id": "sr:match:1", "engine": "oracle",
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "odds": 2.00,
            "probability": 0.60, "implied_prob": 0.50,
            "lower_bound_ev": 0.05,
            "odds_age_hours": 0.5,
            "odds_retrieved_at": "2026-12-31T09:30:00+00:00",
        }
        leg.update(extra)
        return leg

    def test_generic_leg_carries_own_ev_value_and_age(self):
        by_event = {"sr:match:1": {"eventId": "sr:match:1"}}
        out = slip_builder._best40_generic_leg(self._leg(), by_event)
        self.assertIn("ev_value", out)
        self.assertAlmostEqual(out["ev_value"], 20.0, places=1)
        self.assertEqual(out["odds_age_hours"], 0.5)
        self.assertEqual(out["odds_retrieved_at"],
                         "2026-12-31T09:30:00+00:00")
        self.assertTrue(slip_builder._parity.shippable_proof_ok(out))

    def test_verdict_age_and_lb_only_on_exact_identity(self):
        by_event = {"sr:match:1": {
            "eventId": "sr:match:1", "market": "Over/Under",
            "specifier": "total=2.5", "outcome": "Over 2.5",
            "lb_ev": 0.11, "odds_age_hours": 0.25,
            "odds_retrieved_at": "2026-12-31T10:00:00+00:00"}}
        exact = slip_builder._best40_generic_leg(
            self._leg(odds_age_hours=None, odds_retrieved_at=None,
                      lower_bound_ev=None), by_event)
        self.assertEqual(exact["odds_age_hours"], 0.25)
        self.assertEqual(exact["odds_retrieved_at"],
                         "2026-12-31T10:00:00+00:00")
        self.assertAlmostEqual(exact["lb_ev"], 0.11)
        other = slip_builder._best40_generic_leg(
            self._leg(outcome="Under 2.5", odds_age_hours=None,
                      odds_retrieved_at=None, lower_bound_ev=None),
            by_event)
        self.assertIsNone(other.get("odds_age_hours"))
        self.assertIsNone(other.get("odds_retrieved_at"))
        self.assertNotIn("lb_ev", other)


class ProvisionalSlipsTest(unittest.TestCase):
    def test_slips_only_on_unstamped_verdicts_is_provisional_and_keeps_best40(self):
        import importlib.util
        sys.path.insert(0, HERE)
        from hard_gate_fixture import write_ready_gate
        spec = importlib.util.spec_from_file_location(
            "build_report_gp",
            os.path.join(REPO_FILES, "build_report.py"))
        br = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(br)
        with tempfile.TemporaryDirectory() as run:
            write_ready_gate(run, board_date=DATE,
                             generation_id="2026-12-31-main-legacy")
            event = {
                "eventId": "sr:match:100", "home": "Home FC",
                "away": "Away FC", "league": "Premier League",
                "kickoff_wat": "2026-12-31 18:00:00+01:00",
                "odds": {"markets": [{"name": "1X2"},
                                     {"name": "Over/Under"}]},
                "stats": {"stats_season_goals": True,
                          "stats_season_fixtures": True, "h2h": []},
                "statscoverage": {"odds_present": True,
                                  "xg_present": True,
                                  "weather_present": True,
                                  "elo_present": True}}
            verdict = {
                "eventId": "sr:match:100", "home": "Home FC",
                "away": "Away FC", "league": "Premier League",
                "level": "Senior",
                "kickoff_wat": "2026-12-31 18:00:00+01:00",
                "verdict": "SELECTION", "market": "Over/Under",
                "market_family": "totals", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.30, "raw_prob": 80, "raw_edge": 5.0,
                "confidence": 70, "implied_prob": 0.77,
                "combined_score": 70.0, "previews_found": 10,
                "thin_data": False,
                "score_breakdown": {"edge": 70, "confidence": 70,
                                    "data": 70, "lowvar": 70, "news": 70},
                "evaluated_families": {
                    "totals": {"reason": ""}},
                "pivoted": False}
            for name, doc in (("verdicts.json", {
                    "date": DATE,
                    "generated_at_utc": "2026-12-31T01:43:00Z",
                    "verdicts": [verdict]}),
                    ("events.json", [event]),
                    ("slips.json", {
                        "date": DATE, "promoted": True,
                        "slips": [{
                            "name": "Oracle only Best 40",
                            "legs": [{"eventId": "sr:match:100",
                                      "market": "Over/Under",
                                      "outcome": "Over 1.5",
                                      "odds": 1.55}]}]})):
                with open(os.path.join(run, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(doc, fh)
            old_base = br.BASE
            br.BASE = run
            try:
                rc = br.main(["--slips-only"])
            finally:
                br.BASE = old_base
            self.assertEqual(rc, 0)
            with open(os.path.join(run, "slips.json"),
                      encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertTrue(doc.get("provisional"))
            self.assertIn("pre-Arbiter", doc.get("provisional_reason", ""))
            kept = [s for s in doc.get("slips", [])
                    if str(s.get("name")) == "Oracle only Best 40"]
            self.assertTrue(kept)
            self.assertTrue(kept[0].get("legs"),
                            "promoted Best 40 row replaced by pool absent")


if __name__ == "__main__":
    unittest.main()
