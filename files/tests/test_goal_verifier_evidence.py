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
from ci_skip import requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

from engine import goal_verifier_evidence as ge  # noqa: E402
from engine.goal_verifier_evidence import audit_board, audit_pick, audit_priced_lines  # noqa: E402

RUN_DIR = os.path.expanduser("~/workspace/backups/goat-run-2026-12-02")
# The board-backed tests pin the MORNING board (184 verdicts, morning
# enrichment). They used to read the live run folder, but the regen
# driver works in-place there (2 Dec 2026 ~11:15 WAT dry-run replaced
# it with the 161-leg regen board), so the morning board now lives in
# the preserved run backup. Do NOT point this back at the live run
# folder: the regen overwrites it on every run.


@requires_fixture("backups_goat_run_2026_12_02")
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
        # F-229 (7 Dec 2026): the lambdas now come from the lambda_total
        # + Skellam inversion of the recorded blended 1X2, not the
        # rationale's cited (pure-Poisson) pair -- so the recomputes
        # move to the blended basis: 74.9 / 77.0 / 68.3. The legs stay
        # NOT_SUPPORTED (claimed values still 14-15pts from p_cover);
        # only the pinned recompute values change, to the new basis.
        cases = [
            ("sr:match:76446684", 74.9),  # Antalyaspor, claimed 89.9
            ("sr:match:76446692", 77.0),  # Bodrum, claimed 91.8
            ("sr:match:76915650", 68.3),  # Montenegro, claimed 82.6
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

    def test_all_eight_now_weakly_supported_f249(self):
        # F4 re-pin (3 Dec 2026, verifier md5 9d1291d9): index 0
        # (Bucaramanga corners) left this set — the venue shift moves
        # its recompute 70.6 -> 77.1 (delta 6.5), so it grades
        # WEAKLY_SUPPORTED now. The other eight still pass.
        # F-270 re-pin (9 Dec 2026): the audit now prices confidence
        # with the fitted map (goal_verifier_evidence._band_discount
        # delegates to goat_scoring.band_gap), but this 2 Dec board's
        # recorded confidences were built under the old interim map —
        # so all eight grade WEAKLY_SUPPORTED, each flagged
        # CONF_FORMULA_MISMATCH. No leg on this board audits
        # SUPPORTED any more (0 / 169 / 15); that is the honest
        # outcome for a board built under superseded calibration,
        # not a weakening of the check.
        wanted = {4, 11, 33, 92, 98, 146, 155, 156}
        for i in wanted:
            self.assertEqual(self.audited[i]["verdict"], "WEAKLY_SUPPORTED", (i, self.audited[i]))
            self.assertIn("CONF_FORMULA_MISMATCH", self.audited[i]["flags"], (i, self.audited[i]))

    def test_no_unverifiable_on_dec2_board(self):
        self.assertEqual([r for r in self.audited.values()
                          if r["verdict"] == "UNVERIFIABLE"], [])

    # ------------------------------------------------------------ arithmetic

    def test_confidence_formula_bucaramanga(self):
        # F-270 re-pin (9 Dec 2026): the formula now uses the fitted
        # map, so the recompute is 69.6, not the recorded 58 — the
        # recorded confidence on this 2 Dec fixture is interim-era.
        verdict, _ = self._by_event("sr:match:76990444")
        with_thin, without_thin = ge._confidence_recompute(
            verdict["raw_prob"], verdict["implied_prob"], True, False)
        self.assertAlmostEqual(without_thin, 69.3, delta=0.1)  # monotone band map live 14 Dec 2026 (was fitted-step 69.6)

    def test_score_total_weights(self):
        # 0.30/0.30/0.15/0.15/0.10 reproduces the Bucaramanga total exactly.
        w = ge.SCORE_WEIGHTS
        total = (w[0] * 44.2 + w[1] * 57.6 + w[2] * 60 + w[3] * 85 + w[4] * 70)
        self.assertAlmostEqual(total, 59.29, delta=0.01)

    def test_dnb_ev_real_potosi(self):
        verdict, enrichment = self._by_event("sr:match:75449126")
        result = audit_pick(verdict, enrichment)
        # F-270 re-pin (9 Dec 2026): WEAKLY_SUPPORTED, not SUPPORTED —
        # the recorded confidence is interim-era, so the fitted audit
        # flags CONF_FORMULA_MISMATCH + SCORE_CONF_MISMATCH.
        self.assertEqual(result["verdict"], "WEAKLY_SUPPORTED")
        self.assertEqual(result["flags"], ["CONF_FORMULA_MISMATCH",
                                           "DNB_RAW_IS_NOT_LOSE",
                                           "NEGATIVE_EV",
                                           "SCORE_CONF_MISMATCH"])
        # DNB EV arithmetic exact (fair 1.19, EV -1.8) per the adjudication.
        self.assertAlmostEqual(ge._rule25_ev(verdict, "draw_no_bet"), -1.8, delta=0.2)

    def test_dc_x2_picks_recompute(self):
        # SP Cailungo (idx 174) and SS Pennarossa (idx 177): raw == leg prob.
        # F-270 re-pin (9 Dec 2026): the recompute still matches raw,
        # but the verdict is WEAKLY_SUPPORTED — the recorded confidence
        # is interim-era, so the fitted audit flags CONF_FORMULA_MISMATCH.
        for idx, expected_raw in ((174, 80.7), (177, 88.5)):
            with self.subTest(idx=idx):
                verdict = self.verdicts[idx]
                result = audit_pick(verdict, self.enrichment.get(verdict["eventId"]))
                self.assertAlmostEqual(result["recomputed_prob"], expected_raw, delta=0.5)
                self.assertEqual(result["verdict"], "WEAKLY_SUPPORTED", (idx, result))
                self.assertEqual(result["flags"],
                                 ["CONF_FORMULA_MISMATCH",
                                  "IMPLIED_NOT_MARGIN_REMOVED",
                                  "IMPLIED_SCALE_FRACTION", "NEGATIVE_EV",
                                  "SCORE_CONF_MISMATCH"], (idx, result))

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
                                      "flags", "evidence", "stats"})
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


    # -------------------------------------------------------------- F-229
    # (commit 1): resolve_lambdas prefers the lambda_total + Skellam
    # inversion of the recorded blended 1X2 over the rationale pair.

    def _al_sadd_verdict(self):
        # The Al Sadd leg's shape (F-229): the rationale cites lambda
        # 1.50/1.53 (halves-only, the input the engine priced from),
        # the totals family cites lambda_total 3.03, and the recorded
        # blended 1X2 says P(home win) 53.6% (p_win 0.258 away win,
        # p_draw 0.205). The engine claimed AH Away (+0.5) 62.7%.
        verdict = {
            "eventId": "sr:match:73836128",
            "home": "Al Sadd SC", "away": "Al Quwa Al Jawiya",
            "market": "Handicap", "outcome": "Away (+0.5)",
            "specifier": "hcp=-0.5",
            "odds": 3.1, "raw_prob": 62.7, "implied_prob": 30.2,
            "confidence": 42.7, "raw_edge": 94.5,
            "p_win": 0.258, "p_draw": 0.205,
            "rationale": ("Model lambda H 1.50 / A 1.53 (total 3.03). "
                          "AH Away (+0.5) priced off the Poisson grid."),
            "evaluated_families": {
                "totals": {"reason": ("Poisson lambda_total 3.03 "
                                      "(book-implied 2.90 where available, "
                                      "league mean 2.60).")}},
            "score_breakdown": {"data": 25, "edge": 100.0,
                                "lowvar": 81.9, "news": 70, "total": 71.58},
        }
        enrichment = {
            "non_goal_rates": {"home": {"matches_with_data": 5},
                               "away": {"matches_with_data": 5}},
            "goal_timing_halves": {"home": {"matches": 10},
                                   "away": {"matches": 10}},
            "goal_timing": {"home": {}, "away": {}},
        }
        return verdict, enrichment

    def test_f229_inversion_preferred_over_rationale_pair(self):
        verdict, _ = self._al_sadd_verdict()
        lam_h, lam_a, lam_total, source, _flags = ge.resolve_lambdas(verdict)
        # The blended basis, not the cited pair: the inversion of
        # lambda_total 3.03 against P(home win) 53.7%.
        self.assertEqual(source, "lambda_total + Skellam inversion")
        self.assertAlmostEqual(lam_h, 1.86, delta=0.02)
        self.assertAlmostEqual(lam_a, 1.17, delta=0.02)
        self.assertAlmostEqual(lam_total, 3.03, delta=0.01)

    def test_f229_al_sadd_leg_no_longer_rubber_stamped(self):
        # Pre-fix the audit recomputed 62.7% from the cited pair
        # (delta 0.0, SUPPORTED) -- the engine's own error, verified.
        # From the blended basis the same leg recomputes 46.3%
        # (1 - P(home win) 53.7%), delta 16.4pts: NOT_SUPPORTED.
        verdict, enrichment = self._al_sadd_verdict()
        result = audit_pick(verdict, enrichment)
        self.assertAlmostEqual(result["recomputed_prob"], 46.3, delta=0.5)
        self.assertAlmostEqual(result["delta_pts"], 16.4, delta=0.5)
        self.assertEqual(result["verdict"], "NOT_SUPPORTED")

    def test_f229_rationale_pair_fallback_when_inversion_fails(self):
        # No lambda_total anywhere, so the inversion has nothing to
        # invert from: the rationale pair is still used.
        verdict = {
            "eventId": "sr:match:99999998", "home": "A", "away": "B",
            "market": "Handicap", "outcome": "Away (+0.5)",
            "specifier": "hcp=-0.5",
            "odds": 3.1, "raw_prob": 62.7, "implied_prob": 30.2,
            "confidence": 42.7, "raw_edge": 94.5,
            "rationale": "Model lambda H 1.50 / A 1.53 (total 3.03).",
            "evaluated_families": {},
            "score_breakdown": {"data": 25},
        }
        lam_h, lam_a, lam_total, source, _flags = ge.resolve_lambdas(verdict)
        self.assertEqual(source, "rationale lambda pair")
        self.assertAlmostEqual(lam_h, 1.50, delta=0.01)
        self.assertAlmostEqual(lam_a, 1.53, delta=0.01)
        self.assertAlmostEqual(lam_total, 3.03, delta=0.01)

    # -------------------------------------------------------------- F-229
    # (commit 2): the blended-basis priced-lines check covers AH.

    def _al_sadd_priced_lines_verdict(self):
        verdict, _ = self._al_sadd_verdict()
        verdict["evaluated_families"]["asian_handicap"] = {
            "reason": ("Priced from the goals margin distribution "
                       "(whole lines: value = P(win) + 1/2 P(push)). "
                       "AH Away +0.5 @3.10 P 62.7% imp 30.2%; "
                       "AH Home -0.5 @1.35 P 53.6% imp 70.0%. "
                       "Not selected: no AH line outscores the pick.")}
        return verdict

    def test_f229_priced_ah_line_mismatch_flagged(self):
        # The Al Sadd shape as PRICED lines: Away +0.5 claims 62.7%
        # against the blended 46.3% (delta +16.4, PRICED_LINE_MISMATCH),
        # while Home -0.5 claims 53.6% against the blended 53.7%
        # (delta -0.1, no flag). Pre-fix AH lines were never checked.
        verdict = self._al_sadd_priced_lines_verdict()
        lines = [r for r in audit_priced_lines(verdict)
                 if r["family"] == "asian_handicap"]
        self.assertEqual(len(lines), 2)
        away = next(r for r in lines if r["label"] == "AH Away +0.5")
        self.assertAlmostEqual(away["recomputed_pct"], 46.3, delta=0.5)
        self.assertAlmostEqual(away["delta_pts"], 16.4, delta=0.5)
        self.assertIn("PRICED_LINE_MISMATCH", away["flags"])
        home = next(r for r in lines if r["label"] == "AH Home -0.5")
        self.assertAlmostEqual(home["recomputed_pct"], 53.7, delta=0.5)
        self.assertAlmostEqual(home["delta_pts"], -0.1, delta=0.5)
        self.assertEqual(home["flags"], [])

    def test_f229_priced_ah_line_no_basis_without_blended_lambdas(self):
        # Only the rationale pair is in the record, so there are no
        # blended-basis lambdas: the line is NO_BASIS, not a
        # mismatch -- checking it against the pair that priced it
        # would reproduce it, not check it.
        verdict = {
            "eventId": "sr:match:99999998", "home": "A", "away": "B",
            "market": "Handicap", "outcome": "Away (+0.5)",
            "specifier": "hcp=-0.5",
            "odds": 3.1, "raw_prob": 62.7, "implied_prob": 30.2,
            "confidence": 42.7, "raw_edge": 94.5,
            "rationale": "Model lambda H 1.50 / A 1.53 (total 3.03).",
            "evaluated_families": {
                "asian_handicap": {
                    "reason": ("Priced from the goals margin "
                               "distribution. AH Away +0.5 @3.10 "
                               "P 62.7% imp 30.2%.")}},
            "score_breakdown": {"data": 25},
        }
        lines = [r for r in audit_priced_lines(verdict)
                 if r["family"] == "asian_handicap"]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["flags"], ["NO_BASIS"])
        self.assertIsNone(lines[0]["recomputed_pct"])
        self.assertIsNone(lines[0]["delta_pts"])

    def test_f229_parse_ah_line(self):
        self.assertEqual(ge._parse_ah_line("AH Home +1.5"), ("home", 1.5))
        self.assertEqual(ge._parse_ah_line("AH Away -0.5"), ("away", -0.5))
        self.assertEqual(ge._parse_ah_line("AH Away +0.5"), ("away", 0.5))
        self.assertEqual(ge._parse_ah_line("AH Home -1.0"), ("home", -1.0))
        self.assertIsNone(ge._parse_ah_line("DNB Home"))
        self.assertIsNone(ge._parse_ah_line("AH Home"))
        self.assertIsNone(ge._parse_ah_line(""))


if __name__ == "__main__":
    unittest.main()
