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


import morning_scoring as morning_mod


class TestMorningSeam(unittest.TestCase):
    def test_claimed_block_provenance_not_pick_confidence(self):
        block = morning_mod.claimed_block(
            [pick(), pick(obj=None, eventId="sr:match:2",
                          result="L")], 0.5)
        self.assertEqual(block["tracker_version"], 2)
        self.assertEqual(block["denominator"], 2)
        self.assertEqual(block["present"], 1)
        self.assertEqual(block["missing"], 1)
        self.assertAlmostEqual(
            block["mean_claimed_confidence_graded"], 60.0)
        self.assertIsNone(block["gap_fraction"])
        self.assertEqual(block["brier_status"], "partial")
        self.assertIsNone(block["brier"])
        self.assertEqual(block["scale"], "fraction_0_to_1")
        self.assertEqual(block["basis"],
                         "unconditional_win_probability")

    def test_brier_block_partial_null_with_counts(self):
        calibration = panel_mod.calibration_block_for_picks(
            [pick(), pick(obj=None, eventId="sr:match:2")])
        block = morning_mod.brier_block(calibration)
        self.assertIsNone(block["model"])
        self.assertEqual(block["brier_status"], "partial")
        self.assertEqual(block["denominator"], 2)
        self.assertEqual(block["present"], 1)

    def test_morning_complete_label_not_diagnostic(self):
        calibration = panel_mod.calibration_block_for_picks([pick()])
        block = morning_mod.brier_block(calibration)
        self.assertEqual(block["brier_status"], "complete")
        self.assertIsNotNone(block["model"])
        self.assertEqual(block["present_subset_n"], 0)
        self.assertIsNone(block["brier_present_subset_mean"])
        self.assertEqual(block["present_subset_label"],
                         "complete denominator, no subset mean")
        self.assertEqual(block["market_status"], "complete")
        self.assertEqual(block["market_valid"], 1)

    def test_morning_market_partial_nulls_and_names_counts(self):
        ident2 = dict(IDENT, event_id="sr:match:2")
        calibration = panel_mod.calibration_block_for_picks(
            [pick(), pick(eventId="sr:match:2", odds=None,
                          claimed_probability=claim(ident=ident2))])
        self.assertEqual(calibration["claimed"]["brier_status"],
                         "complete")
        block = morning_mod.brier_block(calibration)
        self.assertIsNone(block["model"])
        self.assertIsNone(block["market"])
        self.assertIsNone(block["skill"])
        self.assertEqual(block["brier_status"], "partial")
        self.assertEqual(block["log_loss_status"], "partial")
        self.assertEqual(block["market_status"], "partial")
        self.assertEqual(block["market_valid"], 1)
        self.assertEqual(block["market_missing"], 1)
        self.assertEqual(block["market_invalid"], 0)
        self.assertEqual(block["present_subset_n"], 1)
        self.assertIn("market odds incomplete",
                      block["present_subset_label"])
        self.assertIn("market odds valid 1 of present 2",
                      block["note"])

    def test_morning_legacy_complete_defaults_complete_label(self):
        calibration = {"brier_oracle": 0.16, "brier_market": 0.20,
                       "brier_skill": 0.04, "logloss_oracle": 0.5,
                       "logloss_market": 0.6, "n": 1,
                       "claimed": {"brier_status": "complete",
                                   "log_loss_status": "complete",
                                   "present": 1, "denominator": 1,
                                   "missing": 0, "invalid": 0,
                                   "excluded": 0, "conflict_count": 0,
                                   "scale": "fraction_0_to_1"}}
        block = morning_mod.brier_block(calibration)
        self.assertEqual(block["present_subset_n"], 0)
        self.assertEqual(block["present_subset_label"],
                         "complete denominator, no subset mean")

    def test_morning_outer_partial_renulls_unnulled_caller(self):
        calibration = {"brier_oracle": 0.16, "brier_market": 0.20,
                       "brier_skill": 0.04, "logloss_oracle": 0.5,
                       "logloss_market": 0.6, "n": 2,
                       "brier_status": "partial",
                       "log_loss_status": "partial",
                       "market_status": "partial",
                       "market_valid": 1, "market_missing": 1,
                       "market_invalid": 0,
                       "brier_present_subset_mean": 0.16,
                       "present_subset_n": 1,
                       "present_subset_label":
                           "market odds incomplete, subset "
                           "diagnostic only, not headline",
                       "claimed": {"brier_status": "complete",
                                   "log_loss_status": "complete",
                                   "present": 2, "denominator": 2,
                                   "missing": 0, "invalid": 0,
                                   "excluded": 0, "conflict_count": 0,
                                   "scale": "fraction_0_to_1"}}
        block = morning_mod.brier_block(calibration)
        self.assertIsNone(block["model"])
        self.assertIsNone(block["market"])
        self.assertEqual(block["brier_status"], "partial")

    def test_morning_market_partial_forces_partial(self):
        # Lane845: market_status partial forces both outer
        # statuses partial and re-nulls, whatever the claimed or
        # outer status says. Both inconsistent shapes from
        # lane838: no outer status with claimed complete, and
        # outer complete beside market partial.
        base = {"brier_oracle": 0.5, "brier_market": 0.5,
                "brier_skill": 0.5, "logloss_oracle": 0.5,
                "logloss_market": 0.5, "n": 4,
                "market_status": "partial",
                "market_denominator": 4, "market_valid": 3,
                "market_missing": 1, "market_invalid": 0,
                "market_reason": "market_odds_missing",
                "claimed": {"brier_status": "complete",
                            "log_loss_status": "complete",
                            "present": 4, "denominator": 4,
                            "missing": 0, "invalid": 0,
                            "excluded": 0, "conflict_count": 0,
                            "scale": "fraction_0_to_1"}}
        for outer in (None, "complete"):
            with self.subTest(outer=outer):
                calibration = copy.deepcopy(base)
                if outer is not None:
                    calibration["brier_status"] = outer
                    calibration["log_loss_status"] = outer
                block = morning_mod.brier_block(calibration)
                self.assertIsNone(block["model"])
                self.assertIsNone(block["market"])
                self.assertIsNone(block["skill"])
                self.assertEqual(block["brier_status"], "partial")
                self.assertEqual(block["log_loss_status"], "partial")
                self.assertEqual(block["market_status"], "partial")
                self.assertIn("claimed calibration partial",
                              block["note"])
                self.assertIn("market odds valid 3 of present 4",
                              block["note"])
                self.assertNotIn("log-loss 0.5", block["note"])

    def test_morning_market_partial_without_claimed_never_headline(self):
        # Lane869: the lane845 forcing sat inside the claimed
        # branch, so claimed absent, empty, or null beside a
        # stated partial market fell to legacy and printed a
        # complete-looking headline. A stated partial market
        # never prints headline values on any path. True legacy
        # with no market fields keeps the old shape.
        base = {"brier_oracle": 0.5, "brier_market": 0.4,
                "brier_skill": 0.1, "logloss_oracle": 0.5,
                "logloss_market": 0.6, "n": 4,
                "market_status": "partial",
                "market_denominator": 4, "market_valid": 3,
                "market_missing": 1, "market_invalid": 0,
                "market_reason": "market_odds_missing"}
        for claimed in ("absent", {}, None):
            with self.subTest(claimed=claimed):
                calibration = copy.deepcopy(base)
                if claimed != "absent":
                    calibration["claimed"] = claimed
                block = morning_mod.brier_block(calibration)
                self.assertIsNone(block["model"])
                self.assertIsNone(block["market"])
                self.assertIsNone(block["skill"])
                self.assertEqual(block["brier_status"], "partial")
                self.assertEqual(block["log_loss_status"], "partial")
                self.assertEqual(block["market_status"], "partial")
                self.assertEqual(block["market_valid"], 3)
                self.assertEqual(block["market_denominator"], 4)
                self.assertIn("market odds valid 3 of present 4",
                              block["note"])
                self.assertNotIn("beat", block["note"])
                self.assertNotIn("log-loss 0.5", block["note"])
        legacy = {"brier_oracle": 0.5, "brier_market": 0.4,
                  "brier_skill": 0.1, "logloss_oracle": 0.5,
                  "logloss_market": 0.6, "n": 4}
        block = morning_mod.brier_block(legacy)
        self.assertEqual(block["model"], 0.5)
        self.assertEqual(block["market"], 0.4)
        self.assertEqual(block["skill"], 0.1)
        self.assertIn("beat the de-vigged market", block["note"])
        self.assertIn("log-loss 0.5 vs market 0.6", block["note"])
        self.assertNotIn("market_status", block)
        # A stated partial outer status alone, and a stated
        # complete market alone: the first never prints, the
        # second stays legacy.
        block = morning_mod.brier_block(
            dict(legacy, brier_status="partial"))
        self.assertIsNone(block["model"])
        self.assertEqual(block["brier_status"], "partial")
        block = morning_mod.brier_block(
            dict(legacy, market_status="complete"))
        self.assertEqual(block["model"], 0.5)
        self.assertIn("beat the de-vigged market", block["note"])

    def test_morning_status_stronger_truth_and_spellings(self):
        # Lane869 same family: nested stopped beside outer
        # complete is stopped, the stronger truth; a complete
        # subset label never survives forced partial; Partial
        # and COMPLETE spellings canonicalise against the
        # closed producer vocabulary; claimed as a list or
        # string refuses by shape, never raises, never prints.
        claimed = {"brier_status": "stopped",
                   "log_loss_status": "stopped",
                   "present": 4, "denominator": 4,
                   "missing": 0, "invalid": 0,
                   "excluded": 0, "conflict_count": 0,
                   "scale": "fraction_0_to_1"}
        calibration = {"brier_oracle": 0.5, "brier_market": 0.4,
                       "brier_skill": 0.1, "logloss_oracle": 0.5,
                       "logloss_market": 0.6, "n": 4,
                       "brier_status": "complete",
                       "log_loss_status": "complete",
                       "market_status": "partial",
                       "market_denominator": 4, "market_valid": 3,
                       "market_missing": 1, "market_invalid": 0,
                       "present_subset_n": 0,
                       "present_subset_label":
                           "complete denominator, no subset mean",
                       "claimed": claimed}
        block = morning_mod.brier_block(calibration)
        self.assertIsNone(block["model"])
        self.assertEqual(block["brier_status"], "stopped")
        self.assertEqual(block["log_loss_status"], "stopped")
        self.assertIn("claimed calibration stopped", block["note"])
        self.assertNotIn("complete denominator",
                         block["present_subset_label"])
        self.assertEqual(block["present_subset_n"], 3)
        self.assertIn("market odds incomplete",
                      block["present_subset_label"])

        complete_claimed = dict(claimed, brier_status="complete",
                                log_loss_status="complete")
        for market_status, outer in (("Partial", None),
                                     ("partial", "COMPLETE"),
                                     (True, "complete")):
            with self.subTest(market_status=market_status,
                              outer=outer):
                calibration = {
                    "brier_oracle": 0.5, "brier_market": 0.4,
                    "brier_skill": 0.1, "logloss_oracle": 0.5,
                    "logloss_market": 0.6, "n": 4,
                    "market_status": market_status,
                    "market_denominator": 4, "market_valid": 3,
                    "market_missing": 1, "market_invalid": 0,
                    "claimed": copy.deepcopy(complete_claimed)}
                if outer is not None:
                    calibration["brier_status"] = outer
                    calibration["log_loss_status"] = outer
                block = morning_mod.brier_block(calibration)
                self.assertIsNone(block["model"])
                self.assertEqual(block["brier_status"], "partial")
                self.assertEqual(block["market_status"], "partial")
                self.assertNotIn("complete", block["note"])

        for bad_claimed in ([], "claimed", 4):
            with self.subTest(claimed=type(bad_claimed).__name__):
                calibration = {
                    "brier_oracle": 0.5, "brier_market": 0.4,
                    "brier_skill": 0.1, "logloss_oracle": 0.5,
                    "logloss_market": 0.6, "n": 4,
                    "claimed": bad_claimed}
                block = morning_mod.brier_block(calibration)
                self.assertIsNone(block["model"])
                self.assertIsNone(block["market"])
                self.assertIsNone(block["skill"])
                self.assertEqual(block["brier_status"], "stopped")
                self.assertNotIn("beat", block["note"])
                self.assertNotIn("log-loss 0.5", block["note"])

    def test_morning_stopped_market_never_headline(self):
        # Lane885: market_status stopped is accepted vocabulary
        # and ranks stronger than partial, yet entry and forcing
        # covered partial and not_applicable only, so the
        # strongest stated market word printed a headline alone
        # and beside claimed complete. A stated stopped market
        # forces at least partial on every path.
        base = {"brier_oracle": 0.5, "brier_market": 0.4,
                "brier_skill": 0.1, "logloss_oracle": 0.5,
                "logloss_market": 0.6, "n": 4,
                "market_status": "stopped",
                "market_denominator": 4, "market_valid": 3,
                "market_missing": 1, "market_invalid": 0}
        claimed = {"brier_status": "complete",
                   "log_loss_status": "complete",
                   "present": 4, "denominator": 4,
                   "missing": 0, "invalid": 0,
                   "excluded": 0, "conflict_count": 0,
                   "scale": "fraction_0_to_1"}
        for with_claimed in (False, True):
            with self.subTest(with_claimed=with_claimed):
                calibration = copy.deepcopy(base)
                if with_claimed:
                    calibration["claimed"] = copy.deepcopy(claimed)
                block = morning_mod.brier_block(calibration)
                self.assertIsNone(block["model"])
                self.assertIsNone(block["market"])
                self.assertIsNone(block["skill"])
                self.assertEqual(block["brier_status"], "partial")
                self.assertEqual(block["log_loss_status"], "partial")
                self.assertEqual(block["market_status"], "stopped")
                self.assertNotIn("beat", block["note"])
                self.assertNotIn("log-loss 0.5", block["note"])

    def test_morning_complete_subset_label_spellings(self):
        # Lane885: the complete-denominator subset label check
        # was exact spelling only, so a capitalised or
        # leading-space label at count 0 survived forced
        # partial beside status partial. The label compares
        # stripped and lowercased, like the status words.
        claimed = {"brier_status": "complete",
                   "log_loss_status": "complete",
                   "present": 4, "denominator": 4,
                   "missing": 0, "invalid": 0,
                   "excluded": 0, "conflict_count": 0,
                   "scale": "fraction_0_to_1"}
        for label in ("Complete denominator, no subset mean",
                      " complete denominator, no subset mean"):
            with self.subTest(label=label):
                calibration = {
                    "brier_oracle": 0.5, "brier_market": 0.4,
                    "brier_skill": 0.1, "logloss_oracle": 0.5,
                    "logloss_market": 0.6, "n": 4,
                    "market_status": "partial",
                    "market_denominator": 4, "market_valid": 3,
                    "market_missing": 1, "market_invalid": 0,
                    "present_subset_n": 0,
                    "present_subset_label": label,
                    "claimed": copy.deepcopy(claimed)}
                block = morning_mod.brier_block(calibration)
                self.assertEqual(block["brier_status"], "partial")
                self.assertIsNone(block["model"])
                self.assertEqual(block["present_subset_n"], 3)
                self.assertIn("market odds incomplete",
                              block["present_subset_label"])

    def test_morning_complete_subset_label_canonical_spellings(self):
        # Lane930: lane917 blocked on wider complete-label
        # spellings surviving forced partial verbatim beside
        # status partial and a null headline. The label
        # canonicalises format characters, whitespace runs
        # including non-breaking space, and punctuation
        # between the two words before the prefix check, so
        # every spelling that reads complete denominator
        # normalises to the diagnostic label at count 3.
        claimed = {"brier_status": "complete",
                   "log_loss_status": "complete",
                   "present": 4, "denominator": 4,
                   "missing": 0, "invalid": 0,
                   "excluded": 0, "conflict_count": 0,
                   "scale": "fraction_0_to_1"}
        for label in ("\u200bcomplete denominator, no subset mean",
                      "complete  denominator, no subset mean",
                      "complete\u00a0denominator, no subset mean",
                      "complete-denominator, no subset mean"):
            with self.subTest(label=label):
                calibration = {
                    "brier_oracle": 0.5, "brier_market": 0.4,
                    "brier_skill": 0.1, "logloss_oracle": 0.5,
                    "logloss_market": 0.6, "n": 4,
                    "market_status": "partial",
                    "market_denominator": 4, "market_valid": 3,
                    "market_missing": 1, "market_invalid": 0,
                    "present_subset_n": 0,
                    "present_subset_label": label,
                    "claimed": copy.deepcopy(claimed)}
                block = morning_mod.brier_block(calibration)
                self.assertEqual(block["brier_status"], "partial")
                self.assertIsNone(block["model"])
                self.assertIsNone(block["market"])
                self.assertIsNone(block["skill"])
                self.assertEqual(block["present_subset_n"], 3)
                self.assertEqual(
                    block["present_subset_label"],
                    "market odds incomplete, subset diagnostic "
                    "only, not headline")

        # Controls: a stated diagnostic label keeps its own
        # count, and a complete spelling outside the closed
        # diagnostic set still normalises, because a
        # non-complete status carries diagnostic labels only.
        base = {"brier_oracle": 0.5, "brier_market": 0.4,
                "brier_skill": 0.1, "logloss_oracle": 0.5,
                "logloss_market": 0.6, "n": 4,
                "market_status": "partial",
                "market_denominator": 4, "market_valid": 3,
                "market_missing": 1, "market_invalid": 0,
                "claimed": copy.deepcopy(claimed)}
        block = morning_mod.brier_block(dict(
            base, present_subset_n=2,
            present_subset_label="partial subset diagnostic "
                                 "only, not headline"))
        self.assertEqual(block["present_subset_n"], 2)
        self.assertEqual(block["present_subset_label"],
                         "partial subset diagnostic only, "
                         "not headline")
        block = morning_mod.brier_block(dict(
            base, present_subset_n=0,
            present_subset_label="complete\u0301 denominator, "
                                 "no subset mean"))
        self.assertEqual(block["present_subset_n"], 3)
        self.assertIn("market odds incomplete",
                      block["present_subset_label"])

    def test_morning_diagnostic_prefix_suffix_never_survives(self):
        # Lane1951: lane1896 blocked because a diagnostic
        # prefix carried any suffix verbatim beside partial
        # status and a null headline. A non-complete status
        # carries exact canonical diagnostic labels only, so
        # every prefix with a complete denominator or full
        # headline suffix takes the diagnostic label. Lawful
        # exact labels keep their label and stated count.
        claimed = {"brier_status": "complete",
                   "log_loss_status": "complete",
                   "present": 4, "denominator": 4,
                   "missing": 0, "invalid": 0,
                   "excluded": 0, "conflict_count": 0,
                   "scale": "fraction_0_to_1"}
        base = {"brier_oracle": 0.5, "brier_market": 0.4,
                "brier_skill": 0.1, "logloss_oracle": 0.5,
                "logloss_market": 0.6, "n": 4,
                "market_status": "partial",
                "market_denominator": 4, "market_valid": 3,
                "market_missing": 1, "market_invalid": 0,
                "claimed": claimed}
        for prefix in ("market odds incomplete",
                       "present subset diagnostic",
                       "partial subset diagnostic",
                       "stopped claimed state",
                       "stopped duplicate identity",
                       "empty denominator"):
            label = (prefix + " complete denominator "
                     "full headline")
            with self.subTest(label=label):
                block = morning_mod.brier_block(dict(
                    base, present_subset_n=0,
                    present_subset_label=label))
                self.assertEqual(block["brier_status"],
                                 "partial")
                self.assertIsNone(block["model"])
                self.assertEqual(block["present_subset_n"], 3)
                self.assertEqual(
                    block["present_subset_label"],
                    "market odds incomplete, subset diagnostic "
                    "only, not headline")
        for label in (
                "market odds incomplete, subset diagnostic "
                "only, not headline",
                "present subset diagnostic only, not headline",
                "partial subset diagnostic only, not headline",
                "stopped claimed state, subset diagnostic "
                "only, not headline",
                "stopped duplicate identity, no subset mean",
                "empty denominator, no subset mean"):
            with self.subTest(label=label):
                block = morning_mod.brier_block(dict(
                    base, present_subset_n=2,
                    present_subset_label=label))
                self.assertEqual(block["present_subset_n"], 2)
                self.assertEqual(block["present_subset_label"],
                                 label)

    def test_morning_log_loss_line_gated_on_log_status(self):
        # Lane885: the log-loss note line checked brier status
        # only, so it printed beside log stopped or partial
        # when brier was complete. The line prints only when
        # log status is complete or absent beside complete
        # brier; the brier headline itself still prints.
        claimed = {"brier_status": "complete",
                   "log_loss_status": "complete",
                   "present": 4, "denominator": 4,
                   "missing": 0, "invalid": 0,
                   "excluded": 0, "conflict_count": 0,
                   "scale": "fraction_0_to_1"}
        base = {"brier_oracle": 0.5, "brier_market": 0.4,
                "brier_skill": 0.1, "logloss_oracle": 0.5,
                "logloss_market": 0.6, "n": 4,
                "brier_status": "complete",
                "log_loss_status": "complete",
                "market_status": "complete",
                "market_denominator": 4, "market_valid": 4,
                "market_missing": 0, "market_invalid": 0}
        for nested_log, outer_log in (("stopped", "complete"),
                                      ("complete", "partial")):
            with self.subTest(nested_log=nested_log,
                              outer_log=outer_log):
                calibration = copy.deepcopy(base)
                calibration["log_loss_status"] = outer_log
                calibration["claimed"] = dict(
                    claimed, log_loss_status=nested_log)
                block = morning_mod.brier_block(calibration)
                self.assertEqual(block["brier_status"], "complete")
                self.assertEqual(block["model"], 0.5)
                self.assertIn(block["log_loss_status"],
                              ("stopped", "partial"))
                self.assertNotIn("log-loss 0.5", block["note"])
        calibration = copy.deepcopy(base)
        calibration["claimed"] = copy.deepcopy(claimed)
        block = morning_mod.brier_block(calibration)
        self.assertEqual(block["log_loss_status"], "complete")
        self.assertIn("log-loss 0.5 vs market 0.6", block["note"])

    def test_huge_claimed_fraction_invalid_never_raised(self):
        # Lane845 audit: the claimed number guard converts to
        # float, so a huge integer fraction or percent must read
        # invalid by name, never raise OverflowError. Decimal
        # and Fraction shapes stay invalid, fail closed.
        from decimal import Decimal
        from fractions import Fraction
        for field, value in (
                ("probability_fraction", 10 ** 400),
                ("probability_fraction", -(10 ** 400)),
                ("confidence_pct", 10 ** 400),
                ("probability_fraction", Decimal("0.6")),
                ("probability_fraction", Fraction(3, 5))):
            with self.subTest(field=field, kind=type(value).__name__):
                obj = claim()
                obj[field] = value
                status, reason = cp.validate_claimed_probability(
                    obj, IDENT, "goat")
                self.assertEqual(status, "invalid")
                self.assertIn(reason, (
                    "claimed_probability_fraction_invalid",
                    "claimed_probability_percent_mismatch"))
        with self.assertRaises(ValueError):
            claim(fraction=10 ** 400)

    def test_build_day_record_v2_dry_in_memory(self):
        scores = {"picks": [pick(in_slip=True)],
                  "summary": {"overall": {"hit_rate": 1.0,
                                          "profit_units": 0.8,
                                          "roi": 0.8},
                              "calibration":
                              panel_mod.calibration_block_for_picks(
                                  [pick()])},
                  "slips": {}}
        record = morning_mod.build_day_record(
            "2026-12-26", "/nonexistent-run-dir", scores, None,
            None, None, "test")
        v2 = record["claimed_probability_v2"]
        self.assertEqual(v2["tracker_version"], 2)
        self.assertEqual(v2["denominator"], 1)
        self.assertEqual(v2["present"], 1)
        self.assertEqual(v2["brier_status"], "complete")
        self.assertEqual(v2["legacy_claimed_scale"], None)
        self.assertEqual(v2["legacy_claimed_scale_reason"],
                         "legacy_tracker_no_scale_or_source_field")
        self.assertEqual(
            record["claimed_confidence_vs_hit_rate"]["present"], 1)


class TestLane719CoherenceSigningProducer(unittest.TestCase):
    def test_tampered_claim_never_signed_mirrors(self):
        obj = claim()
        obj["probability_fraction"] = 0.99
        obj["confidence_pct"] = 99.0
        v = verdict(claimed_probability=obj, confidence=99.0,
                    confidence_calibrated=99.0, c_hat=99.0,
                    p_win_pct=99.0)
        cg.normalise(v)
        self.assertEqual(v["claimed_probability_status"], "invalid")
        self.assertEqual(v["claimed_probability_reason"],
                         "claimed_probability_hash_mismatch")
        for key in ("confidence", "confidence_calibrated", "c_hat",
                    "p_win_pct"):
            self.assertIsNone(v[key], key)
        self.assertNotEqual(v.get("confidence_source"),
                            "arbiter_signed_final")
        self.assertIn("claimed_probability_invalid",
                      cg.probability_truth_violations(v))

    def test_market_and_unknown_basis_claims_null_mirrors(self):
        for source in ("bucket_fair_fallback_named", "new_source_x"):
            v = verdict(claimed_probability=claim(source=source))
            cg.normalise(v)
            self.assertEqual(v["claimed_probability_status"], "invalid",
                             source)
            self.assertIsNone(v["confidence"], source)
            self.assertIsNone(v["c_hat"], source)

    def test_coherence_missing_or_null_specifier_join_fault(self):
        obj = claim(ident=dict(IDENT, specifier=""))
        for mutate in ("missing", "null"):
            v = verdict(claimed_probability=copy.deepcopy(obj),
                        specifier="")
            if mutate == "missing":
                del v["specifier"]
            else:
                v["specifier"] = None
            cg.normalise(v)
            self.assertEqual(v["claimed_probability_status"], "invalid",
                             mutate)
            self.assertIn("specifier",
                          v["claimed_probability_reason"], mutate)
            self.assertIsNone(v["confidence"], mutate)

    def test_stale_clear_stamp_not_second_source(self):
        obj = claim()
        v = verdict(outcome="Under",
                    arbiter={"chosen_engine": "goat",
                             "claimed_probability": copy.deepcopy(obj),
                             "final_pick": {
                                 "claimed_probability":
                                     copy.deepcopy(obj)}})
        cg.normalise(v)
        self.assertNotIn("claimed_probability", v)
        self.assertNotIn("claimed_probability", v["arbiter"])
        self.assertNotIn("claimed_probability",
                         v["arbiter"]["final_pick"])
        self.assertEqual(v["claimed_probability_stale_reason"],
                         "identity_changed_after_signing")

    def _final_pick(self, leg_over=None, signing_over=None,
                    core_over=None):
        import arbiter_live as live
        leg = {"market_name": "Over/Under", "specifier": "2.5",
               "outcome": "Over"}
        leg.update(leg_over or {})
        clean = {"decision": "pick", "leg": leg, "event_id": "sr:match:1",
                 "odds": 1.8, "probability": 0.6, "engine": "goat"}
        core = {"slip_score": 1.0, "probability_source": "verdict",
                "p_push": None}
        core.update(core_over or {})
        signing = {"board_date": "2026-12-26", "generation_id": "gen-1",
                   "generation_binding_limit": None,
                   "signed_at_wat": "2026-12-26T01:00:00+01:00"}
        signing.update(signing_over or {})
        return live._final_pick(
            clean, core, {"chosen": "goat"}, {}, signing=signing)

    def test_signing_refusals_named_never_crash(self):
        cases = [
            ({"leg_over": {"specifier": None}},
             "claimed_probability_specifier_null"),
            ({"signing_over": {"generation_id": "",
                               "generation_binding_limit": "named"}},
             "claimed_probability_generation_binding_invalid"),
            ({"core_over": {"p_push": 9.0}},
             "claimed_probability_push_invalid"),
            ({"signing_over": {"board_date": "garbage"}},
             "claimed_probability_board_date_invalid"),
        ]
        for kwargs, reason in cases:
            final = self._final_pick(**kwargs)
            self.assertIsNotNone(final, reason)
            self.assertIsNone(final["claimed_probability"], reason)
            self.assertEqual(final["claimed_probability_status"],
                             "missing", reason)
            self.assertEqual(final["claimed_probability_reason"], reason)

    def test_producer_recomputed_status_and_fail_closed_reasons(self):
        import arbiter_producer as producer
        # Label says present, object is market-source invalid: stamp
        # must carry recomputed invalid, never the copied label.
        obj = claim(source="bucket_fair_fallback_named",
                    ident=dict(IDENT, event_id="sr:1",
                               specifier="total=1.5",
                               outcome="Over 1.5"))
        final = {"event_id": "sr:1", "market": "Over/Under",
                 "specifier": "total=1.5", "outcome": "Over 1.5",
                 "odds": 1.42, "probability": 0.6,
                 "chosen_engine": "goat", "agreement": True,
                 "claimed_probability": obj,
                 "claimed_probability_status": "present",
                 "claimed_probability_reason": None}
        leg = {"market_name": "Over/Under", "specifier": "total=1.5",
               "outcome": "Over 1.5"}
        result = {"fixtures": [{
            "event_id": "sr:1", "final_pick": final,
            "record": {"slip_eligible": True, "path": "deterministic"},
            "goat_card": {"leg": leg, "core": {}, "decision": "pick"},
            "oracle_card": {"leg": leg, "core": {}, "decision": "pick"},
            "presentation": None}]}
        row_in = {"eventId": "sr:1", "verdict": "SELECTION",
                  "market": "Over/Under", "specifier": "total=1.5",
                  "outcome": "Over 1.5", "odds": 1.40,
                  "confidence": 99.0}
        applied = producer.apply_to_verdicts(result, [row_in])
        stamp = applied[0]["arbiter"]
        self.assertEqual(stamp["claimed_probability_status"], "invalid")
        self.assertEqual(stamp["claimed_probability_reason"],
                         "probability_source_not_engine_claim")
        self.assertEqual(
            stamp["final_pick"]["claimed_probability_status"],
            "invalid")
        # Self-hashed garbage basis evidence fails closed, not audit.
        bad = claim(ident=dict(IDENT, event_id="sr:1",
                               specifier="total=1.5",
                               outcome="Over 1.5"))
        bad["basis_evidence"] = "anything"
        bad["claimed_probability_sha256"] = cp.claimed_hash(bad)
        final["claimed_probability"] = bad
        applied = producer.apply_to_verdicts(result, [dict(row_in)])
        self.assertFalse(applied[0]["arbiter_final"])
        self.assertIn("basis_evidence",
                      applied[0]["double_chance_cover_refused_reason"])

    def test_board_missing_specifier_null_pair(self):
        import board_presentation as bp
        obj = claim(ident=dict(IDENT, specifier=""))
        v = {"eventId": "sr:match:1", "market": "Over/Under",
             "outcome": "Over", "odds": 1.8, "verdict": "SELECTION",
             "confidence": 99.0, "chosen_engine": "goat",
             "arbiter_final": True, "claimed_probability": obj}
        data = bp.board_data([v], "2026-12-26T01:00:00+01:00")
        card = data["cards"][0]
        self.assertIsNone(card["confidence_pct"])
        self.assertEqual(card["claimed_probability_status"], "invalid")
        self.assertIn("specifier", card["claimed_probability_reason"])


class TestLane719LedgerMorningBand(unittest.TestCase):
    def _empty_spec_pick(self, **over):
        obj = claim(ident=dict(IDENT, specifier=""))
        p = pick(obj=obj, specifier="")
        p.update(over)
        return p

    def test_missing_specifier_every_seam_join_fault(self):
        p = self._empty_spec_pick()
        del p["specifier"]
        row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
        self.assertIsNone(row["p"])
        self.assertEqual(row["claimed_probability_status"], "invalid")
        self.assertIn("specifier", row["claimed_probability_reason"])
        rows = scoring_mod.to_ledger_rows(
            "2026-12-26", [copy.deepcopy(p)], {})
        self.assertIsNone(rows[0]["p_ship"])
        self.assertEqual(rows[0]["claimed_probability_status"], "invalid")
        self.assertIn("specifier", rows[0]["claimed_probability_reason"])
        block = morning_mod.claimed_block([copy.deepcopy(p)], 1.0)
        self.assertEqual(block["present"], 0)
        self.assertEqual(block["invalid"], 1)
        leg = {"eventId": "sr:match:1", "market": "Over/Under",
               "outcome": "Over", "odds": 1.9}
        v = verdict(claimed_probability=claim(
            ident=dict(IDENT, specifier="")), specifier="")
        sb._carry_claimed_probability(leg, v)
        self.assertNotIn("claimed_probability", leg)
        self.assertEqual(leg["claimed_probability_status"], "missing")
        self.assertIn("specifier", leg["claimed_probability_reason"])

    def test_duplicate_ledger_rows_and_summary_stop_truthful(self):
        with self.assertRaisesRegex(
                ValueError, "claimed_probability_duplicate_identity"):
            scoring_mod.to_ledger_rows(
                "2026-12-26", [pick(), pick(result="L")], {})
        rows = scoring_mod.to_ledger_rows("2026-12-26", [pick()], {})
        summary = scoring_mod.claimed_ledger_summary(rows + rows)
        self.assertEqual(summary["brier_status"], "stopped")
        self.assertEqual(summary["stopped_reason"],
                         "claimed_probability_duplicate_identity")
        self.assertEqual(summary["denominator"], 2)
        self.assertEqual(summary["present"], 2)
        self.assertIsNone(summary["brier"])
        self.assertIsNone(summary["mean_claimed_fraction"])
        panel_block = panel_mod.calibration_block_for_picks(
            [pick(), pick(result="L")])
        self.assertEqual(panel_block["claimed"]["present"], 2)
        self.assertEqual(panel_block["claimed"]["invalid"], 0)
        self.assertEqual(panel_block["claimed"]["brier_status"],
                         "stopped")
        self.assertIsNone(panel_block["brier_present_subset_mean"])
        self.assertEqual(panel_block["present_subset_n"], 0)
        morning = morning_mod.claimed_block(
            [pick(), pick(result="L")], 0.5)
        self.assertEqual(morning["present"], 2)
        self.assertEqual(morning["brier_status"], "stopped")
        self.assertIsNone(morning["mean_claimed_confidence_all"])
        self.assertIsNone(morning["mean_claimed_confidence_graded"])

    def test_forged_ledger_labels_recomputed(self):
        rows = scoring_mod.to_ledger_rows("2026-12-26", [pick()], {})
        forged = copy.deepcopy(rows)
        forged[0]["p_ship"] = 0.99
        forged[0]["claimed_probability_fraction"] = 0.99
        forged[0]["claimed_probability_sha256"] = "0" * 64
        summary = scoring_mod.claimed_ledger_summary(forged)
        self.assertEqual(summary["present"], 0)
        self.assertEqual(summary["invalid"], 1)
        self.assertIsNone(summary["brier"])
        self.assertNotEqual(summary["brier_status"], "complete")
        label_only = copy.deepcopy(rows)
        del label_only[0]["claimed_probability"]
        summary = scoring_mod.claimed_ledger_summary(label_only)
        self.assertEqual(summary["present"], 0)
        self.assertEqual(summary["invalid"], 1)

    def test_morning_brier_block_partial_nulls_headline(self):
        calibration = {"brier_oracle": 0.16, "brier_market": 0.20,
                       "brier_skill": 0.04, "logloss_oracle": 0.5,
                       "logloss_market": 0.6, "n": 2,
                       "brier_present_subset_mean": 0.16,
                       "claimed": {"brier_status": "partial",
                                   "log_loss_status": "partial",
                                   "present": 1, "denominator": 2,
                                   "missing": 1, "invalid": 0,
                                   "excluded": 0, "conflict_count": 0,
                                   "scale": "fraction_0_to_1"}}
        block = morning_mod.brier_block(calibration)
        self.assertIsNone(block["model"])
        self.assertIsNone(block["market"])
        self.assertIsNone(block["skill"])
        self.assertEqual(block["brier_present_subset_mean"], 0.16)
        self.assertEqual(block["present_subset_n"], 1)
        self.assertIn("diagnostic", block["present_subset_label"])

    def test_morning_subset_means_labelled_with_count(self):
        block = morning_mod.claimed_block(
            [pick(), pick(obj=None, eventId="sr:match:2",
                          result="L")], 0.5)
        self.assertAlmostEqual(
            block["mean_claimed_confidence_graded"], 60.0)
        self.assertEqual(block["mean_claimed_confidence_graded_n"], 1)
        self.assertIn("subset", block[
            "mean_claimed_confidence_graded_label"])
        self.assertEqual(block["mean_claimed_confidence_all_n"], 1)
        self.assertIn("subset", block[
            "mean_claimed_confidence_all_label"])

    def test_band_midpoint_diagnostic_never_claimed(self):
        rows = [{"confidence": 65.0,
                 "grade": {"outcome": "W", "profit_units": 0.5}},
                {"confidence": 65.0,
                 "grade": {"outcome": "L", "profit_units": -1.0}}]
        out = scoring_mod.by_confidence_band_split(rows)
        self.assertNotIn("claimed", out[0])
        self.assertEqual(out[0]["band_midpoint_fraction"], 0.65)
        self.assertIn("diagnostic", out[0]["band_midpoint_label"])
        self.assertAlmostEqual(out[0]["band_midpoint_gap"], -0.15)

    def test_card_corroboration_wired_or_named_limit(self):
        block = panel_mod.calibration_block_for_picks([pick()])
        self.assertEqual(block["card_corroboration"]["status"],
                         "absent")
        self.assertEqual(block["card_corroboration"]["limit"],
                         "card_absent")
        good = pick(confidence_pct=60.0, confidence_fraction=0.6)
        block = panel_mod.calibration_block_for_picks([good])
        self.assertEqual(block["card_corroboration"]["status"],
                         "present")
        self.assertEqual(block["brier_status"], "complete")
        bad = pick(confidence_pct=99.0, confidence_fraction=0.99)
        block = panel_mod.calibration_block_for_picks([bad])
        self.assertEqual(block["card_corroboration"]["status"],
                         "invalid")
        self.assertEqual(block["brier_status"], "stopped")
        self.assertIsNone(block["brier_oracle"])


class TestLane719StaleResidue(unittest.TestCase):
    def test_stale_reason_blocks_stamp_resurrection_every_reader(self):
        obj = claim(ident=dict(IDENT, specifier=""))
        p = pick(obj=None, specifier="",
                 claimed_probability_stale_reason=
                 "identity_changed_after_signing",
                 arbiter={"chosen_engine": "goat",
                          "claimed_probability": copy.deepcopy(obj)})
        row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
        self.assertIsNone(row["p"])
        self.assertEqual(row["claimed_probability_status"], "missing")
        self.assertEqual(row["claimed_probability_reason"],
                         "identity_changed_after_signing")
        rows = scoring_mod.to_ledger_rows(
            "2026-12-26", [copy.deepcopy(p)], {})
        self.assertIsNone(rows[0]["p_ship"])
        self.assertEqual(rows[0]["claimed_probability_reason"],
                         "identity_changed_after_signing")
        block = morning_mod.claimed_block([copy.deepcopy(p)], 1.0)
        self.assertEqual(block["present"], 0)
        self.assertEqual(block["missing"], 1)
        v = verdict(specifier="",
                    claimed_probability_stale_reason=
                    "identity_changed_after_signing",
                    arbiter={"chosen_engine": "goat",
                             "claimed_probability": copy.deepcopy(obj)})
        del v["claimed_probability"]
        cg.normalise(v)
        self.assertNotIn("claimed_probability", v)
        leg = {"eventId": "sr:match:1", "market": "Over/Under",
               "specifier": "", "outcome": "Over", "odds": 1.9}
        sb._carry_claimed_probability(leg, v)
        self.assertNotIn("claimed_probability", leg)
        self.assertEqual(leg["claimed_probability_reason"],
                         "identity_changed_after_signing")


class TestLane736MissingSpecifierKey(unittest.TestCase):
    def test_missing_specifier_key_signing_never_crash(self):
        import arbiter_live as live
        leg = {"market_name": "Over/Under", "outcome": "Over"}
        clean = {"decision": "pick", "leg": leg,
                 "event_id": "sr:match:1", "odds": 1.8,
                 "probability": 0.6, "engine": "goat"}
        core = {"slip_score": 1.0, "probability_source": "verdict",
                "p_push": None}
        signing = {"board_date": "2026-12-26",
                   "generation_id": "gen-1",
                   "generation_binding_limit": None,
                   "signed_at_wat": "2026-12-26T01:00:00+01:00"}
        final = live._final_pick(clean, core, {"chosen": "goat"}, {},
                                 signing=signing)
        self.assertIsNotNone(final)
        self.assertIsNone(final["specifier"])
        self.assertEqual(final["market"], "Over/Under")
        self.assertEqual(final["outcome"], "Over")
        self.assertIsNone(final["claimed_probability"])
        self.assertEqual(final["claimed_probability_status"], "missing")
        self.assertEqual(final["claimed_probability_reason"],
                         "claimed_probability_specifier_missing")

    def test_missing_specifier_key_core_card_never_crash(self):
        import arbiter_live as live
        clean = {"engine": "goat", "event_id": "sr:match:1",
                 "bucket_hash": "b", "decision": "pick", "odds": 1.8,
                 "probability": 0.6, "coverage": {},
                 "leg": {"market_name": "Over/Under",
                         "outcome": "Over"}}
        fixture = {"home": "A", "away": "B",
                   "kickoff": "2026-12-26T15:00:00+01:00"}
        card = live._core_card(clean, fixture,
                               {"fair_probability": 0.5})
        self.assertIsNone(card["leg"]["specifier"])
        self.assertEqual(card["leg"]["market"], "Over/Under")
        self.assertEqual(card["leg"]["outcome"], "Over")

    def test_board_stale_reason_wording_exact(self):
        import board_presentation as bp
        obj = claim(ident=dict(IDENT, specifier=""))
        v = {"eventId": "sr:match:1", "market": "Over/Under",
             "specifier": "", "outcome": "Over", "odds": 1.8,
             "verdict": "SELECTION", "confidence": 99.0,
             "chosen_engine": "goat", "arbiter_final": True,
             "claimed_probability_stale_reason":
                 "identity_changed_after_signing",
             "arbiter": {"chosen_engine": "goat",
                         "claimed_probability": copy.deepcopy(obj)}}
        data = bp.board_data([v], "2026-12-26T01:00:00+01:00")
        card = data["cards"][0]
        self.assertIsNone(card["confidence_pct"])
        self.assertEqual(card["claimed_probability_status"], "missing")
        self.assertEqual(card["claimed_probability_reason"],
                         "identity_changed_after_signing")

    def test_morning_family_mean_board_confidence_diagnostic(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            day_dir = os.path.join(root, "2026-12-26")
            os.makedirs(day_dir)
            with open(os.path.join(day_dir, "scores.json"), "w") as fh:
                json.dump({"picks": [pick()]}, fh)
            families, missing = morning_mod.aggregate_families(
                root, [{"date": "2026-12-26",
                        "board": "delivered"}])
        self.assertEqual(missing, [])
        self.assertEqual(len(families), 1)
        row = families[0]
        self.assertNotIn("claimed", row)
        self.assertAlmostEqual(
            row["mean_board_confidence_fraction"], 0.7)
        self.assertIn("diagnostic", row["mean_board_confidence_label"])
        self.assertIn("not signed claimed probability",
                      row["mean_board_confidence_label"])


class TestLane776StaleReasonClosedPair(unittest.TestCase):
    """Only the producer pair may print as a stale reason.

    clear_claimed_if_changed writes exactly two values. Any other
    truthy stale value is corrupt: every seam prints the named
    refusal, confidence stays null, the raw value echoes nowhere,
    and the stamp copy still cannot resurrect the claim.
    """

    BAD = ("forged_reason_marker_776", 776001,
           {"forged": "marker_776"}, ["marker_776"], True)
    LAWFUL = ("identity_changed_after_signing",
              "chosen_engine_changed_after_signing")
    INVALID = "claimed_probability_stale_reason_invalid"

    def _card_row(self, stale):
        return {"event_id": "sr:match:1", "market": "Over/Under",
                "specifier": "2.5", "outcome": "Over",
                "chosen_engine": "goat",
                "claimed_probability_stale_reason": stale}

    def test_card_pair_refuses_arbitrary_stale_named(self):
        for bad in self.BAD:
            pair = cp.card_pair(self._card_row(bad))
            self.assertIsNone(pair["confidence_pct"])
            self.assertIsNone(pair["confidence_fraction"])
            self.assertEqual(pair["claimed_probability_status"],
                             "missing")
            self.assertEqual(pair["claimed_probability_reason"],
                             self.INVALID)
            self.assertNotIn("marker_776", repr(pair))
            self.assertNotIn("776001", repr(pair))

    def test_panel_and_scoring_ledger_refuse_arbitrary_stale(self):
        for bad in self.BAD:
            p = pick(obj=None,
                     claimed_probability_stale_reason=bad)
            row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
            self.assertIsNone(row["p"])
            self.assertEqual(row["claimed_probability_status"],
                             "missing")
            self.assertEqual(row["claimed_probability_reason"],
                             self.INVALID)
            self.assertNotIn("marker_776", repr(row))
            rows = scoring_mod.to_ledger_rows(
                "2026-12-26", [copy.deepcopy(p)], {})
            self.assertIsNone(rows[0]["p_ship"])
            self.assertEqual(rows[0]["claimed_probability_reason"],
                             self.INVALID)
            self.assertNotIn("marker_776", repr(rows[0]))

    def test_coherence_and_slip_refuse_arbitrary_stale(self):
        for bad in self.BAD:
            v = verdict(claimed_probability_stale_reason=bad)
            del v["claimed_probability"]
            cg.normalise(v)
            self.assertNotIn("claimed_probability", v)
            _obj, _id, _eng, status, reason = cg._claimed_state(v)
            self.assertIsNone(_obj)
            self.assertEqual(status, "missing")
            self.assertEqual(reason, self.INVALID)
            leg = {"eventId": "sr:match:1", "market": "Over/Under",
                   "specifier": "2.5", "outcome": "Over",
                   "odds": 1.9}
            sb._carry_claimed_probability(
                leg, {"claimed_probability_stale_reason": bad})
            self.assertNotIn("claimed_probability", leg)
            self.assertEqual(leg["claimed_probability_status"],
                             "missing")
            self.assertEqual(leg["claimed_probability_reason"],
                             self.INVALID)
            self.assertNotIn("marker_776", repr(leg))

    def test_corrupt_stale_still_blocks_stamp_resurrection(self):
        obj = claim()
        p = pick(obj=None,
                 claimed_probability_stale_reason=
                 "forged_reason_marker_776",
                 arbiter={"chosen_engine": "goat",
                          "claimed_probability":
                          copy.deepcopy(obj)})
        row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
        self.assertIsNone(row["p"])
        self.assertEqual(row["claimed_probability_reason"],
                         self.INVALID)
        block = morning_mod.claimed_block([copy.deepcopy(p)], 1.0)
        self.assertEqual(block["present"], 0)
        self.assertEqual(block["missing"], 1)
        self.assertNotIn("marker_776", repr(block))

    def test_board_card_echoes_no_raw_stale(self):
        import board_presentation as bp
        obj = claim(ident=dict(IDENT, specifier=""))
        v = {"eventId": "sr:match:1", "market": "Over/Under",
             "specifier": "", "outcome": "Over", "odds": 1.8,
             "verdict": "SELECTION", "confidence": 99.0,
             "chosen_engine": "goat", "arbiter_final": True,
             "claimed_probability_stale_reason":
                 "forged_reason_marker_776",
             "arbiter": {"chosen_engine": "goat",
                         "claimed_probability":
                         copy.deepcopy(obj)}}
        data = bp.board_data([v], "2026-12-26T01:00:00+01:00")
        card = data["cards"][0]
        self.assertIsNone(card["confidence_pct"])
        self.assertEqual(card["claimed_probability_status"],
                         "missing")
        self.assertEqual(card["claimed_probability_reason"],
                         self.INVALID)
        self.assertNotIn("marker_776", repr(card))

    def test_lawful_pair_passes_exact_every_seam(self):
        for lawful in self.LAWFUL:
            pair = cp.card_pair(self._card_row(lawful))
            self.assertEqual(pair["claimed_probability_reason"],
                             lawful)
            self.assertIsNone(pair["confidence_pct"])
            p = pick(obj=None,
                     claimed_probability_stale_reason=lawful)
            row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
            self.assertEqual(row["claimed_probability_reason"],
                             lawful)
            rows = scoring_mod.to_ledger_rows(
                "2026-12-26", [copy.deepcopy(p)], {})
            self.assertEqual(rows[0]["claimed_probability_reason"],
                             lawful)
            v = verdict(claimed_probability_stale_reason=lawful)
            del v["claimed_probability"]
            cg.normalise(v)
            _obj, _id, _eng, status, reason = cg._claimed_state(v)
            self.assertEqual(status, "missing")
            self.assertEqual(reason, lawful)
            leg = {"eventId": "sr:match:1", "market": "Over/Under",
                   "specifier": "2.5", "outcome": "Over",
                   "odds": 1.9}
            sb._carry_claimed_probability(
                leg, {"claimed_probability_stale_reason": lawful})
            self.assertEqual(leg["claimed_probability_reason"],
                             lawful)

    def test_null_and_absent_stale_keep_absent_reason(self):
        for stale in (None, ""):
            pair = cp.card_pair(self._card_row(stale))
            self.assertEqual(pair["claimed_probability_reason"],
                             "claimed_probability_absent")
            p = pick(obj=None,
                     claimed_probability_stale_reason=stale)
            row = panel_mod.ledger_row_for_pick(p)
            self.assertEqual(row["claimed_probability_reason"],
                             "claimed_probability_absent")
        row = self._card_row(None)
        del row["claimed_probability_stale_reason"]
        pair = cp.card_pair(row)
        self.assertEqual(pair["claimed_probability_reason"],
                         "claimed_probability_absent")


class TestLane790FalsyStaleContradictory(unittest.TestCase):
    """Falsy corrupt stale refuses; stale wins over a present claim.

    Lane786 named both limits. False, zero, empty list, and empty
    record are corrupt stale shapes, not no stale claim: every seam
    prints the named refusal and the stamp copy cannot resurrect.
    A present valid top claim, or a precarried exact leg claim,
    beside a lawful or corrupt stale value is contradictory, since
    the producer clears top, stamp, and final together; stale wins
    and the claim prints missing, never present. Absent, null, and
    empty string still mean no stale claim was made.
    """

    FALSY = (False, 0, [], {})
    LAWFUL = "identity_changed_after_signing"
    INVALID = "claimed_probability_stale_reason_invalid"

    def _card_row(self, stale, obj=None):
        row = {"event_id": "sr:match:1", "market": "Over/Under",
               "specifier": "2.5", "outcome": "Over",
               "chosen_engine": "goat",
               "claimed_probability_stale_reason": stale}
        if obj is not None:
            row["claimed_probability"] = obj
        return row

    def _leg(self, obj=None):
        leg = {"eventId": "sr:match:1", "market": "Over/Under",
               "specifier": "2.5", "outcome": "Over", "odds": 1.9}
        if obj is not None:
            leg["claimed_probability"] = obj
        return leg

    def test_falsy_stale_refuses_named_every_seam(self):
        for bad in self.FALSY:
            pair = cp.card_pair(self._card_row(bad))
            self.assertIsNone(pair["confidence_pct"])
            self.assertIsNone(pair["confidence_fraction"])
            self.assertEqual(pair["claimed_probability_status"],
                             "missing")
            self.assertEqual(pair["claimed_probability_reason"],
                             self.INVALID)
            p = pick(obj=None,
                     claimed_probability_stale_reason=bad)
            row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
            self.assertIsNone(row["p"])
            self.assertEqual(row["claimed_probability_status"],
                             "missing")
            self.assertEqual(row["claimed_probability_reason"],
                             self.INVALID)
            rows = scoring_mod.to_ledger_rows(
                "2026-12-26", [copy.deepcopy(p)], {})
            self.assertIsNone(rows[0]["p_ship"])
            self.assertEqual(rows[0]["claimed_probability_status"],
                             "missing")
            self.assertEqual(rows[0]["claimed_probability_reason"],
                             self.INVALID)
            v = verdict(claimed_probability_stale_reason=bad)
            del v["claimed_probability"]
            _obj, _id, _eng, status, reason = cg._claimed_state(v)
            self.assertIsNone(_obj)
            self.assertEqual(status, "missing")
            self.assertEqual(reason, self.INVALID)
            leg = self._leg()
            sb._carry_claimed_probability(
                leg, {"claimed_probability_stale_reason": bad})
            self.assertNotIn("claimed_probability", leg)
            self.assertEqual(leg["claimed_probability_status"],
                             "missing")
            self.assertEqual(leg["claimed_probability_reason"],
                             self.INVALID)

    def test_falsy_stale_blocks_stamp_resurrection(self):
        for bad in self.FALSY:
            p = pick(obj=None,
                     claimed_probability_stale_reason=bad,
                     arbiter={"chosen_engine": "goat",
                              "claimed_probability": claim()})
            row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
            self.assertIsNone(row["p"])
            self.assertEqual(row["claimed_probability_reason"],
                             self.INVALID)
            rows = scoring_mod.to_ledger_rows(
                "2026-12-26", [copy.deepcopy(p)], {})
            self.assertIsNone(rows[0]["p_ship"])
            self.assertEqual(rows[0]["claimed_probability_reason"],
                             self.INVALID)
            block = morning_mod.claimed_block(
                [copy.deepcopy(p)], 1.0)
            self.assertEqual(block["present"], 0)
            self.assertEqual(block["missing"], 1)
            self.assertEqual(
                block["mean_claimed_confidence_all_n"], 0)
            v = verdict(claimed_probability_stale_reason=bad,
                        arbiter={"chosen_engine": "goat",
                                 "claimed_probability": claim()})
            del v["claimed_probability"]
            _obj, _id, _eng, status, reason = cg._claimed_state(v)
            self.assertIsNone(_obj)
            self.assertEqual(status, "missing")
            self.assertEqual(reason, self.INVALID)
            leg = self._leg()
            sb._carry_claimed_probability(leg, {
                "claimed_probability_stale_reason": bad,
                "arbiter": {"chosen_engine": "goat",
                            "claimed_probability": claim()}})
            self.assertNotIn("claimed_probability", leg)
            self.assertEqual(leg["claimed_probability_reason"],
                             self.INVALID)

    def test_board_falsy_stale_blocks_stamp_and_names_refusal(self):
        import board_presentation as bp
        obj = claim(ident=dict(IDENT, specifier=""))
        for bad in self.FALSY:
            v = {"eventId": "sr:match:1", "market": "Over/Under",
                 "specifier": "", "outcome": "Over", "odds": 1.8,
                 "verdict": "SELECTION", "confidence": 99.0,
                 "chosen_engine": "goat", "arbiter_final": True,
                 "claimed_probability_stale_reason": bad,
                 "arbiter": {"chosen_engine": "goat",
                             "claimed_probability":
                             copy.deepcopy(obj)}}
            data = bp.board_data([v], "2026-12-26T01:00:00+01:00")
            card = data["cards"][0]
            self.assertIsNone(card["confidence_pct"])
            self.assertEqual(card["claimed_probability_status"],
                             "missing")
            self.assertEqual(card["claimed_probability_reason"],
                             self.INVALID)

    def test_present_top_claim_beside_stale_never_present(self):
        for stale, reason in ((self.LAWFUL, self.LAWFUL),
                              (False, self.INVALID),
                              ("forged_reason_marker_790",
                               self.INVALID)):
            pair = cp.card_pair(self._card_row(stale, claim()))
            self.assertIsNone(pair["confidence_pct"])
            self.assertIsNone(pair["confidence_fraction"])
            self.assertEqual(pair["claimed_probability_status"],
                             "missing")
            self.assertEqual(pair["claimed_probability_reason"],
                             reason)
            self.assertIsNone(pair["claimed_probability_scale"])
            self.assertIsNone(pair["claimed_probability_sha256"])
            self.assertNotIn("marker_790", repr(pair))
            p = pick(claimed_probability_stale_reason=stale)
            row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
            self.assertIsNone(row["p"])
            self.assertEqual(row["claimed_probability_status"],
                             "missing")
            self.assertEqual(row["claimed_probability_reason"],
                             reason)
            self.assertIsNone(row["claimed_probability_scale"])
            rows = scoring_mod.to_ledger_rows(
                "2026-12-26", [copy.deepcopy(p)], {})
            self.assertIsNone(rows[0]["p_ship"])
            self.assertEqual(rows[0]["claimed_probability_status"],
                             "missing")
            self.assertEqual(rows[0]["claimed_probability_reason"],
                             reason)
            self.assertIsNone(rows[0]["claimed_probability"])
            block = morning_mod.claimed_block(
                [copy.deepcopy(p)], 1.0)
            self.assertEqual(block["present"], 0)
            self.assertEqual(block["missing"], 1)
            self.assertEqual(
                block["mean_claimed_confidence_all_n"], 0)
            v = verdict(claimed_probability_stale_reason=stale)
            _obj, _id, _eng, status, got = cg._claimed_state(v)
            self.assertIsNone(_obj)
            self.assertEqual(status, "missing")
            self.assertEqual(got, reason)

    def test_precarried_exact_leg_beside_stale_pops_missing(self):
        for stale, reason in ((self.LAWFUL, self.LAWFUL),
                              (0, self.INVALID),
                              ("forged_reason_marker_790",
                               self.INVALID)):
            leg = self._leg(claim())
            sb._carry_claimed_probability(leg, {
                "claimed_probability_stale_reason": stale,
                "chosen_engine": "goat"})
            self.assertNotIn("claimed_probability", leg)
            self.assertEqual(leg["claimed_probability_status"],
                             "missing")
            self.assertEqual(leg["claimed_probability_reason"],
                             reason)
            self.assertNotIn("marker_790", repr(leg))
            # A verdict claim beside the stale value loses too.
            leg2 = self._leg()
            sb._carry_claimed_probability(leg2, {
                "claimed_probability": claim(),
                "claimed_probability_stale_reason": stale,
                "chosen_engine": "goat"})
            self.assertNotIn("claimed_probability", leg2)
            self.assertEqual(leg2["claimed_probability_status"],
                             "missing")
            self.assertEqual(leg2["claimed_probability_reason"],
                             reason)
            # A stale value carried on the leg itself wins too.
            leg3 = self._leg(claim())
            leg3["claimed_probability_stale_reason"] = stale
            sb._carry_claimed_probability(leg3, {
                "claimed_probability": claim(),
                "chosen_engine": "goat"})
            self.assertNotIn("claimed_probability", leg3)
            self.assertEqual(leg3["claimed_probability_status"],
                             "missing")
            self.assertEqual(leg3["claimed_probability_reason"],
                             reason)

    def test_coherence_normalise_clears_contradictory_claim(self):
        for stale, reason in ((self.LAWFUL, self.LAWFUL),
                              (False, self.INVALID),
                              ([], self.INVALID)):
            v = verdict(
                claimed_probability_stale_reason=stale,
                arbiter={"chosen_engine": "goat",
                         "claimed_probability": claim(),
                         "final_pick":
                         {"claimed_probability": claim()}})
            cg.normalise(v)
            self.assertNotIn("claimed_probability", v)
            self.assertNotIn("claimed_probability",
                             v["arbiter"])
            self.assertNotIn("claimed_probability",
                             v["arbiter"]["final_pick"])
            self.assertEqual(v["claimed_probability_status"],
                             "missing")
            self.assertEqual(v["claimed_probability_reason"],
                             reason)
            self.assertEqual(
                v["arbiter"]["claimed_probability_reason"], reason)
            self.assertNotEqual(v.get("confidence_source"),
                                "arbiter_signed_final")
            self.assertNotIn("claimed_probability_conflict", v)
            _obj, _id, _eng, status, got = cg._claimed_state(v)
            self.assertIsNone(_obj)
            self.assertEqual(status, "missing")
            self.assertEqual(got, reason)

    def test_no_stale_claim_shapes_keep_present_and_absent(self):
        for stale in (None, ""):
            pair = cp.card_pair(self._card_row(stale, claim()))
            self.assertEqual(pair["claimed_probability_status"],
                             "present")
            self.assertEqual(pair["confidence_pct"], 60.0)
            p = pick(obj=None,
                     claimed_probability_stale_reason=stale,
                     arbiter={"chosen_engine": "goat",
                              "claimed_probability": claim()})
            row = panel_mod.ledger_row_for_pick(copy.deepcopy(p))
            self.assertEqual(row["p"], 0.6)
            self.assertEqual(row["claimed_probability_status"],
                             "present")
            block = morning_mod.claimed_block(
                [copy.deepcopy(p)], 1.0)
            self.assertEqual(block["present"], 1)
            leg = self._leg(claim())
            sb._carry_claimed_probability(leg, {
                "claimed_probability_stale_reason": stale,
                "chosen_engine": "goat"})
            self.assertEqual(leg["claimed_probability_status"],
                             "present")
        row = self._card_row(None, claim())
        del row["claimed_probability_stale_reason"]
        pair = cp.card_pair(row)
        self.assertEqual(pair["claimed_probability_status"],
                         "present")
        self.assertEqual(pair["confidence_pct"], 60.0)
