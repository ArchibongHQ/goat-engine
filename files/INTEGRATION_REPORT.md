# GOAT Neural Engine — Integration Report

**Date:** 2 Dec 2026 (WAT) · **Agent:** integration (subagent, main-agent coordinator)
**Tree:** `~/workspace/daily-runs/2026-12-02/builds/neural-engine/integrated/`
**Status:** STAGED, landable. Nothing live was touched: no live pipeline
file, no cron, no `.env`, no booking, no codes, no Telegram.

Peter approved the build 2 Dec 2026 ~07:39 WAT: v4, story selector,
Kaunitz screen and verifier LIVE as ONE engine called "GOAT Neural
Engine", verifier renamed "Goal Verifier", 1.25 odds floor applying to
both verifier swap routes (F-191). Peter approved the 10-slip structure
2 Dec 2026 ~08:47 WAT ("Yes, build it as defined") — that structure is
owned by NE14; this integration stays config-driven and only adds the
NE14 swap step to the landing checklist (§9).

## 1. Verdict

The 13 staged builders are assembled into one tree, wired with the real
modules, and proven end-to-end on the 2 Dec board:

- **Full suite: 1,933 tests, OK (skipped=3)** — baseline 1,564 + 369 new.
  Two runs were needed: the first (1,933 tests, 1 failure + 1 error)
  exposed a real `sys.path` poisoning bug in the story adapter (§6);
  after the fix the re-run is fully green. The two discovery-only
  attempts before that (ImportError, zero tests ran) do not count as
  suite runs.
- **Full-board Goal Verifier run (real NE4 audit + real NE2 story +
  S6 with consensus): PASS_LABELLED, exit 0, coverage 184/184,
  11 swaps** (vs NE5's stub run: 67 swaps — §4 explains the delta).
- **Checklist proof:** `verifier_exit: 0`, `verifier_result:
  PASS_LABELLED`, an-verifier PASS, st-shadow PASS in **live** mode.
- **Board proof:** 184 fixtures rendered, 184 Goal Verifier blocks, no
  AGREE/MODIFY/REJECT labels; SWAP cards show before → after with both
  answers + evidence and the final pick's audit.
- **Golden master: no promote needed.** All 9 E7 golden-master tests
  pass on the integrated tree; the last promotion stays v1→v2
  (1 Dec 2026 23:35 UTC). No `GOLDEN_MASTER_PROMOTE.md` was written.
- **Regression spot-checks, all confirmed on the integrated tree:**
  NE7 AH +2.0 → 61.3 / 64.7 / 50.6; NE12 S4 golden 35 → **0**
  (D7 35 → 0, 40 legs); NE13 fix-9 golden 94/94; NE3 floor 1.20
  rejected / 1.25 accepted on both routes; NE1 v4 recompute gate
  102 → 114, strongest_5 2/5 kept.

## 2. Per-item landing status

| Item | What landed | Status |
|---|---|---|
| NE1 v4 scoring | `goat_scoring.py` (via NE13's copy, §3), 4 batch drivers (NE13's), verifier-module patches (merged), `PLAN_PATCH.md` → `plan_patch_to_apply.md` (plan NOT edited) | Landed |
| NE2 story live | `story_selector.py` (live), `story_params.json`, `ne2_packet_adapter.py` (runner helper the tests load), `tests/test_story_live.py` | Landed |
| NE3 P8 live | S6 live + 1.25 floor both routes (merged into `goat_verifier*.py`), `verifier_params.json` (`s6.mode=live`), `build_consensus.py` (generalised from `build_consensus_2dec.py`), `tests/test_p8.py`, `tests/test_ne3_p8_live.py` | Landed |
| NE4 evidence audit | Real `goal_verifier_evidence.py` (NE5's stub deleted), converted to unittest as `tests/test_goal_verifier_evidence.py` (22 tests, §5) | Landed |
| NE5 Goal Verifier | `goal_verifier.py` driver (+ S6 wiring §3, + target re-audit §3), `goat_verifier*.py` patches (merged), `verify_board.py --slips all`, `run_checklist.py` patches + `"live"` st-shadow acceptance, `tests/test_goal_verifier_ne5.py` (rewritten where the stub changed it, §5) | Landed |
| NE6 fields merge | `goat_merge.py`, `validate_board.py`, `run-folder/merge_main.py` (thin wrapper) + `run-folder/acquire.diff`, `tests/test_ne6_fields_merge.py` | Landed |
| NE7 pricing | `goat_pricing.py`, `tests/test_goat_pricing.py` | Landed |
| NE8 Goal Verifier CLI | `goat_verify`, `verifier_agent.py` (+ GOAL triggers, §3), `verifier_agent_audit.py`, `verifier_fixloop.py`, `run_verifier_agent.sh`, `fix_config.json` (`refetch_inputs: "false"`, §3), `goat_verify_reader.py` (renamed from `reader.py`, §3), `tests/test_goat_verify.py`, `tests/test_verifier_agent.py` (NE8's copy) | Landed |
| NE9 run logging | `neural_run_log.py`, `verifier_comparison.py`, `scoring.py` patched (byte-identical to NE9's staged copy), `scoring_ne9.patch` (landed for the test that applies it) | Landed |
| NE10 board presentation | `build_report.py` (promoted to tree root; does not exist in the live files dir), `tests/test_ne10_board_presentation.py` | Landed |
| NE11 slip config | `slips_config.json` (22 categories — **to be replaced by NE14's version at landing**, §9), `slip_builder.py`, `run-folder/book_main_slips.py` (+ NE12 bind fix), `run-folder/regenerate_board.py`, `tests/test_slip_config.py` | Landed (config superseded by NE14) |
| NE12 specifier | `goat_verifier_rederive.py` specifier normalisation (merged), book bind fix (merged), `tests/test_ne12_specifier.py` | Landed |
| NE13 family scores | 4 patched batch drivers (canonical), `goat_scoring.py` with the v4-crash completion, `family_scores_method.md`, `run-folder/convert_families.py`, `tests/test_ne13_family_scores.py` + `tests/golden_check.py` | Landed |

## 3. Merge decisions (every three-way merge)

Base = live pipeline files dir, copied with `rsync -a --exclude
__pycache__`. Where two items touched the same file, a real three-way
merge (`git merge-file`, live as base), never a blind overwrite.

- `goat_verifier.py`: NE1, then NE3, then NE5 — all MERGE-OK. Holds
  NE1's apply-path calibrated edge, NE3's `floor_blocked_legs`, NE5's
  `VERIFIER_NAME = "Goal Verifier"` and `_revert_swaps`. `_s6_verdict_block`
  counts trigger `GOAL_S6` as well as `S6`.
- `goat_verifier_rederive.py`: NE1, NE12 MERGE-OK; NE5 conflicted
  (1 hunk) — resolved by keeping **both** sides (NE12 specifier
  normalisation + NE5 `_parse_goal_bounds`).
- `goat_verifier_swap.py`: NE1, NE3 MERGE-OK; NE5 conflicted (5 hunks)
  — resolved by union: combined `_leg_block` signature
  (`calibrated_edge`, `implied_prob`, `family`); `evaluate_candidates`
  signature `require_improvement=True, floor_report=None`; **the floor
  still applies even when `require_improvement=False`** (below-floor
  candidates never reach the pool; the Goal Verifier's clause B2 also
  enforces it).
- `verify_board.py`: NE1 (comment) + NE5 (`--slips all`) MERGE-OK.
- `run_checklist.py`: NE5 MERGE-OK (fail-loud, all-legs coverage, swap
  count from `summary.swaps`, naming) + st-shadow accepts `"live"`.
- `story_selector.py`: NE2 MERGE-OK. `goat_verifier_p8.py`: NE3 MERGE-OK.
- `book_main_slips.py`: NE11 then NE12 via `git merge-file`, no
  conflicts; landed at `integrated/run-folder/book_main_slips.py`.
- `build_report.py`: NE10's renderer is canonical; only NE11's
  slip-related changes taken in (first hunk repair documented in the
  merge log). Promoted to the integrated root.
- `goat_scoring.py`: **NE13's copy** (NE1's v4 + the v4-crash
  completion; diff NE1 vs NE13 is only that completion: DNB/DC exact
  identity `raw EV − discount × book odds`, AH `p_cal` floored at
  0.001; no number changes where v4 is defined). Batch drivers:
  **NE13's patched copies** as canonical.
- `build_report.py` renderer: NE10's `render_goal_verifier(v)` updated
  to use `swap_target_audit` as the audit block when `action == "SWAP"`
  (with the note "final pick's audit — the swapped-to selection");
  `v["confidence"]` is already the final post-swap pick's confidence
  after `_apply_repairs`.

### Wiring decisions taken where the brief left room

1. **Real modules replace stubs.** NE5's stub `goal_verifier_evidence.py`
   deleted in favour of NE4's real audit; `goal_verifier_story.py` kept
   as a thin adapter over NE2 (interface preserved, internals replaced).
   **Calibrated story edge:** `edge_pts = (confidence/100 × odds − 1) ×
   100` uses NE2's **calibrated** `confidence` (`confidence_adj`), NOT
   raw `final_p` — the NE5 stub used raw `final_p`, overstating the
   story edge by the band discount (~10–20 pts × odds). Deliberate,
   documented; swap counts move vs the stub run (§4).
2. **S6 wiring: direct `evaluate_s6` calls in the driver** (not via
   `verify_board.py` — the Goal Verifier never runs the merged
   verifier's `decide_swap` path). Gated exactly as the merged verifier
   gates it: **only MISMATCH legs, only when a consensus file loaded**;
   no consensus = S6 disabled-safe (logged at load time). Evaluation
   attached as `p2["s6_evaluation"]` (same key the merged verifier
   uses); exceptions recorded as `p2["s6_error"]`. A `status == "found"`
   evaluation contributes its target to the candidate pool (deduped via
   `_same_target`); `decide_goal_action(..., s6_evaluation=...)` fires
   clause (A) on it in **live mode only** (shadow mode: recorded, never
   a trigger). Trigger naming: `GOAL_S6` when S6 is the sole firer, or
   when the winning target **is** the S6 target; otherwise existing
   `GOAL_BOTH` / `GOAL_AUDIT` / `GOAL_STORY` precedence is kept.
3. **Target re-audit: implemented, not the fallback** (coordinator
   follow-up). New `build_swap_target_pseudo_verdict(verdict, target)`
   (inherits fixture-level fields — rationale lambdas,
   `evaluated_families` reasons, `score_breakdown`, `p_win`/`p_draw`,
   home/away, eventId; overrides market/outcome/odds/specifier,
   `raw_prob` = target probability × 100, confidence = target
   confidence, `implied_prob` = target's if carried else raw 100/odds;
   clears pivot fields; marks `goal_verifier_pseudo_target: True`),
   `audit_swap_target(verdict, target, enrichment)` (calls NE4
   `audit_pick`; never raises — on failure returns UNVERIFIABLE with
   flag `TARGET_AUDIT_ERROR`), and `final_audit(verdict)` (returns
   `swap_target_audit` on SWAP legs, else `evidence_audit`; slip
   builders must judge supported-only eligibility on this). On SWAP the
   driver stores `goal_verifier.swap_target_audit` on the block.
   **Limitation found on the real board:** 9 of 11 swap targets audit
   UNVERIFIABLE (`NO_BASIS`) — the targets are mostly GG/NG 2+ and
   BTTS-no-draw / Both Halves picks, families NE4's audit has no
   recompute basis for. One target audits NOT_SUPPORTED
   (1st Half 1X2 Home @1.70, `MODEL_INCONSISTENT`). The re-audit works
   mechanically and is stored; whether an UNVERIFIABLE target audit
   counts as slip-eligible under "supported-only" is a rule NE14 (slip
   builder) must settle — the conservative reading is "not eligible".
   The audit-call fix that made the real module work: the driver called
   `audit_pick(verdict, record, event=..., ctx=..., params=...)`; NE4's
   real signature is `audit_pick(verdict, enrichment=None)` — changed
   to `audit_pick(verdict, record)`.
4. **Checklist single writer.** `run_checklist.py --verifier` is the
   ONLY writer of `verifier_exit` / `verifier_result` / `an-verifier`.
   NE8's `goat_verify.record_checklist` method and both call sites
   removed (an `IndentationError` from the emptied block was fixed by
   removing the block); `grep record_checklist` is clean. Pinned by
   `tests/test_goat_verify.py` (CLI leaves a pre-seeded checklist.json
   byte-identical on PASS and WITHHELD runs).
5. **Verifier-agent GOAL allowlist.** `SWAP_TRIGGERS` extended with
   `GOAL_AUDIT`, `GOAL_STORY`, `GOAL_BOTH`, `GOAL_S6`; new
   `GOAL_TRIGGERS` tuple and `GOAL_MIN_CAL_EDGE_GAIN_PTS = 5.0`. For
   GOAL_* swaps the agent's margin re-check is clause (C) —
   `delta.d_calibrated_edge >= 5.0` from the record itself — **not** the
   S1–S5 combined-score/p_mm margin (a +5pt edge gain is only +1.5pts
   combined score, so the S1–S5 margin would refuse nearly every
   legitimate GOAL swap). GOAL_* swaps are exempt from the P1
   pool-weight gate (justification is the evidence audit / second
   engine / consensus, not a fitted model; S6's `try_s6_swap` states the
   same exemption).
6. **Reader rename.** Live `reader.py` is the 728-line P2R LLM reader
   (OD13) with no `load_reader`; NE8's 88-line `reader.py` (NullReader
   hook) would have clobbered it. NE8's file landed as
   `integrated/goat_verify_reader.py`; `goat_verify` imports `from
   goat_verify_reader import load_reader`.
7. **B1 resolved: `fix_config.json` `refetch_inputs` = `"false"`.**
   Verified: `acquire.py` in the 2 Dec run folder has **no**
   `--refetch-missing` flag (no argparse flag of that name, no `refetch`
   string at all). The value is a shell command: `"true"` = no-op
   success, `"false"` = exits 1. The fix loop records `command_exit` 1
   and re-gates anyway (it never aborts on a failed command; only a
   re-gate can clear a check), so `"false"` honestly records "no input
   repair performed" instead of a fake success. If a real re-acquire
   command is ever added to `acquire.py`, replace it.
8. **`build_consensus.py` (new file).** Generalisation of NE3's
   `build_consensus_2dec.py`: `--run-dir` (required), `--date`
   (default: run-dir basename), `--out` (default
   `<run-dir>/consensus_<date>.json`). Same method: Bookie NG 1X2 +
   MSport 1X2, proportional de-vig, median fair probs, `min_books` 2;
   validates with `load_consensus`; exits 1 if it cannot build (S6
   stays disabled-safe, never a block). Honest limits carried over:
   2 books only, Bookie's own price halves detectable edges, sister
   countries excluded.

## 4. Full-board proof — new numbers vs NE5's stub run

Proof run: `~/workspace/scratch/neural-engine/integration/proof-run/`
(scratch copy of the 2 Dec run folder; inputs: `verdicts.json`,
`slips.json`, `events.json`, `enrichment_v2.json`, NE2's **live**
`story_verdicts.json` — the run folder's copy is shadow mode —
consensus built by `build_consensus.py`: 168 fixtures, 16 skipped).

| | NE5 stub run | Integrated (real modules) |
|---|---|---|
| Verdict | PASS_LABELLED, exit 0 | PASS_LABELLED, exit 0 |
| Coverage | 184/184 | 184/184 |
| C1 agree / mismatch / unverifiable | 3 / 178 / 3 | 3 / 178 / 3 |
| Audit SUPPORTED / WEAKLY / NOT_SUPPORTED | 105 / 20 / 59 | **143 / 23 / 18** |
| Actions SWAP / KEEP_LABELLED / KEEP | 67 / 76 / 41 | **11 / 19 / 154** |
| Swap triggers | — | GOAL_AUDIT 6, GOAL_BOTH 1, GOAL_STORY 4, GOAL_S6 0 |
| Reverted swaps | 0 | 0 |
| S6 evaluations | 0 (NE5 did not run S6) | 178 MISMATCH legs: 162 no_outlier, 16 no_fixture, **0 found** |
| P1 (before / re-run) | re-run exit 0, 0 findings | both exit 1, same 5 findings (R11 phantoms, §7) |
| Swap-target audits | — (no re-audit) | 9 UNVERIFIABLE / 1 WEAKLY / 1 NOT_SUPPORTED |

**Why swaps fell 67 → 11 (the stub delta, both halves real):**
(a) The stub audit called 59 legs NOT_SUPPORTED; NE4's real audit calls
18 — the stub's synthetic totals model (halves rates as match lambdas)
was far harsher than the real recompute from cited lambdas. The real
distribution (143/23/18) matches NE4's golden exactly.
(b) The stub's story edge used raw `final_p`; the real adapter uses the
band-discounted calibrated confidence, ~10–20 pts lower, so far fewer
story picks clear the +5pt clause-(A) gap. The swap rule was re-asserted
on the real run: every SWAP traces to audit NOT_SUPPORTED, or a story
edge gap ≥ 5pts, or an S6 finding (0 violations); C1 MISMATCH alone never
swaps. Every shipped target is at or above the 1.25 floor (lowest 1.35).
**S6 found 0 outliers** on 162 evaluated legs — consistent with NE3's
slice-1 live result (0/40); with only 2 books and Bookie's own price
in the consensus, a ≥10% outlier is rare (documented limit, not a bug).

**Checklist proof** (`.../integration/checklist-run/`):
`verifier_exit: 0`, `verifier_result: PASS_LABELLED`, an-verifier PASS
("Goal Verifier PASS_LABELLED: 184 legs re-derived, 178
mismatch/swapped, 11 swap(s); swap log schema-valid"), st-shadow PASS
("184 story verdicts, mode=live, benchmark code-free"). Overall
checklist exit 1 is pre-existing board FAILs (slip-validate on the R11
phantoms; st-story-rules V-L1 line steps), not verifier wiring.

**Board proof** (`.../integration/board-proof/report.html`, 7.37 MB):
184 fixtures, 184 Goal Verifier blocks, no AGREE/MODIFY/REJECT labels.
SWAP card (Antalyaspor): second-engine agreement + evidence audit
(showing the final pick's audit, `UNVERIFIABLE / NO_BASIS`, with the
"final pick's audit" note) + "swapped: Handicap Away (+2.0) @1.63 →
GG/NG 2+ Yes @5.65". KEEP card (Bucaramanga): audit SUPPORTED, recomputed
70.6% vs claimed 58.0%. KEEP_LABELLED card (Manila Digger): kept with
flag `IMPLIED_NOT_MARGIN_REMOVED, PIVOT_NOT_AH`. One observation, not a
defect: the GOAL_AUDIT reason strings quote very large calibrated-edge
gains on long-odds targets (e.g. +320.5 pts for GG/NG 2+ @5.65) — the
formula is `(probability × odds − 1) × 100`, so long odds dominate; the
gain size did not cause the swap (the audit NOT_SUPPORTED trigger did).

## 5. Tests — conversions, re-pins, and path fixes

- **NE4 pytest → unittest** (`tests/test_goal_verifier_evidence.py`,
  22 tests, all pass): module fixtures → `setUpClass`, parametrize →
  `subTest`, `pytest.approx` → `assertAlmostEqual(delta=...)`. Every
  assertion kept; no assertion dropped or weakened. The pytest original
  stays in the NE4 staging dir as the audit trail. (22 test functions,
  27 cases with subTests.)
- **NE5 `test_goal_verifier_ne5.py` rewritten where the stub changed
  it:** `TestStoryAdapter.test_direct_selection` market `"DNB"` →
  `"Draw No Bet"` (NE2's canonical name); `TestEvidenceAudit`
  rewritten against NE4's real audit (stub flags `missing_source` /
  `phantom_no_sportradar_record` / `edge_sign_flip` and None-safe
  `audit_pick` do not exist in NE4 — real flags include
  `PHANTOM_FIXTURE`, `PHANTOM_NO_RECORD`, `EMPTY_PACKET`, `NO_BASIS`;
  real `audit_pick(verdict, enrichment)` is not None-safe, pinned by a
  test that asserts it raises `AttributeError` on None); the real audit
  compares the recomputed probability against the pick's **raw**
  probability (delta is abs(recomputed − raw); |delta| < 5 SUPPORTED,
  5–10 WEAKLY, > 10 NOT_SUPPORTED). `TestFullBoardDec2` re-pinned to the
  real numbers (§4) with the S6 arm added to the swap-rule assertion
  and target-re-audit + floor assertions. New `TestTargetReaudit`
  (6 tests) covers `build_swap_target_pseudo_verdict` /
  `audit_swap_target` / `final_audit`.
- **NE3 floor/S6 tests re-pinned to v4 (NE1), not weakened:** under the
  v4 combined score the floor fixture's DC candidate no longer clears
  the score margin (score_gain −3.4/−2.7/−2.3 vs +4.6/+5.4/+6.0
  pre-v4), so the floor now bites on the **p_mm route** (route
  `"p_mm"`, pmm_gain +18.4pp) instead of the score route. The floor
  property is unchanged and still asserted on both sides of the
  boundary: 1.20/1.23 blocked, 1.25 admitted, swap via S6 at exactly
  1.25. `test_p8.test_s6_fires_to_the_outlier` target score_gain 6.0 →
  0.1. `test_s6_no_fire_when_original_is_already_an_outlier`: the
  synthetic verdict's `raw_edge=10.0` is a −3.0pt D4 gap under v4
  (D4 re-derives the edge on the margin-removed implied; the engine's
  own edge here is ~0, the +10% is the consensus edge the screen
  computes) — recorded `raw_edge` changed to 0.0 so D4 agrees and only
  D10 disagrees, which is what the test's S6-endorsement premise needs.
- **NE8 `test_goat_verify.py`:** checklist assertions became
  no-write assertions (CLI leaves a pre-seeded checklist.json
  byte-identical); `reader.py` → `goat_verify_reader.py`;
  `from reader import load_reader` →
  `from goat_verify_reader import load_reader`. NE8's
  `test_verifier_agent.py` landed (differs from live only in the
  `C1_PARAMS` fallback path).
- **Path fixes (staging layouts → integrated layout):** NE6 test
  (`STAGE/live` → tree root; `patches/` → `run-folder/` + root);
  NE13 test + `golden_check.py` (NE6 path → tree root; report written
  to SCRATCH, never into the tree); NE10 test (`build_report.py` at
  tree root, not tests/); NE12 test (`book_main_slips.py` in
  `run-folder/`); NE11 slip-config test (`regenerate_board.py` /
  `book_main_slips.py` in `run-folder/`); NE13 `convert_families.py`
  in `run-folder/`; NE2's `ne2_packet_adapter.py` copied into the tree
  (the test loads it from the parent dir — it is a runner helper, not
  part of `story_selector.py`).
- **NE9:** `scoring_ne9.patch` copied into the tree (the test applies
  it to live `scoring.py` in a temp dir).

## 6. `sys.path` poisoning — three fixes, one pattern

Several staged modules inserted **other trees' dirs** on `sys.path`,
so a later `import story_selector` / `import goat_pricing` / `import
test_goat_pricing` resolved to the wrong tree. Each fix prefers the
module's own tree and keeps any foreign dir only as a fallback that
cannot shadow a same-named module — except where the fallback itself
was the poison, in which case it was removed:

1. `run-folder/book_main_slips.py`: inserted the **live** pipeline dir
   first, so later `story_selector` imports resolved to the live
   (shadow-mode) module — TestStoryAdapter returned None for every
   fixture after any test loaded the booker. Fixed: tree root
   (parent of `run-folder/`) first, live dir kept as fallback.
   **Landing note:** when this script lands in the run folder its
   parent dir holds no pipeline modules, so the fallback live-dir line
   is what finds `slip_builder` there — keep both lines at landing.
2. `run-folder/merge_main.py`: fallback list was (live dir, NE6 staging
   dir) — neither is the tree. Fixed: tree root (parent of
   `run-folder/`, computed relatively) first. Landing-safe: post-landing
   the parent is the run folder, which holds no `goat_merge.py`, so the
   check falls through to the live dir.
3. `goal_verifier_evidence.py`: inserted the NE7 staging dir first to
   import `goat_pricing` — it also holds a `test_goat_pricing.py` that
   shadowed the integrated test module during suite discovery
   (ImportError, zero tests ran). Fixed: only the module's own dir on
   `sys.path`; the NE7 dir is named only in the error message.
4. `goal_verifier_story.py`: the adapter's two `import story_selector`
   sites now use `_load_story_selector()`, which loads the sibling file
   by explicit path (cached) and reuses an already-imported module only
   when it IS that file. This is what fixed the full-suite failure:
   `test_e3_score_path.py` (a pre-existing live test) inserts the live
   dir on `sys.path`, and it runs before the adapter tests. Verified
   poisoning-proof: with the live dir first on `sys.path`, the adapter
   still returns the integrated pick.
5. Batch drivers (`build_early_analysis.py`, `analyse_batch4.py`,
   `build_batch5.py`, `analyze_batch6.py`) were already safe (own dir
   inserted after the live dir, so own dir wins) — no change.

## 7. Carried-forward items (do not drop)

- **NE5 follow-ups:** Home/Away No Bet enumerator mis-derivation —
  excluded at clause (B) as NE5 does, filed here as a documented
  follow-up for the swap-engine owner. Reverted swaps keep action SWAP
  in the `goal_verifier` block with `reverted_swaps` authoritative
  (documented for NE10 consumers — 0 reverted on this board). P1c
  non-unbindable failures — gate-review note (see below). `verify_board.py`
  pass-2 family coverage (`goal_bounds`/1X2) — follow-up, do not expand
  pass 2 now.
- **NE12 deliberate non-change:** `totals_points_for_fit()` specifier
  stripping left as-is — follow-up.
- **NE6 fix 9 stays a hard fail** (do not soften) — verified: the NE13
  golden check passes a full re-run (94/94 fix-9 pass).
- **NE9 wiring** lives in `scoring.py main()` (already patched).
- **P1 findings are pre-existing board defects, not verifier findings:**
  both P1 runs (before swaps and re-run over the swapped board) exit 1
  with the same 5 findings — the 5 `11111111` phantom fixtures (R11).
  The re-run found nothing new. Note also that `run_p1` only counts
  lines matching `FAIL|WARN R\d+` — the many `V-T1`/`V-L2` findings
  `validate_board.py` prints are invisible to the gate. That is a
  pre-existing counting gap, not changed here; flagging for the
  gate-review owner.
- **P1c note (NE5):** P1c non-unbindable failures are recorded, not
  blocking, per NE5's gate-review note — unchanged.

## 8. Golden master

No promote was needed. All 9 `test_golden_master_e7.py` tests pass on
the integrated tree; the last promotion in `promotion_log.json` stays
v1→v2 (1 Dec 2026 23:35 UTC, reason A6 + C1 changes). No
`GOLDEN_MASTER_PROMOTE.md` written.

## 9. LANDING CHECKLIST (for the coordinator — execute in order)

**Preconditions:** NE14's `slips_config.json` + slip builder in hand;
Peter's slip-structure approval already given (2 Dec ~08:47 WAT).
**Do NOT regenerate the board here** — that is the coordinator's step
after landing (into its own v2 folder with its own booking journal;
the delivered Overnight slip KWTDBC stands, not re-booked).

### Step 0 — Back up the live tree

```bash
LIVE=~/workspace/goals/daily-oracle-report-pipeline/files
RUN=~/workspace/daily-runs/2026-12-02
INT=~/workspace/daily-runs/2026-12-02/builds/neural-engine/integrated
cp -a "$LIVE" ~/workspace/daily-runs/2026-12-02/builds/neural-engine/live-backup-2026-12-02
cp -a "$RUN" ~/workspace/daily-runs/2026-12-02/builds/neural-engine/run-backup-2026-12-02
```

### Step 1 — Land the pipeline files dir (changed + new files)

```bash
cd "$INT"
# Changed files (overwrite live copies):
for f in goat_verifier.py goat_verifier_p8.py goat_verifier_rederive.py \
    goat_verifier_swap.py run_checklist.py run_verifier_agent.sh scoring.py \
    story_selector.py validate_board.py verifier_agent.py \
    verifier_agent_audit.py verifier_params.json verify_board.py \
    fix_config.json; do
  cp -a "$f" "$LIVE/$f"
done
# New files:
for f in analyse_batch4.py analyze_batch6.py build_batch5.py \
    build_consensus.py build_early_analysis.py build_report.py \
    family_scores_method.md goal_verifier.py goal_verifier_evidence.py \
    goal_verifier_story.py goat_merge.py goat_pricing.py goat_scoring.py \
    goat_verify goat_verify_reader.py ne2_packet_adapter.py \
    neural_run_log.py scoring_ne9.patch slip_builder.py story_params.json \
    verifier_comparison.py PIPELINE_WIRING.md; do
  cp -a "$f" "$LIVE/$f"
done
chmod +x "$LIVE/goat_verify" "$LIVE/run_verifier_agent.sh"
# Tests (whole tests dir content, excluding __pycache__ and tmp/):
rsync -a --exclude __pycache__ --exclude tmp/ tests/ "$LIVE/tests/"
# Docs for the record (coordinator-only, not pipeline code):
cp -a INTEGRATION_REPORT.md plan_patch_to_apply.md "$LIVE/"
```

Notes: `build_report.py` does not exist in the live files dir today —
it lands there now (NE10's renderer is canonical). `slips_config.json`
is **deliberately NOT in the lists above** — see Step 2. `goat_verify`
and `run_verifier_agent.sh` must be executable. Do not copy
`INTEGRATION.md` (NE8's 1 Dec staging note, already in live) or
`run-folder/` (Step 3) or `golden_master/` (unchanged) as part of Step 1.

### Step 2 — Replace `slips_config.json` with NE14's version

```bash
# NE14 owns the new 10-slip structure (Peter approved 2 Dec ~08:47 WAT).
# Copy NE14's slips_config.json (and its slip builder, if it replaces
# slip_builder.py) over the NE11 22-category config:
cp -a <ne14-slips_config.json> "$LIVE/slips_config.json"
# Slip construction reads ONLY from slips_config.json; no 22-category
# list is hardcoded anywhere else (pinned by tests/test_slip_config.py).
```

### Step 3 — Land the run-folder scripts (into the 2 Dec run folder)

```bash
cp -a run-folder/book_main_slips.py run-folder/merge_main.py \
      run-folder/convert_families.py run-folder/regenerate_board.py \
      "$RUN/"
cp -a run-folder/acquire.diff "$RUN/"
```

Landing notes (from §6): `book_main_slips.py` keeps **both** sys.path
lines — the tree-root line first, the live-dir line as fallback (the
fallback is what finds `slip_builder` from the run folder).
`merge_main.py`'s tree-root candidate is computed relatively (parent of
`run-folder/`); from the run folder it resolves to the run folder,
which holds no `goat_merge.py`, so it falls through to the live dir.

### Step 4 — Apply the plan patch

Apply `plan_patch_to_apply.md` (NE1's v4 changes) to
`~/workspace/your_files/daily-oracle-plan/daily-oracle-plan-final-2026-12-01.md`:
§6 rule 22 (line 95, THE change — Edge component uses the CALIBRATED
edge), §6 rule 25 (line 98, one sentence to add), §15 step (4)
(line 189, one clause to fix). Rules 1, 21, 18, 19, 3 and §14 are
confirm-only (no wording change). Do not edit the plan from the
integrated tree — the patch file is the instruction, the plan file is
the target.

### Step 5 — Cron step-6 change (04:15 pipeline)

Edit the 04:15 cron (and the early-pass + close-out crons the same way)
so step 6 runs, in order — full commands in `PIPELINE_WIRING.md` §1:

1. Story `run_board` → `story_picks_<date>.json` (`--live`).
2. `build_consensus.py` → `consensus_<date>.json` (S6 disabled-safe if
   it cannot build).
3. Goal Verifier (`goal_verifier.py`, `--consensus` included) →
   `verifier_result_<date>.json` + swapped board.
4. `run_checklist.py <run-dir> ... --verifier verifier_result_<date>.json --final`.

Also update plan §16 to the same four commands, and note that
`verifier_exit` / `verifier_result` must be non-null on every run.

### Step 6 — Verify after landing (before the next scheduled run)

```bash
cd "$LIVE"
TMPDIR=~/workspace/scratch/neural-engine/integration python3 tests/run_tests.py
# Expect: 1,933 tests OK (skipped=3). Any failure stops the rollout.
# Dry-run the CLI over the 2 Dec board (no writes to the live folder):
python3 goat_verify --date 2026-12-02 --run-dir "$RUN" --stage p1p2 \
  --scope all --verifier-dir "$LIVE" --agent-dir "$LIVE" \
  --verifier-params "$LIVE/verifier_params.json" --dry-run \
  --gate-timeout 900 --agent-timeout 1200 --max-fix-attempts 2 \
  --deadline 23:59 --fixed-timestamp 2026-12-02T04:30:00+01:00
```

### Step 7 — Regenerate the 2 Dec board (coordinator's step, not this landing)

Regenerate into its own v2 folder with its own booking journal,
fixtures still to play only; the delivered Overnight slip KWTDBC stands,
not re-booked. Then deliver. (Peter's separate order, 2 Dec ~09:20 WAT:
once the new board is delivered, draft a plan — subject to his approval
— for hosting G.O.A.T. on his private GitHub; the live deployment stays
exactly as it is here.)

## 10. Files produced by this integration

- `INTEGRATION_REPORT.md` (this file) — landing status, merges, wiring,
  proofs, landing checklist.
- `PIPELINE_WIRING.md` — the complete step-6 order, single-writer rule,
  proofs.
- `plan_patch_to_apply.md` — NE1's v4 plan edits for the coordinator.
- `build_consensus.py` — generalised consensus builder (new file).
- Proof artefacts (scratch, not landed):
  `~/workspace/scratch/neural-engine/integration/proof-run/`
  (consensus + Goal Verifier output),
  `.../checklist-run/` (checklist with verifier fields populated),
  `.../board-proof/report.html` (rendered board),
  `.../full_suite.log` + `full_suite2.log` (suite runs),
  `.../golden_s4_report.json` (NE12 S4 golden on the integrated tree),
  `.../merge.log` (assembly merge log).

## 11. Open questions / follow-ups for the coordinator

1. **UNVERIFIABLE target audits (9/11 swaps):** NE14 needs the rule
   for whether a swap target whose audit is UNVERIFIABLE counts as
   slip-eligible under "supported-only". Conservative reading: not
   eligible. Extending NE4's audit to GG/NG / BTTS-no-draw / Both
   Halves targets is audit-owner work, not integration work.
2. **S6 found 0 outliers on 2 Dec:** expected under the 2-book
   consensus (NE3's documented limit). If S6 stays at 0 over several
   days, the Kaunitz screen's value is the question — consider adding a
   third book (sister countries) to the consensus.
3. **P1 `run_p1` counts only `R\d+` findings** — `V-T1`/`V-L2`
   findings are invisible to the gate (§7). Gate-review owner to decide
   whether to widen the count.
4. **Home/Away No Bet enumerator mis-derivation** (NE5) — swap-engine
   owner follow-up.
5. **`totals_points_for_fit()` specifier stripping** (NE12) — follow-up.
6. **`verify_board.py` pass-2 family coverage** (`goal_bounds`/1X2) —
   follow-up, do not expand pass 2 now.
7. **NE14 slip builder + board regeneration** — coordinator's steps
   after landing (§9 Steps 2, 7).
