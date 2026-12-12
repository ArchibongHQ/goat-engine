"""Phase 3 (story-first rebuild, 10 Dec 2026) — edge gate + fall-through.

Gate: calibrated edge strictly > 0 across all acquired markets (Q2).
The story picks from the survivors; when the first story-aligned
market fails the gate the selector re-analyzes the surviving pool and
tries the next market, then the next story in story order; a fixture
is No bet only when no story-aligned market passes, with the reason
"no story-aligned market with positive edge". No odds floor or
ceiling. The raw-probability >= 50% floor is NOT removed here — that
is Phase 7's job.

Flag: GOAT_PHASE3_EDGE_GATE, default OFF. Every test below runs in
both flag states where the behaviour must differ, and asserts the
flag-OFF behaviour is identical to the pre-Phase-3 code.

Run:  python3 -m unittest tests.test_phase3_edge_gate -v   (from files/)
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import goat_scoring as gs
import goat_merge as gm


def _cand(market, outcome, edge, raw_prob=60.0, eligible=True):
    """One decide_pick candidate: edge is the CALIBRATED edge."""
    return {"market": market, "outcome": outcome, "edge": edge,
            "raw_prob": raw_prob, "eligible": eligible,
            "label": "%s %s" % (market, outcome), "ref": None}


def _verdict(market, outcome, story_markets=None):
    """A1 handoff dict (market/outcome only, as the batch loaders
    carry it), optionally with the Phase 3 story_markets list."""
    v = {"market": market, "outcome": outcome}
    if story_markets is not None:
        v["story_markets"] = story_markets
    return v


class Phase3FlagTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        else:
            os.environ["GOAT_PHASE3_EDGE_GATE"] = self._saved

    def test_flag_default_off(self):
        self.assertFalse(gs.phase3_edge_gate())

    def test_flag_on_values(self):
        for val in ("1", "true", "yes", "TRUE", "Yes"):
            os.environ["GOAT_PHASE3_EDGE_GATE"] = val
            self.assertTrue(gs.phase3_edge_gate(), val)

    def test_flag_off_values(self):
        for val in ("0", "false", "no", ""):
            os.environ["GOAT_PHASE3_EDGE_GATE"] = val
            self.assertFalse(gs.phase3_edge_gate(), val)

    def test_edge_gate_threshold_is_zero(self):
        self.assertEqual(gs.PHASE3_EDGE_GATE_THRESHOLD, 0.0)

    def test_edge_gate_passes_strictly_above_zero(self):
        self.assertTrue(gs.edge_gate_passes(0.1))
        self.assertTrue(gs.edge_gate_passes(20.0))
        self.assertFalse(gs.edge_gate_passes(0.0))
        self.assertFalse(gs.edge_gate_passes(-0.1))
        self.assertFalse(gs.edge_gate_passes(-20.0))


class NoBetCodeTests(unittest.TestCase):
    def test_no_positive_edge_is_a_valid_r21_code(self):
        from validate_board import NO_BET_CODES
        self.assertIn("no_positive_edge", NO_BET_CODES)
        # The pre-existing codes are untouched.
        for code in ("kicked_off", "buffer", "no_markets", "srl",
                     "data_void"):
            self.assertIn(code, NO_BET_CODES)


class StoryMarketsTests(unittest.TestCase):
    def _leg(self, story, market, line=None, combined=50.0,
             eligible=True, outcome=None, team=None, **extra):
        leg = {"story": story, "market": market, "line": line,
               "score": {"combined": combined},
               "eligible": eligible, "final_p": 0.6, "odds": 1.80}
        if outcome is not None:
            leg["outcome"] = outcome
        if team is not None:
            leg["team"] = team
        leg.update(extra)
        return leg

    def _verdict(self, order, legs, selection):
        return {"arbitration_order": order, "legs": legs,
                "selection": selection, "eventId": "sr:match:1",
                "story_scores": {}, "central": {}}

    def test_order_is_arbitration_order_best_leg_per_story_first(self):
        import story_selector as ss
        legs = [
            self._leg("BTTS", "BTTS", combined=80.0),
            self._leg("GOALS", "Over/Under", line=2.5, combined=70.0),
            self._leg("GOALS", "Over/Under", line=3.5, combined=60.0),
        ]
        got = ss._story_markets_for_verdict(
            self._verdict(["GOALS", "BTTS"], legs, legs[1]))
        # Story order wins over combined score: GOALS (70, then 60)
        # comes before BTTS (80).
        self.assertEqual(
            [(e["story"], e["market"], e["outcome"]) for e in got],
            [("GOALS", "Over/Under", "Over 2.5"),
             ("GOALS", "Over/Under", "Over 3.5"),
             ("BTTS", "GG/NG", "Yes")])

    def test_ineligible_and_unmappable_legs_are_skipped(self):
        import story_selector as ss
        legs = [
            self._leg("GOALS", "Over/Under", line=2.5, combined=70.0),
            self._leg("GOALS", "Over/Under", line=1.5, combined=65.0,
                      eligible=False),
            # 1X2 with no team -> no derivable outcome -> skipped.
            self._leg("RESULT_TOTALS", "1X2", combined=60.0),
            self._leg("RESULT_TOTALS", "1X2", combined=55.0,
                      team="home"),
        ]
        got = ss._story_markets_for_verdict(
            self._verdict(["GOALS", "RESULT_TOTALS"], legs, legs[0]))
        self.assertEqual(
            [(e["story"], e["market"], e["outcome"]) for e in got],
            [("GOALS", "Over/Under", "Over 2.5"),
             ("RESULT_TOTALS", "1X2", "Home")])

    def test_v_l1_excluded_leg_is_not_a_fallthrough_target(self):
        import story_selector as ss
        legs = [
            self._leg("GOALS", "Over/Under", line=2.5, combined=70.0),
            # Line one rung below the distance line with no
            # step-down reason: Step 8 excludes it, so the
            # fall-through must not resurrect it.
            self._leg("GOALS", "Over/Under", line=1.5, combined=68.0,
                      line_distance=2.5, line_selected=1.5),
        ]
        got = ss._story_markets_for_verdict(
            self._verdict(["GOALS"], legs, legs[0]))
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["outcome"], "Over 2.5")

    def test_empty_verdict_gives_empty_list(self):
        import story_selector as ss
        self.assertEqual(ss._story_markets_for_verdict({}), [])
        self.assertEqual(
            ss._story_markets_for_verdict(
                {"arbitration_order": [], "legs": []}), [])

    def test_emit_carries_story_markets(self):
        import story_selector as ss
        legs = [
            self._leg("GOALS", "Over/Under", line=2.5, combined=70.0),
            self._leg("BTTS", "BTTS", combined=65.0),
        ]
        handoff = ss.emit_story_verdict(
            self._verdict(["GOALS", "BTTS"], legs, legs[0]))
        self.assertEqual(handoff["market"], "Over/Under")
        self.assertEqual(handoff["outcome"], "Over 2.5")
        self.assertEqual(
            [(e["story"], e["market"], e["outcome"])
             for e in handoff["story_markets"]],
            [("GOALS", "Over/Under", "Over 2.5"),
             ("BTTS", "GG/NG", "Yes")])

    def test_emit_no_bet_carries_empty_story_markets(self):
        import story_selector as ss
        handoff = ss.emit_story_verdict(
            {"no_bet": True, "no_bet_reason_code": "data_void",
             "eventId": "sr:match:1"})
        self.assertEqual(handoff["story_markets"], [])
        self.assertIsNone(handoff["market"])


class DecidePickGatedTests(unittest.TestCase):
    """decide_pick with GOAT_PHASE3_EDGE_GATE ON (and the flag-OFF
    behaviour pinned alongside, so a regression in the old path is
    caught here too)."""

    def setUp(self):
        self._saved3 = os.environ.get("GOAT_PHASE3_EDGE_GATE")
        self._saved2 = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"
        os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)

    def tearDown(self):
        if self._saved3 is None:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        else:
            os.environ["GOAT_PHASE3_EDGE_GATE"] = self._saved3
        if self._saved2 is None:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
        else:
            os.environ["GOAT_PHASE2_STORY_FIRST"] = self._saved2

    def _gate_off(self):
        os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)

    def test_gate_positive_edge_ships(self):
        cands = [_cand("1X2", "Home", 5.0),
                 _cand("Over/Under", "Over 2.5", -2.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])
        self.assertEqual(d["final_edge"], 5.0)
        self.assertEqual(d["gated_pool_size"], 1)
        self.assertIsNone(d["no_bet_reason_code"])

    def test_gate_negative_edge_never_ships(self):
        cands = [_cand("1X2", "Home", -2.0),
                 _cand("Over/Under", "Over 2.5", -5.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIsNone(d["pick"])
        self.assertIn("no story-aligned market with positive edge",
                      d["reason"])
        self.assertEqual(d["no_bet_reason_code"], "no_positive_edge")
        self.assertFalse(d["fallback_used"])
        self.assertEqual(d["gated_pool_size"], 0)

    def test_flag_off_negative_edge_still_ships(self):
        # The old behaviour, pinned: with the flag OFF the max-EDGE
        # pick ships even when its calibrated edge is negative.
        self._gate_off()
        cands = [_cand("1X2", "Home", -2.0),
                 _cand("Over/Under", "Over 2.5", -5.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])
        self.assertNotIn("story_fallthrough", d)
        self.assertNotIn("gated_pool_size", d)

    def test_fallthrough_same_story_next_line(self):
        cands = [_cand("Over/Under", "Over 2.5", -3.0),
                 _cand("Over/Under", "Over 3.5", 4.0),
                 _cand("1X2", "Home", 9.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"},
              {"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 3.5"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        self.assertIs(d["pick"], cands[1])
        self.assertTrue(d["story_applied"])
        self.assertTrue(d["story_candidate_found"])
        self.assertFalse(d["story_disagrees"])
        self.assertEqual(d["story_market_used"]["outcome"], "Over 3.5")
        self.assertEqual(len(d["story_fallthrough"]), 2)
        self.assertFalse(d["story_fallthrough"][0]["matched"])
        self.assertIn("edge -3.0", d["story_fallthrough"][0]["reason"])
        self.assertTrue(d["story_fallthrough"][1]["matched"])
        self.assertEqual(d["story_fallthrough"][1]["edge"], 4.0)

    def test_fallthrough_next_story(self):
        cands = [_cand("Over/Under", "Over 2.5", -1.0),
                 _cand("GG/NG", "Yes", 6.0),
                 _cand("1X2", "Home", 8.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"},
              {"story": "BTTS", "market": "GG/NG", "outcome": "Yes"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        self.assertIs(d["pick"], cands[1])
        self.assertEqual(d["story_market_used"]["story"], "BTTS")
        # A pick from a later story is NOT a disagreement with the
        # story order that produced it.
        self.assertFalse(d["story_disagrees"])
        self.assertEqual(len(d["story_fallthrough"]), 2)
        self.assertIn("edge -1.0", d["story_fallthrough"][0]["reason"])

    def test_no_story_market_gated_no_pick_ships_f325(self):
        cands = [_cand("1X2", "Home", 7.0),
                 _cand("Double Chance", "Home or Draw", 3.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        # F-331 story gate: non-story max-EDGE pick does not ship.
        self.assertIsNone(d["pick"])
        self.assertEqual(d["no_bet_reason_code"], "story_value_conflict")
        self.assertFalse(d["story_candidate_found"])
        self.assertEqual(d["story_fallthrough"][0]["reason"],
                         "no eligible candidate for this market")
        # Genuine disagreement, truthful: story market had no value
        # and no non-story pick may stand in its place (F-331).
        self.assertTrue(d["story_disagrees"])

    def test_no_bet_when_nothing_passes(self):
        cands = [_cand("Over/Under", "Over 2.5", -1.0),
                 _cand("GG/NG", "Yes", 0.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"},
              {"story": "BTTS", "market": "GG/NG", "outcome": "Yes"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        self.assertIsNone(d["pick"])
        self.assertIn("no story-aligned market with positive edge",
                      d["reason"])
        self.assertEqual(d["no_bet_reason_code"], "no_positive_edge")
        # Edge exactly 0.0 does NOT clear the gate (strictly > 0).
        self.assertEqual(d["gated_pool_size"], 0)

    def test_tiny_positive_edge_ships_no_floor(self):
        # No odds floor, no minimum edge beyond > 0: +0.1 ships.
        cands = [_cand("1X2", "Home", 0.1)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])

    def test_floor_preserved_high_edge_below_50pct_does_not_ship(self):
        # Phase 7 removes the floor, not Phase 3: a +10 edge at
        # raw_prob 40% is ineligible and the rule-21 fallback must
        # NOT rescue it while the flag is ON.
        cands = [_cand("1X2", "Home", 10.0, raw_prob=40.0,
                       eligible=False),
                 _cand("Over/Under", "Over 2.5", -1.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIsNone(d["pick"])
        self.assertEqual(d["no_bet_reason_code"], "no_positive_edge")
        # With one gated eligible candidate, the ineligible +10
        # never wins over it.
        cands.append(_cand("Double Chance", "Home or Draw", 2.0))
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        # F-331: story market 1X2 Home is ineligible; the gated
        # non-story DC pick must not ship in its place.
        self.assertIsNone(d["pick"])
        self.assertEqual(d["no_bet_reason_code"], "story_value_conflict")

    def test_old_verdict_without_story_markets_falls_back_to_top(self):
        cands = [_cand("Over/Under", "Over 2.5", 3.0),
                 _cand("1X2", "Home", 8.0)]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5"))
        self.assertIs(d["pick"], cands[0])
        self.assertEqual(d["story_market_used"]["market"], "Over/Under")
        self.assertEqual(len(d["story_fallthrough"]), 1)

    def test_story_markets_in_order(self):
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"}]
        self.assertEqual(gs._story_markets_in_order(
            _verdict("Over/Under", "Over 2.5", story_markets=sm)), sm)
        self.assertEqual(gs._story_markets_in_order(
            _verdict("Over/Under", "Over 2.5")),
            [{"story": None, "market": "Over/Under",
              "outcome": "Over 2.5"}])
        self.assertEqual(gs._story_markets_in_order(None), [])
        self.assertEqual(gs._story_markets_in_order({}), [])

    def test_btts_alias_still_matches_gg_ng_candidate(self):
        # A story market recorded as "BTTS" matches the engine's
        # "GG/NG" candidate through the F5 alias.
        cands = [_cand("GG/NG", "Yes", 4.0),
                 _cand("1X2", "Home", 9.0)]
        sm = [{"story": "BTTS", "market": "BTTS", "outcome": "Yes"}]
        d = gs.decide_pick(cands, _verdict("BTTS", "Yes",
                                           story_markets=sm))
        self.assertIs(d["pick"], cands[0])
        self.assertFalse(d["story_disagrees"])


class Batch123GateTests(unittest.TestCase):
    """Batches 1-3 gate their pick pool at calibrated edge > 0 when
    the flag is ON. The drivers are pipeline scripts (importing one
    runs the pipeline), so the guarantee is pinned structurally —
    the same pattern the repo uses for driver-level guarantees
    (test_f225_f230_ah_basis) — and functionally by the real-board
    re-derivation in the proof script (scripts/phase3_proof.py),
    which re-runs the exact gate expressions over the recorded
    9/10 Dec candidate snapshots."""

    BATCHES = ("analyse_batch1.py", "analyse_batch2.py",
               "analyse_batch3.py")

    def _src(self, name):
        with open(os.path.join(PARENT, name)) as f:
            return f.read()

    def test_pick_pool_gated_at_value_edge_above_zero(self):
        for name in self.BATCHES:
            src = self._src(name)
            self.assertIn(
                'elig = [c for c in elig\n'
                '                if gs.edge_gate_passes('
                'c["score"]["value_edge"])]',
                src, name)

    def test_rule21_fallback_is_flag_off_only(self):
        for name in self.BATCHES:
            src = self._src(name)
            self.assertIn("elif not gs.phase3_edge_gate():", src, name)
            # No bare `else:` fallback remains on the elig branch.
            self.assertNotIn(
                "    else:\n        # no eligible candidate: fall back",
                src, name)

    def test_pivot_landings_also_clear_the_calibrated_gate(self):
        # The AH +3 reads the RAW edge, which can pass while the
        # calibrated edge is at or below 0 — both pivot landings
        # must carry the calibrated-gate condition under the flag.
        # Three sites per driver: the elig gate and the AH landing
        # (single-line form) plus the alt fallback landing
        # (multi-line form).
        for name in self.BATCHES:
            src = self._src(name)
            self.assertEqual(
                src.count('gs.edge_gate_passes(c["score"]["value_edge"])'),
                2, name)
            self.assertIn("or gs.edge_gate_passes(\n"
                          '                                c["score"]["value_edge"]))]',
                          src, name)

    def test_no_bet_path_uses_the_gate_reason(self):
        for name in self.BATCHES:
            src = self._src(name)
            self.assertIn("_gate_no_bet", src, name)
            self.assertIn('"no_positive_edge"', src, name)


class MergePhase3Tests(unittest.TestCase):
    """apply_story_at_merge with GOAT_PHASE3_EDGE_GATE ON: the swap
    target is decide_pick's gated, fallen-through pick, not the
    top-story candidate. Board builders mirror the Phase 2 tests'
    shapes (batch-4 raw candidates -> normalise_candidates)."""

    def setUp(self):
        self._saved3 = os.environ.get("GOAT_PHASE3_EDGE_GATE")
        self._saved2 = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"
        os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)

    def tearDown(self):
        if self._saved3 is None:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        else:
            os.environ["GOAT_PHASE3_EDGE_GATE"] = self._saved3
        if self._saved2 is None:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
        else:
            os.environ["GOAT_PHASE2_STORY_FIRST"] = self._saved2

    def _raw_cand(self, market, outcome, edge, family,
                  raw_pct=60.0, imp_pct=45.0):
        return {"market": market, "market_name": market,
                "outcome": outcome,
                "label": "%s %s" % (market, outcome),
                "value_edge": edge, "raw_pct": raw_pct,
                "imp_pct": imp_pct, "combined_score": 55.0,
                "conf": 55.0, "raw_edge": edge, "specifier": "",
                "odds": 1.90, "family": family,
                "market_id": "mid-%s-%s" % (market[:4], outcome[:4])}

    def _board(self, fix):
        """fix: [(eid, board(market, outcome, edge),
        story_markets[{story, market, outcome}],
        [(market, outcome, edge, family), ...]), ...]"""
        verdicts, story_by_eid, cand_by_batch = [], {}, {4: {}}
        for eid, board, sm, cands in fix:
            verdicts.append({
                "eventId": eid, "verdict": "SELECTION",
                "market": board[0], "outcome": board[1],
                "value_edge": board[2], "odds": 1.90,
                "market_family": gm._infer_family(board[0], board[1])})
            story_by_eid[eid] = {
                "market": sm[0]["market"], "outcome": sm[0]["outcome"],
                "confidence": 55.0, "findings": [], "disagrees": True,
                "story_markets": sm}
            cand_by_batch[4][eid] = {
                "cands": [self._raw_cand(m, o, e, f)
                          for (m, o, e, f) in cands],
                "model": {"ph": 0.50, "pd": 0.25, "pa": 0.25}}
        return verdicts, story_by_eid, cand_by_batch

    def _run_merge(self, verdicts, story_by_eid, cand_by_batch):
        return gm.apply_story_at_merge(
            verdicts, story_by_eid, cand_by_batch, {},
            decide_pick=gs.decide_pick,
            final_story_flags=gs.final_story_flags, story_status="ok")

    def test_fallthrough_swap_binds_and_releases_the_leg(self):
        fix = [("sr:match:100001", ("1X2", "Home", 9.0),
                [{"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 2.5"},
                 {"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 3.5"}],
                [("1X2", "Home", 9.0, "1x2"),
                 ("Over/Under", "Over 2.5", -3.0, "totals"),
                 ("Over/Under", "Over 3.5", 4.0, "totals")])]
        verdicts, story_by_eid, cand_by_batch = self._board(fix)
        rep = self._run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertTrue(rep["phase3"])
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual(rep["counts"].get("phase3_fallthrough_swaps"), 1)
        v = verdicts[0]
        self.assertEqual((v["market"], v["outcome"]),
                         ("Over/Under", "Over 3.5"))
        # The fall-through pick is NOT a disagreement: the flags
        # agree with the effective story, the audit names the tried
        # markets, story_pick stays the ORIGINAL story selection
        # (Over 2.5, F-338) and the shipped fall-through rides as
        # story_market_used (so _resolve_story releases the leg).
        self.assertFalse(v["story_disagrees"])
        self.assertEqual(v["story_pick"]["outcome"], "Over 2.5")
        self.assertEqual(v["story_market_used"]["outcome"], "Over 3.5")
        self.assertEqual(len(v["story_fallthrough"]), 2)
        self.assertFalse(v["story_fallthrough"][0]["matched"])
        # The downstream gate releases the leg.
        import slip_builder as sb
        self.assertEqual(sb.story_check(v), (True, None))
        self.assertIsNone(gm._resolve_story(v))

    def test_no_gated_story_market_engine_stands(self):
        fix = [("sr:match:100002",
                ("Double Chance", "Home or Draw", 3.0),
                [{"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 2.5"}],
                [("Double Chance", "Home or Draw", 3.0,
                  "double_chance"),
                 ("1X2", "Home", 9.0, "1x2"),
                 ("Over/Under", "Over 2.5", -2.0, "totals")])]
        verdicts, story_by_eid, cand_by_batch = self._board(fix)
        rep = self._run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("swaps"), 0)
        self.assertEqual(rep["counts"].get("story_ineligible"), 1)
        # F-339: story gate converts to honest NO_BET, engine pick
        # no longer stands (F-331 no non-story fallback).
        self.assertEqual(rep["counts"].get("story_gate_no_bet"), 1)
        v = verdicts[0]
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["no_bet_reason_code"], "story_value_conflict")
        self.assertEqual(v["gated_original_pick"]["market"],
                         "Double Chance")
        self.assertTrue(v["story_disagrees"])
        self.assertIn("story gate: no story-aligned market",
                      v["story_resolution_reason"])

    def test_no_gated_pool_no_swap_engine_stands(self):
        fix = [("sr:match:100003", ("1X2", "Home", 9.0),
                [{"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 2.5"}],
                [("1X2", "Home", -1.0, "1x2"),
                 ("Over/Under", "Over 2.5", -2.0, "totals")])]
        verdicts, story_by_eid, cand_by_batch = self._board(fix)
        rep = self._run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("swaps"), 0)
        self.assertEqual(rep["counts"].get("story_ineligible"), 1)
        v = verdicts[0]
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["gated_original_pick"]["market"], "1X2")
        self.assertIn("no story-aligned market with positive edge",
                      v["story_resolution_reason"])

    def test_agreement_no_swap(self):
        fix = [("sr:match:100004", ("Over/Under", "Over 2.5", 5.0),
                [{"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 2.5"}],
                [("Over/Under", "Over 2.5", 5.0, "totals"),
                 ("1X2", "Home", 9.0, "1x2")])]
        verdicts, story_by_eid, cand_by_batch = self._board(fix)
        rep = self._run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("story_agrees_with_board"), 1)
        self.assertEqual(rep["counts"].get("swaps"), 0)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         ("Over/Under", "Over 2.5"))

    def test_flag_off_old_path_no_phase3_swap(self):
        os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        fix = [("sr:match:100001", ("1X2", "Home", 9.0),
                [{"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 2.5"},
                 {"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 3.5"}],
                [("1X2", "Home", 9.0, "1x2"),
                 ("Over/Under", "Over 2.5", -3.0, "totals"),
                 ("Over/Under", "Over 3.5", 4.0, "totals")])]
        verdicts, story_by_eid, cand_by_batch = self._board(fix)
        rep = self._run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertFalse(rep["phase3"])
        self.assertEqual(rep["counts"].get("swaps"), 0)
        self.assertEqual(rep["counts"].get("story_too_far"), 1)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         ("1X2", "Home"))

    def test_both_flags_on_phase3_path_wins(self):
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
        fix = [("sr:match:100001", ("1X2", "Home", 9.0),
                [{"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 2.5"},
                 {"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 3.5"}],
                [("1X2", "Home", 9.0, "1x2"),
                 ("Over/Under", "Over 2.5", -3.0, "totals"),
                 ("Over/Under", "Over 3.5", 4.0, "totals")])]
        verdicts, story_by_eid, cand_by_batch = self._board(fix)
        rep = self._run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertTrue(rep["phase3"])
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual(rep["counts"].get("phase3_fallthrough_swaps"), 1)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         ("Over/Under", "Over 3.5"))


class Batch456EarlyGateTests(unittest.TestCase):
    """Batches 4-6 and the early driver record the gate reason when
    decide_pick returns None under the flag. Same structural pattern
    as Batch123GateTests (the drivers are pipeline scripts)."""

    def _src(self, name):
        with open(os.path.join(PARENT, name)) as f:
            return f.read()

    def test_batch4_no_bet_uses_decision_reason_code(self):
        src = self._src("analyse_batch4.py")
        self.assertIn('decision.get("no_bet_reason_code")', src)
        self.assertIn("no_bet_reason_code=_nb_code", src)

    def test_batch6_no_bet_uses_decision_reason_code(self):
        src = self._src("analyze_batch6.py")
        self.assertIn('decision.get("no_bet_reason_code")', src)
        self.assertIn("'no_bet_reason_code': _nb_code", src)

    def test_batch5_no_bet_uses_decision_reason_code(self):
        src = self._src("build_batch5.py")
        self.assertIn('decision.get("no_bet_reason_code")', src)
        self.assertIn('verdict="NO_BET", no_bet_reason_code=_nb_code',
                      src)

    def test_early_driver_logs_the_gate_reason(self):
        src = self._src("build_early_analysis.py")
        self.assertIn('decision.get("no_bet_reason_code")', src)
        self.assertIn("NO CANDIDATE PRICED for {eid} — recorded as "
                      "NO_BET{_gate_note}", src)

    def test_no_story_input_reason_does_not_claim_a_story(self):
        # The early driver calls decide_pick with no story verdict
        # (F8 gap): the gate still applies, but the reason must not
        # say "story-aligned" — no story was consulted.
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"
        try:
            cands = [_cand("1X2", "Home", -2.0),
                     _cand("Over/Under", "Over 2.5", -5.0)]
            d = gs.decide_pick(cands, None)
        finally:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        self.assertIsNone(d["pick"])
        self.assertIn("no market with positive edge", d["reason"])
        self.assertNotIn("story-aligned", d["reason"])
        self.assertEqual(d["no_bet_reason_code"], "no_positive_edge")


if __name__ == "__main__":
    unittest.main()
