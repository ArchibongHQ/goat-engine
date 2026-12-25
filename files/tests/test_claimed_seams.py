#!/usr/bin/env python3
"""Claimed seams: coherence, slip leg, panel, scoring, morning."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import claimed_probability as cp
import coherence_gate as cg
import slip_builder as sb

IDENT = {"event_id": "sr:match:1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over"}


def claim(fraction=0.6, engine="goat", ident=None, source="verdict"):
    return cp.build_claimed_probability(
        probability_fraction=fraction, chosen_engine=engine,
        identity=dict(ident or IDENT), board_date="2026-12-26",
        generation_id="gen-1", generation_binding_limit=None,
        signed_at_wat="2026-12-26T01:00:00+01:00",
        source_card_field="clean.probability",
        probability_source=source)


def verdict(**over):
    v = {"eventId": "sr:match:1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over", "odds": 1.8,
         "raw_prob": 70.0, "implied_prob": 55.6,
         "chosen_engine": "goat", "claimed_probability": claim(),
         "confidence": 60.0, "confidence_calibrated": 60.0,
         "c_hat": 60.0, "p_win_pct": 60.0,
         "confidence_source": "arbiter_signed_final"}
    v.update(over)
    return v


class TestCoherenceSeam(unittest.TestCase):
    def test_normalise_preserves_signed_mirrors_goat_names(self):
        v = verdict()
        before = copy.deepcopy(v["claimed_probability"])
        cg.normalise(v)
        self.assertEqual(v["claimed_probability"], before)
        self.assertEqual(v["confidence"], 60.0)
        self.assertEqual(v["c_hat"], 60.0)
        self.assertIn("goat_coherence_confidence_pct", v)
        self.assertNotEqual(v["goat_coherence_confidence_pct"], 60.0)
        self.assertTrue(
            v["claimed_probability_conflict"]["conflict"])
        self.assertEqual(cg.probability_truth_violations(v), [])

    def test_identity_change_clears_claim(self):
        v = verdict(outcome="Under")
        cg.normalise(v)
        self.assertNotIn("claimed_probability", v)
        self.assertEqual(v["claimed_probability_stale_reason"],
                         "identity_changed_after_signing")

    def test_hidden_conflict_is_violation(self):
        v = verdict(goat_coherence_confidence_pct=70.0,
                    goat_coherence_c_hat_pct=70.0, ev_value=26.0)
        self.assertIn("claimed_conflict_hidden",
                      cg.probability_truth_violations(v))

    def test_unsigned_row_keeps_existing_behaviour(self):
        v = verdict()
        del v["claimed_probability"]
        cg.normalise(v)
        self.assertEqual(v["confidence"], v["c_hat"])
        self.assertNotIn("goat_coherence_confidence_pct", v)


class TestSlipLegSeam(unittest.TestCase):
    def test_exact_leg_copies_deep(self):
        v = verdict()
        leg = {"eventId": "sr:match:1", "market": "Over/Under",
               "specifier": "2.5", "outcome": "Over", "odds": 1.9}
        sb._carry_exact_leg_gate_fields(leg, v)
        self.assertEqual(leg["claimed_probability_status"], "present")
        leg["claimed_probability"]["probability_fraction"] = 0.1
        self.assertEqual(
            v["claimed_probability"]["probability_fraction"], 0.6)

    def test_synthetic_leg_missing_never_inherits(self):
        v = verdict()
        leg = {"eventId": "sr:match:1", "market": "BTTS",
               "specifier": "", "outcome": "Yes", "odds": 1.9,
               "claimed_probability": claim()}
        sb._carry_exact_leg_gate_fields(leg, v)
        self.assertNotIn("claimed_probability", leg)
        self.assertEqual(leg["claimed_probability_status"], "missing")
        self.assertEqual(leg["claimed_probability_reason"],
                         "claimed_probability_identity_mismatch")

    def test_final_option_deep_copy_exact_only(self):
        v = verdict()
        leg = sb._final_option(v)
        leg["claimed_probability"]["probability_fraction"] = 0.1
        self.assertEqual(
            v["claimed_probability"]["probability_fraction"], 0.6)
        moved = verdict(outcome="Under")
        leg2 = sb._final_option(moved)
        self.assertNotIn("claimed_probability", leg2)
        self.assertEqual(leg2["claimed_probability_status"], "missing")


if __name__ == "__main__":
    unittest.main()


import panel as panel_mod
import scoring as scoring_mod


def pick(result="W", obj="claim", **over):
    p = {"eventId": "sr:match:1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over", "odds": 1.8,
         "raw_prob": 70.0, "confidence": 70.0,
         "chosen_engine": "goat", "market_family": "totals",
         "home": "A", "away": "B", "league": "L",
         "grade": {"outcome": result, "profit_units": 0.8},
         "clv": {}}
    if obj == "claim":
        p["claimed_probability"] = claim()
    elif obj is not None:
        p["claimed_probability"] = obj
    p.update(over)
    return p


class TestPanelSeam(unittest.TestCase):
    def test_p_only_signed_fraction_no_p_ship(self):
        row = panel_mod.ledger_row_for_pick(pick())
        self.assertEqual(row["p"], 0.6)
        self.assertNotIn("p_ship", row)
        self.assertEqual(row["claimed_probability_status"], "present")
        self.assertTrue(row["claimed_denominator_included"])
        missing = panel_mod.ledger_row_for_pick(pick(obj=None))
        self.assertIsNone(missing["p"])
        self.assertEqual(missing["claimed_probability_status"],
                         "missing")
        market = panel_mod.ledger_row_for_pick(
            pick(obj=claim(source="bucket_fair_fallback_named")))
        self.assertIsNone(market["p"])
        self.assertEqual(market["claimed_probability_status"],
                         "invalid")

    def test_partial_headline_null_precount(self):
        block = panel_mod.calibration_block_for_picks(
            [pick(), pick(obj=None, eventId="sr:match:2")])
        self.assertEqual(block["claimed"]["denominator"], 2)
        self.assertEqual(block["claimed"]["present"], 1)
        self.assertEqual(block["claimed"]["missing"], 1)
        self.assertEqual(block["claimed"]["brier_status"], "partial")
        self.assertIsNone(block["brier_oracle"])
        self.assertIsNone(block["logloss_oracle"])
        self.assertIsNotNone(block["brier_present_subset_mean"])

    def test_empty_denominator_null_not_zero(self):
        block = panel_mod.calibration_block_for_picks(
            [pick(result="P")])
        self.assertEqual(block["claimed"]["denominator"], 0)
        self.assertIsNone(block["brier_oracle"])
        self.assertEqual(block["claimed"]["brier_status"],
                         "not_applicable")

    def test_complete_uses_signed(self):
        block = panel_mod.calibration_block_for_picks([pick()])
        self.assertEqual(block["claimed"]["brier_status"], "complete")
        self.assertAlmostEqual(block["brier_oracle"], 0.16)


class TestScoringLedgerSeam(unittest.TestCase):
    def test_ledger_p_ship_signed_or_null_with_provenance(self):
        rows = scoring_mod.to_ledger_rows(
            "2026-12-26",
            [pick(), pick(obj=None, eventId="sr:match:2")], {})
        self.assertEqual(rows[0]["p_ship"], 0.6)
        self.assertIsNone(rows[1]["p_ship"])
        for row in rows:
            self.assertEqual(row["claimed_row_version"], 1)
            self.assertEqual(row["claimed_denominator"], 2)
            self.assertEqual(row["q_definition"],
                             "raw_implied_not_devigged")
        self.assertEqual(rows[0]["claimed_probability_scale"],
                         "fraction_0_to_1")
        self.assertEqual(rows[0]["claimed_probability_basis"],
                         "unconditional_win_probability")
        self.assertEqual(rows[1]["claimed_probability_status"],
                         "missing")
        self.assertIsNotNone(rows[1]["claimed_probability_reason"])

    def test_legacy_rows_excluded_no_pooling(self):
        legacy = [{"date": "2026-12-01", "eventId": "x",
                   "marketType": "t", "result": "W", "p_ship": 0.666}]
        rows = scoring_mod.to_ledger_rows("2026-12-26", [pick()], {})
        summary = scoring_mod.claimed_ledger_summary(legacy + rows)
        self.assertEqual(summary["legacy_excluded"], 1)
        self.assertEqual(summary["denominator"], 1)
        self.assertEqual(summary["present"], 1)
        self.assertEqual(summary["legacy_claimed_scale"], None)
        self.assertEqual(summary["legacy_claimed_scale_reason"],
                         "legacy_tracker_no_scale_or_source_field")
