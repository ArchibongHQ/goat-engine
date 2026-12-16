"""Board repair 16 Dec 2026: R32 empty markets, R25 EV basis, R21 D-42.

R32: a live event payload with bizCode 10000 and zero markets is a
gone/no-markets answer, never a failed fetch that stays pending.
R25: ev_value is on the c_hat basis (metric_definitions, 15 Dec);
the validator must check that basis, and repricing must recompute it.
R21: a nonsenior_thin no-bet whose Data score later rose to 55 must
ship its best priced market labelled, not stay a false D-42 no-bet.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate
import refresh_selection_odds as r
import validate_board as vb


def sel(**kw):
    v = dict(eventId="sr:match:1", home="A", away="B",
             verdict="SELECTION", market="Handicap",
             outcome="Away (+2.5)", market_family="handicap_3way",
             odds=1.36, confidence=72.5, c_hat=72.5, raw_prob=72.5,
             implied_prob=70.8, value_edge=1.7, raw_edge=1.7,
             ev_value=-1.4, level="Senior", thin_data=False,
             data_score_published=55.0, story_data_100=55.0,
             score_breakdown={"edge": 54.2, "confidence": 72.5,
                              "data": 55.0, "lowvar": 85.0,
                              "news": 40.0, "total": 48.43},
             combined_score=48.43, needs_odds_refresh=True,
             bookAs={"market_id": "16", "market_name": "Handicap",
                     "selection_desc": "Away (+2.5)",
                     "specifier": "hcp=-2.5"},
             odds_check={"checked": True, "book_odds": 1.36,
                         "checked_at": "2026-12-15T21:08:15Z"})
    v.update(kw)
    return v


EMPTY = {"bizCode": 10000, "data": {"markets": []}}


class TestEmptyMarketsGone(unittest.TestCase):
    def test_selection_empty_markets_becomes_no_markets(self):
        v = sel()
        st = r.refresh([v], lambda eid: EMPTY, pace=0)
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["no_bet_reason_code"], "no_markets")
        self.assertNotIn("needs_odds_refresh", v)
        self.assertEqual(st["pending_needs"], 0)
        self.assertEqual(st["failed"], 0)
        self.assertEqual(st["gone"], 1)

    def test_candidate_empty_markets_counted_gone_not_marked(self):
        v = sel(verdict="NO_BET", no_bet_reason_code="no_data")
        st = r.refresh([v], lambda eid: EMPTY, pace=0,
                       include_candidates=True)
        self.assertEqual(st["candidate_gone"], 1)
        self.assertEqual(st["failed"], 0)
        self.assertIsNotNone(v["market"])

    def test_missing_markets_key_stays_failed(self):
        v = sel()
        st = r.refresh([v], lambda eid: {"bizCode": 10000,
                                         "data": {}}, pace=0)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual(st["pending_needs"], 1)
        self.assertEqual(st["failed"], 1)


class TestEvBasis(unittest.TestCase):
    def _dc(self):
        return sel(market="Double Chance", outcome="Home or Away",
                   market_family="double_chance", odds=1.50,
                   confidence=65.3, c_hat=65.3, raw_prob=70.3,
                   implied_prob=70.9, value_edge=-5.6, raw_edge=-0.6,
                   ev_value=-2.0, p_win=0.421, p_draw=0.297,
                   p_push=0.0, ev_basis="c_hat_plus_push",
                   thin_data=True, data_score_published=39.0,
                   story_data_100=39.0,
                   score_breakdown={"edge": 36.0, "confidence": 65.3,
                                    "data": 39.0, "lowvar": 85.0,
                                    "news": 40.0, "total": 37.31},
                   bookAs={"market_id": "10",
                           "market_name": "Double Chance",
                           "selection_desc": "Home or Away",
                           "specifier": ""})

    def test_repricing_recomputes_ev_on_c_hat_basis(self):
        v = self._dc()
        payload = {"bizCode": 10000, "data": {"markets": [
            {"id": "10", "name": "Double Chance", "specifier": "",
             "outcomes": [{"desc": "Home or Away", "odds": 1.41},
                          {"desc": "Home or Draw", "odds": 1.28},
                          {"desc": "Draw or Away", "odds": 1.81}]}]}}
        st = r.refresh([v], lambda eid: payload, pace=0)
        self.assertEqual(st["ok"], 1)
        # c_hat 65.3 at 1.41, no push: 65.3*1.41 - 100 = -7.9
        self.assertAlmostEqual(v["ev_value"], -7.9, places=1)
        self.assertAlmostEqual(
            v["ev_value"], v["c_hat"] * v["odds"] - 100, places=1)

    def test_validator_r25_accepts_c_hat_basis_dc(self):
        v = self._dc()
        v.update(odds=1.41, ev_value=-7.9)
        msgs = []
        vb._check_dc(v, "A v B", True,
                     lambda m, in_slip: msgs.append(m))
        self.assertEqual(msgs, [])

    def test_validator_r25_accepts_c_hat_basis_dnb(self):
        v = sel(market="Draw No Bet", outcome="Home",
                market_family="draw_no_bet", odds=1.07,
                confidence=67.4, c_hat=67.4, raw_prob=88.1,
                ev_value=-10.1, p_win=0.724, p_draw=0.178,
                p_push=0.178, ev_basis="c_hat_plus_push")
        msgs = []
        vb._check_dnb(v, "A v B", True,
                      lambda m, in_slip: msgs.append(m))
        self.assertEqual(msgs, [])

    def test_validator_r25_still_fails_stale_ev(self):
        v = self._dc()
        v.update(odds=1.41, ev_value=-2.0)
        msgs = []
        vb._check_dc(v, "A v B", True,
                     lambda m, in_slip: msgs.append(m))
        self.assertEqual(len(msgs), 1)
        self.assertIn("R25", msgs[0])


def d42_verdict():
    """Dinamo U19 shape: D-42 fired at Data 15, Data later 55."""
    return dict(
        eventId="sr:match:74236482", home="GNK Dinamo Zagreb",
        away="NK Istra 1961", league="U19 Prva NL Juniori",
        level="U19", verdict="NO_BET", market=None, outcome=None,
        odds=1.81, confidence=None, raw_prob=49.0,
        p_win=0.263, p_draw=0.227, thin_data=False,
        data_score_published=55.0, story_data_100=55.0,
        verdict_data_score=55.0, score_breakdown={"data": 55.0},
        combined_score=None, no_bet_reason_code="nonsenior_thin",
        no_bet_bucket="nonsenior_thin",
        no_bet_reason="D-42: thin stats data (Data 15 < 40).",
        story_pick={"market": "Double Chance",
                    "outcome": "Draw or Away",
                    "family": "double_chance", "odds": 1.81,
                    "confidence": 43.3},
        story_runner_up={"market": "Double Chance",
                         "outcome": "Home or Away",
                         "family": "double_chance", "specifier": "",
                         "odds": 1.16, "confidence": 65.7,
                         "value_edge": -4.1, "raw_edge": -4.1,
                         "implied_prob": 78.5},
        gated_original_pick={
            "market": None, "outcome": None, "odds": None,
            "confidence": 45.2,
            "bookAs": {"market_name": "Double Chance",
                       "specifier": "",
                       "selection_desc": "Draw or Away",
                       "market_id": "10"}},
        evaluated_families={"double_chance": {
            "selected": False, "combined_score": 18.1,
            "best_line": {"market": "Double Chance",
                          "market_id": "10", "specifier": "",
                          "outcome": "Home or Draw", "odds": 1.28,
                          "raw_prob": 73.7, "implied_prob": 71.2,
                          "combined_score": 34.11,
                          "confidence": 72.2, "value_edge": -7.6,
                          "raw_edge": -5.6,
                          "score_breakdown": {
                              "edge": 31.0, "confidence": 72.2,
                              "data": 15, "lowvar": 85.0,
                              "news": 50, "total": 34.11}}}})


class TestD42Resurrection(unittest.TestCase):
    def test_data55_nonsenior_ships_labelled_selection(self):
        v = d42_verdict()
        board_gate.apply_board_gate([v], {}, {},
                                    defer_odds_refresh=False)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIsNone(v["no_bet_reason_code"])
        self.assertEqual(v["market"], "Double Chance")
        # p_win stamped in validator semantics: P(home) for 1X.
        self.assertAlmostEqual(v["p_win"], 0.510, places=3)
        self.assertAlmostEqual(v["p_draw"], 0.227, places=3)

    def test_refresh_regate_loop_prices_resurrected_leg(self):
        v = d42_verdict()
        payload = {"bizCode": 10000, "data": {"markets": [
            {"id": "10", "name": "Double Chance", "specifier": "",
             "outcomes": [{"desc": "Home or Draw", "odds": 1.30},
                          {"desc": "Home or Away", "odds": 1.16},
                          {"desc": "Draw or Away", "odds": 1.81}]}]}}
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "verdicts.json"), "w") as f:
                json.dump({"verdicts": [v]}, f)
            code = r.main(["--run-dir", run, "--date", "2026-12-16",
                           "--pace", "0", "--no-batch",
                           "--no-snapshot"],
                          fetch_fn=lambda eid: payload)
            self.assertEqual(code, 0)
            with open(os.path.join(run, "verdicts.json")) as f:
                out = json.load(f)["verdicts"][0]
        self.assertEqual(out["verdict"], "SELECTION")
        self.assertNotIn("needs_odds_refresh", out)
        self.assertEqual(out["odds"], 1.30)


if __name__ == "__main__":
    unittest.main()
