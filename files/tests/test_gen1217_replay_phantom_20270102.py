"""Slice J: replay phantom verdict rows and merge odds age clock.

Replay of the gen1217 inputs found eight placeholder fixtures.
Merge named eight problems, the Arbiter skipped all eight and no
slip leg carried one, yet all eight stayed selections on the
verdict board. Validator rule R11 failed eight times and the
checklist count item failed with them. Merge also recomputed
odds age at the replay wall clock instead of the stated board
time, so the Arbiter then demanded an odds refresh.

Oracle drops and counts a placeholder id at its scrape boundary
so it can never reach the engine. These inputs are already past
that boundary, so the merge plumbing must do the same work here:
a named no-bet exclusion on the verdict board, never a selection,
with counts that reconcile, and odds age judged at the stated
board time where one is provided.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

PHANTOM = "sr:match:111111114210410"
STATED = "2027-01-02T12:17:00+01:00"
RETRIEVED = "2027-01-02T10:01:58Z"


def phantom_selection(eid=PHANTOM, **extra):
    row = {
        "eventId": eid, "home": "Brightlingsea Regent",
        "away": "Felixstowe & Walton United", "league": "League",
        "level": "Senior", "kickoff_wat": "2027-01-02 16:00:00+01:00",
        "verdict": "SELECTION", "market": "Away O/U",
        "market_family": "team_totals", "outcome": "Over 1.5",
        "specifier": "total=1.5", "odds": 1.76, "confidence": 45.9,
        "value_edge": 1.0, "raw_edge": 1.0, "implied_prob": 54.0,
        "combined_score": 50.0, "slip_eligible": True,
        "placeholder_id": True, "placeholder_markets_bind": True,
        "odds_retrieved_at": RETRIEVED, "odds_age_hours": 99.0,
        "listing_markets": [{"name": "1X2", "outcomes": {
            "Home": 2.75, "Draw": 3.9, "Away": 2.1}}],
        "evaluated_families": {
            "team_totals": {"selected": True, "combined_score": 50.0},
            "totals": {"selected": False, "combined_score": 40.0}},
        "score_breakdown": {"edge": 50, "confidence": 45.9,
                            "data": 60, "lowvar": 50, "news": 50},
        "story_data_100": 60, "news_rows_verified": 2,
        "thin_data": False,
    }
    row.update(extra)
    return row


def named_phantom_no_bet(eid=PHANTOM):
    row = phantom_selection(eid)
    row.update({
        "verdict": "NO_BET", "market": None, "market_family": None,
        "outcome": None, "odds": None, "confidence": None,
        "value_edge": None, "raw_edge": None, "implied_prob": None,
        "combined_score": None, "specifier": "",
        "slip_eligible": False, "placeholder_markets_bind": False,
        "no_bet_reason_code": "phantom_11111111",
        "no_bet_bucket": "phantom_11111111",
        "no_bet_reason": (
            "No bet (phantom_11111111): placeholder 11111111 "
            "eventId with no Sportradar record; excluded from "
            "analysis, never booked."),
    })
    for rec in row["evaluated_families"].values():
        rec["selected"] = False
    return row


class MergePhantomTest(unittest.TestCase):
    def test_eight_phantom_selections_become_named_no_bets(self):
        import goat_merge
        rows = [phantom_selection(
            "sr:match:1111111142104%02d" % i) for i in range(8)]
        report = goat_merge.normalise_board(rows, {}, {}, strict=False)
        self.assertEqual(report["problems"], [], report)
        self.assertEqual(report["counts"]["phantom"], 8, report)
        self.assertEqual(
            sum(1 for r in rows if r["verdict"] == "SELECTION"), 0)
        for row in rows:
            self.assertEqual(row["verdict"], "NO_BET", row)
            self.assertEqual(row["no_bet_reason_code"],
                             "phantom_11111111", row)
            self.assertTrue(row["no_bet_reason"].startswith(
                "No bet (phantom_11111111):"), row)
            self.assertIsNone(row["market"], row)
            self.assertIsNone(row["outcome"], row)
            self.assertIsNone(row["odds"], row)
            self.assertIsNone(row["confidence"], row)
            self.assertFalse(row["slip_eligible"], row)
            self.assertFalse(row["placeholder_markets_bind"], row)
            self.assertFalse(any(
                rec.get("selected")
                for rec in row["evaluated_families"].values()), row)
        # Idempotent: a second merge pass changes nothing and
        # still reports no problem for the named exclusions.
        again = goat_merge.normalise_board(rows, {}, {}, strict=False)
        self.assertEqual(again["problems"], [], again)
        self.assertTrue(all(r["verdict"] == "NO_BET" for r in rows))

    def test_board_gate_never_resurrects_phantom(self):
        import board_gate
        import goat_merge
        row = phantom_selection()
        goat_merge.normalise_verdict(row)
        cands = {PHANTOM: {"cands": [{
            "market": "Over/Under", "outcome": "Over 1.5",
            "family": "totals", "odds": 1.50, "specifier": "total=1.5",
            "edge": 5.0, "imp": 0.60, "story_aligned": True,
            "score": {"conf": 70.0, "value_edge": 5.0}}]}}
        with mock.patch.dict(os.environ,
                             {"GOAT_REGEN_TIME_WAT": STATED}):
            report = board_gate.apply_board_gate([row], cands, {})
        self.assertEqual(row["verdict"], "NO_BET", row)
        self.assertEqual(row["no_bet_reason_code"],
                         "phantom_11111111", row)
        self.assertIsNone(row["market"], row)
        self.assertEqual(report["counts"]["selections_after"], 0,
                         report)

    def test_board_gate_converts_phantom_selection_directly(self):
        # Refresh regate reaches the gate without merge normalise.
        # The gate itself must refuse, never assign a market.
        import board_gate
        row = phantom_selection()
        with mock.patch.dict(os.environ,
                             {"GOAT_REGEN_TIME_WAT": STATED}):
            report = board_gate.apply_board_gate([row], {}, {})
        self.assertEqual(row["verdict"], "NO_BET", row)
        self.assertEqual(row["no_bet_reason_code"],
                         "phantom_11111111", row)
        self.assertEqual(report["counts"]["selections_after"], 0,
                         report)


class CountReconciliationTest(unittest.TestCase):
    def test_named_phantom_no_bets_reconcile_as_exclusions(self):
        import board_presentation as bp
        listed = [{"eventId": "sr:match:%d" % (1000 + i),
                   "home": "H%d" % i, "away": "A%d" % i}
                  for i in range(2)]
        listed += [phantom_selection(
            "sr:match:1111111142104%02d" % i) for i in range(8)]
        reported = listed[:2] + [named_phantom_no_bet(
            "sr:match:1111111142104%02d" % i) for i in range(8)]
        record = bp.reconcile_fixture_counts(listed, reported)
        self.assertTrue(record["ok"], record["problems"])
        self.assertEqual(record["counts"],
                         {"listed": 10, "reported": 2, "excluded": 8})
        self.assertEqual(record["excluded_by_reason"],
                         {"phantom_11111111": 8})

    def test_phantom_selection_and_unnamed_no_bet_still_fail(self):
        import board_presentation as bp
        listed = [phantom_selection()]
        record = bp.reconcile_fixture_counts(listed, listed)
        self.assertFalse(record["ok"], record)
        unnamed = named_phantom_no_bet()
        unnamed["no_bet_reason_code"] = "no_data"
        record = bp.reconcile_fixture_counts(listed, [unnamed])
        self.assertFalse(record["ok"], record)

    def test_exclusion_record_beside_no_bet_counts_once(self):
        import board_presentation as bp
        listed = [phantom_selection()]
        excluded = [bp.exclusion_record(listed[0])]
        record = bp.reconcile_fixture_counts(
            listed, [named_phantom_no_bet()], excluded)
        self.assertTrue(record["ok"], record["problems"])
        self.assertEqual(record["counts"],
                         {"listed": 1, "reported": 0, "excluded": 1})


class ValidatorPhantomTest(unittest.TestCase):
    def run_validator(self, verdicts, slips=None):
        with tempfile.TemporaryDirectory() as tmp:
            vpath = os.path.join(tmp, "verdicts.json")
            with open(vpath, "w", encoding="utf-8") as fh:
                json.dump({"verdicts": verdicts}, fh)
            cmd = [sys.executable,
                   os.path.join(FILES, "validate_board.py"), vpath]
            if slips is not None:
                spath = os.path.join(tmp, "slips.json")
                with open(spath, "w", encoding="utf-8") as fh:
                    json.dump(slips, fh)
                cmd += ["--slips", spath]
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  cwd=tmp)
        return proc.stdout + proc.stderr

    def test_named_phantom_no_bet_has_no_r11(self):
        out = self.run_validator([named_phantom_no_bet()])
        self.assertNotIn("R11", out)
        self.assertNotIn("phantom_11111111' not a C-plus", out)

    def test_phantom_selection_and_slip_leg_fail_r11(self):
        out = self.run_validator([phantom_selection()])
        self.assertIn("R11", out)
        out = self.run_validator(
            [named_phantom_no_bet()],
            slips={"test_slip": {"legs": [{"eventId": PHANTOM}]}})
        self.assertIn("R11", out)


class StatedBoardTimeAgeTest(unittest.TestCase):
    def test_odds_age_uses_stated_board_time(self):
        import data_honesty
        row = {"eventId": "sr:match:73062486",
               "odds_retrieved_at": RETRIEVED}
        with mock.patch.dict(os.environ,
                             {"GOAT_REGEN_TIME_WAT": STATED}):
            age = data_honesty.odds_age_hours(row)
        # 12:17 Nigerian time is 11:17 UTC. Retrieved 10:01:58 UTC.
        self.assertAlmostEqual(age, 1.2506, places=3)

    def test_reconcile_stamps_age_and_snapshot_at_stated_time(self):
        import data_honesty
        event = {"eventId": "sr:match:73062486", "odds": {
            "retrieved_at": "2027-01-02T11:20:15Z",
            "snapshot_id": "snap-1",
            "snapshot_captured_at": "2027-01-02T11:00:00Z",
            "markets": [{"name": "1X2", "specifier": "",
                         "outcomes": {"Home": 2.75}}]}}
        row = {"eventId": "sr:match:73062486", "verdict": "SELECTION",
               "market": "1X2", "outcome": "Home", "specifier": "",
               "odds": 2.75, "odds_snapshot_id": "snap-1",
               "score_breakdown": {"data": 60}}
        with mock.patch.dict(os.environ,
                             {"GOAT_REGEN_TIME_WAT": STATED}):
            data_honesty.reconcile(row, event=event)
        # Retrieved after the stated board time: the snapshot
        # cannot prove a price on that board, and age is negative
        # truth, never the replay wall clock age.
        self.assertNotIn("odds_snapshot_id", row)
        self.assertLess(row["odds_age_hours"], 0)

    def test_explicit_now_wins_and_malformed_stated_fails_loud(self):
        import data_honesty
        from datetime import datetime, timezone
        row = {"odds_retrieved_at": RETRIEVED}
        with mock.patch.dict(os.environ,
                             {"GOAT_REGEN_TIME_WAT": "not-a-time"}):
            with self.assertRaises(ValueError):
                data_honesty.odds_age_hours(row)
            age = data_honesty.odds_age_hours(
                row, now=datetime(2027, 1, 2, 12, 0,
                                  tzinfo=timezone.utc))
        self.assertAlmostEqual(age, 1.9672, places=3)


if __name__ == "__main__":
    unittest.main()
