"""A5/C4 pricing audit tests: one push-aware EV, DC margin removal,
uniform-implied block, deterministic verdict repair. Hay case included.
Run from c-pricing/: python3 -m unittest discover -s tests -p test_pricing_ev_audit.py
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Sibling modules outside this patch scope (xg_provenance, no_bet_codes,
# market_register) resolve from the repo files dir in staging only.
sys.path.append(os.path.expanduser("~/workspace/goat-engine/files"))

import goat_pricing as gp
import model_core as mc


def hay():
    return {
        "home": "Hay AL Amir Hassan", "away": "Ramtha SC",
        "eventId": "sr:match:77400040", "verdict": "SELECTION",
        "market": "Double Chance", "market_family": "double_chance",
        "outcome": "Home or Draw", "odds": 5.0, "raw_prob": 63.0,
        "implied_prob": 20.0, "raw_edge": 43.0, "value_edge": 38.0,
        "edge_live_pts": 43.0, "claimed_raw_edge_pts": 43.0,
        "ev_value": 190.0, "ev_basis": "c_hat_plus_push", "c_hat": 58.0,
        "p_win_pct": 63.0, "p_push_pct": 0.0, "p_lose_pct": 37.0,
        "p_win": 0.37, "p_draw": 0.26, "slip_eligible": True,
        "dc_basis": "unconditional EV: P(win)=58.0% P(push)=0.0% "
                    "P(lose)=42.0% confidence=58.0% EV=190.0 pts",
        "evaluated_families": {"1x2": {"reason":
            "Model H 37.0% / D 26.0% / A 37.0% vs margin-removed "
            "implied H 34.0% / D 34.0% / A 34.0%. Not offered."}},
    }


class TestCanonicalEv(unittest.TestCase):
    def test_push_aware_ev(self):
        # 50% win, 25% push, odds 2.0: 0.5*2 + 0.25 - 1 = +25 pts.
        self.assertAlmostEqual(gp.push_aware_ev_pts(0.50, 0.25, 2.0), 25.0)
        # No push reduces to plain EV; DNB/DC helpers agree with it.
        self.assertAlmostEqual(gp.push_aware_ev_pts(0.63, 0.0, 5.0), 215.0)
        self.assertAlmostEqual(
            gp.dnb_ev(0.5, 0.25, 2.0), gp.push_aware_ev_pts(0.5, 0.25, 2.0))
        self.assertAlmostEqual(
            gp.dc_ev(0.37, 0.26, 5.0, "1X"),
            gp.push_aware_ev_pts(0.63, 0.0, 5.0))

    def test_value_edge_push_half_credit(self):
        self.assertAlmostEqual(gp.value_edge_pts(50.0, 25.0, 60.0), 2.5)

    def test_dc_margin_removed_from_actual_triple(self):
        # Hay book: 1X 5.0, 12 1.01, X2 1.01. Covers sum to 2, not 1.
        out = gp.dc_margin_removed_implied(5.0, 1.01, 1.01)
        q = [1 / 5.0, 1 / 1.01, 1 / 1.01]
        self.assertAlmostEqual(out["p_1x"], 2 * q[0] / sum(q))
        self.assertAlmostEqual(
            out["p_1x"] + out["p_12"] + out["p_x2"], 2.0)
        self.assertAlmostEqual(
            out["p_home"] + out["p_draw"] + out["p_away"], 1.0)
        # model_core copy agrees (no second formula drift).
        out2 = mc.margin_remove_dc(5.0, 1.01, 1.01)
        for k in out:
            self.assertAlmostEqual(out[k], out2[k])

    def test_uniform_implied_placeholder(self):
        self.assertTrue(gp.is_uniform_implied_placeholder([34, 34, 34]))
        self.assertFalse(gp.is_uniform_implied_placeholder([36, 26.5, 37.5]))
        self.assertFalse(gp.is_uniform_implied_placeholder([20, 30, 50]))


class TestRepair(unittest.TestCase):
    def test_hay_edge_suppressed_without_dc_triple(self):
        r = gp.repair_verdict_pricing(hay())
        self.assertTrue(r["edge_suppressed"])
        self.assertIn("uniform_implied", r["edge_suppressed_reason"])
        for f in ("raw_edge", "value_edge", "edge_live_pts",
                  "claimed_raw_edge_pts", "ev_value", "ev_printed_pts"):
            self.assertIsNone(r[f], f)
        self.assertFalse(r["slip_eligible"])
        # Canonical split still repaired: p_win is c_hat, sums to 100.
        self.assertEqual(r["p_win_pct"], 58.0)
        self.assertAlmostEqual(
            r["p_win_pct"] + r["p_push_pct"] + r["p_lose_pct"], 100.0)
        self.assertNotIn("EV=190", r["dc_basis"])

    def test_hay_priced_from_dc_triple_still_blocked_by_uniform(self):
        # Even with the triple, the 34/34/34 placeholder blocks the claim.
        r = gp.repair_verdict_pricing(
            hay(), dc_odds={"1X": 5.0, "12": 1.01, "X2": 1.01})
        self.assertTrue(r["edge_suppressed"])
        self.assertIsNone(r["ev_value"])

    def test_dc_priced_from_triple_when_implied_real(self):
        v = hay()
        v["evaluated_families"] = {"1x2": {"reason":
            "implied H 5.0% / D 8.0% / A 87.0%"}}
        r = gp.repair_verdict_pricing(
            v, dc_odds={"1X": 5.0, "12": 1.01, "X2": 1.01})
        self.assertFalse(r["edge_suppressed"])
        self.assertAlmostEqual(r["implied_prob"], 18.35, places=1)
        self.assertEqual(r["devig_method_live"], "dc_margin_removed")
        self.assertAlmostEqual(r["ev_value"], 58.0 * 5.0 - 100.0)
        self.assertAlmostEqual(r["value_edge"], 58.0 - r["implied_prob"])

    def test_push_row_recompute_and_idempotent(self):
        v = {"home": "A", "away": "B", "verdict": "SELECTION",
             "market": "Handicap", "market_family": "asian_handicap",
             "outcome": "Home (+1.0)", "odds": 1.22, "raw_prob": 72.8,
             "implied_prob": 77.07, "raw_edge": -4.3, "value_edge": 99.0,
             "edge_live_pts": -4.3, "claimed_raw_edge_pts": 99.0,
             "ev_value": 99.0, "c_hat": 57.5, "p_win_pct": 62.5,
             "p_push_pct": 20.6, "p_lose_pct": 16.9,
             "slip_eligible": True}
        r = gp.repair_verdict_pricing(v)
        self.assertAlmostEqual(r["ev_value"], 57.5 * 1.22 + 20.6 - 100)
        self.assertAlmostEqual(r["value_edge"], 57.5 + 10.3 - 77.07)
        self.assertAlmostEqual(r["raw_edge"], 72.8 - 77.07)
        self.assertEqual(r["claimed_raw_edge_pts"], r["raw_edge"])
        self.assertAlmostEqual(r["ev_printed_pts"], round(r["ev_value"], 1))
        self.assertEqual(gp.repair_verdict_pricing(copy.deepcopy(r)), r)
        self.assertEqual(v["ev_value"], 99.0)  # input untouched

    def test_no_odds_no_claim(self):
        v = hay(); v["odds"] = None; v["verdict"] = "NO_BET"
        r = gp.repair_verdict_pricing(v)
        self.assertTrue(r["edge_suppressed"])
        self.assertIsNone(r["ev_value"])


class TestValidatorR33(unittest.TestCase):
    def _check(self, v):
        import validate_board as vb
        msgs = []
        vb._check_pricing_ev(v, "tag", True,
                             lambda m, in_slip: msgs.append(m))
        return msgs

    def test_hay_unrepaired_fails(self):
        msgs = self._check(hay())
        self.assertTrue(any("R33" in m for m in msgs), msgs)

    def test_hay_repaired_passes(self):
        self.assertEqual(self._check(gp.repair_verdict_pricing(hay())), [])

    def test_printed_ev_mismatch_fails(self):
        v = gp.repair_verdict_pricing({
            "home": "A", "away": "B", "verdict": "SELECTION",
            "market": "Over/Under", "market_family": "totals",
            "outcome": "Over 1.5", "odds": 1.52, "raw_prob": 62.3,
            "implied_prob": 60.21, "c_hat": 57.3, "p_win_pct": 62.3,
            "p_push_pct": 0.0, "p_lose_pct": 37.7, "slip_eligible": True})
        self.assertEqual(self._check(v), [])
        v["ev_printed_pts"] = 99.0
        self.assertTrue(any("printed" in m for m in self._check(v)))
        v2 = gp.repair_verdict_pricing({
            "home": "A", "away": "B", "verdict": "SELECTION",
            "market": "Over/Under", "market_family": "totals",
            "outcome": "Over 1.5", "odds": 1.52, "raw_prob": 62.3,
            "implied_prob": 60.21, "c_hat": 57.3, "p_win_pct": 62.3,
            "p_push_pct": 0.0, "p_lose_pct": 37.7, "slip_eligible": True})
        v2["rationale"] = "value here, EV=+99.0 pts"
        self.assertTrue(any("printed" in m for m in self._check(v2)))


class TestDcProducerPricing(unittest.TestCase):
    """20 Dec 2026 board: DC picks shipped raw_implied_no_devig at
    merge, then refresh overwrote the stamp with
    analysis_implied_kept_non_partition_refresh. Both producers must
    price DC margin-removed from the actual triple (R33)."""

    def test_devig_shadow_prices_dc_margin_removed(self):
        import devig_shadow
        rec = devig_shadow.shadow_record({
            "odds": [1.30, 1.28, 2.10], "family": "double_chance",
            "fixture_id": "sr:match:1", "date": "2026-12-20"})
        self.assertEqual(rec["method"], "dc_margin_removed")
        fair = gp.dc_margin_removed_implied(1.30, 1.28, 2.10)
        self.assertAlmostEqual(rec["shadow_p"][0], fair["p_1x"], places=5)
        self.assertAlmostEqual(sum(rec["shadow_p"]), 2.0, places=5)

    def test_refresh_reprices_dc_from_fresh_triple(self):
        import refresh_selection_odds as rso
        import validate_board as vb
        v = {
            "home": "A", "away": "B", "eventId": "sr:match:1",
            "verdict": "SELECTION", "market": "Double Chance",
            "market_family": "double_chance",
            "outcome": "Home or Draw", "odds": 1.30,
            "raw_prob": 80.0, "c_hat": 72.6, "p_win_pct": 72.6,
            "p_push_pct": 0.0, "implied_prob": 76.92,
            "raw_edge": 3.08, "value_edge": -4.32,
            "edge_live_pts": 3.08, "claimed_raw_edge_pts": 3.08,
            "ev_value": -5.6, "slip_eligible": True,
            "devig_method_live": "raw_implied_no_devig",
            "bookAs": {"market_id": "10", "market_name": "Double Chance",
                       "specifier": "",
                       "selection_desc": "Home or Draw"},
        }
        payload = {"data": {"markets": [{
            "id": "10", "name": "Double Chance", "specifier": "",
            "outcomes": [
                {"desc": "Home or Draw", "odds": "1.32"},
                {"desc": "Home or Away", "odds": "1.28"},
                {"desc": "Draw or Away", "odds": "2.10"}]}]}}
        out = rso._apply_payload(
            v, payload, "2026-12-20T10:00:00Z", "test",
            lambda: "2026-12-20T10:00:00Z")
        self.assertEqual(out, "ok")
        self.assertEqual(v["devig_method_live"], "dc_margin_removed")
        fair = gp.dc_margin_removed_implied(1.32, 1.28, 2.10)
        self.assertAlmostEqual(
            v["implied_prob"], fair["p_1x"] * 100.0, places=3)
        self.assertEqual(v["dc_odds"],
                         {"1X": 1.32, "12": 1.28, "X2": 2.10})
        msgs = []
        vb._check_pricing_ev(v, "tag", True,
                             lambda m, in_slip: msgs.append(m))
        self.assertEqual(msgs, [])


if __name__ == "__main__":
    unittest.main()
