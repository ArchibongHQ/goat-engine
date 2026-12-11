"""Phase 7 (story-first rebuild, 10 Dec 2026) — objective, weights,
floor, plan-doc correction.

1. The objective is the story-first one: for each fixture, the story
   is the pick — the market whose line best matches the story's
   central estimate, among allowed markets with positive calibrated
   edge. Measured first by hit rate against claimed confidence,
   second by closing-line value, third by return.
2. LowVar weighs 0.00: combined = 0.40 Edge + 0.20 Confidence +
   0.15 Data + 0.00 LowVar + 0.10 News. The LowVar number is still
   recorded, but no longer moves the score.
3. The raw-probability 50% floor is REMOVED (the constant is gone,
   not lowered): the Phase 3 edge gate replaces it. A leg with a raw
   chance below 50% ships when its calibrated edge is above zero
   and the story picks it.
4. The combined score is reporting-only: it stays on the verdict
   and the board as a number and decides NOTHING — not the pick, not
   the slip order, not eligibility.
5. The plan document is corrected in all three places together:
   family_scores_method.md, validate_board.py R22, plan §6 rule 22.

Flag: GOAT_PHASE7_OBJECTIVE, default OFF. Every test below runs in
both flag states where the behaviour must differ, and asserts the
flag-OFF behaviour is identical to the pre-Phase-7 code.

Run:  python3 -m unittest tests.test_phase7_objective_weights -v   (from files/)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import goat_scoring as gs
import goat_merge as gm
import slip_builder
import build_feeling_lucky as fl
from datetime import datetime, timezone

FLAG7 = "GOAT_PHASE7_OBJECTIVE"
FLAG3 = "GOAT_PHASE3_EDGE_GATE"
FLAG2 = "GOAT_PHASE2_STORY_FIRST"


def _set_flag(name, on):
    if on:
        os.environ[name] = "1"
    else:
        os.environ.pop(name, None)


def _cand(market, outcome, edge, raw_prob=60.0, family=None):
    """One decide_pick candidate: edge is the CALIBRATED edge; the
    eligible flag is computed the way the drivers compute it, through
    goat_merge._dp_eligible — the floor lives there, not here.
    family is the candidate's market family as the drivers record
    it (needed by _swap_pick: _infer_family("Over 2.5") is None)."""
    ref = {"market": market, "outcome": outcome}
    c = {"market": market, "outcome": outcome, "edge": edge,
         "raw_prob": raw_prob,
         "eligible": gm._dp_eligible(raw_prob, ref),
         "label": "%s %s" % (market, outcome), "ref": ref}
    if family is not None:
        c["family"] = family
    return c


def _verdict(market, outcome):
    """A1 handoff dict (market/outcome only, as the batch loaders
    carry it)."""
    return {"market": market, "outcome": outcome}


class Phase7FlagTests(unittest.TestCase):
    def setUp(self):
        self._saved = {n: os.environ.pop(n, None)
                       for n in (FLAG7, FLAG3, FLAG2)}

    def tearDown(self):
        for n, v in self._saved.items():
            if v is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = v

    def test_flag_default_off(self):
        self.assertFalse(gs.phase7_objective())

    def test_flag_on_values(self):
        for val in ("1", "true", "yes", "TRUE", "Yes"):
            os.environ[FLAG7] = val
            self.assertTrue(gs.phase7_objective(), val)

    def test_flag_off_values(self):
        for val in ("0", "false", "no", ""):
            os.environ[FLAG7] = val
            self.assertFalse(gs.phase7_objective(), val)


class WeightsTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop(FLAG7, None)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG7, None)
        else:
            os.environ[FLAG7] = self._saved

    def test_combined_weights_off(self):
        _set_flag(FLAG7, False)
        self.assertEqual(gs.combined_weights(),
                         (0.40, 0.20, 0.15, 0.15, 0.10))

    def test_combined_weights_on_lowvar_zero(self):
        _set_flag(FLAG7, True)
        self.assertEqual(gs.combined_weights(),
                         (0.40, 0.20, 0.15, 0.00, 0.10))

    def test_combined_score_lowvar_drops_out(self):
        # edge component 50 (signed map of 0 pts), confidence 60,
        # data 80, lowvar 85, news 70: OFF 63.75, ON 51.0 — the
        # 12.75 is exactly 0.15 x 85.
        _set_flag(FLAG7, False)
        total_off, _ = gs.combined_score(0.0, 60, 80, 85, 70)
        _set_flag(FLAG7, True)
        total_on, bd = gs.combined_score(0.0, 60, 80, 85, 70)
        self.assertAlmostEqual(total_off, 63.75, places=2)
        self.assertAlmostEqual(total_on, 51.0, places=2)
        self.assertEqual(bd["lowvar"], 85)  # still recorded
        self.assertAlmostEqual(total_off - total_on, 12.75, places=2)

    def test_combined_score_lowvar_sweep(self):
        # The ON total never moves when LowVar moves.
        _set_flag(FLAG7, True)
        totals = {gs.combined_score(5.0, 60, 80, lv, 70)[0]
                  for lv in (0, 25, 50, 85, 100)}
        self.assertEqual(len(totals), 1)


class FloorTests(unittest.TestCase):
    def setUp(self):
        self._saved = {n: os.environ.pop(n, None)
                       for n in (FLAG7, FLAG3)}

    def tearDown(self):
        for n, v in self._saved.items():
            if v is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = v

    def test_floor_constant_is_gone(self):
        self.assertFalse(hasattr(gs, "PICK_RAW_PROB_FLOOR"))

    def test_dp_eligible_sub50(self):
        over = {"market": "Over 2.5", "outcome": "Yes"}
        _set_flag(FLAG7, False)
        self.assertFalse(gm._dp_eligible(42.0, over))
        self.assertFalse(gm._dp_eligible(49.9, over))
        self.assertTrue(gm._dp_eligible(50.0, over))
        self.assertTrue(gm._dp_eligible(65.0, over))
        _set_flag(FLAG7, True)
        self.assertTrue(gm._dp_eligible(42.0, over))
        self.assertTrue(gm._dp_eligible(10.0, over))
        # The floor is the ONLY thing removed: Under and OR-"No"
        # candidates stay ineligible under either flag.
        self.assertFalse(gm._dp_eligible(
            42.0, {"market": "Over/Under 2.5", "outcome": "Under"}))
        self.assertFalse(gm._dp_eligible(
            42.0, {"market": "Home Or Draw", "outcome": "No"}))

    def test_floor_decide_pick_gated(self):
        # The story leg: raw 42%, calibrated edge +3.0. The rival:
        # raw 65%, edge +1.0. Phase 3 ON (the gate replaces the
        # floor as the pick gate), Phase 7 ON: the story leg ships.
        # Phase 7 OFF: the floor excludes it; the rival is non-story,
        # so the F-328 story gate ships NO pick (story_value_conflict)
        # rather than letting a non-story fallback stand.
        story = _verdict("Over 2.5", "Yes")
        _set_flag(FLAG3, True)
        _set_flag(FLAG7, True)
        cands_on = [_cand("Over 2.5", "Yes", 3.0, 42.0),
                    _cand("1X2", "Home", 1.0, 65.0)]
        dec_on = gs.decide_pick(cands_on, story)
        self.assertIsNotNone(dec_on["pick"])
        self.assertEqual((dec_on["pick"]["market"],
                          dec_on["pick"]["outcome"]),
                         ("Over 2.5", "Yes"))
        self.assertEqual(dec_on["pick"]["raw_prob"], 42.0)
        _set_flag(FLAG7, False)
        cands_off = [_cand("Over 2.5", "Yes", 3.0, 42.0),
                     _cand("1X2", "Home", 1.0, 65.0)]
        dec_off = gs.decide_pick(cands_off, story)
        self.assertIsNone(dec_off["pick"])
        self.assertEqual(dec_off.get("no_bet_reason_code"),
                         "story_value_conflict")

    def test_floor_decide_pick_ungated(self):
        # Same leg, Phase 3 OFF (the pre-Phase-3 path): the story
        # leg ships with the flag ON and does not with it OFF.
        story = _verdict("Over 2.5", "Yes")
        _set_flag(FLAG3, False)
        _set_flag(FLAG7, True)
        cands_on = [_cand("Over 2.5", "Yes", 3.0, 42.0),
                    _cand("1X2", "Home", 1.0, 65.0)]
        dec_on = gs.decide_pick(cands_on, story)
        self.assertEqual((dec_on["pick"]["market"],
                          dec_on["pick"]["outcome"]),
                         ("Over 2.5", "Yes"))
        _set_flag(FLAG7, False)
        cands_off = [_cand("Over 2.5", "Yes", 3.0, 42.0),
                     _cand("1X2", "Home", 1.0, 65.0)]
        dec_off = gs.decide_pick(cands_off, story)
        self.assertEqual((dec_off["pick"]["market"],
                          dec_off["pick"]["outcome"]),
                         ("1X2", "Home"))


class ReportingOnlyTests(unittest.TestCase):
    def setUp(self):
        self._saved = {n: os.environ.pop(n, None)
                       for n in (FLAG7, FLAG3, FLAG2)}

    def tearDown(self):
        for n, v in self._saved.items():
            if v is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = v

    def _merge_pick(self, combined, breakdown):
        # One merged verdict whose batch pick is the 1X2 Home while
        # the story (and the gated pool) says Over 2.5. Returns the
        # (market, outcome) _apply_story_to_verdict leaves on it.
        # The candidates carry the fields _swap_pick's guards need
        # (specifier, odds, implied_prob, market_id, model ph/pd/pa)
        # so the swap path — not a guard block — decides the outcome.
        _set_flag(FLAG7, True)
        _set_flag(FLAG3, True)
        _set_flag(FLAG2, False)
        v = {"eventId": "sr:match:999999999", "home": "A", "away": "B",
             "market": "1X2", "outcome": "Home",
             "verdict": "SELECTION", "combined_score": combined,
             "score_breakdown": dict(breakdown)}
        cands = [_cand("Over 2.5", "Yes", 3.0, 42.0, "totals"),
                 _cand("1X2", "Home", 1.0, 65.0, "match_result")]
        for c in cands:
            c["specifier"] = "2.5" if c["market"] == "Over 2.5" else ""
            c["odds"] = 1.9 if c["market"] == "Over 2.5" else 1.5
            c["implied_prob"] = 0.5
            c["market_id"] = "sr:mid:%s" % c["market"].replace(" ", "_")
            c["combined_score"] = combined
            c["score_breakdown"] = dict(breakdown)
        counts = {}
        gm._apply_story_to_verdict(
            v, _verdict("Over 2.5", "Yes"), cands,
            {"ph": 0.4, "pd": 0.25, "pa": 0.35},
            {"eventId": "sr:match:999999999"},
            gs.decide_pick, gs.final_story_flags, counts)
        return (v.get("market"), v.get("outcome"))

    def test_merge_pick_ignores_combined_score(self):
        bd = {"edge": 50, "confidence": 60, "data": 80,
              "lowvar": 85, "news": 70}
        base = self._merge_pick(51.0, bd)
        self.assertEqual(base, ("Over 2.5", "Yes"))
        # Perturb the score to the floor and zero the breakdown:
        # the pick must not move.
        perturbed = self._merge_pick(0.01, {"edge": 0, "confidence": 0,
                                            "data": 0, "lowvar": 0,
                                            "news": 0})
        self.assertEqual(perturbed, base)
        # And to the ceiling, with LowVar maxed (the component
        # whose weight Phase 7 zeroes):
        ceiling = self._merge_pick(100.0, {"edge": 100, "confidence": 100,
                                           "data": 100, "lowvar": 100,
                                           "news": 100})
        self.assertEqual(ceiling, base)

    def test_eligibility_ignores_combined_score(self):
        _set_flag(FLAG7, True)
        cfg = {"global": {"eligibility": {}}}
        bd = {"edge": 50, "confidence": 60, "data": 80,
              "lowvar": 85, "news": 70}

        def verdict(combined, breakdown):
            return {"verdict": "SELECTION", "market": "Over 2.5",
                    "outcome": "Yes", "market_family": "totals",
                    "value_edge": 5.0, "combined_score": combined,
                    "score_breakdown": dict(breakdown),
                    "goal_verifier": {
                        "action": "KEEP",
                        "evidence_audit": {"verdict": "SUPPORTED"}}}

        base = slip_builder.eligibility(verdict(51.0, bd), cfg)
        self.assertEqual(base, (True, "eligible"))
        perturbed = slip_builder.eligibility(
            verdict(0.01, {"edge": 0, "confidence": 0, "data": 0,
                           "lowvar": 0, "news": 0}), cfg)
        self.assertEqual(perturbed, base)

    def test_slip_order_phase4_dependent(self):
        # Slip order is Phase 4's adopted ordering (merged 10 Dec
        # 2026 as PR #125), not Phase 7's and NOT the pattern score:
        # top-N slips rank by calibrated edge, odds-target slips by
        # story conviction, three_odds by calibrated_p. The pattern
        # score is evidence on the board, never a rank key. What
        # Phase 7 owns here is the combined-score TIE-BREAK inside
        # the edge ranker (and the unconvicted fallback in the
        # story-conviction ranker): with the flag ON, perturbing the
        # combined score changes nothing about the order; with it
        # OFF, the old tie-break still reads the score.
        edge = slip_builder.RANKERS["edge"]
        conv = slip_builder.RANKERS["story_conviction"]
        calp = slip_builder.RANKERS["calibrated_p"]
        # Two legs, same calibrated edge: the OFF tie-break orders
        # them by combined score; the ON tie-break by raw_prob.
        a = {"eventId": "A", "score_breakdown": {"edge": 10.0},
             "value_edge": 10.0, "combined_score": 90.0,
             "raw_prob": 55.0, "c_hat": 0.6,
             "kickoff_wat": "2026-12-10T15:00"}
        b = {"eventId": "B", "score_breakdown": {"edge": 10.0},
             "value_edge": 10.0, "combined_score": 10.0,
             "raw_prob": 65.0, "c_hat": 0.7,
             "kickoff_wat": "2026-12-10T15:00"}
        legs = [a, b]
        _set_flag(FLAG7, False)
        self.assertEqual([v["eventId"] for v in edge(legs)],
                         ["A", "B"])  # combined tie-break
        self.assertEqual([v["eventId"] for v in conv(legs)],
                         ["A", "B"])  # unconvicted fallback
        self.assertEqual([v["eventId"] for v in calp(legs)],
                         ["B", "A"])  # c_hat, never the score
        _set_flag(FLAG7, True)
        try:
            self.assertEqual([v["eventId"] for v in edge(legs)],
                             ["B", "A"])  # raw_prob tie-break
            self.assertEqual([v["eventId"] for v in conv(legs)],
                             ["B", "A"])
            self.assertEqual([v["eventId"] for v in calp(legs)],
                             ["B", "A"])
            # Perturbing the combined score moves nothing under ON.
            for v in legs:
                v["combined_score"] = 50.0
            self.assertEqual([v["eventId"] for v in edge(legs)],
                             ["B", "A"])
            self.assertEqual([v["eventId"] for v in conv(legs)],
                             ["B", "A"])
            self.assertEqual([v["eventId"] for v in calp(legs)],
                             ["B", "A"])
        finally:
            _set_flag(FLAG7, False)


class FeelingLuckyTests(unittest.TestCase):
    """Proof (c), Feeling Lucky: the combined-score >= 60 gate and
    the combined-score rank tie-break are decisions by the score,
    so both go away with the flag ON and stay with it OFF."""

    def setUp(self):
        self._saved = os.environ.pop(FLAG7, None)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG7, None)
        else:
            os.environ[FLAG7] = self._saved

    def _leg(self, home, combined, edge=8.0, conf=70):
        return {"verdict": "SELECTION", "home": home, "away": "B",
                "league": "Test League", "market": "Over 2.5",
                "outcome": "Yes", "market_family": "totals",
                "odds": 1.9, "value_edge": edge, "confidence": conf,
                "combined_score": combined,
                "kickoff_wat": "2026-12-10T20:00:00+00:00",
                "goal_verifier": {
                    "action": "KEEP",
                    "evidence_audit": {"verdict": "SUPPORTED"}}}

    def test_gate_removed_with_flag_on(self):
        cfg = {"global": {"eligibility": {}}}
        as_of = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        legs = [self._leg("Low", 59.0), self._leg("High", 61.0)]
        _set_flag(FLAG7, False)
        off_legs, off_ex = fl.select_legs(legs, cfg, as_of)
        self.assertEqual([v["home"] for v in off_legs], ["High"])
        self.assertEqual(off_ex.get("combined_below_60"), 1)
        _set_flag(FLAG7, True)
        on_legs, on_ex = fl.select_legs(legs, cfg, as_of)
        self.assertEqual([v["home"] for v in on_legs], ["Low", "High"])
        self.assertNotIn("combined_below_60", on_ex)

    def test_tiebreak_removed_with_flag_on(self):
        # Equal edge and confidence, both past the gate: flag OFF
        # ranks the higher combined score first; flag ON keeps board
        # order (stable sort).
        cfg = {"global": {"eligibility": {}}}
        as_of = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        legs = [self._leg("First", 61.0), self._leg("Second", 90.0)]
        _set_flag(FLAG7, False)
        off_legs, _ = fl.select_legs(legs, cfg, as_of)
        self.assertEqual([v["home"] for v in off_legs],
                         ["Second", "First"])
        _set_flag(FLAG7, True)
        on_legs, _ = fl.select_legs(legs, cfg, as_of)
        self.assertEqual([v["home"] for v in on_legs],
                         ["First", "Second"])

    def test_merge_correction_reads_single_home(self):
        # merge_main.py's correction pass must recompute from
        # combined_weights(), never a hardcoded weight tuple — a
        # hardcoded copy would "correct" a flag-ON board back to
        # flag-OFF weights. The access is a defensive getattr
        # (the staged layout resolves goat_scoring from the live
        # dir, whose pre-Phase-7 module has no combined_weights).
        with open(os.path.join(PARENT, "merge_main.py")) as f:
            text = f.read()
        self.assertIn("getattr(_gs, \"combined_weights\", None)", text)
        self.assertNotIn("0.40 * float(bd.get('edge'", text)


class ValidatorR22Tests(unittest.TestCase):
    """Proof (a): a board scored under the new weights passes R22,
    and the same board fails it under the old weights."""

    def _board(self, combined):
        bd = {"edge": 50, "confidence": 60, "data": 80,
              "lowvar": 85, "news": 70}
        vs = []
        for i, (home, away) in enumerate((("A", "B"), ("C", "D"))):
            vs.append({"eventId": "sr:match:90000000%d" % i,
                       "home": home, "away": away,
                       "market": "Over 2.5", "outcome": "Yes",
                       "verdict": "SELECTION",
                       "score_breakdown": dict(bd),
                       "combined_score": combined})
        return {"verdicts": vs}

    def _run_validator(self, board, phase7):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "verdicts.json")
            with open(path, "w") as f:
                json.dump(board, f)
            env = dict(os.environ)
            if phase7:
                env[FLAG7] = "1"
            else:
                env.pop(FLAG7, None)
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(PARENT, "validate_board.py"), path],
                capture_output=True, text=True, env=env, timeout=120)
            return proc.stdout + proc.stderr

    def test_r22_passes_under_new_weights(self):
        # ON weights: 0.40*50 + 0.20*60 + 0.15*80 + 0.00*85 +
        # 0.10*70 = 51.0.
        out = self._run_validator(self._board(51.0), phase7=True)
        r22 = [ln for ln in out.splitlines() if "R22 " in ln]
        self.assertEqual(r22, [], out)

    def test_r22_fails_under_old_weights(self):
        # The same board under OFF weights recomputes to 63.75 —
        # 12.75 away, so both verdicts fail R22.
        out = self._run_validator(self._board(51.0), phase7=False)
        r22 = [ln for ln in out.splitlines() if "R22 " in ln]
        self.assertEqual(len(r22), 2, out)


class DocTests(unittest.TestCase):
    """Proof (d): the three corrected places state the new weights
    and not the old ones. The needles are built by concatenation so
    this file itself contains no live 30/30 statement."""

    def _old(self):
        return "".join(["0", ".30", " × Edge + 0", ".30",
                        " × Confidence"])

    def _new(self):
        return "".join(["0", ".40", " × Edge + 0", ".20",
                        " × Confidence + 0", ".15", " × Data + 0",
                        ".00", " × LowVar + 0", ".10", " × News"])

    def test_three_places_corrected(self):
        here = os.path.dirname(os.path.abspath(__file__))
        parent = os.path.dirname(here)  # files/
        root = os.path.dirname(parent)  # repo root
        # The formula literal lives in the two docs; the validator
        # reads the weights from the single home instead of
        # restating them (see test_validator_reads_single_home_weights
        # and the R22 tests). All three must carry no old formula.
        docs = [
            os.path.join(parent, "family_scores_method.md"),
            os.path.join(root, "docs", "plans",
                         "daily-oracle-plan-final-2026-12-01.md"),
        ]
        for path in docs:
            with open(path) as f:
                text = f.read()
            self.assertIn(self._new(), text, path)
            self.assertNotIn(self._old(), text, path)
        with open(os.path.join(parent, "validate_board.py")) as f:
            text = f.read()
        self.assertNotIn(self._old(), text)

    def test_validator_reads_single_home_weights(self):
        # R22 must recompute from _r22_weights (the single home),
        # never a hardcoded weight tuple.
        with open(os.path.join(PARENT, "validate_board.py")) as f:
            text = f.read()
        self.assertIn("w_e, w_c, w_d, w_l, w_n = r22_weights", text)
        self.assertNotIn("0.40 * bd.get(\"edge\", 0)", text)


if __name__ == "__main__":
    unittest.main()
