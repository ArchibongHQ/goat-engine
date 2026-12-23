#!/usr/bin/env python3
"""15 Dec 2026 final-board withheld root causes.

R22: a gone-market / upstream-no-bet replacement assigned from
evaluated_families best_lines shipped with combined_score null and a
score_breakdown of only {"data": ...} because _cand_fields dropped
the candidate breakdown and _swap_to never moved it.
R19: the same replacement was recorded as an Under pivot
(pivoted=True, original_market "None None" or a non-Under market),
which the validator correctly FAILs. A gone-market replacement is
not an Under pivot unless the gone market was Under-direction.
R21: D-42 thin non-senior fixtures are a hard NO_BET (validator R32
FAILs them shipped), so nonsenior_thin must be an allowed R21 code
when the fixture really is non-senior with Data < 40.
Self-check: a c_hat-zero story pick was labelled and promoted, then
the post-gate failed the board. The gate must fall through to a
clean candidate instead of shipping c_hat 0.
R32: refresh carried a selection into the new snapshot on a stale
odds_age_hours field even though its checked_at was hours old, so
the board priced off two snapshots.
"""
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402
import coherence_gate as cg  # noqa: E402
import refresh_selection_odds as refresh_mod  # noqa: E402
import slip_builder as sb  # noqa: E402
import validate_board as vb  # noqa: E402


def best_line(market="Away O/U", outcome="Over 1.5", **kw):
    bl = {"market": market, "outcome": outcome, "market_id": "20",
          "specifier": "total=1.5", "odds": 1.68, "confidence": 49.5,
          "raw_prob": 52.0, "implied_prob": 53.6, "raw_edge": -1.6,
          "value_edge": -4.1, "combined_score": 36.06,
          "score_breakdown": {"edge": 39.8, "confidence": 49.5,
                              "data": 35, "lowvar": 25.0, "news": 50,
                              "total": 36.06}}
    bl.update(kw)
    return bl


def verdict(**kw):
    v = {"eventId": "sr:match:72962436", "home": "SC Farense",
         "away": "FC Felgueiras 1932 U23", "league": "Liga 3",
         "level": "U23", "verdict": "NO_BET", "market": None,
         "outcome": None, "odds": None, "confidence": None,
         "combined_score": None, "score_breakdown": {"data": 55.0},
         "thin_data": False, "story_data_100": 55,
         "story_pick": {"market": "Away O/U", "outcome": "Over 1.5"},
         "evaluated_families": {
             "team_totals": {"selected": False,
                             "best_line": best_line()}}}
    v.update(kw)
    return v


class TestReplacementScoreAndPivotRecord(unittest.TestCase):
    def test_upstream_no_bet_replacement_carries_score(self):
        v = verdict()
        self.assertTrue(bg.assign_replacement(v))
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIsNotNone(v["combined_score"])
        bd = v["score_breakdown"]
        for key in ("edge", "confidence", "data", "lowvar", "news"):
            self.assertIn(key, bd)
        # Not an Under pivot: no shipped market existed.
        self.assertFalse(v.get("pivoted"))
        rec = v.get("replacement_record") or {}
        self.assertIsNone(rec.get("original_market"))

    def test_gone_non_under_market_is_replacement_not_pivot(self):
        v = verdict(verdict="SELECTION", market="Away O/U",
                    outcome="Over 0.5", odds=1.20, confidence=80.0,
                    gated_original_pick={"market": "Away O/U",
                                         "outcome": "Over 0.5",
                                         "odds": 1.20})
        self.assertTrue(bg.assign_replacement(v, market_gone=True))
        self.assertFalse(v.get("pivoted"))
        self.assertEqual(
            (v.get("replacement_record") or {}).get("original_market"),
            "Away O/U Over 0.5")

    def test_gone_under_market_stays_a_recorded_pivot(self):
        v = verdict(verdict="SELECTION", market="Over/Under",
                    outcome="Under 2.5", odds=1.50, confidence=70.0,
                    gated_original_pick={"market": "Over/Under",
                                         "outcome": "Under 2.5",
                                         "odds": 1.50})
        self.assertTrue(bg.assign_replacement(v, market_gone=True))
        self.assertTrue(v.get("pivoted"))
        orig = (v.get("pivot_record") or {}).get(
            "original_under_market") or ""
        self.assertIn("Under 2.5", orig)


class TestCHatZeroNeverShips(unittest.TestCase):
    def test_gate_falls_through_from_c_hat_zero_story_pick(self):
        clean = best_line(market="Over/Under", outcome="Over 0.5",
                          market_id="5", specifier="total=0.5",
                          odds=1.20, confidence=90.0, raw_prob=92.0,
                          implied_prob=83.0, raw_edge=9.0,
                          value_edge=7.0, combined_score=60.0,
                          score_breakdown={
                              "edge": 67.5, "confidence": 90.0,
                              "data": 30, "lowvar": 100.0, "news": 40,
                              "total": 60.0})
        v = verdict(
            home="Real Zaragoza", away="Barcelona", level="Senior",
            verdict="SELECTION", market="Double Chance & Total",
            market_family="result_and_totals",
            outcome="Home/Draw & Over 4.5", odds=39.0,
            confidence=0.0, c_hat=0.0, raw_prob=3.6,
            implied_prob=2.6, raw_edge=1.0, value_edge=-2.6,
            thin_data=True, story_data_100=30,
            score_breakdown={"edge": 53.5, "confidence": 83.7,
                             "data": 30.0, "lowvar": 95.0, "news": 40.0,
                             "total": 46.64},
            combined_score=46.64,
            story_pick={"market": "Double Chance & Total",
                        "outcome": "Home/Draw & Over 4.5"},
            evaluated_families={
                "totals": {"selected": False, "best_line": clean}})
        bg.apply_board_gate([v], {}, {})
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertNotEqual(v["market"], "Double Chance & Total")
        self.assertGreater(v.get("c_hat") or 0, 0)
        self.assertEqual(bg.remaining_violations([v]), [])


class TestNoMarketsNotResurrected(unittest.TestCase):
    def test_fresh_no_markets_no_bet_stays_no_bet(self):
        # Refresh proved the shipped market and every replacement
        # gone in the fresh payload and coded no_markets; the
        # regate must not resurrect it from stale best_lines, or
        # refresh/regate loops forever with needs_odds_refresh.
        v = verdict(no_bet_reason_code="no_markets",
                    no_bet_reason="No bet (no_markets): shipped "
                                  "market no longer offered.",
                    # Refresh proof stamp: an unproved no_markets
                    # falls through (17 Dec Palmeiras); proved
                    # no_markets must never resurrect.
                    no_markets_proof={
                        "checked_at": "2026-12-15T16:20:41Z",
                        "source": "fresh_event_payload"})
        bg.apply_board_gate([v], {}, {})
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["no_bet_reason_code"], "no_markets")


class TestR21NonSeniorThin(unittest.TestCase):
    def run_validator(self, verdicts):
        with tempfile.TemporaryDirectory() as d:
            vp = os.path.join(d, "verdicts.json")
            with open(vp, "w") as f:
                json.dump({"verdicts": verdicts}, f)
            out = StringIO()
            with mock.patch.object(sys, "argv",
                                   ["validate_board.py", vp]):
                with redirect_stdout(out):
                    code = vb.main()
            return code, out.getvalue()

    def test_d42_thin_nonsenior_no_bet_is_allowed(self):
        v = verdict(level="U21", score_breakdown={"data": 25},
                    no_bet_reason_code="nonsenior_thin",
                    no_bet_reason="D-42: non-senior fixture with "
                                  "thin data (Data 25 < 40).")
        code, out = self.run_validator([v])
        self.assertNotIn("FAIL R21", out)

    def test_nonsenior_thin_code_on_senior_fixture_fails(self):
        v = verdict(level="Senior", score_breakdown={"data": 80},
                    no_bet_reason_code="nonsenior_thin",
                    no_bet_reason="No bet (nonsenior_thin).")
        code, out = self.run_validator([v])
        self.assertIn("FAIL R21", out)

    def _early_womens(self, **kw):
        # 23 Dec 2026 shape: the early gate saw Data 25 and held
        # the fixture as nonsenior_thin. Story propagation later
        # published Data 65 on the main board, so the validator
        # judged the early decision on the later score and failed
        # the board. The early decision is judged at early time.
        v = verdict(home="Club America", away="CF Monterrey",
                    league="Liga MX, Women", level="Women's",
                    score_breakdown={"data": 65.0},
                    data_score_published=65.0,
                    verdict_data_score=25.0,
                    early_pass_done=True, thin_data=False,
                    no_bet_reason_code="nonsenior_thin",
                    no_bet_reason="No bet (nonsenior_thin): Data "
                                  "score 25, markets offered 22.")
        v.update(kw)
        return v

    def test_early_thin_judged_at_early_gate_time(self):
        code, out = self.run_validator([self._early_womens()])
        self.assertNotIn("FAIL R21", out)

    def test_early_thin_with_zero_legacy_score_is_allowed(self):
        # A legacy score of zero is thin data, not a missing
        # score. Reading it as missing failed the board again.
        v = self._early_womens(verdict_data_score=0.0)
        code, out = self.run_validator([v])
        self.assertNotIn("FAIL R21", out)

    def test_main_board_data_rich_nonsenior_thin_still_fails(self):
        # The early exemption must not cover a main board fixture
        # whose published data is rich. That code is false there.
        v = self._early_womens(early_pass_done=False)
        code, out = self.run_validator([v])
        self.assertIn("FAIL R21", out)

    def test_early_exemption_never_covers_senior_fixture(self):
        v = self._early_womens(home="Club America",
                               away="CF Monterrey",
                               league="Liga MX", level="Senior")
        code, out = self.run_validator([v])
        self.assertIn("FAIL R21", out)

    def test_early_data_rich_legacy_score_still_fails(self):
        v = self._early_womens(verdict_data_score=65.0)
        code, out = self.run_validator([v])
        self.assertIn("FAIL R21", out)


class TestDnbStructuredSplit(unittest.TestCase):
    def test_normalise_stamps_p_draw_for_dnb(self):
        # R25: a DNB fall-through carried p_win but no p_draw, so
        # the validator could not verify the edge. The split is
        # recovered in normalise; stamp it structured.
        v = {"market": "Draw No Bet", "market_family": "draw_no_bet",
             "outcome": "Away", "odds": 1.20, "raw_prob": 88.5,
             "implied_prob": 80.0, "p_win": 0.7362}
        cg.normalise(v)
        self.assertIsNotNone(v.get("p_draw"))
        self.assertAlmostEqual(v["p_draw"], 0.168, delta=0.01)


class TestNoMarketsProof(unittest.TestCase):
    def test_fresh_no_markets_proof_beats_stale_packet(self):
        # events.json is the morning inventory; a fresh payload
        # proof that every market is gone must not FAIL R21
        # against the stale packet count.
        v = verdict(no_bet_reason_code="no_markets",
                    no_bet_reason="No bet (no_markets): shipped "
                                  "market no longer offered.",
                    no_markets_proof={
                        "checked_at": "2026-12-15T16:20:41Z",
                        "source": "fresh_event_payload"})
        events = {"events": [{"eventId": v["eventId"],
                              "odds": {"markets": [{}] * 190}}]}
        with tempfile.TemporaryDirectory() as d:
            vp = os.path.join(d, "verdicts.json")
            ep = os.path.join(d, "events.json")
            with open(vp, "w") as f:
                json.dump({"verdicts": [v]}, f)
            with open(ep, "w") as f:
                json.dump(events, f)
            out = StringIO()
            with mock.patch.object(
                    sys, "argv",
                    ["validate_board.py", vp, "--events", ep]):
                with redirect_stdout(out):
                    vb.main()
        self.assertNotIn("FAIL R21", out.getvalue())


class TestParityRecordRidesSlipLeg(unittest.TestCase):
    def test_leg_object_preserves_parity(self):
        # R31: a non-verdict themed leg passed parity in the
        # builder, then slips.json stripped the record and the
        # validator FAILed it as parity absent.
        leg = {"eventId": "sr:match:1", "home": "A", "away": "B",
               "market": "Draw No Bet", "outcome": "Away",
               "parity": {"ok": True, "reasons": []}}
        self.assertEqual(sb.leg_object(leg)["parity"],
                         {"ok": True, "reasons": []})


class TestRefreshSnapshotCarry(unittest.TestCase):
    def test_stale_checked_at_is_refetched_not_carried(self):
        v = {"eventId": "sr:match:1", "verdict": "SELECTION",
             "market": "1X2", "outcome": "Home", "odds": 1.90,
             "confidence": 55.0, "value_edge": 3.0,
             "implied_prob": 52.6, "raw_prob": 57.0,
             "odds_age_hours": 0.5,
             "bookAs": {"market_id": "1", "market_name": "1X2",
                        "selection_desc": "Home", "specifier": ""},
             "odds_check": {"checked": True, "book_odds": 1.90,
                            "checked_at": "2026-12-14T21:02:28Z"}}
        payload = {"bizCode": 10000, "data": {"markets": [
            {"id": "1", "name": "1X2", "specifier": "", "outcomes": [
                {"desc": "Home", "odds": "1.95"},
                {"desc": "Draw", "odds": "3.40"},
                {"desc": "Away", "odds": "4.00"}]}]}}
        stats = refresh_mod.refresh(
            [v], lambda eid: (payload, "2026-12-15T15:37:01Z"),
            now_fn=lambda: "2026-12-15T15:37:01Z")
        self.assertEqual(stats["ok"], 1)
        self.assertEqual(v["odds"], 1.95)
        self.assertFalse(v.get("odds_snapshot_carried"))


class TestRefreshFailedMarksPending(unittest.TestCase):
    def test_failed_fetch_clears_snapshot_and_marks_needs(self):
        import refresh_selection_odds as r
        v = {"eventId": "sr:match:1", "verdict": "SELECTION",
             "market": "Over/Under", "outcome": "Over 1.5",
             "specifier": "total=1.5", "odds": 1.5,
             "odds_snapshot_id": "snap-old",
             "odds_check": {"checked_at": "2026-12-14T21:00:00Z"}}
        stats = r.refresh([v], lambda eid: None, pace=0,
                          now_fn=lambda: "2026-12-15T16:00:00Z")
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(stats["pending_needs"], 1)
        self.assertTrue(v["needs_odds_refresh"])
        self.assertNotIn("odds_snapshot_id", v)

if __name__ == "__main__":
    unittest.main()
