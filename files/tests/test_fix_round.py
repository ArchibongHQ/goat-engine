#!/usr/bin/env python3
"""Fix-round tests (weekly-review pre-landing review, 6 Dec 2026).

Covers the review issues fixed in this round: M1 (booking 0-leg check
dead on re-runs), M2 (delivery gate on malformed items), M3 (gate /
--emit-withheld disagreement), M7 (price-collapse digest + unified
lookup + placeholder flag), M8 (scoring re-run guard), M9 (closing
re-derivation over a time-mixed book), C5 (merged scoring.py).

Runs against the repo copies in files/ (never the live files).
Usage: python3 tests/test_fix_round.py
Exit 0 = all pass. Stdlib unittest only.
"""
import inspect
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

import book_main_slips  # noqa: E402  (import check + M1 helpers)
import booking_checks  # noqa: E402
import delivery_gate  # noqa: E402
import price_collapse_alert as alert_mod  # noqa: E402
import scoring  # noqa: E402
import scoring_rerun_guard as guard  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
KO = "2026-12-05T16:00:00Z"


def _leg(event="sr:match:1"):
    return {"eventId": event, "match": "A v B", "bound_market": "Over/Under",
            "bound_outcome": "Over 2.5", "bound_odds": 1.5}


def _entry(code, booked, legs=None):
    return {"code": code, "requested": max(booked, 1), "booked": booked,
            "totalOdds": 2.0 if code else None,
            "booked_legs": legs if legs is not None else
            ([_leg()] * booked if booked else []),
            "unmatched": [], "error": None}


class TestC5MergedScoring(unittest.TestCase):
    def test_both_slices_features_present(self):
        # Slice B: snapshot books + alert collection on score_board.
        sig = inspect.signature(scoring.score_board)
        self.assertIn("snapshot_books", sig.parameters)
        self.assertIn("collect_alerts", sig.parameters)
        # Slice C: coverage floor + scoring_status + rerun marker.
        self.assertEqual(scoring.SCORE_COVERAGE_FLOOR, 0.80)
        st = scoring.scoring_status(
            {"coverage": {"outcomes_coverage": 0.5333}},
            run_date="2026-12-05")
        self.assertTrue(st["rerun_required"])
        self.assertEqual(st["rerun_due"], "2026-12-06 06:00 WAT")
        self.assertTrue(callable(scoring.write_rerun_marker))
        self.assertTrue(callable(scoring.closing_entry_for_pick))
        self.assertTrue(callable(scoring.load_snapshot_books))

    def test_score_board_accepts_both_params_together(self):
        rows, summary = scoring.score_board(
            [], {}, {}, closing_rows=[], snapshot_books=[],
            collect_alerts=[])
        self.assertEqual(rows, [])
        # score_board itself does not write scoring_status (main does);
        # the point is the merged signature accepts both params at once.


class TestM1ZeroLegOnRerun(unittest.TestCase):
    def test_booked_gt0_empty_legs_rejected(self):
        # The 5 Dec re-run shape: code + booked 4, booked_legs [].
        log = {"hundred_odds": _entry("AAAAAA", 4, [])}
        cleaned, rej, _ = booking_checks.validate_booking_log(log)
        self.assertIsNone(cleaned["hundred_odds"]["code"])
        self.assertEqual(len(rej), 1)
        self.assertIn("booked_legs empty", rej[0]["reason"])

    def test_booked_gt0_empty_legs_with_early_evidence_kept(self):
        log = {"hundred_odds": _entry("AAAAAA", 4, [])}
        cleaned, rej, _ = booking_checks.validate_booking_log(
            log, early_booked_legs={"hundred_odds": [_leg()] * 4})
        self.assertEqual(cleaned["hundred_odds"]["code"], "AAAAAA")
        self.assertEqual(len(cleaned["hundred_odds"]["booked_legs"]), 4)
        self.assertEqual(rej, [])

    def test_journaled_slip_carries_legs_on_rerun(self):
        # Mint-time journal entry stores the legs; the skip-path entry
        # copies them; validation then keeps the slip.
        code_info = {"code": "AAAAAA", "loadUrl": "https://x/?shareCode=AAAAAA"}
        legs = [_leg("sr:match:1"), _leg("sr:match:2"),
                _leg("sr:match:3"), _leg("sr:match:4")]
        jentry = book_main_slips.journal_slip_entry(
            code_info, 4, 2.0, booked_legs=legs)
        self.assertEqual(len(jentry["booked_legs"]), 4)
        skip = book_main_slips.skip_entry_from_journal(jentry, 4)
        self.assertEqual(skip["code"], "AAAAAA")
        self.assertEqual(len(skip["booked_legs"]), 4)
        self.assertEqual(skip["booked"], 4)
        cleaned, rej, _ = booking_checks.validate_booking_log(
            {"hundred_odds": skip})
        self.assertEqual(cleaned["hundred_odds"]["code"], "AAAAAA")
        self.assertEqual(rej, [])

    def test_old_journal_without_legs_still_rejected(self):
        # A journal written before M1 has no booked_legs: the skip entry
        # carries [] and validation rejects it unless evidence is found.
        skip = book_main_slips.skip_entry_from_journal(
            {"code": "AAAAAA", "loadUrl": "https://x/", "booked": 4,
             "totalOdds": 2.0}, 4)
        self.assertEqual(skip["booked_legs"], [])
        cleaned, rej, _ = booking_checks.validate_booking_log(
            {"hundred_odds": skip})
        self.assertIsNone(cleaned["hundred_odds"]["code"])
        self.assertEqual(len(rej), 1)

    def test_leg_record_shape(self):
        s = {"eventId": "sr:match:9", "_match": "A v B",
             "_market": "Over/Under", "_outcome": "Over 2.5",
             "odds": 1.5, "_analysed_odds": 1.6}
        self.assertEqual(book_main_slips.leg_record(s), {
            "eventId": "sr:match:9", "match": "A v B",
            "bound_market": "Over/Under", "bound_outcome": "Over 2.5",
            "bound_odds": 1.5, "analysed_odds": 1.6})


class TestM2GateMalformedItems(unittest.TestCase):
    def _decide(self, checklist):
        with tempfile.TemporaryDirectory() as td:
            if checklist is not None:
                with open(os.path.join(td, "checklist.json"), "w") as f:
                    json.dump(checklist, f)
            return delivery_gate.decide(td)

    def test_non_dict_item_withheld_not_crash(self):
        d, r = self._decide({"validator_exit": 0, "validator_complete": True,
                             "items": ["FAIL"]})
        self.assertEqual(d, "WITHHELD")
        self.assertTrue(any("not an object" in x for x in r))

    def test_null_item_withheld_not_crash(self):
        d, r = self._decide({"validator_exit": 0, "validator_complete": True,
                             "items": [None]})
        self.assertEqual(d, "WITHHELD")

    def test_empty_items_withheld_on_zero_evidence(self):
        d, r = self._decide({"validator_exit": 0, "validator_complete": True,
                             "items": []})
        self.assertEqual(d, "WITHHELD")
        self.assertTrue(any("no items" in x for x in r))


class TestM3GenericWithheldPage(unittest.TestCase):
    def _run_gate(self, td, checklist):
        if checklist is not None:
            with open(os.path.join(td, "checklist.json"), "w") as f:
                json.dump(checklist, f)
        ledger = os.path.join(td, "ledger.json")
        rc = subprocess.run(
            [sys.executable, os.path.join(FILES_DIR, "delivery_gate.py"),
             td, "--emit-withheld", "--run-date", "2026-12-05",
             "--ledger", ledger],
            capture_output=True, text=True, cwd=FILES_DIR).returncode
        return rc

    def test_all_pass_but_withheld_emits_generic_page(self):
        # validator_exit null + all-PASS items: gate WITHHELDs, and a
        # generic WITHHELD page must exist (previously: nothing emitted).
        with tempfile.TemporaryDirectory() as td:
            checklist = {"validator_exit": None, "items": [
                {"id": "an-no-under", "title": "t", "rule": "",
                 "blocking": True, "status": "PASS", "evidence": ""}]}
            rc = self._run_gate(td, checklist)
            self.assertEqual(rc, 3)
            self.assertTrue(os.path.exists(
                os.path.join(td, "withheld.html")))
            self.assertTrue(os.path.exists(
                os.path.join(td, "withheld_2026-12-05.json")))
            with open(os.path.join(td, "withheld.html")) as f:
                page = f.read()
            self.assertIn("Board withheld", page)
            self.assertIn("no validator result", page)

    def test_missing_checklist_emits_generic_page(self):
        with tempfile.TemporaryDirectory() as td:
            rc = self._run_gate(td, None)
            self.assertEqual(rc, 3)
            self.assertTrue(os.path.exists(
                os.path.join(td, "withheld.html")))
            with open(os.path.join(td, "withheld.html")) as f:
                self.assertIn("no checklist.json", f.read())


class TestM7DigestAndLookup(unittest.TestCase):
    def test_digest_written_and_names_suspect(self):
        alerts = [{
            "fixture": "RB Leipzig v Mainz", "market": "Home O/U",
            "outcome": "Over 0.5", "analysis_odds": 1.08,
            "closing_odds": 5.0, "move_against_pct": 362.96,
            "clv_log": -1.53, "closing_usable": False,
            "suspect_suspended_placeholder": True}]
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "price_collapse_digest_2026-12-05.md")
            out = alert_mod.write_digest(alerts, path, "2026-12-05")
            self.assertEqual(out, path)
            with open(path) as f:
                text = f.read()
            self.assertIn("DIGEST ONLY", text)
            self.assertIn("SUSPECT PLACEHOLDER", text)
            self.assertIn("pending Peter", text)

    def test_digest_with_no_alerts(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "d.md")
            alert_mod.write_digest([], path, "2026-12-05")
            with open(path) as f:
                self.assertIn("No pick", f.read())

    def test_placeholder_flag_fires_on_contradicting_ticks(self):
        pick = {"eventId": "sr:match:1", "market": "Home O/U",
                "market_family": "team_totals", "market_id": "19",
                "specifier": "total=0.5", "outcome": "Over 0.5",
                "odds": 1.08, "kickoff_wat": KO}
        entry = {"odds": 5.0, "retrieved_at": "2026-12-05T15:58:00Z",
                 "usable": False}
        rows = [
            {"eventId": "sr:match:1", "market": "Home O/U",
             "market_id": "19", "specifier": "total=0.5",
             "outcome": "Over 0.5", "odds_closing": 1.02,
             "seen_at": "2026-12-05T15:14:00Z"},
            {"eventId": "sr:match:1", "market": "Home O/U",
             "market_id": "19", "specifier": "total=0.5",
             "outcome": "Over 0.5", "odds_closing": 1.01,
             "seen_at": "2026-12-05T15:23:00Z"},
        ]
        alert = {"alert": "x"}
        alert_mod.flag_suspect_placeholder(alert, pick, entry, rows)
        self.assertTrue(alert["suspect_suspended_placeholder"])

    def test_placeholder_flag_quiet_on_gradual_drift(self):
        pick = {"eventId": "sr:match:1", "market": "Home O/U",
                "market_family": "team_totals", "market_id": "19",
                "specifier": "total=0.5", "outcome": "Over 0.5",
                "odds": 1.41, "kickoff_wat": KO}
        entry = {"odds": 4.2, "retrieved_at": "2026-12-05T15:58:00Z",
                 "usable": False}
        rows = [
            {"eventId": "sr:match:1", "market": "Home O/U",
             "market_id": "19", "specifier": "total=0.5",
             "outcome": "Over 0.5", "odds_closing": 1.41,
             "seen_at": "2026-12-05T15:14:00Z"},
            {"eventId": "sr:match:1", "market": "Home O/U",
             "market_id": "19", "specifier": "total=0.5",
             "outcome": "Over 0.5", "odds_closing": 2.2,
             "seen_at": "2026-12-05T15:40:00Z"},
        ]
        alert = {"alert": "x"}
        alert_mod.flag_suspect_placeholder(alert, pick, entry, rows)
        self.assertFalse(alert["suspect_suspended_placeholder"])

    def test_cli_lookup_matches_scoring_lookup(self):
        # Same pick + same sources: the CLI lookup (unified, M7) must
        # return the same entry scoring.closing_entry_for_pick returns.
        import clv as clv_mod
        pick = {"eventId": "sr:match:1", "verdict": "SELECTION",
                "market": "Double Chance", "market_family": "double_chance",
                "market_id": "10", "specifier": "", "outcome": "Home or Draw",
                "odds": 1.20, "kickoff_wat": KO}
        cp = {"sr:match:1": [{"market": "Double Chance", "market_id": "10",
                              "specifier": "", "outcome": "Home or Draw",
                              "odds": 1.25, "retrieved_at": "2026-12-05T15:30:00Z",
                              "usable": False, "usable_why": "old stamp"}]}
        jl = [{"eventId": "sr:match:1", "market": "Double Chance",
               "market_id": "10", "specifier": "", "outcome": "Home or Draw",
               "odds_closing": 1.30, "seen_at": "2026-12-05T15:45:00Z",
               "usable": True, "usable_why": "trio"}]
        cli_entry = alert_mod.closing_entry_for_pick_simple(pick, cp, jl)
        scoring_entry, _ = scoring.closing_entry_for_pick(pick, cp, jl)
        self.assertEqual(cli_entry["odds"], scoring_entry["odds"])
        self.assertEqual(cli_entry["usable"], scoring_entry["usable"])


class TestM8RerunGuard(unittest.TestCase):
    def _scores_dir(self, coverage, marker=None):
        td = tempfile.mkdtemp()
        scores = {"summary": {"coverage": {"outcomes_coverage": coverage}},
                  "scoring_status": {
                      "complete": coverage >= 0.80,
                      "outcomes_coverage": coverage,
                      "rerun_required": coverage < 0.80,
                      "rerun_due": "2026-12-06 06:00 WAT"}}
        with open(os.path.join(td, "scores.json"), "w") as f:
            json.dump(scores, f)
        if marker is not None:
            with open(os.path.join(td, "scoring_rerun_needed.json"),
                      "w") as f:
                json.dump(marker, f)
        return td

    def test_fresh_scores_beats_stale_marker(self):
        # Complete scores.json + a stale marker: no re-run (was: due).
        td = self._scores_dir(0.9, marker={"outcomes_coverage": 0.5,
                                           "rerun_due": "2026-12-06 06:00 WAT"})
        due, reason = guard.rerun_due(td)
        self.assertFalse(due)
        self.assertIn("complete", reason)

    def test_marker_only_when_scores_missing(self):
        td = tempfile.mkdtemp()
        with open(os.path.join(td, "scoring_rerun_needed.json"), "w") as f:
            json.dump({"outcomes_coverage": 0.5,
                       "rerun_due": "2026-12-06 06:00 WAT"}, f)
        due, _ = guard.rerun_due(td)
        self.assertTrue(due)

    def test_marker_only_when_scores_unreadable(self):
        td = tempfile.mkdtemp()
        with open(os.path.join(td, "scores.json"), "w") as f:
            f.write("{not json")
        with open(os.path.join(td, "scoring_rerun_needed.json"), "w") as f:
            json.dump({"outcomes_coverage": 0.5,
                       "rerun_due": "2026-12-06 06:00 WAT"}, f)
        due, _ = guard.rerun_due(td)
        self.assertTrue(due)

    def test_printed_command_includes_results_fetch(self):
        td = self._scores_dir(0.5333)
        r = subprocess.run(
            [sys.executable, os.path.join(FILES_DIR, "scoring_rerun_guard.py"),
             td], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("results_fetch.py", r.stdout)
        self.assertIn("scoring.py", r.stdout)
        # The fetch must come before the score in the printed commands.
        self.assertLess(r.stdout.index("results_fetch.py"),
                        r.stdout.index("scoring.py --run-dir"))

    def test_complete_exit_2_documented_as_success(self):
        td = self._scores_dir(0.8878)
        r = subprocess.run(
            [sys.executable, os.path.join(FILES_DIR, "scoring_rerun_guard.py"),
             td], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("treat exit 2 as success", r.stdout)


class TestM9SameTickRederivation(unittest.TestCase):
    def _book_rows(self, own_seen, partner_seen):
        import clv as clv_mod
        rows = [
            {"eventId": "sr:match:2", "market": "Home O/U", "market_id": "19",
             "specifier": "total=0.5", "outcome": "Over 0.5",
             "odds_closing": 1.14, "seen_at": own_seen,
             "kickoff_utc": KO, "usable": False, "usable_why": "x"},
            {"eventId": "sr:match:2", "market": "Home O/U", "market_id": "19",
             "specifier": "total=0.5", "outcome": "Under 0.5",
             "odds_closing": 5.50, "seen_at": partner_seen,
             "kickoff_utc": KO, "usable": False, "usable_why": "x"},
        ]
        return scoring._event_book_rows(
            {}, rows, "sr:match:2", clv_mod.parse_utc(KO))

    def _pick(self):
        return {"eventId": "sr:match:2", "market": "Home O/U",
                "market_family": "team_totals", "market_id": "19",
                "specifier": "total=0.5", "outcome": "Over 0.5",
                "odds": 1.10, "kickoff_wat": KO}

    def test_pair_at_same_tick_still_rescues(self):
        book = self._book_rows("2026-12-05T15:30:00Z", "2026-12-05T15:30:00Z")
        red = scoring._rederive_usable(self._pick(), book)
        self.assertIsNotNone(red)
        self.assertTrue(red["usable"])
        self.assertEqual(red["odds"], 1.14)

    def test_pair_at_different_ticks_does_not_rescue(self):
        # Partner leg from a later tick never coexisted with the pick's
        # price at the earlier tick: no re-derived close.
        book = self._book_rows("2026-12-05T15:30:00Z", "2026-12-05T15:45:00Z")
        self.assertIsNone(scoring._rederive_usable(self._pick(), book))


if __name__ == "__main__":
    unittest.main(verbosity=2)
