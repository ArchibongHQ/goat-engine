# Program.md decisions — exact staged text for the Phase 1 exit review

**Source base:** `~/workspace/scratch/hermes-import-phase1-2026-12-03/program.md`
(Hermes Phase 1 H1/H2/H4 already included; md5 `10dbf9b86928ab6fd3ef2a63040733d9`).
**Staged merged file (base + these two decisions):**
`~/workspace/scratch/karpathy-exit-review-prep-2026-12-03/program.md`
(md5 `4f3d7e1bd1fc91a4c0f2f3859ecf6af7`, 256 lines; diff vs base shows only
the three insertions below). Land the merged file in one copy — do not apply
the Hermes program.md and this file separately, or the two landings clobber
each other.

---

## Decision (a) — Primary objective → new §1.1.1

**Decided by:** Peter, 3 Dec 2026 ~12:34 WAT (primary-objective clarification;
The main agent's restatement acknowledged with 👍).
**Insert after:** the §1.1 block, i.e. immediately after the line
"There is no odds ceiling, no odds floor, no odds gate deciding a selection."
and before "## 1.2 Standing rules the loop must respect".
**Exact text:**

```
### 1.1.1 The primary objective, stated plainly (Peter, 3 Dec 2026 ~12:34 WAT)

> "All acquired markets for each fixture is priced, analyzed and considered
> during analysis to choose the best that the data supports with a repeated
> trend, pattern or expected event, bet market outcome."

This is the **PRIMARY OBJECTIVE** for the engine, the story selector and the
verifier, in line with G.O.A.T.'s accuracy-first objective to target hit rates.
Operative meaning: for each fixture, every market the pipeline acquired must be
priced, analysed and considered before a selection is made, and the selection is
the market the data best supports — a repeated trend, a pattern, or an expected
event. A market family is "considered" only when its lines were priced and
compared against the alternatives; a checklist key existing, or a family being
listed as evaluated, is not consideration. The loop judges its own market
coverage by what was priced and compared, never by presence alone. This
objective sits above the combined-score ranking: the score ranks the markets
that were priced; it does not excuse a market that was never priced.
```

**Why it is worded this way:** Peter's words are quoted verbatim in the
blockquote. The operative paragraph is the decision's direct consequence: the
all-markets probe (3 Dec) found the checklist measured *presence* (the
`evaluated_families` key existing) rather than *coverage* (what was actually
priced and compared). The loop must not repeat that error. This text adds no
new rule beyond the decision — it states what the decision requires of the
loop's own judgement of coverage. It does not change §1.1, R10, or the
combined-score weights; the all-markets F3 score fix (which *would* touch
rule-22 weights) remains a separate, unapproved decision.

---

## Decision (b) — Weekly-review approval delegation → new §1.11 + §1.9 amendment

**Decided by:** Peter, 3 Dec 2026 ~11:47 WAT (weekly-review approval delegation).
**Insert after:** §1.10.2, i.e. immediately after the paragraph ending
"…the store rots into duplicates, narrow one-offs and stale guidance." and
before the `---` rule and the document-history footer.
**Exact text:**

```
## 1.11 Weekly-review approval delegation (Peter, 3 Dec 2026 ~11:47 WAT)

At the Sunday weekly review, **The main agent approves everything the Loop proposes and
implements by default**. This section amends §1.9's approval step: the review's
approval is exercised by the main agent by default, within the scope below. Peter
retains full visibility and revert rights — the review report lists everything
approved and implemented, for Peter to see and revert.

**Scope — default approval covers only gated keeps:** a candidate that passed
the frozen evaluator and the gate (§1.4), was checker-confirmed (§1.7 step 4),
and survived the full test suite and the golden-master regression (§1.9).
The main agent still verifies each keep (tests + review) before landing; a keep that
fails the main agent's verification is held, not landed.

**While the gate is not met, keeps are PROVISIONAL.** The gate is n ≥ 300
decisive rows; the pinned baseline is n = 96 < 300, so every keep is
provisional until the archive grows past the gate. The provisional label travels
with the candidate to the weekly review and to the landing record.

**Exceptions — these still come to Peter; default approval does NOT cover
them:**
1. Any change to a standing rule Peter set — the accuracy-first objective,
   the SRL guard, the 50-leg cap, no odds ceiling / floor / gate.
2. Any touch of the evaluator or the verifier — a proposal touching either is
   a violation under §1.5, discarded, not approved.
3. Anything needing money, a credential, or a signup.
4. Any keep whose mechanism the main agent cannot explain (§1.8) — an unexplained win
   is held, even if it works.

A keep that falls under an exception is listed in the review report as
"held for Peter" with the reason, and is not implemented until Peter decides
it. Nothing in this section lets the loop approve its own work, touch the
evaluator, or land in live files by itself — the loop agent still never writes
a live file (§1.6, §1.9).
```

**Consequential amendment to §1.9 (same landing, one line):**
in the promotion-path paragraph, replace
"regression clean → weekly review → **Peter's approval** → the main agent/coordinator applies"
with
"regression clean → weekly review → **approval under §1.11** → the main agent/coordinator applies".
Without this line the document contradicts itself (§1.9 demanding Peter's
approval per keep, §1.11 delegating it by default). The amendment is part of
decision (b), not a separate change.

**Document-history footer addition (same landing):**
append to the history note:
"Primary objective §1.1.1 and weekly-review delegation §1.11 added 3 Dec 2026
per Peter's decisions (~12:34 WAT and ~11:47 WAT); staged in
~/workspace/scratch/karpathy-exit-review-prep-2026-12-03/program.md, landing in
live files only at the Phase 1 exit review."

---

## What this does NOT decide

- The held-out-set definition (delivered grades vs retrospective halves-inclusive)
  — open decision for the review, see `EXIT_REVIEW_PREP.md` §3.
- The Phase 2 gate D13 — open decision for the review, see `EXIT_REVIEW_PREP.md` §3.
- The AH landing's evaluator re-pin (v1.0.0 → v1.0.1) and the Hermes H5 wiring
  (v1.0.1 → v1.0.2) — separate in-flight work; the landing checklist
  (`LANDING_CHECKLIST.md`) sequences the program.md landing against them.
