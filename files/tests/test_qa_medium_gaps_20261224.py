#!/usr/bin/env python3
"""QA medium gaps, 24 Dec 2026.

Injury names are evidence, not a lambda move. Only a proven usual
starter count moves availability. Suspicious injury identity is
quarantined. Census checklist failure is hard and unwaivable. One
simulated fixture carries srl_simulated at every stage. Referee
card average scope and sample travel together, and a four match
sample never satisfies the ten match rule. Provenance tag stays in
cache and report audit appendix, never on the board face.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_consumption_census as census  # noqa: E402
import arbiter_producer as producer  # noqa: E402
import book_slips_api as booker  # noqa: E402
import google_ai_mode as gam  # noqa: E402
import main_split_batches as split_batches_mod  # noqa: E402
import run_checklist  # noqa: E402
import selector_rates  # noqa: E402
import slip_builder as sb  # noqa: E402
import story_selector as ss  # noqa: E402

DATE = "2026-12-24"
WAT = timezone(timedelta(hours=1))


def event(**over):
    row = {"eventId": "sr:match:1", "home": "Alpha FC",
           "away": "Beta FC", "league": "Test League",
           "kickoff_wat": DATE + "T20:00:00+01:00",
           "marketCount_listing": 100, "stats": {}}
    row.update(over)
    return row


def ingest_fixture(fixture, events=None):
    events = events or [event()]
    with tempfile.TemporaryDirectory() as tmp:
        evidence = Path(tmp) / "evidence"
        evidence.mkdir()
        (evidence / "cloud-qa-20261224.json").write_text(json.dumps(
            {"answered_wat": DATE, "fixtures": [fixture]}))
        out = gam.ingest_evidence(events, DATE, tmp, evidence)
        applied = gam.apply_backfill_to_events(events, DATE, tmp)
        cache = {}
        cache_path = (Path(tmp) / "google_ai_mode" / "xg" /
                      "ai_mode_xg.json")
        if cache_path.exists():
            cache = json.loads(cache_path.read_text())
        return out, applied, cache


class InjuriesLambdaTest(unittest.TestCase):
    def factor(self, applied):
        block = applied["events"][0]["injuries"]["home"]
        return selector_rates.availability_factor(
            block.get("top_scorer_out"),
            block.get("missing_usual_starters"))[0]

    def test_names_alone_move_no_lambda(self):
        _out, applied, _cache = ingest_fixture({
            "fixture": "Alpha FC vs Beta FC",
            "home_out": ["One Player", "Two Player", "Three Player"],
            "away_out": []})
        block = applied["events"][0]["injuries"]["home"]
        self.assertEqual(len(block["players"]), 3)
        self.assertIsNone(block["missing_usual_starters"])
        self.assertEqual(self.factor(applied), 1.0)

    def test_unproven_starter_count_moves_no_lambda(self):
        _out, applied, _cache = ingest_fixture({
            "fixture": "Alpha FC vs Beta FC",
            "home_out": ["One Player", "Two Player", "Three Player"],
            "home_missing_usual_starters": 3,
            "away_out": []})
        self.assertIsNone(applied["events"][0]["injuries"]["home"]
                          ["missing_usual_starters"])
        self.assertEqual(self.factor(applied), 1.0)

    def test_proven_starter_flag_only_moves_lambda(self):
        _out, applied, _cache = ingest_fixture({
            "fixture": "Alpha FC vs Beta FC",
            "home_out": ["One Player", "Two Player", "Three Player"],
            "home_missing_usual_starters": 3,
            "home_missing_usual_starters_proven": True,
            "away_out": []})
        self.assertEqual(applied["events"][0]["injuries"]["home"]
                         ["missing_usual_starters"], 3)
        self.assertLess(self.factor(applied), 1.0)

    def test_suspicious_identity_quarantined(self):
        out, applied, _cache = ingest_fixture({
            "fixture": "Alpha FC vs Beta FC",
            "home_out": ["Real Player", "Suspicious Name"],
            "suspicious_injuries": ["Suspicious Name"],
            "identity_flag": "one absence identity suspicious",
            "away_out": []})
        players = applied["events"][0]["injuries"]["home"]["players"]
        self.assertEqual(players, ["Real Player"])
        reasons = " ".join(str(r.get("still_missing_reason") or "")
                           for r in out["records"])
        self.assertIn("identity_quarantine", reasons)


class CensusChecklistHardTest(unittest.TestCase):
    def test_classification_hard_blocking_unwaivable(self):
        path = Path(__file__).resolve().parents[1] / \
            "checklist_classification.json"
        rows = json.loads(path.read_text())
        items = rows["items"] if isinstance(rows, dict) else rows
        row = [r for r in items
               if r.get("id") == "funnel-aimode-consumption"][0]
        self.assertEqual(row["class"], "HARD")
        self.assertTrue(row["blocking"])
        self.assertIn("cannot be waived", row["ship_rule"])

    def test_data_gap_reason_never_waives_census_fail(self):
        for blocking in (True, False):
            items = [{"id": "funnel-aimode-consumption",
                      "status": "FAIL", "blocking": blocking}]
            blocked, fails = run_checklist.final_gate(
                items, final=True,
                ship_with_fail_reason="data gap, ship anyway")
            self.assertTrue(blocked, blocking)
            if not blocking:
                self.assertEqual(
                    fails, ["funnel-aimode-consumption"])


class SrlEveryStageTest(unittest.TestCase):
    def test_same_named_reason_all_stages(self):
        kickoff = datetime.now(WAT) + timedelta(hours=3)
        fixture = {
            "eventId": "sr:match:999", "home": "Alpha Srl",
            "away": "Beta Srl", "league": "Simulated Reality League",
            "country": "Simulated Reality League",
            "ko": kickoff.isoformat(),
            "kickoff_wat": kickoff.isoformat(),
            "verdict": "SELECTION", "market": "Over/Under",
            "outcome": "Over 1.5", "odds": 1.4, "confidence": 80,
            "level": "Senior"}
        kept, excluded = gam.eligible_fixtures([dict(fixture)])
        self.assertEqual(kept, [])
        self.assertEqual(excluded[0]["reason"], "srl_simulated")

        batches, analysis_excluded = split_batches_mod.split_batches(
            [dict(fixture)])
        self.assertEqual(sum(len(b) for b in batches), 0)
        self.assertEqual(analysis_excluded[0]["reason_code"],
                         "srl_simulated")

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "verdicts.json").write_text(json.dumps(
                {"verdicts": [dict(fixture)]}))
            Path(tmp, "events.json").write_text(json.dumps(
                {"events": [dict(fixture, odds={"markets": []})]}))
            with self.assertRaises(ValueError) as caught:
                producer.build(tmp, now=datetime.now(WAT))
        self.assertIn("srl_simulated", str(caught.exception))

        eligible, ineligible = sb.eligible_legs(
            [dict(fixture)], sb.load_config())
        self.assertEqual(eligible, [])
        self.assertEqual(ineligible[0][1], "srl_simulated")

        leg = dict(fixture)
        kept_pairs, drops, _record = booker.gate_mint_pairs(
            "Value Picks", "value_picks",
            [(leg, {"odds": 1.4, "eventId": leg["eventId"]})],
            1, None)
        self.assertEqual(kept_pairs, [])
        self.assertEqual(drops[0]["reason"], "srl_simulated")


class RefereeScopeTest(unittest.TestCase):
    def test_four_match_scope_cannot_satisfy_ten_match_rule(self):
        counts = {"home": 2.1, "away": 2.1}
        out, info = ss.apply_referee_card_rate(counts, {
            "cards_avg": 2.50, "cards_sample": 4,
            "cards_scope": "current season over 4 matches",
            "usable": True})
        self.assertEqual(out, counts)
        self.assertFalse(info["applied"])
        self.assertEqual(info["n_matches"], 4)
        self.assertEqual(info["scope"],
                         "current season over 4 matches")
        self.assertIn("n<10", info["status"])

    def test_career_and_last_ten_scopes_named_when_applied(self):
        counts = {"home": 2.1, "away": 2.1}
        for avg, sample, scope in (
                (4.45, 207, "career over 207 matches"),
                (3.80, 10, "last ten matches")):
            out, info = ss.apply_referee_card_rate(counts, {
                "cards_avg": avg, "cards_sample": sample,
                "cards_scope": scope})
            self.assertTrue(info["applied"], scope)
            self.assertEqual(info["scope"], scope)
            self.assertEqual(info["n_matches"], sample)
            self.assertNotEqual(out, counts)

    def test_event_referee_scope_reaches_cards_adjustment(self):
        # The event shape apply_backfill_to_events writes must be
        # the shape build_features feeds the cards adjustment.
        ev = event(referee={
            "name": "Zorbay Kucuk", "cards_avg": 2.50,
            "cards_sample": 4,
            "cards_scope": "current season over 4 matches; "
                           "career 4.45 over 207; last ten 3.80"})
        feats = ss.build_features(ev)
        self.assertEqual(feats["referee"]["cards_sample"], 4)
        self.assertIn("current season over 4 matches",
                      feats["referee"]["cards_scope"])
        self.assertFalse(feats["referee_cards"]["applied"])
        self.assertEqual(feats["referee_cards"]["n_matches"], 4)
        self.assertIn("current season over 4 matches",
                      feats["referee_cards"]["scope"])


class ProvenanceAppendixOnlyTest(unittest.TestCase):
    def test_cache_tag_to_report_audit_appendix_only(self):
        fixture = {
            "fixture": "Alpha FC vs Beta FC",
            "xg": [{"team": "Alpha FC", "xgf": 1.6, "xga": 1.0,
                    "matches": 12, "metric_kind": "measured_xg",
                    "competition": "Test League 2026/27",
                    "source": "https://footystats.org/clubs/alpha-1"}]}
        out, applied, cache = ingest_fixture(fixture)
        self.assertIn("google_ai", json.dumps(cache))
        self.assertNotIn("google_ai",
                         json.dumps(applied["events"][0]))
        records = gam.stamp_consumption_records(
            out["records"], applied["events"])
        for record in records:
            if record.get("field") == "expected_goals" and \
                    record.get("accepted"):
                record["provenance"] = {
                    "source_tag": "google_ai",
                    "cache": "ai_mode_xg.json"}
        result = census.build_aimode_consumption_census(
            records=records, events=applied["events"],
            verdicts=[], slips={})
        face = "\n".join(census.format_aimode_consumption_census(
            result))
        face += census.render_aimode_consumption_html(result)
        self.assertNotIn("google_ai", face)
        appendix = census.render_provenance_appendix_html(result)
        self.assertIn("audit only", appendix)
        self.assertIn("google_ai", appendix)


if __name__ == "__main__":
    unittest.main()
