"""Snapshot coherence (14 Dec 2026 an-verifier HARD withhold).

Fresh verdict prices were D8-checked against a stale events.json
payload: 57 moved prices read as fabricated, 17 dead legs inflated
the denominator, 60/107 = 56.1% breached the fitted 40% systemic
cap and the board correctly withheld. The fix is coherence, never
a weaker gate: refresh writes the exact payload snapshot it priced
from, self-check points --events at it and fails closed on a named
SNAPSHOT_MISMATCH, dead legs convert to NO_BET before the gate --
and a price absent from its OWN snapshot still hard-fails, with
the systemic share still withholding above 40% on coherent inputs.
Offline only: fetch is injected, no network.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine_selfcheck
import refresh_selection_odds as refresh_mod
from engine import goat_verifier_rederive as rederive
from engine import phase5_checks as p5

NOW = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)  # 12:00 WAT
FRESH_AT = "2026-12-14T11:00:00Z"
STALE_AT = "2026-12-14T00:25:00Z"  # 01:25 WAT, the withheld comparator


def _payload(price=2.10, home=2.0):
    return {"bizCode": 10000, "data": {"markets": [
        {"id": "1", "name": "1X2", "desc": "1X2", "specifier": "",
         "outcomes": [{"desc": "Home", "odds": str(home)},
                      {"desc": "Draw", "odds": "3.20"},
                      {"desc": "Away", "odds": "3.60"}]},
        {"id": "18", "name": "Over/Under", "desc": "Over/Under",
         "specifier": "total=1.5",
         "outcomes": [{"desc": "Over 1.5", "odds": str(price)},
                      {"desc": "Under 1.5", "odds": "1.70"}]}]}}


def _verdict(event_id="sr:match:1", kickoff="2026-12-14 20:00:00+01:00",
             odds=2.10, checked_at=FRESH_AT):
    return {
        "eventId": event_id, "home": "Home", "away": "Away",
        "league": "Test League", "kickoff_wat": kickoff,
        "verdict": "SELECTION", "market": "Over/Under",
        "outcome": "Over 1.5", "odds": odds, "specifier": "total=1.5",
        "market_id": "18", "market_family": "totals",
        "confidence": 70.0, "value_edge": 5.0, "raw_edge": 5.0,
        "implied_prob": 45.0, "combined_score": 60.0,
        "bookAs": {"market_name": "Over/Under",
                   "specifier": "total=1.5",
                   "selection_desc": "Over 1.5", "market_id": "18"},
        "odds_check": {"checked": True, "book_odds": odds,
                       "checked_at": checked_at,
                       "odds_source": "book_fresh_2026-12-14"},
        "odds_age_hours": 0.0, "evaluated_families": {},
    }


def _base_event(event_id="sr:match:1", price=1.90, retrieved=STALE_AT):
    return {"eventId": event_id, "home": "Home", "away": "Away",
            "league": "Test League",
            "kickoff_wat": "2026-12-14 20:00:00+01:00",
            "odds": {"retrieved_at": retrieved, "markets": [
                {"id": "1", "name": "1X2", "desc": "1X2",
                 "specifier": "",
                 "outcomes": {"Home": 2.20, "Draw": 3.10,
                              "Away": 3.30}},
                {"id": "18", "name": "Over/Under", "desc": "Over/Under",
                 "specifier": "total=1.5",
                 "outcomes": {"Over 1.5": price, "Under 1.5": 1.85}}]}}


class SnapshotBuilderTest(unittest.TestCase):
    def test_exact_fresh_markets_replace_base_and_stamp(self):
        snapshot = refresh_mod.build_fresh_snapshot(
            [_base_event()], {"sr:match:1": (_payload(), FRESH_AT)},
            [_verdict()])
        event = snapshot[0]
        self.assertEqual(event["snapshot_retrieved_at"], FRESH_AT)
        self.assertEqual(event["odds"]["retrieved_at"], FRESH_AT)
        markets = {(m["id"], m["specifier"]): m
                   for m in event["odds"]["markets"]}
        # Selection market AND live 1X2 are the exact fresh prices.
        self.assertEqual(
            markets[("18", "total=1.5")]["outcomes"]["Over 1.5"], 2.10)
        self.assertEqual(markets[("1", "")]["outcomes"]["Home"], 2.0)
        self.assertIn("18|Over/Under|total=1.5", event["snapshot_fresh_markets"])

    def test_unfetched_fixture_keeps_base_timestamp(self):
        snapshot = refresh_mod.build_fresh_snapshot(
            [_base_event(), _base_event("sr:match:2")],
            {"sr:match:1": (_payload(), FRESH_AT)}, [_verdict()])
        self.assertEqual(snapshot[1]["odds"]["retrieved_at"], STALE_AT)
        self.assertNotIn("snapshot_retrieved_at", snapshot[1])

    def test_refreshed_price_agrees_with_own_snapshot_d8(self):
        snapshot = refresh_mod.build_fresh_snapshot(
            [_base_event()], {"sr:match:1": (_payload(), FRESH_AT)},
            [_verdict()])
        found = rederive._odds_in_payload(
            snapshot[0], "totals", "Over/Under", "Over 1.5",
            "total=1.5", 2.10, "18")
        self.assertTrue(found)

    def test_fabricated_price_absent_from_own_snapshot_still_hard(self):
        # Gate strength preserved: a price that was never offered in
        # its own snapshot is D8 DISAGREE, a hard-integrity code.
        snapshot = refresh_mod.build_fresh_snapshot(
            [_base_event()], {"sr:match:1": (_payload(), FRESH_AT)},
            [_verdict(odds=9.99)])
        found = rederive._odds_in_payload(
            snapshot[0], "totals", "Over/Under", "Over 1.5",
            "total=1.5", 9.99, "18")
        self.assertFalse(found)
        self.assertIn("D8", p5.HARD_INTEGRITY_CODES)


class CoherencePreflightTest(unittest.TestCase):
    def _write(self, tmp, verdicts, events):
        vpath = os.path.join(tmp, "verdicts.json")
        epath = os.path.join(tmp, "events.json")
        with open(vpath, "w") as f:
            json.dump({"verdicts": verdicts}, f)
        with open(epath, "w") as f:
            json.dump(events, f)
        return vpath, epath

    def test_stale_snapshot_is_named_mismatch_not_systemic_d8(self):
        with tempfile.TemporaryDirectory() as tmp:
            vpath, epath = self._write(
                tmp, [_verdict()], [_base_event()])
            problems = engine_selfcheck.snapshot_coherence_problems(
                vpath, epath)
        self.assertEqual(len(problems), 1)
        self.assertIn("stale", problems[0])

    def test_fresh_snapshot_is_coherent(self):
        snapshot = refresh_mod.build_fresh_snapshot(
            [_base_event()], {"sr:match:1": (_payload(), FRESH_AT)},
            [_verdict()])
        with tempfile.TemporaryDirectory() as tmp:
            vpath, epath = self._write(tmp, [_verdict()], snapshot)
            problems = engine_selfcheck.snapshot_coherence_problems(
                vpath, epath)
        self.assertEqual(problems, [])

    def test_selfcheck_main_fails_closed_on_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            vpath, epath = self._write(
                tmp, [_verdict()], [_base_event()])
            rc = engine_selfcheck.main([
                "--date", "2026-12-14", "--run-dir", tmp,
                "--verdicts", vpath, "--slips",
                os.path.join(tmp, "slips.json"),
                "--events", epath, "--enrichment",
                os.path.join(tmp, "enrichment_v2.json"),
                "--out-dir", tmp, "--promote"])
        self.assertEqual(rc, 2)

    def test_events_arg_points_at_fresh_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            fresh = os.path.join(tmp, "events_fresh_2026-12-14.json")
            with open(fresh, "w") as f:
                f.write("[]")
            argv, snapshot = engine_selfcheck.resolve_events_arg([
                "--date", "2026-12-14", "--run-dir", tmp,
                "--events", os.path.join(tmp, "events.json")])
            self.assertEqual(snapshot, fresh)
            self.assertEqual(argv[argv.index("--events") + 1], fresh)
            # The early-pass defaults are defaults too (23 Dec 2026:
            # leaving early_events_enriched.json unrewritten D8-checked
            # a fresh price against the stale captured payload).
            for name in ("early_events.json",
                         "early_events_enriched.json"):
                argv_e, snapshot_e = engine_selfcheck.resolve_events_arg([
                    "--date", "2026-12-14", "--run-dir", tmp,
                    "--events", os.path.join(tmp, name)])
                self.assertEqual(snapshot_e, fresh, name)
                self.assertEqual(argv_e[argv_e.index("--events") + 1],
                                 fresh)
            # An explicit non-default --events is never rewritten.
            argv2, snapshot2 = engine_selfcheck.resolve_events_arg([
                "--date", "2026-12-14", "--run-dir", tmp,
                "--events", os.path.join(tmp, "operator_payload.json")])
            self.assertIsNone(snapshot2)
            self.assertIn("operator_payload.json", argv2[-1])


class DeadLegConversionTest(unittest.TestCase):
    def test_kicked_and_buffer_convert_live_untouched(self):
        verdicts = [
            _verdict("sr:match:1", "2026-12-14 11:30:00+01:00"),
            _verdict("sr:match:2", "2026-12-14 12:05:00+01:00"),
            _verdict("sr:match:3", "2026-12-14 20:00:00+01:00"),
        ]
        converted = refresh_mod.convert_dead_to_no_bet(
            verdicts, now=NOW)
        self.assertEqual(converted, ["sr:match:1", "sr:match:2"])
        self.assertEqual(verdicts[0]["verdict"], "NO_BET")
        self.assertEqual(verdicts[0]["no_bet_reason_code"], "kicked_off")
        self.assertEqual(verdicts[1]["no_bet_reason_code"], "buffer")
        self.assertEqual(verdicts[1]["no_bet_bucket"], "kicked_off")
        self.assertIsNone(verdicts[0]["market"])
        # Regression, 24 Dec 2026: conversion left the selection
        # eligibility stamp true on the No bet row, and the
        # board verifier failed it as stamped eligible.
        self.assertIs(verdicts[0]["slip_eligible"], False)
        self.assertIs(verdicts[1]["slip_eligible"], False)
        self.assertEqual(
            verdicts[0]["gated_original_pick"]["market"], "Over/Under")
        self.assertEqual(verdicts[2]["verdict"], "SELECTION")
        # Denominator is live selections only after conversion.
        live = [v["eventId"] for v in verdicts
                if v["verdict"] == "SELECTION"]
        self.assertEqual(live, ["sr:match:3"])
        # Idempotent.
        self.assertEqual(
            refresh_mod.convert_dead_to_no_bet(verdicts, now=NOW), [])


class RefreshSnapshotTest(unittest.TestCase):
    def test_refresh_collects_exact_payload_and_force_all(self):
        verdict = _verdict(odds=1.90)
        snapshot = {}
        # Pin now to the payload time: the R32 stale-cache guard
        # rightly rejects a payload retrieved outside the snapshot
        # window, so an unpinned clock makes this a time bomb.
        stats = refresh_mod.refresh(
            [verdict],
            lambda eid: (_payload(price=2.10), FRESH_AT),
            date="2026-12-14", force_all=True, snapshot=snapshot,
            now_fn=lambda: FRESH_AT)
        self.assertEqual(stats["ok"], 1)
        self.assertEqual(verdict["odds"], 2.10)
        self.assertEqual(snapshot["sr:match:1"][1], FRESH_AT)

    def test_http_429_stops_queue(self):
        verdicts = [_verdict("sr:match:%d" % i) for i in (1, 2, 3)]
        for v in verdicts:
            v["needs_odds_refresh"] = True
        calls = []

        def fetch(event_id):
            calls.append(event_id)
            return {"http_status": 429, "bizCode": 19411}, FRESH_AT

        stats = refresh_mod.refresh(verdicts, fetch)
        self.assertTrue(stats["stopped_429"])
        self.assertEqual(len(calls), 1)

    def test_batch_always_carries_live_1x2(self):
        seen = {}

        def batch_fn(market_ids):
            seen["ids"] = list(market_ids)
            return {"sr:match:1": (_payload(), FRESH_AT)}, 1

        snapshot = {}
        refresh_mod.batch_refresh(
            [_verdict()], date="2026-12-14", batch_fn=batch_fn,
            snapshot=snapshot)
        self.assertIn("1", seen["ids"])
        self.assertIn("18", seen["ids"])
        self.assertIn("sr:match:1", snapshot)

    def test_batch_ok_ids_skip_per_event_refetch(self):
        verdict = _verdict(odds=1.90)
        stats = refresh_mod.batch_refresh(
            [verdict], date="2026-12-14",
            batch_fn=lambda ids: (
                {"sr:match:1": (_payload(), FRESH_AT)}, 1))
        self.assertEqual(stats["batch_ok_ids"], ["sr:match:1"])
        calls = []
        refresh_mod.refresh(
            [verdict], lambda eid: calls.append(eid),
            force_all=True, skip_event_ids=stats["batch_ok_ids"])
        self.assertEqual(calls, [])

    def test_main_writes_snapshot_atomically_before_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "verdicts.json"), "w") as f:
                json.dump({"verdicts": [_verdict(odds=1.90)]}, f)
            with open(os.path.join(tmp, "events.json"), "w") as f:
                json.dump([_base_event()], f)
            # --no-regate: this test pins snapshot atomicity.
            # The minimal fixture carries no data score, so the
            # default regate (pinned in the final1710 tests)
            # rightly strips it to NO_BET no_data.
            rc = refresh_mod.main(
                ["--run-dir", tmp, "--date", "2026-12-14",
                 "--no-batch", "--force-all", "--pace", "0",
                 "--no-regate",
                 "--now", "2026-12-14T11:00:00Z"],
                fetch_fn=lambda eid: (_payload(), FRESH_AT))
            self.assertEqual(rc, 0)
            with open(os.path.join(
                    tmp, "events_fresh_2026-12-14.json")) as f:
                snapshot = json.load(f)
            self.assertEqual(
                snapshot[0]["snapshot_retrieved_at"], FRESH_AT)
            with open(os.path.join(tmp, "verdicts.json")) as f:
                verdicts = json.load(f)["verdicts"]
            self.assertEqual(verdicts[0]["odds"], 2.10)


class SystemicGatePreservedTest(unittest.TestCase):
    def _summary(self, hard, total):
        results = []
        ids = []
        for i in range(total):
            event_id = "sr:match:%d" % i
            ids.append(event_id)
            checks = {}
            if i < hard:
                checks["D8"] = {"status": "DISAGREE"}
            results.append({
                "eventId": event_id, "verdict": "MISMATCH" if checks
                else "AGREE", "checks": checks,
                "goal_verifier": {"action": "KEEP_LABELLED"}})
        return p5.board_integrity_summary(results, ids)

    def test_systemic_share_still_withholds_above_cap(self):
        # 60/107 shape: coherent inputs, still withheld.
        withhold, reason = p5.hard_block_decision(
            self._summary(60, 107))
        self.assertTrue(withhold)
        self.assertIn("60/107", reason)

    def test_below_cap_passes(self):
        withhold, _ = p5.hard_block_decision(self._summary(2, 90))
        self.assertFalse(withhold)


if __name__ == "__main__":
    unittest.main()


class RevisedBoardInvariantTest(unittest.TestCase):
    def test_board_gate_recompute_uses_stamped_weights(self):
        # A regate without GOAT_PHASE7_OBJECTIVE must not rewrite a
        # stamped Phase-7 total (LowVar 0.00) with OFF weights.
        import board_gate
        verdict = _verdict()
        # Live fields must agree with the stamped components:
        # _label_selection refreshes confidence/edge components
        # from them (F-349), so a fixture that disagrees tests
        # component refresh, not stamped weights. Edge component
        # 70.1 is value_edge 8.04 on the signed [-20, +20] map.
        verdict["confidence"] = 72.4
        verdict["value_edge"] = 8.04
        verdict["score_breakdown"] = {
            "edge": 70.1, "confidence": 72.4, "data": 65.0,
            "lowvar": 88.6, "news": 40.0, "total": 56.27,
            "weights": {"edge": 0.4, "confidence": 0.2, "data": 0.15,
                        "lowvar": 0.0, "news": 0.1}}
        verdict["combined_score"] = 69.56  # OFF-weights corruption
        board_gate._label_selection(verdict, [])
        self.assertEqual(verdict["combined_score"], 56.27)

    def test_overnight_carry_drops_no_bet_legs(self):
        import slip_builder
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "early_slips.json"), "w") as f:
                json.dump({"slips": [{"category": "Overnight",
                                      "legs": [
                                          {"eventId": "sr:match:1"},
                                          {"eventId": "sr:match:2"}]}]}, f)
            old = os.environ.get("GOAT_RUN_DIR")
            os.environ["GOAT_RUN_DIR"] = tmp
            try:
                legs = slip_builder._early_overnight_legs([
                    {"eventId": "sr:match:1", "verdict": "NO_BET"},
                    {"eventId": "sr:match:2", "verdict": "SELECTION"}])
            finally:
                if old is None:
                    os.environ.pop("GOAT_RUN_DIR", None)
                else:
                    os.environ["GOAT_RUN_DIR"] = old
        self.assertEqual([l["eventId"] for l in legs], ["sr:match:2"])
