"""F-340 gate-audit follow-up: root causes, data35 shadow tier,
per-candidate rejection recording, calibration basis, smooth story
data score. No live threshold relaxed anywhere."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_gate
import coherence_gate
import gate_shadow
import story_selector as ss


def no_bet(code, data=25, thin=True, family="halves", ev=5.0, conf=70.0):
    return {"eventId": "sr:match:1", "home": "A", "away": "B",
            "verdict": "NO_BET", "level": "Senior", "thin_data": thin,
            "score_breakdown": {"data": data},
            "data_score_published": data,
            "no_bet_reason_code": code, "ev_value": ev,
            "gated_original_pick": {"market": "M", "outcome": "O",
                                    "market_family": family,
                                    "confidence": conf, "ev_value": ev}}


class TestRootCause(unittest.TestCase):
    def test_thin_coherence_is_data_primary(self):
        v = no_bet("coherence_gate", data=25, thin=True)
        primary, secondary = gate_shadow.root_cause(
            v, ["negative_ev"])
        self.assertEqual(primary, "no_data")
        self.assertIn("coherence_gate", secondary)

    def test_non_thin_coherence_stays_coherence(self):
        v = no_bet("coherence_gate", data=60, thin=False)
        primary, _ = gate_shadow.root_cause(v, ["negative_ev"])
        self.assertEqual(primary, "coherence_gate")

    def test_kicked_off_beats_thin(self):
        v = no_bet("kicked_off", data=0, thin=True)
        self.assertEqual(gate_shadow.root_cause(v)[0], "kicked_off")

    def test_nonsenior_thin_label_kept(self):
        v = no_bet("story_value_conflict", data=10, thin=True)
        v["level"] = "Women"
        self.assertEqual(gate_shadow.root_cause(v)[0], "nonsenior_thin")

    def test_annotate_counts_sum_to_no_bets(self):
        vs = [no_bet("coherence_gate"), no_bet("data_honesty_gate"),
              {"verdict": "SELECTION"}]
        counts = gate_shadow.annotate_root_causes(vs)
        self.assertEqual(sum(counts.values()), 2)
        self.assertTrue(all(v.get("no_bet_root_cause")
                            for v in vs[:2]))


class TestShadowTier(unittest.TestCase):
    def test_data35_admitted_record_only_still_no_bet(self):
        vs = [no_bet("data_honesty_gate", data=35, family="1x2"),
              no_bet("data_honesty_gate", data=35, family="corners"),
              no_bet("data_honesty_gate", data=35, family="halves")]
        rep = gate_shadow.annotate_shadow_tier(vs)
        self.assertEqual(rep["eligible"], 3)
        self.assertTrue(rep["record_only"])
        for v in vs:
            self.assertEqual(v["verdict"], "NO_BET")
            self.assertTrue(v["shadow_tier"]["record_only"])

    def test_halves_family_capped(self):
        vs = [no_bet("data_honesty_gate", data=35, family="halves",
                     ev=float(i)) for i in range(10)]
        vs += [no_bet("data_honesty_gate", data=35, family="1x2")
               for _ in range(10)]
        rep = gate_shadow.annotate_shadow_tier(vs)
        self.assertEqual(rep["admitted"], 20)  # full cohort banked
        self.assertLessEqual(rep["halves_proof_counted"] /
                             rep["proof_counted"], 0.35 + 1e-9)
        self.assertGreater(rep["proof_capped_out"], 0)
        capped = [v for v in vs
                  if v["shadow_tier"].get("proof_capped_out")]
        self.assertTrue(all("cap_reason" in v["shadow_tier"]
                            for v in capped))

    def test_negative_ev_or_low_conf_not_eligible(self):
        self.assertFalse(gate_shadow.shadow_eligible(
            no_bet("data_honesty_gate", data=35, ev=-1.0)))
        self.assertFalse(gate_shadow.shadow_eligible(
            no_bet("data_honesty_gate", data=35, conf=30.0)))
        self.assertFalse(gate_shadow.shadow_eligible(
            no_bet("data_honesty_gate", data=40)))

    def test_promotion_bar_never_auto(self):
        scored = [{"claimed_conf": 60.0, "won": i % 5 < 3,
                   "clv_pct": 0.5} for i in range(250)]
        verdict = gate_shadow.promotion_verdict(scored)
        self.assertTrue(verdict["eligible_for_parent_decision"])
        self.assertFalse(verdict["auto_promote"])
        small = gate_shadow.promotion_verdict(scored[:50])
        self.assertFalse(small["eligible_for_parent_decision"])
        losing = gate_shadow.promotion_verdict(
            [{"claimed_conf": 70.0, "won": False, "clv_pct": -1.0}
             for _ in range(250)])
        self.assertFalse(losing["eligible_for_parent_decision"])


class TestRejectionRecording(unittest.TestCase):
    def test_per_candidate_reasons_recorded(self):
        # F-351 C-plus: confidence/value/EV never reject a story
        # candidate (labels + ranking penalty downstream). The pool
        # rejects only unaligned, Under-direction and same-as-shipped
        # candidates, each recorded per candidate (F-340 audit).
        v = {"market": "1X2", "outcome": "Home",
             "story_pick": {"market": "1X2", "outcome": "Home"}}
        cands = {"cands": [
            # Aligned but below floor / negative edge: accepted,
            # ranked below the clean aligned candidate.
            {"market": "BTTS", "outcome": "Yes", "family": "btts",
             "odds": 1.8, "confidence": 30.0, "value_edge": -2.0,
             "raw_edge": -2.0, "story_aligned": True},
            {"market": "Total Goals", "outcome": "Over 2.5",
             "family": "totals", "odds": 1.9, "confidence": 60.0,
             "value_edge": 5.0, "raw_edge": 5.0,
             "story_aligned": True},
            # Aligned Under outcome: never ships, recorded.
            {"market": "Over/Under", "outcome": "Under 2.5",
             "family": "totals", "odds": 1.8, "confidence": 60.0,
             "value_edge": 5.0, "raw_edge": 5.0,
             "story_aligned": True},
            {"market": "1X2", "outcome": "Away", "family": "1x2",
             "odds": 3.0, "confidence": 55.0, "value_edge": 4.0,
             "raw_edge": 4.0, "story_aligned": False},
        ]}
        ok = board_gate.fallthrough_candidates(v, cands)
        self.assertEqual([(c["market"], c["outcome"]) for c in ok],
                         [("Total Goals", "Over 2.5"),
                          ("BTTS", "Yes")])
        reasons = [tuple(r["reasons"])
                   for r in v["fallthrough_rejections"]]
        self.assertIn(("under_direction",), reasons)
        self.assertIn(("not_story_aligned",), reasons)
        self.assertNotIn(("below_confidence_floor",), reasons)
        self.assertNotIn(("nonpositive_value_edge",), reasons)
        self.assertEqual(v["fallthrough_pool_size"], 4)


class TestCalibrationBasis(unittest.TestCase):
    def test_positive_fitted_discount_applied(self):
        # F7-interim 30-40% band fitted discount +0.7 applied in full.
        self.assertAlmostEqual(coherence_gate.band_discount(35.0), 0.7, places=9)
        v = {"raw_prob": 40.0, "implied_prob": 35.0, "odds": 2.7,
             "market_family": "1x2"}
        coherence_gate.normalise(v)
        self.assertAlmostEqual(v["c_hat"], 39.3, places=9)
        self.assertEqual(v["calibration_basis"],
                         "f7_interim_fitted_discount_applied")

    def test_fitted_uplift_never_credited_and_labelled(self):
        # 60-70% band fitted -3.0 (uplift): c_hat capped at raw.
        self.assertAlmostEqual(coherence_gate.fitted_discount(65.0), -3.0, places=9)
        self.assertEqual(coherence_gate.band_discount(65.0), 0.0)
        v = {"raw_prob": 70.0, "implied_prob": 65.0, "odds": 1.5,
             "market_family": "1x2"}
        coherence_gate.normalise(v)
        self.assertEqual(v["c_hat"], 70.0)
        self.assertAlmostEqual(v["calibration_fitted_discount_pts"], -3.0, places=9)
        self.assertEqual(v["calibration_basis"],
                         "f7_interim_fitted_uplift_not_credited")


class TestSmoothStoryData(unittest.TestCase):
    def test_venue_partial_credit_monotonic(self):
        scores = [ss.data_score_100({"venue_n": n, "last5_present": True})
                  for n in range(0, 8)]
        self.assertEqual(scores, sorted(scores))
        self.assertGreater(len(set(scores)), 3)

    def test_thin_cap_and_vt1_preserved(self):
        rich = {"xg_present": True, "fd_covered": True,
                "last5_present": True, "venue_n": 9, "h2h": [1],
                "stats_present": True, "thin_data": True}
        self.assertEqual(ss.data_score_100(rich), 39)
        rich["thin_data"] = False
        self.assertGreaterEqual(ss.data_score_100(rich), 40)

    def test_components_recorded(self):
        comp = ss.data_score_components({"venue_n": 3,
                                         "last5_present": True})
        self.assertEqual(comp["venue"], 9.0)
        self.assertEqual(comp["last5"], 20.0)


if __name__ == "__main__":
    unittest.main()
