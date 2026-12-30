"""Three Odds booking backfill may add the lawful fifth leg.

Regression for 24 Dec 2026: four built legs repriced from 3.026 to
2.96 at booking. The refill cap was the builder count, so no fifth
Tier 1 Over 1.5 leg could restore the [3.00, 4.00) band and the
post-backfill gate removed every leg. The category cap is five.
"""
import json
import os
import sys
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import slip_gate  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))
NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def leg(eid, odds, p_model_pct=80.0, **over):
    out = {
        "eventId": eid, "home": "H" + eid, "away": "A" + eid,
        "league": "League", "level": "Senior",
        "kickoff_wat": "2026-12-24T21:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "market_family": "totals", "market_id": "18",
        "specifier": "total=1.5", "outcome": "Over 1.5",
        "odds": odds, "c_hat": p_model_pct - 2.0,
        "confidence": p_model_pct - 2.0,
        "confidence_calibrated": p_model_pct - 2.0,
        "confidence_basis": "calibrated_p_over15",
        "p_model_pct": p_model_pct, "raw_prob": p_model_pct,
        "implied_prob": round(100.0 / odds, 1),
        "value_edge": round(p_model_pct - 2.0 - 100.0 / odds, 1),
        "raw_edge": round(p_model_pct - 100.0 / odds, 1),
        "claimed_raw_edge_pts": round(p_model_pct - 100.0 / odds, 1),
        "combined_score": 80.0, "ranking_penalty_pts": 0.0,
        "combined_score_labelled": 80.0, "thin_data": False,
        "story_disagrees": False, "lb_ev": 0.05,
        "ev_value": round((p_model_pct - 2.0) * odds - 100.0, 1),
        "sourced_from": "tier1_calibrated_pool",
        "evaluated_not_selected": True,
        "evidence_verdict": "WEAKLY_SUPPORTED",
        "evidence_audit_stale": False,
        "goal_verifier": {"evidence_audit": {
            "verdict": "WEAKLY_SUPPORTED",
            "audited_market": "Over/Under",
            "audited_specifier": "total=1.5",
            "audited_outcome": "Over 1.5",
            "audited_odds": odds,
            "basis": "parity_exact_leg",
        }},
        "odds_age_hours": 0.0,
        "parity": {"ok": True, "reasons": []},
        "bookAs": {"market_id": "18", "market_name": "Over/Under",
                   "specifier": "total=1.5",
                   "selection_desc": "Over 1.5"},
    }
    out.update(over)
    return out


def sel(row, odds=None):
    return {
        "eventId": row["eventId"], "gameId": "1",
        "marketId": str(row["market_id"]),
        "specifier": row.get("specifier") or "",
        "outcomeId": "9",
        "odds": row["odds"] if odds is None else odds,
        "_match": f"{row['home']} v {row['away']}",
        "_market": row["market"], "_outcome": row["outcome"],
        "_market_id": str(row["market_id"]),
        "_analysed_odds": row["odds"],
        "_kickoff_wat": row["kickoff_wat"],
    }


def drifted_four():
    # Built product 3.026 at analysed prices. Bound prices below
    # reprice the same four legs to 2.96, the 24 Dec failure.
    analysed = [1.30, 1.37, 1.46, 1.163]
    bound = [1.28, 1.35, 1.44, 1.188]
    legs = [leg(f"e{i}", odds, p_model_pct=p)
            for i, (odds, p) in enumerate(
                zip(analysed, [85.8, 75.9, 76.0, 88.0]))]  # e3 chance keeps bound lb_ev above the 29 Dec clean floor
    current = [(row, sel(row, odds))
               for row, odds in zip(legs, bound)]
    return current


class TestThreeOddsBackfillFive(unittest.TestCase):
    def refill(self, pool, category="three_odds"):
        return booker.refill_slip(
            drifted_four(), pool,
            lambda row: (sel(row), None, {}),
            want_legs=4, max_legs=5, floor=3.0, ceiling=4.0,
            rank_mode="calibrated_p", now=NOW,
            leg_ok=booker._definition_predicate(category, CFG),
            category=category, cfg=CFG)

    def test_drift_below_floor_adds_lawful_fifth_to_band(self):
        fifth = leg("e5", 1.19, p_model_pct=80.0)
        out = self.refill([fifth])
        self.assertEqual(sorted(row["eventId"]
                                for row, _ in out["legs"]),
                         ["e0", "e1", "e2", "e3", "e5"])
        self.assertEqual([row["eventId"] for row in out["added"]],
                         ["e5"])
        self.assertGreaterEqual(out["total_odds"], 3.0)
        self.assertLess(out["total_odds"], 4.0)
        self.assertIsNone(out["shortfall"])

        kept, removed, record = slip_gate.enforce_post_backfill(
            "three_odds", out["legs"], requested=4, cfg=CFG)
        self.assertEqual(len(kept), 5, record)
        self.assertEqual(removed, [])
        self.assertTrue(record["ok"], record)
        self.assertIs(record["lawful_fifth"], True)
        direct = slip_gate.validate_post_backfill(
            "three_odds", out["legs"], requested=4, cfg=CFG)
        self.assertFalse(any(v.startswith("overfill")
                             for v in direct["violations"]), direct)

    def test_enhanced_same_tier1_definition_may_add_fifth(self):
        out = self.refill([leg("e5", 1.19, p_model_pct=80.0)],
                          category="three_odds_enhanced")
        self.assertEqual(len(out["legs"]), 5)
        self.assertIsNone(out["shortfall"])

    def test_fifth_below_probability_floor_never_pads(self):
        out = self.refill([leg("e5", 1.19, p_model_pct=69.9)])
        self.assertEqual(len(out["legs"]), 4)
        self.assertEqual(out["added"], [])
        self.assertIn("shortfall", out["shortfall"])

    def test_fifth_joint_below_floor_never_pads(self):
        current = drifted_four()
        for row, _selection in current:
            row["p_model_pct"] = 72.0
            row["raw_prob"] = 72.0
            row["c_hat"] = 70.0
            row["confidence"] = 70.0
            row["confidence_calibrated"] = 70.0
            row["value_edge"] = round(70.0 - row["implied_prob"], 1)
            row["raw_edge"] = round(72.0 - row["implied_prob"], 1)
            row["claimed_raw_edge_pts"] = row["raw_edge"]
            row["ev_value"] = round(70.0 * row["odds"] - 100.0, 1)
        out = booker.refill_slip(
            current, [leg("e5", 1.19, p_model_pct=70.0)],
            lambda row: (sel(row), None, {}),
            want_legs=4, max_legs=5, floor=3.0, ceiling=4.0,
            rank_mode="calibrated_p", now=NOW,
            leg_ok=booker._definition_predicate("three_odds", CFG),
            category="three_odds", cfg=CFG)
        # 0.72^4 * 0.70 = 0.188, below the 0.25 joint floor.
        self.assertEqual(len(out["legs"]), 4)
        self.assertEqual(out["added"], [])

    def test_ceiling_candidate_skipped_for_lawful_fifth(self):
        too_big = leg("e5", 1.40, p_model_pct=90.0)
        fits = leg("e6", 1.19, p_model_pct=80.0)
        out = self.refill([too_big, fits])
        self.assertEqual([row["eventId"] for row in out["added"]],
                         ["e6"])
        self.assertEqual(len(out["legs"]), 5)
        self.assertLess(out["total_odds"], 4.0)

    def test_gate_removes_unlawful_fifth_and_empties_below_band(self):
        out = self.refill([leg("e5", 1.19, p_model_pct=80.0)])
        fifth = [row for row, _sel in out["legs"]
                 if row["eventId"] == "e5"][0]
        fifth["p_model_pct"] = 69.9
        fifth["raw_prob"] = 69.9
        direct = slip_gate.validate_post_backfill(
            "three_odds", out["legs"], requested=4, cfg=CFG)
        self.assertTrue(any(v.startswith("overfill")
                            for v in direct["violations"]), direct)
        kept, removed, record = slip_gate.enforce_post_backfill(
            "three_odds", out["legs"], requested=4, cfg=CFG)
        self.assertEqual(kept, [])
        self.assertIn("overfill_cap",
                      [reason for _row, reason in removed])
        self.assertFalse(record["ok"])

    def test_bridge_and_kickoff_buffer_still_block_fifth(self):
        bridge = leg("bridge", 1.19, p_model_pct=90.0,
                     market="1X2", market_family="1x2",
                     market_id="1", specifier="",
                     outcome="Home")
        soon = leg("soon", 1.19, p_model_pct=90.0,
                   kickoff_wat="2026-12-24T13:20:00+01:00")
        out = self.refill([bridge, soon])
        self.assertEqual(len(out["legs"]), 4)
        self.assertEqual(out["added"], [])
        self.assertIn("kickoff_too_close",
                      [drop["reason"] for drop in out["drops"]])

    def test_generic_category_still_never_exceeds_builder_count(self):
        current = [(leg(f"e{i}", 1.20), sel(leg(f"e{i}", 1.20)))
                   for i in range(4)]
        out = booker.refill_slip(
            current, [leg("e5", 1.50)],
            lambda row: (sel(row), None, {}),
            want_legs=4, max_legs=50, floor=3.0, ceiling=None,
            now=NOW, category="goal_rush", cfg=CFG)
        self.assertEqual(len(out["legs"]), 4)
        self.assertEqual(out["added"], [])

    def test_tier1_pool_stamps_over15_probability_not_verdict_pick(self):
        verdict = leg("e9", 1.50, p_model_pct=91.2)
        verdict.update({
            "market": "Over/Under", "outcome": "Over 0.5",
            "specifier": "total=0.5", "raw_prob": 66.3,
            "evaluated_families": {"totals": {"best_line": {
                "market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.19, "confidence": 78.8,
                "raw_prob": 80.0, "implied_prob": 78.3,
                "value_edge": 0.5, "raw_edge": 1.7}}},
        })
        pool = booker._tier1_backfill_pool([verdict], "three_odds", CFG)
        self.assertEqual(len(pool), 1)
        self.assertEqual(pool[0]["p_model_pct"], 80.0)
        self.assertEqual(pool[0]["raw_prob"], 80.0)
        self.assertEqual(pool[0]["c_hat"], 78.8)
        self.assertIs(pool[0]["evaluated_not_selected"], True)
        self.assertEqual(pool[0]["confidence_basis"],
                         "calibrated_p_over15")
        audit = pool[0]["goal_verifier"]["evidence_audit"]
        self.assertEqual(
            (audit["audited_market"], audit["audited_specifier"],
             audit["audited_outcome"], audit["audited_odds"]),
            ("Over/Under", "total=1.5", "Over 1.5", 1.19))
        self.assertIsNone(booker._reprice_reason(
            "three_odds", pool[0], pool[0]["odds"]))


if __name__ == "__main__":
    unittest.main()
