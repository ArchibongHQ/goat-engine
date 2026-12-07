#!/usr/bin/env python3
"""Tests for the NE14-staged booking driver (book_main_slips.py).

Staging only: the E3 calls are mocked, all writes go to a scratch dir,
and the real run folder is never touched. Covers the regen wiring:
--journal / --out-dir / --regen-time, and the Overnight skip when its
pool is empty (early fixtures kicked off; delivered code KWTDBC stands).
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
NE5 = os.path.expanduser(
    "~/workspace/scratch/neural-engine/ne5-goal-verifier/fullboard4")
sys.path.insert(0, STAGE)
# NE15 landing layout: book_main_slips.py is a run-folder script.
sys.path.insert(0, os.path.join(STAGE, "run-folder"))

import book_main_slips as booker  # noqa: E402

REGEN_TIME = "2026-12-02 08:47:00+01:00"


def fake_selection(x, _cache=None):
    return {
        "eventId": x["eventId"], "gameId": "1", "marketId": "5",
        "specifier": x.get("specifier") or "", "outcomeId": "1",
        "odds": float(x["odds"]), "_match": f"{x['home']} v {x['away']}",
        "_market": x["market"], "_outcome": x["outcome"],
        "_analysed_odds": x["odds"],
    }, None


def fake_create_code(selections):
    return {"code": "FAKE01", "loadUrl": "https://example.invalid/FAKE01",
            "ticket_legs": len(selections)}, {"bizCode": 10000}


class TestBookingDriverRegenWiring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ne14-book-")
        # Scratch run dir: NE5 swapped verdicts (with goal_verifier
        # blocks) as verdicts.json + the real early_codes.json.
        data = json.load(open(os.path.join(
            NE5, "swapped_verdicts_2026-12-02.json")))
        verdicts = data if isinstance(data, list) else data["verdicts"]
        with open(os.path.join(self.tmp, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)
        shutil.copy(os.path.join(RUN, "early_codes.json"),
                    os.path.join(self.tmp, "early_codes.json"))
        self.journal = os.path.join(self.tmp, "regen_journal.json")
        self.out_dir = os.path.join(self.tmp, "regen_out")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dry_run_matches_preview_counts(self):
        argv = ["book_main_slips.py", "--dry-run", "--run-dir", self.tmp,
                "--config", os.path.join(STAGE, "slips_config.json"),
                "--regen-time", REGEN_TIME,
                "--journal", self.journal,
                "--out-dir", self.out_dir]
        with mock.patch.object(sys, "argv", argv):
            rc = booker.main()
        self.assertEqual(rc, 0)
        # Dry-run writes no journal and no booking/codes files (the
        # out-dir itself is created; it stays empty).
        self.assertFalse(os.path.exists(self.journal))
        self.assertEqual(os.listdir(self.out_dir), [])

    def test_book_without_early_codes_file(self):
        # m4 (review, 2 Dec 2026): a missing early_codes.json used to
        # crash the booker with FileNotFoundError before booking
        # anything. It now means "no early codes": with the Overnight
        # pool empty (no never_rebook slip has legs) the run books
        # normally and the Overnight slip is skipped with its code
        # unknown — the existing FATAL still fires when a never_rebook
        # slip WITH legs needs its standing code.
        os.unlink(os.path.join(self.tmp, "early_codes.json"))
        argv = ["book_main_slips.py", "--book", "--run-dir", self.tmp,
                "--config", os.path.join(STAGE, "slips_config.json"),
                "--regen-time", REGEN_TIME,
                "--journal", self.journal,
                "--out-dir", self.out_dir]
        with mock.patch.object(booker, "bind_live",
                               side_effect=fake_selection), \
             mock.patch.object(booker, "create_code",
                               side_effect=fake_create_code), \
             mock.patch.object(sys, "argv", argv):
            rc = booker.main()
        self.assertEqual(rc, 0)
        log = json.load(open(os.path.join(
            self.out_dir, "booking_2026-12-02.json")))
        overnight = log["slips"]["overnight"]
        self.assertEqual(overnight["requested"], 0)
        self.assertIn("pool empty", overnight["error"])

    def test_book_skips_empty_overnight_and_uses_regen_journal(self):
        argv = ["book_main_slips.py", "--book", "--run-dir", self.tmp,
                "--config", os.path.join(STAGE, "slips_config.json"),
                "--regen-time", REGEN_TIME,
                "--journal", self.journal,
                "--out-dir", self.out_dir]
        with mock.patch.object(booker, "bind_live",
                               side_effect=fake_selection), \
             mock.patch.object(booker, "create_code",
                               side_effect=fake_create_code), \
             mock.patch.object(sys, "argv", argv):
            rc = booker.main()
        self.assertEqual(rc, 0)
        log = json.load(open(os.path.join(
            self.out_dir, "booking_2026-12-02.json")))
        self.assertEqual(sorted(log["slips"]),
                         sorted(["three_odds", "hundred_odds",
                                 "thousand_odds", "lottery_ticket",
                                 "twenty_thousand_odds", "defensible_10",
                                 "match_result_10", "halves_10",
                                 "corners_10", "xg_10", "overnight"]))
        overnight = log["slips"]["overnight"]
        # Empty pool: skipped, delivered code stands, no new code minted.
        self.assertEqual(overnight["code"], "KWTDBC")
        self.assertEqual(overnight["requested"], 0)
        self.assertIn("pool empty", overnight["error"])
        # The regen journal holds the booked slips but NOT overnight.
        journal = json.load(open(self.journal))
        self.assertNotIn("overnight", journal["slips"])
        self.assertIn("lottery_ticket", journal["slips"])
        # codes.json in the regen out-dir shows the standing Overnight
        # code; the real run folder's codes.json is untouched.
        codes = json.load(open(os.path.join(self.out_dir, "codes.json")))
        self.assertEqual(codes["codes"]["Overnight"], "KWTDBC")
        real_codes = json.load(open(os.path.join(RUN, "codes.json")))
        self.assertEqual(real_codes["codes"]["Overnight"], "KWTDBC")
        self.assertFalse(os.path.exists(os.path.join(
            self.tmp, "booking_2026-12-02_journal.json")))


class TestBookingDriverLegKeying(unittest.TestCase):
    """NE25: one fixture can carry TWO markets across slips — its
    selected pick and its evaluated totals Over 1.5 line — so the
    binder must key legs by (eventId, market triple), not eventId
    alone. Otherwise the first occurrence wins the dedup and every
    slip holding the fixture books that market."""

    def _verdict(self, i, pick_market, pick_outcome, pick_odds,
                 combined, line_odds=1.30, line_combined=90.0):
        return {
            "eventId": f"sr:match:900000{i:02d}",
            "home": f"Home {i}", "away": f"Away {i}",
            "league": "Synthetic League", "level": "Senior",
            "kickoff_wat": "2026-12-02 20:00:00+01:00",
            "verdict": "SELECTION", "market": pick_market,
            "market_id": "5", "specifier": "",
            "outcome": pick_outcome, "odds": pick_odds,
            "raw_prob": 70.0, "combined_score": combined,
            "confidence": 70, "implied_prob": 50.0, "value_edge": 5.0,
            "thin_data": False, "early_pass_done": False,
            "pivoted": False,
            "score_breakdown": {"edge": 25, "confidence": 70, "data": 70,
                                "lowvar": 85, "news": 70, "total": combined},
            "evaluated_families": {
                "totals": {
                    # Tier 1 calibrated pool (C2/C5, 4 Dec 2026): the
                    # totals reason prices Over 2.5 (edge +5.0) and
                    # Over 1.5, so the fixture rates into three_odds
                    # when the events inventory offers FT Over 1.5
                    # (see _events()). The book test needs >= 3 legs,
                    # so _verdicts() carries three fixtures.
                    "reason": ("Priced: Over 1.5 @1.30 P 72.0% imp "
                               "65.0%; Over 2.5 @2.00 P 50.0% imp 45.0%."),
                    "best_line": {
                        "market": "Over/Under", "market_id": "18",
                        "specifier": "total=1.5", "outcome": "Over 1.5",
                        "odds": line_odds, "raw_prob": 72.0,
                        "combined_score": line_combined, "confidence": 70,
                        "value_edge": 5.0,
                        "score_breakdown": {"edge": 25, "confidence": 70,
                                            "data": 70, "lowvar": 85,
                                            "news": 70,
                                            "total": line_combined}},
                    "combined_score": line_combined, "selected": False}},
            "goal_verifier": {
                "action": "KEEP",
                "agreement": {
                    "agree": True,
                    "story_pick": {"market": "Over/Under",
                                   "outcome": "Over 1.5", "odds": line_odds,
                                   "specifier": "total=1.5"}},
                "evidence_audit": {"verdict": "SUPPORTED"},
                "reason": "no strong disagreement", "swap": None},
        }

    def _verdicts(self):
        # Fixture 1: pick 1X2 Home (defensible_10 via the pick) + a
        # Tier 1 Over 1.5 leg (three_odds via the calibrated pool).
        # Fixture 2: pick Over 1.5 (both slips via the same market —
        # no conflict, though the two legs key differently: the pick
        # carries specifier "" and the Tier 1 leg "total=1.5").
        # Fixture 3: pick 1X2 Home like fixture 1 — the third
        # Tier 1-rated fixture the C2/C5 book test needs (legs >= 3)
        # for three_odds to book at all.
        return [
            self._verdict(1, "1X2", "Home", 2.00, 90.0),
            self._verdict(2, "Over/Under", "Over 1.5", 1.30, 80.0,
                          line_combined=80.0),
            self._verdict(3, "1X2", "Home", 2.00, 70.0,
                          line_combined=70.0),
        ]

    def _events(self):
        # The events inventory for the Tier 1 pool: FT Over 1.5
        # offered at the line odds (strict market id 18) on all
        # three fixtures.
        return [{"eventId": v["eventId"], "home": v["home"],
                 "away": v["away"],
                 "odds": {"markets": [{"id": "18", "name": "Over/Under",
                                       "outcomes": {"Over 1.5": 1.30,
                                                    "Under 1.5": 3.50}}]}}
                for v in self._verdicts()]

    def test_bookable_holds_both_markets_for_one_fixture(self):
        cfg = booker.slip_builder.load_config(
            os.path.join(STAGE, "slips_config.json"))
        _cats, _top10, bookable = booker.categories(
            self._verdicts(), None, cfg, regen_time=REGEN_TIME,
            events=self._events())
        keys = [booker._leg_key(x) for x in bookable]
        fixture1 = [x for x in bookable
                    if x["eventId"] == "sr:match:90000001"]
        self.assertEqual(len(fixture1), 2)
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(
            {x["market"] for x in fixture1}, {"1X2", "Over/Under"})

    def test_each_slip_books_its_own_market(self):
        tmp = tempfile.mkdtemp(prefix="ne25-book-")
        try:
            with open(os.path.join(tmp, "verdicts.json"), "w") as f:
                json.dump({"verdicts": self._verdicts()}, f)
            # The booker loads the events inventory from the run dir
            # for the three_odds Tier 1 pool.
            with open(os.path.join(tmp, "events.json"), "w") as f:
                json.dump(self._events(), f)
            shutil.copy(os.path.join(RUN, "early_codes.json"),
                        os.path.join(tmp, "early_codes.json"))
            journal = os.path.join(tmp, "journal.json")
            out_dir = os.path.join(tmp, "out")
            argv = ["book_main_slips.py", "--book", "--run-dir", tmp,
                    "--config", os.path.join(STAGE, "slips_config.json"),
                    "--regen-time", REGEN_TIME,
                    "--journal", journal, "--out-dir", out_dir]
            with mock.patch.object(booker, "bind_live",
                                   side_effect=fake_selection), \
                 mock.patch.object(booker, "create_code",
                                   side_effect=fake_create_code), \
                 mock.patch.object(sys, "argv", argv):
                rc = booker.main()
            self.assertEqual(rc, 0)
            log = json.load(open(os.path.join(
                out_dir, "booking_2026-12-02.json")))
            three = {b["eventId"]: b for b in
                     log["slips"]["three_odds"]["booked_legs"]}
            self.assertEqual(three["sr:match:90000001"]["bound_market"],
                             "Over/Under")
            self.assertEqual(three["sr:match:90000001"]["bound_outcome"],
                             "Over 1.5")
            defen = {b["eventId"]: b for b in
                     log["slips"]["defensible_10"]["booked_legs"]}
            self.assertEqual(defen["sr:match:90000001"]["bound_market"],
                             "1X2")
            self.assertEqual(defen["sr:match:90000001"]["bound_outcome"],
                             "Home")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
