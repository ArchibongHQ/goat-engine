# Story-first Phase 9 — D-01–D-05 reconciliation

Date: 10 Dec 2026. Base: `origin/main` `dca9c8d`. Branch:
`feat/phase9-reconciliation`. Docs and reconciliation record only — no code
behaviour change.

Full record (correction pack, D-06 brief, evidence): the Phase 9 scratch folder
holds `RECONCILIATION.md`, `CORRECTION-PACK.md` and `D06-BRIEF.md`. The
decisions report itself is an artifact and is corrected through its own edit
path, not here.

## Reconciliation table — D-01–D-05 under the new architecture

| Item | Status under the new architecture (one line) |
|---|---|
| D-01 — Edge gate | Decided — option (a), Peter's definition, bar above zero (Phases 3 and 5). |
| D-02 — Ranking philosophy | Decided — story/pattern-first (Phases 2 and 4). |
| D-03 — Verifier as publication blocker | Reframed — the engine's self-check is the blocker (Phase 5). |
| D-04 — Drop-a-leg power | Answered NO — swaps, corrections and labels only, never removal (Phase 5). |
| D-05 — Tier 1 verifier bypass | DECIDED 11 Dec 2026 ~07:14 WAT — Tier 1 "3 odds" legs keep ranking by confidence (c_hat), not pattern score. |

Notes:

- **D-01.** Peter, 10 Dec 11:39 WAT; plan edit 13:49 WAT extended the gate to
  ALL markets acquired for a fixture. Built in Phase 3.
- **D-02.** Peter, 10 Dec 11:39 WAT. The report's recommendation (keep combined
  score for ranking) was NOT adopted; story-first supersedes it. Built in
  Phases 2 and 4.
- **D-03.** The report's recommendation (Blocker) stands, but the blocker moves:
  the standalone verifier is deleted and the engine's self-check becomes the
  publication blocker. The checklist's blocking gate is re-pointed at the
  engine's self-check — the gate stays, only its target moves.
- **D-04.** Answered NO. This REVERSES the report's own recommendation ("Give
  it drop power with refill"). The reversal follows from the approved redesign
  (Phase 5 step 8): the engine never removes a leg. Show Peter the reversal
  plainly; it was not a separate tap, it follows from the plan he approved
  10 Dec 13:26 WAT.

## D-05 — the answer, with evidence from the code

The report never named which check Tier 1 legs skip. The code names TWO.

**Check 1 — the checklist slip-build ranking check (F-243, 7 Dec ruling).**
The slip-build check in `run_checklist.py` requires every slip's legs in
combined-score descending order. Tier 1 "3 odds" legs skip that and are checked
in `confidence` order instead — `confidence` on a Tier 1 leg IS c_hat, the
band-discounted calibrated P(Over 1.5). Evidence: `files/run_checklist.py:927-942`
and the docstring at `:49-60`; register F-243. The live copy now carries the
branch too (live `run_checklist.py:993`). Why: a Tier 1 leg's `combined_score`
is borrowed from the verdict's totals family, not the Over 1.5 line — ranking
by it would rank by another market's score. The 9 Dec numbers prove it: the
"3 odds" legs run 87.9/83.0/82.9/80.8/80.5 by p_model_pct and
75.9/71.0/70.9/68.8/68.5 by confidence, both descending, while combined_score
runs 64.93/62.56/46.31/62.13/62.88.

**Check 2 — the verifier eligibility bypass (`slip_builder.py:54`).** Tier 1
synthetic legs bypass `eligibility()` — the slip-eligibility contract that
requires a `goal_verifier` block with a SUPPORTED evidence audit. They keep the
C2/C5 support test, and the calibrated-edge floor does not re-gate them.
Mechanism: `_build_tier1_calibrated_pool` reads the full verdicts, not the
Q1+Q2-eligible list, so Tier 1 legs never pass through `eligible_legs()` /
`eligibility()`. Why: a Tier 1 leg books Over 1.5 on the independent Dixon-Coles
model, not the verdict's selection — there is no verdict audit block to judge
it by, so `eligibility()` would fail every Tier 1 leg on `no_goal_verifier`.

**What survives the fold — DECIDED 11 Dec 2026 ~07:14 WAT.** Peter chose
"Keep ranking by confidence": Tier 1 "3 odds" legs keep ranking by
confidence (c_hat), not pattern score. Follow-up owed at decision time:
teach the checklist slip-build ranking check and the verifier eligibility
to handle confidence-ranked 3-odds legs instead of skipping them. The
original open-question text follows for the record.

**Original open question (superseded 11 Dec 2026).** Check 1 does not survive
in its current form: its host rule (combined-score order) goes away in Phase 7
(combined score becomes reporting-only) and Phase 4 (pattern ranking). Check 2
survives in substance: its reason is structural — a synthetic leg still carries
no verdict audit block after the fold. The exact decision still needed, from
Peter: under the new pattern ranking, do Tier 1 "3 odds" legs keep ranking by
c_hat, or rank by pattern score like every other leg? Until he answers, D-05
stays open — the report's last open item. Do not quietly keep the c_hat
carve-out, and do not quietly drop it.

## Decisions report — stale states corrected (prepared, parent applies)

The report (built 9 Dec 2026) still shows its capture state: 77 total, 76 open,
1 decided (D-74). All 77 items were decided in chat on 10 Dec 2026; the
correction pack (scratch folder, `CORRECTION-PACK.md`) lists every item's
corrected state. Headline corrections, verified on disk:

- **D-53:** PR #85 merged 9 Dec ~13:17 WAT (merge `b9a3240`, on main). Moot.
- **D-76:** MOOT 10 Dec ~18:47 WAT — the 4 Goal Bounds failures no longer
  reproduce (659 tests across 23 Goal Bounds test files pass on `3134df7` and
  again on `2c2e740`). Evidence: `D76-VERDICT.md` + batch logs.
- **D-64:** settled by counting — Phase 1 merged 10 Dec 17:12 WAT (PR #95,
  merge `02e6f47`, on main): 20 families (16 + Anytime Goalscorer + Shots on
  Target + Draw-or-BTTS + Asian Totals). Flag `GOAT_PHASE1_NEW_FAMILIES` still
  OFF; live sync not done.

Tally after the pack is applied (by hand, in the browser — the tally is
browser-only): **77 total, 76 decided, 1 open (D-05)** at 10 Dec.

**Reconciled 11 Dec 2026 (Batch H1): D-05 was decided 11 Dec ~07:14 WAT
(above), so the tally is now 77 total, 77 decided, 0 open.** The earlier
"77 decided vs 76" discrepancy was this one item: the decisions artifact
counted D-05 decided before the Phase 9 record did.

## Walkthrough status

Plan §11 step 3 assumed the walkthrough resumes at D-06 with about 70 items
remaining. That premise is stale: all 77 items were decided on 10 Dec 2026
(Batch 1 ~16:47, Batch 2 ~17:12, Batch 4 ~17:55, Batch 3 by delegation ~20:21).
The walkthrough is complete; what remains is implementation of the decided
items. The D-05 call was made 11 Dec 2026 ~07:14 WAT (above). D-06 is prepared in `D06-BRIEF.md` (same format
as D-01): decided ("Branch then decide push"), branch built, review CLEAN,
push BLOCKED on a deploy key Peter must add to ORACLE-Agent. D-09 stays gated
on that push.
