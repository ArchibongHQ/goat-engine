#!/usr/bin/env python3
"""Synthetic-fixture tests for the blocked/keyed external source adapters.

Every payload here is constructed from documented field families and is
labelled synthetic. Nothing here is live data and no network call is made.
Run from files/: python3 -m unittest tests.test_external_source_adapter
"""
import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import external_source_adapter as esa

NOW = datetime(2026, 12, 20, 5, 0, tzinfo=timezone.utc)
FIXTURE = {"event_id": "sr:match:12345678", "home": "Alpha FC",
           "away": "Beta United", "kickoff": "2026-12-20T15:00:00+00:00"}


def payload(**kw):
    base = {"synthetic": True, "event_id": "sr:match:12345678",
            "home": "Alpha FC", "away": "Beta United",
            "as_of": NOW.isoformat(), "kind": "measured",
            "fields": {"xg_for": 1.6, "xg_against": 1.1}}
    base.update(kw)
    return base


class TestRegistry(unittest.TestCase):
    def test_slice_covers_31_items_each_with_disposition(self):
        self.assertEqual(len(esa.REGISTRY), 31)
        allowed = {"BLOCKED-PETER", "LAWFUL SUBSTITUTE",
                   "CONFLICT-DO-NOT-WIRE-AS-IS", "WIRE SHADOW-CONSUMED"}
        for spec in esa.REGISTRY.values():
            self.assertIn(spec["disposition"], allowed)
            self.assertTrue(spec["owner_step"] or spec["substitute"]
                            or spec["conflict_rule"])
            self.assertLessEqual(spec["weight_cap"], 0.25)

    def test_reference_and_prediction_sources_have_zero_pick_weight(self):
        for sid in ("the_odds_api_pinnacle", "sharpapi", "odds_api_io",
                    "sportsgameodds", "betfair_exchange",
                    "perplexity_sonar", "openai_fixture_intel"):
            self.assertEqual(esa.REGISTRY[sid]["weight_cap"], 0.0, sid)
            self.assertTrue(esa.REGISTRY[sid]["reference_only"], sid)

    def test_no_secret_values_in_registry(self):
        text = repr(esa.REGISTRY).lower()
        for bad in ("sk-", "bearer ", "password=", "api_key="):
            self.assertNotIn(bad, text)


class TestFailClosed(unittest.TestCase):
    def test_blocked_source_unavailable_without_key(self):
        state = esa.availability(
            "sharpapi", env={},
            config={"enabled": {"sharpapi": True}})
        self.assertFalse(state["available"])
        self.assertIn("key", state["reason"])

    def test_key_presence_never_echoes_value(self):
        state = esa.availability(
            "sharpapi", env={"SHARPAPI_IO_KEY": "synthetic-value"},
            config={"enabled": {"sharpapi": True}})
        self.assertTrue(state["available"])
        self.assertNotIn("synthetic-value", repr(state))

    def test_kill_switch_and_default_off(self):
        env = {"SHARPAPI_IO_KEY": "x"}
        self.assertFalse(esa.availability("sharpapi", env=env,
                                          config={})["available"])
        self.assertFalse(esa.availability(
            "sharpapi", env=env,
            config={"kill_switch": True,
                    "enabled": {"sharpapi": True}})["available"])

    def test_conflict_source_never_available_as_is(self):
        state = esa.availability(
            "fotmob_playwright_interception", env={},
            config={"enabled": {"fotmob_playwright_interception": True}})
        self.assertFalse(state["available"])
        self.assertIn("conflict", state["reason"])

    def test_fetch_without_transport_or_key_fails_closed(self):
        out = esa.fetch("kaggle_xg_ppda", FIXTURE, env={}, config={})
        self.assertFalse(out["ok"])
        self.assertIsNone(out["record"])


class TestNormalize(unittest.TestCase):
    def test_identity_gate_rejects_wrong_event_and_team(self):
        bad = esa.normalize_payload("kaggle_xg_ppda",
                                    payload(event_id="sr:match:999"),
                                    FIXTURE, now=NOW)
        self.assertFalse(bad["ok"])
        self.assertIn("identity", bad["reason"])
        bad2 = esa.normalize_payload("kaggle_xg_ppda",
                                     payload(home="Gamma FC"),
                                     FIXTURE, now=NOW)
        self.assertFalse(bad2["ok"])

    def test_freshness_gate_rejects_stale_and_future(self):
        stale = payload(as_of=(NOW - timedelta(days=90)).isoformat())
        self.assertFalse(esa.normalize_payload(
            "kaggle_xg_ppda", stale, FIXTURE, now=NOW)["ok"])
        future = payload(as_of=(NOW + timedelta(days=1)).isoformat())
        self.assertFalse(esa.normalize_payload(
            "kaggle_xg_ppda", future, FIXTURE, now=NOW)["ok"])

    def test_proxy_is_never_relabelled_real(self):
        out = esa.normalize_payload("understat", payload(kind="proxy"),
                                    FIXTURE, now=NOW)
        self.assertTrue(out["ok"])
        self.assertEqual(out["record"]["xg_kind"], "proxy")
        self.assertNotEqual(out["record"]["kind"], "measured")

    def test_record_carries_provenance_and_capped_weight(self):
        out = esa.normalize_payload("kaggle_xg_ppda", payload(),
                                    FIXTURE, now=NOW)
        rec = out["record"]
        self.assertTrue(rec["ok"] if "ok" in rec else True)
        self.assertEqual(rec["source"], "kaggle_xg_ppda")
        self.assertFalse(rec["affects_selections"])
        self.assertLessEqual(rec["weight"], 0.25)
        self.assertTrue(rec["synthetic"])


class TestShadowConsumption(unittest.TestCase):
    def test_consume_shadow_caps_delta_and_never_mutates_pick(self):
        packet = {"event_id": FIXTURE["event_id"], "pick": "Over 1.5",
                  "lambda_home": 1.4, "lambda_away": 1.1}
        before = copy.deepcopy(packet)
        rec = esa.normalize_payload("kaggle_xg_ppda", payload(),
                                    FIXTURE, now=NOW)["record"]
        out = esa.consume_shadow(packet, [rec])
        self.assertEqual(packet, before)
        self.assertEqual(out["packet"]["pick"], "Over 1.5")
        self.assertFalse(out["affects_selections"])
        self.assertLessEqual(abs(out["shadow_goal_delta"]), 0.15)
        self.assertEqual(len(out["diff_log"]), 1)
        self.assertIn("external_shadow", out["packet"])

    def test_reference_record_moves_nothing(self):
        packet = {"event_id": FIXTURE["event_id"], "pick": "Over 1.5"}
        rec = esa.normalize_payload(
            "the_odds_api_pinnacle",
            payload(kind="reference",
                    fields={"pinnacle_home_odds": 1.9}),
            FIXTURE, now=NOW)["record"]
        out = esa.consume_shadow(packet, [rec])
        self.assertEqual(out["shadow_goal_delta"], 0.0)
        self.assertEqual(out["diff_log"][0]["weight"], 0.0)

    def test_manual_csv_import_maps_documented_fields(self):
        csv_text = ("home,away,as_of,xg_for,xg_against,ppda\n"
                    "Alpha FC,Beta United,%s,1.6,1.1,9.5\n"
                    % NOW.isoformat())
        out = esa.import_manual_csv("kaggle_manual_ppda", csv_text,
                                    FIXTURE, now=NOW)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["record"]["fields"]["ppda"], 9.5)
        self.assertFalse(out["record"]["affects_selections"])


if __name__ == "__main__":
    unittest.main()
