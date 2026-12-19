"""E3 score-path tests: gismo + BetExplorer results, closing, CLV, health.

Run:
    E3_MODULES_DIR=<dir with results_fetch.py, clv.py, closing_odds.py,
                    scoring.py, grading.py, panel.py, oracle_clv.py>
    E3_DRIVER_DIR=<dir with closing_snapshot_driver.py>
    E3_TMPDIR=<scratch dir; /tmp is full, do not use it>
    python3 tests/test_e3_score_path.py

Defaults: E3_MODULES_DIR = the live pipeline files dir (read-only
verification of already-correct behaviour); E3_DRIVER_DIR = this
staging dir's ../new_files. Against the LIVE dir, the tests marked
[PATCH] fail -- that failure is the gap the staged patch closes; against
the patched tree they all pass. Tests without [PATCH] must pass on both.

Mutation tests (the task's explicit requirement): a flipped score turns
an agreed result into DISPUTED and the pick goes ungraded (never W/L);
a postponed fixture is never read as a result and never grades as a
loss; a missing close yields CLV None (never 0) end to end.
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

LIVE_DIR = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
MODULES_DIR = os.environ.get("E3_MODULES_DIR", LIVE_DIR)
_STAGING_DRIVER_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "new_files")
# Once landed, the driver lives alongside the other modules in the
# files dir; while staged it lives in ../new_files. Prefer the staged
# location only when the driver is actually there, else the modules dir.
DRIVER_DIR = os.environ.get(
    "E3_DRIVER_DIR",
    _STAGING_DRIVER_DIR if os.path.exists(
        os.path.join(_STAGING_DRIVER_DIR, "closing_snapshot_driver.py"))
    else MODULES_DIR)
sys.path.insert(0, MODULES_DIR)
sys.path.insert(0, DRIVER_DIR)

import closing_odds as co_mod
import clv as clv_mod
import results_fetch as rf
import scoring as scoring_mod

try:
    import closing_snapshot_driver as drv_mod
    HAVE_DRIVER = True
except ImportError:
    drv_mod = None
    HAVE_DRIVER = False

TMPROOT = os.environ.get("E3_TMPDIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tmp")
os.makedirs(TMPROOT, exist_ok=True)

DATE = "2026-12-02"
NOW = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)  # morning after: all played


def ev(event_id, home, away, kickoff="2026-12-02T15:00:00Z", league="Test League"):
    return {"eventId": event_id, "home": home, "away": away,
            "league": league, "kickoff_wat": kickoff}


def gismo_row(event_id, home, away, hg, ag, hg_ht=None, ag_ht=None):
    return {"eventId": event_id, "home": home, "away": away, "league": "Test League",
            "kickoff_wat": "2026-12-02T15:00:00Z",
            "home_score": hg, "away_score": ag,
            "ht_home": hg_ht, "ht_away": ag_ht,
            "status": "Ended", "winner": "home" if hg > ag else ("away" if ag > hg else "draw"),
            "source": "gismo-lastx", "matched_by": "sr:match id", "counts": {}}


def be_row(home, away, hg, ag, day="2026-12-02", hg_ht=None, ag_ht=None):
    return {"teams": f"{home} - {away}", "league": "Test League", "date": day,
            "hg": hg, "ag": ag, "hg_ht": hg_ht, "ag_ht": ag_ht}


def selection(event_id, home, away, market="1X2", family="1x2",
              market_id="1", specifier="", outcome="Home", odds=1.64):
    return {"eventId": event_id, "home": home, "away": away, "league": "Test League",
            "kickoff_wat": "2026-12-02T15:00:00Z", "verdict": "SELECTION",
            "market": market, "market_family": family, "market_id": market_id,
            "specifier": specifier, "outcome": outcome, "odds": odds,
            "confidence": 70, "raw_prob": 70.0, "raw_edge": 5.0, "combined_score": 70}


def result_by_id(*rows):
    return {r["eventId"]: r for r in rows}


class TestDisputedHoldsUngraded(unittest.TestCase):
    """D7: disagree -> DISPUTED, no result written, held ungraded."""

    def setUp(self):
        self.events = [ev("sr:match:100001", "Coventry City", "Ipswich Town")]
        self.pick = selection("sr:match:100001", "Coventry City", "Ipswich Town")

    def test_disagree_is_disputed_and_pick_goes_ungraded(self):
        # Mutation: gismo says 3-0, BetExplorer says 2-0.
        gismo = [gismo_row("sr:match:100001", "Coventry City", "Ipswich Town", 3, 0, 1, 0)]
        be = [be_row("Coventry City", "Ipswich Town", 2, 0)]
        out, disputed, delta = rf.apply_second_source(
            self.events, gismo, be, DATE, {"sr:match:100001": "resolved"}, NOW)
        self.assertEqual(out, [])  # no result written
        self.assertEqual(len(disputed), 1)
        self.assertEqual(disputed[0]["gismo_score"], [3, 0])
        self.assertEqual(disputed[0]["betexplorer_score"], [2, 0])
        # The pick is graded against the reconciled results: there is no
        # result, so it is ungraded -- never a win or a loss.
        rows, summary = scoring_mod.score_board(
            [self.pick], result_by_id(*out), closing_prices={})
        self.assertEqual(rows[0]["grade"]["outcome"], "no_result")
        self.assertEqual(summary["overall"]["n_graded"], 0)
        self.assertEqual(summary["coverage"]["n_no_result"], 1)

    def test_agree_mutation_grades_the_pick(self):
        # Same fixture, sources agree 3-0: the pick grades as a win.
        gismo = [gismo_row("sr:match:100001", "Coventry City", "Ipswich Town", 3, 0, 1, 0)]
        be = [be_row("Coventry City", "Ipswich Town", 3, 0)]
        out, disputed, delta = rf.apply_second_source(
            self.events, gismo, be, DATE, {"sr:match:100001": "resolved"}, NOW)
        self.assertEqual(disputed, [])
        self.assertEqual(out[0].get("confirmed_by"), "betexplorer")
        rows, summary = scoring_mod.score_board(
            [self.pick], result_by_id(*out), closing_prices={})
        self.assertEqual(rows[0]["grade"]["outcome"], "W")
        self.assertEqual(summary["overall"]["n_graded"], 1)

    def test_rerun_keeps_dispute_held_while_betexplorer_is_down(self):
        gismo = [gismo_row("sr:match:100001", "Coventry City", "Ipswich Town", 3, 0, 1, 0)]
        prior = {"sr:match:100001": {"eventId": "sr:match:100001",
                                     "home": "Coventry City", "away": "Ipswich Town",
                                     "gismo_score": [3, 0], "betexplorer_score": [2, 0],
                                     "betexplorer_teams": "Coventry City - Ipswich Town"}}
        # BetExplorer page fetch failed entirely: no rows at all.
        out, disputed, delta = rf.apply_second_source(
            self.events, gismo, [], DATE, {"sr:match:100001": "resolved"}, NOW,
            prior_disputed=prior)
        self.assertEqual(out, [])  # still held, not silently resolved
        self.assertEqual(len(disputed), 1)
        rows, _ = scoring_mod.score_board([self.pick], result_by_id(*out), closing_prices={})
        self.assertEqual(rows[0]["grade"]["outcome"], "no_result")


class TestVoidNeverInferred(unittest.TestCase):
    """Void = explicit feed signal only; absence is never a result."""

    def test_postponed_cancelled_walkover_rows_are_not_results(self):
        base = {"periods": {"ft": {"home": 2, "away": 1}, "p1": {"home": 1, "away": 0}}}
        for extra in ({"canceled": True}, {"cancelled": True}, {"postponed": True},
                      {"walkover": True},
                      {"status": {"name": "Postponed"}},
                      {"status": "Abandoned"}):
            entry = dict(base)
            entry.update(extra)
            self.assertIsNone(rf._result_from_match(entry), extra)

    def test_extra_time_and_penalties_are_not_90_minute_results(self):
        entry = {"result": {"period": "ot", "home": 2, "away": 1}, "periods": {}}
        self.assertIsNone(rf._result_from_match(entry))
        entry = {"result": {"period": "ap", "home": 2, "away": 2}, "periods": {}}
        self.assertIsNone(rf._result_from_match(entry))

    def test_plain_90_minute_result_counts(self):
        entry = {"periods": {"ft": {"home": 2, "away": 1}, "p1": {"home": 1, "away": 0}}}
        got = rf._result_from_match(entry)
        self.assertEqual((got["home_goals"], got["away_goals"]), (2, 1))
        self.assertEqual((got["home_goals_ht"], got["away_goals_ht"]), (1, 0))

    def test_postponed_fixture_grades_no_result_never_loss_but_keeps_clv(self):
        pick = selection("sr:match:100002", "Arnett Gardens", "Waterhouse")
        closing = {"sr:match:100002": [{"market_id": "1", "specifier": "",
                                        "outcome": "Home", "odds": 1.60,
                                        "retrieved_at": "2026-12-02T14:30:00Z"}]}
        # No result row at all: the fixture was postponed (explicit feed
        # signal in the real feed; here: simply absent).
        rows, _ = scoring_mod.score_board([pick], {}, closing_prices=closing)
        self.assertEqual(rows[0]["grade"]["outcome"], "no_result")
        self.assertNotEqual(rows[0]["grade"]["outcome"], "L")
        # CLV is computed BEFORE the result is consulted: a postponed
        # fixture still yields CLV.
        self.assertEqual(rows[0]["clv"]["clv"], "available")


class TestClvMissingIsNone(unittest.TestCase):
    """CLV = log(odds_taken/odds_close); missing => None, never 0."""

    def test_missing_close_is_not_available_not_zero(self):
        pick = selection("sr:match:100003", "A", "B")
        row = clv_mod.clv_for_pick(pick, None)
        self.assertEqual(row["clv"], "not_available")
        self.assertIsNone(row.get("clv_log"))
        self.assertIsNone(row.get("clv_linear"))

    def test_score_board_end_to_end_missing_close(self):
        pick = selection("sr:match:100003", "A", "B")
        result = gismo_row("sr:match:100003", "A", "B", 1, 0)
        rows, summary = scoring_mod.score_board(
            [pick], result_by_id(result), closing_prices={})
        self.assertEqual(rows[0]["clv"]["clv"], "not_available")
        self.assertIsNone(rows[0]["clv"].get("clv_log"))
        self.assertEqual(summary["clv"]["n_with_closing_price"], 0)
        self.assertIsNone(summary["clv"]["mean_clv_log"])
        self.assertIsNone(summary["clv"]["mean_clv_pct"])
        ledger = scoring_mod.to_ledger_rows(DATE, rows, {})
        self.assertIsNone(ledger[0]["closing_odds"])
        self.assertIsNone(ledger[0]["clv_log"])

    def test_mean_clv_ignores_missing_rows_entirely(self):
        rows = [{"clv": "available", "usable": True, "clv_log": 0.10,
                 "clv_pp": 1.0, "reference": "bookie_close"},
                {"clv": "not_available"},
                {"clv": "not_available"}]
        mean = clv_mod.mean_clv(rows)
        self.assertEqual(mean["n_picks"], 3)
        self.assertEqual(mean["n_with_closing_price"], 1)
        self.assertEqual(mean["mean_clv_log"], 0.10)  # not dragged toward 0

    def test_clv_log_arithmetic(self):
        self.assertAlmostEqual(clv_mod.clv_log(2.0, 1.80), 0.1053605, places=6)
        self.assertIsNone(clv_mod.clv_log(2.0, None))
        self.assertIsNone(clv_mod.clv_log(None, 1.80))


class TestClosingPricesWindow(unittest.TestCase):
    """[PATCH P2] match_closing_price enforces the strict window."""

    def _prices(self, **entry_kw):
        entry = {"market_id": "18", "specifier": "total=2.5",
                 "outcome": "Over 2.5", "odds": 1.70}
        entry.update(entry_kw)
        return {"sr:match:1": [entry]}

    def _pick(self, **pick_kw):
        pick = {"eventId": "sr:match:1", "market_id": "18",
                "specifier": "total=2.5", "outcome": "Over 2.5", "odds": 1.80,
                "kickoff_wat": "2026-12-01T15:00:00Z"}
        pick.update(pick_kw)
        return pick

    def test_pre_kickoff_entry_matches(self):
        self.assertIsNotNone(clv_mod.match_closing_price(
            self._prices(retrieved_at="2026-12-01T14:30:00Z"), self._pick()))

    def test_undated_entry_is_dropped(self):
        self.assertIsNone(clv_mod.match_closing_price(
            self._prices(), self._pick()))

    def test_at_kickoff_entry_is_dropped(self):
        self.assertIsNone(clv_mod.match_closing_price(
            self._prices(retrieved_at="2026-12-01T15:00:00Z"), self._pick()))

    def test_in_play_entry_is_dropped(self):
        self.assertIsNone(clv_mod.match_closing_price(
            self._prices(retrieved_at="2026-12-01T15:20:00Z"), self._pick()))

    def test_pick_without_kickoff_cannot_place_entry(self):
        pick = self._pick()
        del pick["kickoff_wat"]
        self.assertIsNone(clv_mod.match_closing_price(
            self._prices(retrieved_at="2026-12-01T14:30:00Z"), pick))

    def test_seen_at_alias_is_honoured(self):
        self.assertIsNotNone(clv_mod.match_closing_price(
            self._prices(seen_at="2026-12-01T14:55:00Z"), self._pick()))
        self.assertIsNone(clv_mod.match_closing_price(
            self._prices(seen_at="2026-12-01T15:00:00Z"), self._pick()))


class TestBetExplorerMultiDay(unittest.TestCase):
    """[PATCH P1] one BetExplorer page per distinct kickoff day."""

    def test_days_come_from_the_slate_not_just_the_run_date(self):
        # Dates are in the past relative to real now: apply_second_source
        # skips fixtures whose kickoff is still ahead.
        events = [ev("sr:match:200001", "Team A", "Team B", "2026-11-30T15:00:00Z"),
                  ev("sr:match:200002", "Team C", "Team D", "2026-12-01T01:00:00Z")]
        seen_days = []

        def fake_fetch_one(evv, cache_dir, use_cache=True):
            return None, "unplayed", "stub: not played yet"

        def fake_be_rows(days):
            seen_days.extend(days)
            return [be_row("Team C", "Team D", 2, 1, day="2026-12-01")]

        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        env = {"GOAT_RESULTS_SECOND_SOURCE": "on"}
        with mock.patch.dict(os.environ, env, clear=False):
            with mock.patch.object(rf, "_fetch_one_gismo", side_effect=fake_fetch_one):
                with mock.patch.object(rf, "betexplorer_rows", side_effect=fake_be_rows):
                    doc, _ = rf.fetch_all(events, run_dir, "2026-11-30",
                                          workers=1, use_second_source=True)
        self.assertEqual(sorted(set(seen_days)), ["2026-11-30", "2026-12-01"])
        # The D+1 fixture was filled from its own day page.
        filled = [r for r in doc["fixtures"] if r["eventId"] == "sr:match:200002"]
        self.assertEqual(len(filled), 1)
        self.assertEqual(filled[0]["source"], "betexplorer")
        self.assertEqual((filled[0]["home_score"], filled[0]["away_score"]), (2, 1))


class TestAwayUidFallback(unittest.TestCase):
    """[PATCH P4] home lastxextended failing tries the away side first."""

    def _doc(self, query, cache_dir=None, use_cache=True):
        if query == "match_info/100001":
            return {"doc": [{"data": {"match": {"teams": {
                "home": {"uid": 111, "_id": 1},
                "away": {"uid": 222, "_id": 2}}}}}]}
        if query == "stats_team_lastxextended/111":
            raise RuntimeError("gismo 503 on home doc")
        if query == "stats_team_lastxextended/222":
            return {"doc": [{"data": {"matches": [
                {"_id": "100001",
                 "periods": {"ft": {"home": 2, "away": 1},
                             "p1": {"home": 1, "away": 0}}}]}}]}
        if query == "match_details/100001":
            raise RuntimeError("match_details down")
        raise RuntimeError(f"unexpected query {query}")

    def test_home_failure_falls_back_to_away(self):
        with mock.patch.object(rf, "_gismo_doc", side_effect=self._doc):
            row, kind, _ = rf._fetch_one_gismo(
                ev("sr:match:100001", "A", "B"), "/nonexistent-cache", use_cache=False)
        self.assertEqual(kind, "resolved")
        self.assertEqual((row["home_score"], row["away_score"]), (2, 1))
        self.assertEqual(row["counts"], {})  # counts failure never loses a score

    def test_both_docs_failing_is_still_an_error(self):
        def both_fail(query, cache_dir=None, use_cache=True):
            if query.startswith("match_info/"):
                return self._doc(query)
            raise RuntimeError("gismo down")

        with mock.patch.object(rf, "_gismo_doc", side_effect=both_fail):
            _, kind, _ = rf._fetch_one_gismo(
                ev("sr:match:100001", "A", "B"), "/nonexistent-cache", use_cache=False)
        self.assertEqual(kind, "error")


class TestFamilyInference(unittest.TestCase):
    """[PATCH P3] corroboration from the market name when family is absent."""

    def test_1x2_without_family_corroborates(self):
        pick = {"market": "1X2", "market_family": None, "outcome": "Home", "specifier": ""}
        prices = {("1X2", ""): {"Home": 2.44, "Draw": 3.59, "Away": 3.03}}
        odds, usable, _ = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 2.44)
        self.assertTrue(usable)

    def test_dc_dnb_btts_totals_without_family_corroborate(self):
        cases = [
            ({"market": "Double Chance", "market_family": None,
              "outcome": "Home or Draw", "specifier": ""},
             {("Double Chance", ""): {"Home or Draw": 1.30, "Home or Away": 1.20,
                                      "Draw or Away": 1.90}}),
            ({"market": "Draw No Bet", "market_family": None,
              "outcome": "Home", "specifier": ""},
             {("Draw No Bet", ""): {"Home": 1.80, "Away": 2.10}}),
            ({"market": "GG/NG", "market_family": None,
              "outcome": "Yes", "specifier": ""},
             {("GG/NG", ""): {"Yes": 1.70, "No": 2.10}}),
            ({"market": "Over/Under", "market_family": None,
              "outcome": "Over 2.5", "specifier": "total=2.5"},
             # The live payload's OU market carries specifier "total=2.5"
             # (proven by the 1 Dec capture: an OU row with that
             # specifier matched and carried odds 2.05).
             {("Over/Under", "total=2.5"): {"Over 2.5": 1.80, "Under 2.5": 2.05}}),
        ]
        for pick, prices in cases:
            with self.subTest(pick=pick):
                odds, usable, _ = co_mod.closing_quote_for(pick, prices)
                self.assertIsNotNone(odds)
                self.assertTrue(usable)

    def test_halves_market_gets_no_inference(self):
        # "1st Half - Over/Under" must NOT inherit the full-time totals
        # block: its "Over 1.5" would match the wrong market's price.
        pick = {"market": "1st Half - Over/Under", "market_family": None,
                "outcome": "Over 1.5", "specifier": ""}
        prices = {("1st Half - Over/Under", ""): {"Over 1.5": 1.80, "Under 1.5": 2.00}}
        odds, usable, _ = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 1.80)  # price published for audit...
        self.assertFalse(usable)      # ...but excluded from the CLV mean

    def test_explicit_family_still_wins(self):
        self.assertEqual(co_mod.family_for_pick(
            {"market": "1X2", "market_family": "1x2"}), "1x2")
        self.assertEqual(co_mod.family_for_pick(
            {"market": "1X2", "market_family": None}), "1x2")
        self.assertIsNone(co_mod.family_for_pick(
            {"market": "Home Team Total Corners", "market_family": None}))

    def test_1dec_replay_shape(self):
        # The exact 1 Dec failure shape: verdicts with family None.
        # All 25 captured rows were unusable; with inference the 1X2 /
        # totals / GG rows corroborate.
        pick = {"market": "1X2", "market_family": None, "market_id": None,
                "specifier": "", "outcome": "Away", "odds": 1.70}
        prices = {("1X2", ""): {"Home": 2.80, "Draw": 3.40, "Away": 2.10}}
        odds, usable, _ = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 2.10)
        self.assertTrue(usable)


class TestExtraVerdicts(unittest.TestCase):
    """[PATCH P5] the sweep captures early-pass verdicts too."""

    def _write_verdicts(self, run_dir):
        main_v = [dict(selection("sr:match:300001", "Day A", "Day B"),
                       kickoff_wat="2026-12-02T12:00:00Z")]
        early_v = [dict(selection("sr:match:300002", "Early A", "Early B"),
                        kickoff_wat="2026-12-02T12:00:00Z")]
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump(main_v, f)
        with open(os.path.join(run_dir, "early_verdicts.json"), "w") as f:
            json.dump(early_v, f)

    def _payload(self):
        return {"markets": [{"name": "1X2", "desc": "1X2", "specifier": "",
                             "outcomes": [{"desc": "Home", "odds": 2.44, "isActive": True},
                                          {"desc": "Draw", "odds": 3.59, "isActive": True},
                                          {"desc": "Away", "odds": 3.03, "isActive": True}]}]}

    def _run_main(self, run_dir, extra):
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z", "--dry-run"]
        if extra:
            argv += ["--extra-verdicts", "early_verdicts.json"]
        buf = io.StringIO()
        # capture_due resolves fetch=None to fetch_event at call time,
        # so patching fetch_event would stub it -- but wrap it anyway
        # to inject the fake payload directly.
        orig_capture = co_mod.capture_due
        payload = self._payload()

        def capture_stub(verdicts, now, window_min=20.0, fetch=None,
                         deadline=None, on_event_rows=None, breaker=None,
                         fixtures=None, attempted_out=None,
                         booking_check=None, deferred_out=None,
                         failures_out=None, captured_ids=None):
            # F1 (6 Dec 2026): main() passes deadline= (and, off dry-run,
            # on_event_rows=) kwargs; the stub ignores them -- the fake
            # fetch returns instantly so the deadline never trips, and
            # --dry-run writes nothing. C1 adds breaker= (same: ignored
            # here, the fake fetch never sees a 19411 so the breaker
            # never trips). D-14 adds fixtures= / attempted_out=
            # (forwarded: the run dir has no events.json here, so
            # fixtures is None and the verdicts-only path runs as
            # before). Booking yield (16 Dec 2026) adds booking_check= /
            # deferred_out= (forwarded: no booking.lock in the run dir,
            # so nothing defers). Closing failure reasons (18 Dec
            # 2026) add failures_out= (forwarded, so main() records
            # per-event reasons from the fake capture too). The
            # signature stays explicit (no
            # **kw) so a wrong kwarg name in main() fails loudly
            # instead of being swallowed.
            return orig_capture(verdicts, now, window_min,
                                fetch=lambda eid: payload,
                                fixtures=fixtures,
                                attempted_out=attempted_out,
                                booking_check=booking_check,
                                deferred_out=deferred_out,
                                failures_out=failures_out,
                                captured_ids=captured_ids)

        with mock.patch.object(co_mod, "capture_due", side_effect=capture_stub):
            with contextlib.redirect_stdout(buf):
                rc = co_mod.main(argv)
        self.assertEqual(rc, 0)
        return buf.getvalue()

    def test_extra_verdicts_captured(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir)
        out = self._run_main(run_dir, extra=True)
        # Fix round 3 slice C: full-book capture writes one row per
        # outcome, not one per pick (1X2-only payload: 3 outcomes x 2 events).
        self.assertIn("6 rows", out)

    def test_without_extra_only_main_verdicts_captured(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        self._write_verdicts(run_dir)
        out = self._run_main(run_dir, extra=False)
        self.assertIn("3 rows", out)


class TestScoreSlipsRealShape(unittest.TestCase):
    """[PATCH P6] score_slips accepts the real slips.json shape."""

    def setUp(self):
        self.v1 = selection("sr:match:400001", "A", "B", outcome="Home", odds=1.64)
        self.v2 = selection("sr:match:400002", "C", "D", outcome="Away", odds=2.10)
        self.verdicts = {"sr:match:400001": self.v1, "sr:match:400002": self.v2}
        self.results = result_by_id(
            gismo_row("sr:match:400001", "A", "B", 2, 0),
            gismo_row("sr:match:400002", "C", "D", 0, 1))

    def test_wrapped_list_of_string_legs(self):
        doc = {"date": "2026-12-02", "generated_at": "2026-12-02",
               "note": "Leg lists for booking.",
               "slips": [{"name": "Strongest 5",
                          "legs": ["sr:match:400001", "sr:match:400002"]}]}
        out = scoring_mod.score_slips(doc, self.results, verdicts_by_id=self.verdicts)
        self.assertIn("Strongest 5", out)
        self.assertEqual(out["Strongest 5"]["n_legs"], 2)
        self.assertEqual(out["Strongest 5"]["stats"]["slip_verdict"], "W")
        self.assertEqual(out["Strongest 5"]["stats"]["unresolvable_legs"], [])

    def test_unresolvable_leg_recorded_never_guessed(self):
        doc = {"slips": [{"name": "Top 3",
                          "legs": ["sr:match:400001", "sr:match:999999"]}]}
        out = scoring_mod.score_slips(doc, self.results, verdicts_by_id=self.verdicts)
        self.assertEqual(out["Top 3"]["n_legs"], 1)
        self.assertEqual(out["Top 3"]["stats"]["unresolvable_legs"], ["sr:match:999999"])

    def test_old_dict_shape_still_works(self):
        doc = {"Top 5": {"legs": [dict(self.v1), dict(self.v2)]}}
        out = scoring_mod.score_slips(doc, self.results)
        self.assertIn("Top 5", out)
        self.assertEqual(out["Top 5"]["stats"]["slip_verdict"], "W")


@unittest.skipUnless(HAVE_DRIVER, "closing_snapshot_driver.py not on path")
class TestSnapshotDriver(unittest.TestCase):
    """[NEW FILE] T-25..35 snapshot driver."""

    def _payload(self):
        return {"markets": [
            {"name": "1X2", "desc": "1X2", "specifier": "",
             "outcomes": [{"desc": "Home", "odds": 2.44, "isActive": True},
                          {"desc": "Draw", "odds": 3.59, "isActive": True},
                          {"desc": "Away", "odds": 3.03, "isActive": True}]},
            {"name": "Over/Under", "desc": "Over/Under", "specifier": "total=2.5",
             "outcomes": [{"desc": "Over 2.5", "odds": 1.80, "isActive": True},
                          {"desc": "Under 2.5", "odds": 2.05, "isActive": True}]}]}

    def test_due_window_is_25_to_35(self):
        now = datetime(2026, 12, 2, 11, 30, tzinfo=timezone.utc)

        def at(mins):
            from datetime import timedelta
            ko = now + timedelta(minutes=mins)
            return dict(selection("sr:match:500001", "A", "B"),
                        kickoff_wat=ko.isoformat().replace("+00:00", "Z"))
        verdicts = [at(10), at(25), at(30), at(35), at(40)]
        due = drv_mod.due_picks(verdicts, now)
        self.assertEqual(len(due), 2)  # 30 and 35 only: 25 is not > 25

    def test_snapshot_event_stamps_and_corroborates(self):
        now = datetime(2026, 12, 2, 11, 30, tzinfo=timezone.utc)
        ko = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
        picks = [(dict(selection("sr:match:500001", "A", "B"),
                       kickoff_wat="2026-12-02T12:00:00Z"), ko, 30.0),
                 (dict(selection("sr:match:500001", "A", "B", market="Over/Under",
                                family="totals", market_id="18",
                                specifier="total=2.5", outcome="Over 2.5", odds=1.80),
                       kickoff_wat="2026-12-02T12:00:00Z"), ko, 30.0)]
        entries = drv_mod.snapshot_event(
            "sr:match:500001", picks, now, fetch=lambda eid: self._payload())
        # Fix round 3 slice C: full-book capture -- 1X2 (3 outcomes)
        # + Over/Under 2.5 (2 outcomes) = 5 entries, all corroborated.
        self.assertEqual(len(entries), 5)
        for e in entries:
            self.assertEqual(e["retrieved_at"], "2026-12-02T11:30:00Z")
            self.assertEqual(e["kickoff_utc"], "2026-12-02T12:00:00Z")
            self.assertTrue(e["usable"])
            self.assertEqual(e["reference"], "bookie_close")

    def test_merge_keeps_latest_pre_kickoff_drops_in_play(self):
        old = {"sr:match:1": [{"market_id": "1", "specifier": "", "outcome": "Home",
                               "odds": 2.50, "retrieved_at": "2026-12-01T14:00:00Z",
                               "kickoff_utc": "2026-12-01T15:00:00Z"}]}
        new = [{"market_id": "1", "specifier": "", "outcome": "Home", "odds": 2.44,
                "retrieved_at": "2026-12-01T14:30:00Z",
                "kickoff_utc": "2026-12-01T15:00:00Z"},
               {"market_id": "1", "specifier": "", "outcome": "Home", "odds": 2.10,
                "retrieved_at": "2026-12-01T15:05:00Z",  # in-play: dropped
                "kickoff_utc": "2026-12-01T15:00:00Z"},
               {"market_id": "1", "specifier": "", "outcome": "Home", "odds": 2.20,
                "kickoff_utc": "2026-12-01T15:00:00Z"}]  # undated: dropped
        merged = drv_mod.merge_closing_prices(old, "sr:match:1", new)
        self.assertEqual(len(merged["sr:match:1"]), 1)
        self.assertEqual(merged["sr:match:1"][0]["odds"], 2.44)

    def test_merge_replaces_undated_existing(self):
        old = {"sr:match:1": [{"market_id": "1", "specifier": "", "outcome": "Home",
                               "odds": 2.50}]}  # legacy undated entry
        new = [{"market_id": "1", "specifier": "", "outcome": "Home", "odds": 2.44,
                "retrieved_at": "2026-12-01T14:30:00Z",
                "kickoff_utc": "2026-12-01T15:00:00Z"}]
        merged = drv_mod.merge_closing_prices(old, "sr:match:1", new)
        self.assertEqual(len(merged["sr:match:1"]), 1)
        self.assertEqual(merged["sr:match:1"][0]["odds"], 2.44)

    def test_round_trip_driver_entry_is_matchable_as_close(self):
        now = datetime(2026, 12, 2, 11, 30, tzinfo=timezone.utc)
        ko = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
        pick = dict(selection("sr:match:500001", "A", "B"),
                    kickoff_wat="2026-12-02T12:00:00Z")
        entries = drv_mod.snapshot_event(
            "sr:match:500001", [(pick, ko, 30.0)], now,
            fetch=lambda eid: self._payload())
        matched = clv_mod.match_closing_price({"sr:match:500001": entries}, pick)
        self.assertIsNotNone(matched)
        row = clv_mod.clv_for_pick(pick, matched)
        self.assertEqual(row["clv"], "available")

    def test_run_writes_nothing_on_dry_run(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        verdicts = [dict(selection("sr:match:500001", "A", "B"),
                         kickoff_wat="2026-12-02T12:00:00Z")]
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump(verdicts, f)
        now = datetime(2026, 12, 2, 11, 30, tzinfo=timezone.utc)
        doc, n_events, n_entries, _absorbed = drv_mod.run(
            run_dir, os.path.join(run_dir, "verdicts.json"), [], now, 25.0, 35.0,
            fetch=lambda eid: self._payload())
        self.assertEqual(n_events, 1)
        # Fix round 3 slice C: full-book capture -- 1X2 (3) + OU 2.5 (2).
        self.assertEqual(n_entries, 5)
        self.assertFalse(os.path.exists(os.path.join(run_dir, "closing_prices.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
