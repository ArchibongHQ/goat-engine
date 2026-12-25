#!/usr/bin/env python3
"""End-to-end smoke test for the merged regen driver + merged
build_report.py from the run-folder layout (GO condition, review
2 Dec 2026).

Seeds a scratch run dir from the integration proof run (morning board:
184 verdicts, 0 goal_verifier blocks) + the merged build_report.py /
slips_config.json / slip_builder.py (the B6 layout), then drives the
merged regenerate_board.py in dry-run with acquire / enrich / analyse /
story / consensus faked (story + consensus are pre-seeded, as NE14's
tests do) and slips / verify / report executed for real. Confirms:
the driver imports from the run-folder layout, the verify step runs
engine_selfcheck.py with --promote, and the promoted verdicts.json
carries goal_verifier blocks.

Test-change-reason: the board gate and the release gate judge
kickoff and audit completeness at the regeneration time the driver
states, not at the wall clock, and the slip contract excludes every
frozen leg that carries no exact leg audit stamp, no odds age, or a
lower bound value below the clean floor. This frozen board therefore
renders as a watchlist report with slips short or empty, the dry run
books nothing, and the final checklist aborts the regeneration as
undelivered with SystemExit(2). That is the fail-closed behaviour
under test, not a bypass: the test asserts the abort point, the
empty slips, and the artifacts the completed steps produced.

The verify step runs the real Goal Verifier over the 176 bookable
fixtures (six kicked off and two inside the thirty minute buffer
after the 08:47 regen time), and the Arbiter producer step then
builds a card pair for every fixture, so this test takes many
minutes. On 23 Dec 2026 the producer step alone ran past seven
minutes at high CPU with no output in the suite lane, and past a
300 second cap on this frozen board, because every card lookup
re-verifies the whole bucket packet. Each real step now runs under
the named run_step bound in regenerate_board.py, thirty minutes
for one step by default, so a hung step fails by name instead of
holding the suite and the regeneration without a word. The bound
does not shorten or skip any step in this test.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from ci_skip import require_path_or_skip
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROOF = "/home/hatch/workspace/scratch/neural-engine/integration/proof-run"
BOARD_PROOF = "/home/hatch/workspace/scratch/neural-engine/integration/board-proof"
SCRATCH = os.environ.get(
    "NE15_SCRATCH",
    "/home/hatch/workspace/scratch/neural-engine/ne15-landing-merge/test-tmp")
# Guard BEFORE the makedirs below: importing this module must not
# create scratch dirs on a machine without the fixtures. The CI mimic
# hides the fixture roots by bind-mounting an empty dir over them; a
# makedirs here would write into that mount and un-hide the root.
require_path_or_skip(PROOF, BOARD_PROOF)

os.makedirs(SCRATCH, exist_ok=True)
sys.path.insert(0, STAGE)

import regenerate_board as rb  # noqa: E402
import stage_run_chain  # noqa: E402


def _stage_chain_files(run_dir):
    # Test-change-reason: the staged layout must carry the same
    # support set the production staging chain copies into a run
    # folder. Copying that exact set keeps this proof aligned
    # with production staging instead of chasing each new import
    # in the report builder one module at a time.
    for name in stage_run_chain.STAGE_FILES:
        shutil.copy(os.path.join(STAGE, name),
                    os.path.join(run_dir, name))

REGEN_TIME = "2026-12-02 08:47:00+01:00"
REAL_STEPS = ("slips", "verify", "arbiter", "report", "book",
              "checklist")

# Test-change-reason: this frozen-board replay pins flag-OFF numbers
# (the canonical suite configuration; run_tests.py strips rollout
# flags and flag-ON behaviour is covered by tests that pin their flag
# internally). Ambient GOAT_PHASE* exports changed the verify step
# and aborted the replay early, so both tests run hermetically.
ROLLOUT_FLAGS = ("GOAT_PHASE1_NEW_FAMILIES", "GOAT_PHASE2_STORY_FIRST",
                 "GOAT_PHASE3_EDGE_GATE",
                 "GOAT_PHASE4_PRICE_BLIND_RANKING",
                 "GOAT_PHASE5_VERIFIER_FOLDIN",
                 "GOAT_D42_NON_SENIOR_EXCLUSION", "GOAT_PHASE7_OBJECTIVE",
                 "GOAT_BATCHC_CORNERS_NB")


def _flags_off_env():
    return {k: v for k, v in os.environ.items()
            if k not in ROLLOUT_FLAGS}


class TestRegenEndToEnd(unittest.TestCase):
    def test_dry_run_promotes_verifies_reports_and_records(self):
        run_dir = tempfile.mkdtemp(prefix="ne15-e2e-", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        for name in ("verdicts.json", "events.json", "enrichment_v2.json",
                     "story_verdicts.json", "consensus_2026-12-02.json",
                     "msport_comparison.json", "slips.json"):
            shutil.copy(os.path.join(PROOF, name),
                        os.path.join(run_dir, name))
        # B6 layout: the merged report + config + the builder it imports.
        # NE31: slip_builder imports goal_verifier_story (NE25), which
        # imports goat_verifier_rederive, which imports
        # goat_verifier_market_model — all three must be staged with it
        # or the staged build_report.py dies on ModuleNotFoundError.
        # Tier 1 (C2/C5, 4 Dec 2026): slip_builder imports
        # tier1_ratings / tier1_stakes beside itself and loads
        # league_base_rates.json from the same dir — all three must be
        # staged with it or _TIER1_RATINGS is None and three_odds
        # builds empty (the slip is then absent from slips.json).
        # tier1_ratings itself imports goat_scoring, goat_pricing and
        # model_core — they must be staged too, or the staged
        # tier1_ratings dies on ImportError and Tier 1 is silently
        # unavailable: the report rebuild then builds three_odds
        # empty while the booker (which puts the files dir on
        # sys.path) rebuilds it with 5 legs and refuses to book
        # (F-269, 9 Dec 2026 — the staged layout must be
        # self-contained, never depend on the launching shell's
        # PYTHONPATH). D-26 (10 Dec 2026): model_core now imports
        # xg_provenance (E9 provenance weighting) at module level,
        # so xg_provenance.py must be staged too — it is stdlib-only
        # (imports os only), so it closes the chain with no further
        # links. Without it the same F-269 failure returns:
        # tier1_ratings dies on ModuleNotFoundError, Tier 1 builds
        # empty, the report rebuild yields 3 slips and the book step
        # refuses the md5 mismatch.
        # Phase 5: goal_verifier_story / goat_verifier_rederive /
        # goat_verifier_market_model moved into engine/; stage them
        # under run_dir/engine/ (with its __init__.py) so the staged
        # layout stays self-contained.
        _engine_dir = os.path.join(run_dir, "engine")
        os.makedirs(_engine_dir, exist_ok=True)
        shutil.copy(os.path.join(STAGE, "engine", "__init__.py"),
                    os.path.join(_engine_dir, "__init__.py"))
        for name in ("goal_verifier_story.py",
                     "goat_verifier_rederive.py",
                     "goat_verifier_market_model.py"):
            shutil.copy(os.path.join(STAGE, "engine", name),
                        os.path.join(_engine_dir, name))
        # slip_builder imports market_register (GG-No ban) beside
        # itself; stage it too or the staged build_report.py dies on
        # ModuleNotFoundError at the slips step and the driver never
        # reaches story/consensus/verify.
        # Test-change-reason: DS19 made three imports mandatory and
        # fail-loud (one_engine in slip_builder, board_presentation
        # and release_gates in build_report, the last reading
        # gate_config.json beside itself); stage all four or the
        # staged layout dies on ModuleNotFoundError at the slips step.
        for name in ("build_report.py", "slips_config.json",
                     "slip_builder.py", "market_register.py",
                     "one_engine.py", "board_presentation.py",
                     "release_gates.py", "gate_config.json",
                     "slip_contract.py",
                     # Test-change-reason: slip_contract imports
                     # leg_parity beside itself and fails closed
                     # with gate unavailable on every leg when it
                     # is absent, which emptied every slip in this
                     # staged layout. Stage it, as the gate module
                     # manifest already requires for run folders.
                     "leg_parity.py",
                     "tier1_ratings.py", "tier1_stakes.py",
                     "goat_scoring.py", "goat_pricing.py",
                     "model_core.py", "xg_provenance.py",
                     "booking_links.py", "p2_joint_xg.py",
                     "tomorrow_close.py",
                     "league_base_rates.json", "three_odds_enhanced.py",
                     # Test-change-reason: slip_builder imports
                     # three_odds_optimizer beside itself since
                     # the 20 Dec 2026 hit-rate optimizer; stage
                     # it or the slips step dies on
                     # ModuleNotFoundError in this layout.
                     "three_odds_optimizer.py",
                     # Test-change-reason: build_report imports the
                     # gate measurement registry, which imports the
                     # promotion bars loader and its registry file.
                     # Stage the closure or the staged report dies
                     # on import before the story stage.
                     "gate_measurement_registry.py",
                     "promotion_bars.py", "promotion_bars.json"):
            shutil.copy(os.path.join(STAGE, name),
                        os.path.join(run_dir, name))
        _stage_chain_files(run_dir)
        calls = []
        real_run_step = rb.run_step

        def fake_run_step(name, cmd, run_dir_arg, env_extra=None):
            calls.append((name, list(cmd)))
            if any(name.startswith(p) for p in REAL_STEPS):
                return real_run_step(name, cmd, run_dir_arg, env_extra)
            return mock.Mock()

        regen_dir = os.path.join(run_dir, "regen_v2")
        argv = ["--run-dir", run_dir, "--config",
                os.path.join(run_dir, "slips_config.json"),
                "--regen-time", REGEN_TIME, "--skip-suite-check",
                "--regen-dir", regen_dir]
        old_live_files = rb.LIVE_FILES
        rb.LIVE_FILES = STAGE  # staged modules for verify/checklist
        try:
            with mock.patch.dict(os.environ, _flags_off_env(),
                                 clear=True), \
                    mock.patch.object(rb, "run_step",
                                      side_effect=fake_run_step):
                with self.assertRaises(SystemExit) as caught:
                    rb.main(argv)
        finally:
            rb.LIVE_FILES = old_live_files
        # Test-change-reason: merged main added the slim projection
        # and the 400 MB preflight to the regeneration chain, so
        # those stages are pinned in the ordered list. The board
        # gate and the release gate now judge kickoff and audit
        # completeness at the regeneration time the driver states,
        # not at the wall clock. Judging this frozen board at the
        # wall clock stripped every selection as already kicked
        # off and emptied the pool lists. Judged at its stated
        # regeneration time, the selections and pool lists survive,
        # the slip contract still excludes every frozen leg for the
        # reasons in the module note, and the final checklist
        # aborts the regeneration as undelivered. The full ordered
        # stage list is pinned at the same strength.
        self.assertEqual(caught.exception.code, 2)
        self.assertEqual(
            [n for n, _ in calls],
            ["acquire", "enrich", "analyse",
             "slips (rebuild slips.json from the new builder)",
             "slim (events_story.json)",
             "preflight-story (400 MB gate)",
             "story (story engine --live)", "consensus",
             # Test-change-reason: lane 195 merged the
             # pre-verify selection odds refresh and slip
             # rebuild before the self-check, so preliminary
             # prices never meet a fresher comparator
             # snapshot. The ordered list pins that stage at
             # the same strength.
             "odds refresh (pre-verify selections)",
             "slips (rebuild slips.json from the new builder)",
             "verify (engine self-check)"]
             # Test-change-reason: the release gate fails this
             # frozen board closed at the report step on board
             # completeness only. Freshness and threshold legs
             # pass because no leg reaches a slip, as asserted
             # below with the reason. Arbiter promotion passes
             # because the driver runs the producer before the
             # final slip rebuild. Booking and the final
             # checklist never run. That is the fail closed
             # behaviour under test, asserted exactly below.
             )
        # The verify step ran engine_selfcheck.py WITH --promote.
        verify_cmd = [cmd for name, cmd in calls
                      if name.startswith("verify")][0]
        self.assertIn("engine_selfcheck.py", " ".join(verify_cmd))
        self.assertIn("--promote", verify_cmd)
        # The promoted verdicts.json carries goal_verifier blocks on all
        # 176 bookable fixtures (six kicked off and two inside
        # the thirty minute buffer after regen time),
        # with the post-NE32 numbers: 1 swap / 35 KEEP_LABELLED.
        # (D2 re-pin, 3 Dec 2026, Peter-approved Option A: 39 -> 36.
        # The 3 legs that lose their VERIFIER_FLAG label are the 2 Dec
        # batch-5 defect-13 AH legs — sr:match:72221446, sr:match:72221450,
        # sr:match:76626808 — whose recorded edges are the buggy batch-5
        # values; under the D2 fix AH raw_edge IS the rule-25 EV, so the
        # EDGE_SIGN_FLIP check no longer applies to AH and the legs move
        # NOT_SUPPORTED -> WEAKLY_SUPPORTED, still mismatch-flagged.)
        # (Fix 2 re-pin, 3 Dec 2026, AH landing, Peter-approved: 36 -> 35.
        # Zed FC v Wadi Degla, sr:match:73658434, AH Home +1.0 — the only
        # whole-line AH leg on this board — audits WEAKLY_SUPPORTED instead
        # of NOT_SUPPORTED once recompute_ah returns p_cover (delta 10.9 ->
        # 0.1), so clause (A) no longer fires and the leg is KEEP, not
        # KEEP_LABELLED.)
        # NE32 replaced the edge-gain swap rule with pure win
        # probability (ĉ-gain > 2pts), so the 9 NE31 swaps are all
        # gone — each was a long-odds BTTS target whose ĉ is far below
        # the selected market's ĉ — and the single swap is the leg P1
        # reverted under NE31, sr:match:76942650 (Over 3.5 @1.26 →
        # 1X2 Home @1.02, ĉ-gain +16.4). Labels rise 21 → 39 because
        # the ĉ-based (A-story) fires more often. (NE28 had 0 swaps /
        # 30 labels; NE31 had 9 swaps / 21 labels.)
        # D2 power re-pin (6 Dec 2026, Peter-approved Option A):
        # swaps 1 -> 2, KEEP_LABELLED 35 -> 34 (same four legs as
        # the ne5 full-board re-pin). sr:match:76512772 (Sporting
        # CP) flips KEEP_LABELLED -> SWAP (its 1X2 Home @1.15 target
        # now audits SUPPORTED, delta 8.9 -> 1.9) and
        # sr:match:77398818 (2nd Half Total) flips KEEP_LABELLED ->
        # SWAP (target now SUPPORTED, recomputed 63.2 -> 81.1),
        # while sr:match:76942650 (Manila Digger, the NE32 single
        # swap) flips SWAP -> KEEP_LABELLED (its 1X2 Home @1.02
        # target now audits NOT_SUPPORTED, delta 3.9 -> 11.6).
        # sr:match:73160512 flips MISMATCH -> AGREE (D6 ev_mm
        # clears the -3.0% floor under power). The M1 leg
        # (sr:match:72221448) stays KEEP_LABELLED.
        # F7 re-pin (9 Dec 2026, fitted map live — measured by running
        # the regen on this board, three runs agreeing): swaps 2 -> 0,
        # KEEP_LABELLED 34 -> 53. The fitted map's smaller (at 70%+
        # negative) discounts raise every ĉ, so more story/audit
        # triggers fire — and both interim swaps are blocked at the
        # target-audit gate (76512772 and 77398818 audit
        # WEAKLY_SUPPORTED; the audit's confidence-formula check still
        # uses its own interim BAND_DISCOUNTS table,
        # goal_verifier_evidence.py:192, owed as F-270 — the outcome
        # is fail-closed). The M1 leg (sr:match:72221448) stays
        # KEEP_LABELLED.
        # F-270 re-pin (9 Dec 2026, audit table fixed — _band_discount
        # now delegates to goat_scoring.band_gap, live run
        # ne15-e2e-nsp7o68y): swaps 0 -> 4, KEEP_LABELLED 53 -> 49.
        # The 4 swaps are 76512772, 73842754, 74289560 and 77398818
        # (same four as the ne5 full-board re-pin). The M1 leg
        # (sr:match:72221448) stays KEEP_LABELLED.
        # Event-threading re-pin (11 Dec 2026): swaps 4 -> 5,
        # KEEP_LABELLED 49 -> 51 — same three Goal Bounds legs as
        # the ne5 full-board re-pin (68380682 swaps to 1X2 - 2UP
        # Away @1.17; 72045848 and 73753210 ship labelled after
        # their proposed targets audit NOT_SUPPORTED), because the
        # audit now re-derives Goal Bounds off the book exact-total
        # partition instead of Poisson.
        # Bookable-buffer re-pin (23 Dec 2026): KEEP_LABELLED
        # 51 -> 50. The thirty minute cutoff removes two 09:00
        # fixtures before verify, and one carried a labelled
        # action. Swaps stay five. Measured by the full end to
        # end run with the Arbiter producer step in the chain.
        with open(os.path.join(run_dir, "verdicts.json"),
                  encoding="utf-8") as fh:
            promoted = json.load(fh)
        self.assertIsInstance(promoted, dict)
        verdicts = promoted["verdicts"]
        self.assertEqual(len(verdicts), 176)
        # The Arbiter producer promoted the canonical board
        # before the final slip rebuild and report. The report
        # withholds on board completeness only for this frozen
        # board, while Arbiter promotion passes, asserted from
        # the gate record. The funnel census check passes here:
        # eligible reads zero after the kickoff cutoff, so the
        # empty categories are lawful empties, not a funnel
        # collapse. Before 24 Dec 2026 the census module was
        # missing from the staging chain and the report died
        # on import before the gate could run at all.
        # Test-change-reason, 23 Dec 2026
        # Nigerian time: the earlier pin also expected freshness
        # and zero threshold violating slip legs to fail. That
        # pin does not reflect f49dab2c, landed with it, which
        # stopped coverage completion re-adding contract
        # excluded legs to the Lottery ticket past the audit,
        # quarantine and odds age fences. Every frozen
        # selection now carries odds about
        # 522.5 hours old with no reprice, so the slip contract
        # excludes all of them and every slip carries zero legs.
        # Freshness and threshold checks judge slip legs only,
        # so both pass with no leg to judge, and completeness
        # still withholds the collapsed board. The gate itself
        # is unchanged since the pin, and one injected frozen
        # leg fails both checks in targeted proof, so this is a
        # stale pin, not a weakened gate. The zero leg count is
        # pinned with the slip names below, so any leg reaching
        # a slip reopens this pin instead of passing silently.
        self.assertTrue(promoted.get("arbiter_promoted"))
        with open(os.path.join(run_dir, "release_gate.json"),
                  encoding="utf-8") as fh:
            gate = json.load(fh)
        self.assertTrue(
            gate["checks"]["arbiter_promotion"]["passed"])
        self.assertEqual(
            {name for name, check in gate["checks"].items()
             if not check["passed"]},
            {"board_completeness"})
        self.assertTrue(gate["checks"]["freshness"]["passed"])
        self.assertTrue(gate["checks"][
            "zero_threshold_violating_slip_legs"]["passed"])
        gv_blocks = [v for v in verdicts
                     if isinstance(v.get("goal_verifier"), dict)]
        self.assertEqual(len(gv_blocks), 176)
        actions = {v["goal_verifier"].get("action") for v in gv_blocks}
        self.assertEqual(
            sum(1 for v in gv_blocks
                if v["goal_verifier"].get("action") == "SWAP"), 5)
        self.assertEqual(
            sum(1 for v in gv_blocks
                if v["goal_verifier"].get("action") == "KEEP_LABELLED"), 50)
        # The M1 leg is KEEP_LABELLED under NE32 (it swapped under
        # NE31): no target's ĉ beats the engine pick's ĉ (76.0%) by
        # > 2pts, so no swap is proposed; trigger GOAL_AUDIT.
        leg_72221448 = [v for v in gv_blocks
                        if v["eventId"] == "sr:match:72221448"]
        self.assertEqual(len(leg_72221448), 1)
        self.assertEqual(leg_72221448[0]["goal_verifier"]["action"],
                         "KEEP_LABELLED")
        # Promotion backed the pre-verifier board up first.
        self.assertTrue(os.path.exists(os.path.join(
            run_dir, "verdicts.json.pre-verifier-2026-12-02.bak")))
        self.assertTrue(os.path.exists(os.path.join(
            run_dir, "slips.json.pre-verifier-2026-12-02.bak")))
        # The pool lists were written into the promoted verdicts.
        for key in ("strongest_5", "top_3", "best_value_5",
                    "top_10_singles"):
            self.assertIn(key, promoted)
        # The report step withheld the board at the release gate
        # on board completeness: no fixture reaches a slip from
        # the slip eligible selections on this frozen board.
        self.assertTrue(os.path.exists(
            os.path.join(run_dir, "withheld_release_gate.txt")))
        with open(os.path.join(run_dir, "release_gate.json"),
                  encoding="utf-8") as fh:
            gate = json.load(fh)
        self.assertFalse(gate["passed"])
        # slips.json is the post-board-gate rebuild from the promoted
        # board, with slips short or empty under the slip contract.
        # C2/C5 (4 Dec 2026): '3 odds' sources from the Tier 1
        # calibrated pool — fixtures rated by tier1_ratings, gated by
        # the §2.1/§2.2 support test, booked as FT Over 1.5 from
        # events.json. (The W pool it replaced ranked Over 2.5 edges
        # from the totals reason; gate run 3 Dec: 6 legs @3.43.)
        # F7 re-pin (9 Dec 2026, fitted map live — measured by running
        # the regen on this board, runs agreeing on md5 1b0ff26e): the
        # report rebuild produces 9 slips, '3 odds' at 5 legs.
        # CORRECTION (F-269): the earlier reading — 8 slips, no '3
        # odds', "the fitted labels starve the Tier-1 pool" — was
        # wrong. It was measured with Tier 1 silently unavailable in
        # the staged layout (tier1_ratings could not import
        # goat_scoring, so three_odds built empty) while the booker
        # rebuilt it with 5 legs and refused the mismatch. With the
        # Tier-1 chain staged (goat_scoring/goat_pricing/model_core),
        # three_odds builds 5 legs on the fitted board too.
        # thousand_odds is 23 legs (was 22 on the interim board).
        # 'Match result 10' is BACK (NE31) but short: 4 legs on the
        # fitted board (was 10 on the interim board — the fitted
        # verifier labels 53 legs, so fewer match-result legs stay
        # slip-eligible).
        # F-270 re-pin (9 Dec 2026, audit table fixed — live run
        # ne15-e2e-nsp7o68y): 5 slips. 'Lottery ticket', '20,000
        # odds', 'Defensible 10' and 'Corners 10' drop out (0 legs):
        # on this interim-era board no leg audits SUPPORTED under
        # the fitted audit, so only the Tier-1 '3 odds' pool and the
        # pivot-fed categories build. thousand_odds is 9 legs (was
        # 23); 'Match result 10' builds short: 2 legs (was 4).
        # '3 odds' still builds with 5 legs.
        # Re-pin (10 Dec 2026, WITHHELD fix — live run
        # ne15-e2e-ecp4u21w): same 5 slips, D-17/D-21/D-23 applied.
        # D-26 broke the staged Tier-1 chain (model_core imports
        # xg_provenance since D-26; it was not staged, so the report
        # rebuild built three_odds empty and the book step refused
        # the md5 mismatch — the F-269 failure mode again). With
        # xg_provenance.py staged, the rebuild is 5 slips again:
        # '3 odds' 5 legs (identical fixtures to the 9 Dec pin),
        # '1.95 odds' 2 (hundred_odds renamed, D-21 — the 2 dropped
        # legs are the non-senior SWAP legs, now in NONSENIOR),
        # '5.03 odds' 7 (thousand_odds renamed, D-21 — same 2 legs
        # moved), 'Halves 10' 1 (identical leg), 'NONSENIOR' 2
        # (D-17 — the 2 legs 'Match result 10' held on 9 Dec).
        # 'Match result 10' is empty on this board because its only
        # legs were those 2 non-senior ones.
        # Event-threading re-pin (11 Dec 2026): 6 slips. The fifth
        # swap leg (68380682, 1X2 - 2UP Away @1.17) is slip-eligible,
        # so hundred_odds grows 2 -> 3 legs ('1.95 odds' ->
        # '2.28 odds'), thousand_odds 7 -> 8 ('5.03 odds' ->
        # '5.88 odds'), and 'Match result 10' builds with that leg
        # alone. '3 odds' 5, 'Halves 10' 1 and 'NONSENIOR' 2 are
        # unchanged.
        with open(os.path.join(run_dir, "slips.json"),
                  encoding="utf-8") as fh:
            slips = json.load(fh)["slips"]
        # Methodology re-pin (11 Dec 2026): every category returns legs
        # or a counted empty reason; widened pools fill Match/Halves/
        # Corners/Defensible/Lottery and the band slips land in band
        # (3 @3.05, 100 @104, 1000 @1105, 20,000 @20297 on this board);
        # xG and Overnight ship empty with written reasons. Top 5 is
        # Phase-4-only and absent with flags unset.
        # Test-change-reason: Peter retired six categories on
        # 23 Dec 2026, leaving thirteen core and eight optional
        # slips, and Corners 10 reads Corners Rush 10. The
        # earlier twenty seven name pin predates that retirement
        # reaching this test, so pin all twenty one active
        # display names exactly, with the retired six absent by
        # the same exact list. Every slip is empty on this
        # frozen board under the slip contract, for the stale
        # odds reason named at the gate pin above, and no slip
        # is padded to fill it.
        self.assertEqual(
            sorted(s["name"] for s in slips),
            sorted(["3 odds",
                    "3.0 Odds Enhanced",
                    "Banker Treble",
                    "Bold 10", "Bold 20", "Clean Sheet",
                    "Corners Rush 10",
                    "Double Pick", "EV+ Six", "Goal Rush", "Halves 10",
                    "Long 100+", "Long 50", "Lottery ticket",
                    "NONSENIOR", "Overnight",
                    "Single Pick", "Singles Basket (separate codes)",
                    "Steady 5", "Value Picks", "xG 10"]))
        self.assertEqual(
            sum(len(s["legs"]) for s in slips), 0)
        # Booking and the final checklist never ran, because the
        # report step withheld the board first. Every slip ships
        # empty with its counted reason, never padded.
        self.assertFalse(os.path.isfile(
            os.path.join(run_dir, "checklist.json")))


class TestStrongestFiveFallbackLabel(unittest.TestCase):
    """m5 (review, 2 Dec 2026): the ported Strongest-5 fail-safe must
    also guard a missing dashboard key / absent pool lists (integrated
    build_report.py:1128 raised KeyError/TypeError there), not just the
    empty-list case. Render with the config stripped of the dashboard
    key and the verdicts stripped of the pool keys: no crash.
    Audit 18 Dec 2026: headlines derive from the slip-eligible,
    non-thin, not-NOT_SUPPORTED pool, so there is no fallback
    ranking label; Strongest 5 is labelled headline pool instead."""

    def test_missing_dash_key_renders_with_fallback_label(self):
        run_dir = tempfile.mkdtemp(prefix="ne15-m5-", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        for name in ("verdicts.json", "events.json",
                     "msport_comparison.json", "story_verdicts.json"):
            shutil.copy(os.path.join(BOARD_PROOF, name),
                        os.path.join(run_dir, name))
        # NE31: slip_builder imports goal_verifier_story (NE25) ->
        # goat_verifier_rederive -> goat_verifier_market_model; stage
        # the whole import closure or the staged build_report.py dies
        # on ModuleNotFoundError (same as the e2e test above).
        _engine_dir = os.path.join(run_dir, "engine")
        os.makedirs(_engine_dir, exist_ok=True)
        shutil.copy(os.path.join(STAGE, "engine", "__init__.py"),
                    os.path.join(_engine_dir, "__init__.py"))
        for name in ("goal_verifier_story.py",
                     "goat_verifier_rederive.py",
                     "goat_verifier_market_model.py"):
            shutil.copy(os.path.join(STAGE, "engine", name),
                        os.path.join(_engine_dir, name))
        # Test-change-reason: same DS19 mandatory-import staging as
        # the e2e test above (one_engine, board_presentation,
        # release_gates + gate_config.json).
        for name in ("build_report.py", "slip_builder.py",
                     "market_register.py", "tomorrow_close.py",
                     "one_engine.py", "board_presentation.py",
                     "release_gates.py", "gate_config.json",
                     "slip_contract.py", "leg_parity.py",
                     "booking_links.py", "p2_joint_xg.py",
                     # Test-change-reason: same gate measurement
                     # registry closure as the end to end test.
                     "gate_measurement_registry.py",
                     "promotion_bars.py", "promotion_bars.json"):
            shutil.copy(os.path.join(STAGE, name),
                        os.path.join(run_dir, name))
        _stage_chain_files(run_dir)
        with open(os.path.join(STAGE, "slips_config.json"),
                  encoding="utf-8") as fh:
            cfg = json.load(fh)
        cfg.get("global", {}).pop("dashboard", None)
        with open(os.path.join(run_dir, "slips_config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(cfg, fh)
        with open(os.path.join(run_dir, "verdicts.json"),
                  encoding="utf-8") as fh:
            data = json.load(fh)
        for key in ("strongest_5", "top_3", "best_value_5",
                    "top_10_singles", "top_3_treble", "three_odds_slip",
                    "value_acca_10", "defensible_10", "top_best_20",
                    "forty_best"):
            data.pop(key, None)
        # Test-change-reason: the release gate withholds an
        # unpromoted canonical board. This render proof feeds
        # the builder a promoted board, using the same envelope
        # flag and live card stamp the producer writes, while
        # the dashboard key and pool lists stay stripped.
        data["arbiter_promoted"] = True
        for row in data.get("verdicts") or []:
            if isinstance(row, dict):
                # Test-change-reason: 24 Dec 2026 release identity
                # invariant compares each selection with its signed
                # Arbiter final, so the fake stamp must carry the
                # final_pick shape the producer writes.
                row["arbiter"] = {
                    "mode": "live", "chosen_engine": "goat",
                    "final_pick": (
                        {"market": row.get("market"),
                         "specifier": row.get("specifier") or "",
                         "outcome": row.get("outcome")}
                        if row.get("verdict") == "SELECTION"
                        and row.get("market") else None)}
        with open(os.path.join(run_dir, "verdicts.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(data, fh)
        proc = subprocess.run(
            [sys.executable, "build_report.py"], cwd=run_dir,
            capture_output=True, text=True, timeout=300,
            env=_flags_off_env())
        # Test-change-reason: the bookable cutoff (23 Dec 2026)
        # rebuilds this frozen 2 Dec board at the current time,
        # so every kicked off leg leaves the slips and the
        # release gate passes on the honest short board instead
        # of withholding it. The full render must not crash on
        # the stripped config and pool keys, which is the m5
        # proof, and the dashboard renderer label proof below
        # runs in the same staged layout.
        self.assertEqual(proc.returncode, 0,
                         (proc.stdout + proc.stderr)[-2000:])
        self.assertTrue(os.path.isfile(
            os.path.join(run_dir, "report.html")))
        # The frozen board has no headline-pool picks (no positive
        # gate proof), so the label proof feeds the staged renderer
        # five coherent slip-eligible selections instead.
        # Test-change-reason: the headline pool now requires positive
        # gate proof, and positive gate proof means a supported or
        # weakly supported evidence audit verdict on the exact leg.
        # The five synthetic selections therefore carry a supported
        # evidence audit verdict and a published data score above the
        # thin floor, which is what a real headline pick carries.
        # The label assertion below is unchanged at the same
        # strength, and a pick without that proof still never
        # headlines.
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "build_report_m5", os.path.join(run_dir, "build_report.py"))
        br = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(br)
        picks = [{
            "eventId": "sr:match:9100000%d" % i,
            "home": "Home %d" % i, "away": "Away %d" % i,
            "verdict": "SELECTION", "slip_eligible": True,
            "market": "Over/Under", "outcome": "Over 1.5",
            "odds": 1.50, "confidence": 70.0, "combined_score": 60.0,
            "value_edge": 3.33, "lb_ev": 0.05,
            "evidence_audit_verdict": "SUPPORTED",
            "data_score_published": 80.0, "thin_data": False,
            "kickoff_wat": "2027-12-02 20:45:00+01:00",
        } for i in range(1, 6)]
        html = br.dashboard_honesty_html(picks)
        self.assertEqual(html.count("Fallback ranking"), 0)
        # Test-change-reason: dashboard heading is plain and carries
        # the true count. Five qualifying picks read Strongest 5.
        self.assertEqual(html.count("<h3>Strongest 5</h3>"), 1)
        self.assertNotIn("headline pool", html)


if __name__ == "__main__":
    os.makedirs(SCRATCH, exist_ok=True)
    unittest.main(verbosity=2)
