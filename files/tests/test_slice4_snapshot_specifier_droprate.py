"""Slice 4 (15 Dec 2026 audit Phase 0 items 4-5): snapshot coherence,
hcp specifier dialect normalisation with inventory-exact bind, and the
booking drop-rate gate. Replay fixtures are the real 15 Dec shapes:
Peterborough v Notts County Handicap inventory (market 14 hcp=0:1
Away (0:1) @1.64 beside market 16 hcp=-1 Away (+1.0) @1.32, the priced
product the verdict carried under the wrong market_id 14) and the
withheld-board odds timestamps (inventory 21:02Z spliced with refresh
01:25Z next day, 85 drops of 218 attempted leg instances)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import book_early_slips as BES
import book_main_slips as BMS
import book_slips_api as BSA
import refresh_selection_odds as R
import run_checklist as RC
import validate_board as VB

# Real 15 Dec inventory entries for Peterborough United v Notts County.
HANDICAP_14 = {"id": "14", "name": "Handicap", "specifier": "hcp=0:1",
               "status": 0, "outcomes": [
                   {"id": "1714", "desc": "Home (0:1)", "odds": "4.2"},
                   {"id": "1715", "desc": "Draw (0:1)", "odds": "4.1"},
                   {"id": "1716", "desc": "Away (0:1)", "odds": "1.64"}]}
HANDICAP_16 = {"id": "16", "name": "Handicap", "specifier": "hcp=-1",
               "status": 0, "outcomes": [
                   {"id": "1711", "desc": "Home (-1.0)", "odds": "3.3"},
                   {"id": "1712", "desc": "Away (+1.0)", "odds": "1.32"}]}
PAYLOAD = {"bizCode": 10000, "data": {
    "gameId": "26619", "matchStatus": "Not start",
    "estimateStartTime": 4102444800000,
    "markets": [HANDICAP_14, HANDICAP_16]}}


def leg(**kw):
    out = {"eventId": "sr:match:76234264",
           "home": "Peterborough United", "away": "Notts County",
           "market": "Handicap", "outcome": "Away (+1.0)",
           "market_id": "14", "specifier": "hcp=-1", "odds": 1.32,
           "bookAs": {"market_id": "14", "market_name": "Handicap",
                      "selection_desc": "Away (+1.0)",
                      "specifier": "hcp=-1"}}
    out.update(kw)
    return out


class TestHcpDialect(unittest.TestCase):
    def test_canonical_line_both_dialects_all_binders(self):
        for parse in (BSA._parse_specifier_line,
                      BMS._bind_parse_specifier_line,
                      BES._bind_parse_specifier_line):
            self.assertEqual(parse("hcp=-1"), ("hcp", -1.0))
            self.assertEqual(parse("hcp=0:1"), ("hcp", -1.0))
            self.assertEqual(parse("hcp=1:0"), ("hcp", 1.0))
            self.assertEqual(parse("hcp=3:0"), ("hcp", 3.0))
            self.assertEqual(parse("hcp=0:2"), ("hcp", -2.0))

    def test_specifier_matches_across_dialects(self):
        self.assertTrue(BSA._specifier_matches(
            "hcp=-1", HANDICAP_14, "Away (0:1)"))
        self.assertTrue(BSA._specifier_matches(
            "hcp=0:1", HANDICAP_16, "Away (+1.0)"))
        self.assertFalse(BSA._specifier_matches(
            "hcp=-2", HANDICAP_14, "Away (0:1)"))

    def test_inventory_exact_bind_repairs_wrong_market_id(self):
        # Priced product is market 16 @1.32 (push on a one-goal home
        # win); binding market 14 @1.64 would change settlement.
        sel, reason, audit = BSA.bind_leg(
            leg(), {"sr:match:76234264": PAYLOAD}, {})
        self.assertIsNone(reason)
        self.assertEqual(sel["marketId"], "16")
        self.assertEqual(sel["specifier"], "hcp=-1")
        self.assertEqual(sel["odds"], 1.32)
        self.assertEqual(audit.get("market_id_corrected_from"), "14")

    def test_dialect_bind_same_id_when_no_exact_product(self):
        payload = {"bizCode": 10000, "data": dict(
            PAYLOAD["data"], markets=[HANDICAP_14])}
        sel, reason, audit = BSA.bind_leg(
            leg(outcome="Away (0:1)"),
            {"sr:match:76234264": payload}, {})
        self.assertIsNone(reason)
        self.assertEqual((sel["marketId"], sel["specifier"], sel["odds"]),
                         ("14", "hcp=0:1", 1.64))
        self.assertTrue(audit.get("specifier_dialect_normalised"))

    def test_name_binders_bind_dialect_outcome(self):
        for mod in (BMS, BES):
            sel, reason = mod.bind_live(
                leg(outcome="Away (0:1)", bookAs={
                    "market_id": "14", "market_name": "Handicap",
                    "selection_desc": "Away (0:1)",
                    "specifier": "hcp=-1"}),
                {"sr:match:76234264": PAYLOAD})
            self.assertIsNone(reason, mod.__name__)
            self.assertEqual(sel["marketId"], "14")
            self.assertEqual(sel["odds"], 1.64)

    def test_refresh_find_price_exact_product_first(self):
        book_as = leg()["bookAs"]
        self.assertEqual(R.find_price(PAYLOAD, book_as), 1.32)
        dialect = dict(book_as, selection_desc="Away (0:1)")
        only14 = {"bizCode": 10000, "data": {"markets": [HANDICAP_14]}}
        self.assertEqual(R.find_price(only14, dialect), 1.64)


def selection(eid, checked_at, **kw):
    v = {"eventId": eid, "verdict": "SELECTION", "market": "Handicap",
         "outcome": "Away (+1.0)", "odds": 1.32,
         "odds_check": {"checked": True, "book_odds": 1.32,
                        "checked_at": checked_at}}
    v.update(kw)
    if v.get("odds_snapshot_id"):
        v["odds_check"]["snapshot_id"] = v["odds_snapshot_id"]
    return v


class TestSnapshotCoherence(unittest.TestCase):
    def test_15dec_withheld_replay_mixed_snapshot_fails(self):
        # Inventory prices 21:02Z spliced with a 01:25Z refresh: the
        # board that was withheld. One snapshot or no board.
        vs = [selection("sr:match:1", "2026-12-14T21:02:28Z"),
              selection("sr:match:2", "2026-12-15T01:25:35Z")]
        problems = VB.snapshot_coherence_violations(vs)
        self.assertTrue(any("snapshot" in p for p in problems), problems)

    def test_one_snapshot_window_passes(self):
        vs = [selection("sr:match:1", "2026-12-15T01:20:00Z",
                        odds_snapshot_id="snap-1"),
              selection("sr:match:2", "2026-12-15T01:25:35Z",
                        odds_snapshot_id="snap-1")]
        self.assertEqual(VB.snapshot_coherence_violations(vs), [])

    def test_mixed_snapshot_ids_and_pending_refresh_fail(self):
        vs = [selection("sr:match:1", "2026-12-15T01:20:00Z",
                        odds_snapshot_id="snap-1"),
              selection("sr:match:2", "2026-12-15T01:21:00Z",
                        odds_snapshot_id="snap-2",
                        needs_odds_refresh=True)]
        problems = VB.snapshot_coherence_violations(vs)
        self.assertGreaterEqual(len(problems), 2, problems)

    def test_refresh_stamps_one_snapshot_id(self):
        vs = [dict(selection("sr:match:%d" % i,
                             "2026-12-14T21:02:28Z"),
                   home="A", away="B", confidence=60, raw_prob=60,
                   implied_prob=50, value_edge=10, raw_edge=10,
                   odds_age_hours=10, bookAs=leg()["bookAs"],
                   needs_odds_refresh=True) for i in (1, 2)]
        stats = R.refresh(vs, lambda eid: PAYLOAD, pace=0)
        self.assertEqual(stats["ok"], 2)
        ids = {v.get("odds_snapshot_id") for v in vs}
        self.assertEqual(len(ids), 1)
        self.assertNotIn(None, ids)
        self.assertEqual(stats["snapshot_id"], ids.pop())

    def test_no_refresh_into_priced_board(self):
        with tempfile.TemporaryDirectory() as d:
            verdicts = [dict(selection("sr:match:1",
                                       "2026-12-14T21:02:28Z"),
                             bookAs=leg()["bookAs"],
                             needs_odds_refresh=True)]
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump({"verdicts": verdicts}, f)
            with open(os.path.join(d, "slips.json"), "w") as f:
                json.dump({"slips": []}, f)
            code = R.main(["--run-dir", d, "--no-batch"],
                          fetch_fn=lambda eid: PAYLOAD)
            self.assertEqual(code, 4)
            with open(os.path.join(d, "verdicts.json")) as f:
                after = json.load(f)["verdicts"][0]
            self.assertTrue(after.get("needs_odds_refresh"))
            # Explicit invalidation renames the priced artefacts, then
            # the refresh may reprice; slips must be rebuilt after.
            code = R.main(["--run-dir", d, "--no-batch",
                           "--invalidate-priced-board"],
                          fetch_fn=lambda eid: PAYLOAD)
            self.assertEqual(code, 0)
            self.assertFalse(os.path.exists(os.path.join(d, "slips.json")))
            self.assertTrue(any(n.startswith("slips.json.pre-refresh")
                                for n in os.listdir(d)))


class TestDropRateGate(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(RC.drop_rate_status(85, 133), "FAIL")   # 15 Dec
        self.assertEqual(RC.drop_rate_status(15, 85), "WARN")    # 15%
        self.assertEqual(RC.drop_rate_status(5, 95), "PASS")     # 5%
        self.assertEqual(RC.drop_rate_status(1, 0), "WARN")      # tiny n
        self.assertEqual(RC.drop_rate_status(0, 10), "PASS")
        # Item 7 boundaries: warn OVER 10, hard fail OVER 25.
        self.assertEqual(RC.drop_rate_status(10, 90), "PASS")
        self.assertEqual(RC.drop_rate_status(25, 75), "WARN")
        self.assertEqual(RC.drop_rate_status(26, 74), "FAIL")

    def test_evidenced_kickoff_and_market_gone_never_hard_fail(self):
        # 39 percent dropped, all evidenced: WARN and printed, not FAIL.
        self.assertEqual(RC.drop_rate_status(85, 133, exempt=85), "WARN")
        # Mixed: only the non-exempt share can hard-fail.
        self.assertEqual(RC.drop_rate_status(85, 133, exempt=30), "FAIL")
        self.assertEqual(RC.drop_rate_status(85, 133, exempt=31), "WARN")

    def test_exemption_needs_evidence(self):
        ex = RC.drop_evidence_exempt
        self.assertTrue(ex({"reason": "kickoff_too_close",
                            "live_estimate_start_time": "2026-12-16T10:00:00Z"}))
        self.assertTrue(ex({"reason": "kickoff_too_close",
                            "analysed_kickoff_wat": "2026-12-16T11:00:00+01:00"}))
        self.assertFalse(ex({"reason": "kickoff_too_close"}))
        self.assertFalse(ex({"reason": "kickoff_unknown",
                             "analysed_kickoff_wat": "2026-12-16T11:00:00+01:00"}))
        self.assertTrue(ex({"reason": "already_started:Live"}))
        self.assertFalse(ex({"reason": "already_started:"}))
        # Market-gone only after the normalised re-check also missed.
        self.assertTrue(ex({"reason": "BOOK_AS_NOT_OFFERED",
                            "not_offered_rechecked": True}))
        self.assertFalse(ex({"reason": "BOOK_AS_NOT_OFFERED",
                             "not_offered_rechecked": False}))
        self.assertFalse(ex({"reason": "fetch_failed:bizCode_500",
                             "not_offered_rechecked": True}))

    def test_printed_rate_uses_bind_numerator(self):
        note = RC.drop_rate_note(85, 133, exempt=85)
        self.assertIn("85/218 = 39.0%", note)
        self.assertIn("85 evidenced kickoff/market-gone exempt", note)
        self.assertIn("non-exempt 0/218 = 0.0%", note)

    def test_exemption_evidence_must_be_real(self):
        ex = RC.drop_evidence_exempt
        # A garbage or placeholder timestamp is not evidence.
        for bad in ("not-a-time", "None", "null", ""):
            self.assertFalse(ex({"reason": "kickoff_too_close",
                                 "analysed_kickoff_wat": bad}), bad)
        self.assertFalse(ex({"reason": "kickoff_too_close",
                             "live_estimate_start_time_ms": "soon"}))
        self.assertTrue(ex({"reason": "kickoff_too_close",
                            "live_estimate_start_time_ms": 1797384000000}))
        # Recorded minutes outside the buffer contradict the reason.
        self.assertFalse(ex({"reason": "kickoff_too_close",
                             "analysed_kickoff_wat":
                                 "2026-12-16T11:00:00+01:00",
                             "minutes_to_kickoff": 240,
                             "kickoff_buffer_min": 30}))
        self.assertTrue(ex({"reason": "kickoff_too_close",
                            "analysed_kickoff_wat":
                                "2026-12-16T11:00:00+01:00",
                            "minutes_to_kickoff": 12,
                            "kickoff_buffer_min": 30}))
        # Placeholder / not-started statuses are not live evidence.
        for bad in ("None", "null", "Not start", "not started", " "):
            self.assertFalse(ex({"reason": "already_started:" + bad}), bad)
        self.assertTrue(ex({"reason": "already_started:Live",
                            "match_status": "Live"}))
        self.assertFalse(ex({"reason": "already_started:Live",
                             "match_status": "Not start"}))

    def test_counted_bind_drops_excludes_mint_candidates(self):
        drops = [
            {"eventId": "e1", "stage": "bind", "reason": "x"},
            {"eventId": "e2", "stage": "mint", "reason": "x"},
            {"eventId": "e3", "stage": "mint", "reason": "x"},
            {"eventId": "e4", "stage": "backfill", "reason": "x"},
            {"eventId": "e5", "stage": "post_backfill_gate",
             "reason": "x"},
            {"eventId": "e6", "reason": "x"},
        ]
        counted = RC.counted_bind_drops(drops, {"e1", "e2", "e6"})
        self.assertEqual([d["eventId"] for d in counted],
                         ["e1", "e2", "e6"])
        # Unknown counted set fails closed: mint drops still count.
        counted = RC.counted_bind_drops(drops, set())
        self.assertEqual([d["eventId"] for d in counted],
                         ["e1", "e2", "e3", "e6"])

    def test_printed_rate_scope_stamp_and_exempt_clamp(self):
        note = RC.drop_rate_note(85, 133, exempt=999)
        self.assertIn("85 evidenced", note)
        self.assertIn("non-exempt 0/218", note)
        self.assertIn("scope: counted bind/mint leg instances; "
                      "backfill candidates excluded", note)
        self.assertIn("scope:", RC.drop_rate_note(1, 99))

    def test_bind_audit_carries_match_status_and_minutes(self):
        payload = {"bizCode": 10000, "data": dict(
            PAYLOAD["data"], matchStatus="Live")}
        sel, reason, audit = BSA.bind_leg(
            leg(outcome="Away (0:1)"),
            {"sr:match:76234264": payload}, {})
        self.assertIsNone(sel)
        self.assertEqual(reason, "already_started:Live")
        self.assertEqual(audit.get("match_status"), "Live")
        sel, reason, audit = BSA.bind_leg(
            leg(), {"sr:match:76234264": PAYLOAD}, {})
        self.assertIsNone(reason)
        self.assertIn("minutes_to_kickoff", audit)
        self.assertEqual(sel.get("_match_status"), "Not start")
        self.assertIn("_minutes_to_kickoff", sel)
        self.assertIn("_kickoff_buffer_min", sel)

    def test_refill_mint_drop_carries_audit_fields(self):
        cand = leg(eventId="e9", kickoff_wat="2026-12-16T12:05:00+01:00")

        def binder(l):
            return ({"eventId": "e9", "odds": 1.5, "_match": "A v B",
                     "_market": "Handicap", "_outcome": "Away (+1.0)",
                     "_market_id": "16",
                     "_kickoff_wat": "2026-12-16T10:05:00+01:00",
                     "_analysed_kickoff_wat": l.get("kickoff_wat"),
                     "_live_estimate_start_time": None,
                     "_live_estimate_start_time_ms": None,
                     "_minutes_to_kickoff": 5.0,
                     "_kickoff_buffer_min": 30,
                     "_match_status": "Not start"},
                    None, {"minutes_to_kickoff": 5.0,
                           "kickoff_buffer_min": 30,
                           "match_status": "Not start"})

        from datetime import datetime, timezone
        out = BSA.refill_slip(
            [], [cand], binder, want_legs=1, max_legs=1,
            now=datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc))
        self.assertEqual(len(out["drops"]), 1)
        drop = out["drops"][0]
        self.assertEqual(drop["stage"], "mint")
        self.assertEqual(drop.get("minutes_to_kickoff"), 5.0)
        self.assertEqual(drop.get("kickoff_buffer_min"), 30)
        self.assertEqual(drop.get("match_status"), "Not start")
        self.assertIn("not_offered_rechecked", drop)


if __name__ == "__main__":
    unittest.main()
