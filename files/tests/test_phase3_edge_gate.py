"""Phase 3 edge gate, superseded by C-plus (F-350/F-351, 12 Dec 2026).

The Phase-3 calibrated-edge gate is removed upstream: every fixture
is analysed, the story selector assigns its first story market at
any edge/confidence, and negative EV/value/confidence become labels
with a ranking penalty downstream — never a No bet, never a
fall-through to a later story market. No bet is only for
kicked-off / no-markets / no-data / SRL. The GOAT_PHASE3_EDGE_GATE
flag no longer changes assignment; both flag states assign alike.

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

    def test_order_is_arbitration_score_not_first_hit(self):
        import story_selector as ss
        legs = [
            self._leg("BTTS", "BTTS", combined=80.0),
            self._leg("GOALS", "Over/Under", line=2.5, combined=70.0),
            self._leg("GOALS", "Over/Under", line=3.5, combined=60.0),
        ]
        got = ss._story_markets_for_verdict(
            self._verdict(["GOALS", "BTTS"], legs, legs[1]))
        # Slice 2 P0: scored arbitration, not first-hit. BTTS (80)
        # outscores GOALS (70, then 60) despite GOALS leading the
        # arbitration order; order bonus only breaks close calls.
        self.assertEqual(
            [(e["story"], e["market"], e["outcome"]) for e in got],
            [("BTTS", "GG/NG", "Yes"),
             ("GOALS", "Over/Under", "Over 2.5"),
             ("GOALS", "Over/Under", "Over 3.5")])
        self.assertTrue(all("arbitration_score" in e for e in got))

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
        # F-351: pool is ungated — both candidates analysed, the
        # story market assigned.
        cands = [_cand("1X2", "Home", 5.0),
                 _cand("Over/Under", "Over 2.5", -2.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])
        self.assertEqual(d["final_edge"], 5.0)
        self.assertEqual(d["gated_pool_size"], 2)
        self.assertIsNone(d["no_bet_reason_code"])

    def test_negative_edge_story_market_still_assigned(self):
        # F-351 C-plus: negative edge labels/penalty-ranks
        # downstream; it never blocks story assignment.
        cands = [_cand("1X2", "Home", -2.0),
                 _cand("Over/Under", "Over 2.5", -5.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])
        self.assertIn("never block assignment", d["reason"])
        self.assertIsNone(d["no_bet_reason_code"])
        self.assertFalse(d["fallback_used"])
        self.assertEqual(d["gated_pool_size"], 2)

    def test_flag_off_negative_edge_still_ships(self):
        # F-351: flag state no longer matters — assignment is
        # identical with the Phase-3 flag off.
        self._gate_off()
        cands = [_cand("1X2", "Home", -2.0),
                 _cand("Over/Under", "Over 2.5", -5.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])
        self.assertEqual(len(d["story_fallthrough"]), 1)  # F-351: all story entries recorded, exact chosen
        self.assertTrue(d["story_fallthrough"][0]["chosen"])
        self.assertEqual(d["gated_pool_size"], 2)

    def test_first_story_line_binds_despite_negative_edge(self):
        cands = [_cand("Over/Under", "Over 2.5", -3.0),
                 _cand("Over/Under", "Over 3.5", 4.0),
                 _cand("1X2", "Home", 9.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"},
              {"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 3.5"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        # F-351: no edge fall-through — the first story line binds
        # at edge -3.0 and is labelled downstream, not skipped for
        # the positive-edge next line or the max-edge 1X2.
        self.assertIs(d["pick"], cands[0])
        self.assertTrue(d["story_applied"])
        self.assertTrue(d["story_candidate_found"])
        self.assertFalse(d["story_disagrees"])
        self.assertEqual(d["story_market_used"]["outcome"], "Over 2.5")
        self.assertEqual(len(d["story_fallthrough"]), 2)  # F-351: all story entries recorded, exact chosen
        self.assertTrue(d["story_fallthrough"][0]["matched"])
        self.assertTrue(d["story_fallthrough"][0]["chosen"])
        self.assertEqual(d["story_fallthrough"][0]["edge"], -3.0)

    def test_first_story_binds_no_next_story_fallthrough(self):
        cands = [_cand("Over/Under", "Over 2.5", -1.0),
                 _cand("GG/NG", "Yes", 6.0),
                 _cand("1X2", "Home", 8.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"},
              {"story": "BTTS", "market": "GG/NG", "outcome": "Yes"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        # F-351: the first story binds at negative edge; the later
        # BTTS story is not fallen through to.
        self.assertIs(d["pick"], cands[0])
        self.assertEqual(d["story_market_used"]["story"], "GOALS")
        self.assertFalse(d["story_disagrees"])
        self.assertEqual(len(d["story_fallthrough"]), 2)  # F-351: all story entries recorded, exact chosen
        self.assertEqual(d["story_fallthrough"][0]["edge"], -1.0)

    def test_no_story_market_priced_best_available_assigned(self):
        cands = [_cand("1X2", "Home", 7.0),
                 _cand("Double Chance", "Home or Draw", 3.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        # F-351 C-plus: story market not priced in acquired
        # markets — best available non-Under market is assigned,
        # truthfully labelled story-unaligned, never No bet.
        self.assertIs(d["pick"], cands[0])
        self.assertIsNone(d["no_bet_reason_code"])
        self.assertTrue(d["fallback_used"])
        self.assertFalse(d["story_candidate_found"])
        self.assertEqual(d["story_fallthrough"][0]["reason"],
                         "story market not priced in acquired markets")
        self.assertTrue(d["story_disagrees"])

    def test_story_binds_when_nothing_has_positive_edge(self):
        cands = [_cand("Over/Under", "Over 2.5", -1.0),
                 _cand("GG/NG", "Yes", 0.0)]
        sm = [{"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"},
              {"story": "BTTS", "market": "GG/NG", "outcome": "Yes"}]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5",
                                           story_markets=sm))
        # F-351: edges -1.0 / 0.0 label downstream; story assigns.
        self.assertIs(d["pick"], cands[0])
        self.assertIn("never block assignment", d["reason"])
        self.assertIsNone(d["no_bet_reason_code"])
        self.assertEqual(d["gated_pool_size"], 2)

    def test_tiny_positive_edge_ships_no_floor(self):
        # No odds floor, no minimum edge beyond > 0: +0.1 ships.
        cands = [_cand("1X2", "Home", 0.1)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])

    def test_below_50pct_story_market_still_assigned(self):
        # F-351 C-plus: confidence/eligibility labels penalty-rank
        # downstream; a below-50% story market is still assigned,
        # with or without other eligible candidates present.
        cands = [_cand("1X2", "Home", 10.0, raw_prob=40.0,
                       eligible=False),
                 _cand("Over/Under", "Over 2.5", -1.0)]
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])
        self.assertIsNone(d["no_bet_reason_code"])
        cands.append(_cand("Double Chance", "Home or Draw", 2.0))
        d = gs.decide_pick(cands, _verdict("1X2", "Home"))
        self.assertIs(d["pick"], cands[0])
        self.assertIsNone(d["no_bet_reason_code"])
        self.assertEqual(d["gated_pool_size"], 3)

    def test_old_verdict_without_story_markets_falls_back_to_top(self):
        cands = [_cand("Over/Under", "Over 2.5", 3.0),
                 _cand("1X2", "Home", 8.0)]
        d = gs.decide_pick(cands, _verdict("Over/Under", "Over 2.5"))
        self.assertIs(d["pick"], cands[0])
        self.assertEqual(d["story_market_used"]["market"], "Over/Under")
        self.assertEqual(len(d["story_fallthrough"]), 1)  # F-351: all story entries recorded, exact chosen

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
    """F-351 C-plus: batches 1-3 have no upstream edge gate. The
    drivers are pipeline scripts (importing one runs the pipeline),
    so the guarantee is pinned structurally — the same pattern the
    repo uses for driver-level guarantees (test_f225_f230_ah_basis).
    Every fixture is analysed; negative edge/EV labels downstream;
    No bet only when no market could be priced (no_markets /
    data_void)."""

    BATCHES = ("analyse_batch1.py", "analyse_batch2.py",
               "analyse_batch3.py")

    def _src(self, name):
        with open(os.path.join(PARENT, name)) as f:
            return f.read()

    def test_pick_pool_not_edge_gated(self):
        for name in self.BATCHES:
            src = self._src(name)
            self.assertIn(
                'elig = [c for c in scored if c["eligible"]]', src, name)
            self.assertIn("no upstream edge gate", src, name)
            self.assertNotIn("edge_gate_passes", src, name)

    def test_rule21_fallback_unconditional(self):
        # Every fixture gets a selection when any candidate is
        # priced: the in-set/scored fallback is not flag-gated.
        for name in self.BATCHES:
            src = self._src(name)
            self.assertNotIn("phase3_edge_gate", src, name)
            self.assertIn("inset = [c for c in scored if c[\"in_set\"]]",
                          src, name)

    def test_pivot_landings_not_edge_gated(self):
        # Under pivots land on the next supported non-Under market
        # without a calibrated-edge condition (F-351: labels rank,
        # never block; Under itself never ships).
        for name in self.BATCHES:
            src = self._src(name)
            self.assertIn("alt = [c for c in scored", src, name)
            self.assertNotIn("edge_gate_passes", src, name)

    def test_no_bet_path_only_no_markets_or_data_void(self):
        for name in self.BATCHES:
            src = self._src(name)
            self.assertNotIn("_gate_no_bet", src, name)
            self.assertNotIn('"no_positive_edge"', src, name)
            self.assertIn('"_nb_code = \"no_markets\""'.strip('"'), src, name)


class MergePhase3Tests(unittest.TestCase):
    """F-351 C-plus apply_story_at_merge: the swap target is the
    story selector's first story market at any edge — no edge
    fall-through, no gated No bet, flag state irrelevant. Board
    builders mirror the Phase 2 tests' shapes (batch-4 raw
    candidates -> normalise_candidates)."""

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

    def test_story_swap_binds_and_releases_the_leg(self):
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
        # F-351: no edge fall-through swap — first story line binds
        # at edge -3.0, labelled downstream.
        self.assertEqual(rep["counts"].get("phase3_fallthrough_swaps"), 0)
        v = verdicts[0]
        self.assertEqual((v["market"], v["outcome"]),
                         ("Over/Under", "Over 2.5"))
        self.assertFalse(v["story_disagrees"])
        self.assertEqual(v["story_pick"]["outcome"], "Over 2.5")
        self.assertEqual(v["story_market_used"]["outcome"], "Over 2.5")
        self.assertEqual(len(v["story_fallthrough"]), 2)  # F-351 recorded entries
        self.assertTrue(v["story_fallthrough"][0]["matched"])
        self.assertTrue(v["story_fallthrough"][0]["chosen"])
        # The downstream gate releases the leg.
        import slip_builder as sb
        self.assertEqual(sb.story_check(v), (True, None))
        self.assertIsNone(gm._resolve_story(v))

    def test_negative_edge_story_market_swaps_in(self):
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
        # F-351: story market at edge -2.0 is assigned over the
        # engine pick; no story-gate No bet.
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual(rep["counts"].get("story_ineligible"), 0)
        self.assertEqual(rep["counts"].get("story_gate_no_bet", 0), 0)
        v = verdicts[0]
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual((v["market"], v["outcome"]),
                         ("Over/Under", "Over 2.5"))
        self.assertFalse(v["story_disagrees"])

    def test_all_negative_pool_story_still_assigns(self):
        fix = [("sr:match:100003", ("1X2", "Home", 9.0),
                [{"story": "GOALS", "market": "Over/Under",
                  "outcome": "Over 2.5"}],
                [("1X2", "Home", -1.0, "1x2"),
                 ("Over/Under", "Over 2.5", -2.0, "totals")])]
        verdicts, story_by_eid, cand_by_batch = self._board(fix)
        rep = self._run_merge(verdicts, story_by_eid, cand_by_batch)
        # F-351: every candidate negative — story market assigned,
        # labelled downstream, never No bet.
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual(rep["counts"].get("story_ineligible"), 0)
        v = verdicts[0]
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual((v["market"], v["outcome"]),
                         ("Over/Under", "Over 2.5"))
        self.assertFalse(v["story_disagrees"])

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

    def test_flag_off_story_still_binds(self):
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
        # F-351: C-plus assignment is unconditional; the Phase-3
        # flag only reports, it does not gate the story swap.
        self.assertFalse(rep["phase3"])
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual(rep["counts"].get("story_too_far"), 0)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         ("Over/Under", "Over 2.5"))

    def test_both_flags_on_story_binds(self):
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
        self.assertEqual(rep["counts"].get("phase3_fallthrough_swaps"), 0)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         ("Over/Under", "Over 2.5"))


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
        # F-351: the early driver calls decide_pick with no story
        # verdict; the best available non-Under market is assigned
        # at any edge, and the reason must not claim a story.
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"
        try:
            cands = [_cand("1X2", "Home", -2.0),
                     _cand("Over/Under", "Over 2.5", -5.0)]
            d = gs.decide_pick(cands, None)
        finally:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        self.assertIs(d["pick"], cands[0])
        self.assertIn("no story input", d["reason"])
        self.assertNotIn("story-aligned", d["reason"])
        self.assertIsNone(d["no_bet_reason_code"])


if __name__ == "__main__":
    unittest.main()
