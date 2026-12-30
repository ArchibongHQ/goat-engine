"""F-351 slice B: booking backfill, checklist, ledger, headings.

Mocked binder only -- no live booking calls.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import build_telegram_codes_message as telegram  # noqa: E402
import create_whatsapp_jobs as wa  # noqa: E402
import delivery_ledger as ledger  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402


def leg(eid, odds=1.5, penalty=0, edge=5.0, family="totals",
        kickoff="2027-12-12T21:00:00+01:00", market="Over/Under",
        outcome="Over 1.5", market_id="18", specifier="total=1.5"):
    return {
        "eventId": eid, "home": f"H{eid}", "away": f"A{eid}",
        "league": "League", "level": "Senior", "kickoff_wat": kickoff,
        "verdict": "SELECTION", "market": market, "market_family": family,
        "market_id": market_id, "specifier": specifier, "outcome": outcome,
        "odds": odds, "confidence": 70.0, "raw_prob": 70.0,
        "value_edge": edge, "raw_edge": edge,
        "combined_score": 50.0 + edge,
        "ranking_penalty_pts": float(penalty),
        "combined_score_labelled": 50.0 + edge - penalty,
        "gate_labels": ["negative_ev"] * int(penalty // 25),
        "bookAs": {"market_id": market_id, "market_name": market,
                   "specifier": specifier, "selection_desc": outcome},
    }


def sel(l, odds=None):
    return {"eventId": l["eventId"], "gameId": "1",
            "marketId": str(l["market_id"]),
            "specifier": l.get("specifier") or "",
            "outcomeId": "9", "odds": odds if odds is not None else l["odds"],
            "_match": f"{l['home']} v {l['away']}", "_market": l["market"],
            "_outcome": l["outcome"], "_market_id": str(l["market_id"]),
            "_analysed_odds": l["odds"], "_kickoff_wat": l["kickoff_wat"]}


class TestBackfill(unittest.TestCase):
    def test_refills_top_n_from_penalty_ranked_pool(self):
        current = [(leg("e1"), sel(leg("e1"))), (leg("e2"), sel(leg("e2")))]
        pool = [leg("e9", penalty=75, edge=99), leg("e8", penalty=0, edge=1),
                leg("e7", penalty=25, edge=50)]
        bound_calls = []

        def binder(l):
            bound_calls.append(l["eventId"])
            return sel(l), None, {}

        out = booker.refill_slip(current, pool, binder, want_legs=4,
                                 max_legs=5)
        self.assertEqual([l["eventId"] for l, _ in out["legs"]],
                         ["e1", "e2", "e8", "e7"])
        self.assertEqual(bound_calls, ["e8", "e7"])
        self.assertIsNone(out["shortfall"])

    def test_band_refill_iterates_past_drops_to_floor_under_ceiling(self):
        # Requested count is the cap: backfill replaces the dropped
        # leg and reaches the floor at exactly want_legs legs.
        base = leg("e1", odds=10.0)
        current = [(base, sel(base))]
        # e2 carries the highest EV lower bound so doctrine EV
        # ranking tries it first and its drop is iterated past.
        pool = [leg("e2", odds=19.0), leg("e3", odds=12.0),
                leg("e4", odds=2.0), leg("e5", odds=2.0)]
        drops = {"e2": "BOOK_AS_NOT_OFFERED"}

        def binder(l):
            if l["eventId"] in drops:
                return None, drops[l["eventId"]], {}
            return sel(l), None, {}

        out = booker.refill_slip(current, pool, binder, want_legs=2,
                                 floor=100.0, ceiling=200.0, max_legs=40)
        total = 1.0
        for _, s in out["legs"]:
            total *= s["odds"]
        self.assertGreaterEqual(total, 100.0)
        self.assertLess(total, 200.0)
        self.assertEqual(len(out["legs"]), 2)
        self.assertEqual([d["eventId"] for d in out["drops"]], ["e2"])
        self.assertIsNone(out["shortfall"])

    def test_ceiling_skips_leg_that_would_breach_and_tries_later(self):
        base = leg("e1", odds=2.72)
        pool = [leg("e2", odds=1.60), leg("e3", odds=1.20)]
        out = booker.refill_slip([(base, sel(base))], pool,
                                 lambda l: (sel(l), None, {}),
                                 want_legs=2, floor=3.0, ceiling=4.0,
                                 max_legs=5)
        self.assertEqual([l["eventId"] for l, _ in out["legs"]], ["e1", "e3"])

    def test_buffer_dedup_one_per_fixture_and_halves_cap(self):
        now = datetime(2026, 12, 12, 17, 47, tzinfo=timezone.utc)
        soon = (now + timedelta(minutes=20)).isoformat()
        current_legs = [leg(f"c{i}", family="halves",
                            market="1st Half - Over/Under") for i in range(3)]
        current = [(l, sel(l)) for l in current_legs]
        pool = [
            leg("c0"),                       # already on slip (fixture)
            leg("soon", kickoff=soon),       # inside 30-min buffer
            leg("h1", family="halves", market="1st Half - Over/Under"),
            leg("n1"), leg("n2"), leg("n3"), leg("n4"), leg("n5"), leg("n6"),
        ]
        out = booker.refill_slip(current, pool,
                                 lambda l: (sel(l), None, {}),
                                 want_legs=9, max_legs=10, now=now)
        ids = [l["eventId"] for l, _ in out["legs"]]
        self.assertNotIn("soon", ids)
        self.assertEqual(len(ids), len(set(ids)))
        halves = sum(1 for l, _ in out["legs"]
                     if l["market_family"] == "halves")
        self.assertLessEqual(halves / len(ids), 0.35 + 1e-9)

    def test_pool_exhausted_shortfall_is_explicit(self):
        out = booker.refill_slip([], [leg("e1")],
                                 lambda l: (None, "kickoff_too_close", {}),
                                 want_legs=5, max_legs=5)
        self.assertEqual(out["legs"], [])
        self.assertIn("shortfall", out["shortfall"])
        self.assertIn("pool exhausted", out["shortfall"])

    def test_not_offered_rechecked_once_before_drop(self):
        calls = []

        def binder(l):
            calls.append(l["eventId"])
            if len(calls) == 1:
                return None, "BOOK_AS_NOT_OFFERED", {}
            return sel(l), None, {}

        s, reason, audit = booker.bind_with_not_offered_recheck(
            leg("meknes"), binder)
        self.assertIsNotNone(s)
        self.assertIsNone(reason)
        self.assertEqual(len(calls), 2)
        self.assertTrue(audit.get("not_offered_rechecked"))

    def test_drop_summary_unique_instances_fixtures(self):
        drops = []
        # 29 unique tuples / 46 instances / 24 fixtures shape, scaled:
        for i in range(4):
            drops.append({"eventId": f"e{i}", "market_id": "1",
                          "specifier": "", "outcome": "Home",
                          "reason": "kickoff_too_close", "slip": "a"})
        drops.append({"eventId": "e0", "market_id": "1", "specifier": "",
                      "outcome": "Home", "reason": "kickoff_too_close",
                      "slip": "b"})
        drops.append({"eventId": "e0", "market_id": "2", "specifier": "",
                      "outcome": "Over", "reason": "BOOK_AS_NOT_OFFERED",
                      "slip": "b", "stage": "mint"})
        summary = booker.drop_summary(drops)
        self.assertEqual(summary["unique_tuples"], 5)
        self.assertEqual(summary["instances"], 6)
        self.assertEqual(summary["fixtures"], 4)
        self.assertEqual(summary["mint_instances"], 1)

    def test_kickoff_audit_records_live_estimate_start(self):
        l = leg("e1")
        est_ms = int(datetime(2026, 12, 12, 17, 55,
                              tzinfo=timezone.utc).timestamp() * 1000)
        ok, reason, audit = booker.kickoff_check(
            l, {"estimateStartTime": est_ms},
            now=datetime(2026, 12, 12, 17, 47, tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertEqual(reason, "kickoff_too_close")
        self.assertEqual(audit["live_estimate_start_time_ms"], est_ms)
        self.assertIn("2026-12-12T17:55", audit["live_estimate_start_time"])


class TestBackfillCandidateAccounting(unittest.TestCase):
    """F-362 (14 Dec 2026): a backfill candidate tried and dropped
    before it could be added rides in unmatched but is in neither
    requested nor backfill_added, so the booker records
    backfill_candidates_dropped and the checklist identity is
    requested + backfill_added + backfill_candidates_dropped
    - booked == len(unmatched)."""

    def test_refill_counts_candidate_drops_separately_from_added(self):
        base = leg("e1")
        pool = [leg("e2"), leg("e3")]

        def binder(l):
            if l["eventId"] == "e2":
                return None, "BOOK_AS_NOT_OFFERED", {}
            return sel(l), None, {}

        out = booker.refill_slip([(base, sel(base))], pool, binder,
                                 want_legs=2, max_legs=5)
        self.assertEqual([l["eventId"] for l in out["added"]], ["e3"])
        self.assertEqual(out["candidates_dropped"], 1)
        self.assertEqual([d["stage"] for d in out["drops"]],
                         ["backfill"])
        # The identity the checklist checks, for a slip that
        # requested 2 (e1 + one bind-dropped original), backfilled
        # e3, dropped candidate e2 and booked 2:
        # 2 + 1 + 1 - 2 == 2 unmatched (bind drop + candidate).
        self.assertEqual(2 + len(out["added"])
                         + out["candidates_dropped"] - 2, 2)

    def test_booker_records_candidate_count_on_every_entry(self):
        # Source pin: every production-caller entry shape
        # (empty final, refused, booked or held) and the
        # codes.json entry carry the count, so no path can
        # silently revert to the pre-F-362 identity.
        # Test-change-reason: old booking loop deleted in the
        # serial slot; entry shapes now come from caller rows.
        src = open(os.path.join(FILES, "book_slips_api.py")).read()
        self.assertGreaterEqual(
            src.count('"backfill_candidates_dropped"'), 6)
        self.assertIn("run_production_booking", src)


class TestLegFieldsAndGate(unittest.TestCase):
    def test_slips_document_legs_carry_penalty_fields(self):
        built = {"top_5": {"legs": [leg("e1", penalty=25)],
                           "combined_odds": 1.5, "notes": [],
                           "display_name": "Top 5"}}
        doc = slip_builder.slips_document(built)
        got = doc["slips"][0]["legs"][0]
        self.assertEqual(got["ranking_penalty_pts"], 25.0)
        self.assertIn("combined_score_labelled", got)

    def test_build_report_leg_fields_carry_penalty_fields(self):
        import build_report
        got = build_report._leg_object(leg("e1", penalty=50))
        self.assertEqual(got["ranking_penalty_pts"], 50.0)
        self.assertIn("combined_score_labelled", got)

    def test_board_gate_fallthrough_count_names_fixtures(self):
        import board_gate
        report = {"counts": {"fallthroughs": 0}, "fallthroughs": []}
        board_gate._record_fallthrough(
            report, {"eventId": "e1", "home": "H", "away": "A",
                     "board_gate_fallthrough": {"from": {}, "violations": []}})
        board_gate._record_fallthrough(
            report, {"eventId": "e1", "home": "H", "away": "A",
                     "board_gate_fallthrough": {"from": {}, "violations": []}})
        self.assertEqual(report["counts"]["fallthroughs"], 1)
        self.assertEqual(report["fallthroughs"][0]["fixture"], "H v A")


class TestChecklistRankAndStory(unittest.TestCase):
    def test_cplus_rank_key_penalty_then_haircut_edge(self):
        clean_low = leg("e1", penalty=0, edge=1.0)
        labelled_high = leg("e2", penalty=25, edge=99.0)
        corners = leg("e3", penalty=0, edge=20.0, family="corners",
                      market="Corners - Over/Under", outcome="Over 9.5")
        keys = [run_checklist.cplus_rank_key(x) for x in
                (clean_low, corners, labelled_high)]
        # corners haircut 12.6 -> haircut edge below clean_low's base;
        # labelled leg last despite highest printed edge.
        self.assertEqual(keys, sorted(keys))
        self.assertLess(run_checklist.cplus_rank_key(clean_low),
                        run_checklist.cplus_rank_key(labelled_high))

    def test_story_rules_scoped_to_board_fixtures(self):
        # run_checklist passes board_ids; off-board defect is WARN-side.
        src = open(os.path.join(FILES, "run_checklist.py")).read()
        self.assertIn("board_ids=", src)
        self.assertIn("off-board", src)


class TestLedgerAndHeadings(unittest.TestCase):
    def test_whatsapp_bodies_self_record_all_three(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("report.html", "all_fixtures_2026-12-12.html",
                         "feeling_lucky_message.txt"):
                with open(os.path.join(d, name), "w") as f:
                    f.write("x")
            with open(os.path.join(d, "codes.json"), "w") as f:
                json.dump({"codes": {"3 odds": "ABC123"}, "slips": [
                    {"category": "three_odds", "display_name": "3 odds",
                     "code": "ABC123", "legs": 5,
                     "combined_odds": 3.1}]}, f)
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump({"verdicts": []}, f)
            board = wa.build_board_body(d, "2026-12-12", False)
            fx = wa.build_fixtures_body(d, "2026-12-12")
            fl = wa.build_feeling_lucky_body(d, "2026-12-12")
        for body, artifact in ((board, "whatsapp_board"),
                               (fx, "all_fixtures"),
                               (fl, "feeling_lucky")):
            self.assertIn("record-delivery", body)
            self.assertIn(artifact, body)
            self.assertIn("completeness", body)

    def test_completeness_flags_missing_whatsapp(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ledger.json")
            ledger.init_ledger(path)
            ledger.record_channel_delivery(
                path, "2026-12-12", "whatsapp:chat", "whatsapp_board",
                "job fired")
            out = ledger.delivery_completeness(path, "2026-12-12")
        missing = {(m["family"]) for m in out["missing"]}
        self.assertEqual(missing, {"all_fixtures", "feeling_lucky"})
        self.assertFalse(out["ok"])

    def test_main_chat_recorded_after_presentation(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ledger.json")
            ledger.init_ledger(path)
            for name in ("main_chat_board_delivery.txt", "report.html",
                         "all_fixtures_2026-12-12.html"):
                open(os.path.join(d, name), "w").write(name)
            out = ledger.record_main_chat_presentation(
                path, "2026-12-12", "mainchat",
                ["codes_text", "report.html", "all_fixtures"],
                "presented in main chat 17:52 WAT", run_dir=d)
            again = ledger.record_main_chat_presentation(
                path, "2026-12-12", "mainchat",
                ["codes_text", "report.html", "all_fixtures"],
                "presented in main chat 17:52 WAT", run_dir=d)
        self.assertEqual(set(out), {"codes_text", "report.html",
                                    "all_fixtures"})
        self.assertTrue(all(v.get("deduplicated")
                            for v in again.values()))

    def test_whatsapp_slip_lines_use_achieved_name(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "codes.json"), "w") as f:
                json.dump({"codes": {"51.46 odds": "ABC123"},
                           "slips": [{"category": "hundred_odds",
                                      "display_name": "51.46 odds",
                                      "code": "ABC123", "legs": 5,
                                      "combined_odds": 51.46}]}, f)
            lines = wa.slip_lines(d, "2026-12-12")
        self.assertTrue(any("51.46 odds" in x for x in lines), lines)
        self.assertFalse(any(x.startswith("- hundred_odds") for x in lines))

    def test_telegram_heading_uses_achieved_odds(self):
        with tempfile.TemporaryDirectory() as d:
            date = "2026-12-12"
            slips = {"slips": [{
                "name": "100 odds", "category": "hundred_odds",
                "legs": [leg("e1"), leg("e2")], "combined_odds": 100.21,
                "hit_rate": 0.5}]}
            codes = {"codes": {"51.46 odds": "ABC123"},
                     "slips": [{"category": "hundred_odds",
                                "display_name": "51.46 odds",
                                "code": "ABC123", "legs": 5,
                                "combined_odds": 51.46}]}
            verdicts = {"verdicts": [dict(leg("e1"), verdict="SELECTION")]}
            for name, doc in (("slips.json", slips), ("codes.json", codes),
                              ("verdicts.json", verdicts),
                              (f"booking_{date}.json",
                               {"slips": {"hundred_odds": {
                                   "booked": 5, "totalOdds": 51.46}}})):
                with open(os.path.join(d, name), "w") as f:
                    json.dump(doc, f)
            text = telegram.build(d, date)
        # Test-change-reason: Telegram text cleans dashes to hyphens.
        self.assertIn(
            "51.46 odds - 5 of 2 intended legs\n"
            "SportyBet code: ABC123 - Load: "
            "https://www.sportybet.com/ng/?shareCode=ABC123", text)
        self.assertNotIn(
            "51.46 odds - 5 of 2 intended legs - 51.46 odds", text)
        self.assertNotIn("100 odds - SportyBet code: ABC123", text)

    def test_report_slip_table_heading_uses_booked_name(self):
        import build_report
        slip = {"name": "1000 odds", "category": "thousand_odds",
                "legs": [leg("e1")], "leg_summaries": ["x"],
                "combined_odds": 1113.99, "hit_rate": 0.5, "note": ""}
        html = build_report.slip_table(
            [slip], {"462.66 odds": "XYZ789"},
            booked_names={"thousand_odds": "462.66 odds"})
        self.assertIn("462.66 odds", html)
        self.assertNotIn("1. 1000 odds", html)


class TestSwapPassScoping(unittest.TestCase):
    def test_apply_repairs_clears_stale_swap_ids_and_stamps_pass(self):
        from engine.goat_verifier import _apply_repairs
        verdicts = [
            {"eventId": "e1", "verdict": "SELECTION",
             "verifier_swap_id": "GV-old-001"},
            {"eventId": "e2", "verdict": "SELECTION",
             "verifier_swap_id": "GV-old-002",
             "verifier_pass_id": "old-pass"},
        ]
        records = [{"kind": "label", "event_id": "e1",
                    "swap_id": "GV-new-001", "label": "VERIFIER_FLAG",
                    "run_id": "2026-12-12T17:30", "timestamp": "t"}]
        out, _ = _apply_repairs(verdicts, {"slips": []}, [], records)
        by_id = {v["eventId"]: v for v in out}
        self.assertEqual(by_id["e1"]["verifier_swap_id"], "GV-new-001")
        self.assertEqual(by_id["e1"]["verifier_pass_id"],
                         "2026-12-12T17:30")
        self.assertNotIn("verifier_swap_id", by_id["e2"])
        self.assertNotIn("verifier_pass_id", by_id["e2"])


if __name__ == "__main__":
    unittest.main()
