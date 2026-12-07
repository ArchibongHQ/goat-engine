#!/usr/bin/env python3
"""Unit tests for goal_verifier_evidence (NE4), unittest edition.

INTEGRATION (2 Dec 2026): mechanically converted from NE4's pytest
file (test_goal_verifier_evidence.py): module fixtures -> setUpClass,
parametrize -> subTest loops, pytest.approx -> assertAlmostEqual with
delta. Every assertion is unchanged; no assertion was dropped or
weakened. The pytest original stays in the NE4 staging dir as the
audit trail.

Run from the pipeline files dir:
  TMPDIR=~/workspace/scratch/neural-engine/integration \\
    python3 -m unittest tests.test_goal_verifier_evidence -v

The board tests read the Dec 2 run files read-only; nothing is written
outside the scratch dir.
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

import goal_verifier_evidence as ge  # noqa: E402
from goal_verifier_evidence import audit_board, audit_pick  # noqa: E402

RUN_DIR = os.path.expanduser("~/workspace/backups/goat-run-2026-12-02")
# The board-backed tests pin the MORNING board (184 verdicts, morning
# enrichment). They used to read the live run folder, but the regen
# driver works in-place there (2 Dec 2026 ~11:15 WAT dry-run replaced
# it with the 161-leg regen board), so the morning board now lives in
# the preserved run backup. Do NOT point this back at the live run
# folder: the regen overwrites it on every run.


class EvidenceBoardCase(unittest.TestCase):
    """Board-backed tests (module fixtures in the pytest original)."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(RUN_DIR, "verdicts.json")) as fh:
            cls.verdicts = json.load(fh)["verdicts"]
        with open(os.path.join(RUN_DIR, "enrichment_v2.json")) as fh:
            cls.enrichment = json.load(fh)
        cls.audited = {r["index"]: r
                       for r in audit_board(cls.verdicts, cls.enrichment)}

    def _by_event(self, event_id):
        for verdict in self.verdicts:
            if verdict["eventId"] == event_id:
                return verdict, self.enrichment.get(event_id)
        raise KeyError(event_id)

    # ------------------------------------------------------------ pricing import

    def test_goat_pricing_importable(self):
        import goat_pricing
        for name in ("poisson_over", "poisson_under", "skellam_prob",
                     "ah_cover_prob", "halves_rate_shrunk", "dnb_ev", "dc_ev",
                     "margin_removed_implied"):
            self.assertTrue(callable(getattr(goat_pricing, name)), name)

    def test_ah_outright_convention(self):
        # NE7 golden case: Antalyaspor Away +2.0, lam 2.05/0.96.
        # p_cover 70.9%, p_push 19.1% -> outright 61.3% (adjudication ~61%).
        import goat_pricing
        p_cover, p_push = goat_pricing.ah_cover_prob(2.05, 0.96, 2.0, "away")
        outright = (p_cover - 0.5 * p_push) * 100
        self.assertAlmostEqual(p_cover * 100, 70.9, delta=0.5)
        self.assertAlmostEqual(p_push * 100, 19.1, delta=0.5)
        self.assertAlmostEqual(outright, 61.3, delta=0.5)

    def test_halves_quarantine_contract(self):
        import goat_pricing
        rate, quarantined = goat_pricing.halves_rate_shrunk(0.99, 2, 0.75, k=6)
        self.assertTrue(quarantined)
        self.assertAlmostEqual(rate, 0.75, delta=1e-9)
        rate, quarantined = goat_pricing.halves_rate_shrunk(0.9, 10, 0.75, k=6)
        self.assertFalse(quarantined)
        self.assertAlmostEqual(rate, (10 * 0.9 + 6 * 0.75) / 16, delta=1e-9)

    # ------------------------------------------------------------- golden AH picks

    def test_ah_away_plus_two_flagged(self):
        # Fix 2 (3 Dec 2026): the audit now recomputes the push-adjusted
        # cover value p_cover (matching the engine's recorded raw), not
        # the outright (p_cover - 0.5*p_push). These +2.0 whole-line legs
        # stay NOT_SUPPORTED: their claimed values are still 18-21pts
        # from p_cover. The pre-fix outright expectations were 61.3 /
        # 65.0 / 51.0; the corrected p_cover expectations are 70.9 /
        # 73.7 / 61.3.
        cases = [
            ("sr:match:76446684", 70.9),  # Antalyaspor, claimed 89.9
            ("sr:match:76446692", 73.7),  # Bodrum, claimed 91.8
            ("sr:match:76915650", 61.3),  # Montenegro, claimed 82.6
        ]
        for event_id, expected in cases:
            with self.subTest(event_id=event_id):
                verdict, enrichment = self._by_event(event_id)
                result = audit_pick(verdict, enrichment)
                self.assertEqual(result["verdict"], "NOT_SUPPORTED")
                self.assertAlmostEqual(result["recomputed_prob"], expected, delta=1.5)
                self.assertIsNotNone(result["delta_pts"])
                self.assertGreaterEqual(result["delta_pts"], 10)
                # The evidence names the recomputed push-adjusted cover probability.
                self.assertIn("%.1f" % result["recomputed_prob"], result["evidence"])

    def test_zemun_calibration_contradiction(self):
        # NE31: the CALIBRATION_CONTRADICTION check is hoisted out of
        # the old raw < 65% condition, so it still fires here — but
        # RULE19_FLOOR is gone with the 65% bar and is no longer
        # flagged at all.
        verdict, enrichment = self._by_event("sr:match:77149934")
        result = audit_pick(verdict, enrichment)
        self.assertEqual(result["verdict"], "NOT_SUPPORTED")
        self.assertIn("CALIBRATION_CONTRADICTION", result["flags"])
        self.assertNotIn("RULE19_FLOOR", result["flags"])

    def test_st_johnstone_corners(self):
        verdict, enrichment = self._by_event("sr:match:72201752")
        result = audit_pick(verdict, enrichment)
        self.assertEqual(result["verdict"], "NOT_SUPPORTED")
        self.assertIn("CORNERS_FOR_CONTRADICTS", result["flags"])
        # F4 re-pin (3 Dec 2026, verifier md5 9d1291d9): the away
        # venue shift (-0.475) moves the recompute 83.0 -> 77.8 and
        # the venue-adjusted for-only floor 56.7% -> 46.9%. The fatal
        # flag and the NOT_SUPPORTED verdict are unchanged.
        self.assertAlmostEqual(result["recomputed_prob"], 77.8, delta=1.0)
        # The blended mean supports ~77.8%; the team's own for-only rate
        # (46.9%) contradicts the claimed 81.1% -- that is the fatal flag.
        self.assertIn("46.9", result["evidence"])

    # ------------------------------------------------------- phantom fixtures

    def test_phantom_no_record_flagged(self):
        for event_id in ("sr:match:111111114752459",  # Guarani, data score 0
                         "sr:match:111111114714242",  # Magesi, raw == implied
                         "sr:match:111111114714245"):  # Bees, raw ~= implied
            with self.subTest(event_id=event_id):
                verdict, enrichment = self._by_event(event_id)
                result = audit_pick(verdict, enrichment)
                self.assertEqual(result["verdict"], "NOT_SUPPORTED")
                self.assertIn("PHANTOM_NO_RECORD", result["flags"])

    def test_phantom_with_signal_not_fatal(self):
        # These two phantoms carry real preview/model signal in the
        # MORNING enrichment (this test reads the preserved morning board
        # in the run backup — see RUN_DIR above): the audit flags the
        # phantom fixture but does not fatally NOT_SUPPORT the pick.
        # (On the refreshed regen enrichment the packets are gone — fix 8
        # drops phantoms at acquisition — and the same legs audit
        # NOT_SUPPORTED with EMPTY_PACKET; that behaviour is covered by
        # the regen dry-run, not by this golden test.)
        for event_id in ("sr:match:111111114717280",  # HAL Bangalore: real preview/model signal
                         "sr:match:111111114699539"):  # Grays Athletic: real preview signal
            with self.subTest(event_id=event_id):
                verdict, enrichment = self._by_event(event_id)
                result = audit_pick(verdict, enrichment)
                self.assertIn("PHANTOM_FIXTURE", result["flags"])
                self.assertNotEqual(result["verdict"], "NOT_SUPPORTED")

    # ------------------------------------------------------------- golden board

    def test_all_eight_not_supported_flagged(self):
        wanted = {24, 37, 38, 41, 42, 70, 71, 160}
        got = {i for i, r in self.audited.items() if r["verdict"] == "NOT_SUPPORTED"
               and i in wanted}
        self.assertEqual(got, wanted, "missed: %s" % (wanted - got))

    def test_all_eight_strongly_supported_pass(self):
        # F4 re-pin (3 Dec 2026, verifier md5 9d1291d9): index 0
        # (Bucaramanga corners) left this set — the venue shift moves
        # its recompute 70.6 -> 77.1 (delta 6.5), so it grades
        # WEAKLY_SUPPORTED now. The other eight still pass.
        wanted = {4, 11, 33, 92, 98, 146, 155, 156}
        for i in wanted:
            self.assertEqual(self.audited[i]["verdict"], "SUPPORTED", (i, self.audited[i]))

    def test_no_unverifiable_on_dec2_board(self):
        self.assertEqual([r for r in self.audited.values()
                          if r["verdict"] == "UNVERIFIABLE"], [])

    # ------------------------------------------------------------ arithmetic

    def test_confidence_formula_bucaramanga(self):
        verdict, _ = self._by_event("sr:match:76990444")
        with_thin, without_thin = ge._confidence_recompute(
            verdict["raw_prob"], verdict["implied_prob"], True, False)
        self.assertAlmostEqual(without_thin, verdict["confidence"], delta=1.0)

    def test_score_total_weights(self):
        # 0.30/0.30/0.15/0.15/0.10 reproduces the Bucaramanga total exactly.
        w = ge.SCORE_WEIGHTS
        total = (w[0] * 44.2 + w[1] * 57.6 + w[2] * 60 + w[3] * 85 + w[4] * 70)
        self.assertAlmostEqual(total, 59.29, delta=0.01)

    def test_dnb_ev_real_potosi(self):
        verdict, enrichment = self._by_event("sr:match:75449126")
        result = audit_pick(verdict, enrichment)
        self.assertEqual(result["verdict"], "SUPPORTED")
        # DNB EV arithmetic exact (fair 1.19, EV -1.8) per the adjudication.
        self.assertAlmostEqual(ge._rule25_ev(verdict, "draw_no_bet"), -1.8, delta=0.2)

    def test_dc_x2_picks_recompute(self):
        # SP Cailungo (idx 174) and SS Pennarossa (idx 177): raw == leg prob.
        for idx, expected_raw in ((174, 80.7), (177, 88.5)):
            with self.subTest(idx=idx):
                verdict = self.verdicts[idx]
                result = audit_pick(verdict, self.enrichment.get(verdict["eventId"]))
                self.assertAlmostEqual(result["recomputed_prob"], expected_raw, delta=0.5)
                self.assertEqual(result["verdict"], "SUPPORTED", (idx, result))

    def test_implied_fraction_normalisation(self):
        falkirk = self.verdicts[156]
        self.assertLess(falkirk["implied_prob"], 1.0)  # stored as a fraction
        pct, was_fraction = ge._norm_implied(falkirk["implied_prob"])
        self.assertTrue(was_fraction)
        self.assertAlmostEqual(pct, 69.32, delta=0.05)

    def test_lambda_split_round_trip(self):
        import goat_pricing
        lam_h, lam_a = 1.35, 1.35
        p_home = goat_pricing.skellam_prob(lam_h, lam_a, 0)
        recovered = ge.solve_lambda_split(lam_h + lam_a, p_home)
        self.assertIsNotNone(recovered)
        self.assertAlmostEqual(recovered[0], lam_h, delta=0.01)
        self.assertAlmostEqual(recovered[1], lam_a, delta=0.01)

    def test_lambda_ha_format_parsed(self):
        text = ("Model lambda H 1.06 / A 2.00 (total 3.05; book-implied total "
                "3.05 where available; league mean 2.60)")
        self.assertEqual(ge.parse_lambda_pair(text), (1.06, 2.00))

    def test_frankfurt_halves_quarantined(self):
        frankfurt = next(x for x in self.verdicts if x["home"] == "Eintracht Frankfurt")
        result = audit_pick(frankfurt, self.enrichment.get(frankfurt["eventId"]))
        self.assertIn("HALVES_QUARANTINED", result["flags"])
        # Quarantine returns the season prior: 1H rate from lambda_total
        # 3.28 split 44.3/55.7 -> 1H lam 1.45 -> P(Over 0.5) ~76.6%.
        self.assertAlmostEqual(result["recomputed_prob"], 76.6, delta=1.0)

    # -------------------------------------------------------------- edge cases

    def test_unverifiable_unknown_market(self):
        verdict = {
            "eventId": "sr:match:99999999", "home": "A", "away": "B",
            "market": "Player To Score", "outcome": "Yes", "odds": 2.0,
            "raw_prob": 50.0, "implied_prob": 50.0, "confidence": 40,
            "rationale": "no numbers cited", "evaluated_families": {},
            "p_win": 0.5, "p_draw": 0.25, "score_breakdown": {"data": 50},
        }
        # A non-empty packet, so the empty-packet gate does not fire; the
        # market family itself has no computable basis.
        enrichment = {
            "non_goal_rates": {"home": {"matches_with_data": 5},
                               "away": {"matches_with_data": 5}},
            "goal_timing_halves": {"home": {"matches": 10},
                                   "away": {"matches": 10}},
            "goal_timing": {"home": {}, "away": {}},
        }
        result = audit_pick(verdict, enrichment)
        self.assertEqual(result["verdict"], "UNVERIFIABLE")
        self.assertIsNone(result["recomputed_prob"])
        self.assertIn("NO_BASIS", result["flags"])

    def test_audit_pick_return_shape(self):
        verdict, enrichment = self._by_event("sr:match:76990444")
        result = audit_pick(verdict, enrichment)
        self.assertEqual(set(result), {"recomputed_prob", "delta_pts", "verdict",
                                      "flags", "evidence", "stats",
                                      "livescore_flags"})
        # V1-V8 (5 Dec 2026, item D): the audit result now always carries
        # the eight cross-check records — flags only, never a verdict change.
        self.assertIn(result["verdict"], ("SUPPORTED", "WEAKLY_SUPPORTED",
                                          "NOT_SUPPORTED", "UNVERIFIABLE"))
        self.assertIsInstance(result["flags"], list)
        self.assertIsInstance(result["evidence"], str)
        self.assertGreater(len(result["evidence"]), 40)
        # The evidence names the numbers used.
        self.assertTrue("70.6" in result["evidence"] or "4.8" in result["evidence"])

    def test_liverpool_dnb_win_prob_basis(self):
        # NE28 (F3): Liverpool's DNB raw is P(win) 69.5%, not the
        # push-adjusted 85.3% — the audit now recomputes the
        # push-adjusted value and grades the pick NOT_SUPPORTED
        # (adjudication, 2 Dec 2026), flagging the wrong basis. Before
        # NE28 the audit verified the same wrong number, so only the
        # flag downgraded it to WEAKLY_SUPPORTED.
        liverpool = next(x for x in self.verdicts if x["home"] == "Liverpool")
        result = audit_pick(liverpool, self.enrichment.get(liverpool["eventId"]))
        self.assertIn("DNB_RAW_IS_WIN_PROB", result["flags"])
        self.assertAlmostEqual(result["recomputed_prob"], 85.3, delta=0.5)
        self.assertEqual(result["verdict"], "NOT_SUPPORTED")


if __name__ == "__main__":
    unittest.main()
