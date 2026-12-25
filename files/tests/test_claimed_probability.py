#!/usr/bin/env python3
"""Claimed probability v1: immutable signed claim, no substitutes."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import claimed_probability as cp

IDENT = {"event_id": "sr:match:1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over"}


def build(**over):
    kw = dict(probability_fraction=0.6, chosen_engine="goat",
              identity=dict(IDENT), board_date="2026-12-26",
              generation_id="gen-1", generation_binding_limit=None,
              signed_at_wat="2026-12-26T01:00:00+01:00",
              source_card_field="clean.probability",
              probability_source="verdict")
    kw.update(over)
    return cp.build_claimed_probability(**kw)


def row(obj=None, result="won", **over):
    r = dict(IDENT, chosen_engine="goat", result=result)
    if obj is not None:
        r["claimed_probability"] = obj
    r.update(over)
    return r


class TestBuildValidate(unittest.TestCase):
    def test_round_trip_present_and_hash(self):
        obj = build()
        self.assertEqual(obj["scale"], "fraction_0_to_1")
        self.assertEqual(obj["basis"], "unconditional_win_probability")
        self.assertAlmostEqual(obj["confidence_pct"], 60.0)
        status, reason = cp.validate_claimed_probability(
            obj, dict(IDENT), "goat")
        self.assertEqual((status, reason), ("present", None))
        self.assertEqual(obj["claimed_probability_sha256"],
                         cp.claimed_hash(obj))

    def test_tamper_breaks_hash(self):
        obj = build()
        obj["probability_fraction"] = 0.7
        obj["confidence_pct"] = 70.0
        status, reason = cp.validate_claimed_probability(
            obj, dict(IDENT), "goat")
        self.assertEqual(status, "invalid")
        self.assertEqual(reason, "claimed_probability_hash_mismatch")

    def test_percent_boolean_and_unknown_field_refuse(self):
        with self.assertRaises(ValueError):
            build(probability_fraction=60.0)
        with self.assertRaises(ValueError):
            build(probability_fraction=True)
        obj = build()
        obj["surprise"] = 1
        status, reason = cp.validate_claimed_probability(
            obj, dict(IDENT), "goat")
        self.assertEqual((status, reason),
                         ("invalid", "claimed_probability_unknown_field"))

    def test_market_source_invalid_not_engine_claim(self):
        obj = build(probability_source="bucket_fair_fallback_named")
        status, reason = cp.validate_claimed_probability(
            obj, dict(IDENT), "goat")
        self.assertEqual((status, reason),
                         ("invalid", "probability_source_not_engine_claim"))

    def test_unknown_source_basis_unknown_excluded(self):
        obj = build(probability_source="new_source_x")
        self.assertEqual(obj["basis"], "unknown")
        status, reason = cp.validate_claimed_probability(
            obj, dict(IDENT), "goat")
        self.assertEqual(status, "invalid")
        self.assertEqual(reason, "claimed_probability_basis_unknown")

    def test_generation_exactly_one(self):
        with self.assertRaises(ValueError):
            build(generation_id=None, generation_binding_limit=None)
        with self.assertRaises(ValueError):
            build(generation_binding_limit="named_limit")
        obj = build(generation_id=None,
                    generation_binding_limit="generation_not_minted_at_signing")
        self.assertIsNone(obj["generation_id"])

    def test_identity_and_engine_mismatch_and_copy(self):
        obj = build()
        other = dict(IDENT, outcome="Under")
        copied, reason = cp.copy_claimed_for_identity(obj, other, "goat")
        self.assertIsNone(copied)
        self.assertEqual(reason, "claimed_probability_identity_mismatch")
        copied, reason = cp.copy_claimed_for_identity(obj, dict(IDENT),
                                                      "oracle")
        self.assertIsNone(copied)
        self.assertEqual(reason, "claimed_probability_engine_mismatch")
        copied, reason = cp.copy_claimed_for_identity(obj, dict(IDENT),
                                                      "goat")
        self.assertEqual(copied["claimed_probability_sha256"],
                         obj["claimed_probability_sha256"])
        copied["probability_fraction"] = 0.1
        self.assertEqual(obj["probability_fraction"], 0.6)

    def test_clear_if_changed(self):
        r = row(build(), confidence=60.0, confidence_source="arbiter_signed_final")
        same = cp.clear_claimed_if_changed(copy.deepcopy(r), dict(IDENT),
                                           "goat")
        self.assertIn("claimed_probability", same)
        changed = cp.clear_claimed_if_changed(
            copy.deepcopy(r), dict(IDENT, market="BTTS"), "goat")
        self.assertNotIn("claimed_probability", changed)
        self.assertEqual(changed["claimed_probability_stale_reason"],
                         "identity_changed_after_signing")
        self.assertNotIn("confidence", changed)


class TestCardAndConflict(unittest.TestCase):
    def test_card_pair_from_claim_only(self):
        pair = cp.card_pair(row(build(), confidence=99.0))
        self.assertAlmostEqual(pair["confidence_pct"], 60.0)
        self.assertAlmostEqual(pair["confidence_fraction"], 0.6)
        self.assertEqual(pair["claimed_probability_status"], "present")

    def test_card_pair_missing_is_null_never_verdict(self):
        pair = cp.card_pair(row(None, confidence=99.0))
        self.assertIsNone(pair["confidence_pct"])
        self.assertIsNone(pair["confidence_fraction"])
        self.assertEqual(pair["claimed_probability_status"], "missing")

    def test_conflict_threshold_and_sign(self):
        exact = cp.conflict_disclosure(60.0, 60.05)
        self.assertFalse(exact["conflict"])
        over = cp.conflict_disclosure(23.3853, 56.9)
        self.assertTrue(over["conflict"])
        self.assertAlmostEqual(over["difference_percentage_points"],
                               33.5147, places=4)
        self.assertEqual(over["cause"], "unknown_provenance_difference")


class TestSummary(unittest.TestCase):
    def test_complete_brier_and_log(self):
        rows = [row(build(probability_fraction=0.6), "won"),
                row(build(probability_fraction=0.4,
                          identity=dict(IDENT, event_id="sr:match:2")),
                    "lost", event_id="sr:match:2")]
        s = cp.summarise_claimed(rows)
        self.assertEqual(s["denominator"], 2)
        self.assertEqual(s["present"], 2)
        self.assertEqual(s["brier_status"], "complete")
        self.assertAlmostEqual(s["brier"], (0.16 + 0.16) / 2)
        self.assertIsNotNone(s["log_loss"])

    def test_partial_missing_brier_log_null(self):
        rows = [row(build(), "won"), row(None, "lost",
                                         event_id="sr:match:9")]
        s = cp.summarise_claimed(rows)
        self.assertEqual(s["missing"], 1)
        self.assertEqual(s["brier_status"], "partial")
        self.assertIsNone(s["brier"])
        self.assertIsNone(s["log_loss"])

    def test_stopped_unknown_basis_and_empty(self):
        obj = build(probability_source="new_source_x")
        s = cp.summarise_claimed([row(obj, "won")])
        self.assertEqual(s["brier_status"], "stopped")
        self.assertIsNone(s["brier"])
        self.assertIsNone(s["log_loss"])
        empty = cp.summarise_claimed([])
        self.assertEqual(empty["brier_status"], "not_applicable")
        self.assertIsNone(empty["brier"])

    def test_substitutes_refused_by_name(self):
        for field in ("c_hat", "confidence", "p_ship", "fair_probability",
                      "band_midpoint", "raw_prob"):
            r = row(None, "won", **{field: 0.6})
            s = cp.summarise_claimed([r])
            self.assertEqual(s["present"], 0, field)
            self.assertEqual(s["missing"], 1, field)
            self.assertIn(field, s["substitutes_refused"])

    def test_duplicate_identity_refused(self):
        with self.assertRaises(ValueError):
            cp.summarise_claimed([row(build(), "won"),
                                  row(build(), "lost")])

    def test_excluded_rows_outside_denominator(self):
        rows = [row(build(), "won"),
                row(build(), "void", event_id="sr:match:3",
                    identity=None)]
        rows[1]["claimed_probability"] = build(
            identity=dict(IDENT, event_id="sr:match:3"))
        s = cp.summarise_claimed(rows)
        self.assertEqual(s["denominator"], 1)
        self.assertEqual(s["excluded"], 1)

    def test_legacy_row_scale_null(self):
        legacy = cp.legacy_tracker_row({"confidence": 61.0}, 21)
        self.assertIsNone(legacy["claimed_scale"])
        self.assertEqual(
            legacy["claimed_scale_reason"],
            "legacy_tracker_no_scale_or_source_field")
        self.assertEqual(legacy["legacy_rows"], 21)
        self.assertIsNone(legacy["brier"])


if __name__ == "__main__":
    unittest.main()


class TestWiring(unittest.TestCase):
    def test_producer_nested_stamp_deep_copy_equal_hash(self):
        import arbiter_producer as producer
        obj = build(identity=dict(IDENT, event_id="sr:1",
                                  specifier="total=1.5",
                                  outcome="Over 1.5"))
        final = {"event_id": "sr:1", "market": "Over/Under",
                 "specifier": "total=1.5", "outcome": "Over 1.5",
                 "odds": 1.42, "probability": 0.6,
                 "chosen_engine": "goat", "agreement": True,
                 "thin_data": False, "data_tier": "full",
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
        row_in = {"eventId": "sr:1", "home": "Home", "away": "Away",
                  "verdict": "SELECTION", "market": "Over/Under",
                  "specifier": "total=1.5", "outcome": "Over 1.5",
                  "odds": 1.40, "confidence": 99.0,
                  "slip_eligible": True, "gate_labels": ["clean"],
                  "thin_data": False}
        applied = producer.apply_to_verdicts(result, [row_in])
        nested = applied[0]["arbiter"]["claimed_probability"]
        self.assertEqual(nested["claimed_probability_sha256"],
                         obj["claimed_probability_sha256"])
        nested["probability_fraction"] = 0.1
        self.assertEqual(obj["probability_fraction"], 0.6)

    def test_producer_tampered_claim_fails_closed(self):
        import arbiter_producer as producer
        obj = build(identity=dict(IDENT, event_id="sr:1",
                                  specifier="total=1.5",
                                  outcome="Over 1.5"))
        obj["probability_fraction"] = 0.9
        obj["confidence_pct"] = 90.0
        final = {"event_id": "sr:1", "market": "Over/Under",
                 "specifier": "total=1.5", "outcome": "Over 1.5",
                 "odds": 1.42, "probability": 0.6,
                 "chosen_engine": "goat",
                 "claimed_probability": obj}
        leg = {"market_name": "Over/Under", "specifier": "total=1.5",
               "outcome": "Over 1.5"}
        result = {"fixtures": [{
            "event_id": "sr:1", "final_pick": final,
            "record": {"slip_eligible": True},
            "goat_card": {"leg": leg, "core": {}, "decision": "pick"},
            "oracle_card": {"leg": leg, "core": {}, "decision": "pick"},
            "presentation": None}]}
        row_in = {"eventId": "sr:1", "verdict": "SELECTION",
                  "market": "Over/Under", "specifier": "total=1.5",
                  "outcome": "Over 1.5", "odds": 1.40,
                  "confidence": 99.0}
        applied = producer.apply_to_verdicts(result, [row_in])
        self.assertFalse(applied[0]["arbiter_final"])
        self.assertIn("claimed probability",
                      applied[0]["double_chance_cover_refused_reason"])


class TestLane719HelperHardening(unittest.TestCase):
    def _self_hashed(self, **changes):
        obj = build()
        obj.update(changes)
        obj["claimed_probability_sha256"] = cp.claimed_hash(obj)
        return obj

    def test_self_hashed_garbage_invalid(self):
        cases = [
            {"board_date": "garbage"},
            {"board_date": "2026-02-30"},
            {"basis_evidence": "anything"},
            {"basis": "value_probability_including_half_push"},
            {"push_probability_fraction": "0.1"},
            {"push_probability_fraction": 9.0},
            {"source_card_field": 7},
            {"source_card_field": ""},
            {"probability_source": 7},
            {"generation_id": 7},
            {"generation_id": ""},
            {"odds_snapshot_id": 7},
            {"source_artefact_sha256": "not-a-hash"},
            {"signed_at_wat": "2026-99-99T99:99:99+01:00"},
        ]
        for changes in cases:
            obj = self._self_hashed(**changes)
            status, reason = cp.validate_claimed_probability(
                obj, dict(IDENT), "goat")
            self.assertEqual(status, "invalid", (changes, reason))
            self.assertTrue(reason.startswith("claimed_probability_")
                            or reason.startswith("probability_source_"),
                            (changes, reason))

    def test_zero_hash_invalid(self):
        obj = build()
        obj["claimed_probability_sha256"] = "0" * 64
        status, reason = cp.validate_claimed_probability(
            obj, dict(IDENT), "goat")
        self.assertEqual(status, "invalid")
        self.assertIn("hash", reason)

    def test_engine_membership_not_self_asserted(self):
        obj = self._self_hashed(chosen_engine="bogus")
        status, reason = cp.validate_claimed_probability(
            obj, dict(IDENT), "bogus")
        self.assertEqual((status, reason),
                         ("invalid", "claimed_probability_engine_invalid"))
        pair = cp.card_pair(row(build()))
        self.assertEqual(pair["claimed_probability_status"], "present")
        no_engine = row(build())
        del no_engine["chosen_engine"]
        pair = cp.card_pair(no_engine)
        self.assertEqual(pair["claimed_probability_status"], "invalid")
        self.assertIsNone(pair["confidence_pct"])

    def test_card_pair_missing_specifier_join_fault(self):
        obj = build(identity=dict(IDENT, specifier=""))
        r = row(obj)
        del r["specifier"]
        pair = cp.card_pair(r)
        self.assertEqual(pair["claimed_probability_status"], "invalid")
        self.assertEqual(pair["claimed_probability_reason"],
                         "claimed_probability_specifier_missing")
        self.assertIsNone(pair["confidence_pct"])
        r["specifier"] = None
        pair = cp.card_pair(r)
        self.assertEqual(pair["claimed_probability_reason"],
                         "claimed_probability_specifier_null")

    def test_conflict_exact_decimal_boundary_silent(self):
        exact = cp.conflict_disclosure(23.3853, 23.4353)
        self.assertFalse(exact["conflict"])
        self.assertAlmostEqual(
            exact["difference_percentage_points"], 0.05, places=9)
        over = cp.conflict_disclosure(23.3853, 23.4354)
        self.assertTrue(over["conflict"])

    def test_clear_removes_stamp_and_final_pick_copies(self):
        obj = build()
        r = row(obj, confidence=60.0,
                confidence_source="arbiter_signed_final",
                arbiter={"chosen_engine": "goat",
                         "claimed_probability": copy.deepcopy(obj),
                         "claimed_probability_status": "present",
                         "final_pick": {
                             "claimed_probability": copy.deepcopy(obj),
                             "claimed_probability_status": "present"}})
        changed = cp.clear_claimed_if_changed(
            r, dict(IDENT, market="BTTS"), "goat")
        self.assertNotIn("claimed_probability", changed)
        self.assertNotIn("claimed_probability", changed["arbiter"])
        self.assertNotIn("claimed_probability",
                         changed["arbiter"]["final_pick"])
        self.assertEqual(changed["arbiter"]["claimed_probability_status"],
                         "missing")
        self.assertEqual(
            changed["arbiter"]["claimed_probability_reason"],
            "identity_changed_after_signing")

    def test_card_corroboration_absent_and_invalid(self):
        self.assertEqual(cp.card_corroboration(build(), None),
                         ("absent", "card_absent"))
        self.assertEqual(
            cp.card_corroboration(None, {"confidence_pct": 60.0,
                                         "confidence_fraction": 0.6})[0],
            "invalid")
        self.assertEqual(
            cp.card_corroboration(build(), {"confidence_pct": 99.0,
                                            "confidence_fraction": 0.99})[0],
            "invalid")
