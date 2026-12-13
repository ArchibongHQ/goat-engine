# GOAT AI Karpathy Loop — program.md equivalent

**Status:** APPROVED (Peter, 3 Dec 2026 ~09:29 WAT — decision D1, all 18 cards as recommended).
**Source:** Karpathy Loop Implementation Plan §1 (3 Dec 2026) + standing rules.
**Role:** The human-edited instruction file the loop reads every run and never edits.
Any loop proposal contradicting this document is discarded by definition — the loop
optimises *inside* these rules, never *against* them. Edited by Peter (with a coding agent
drafting) only. The loop agent must never edit this file.

---

## 1.1 Objective (story-first)

> For each fixture, the story is the pick — the market whose line best matches the story's central estimate, among allowed markets with positive calibrated edge.

Success is measured **first** by hit rate against claimed confidence (calibration),
**second** by closing-line value (CLV), **third** by return. Expected value is a ranking input, never a
filter. There is no odds ceiling, no odds floor, no odds gate deciding a selection.

### 1.1.1 The primary objective, stated plainly (Peter, 3 Dec 2026 ~12:34 WAT)

> "All acquired markets for each fixture is priced, analyzed and considered
> during analysis to choose the best that the data supports with a repeated
> trend, pattern or expected event, bet market outcome."

This is the **PRIMARY OBJECTIVE** for the engine, the story selector and the
verifier, in line with GOAT AI's story-first objective to target hit rates.
Operative meaning: for each fixture, every market the pipeline acquired must be
priced, analysed and considered before a selection is made, and the selection is
the market the data best supports — a repeated trend, a pattern, or an expected
event. A market family is "considered" only when its lines were priced and
compared against the alternatives; a checklist key existing, or a family being
listed as evaluated, is not consideration. The loop judges its own market
coverage by what was priced and compared, never by presence alone. This
objective sits above the combined-score ranking: the score ranks the markets
that were priced; it does not excuse a market that was never priced.

## 1.2 Standing rules the loop must respect

| # | Rule | Source |
|---|---|---|
| R1 | Bookie Nigeria is the only fixture source. Other sources enrich only and never add fixtures. Booking is done on Nigeria Bookie. | Peter, 1 Dec |
| R2 | SRL (simulated) fixtures are NEVER acquired, analysed or booked. | Peter, 1 Dec |
| R3 | Rule 17: no Under markets. A would-be Under pick is pivoted to an Asian Handicap pick. | Plan §6 rule 13 / standing rules |
| R4 | Supported-only slips. A slip books short rather than padding with unsupported legs. | Standing rules |
| R5 | Flat 1-unit stakes. No Kelly, no confidence-weighted stakes until the 30-day fitted calibration exists. | Standing rules |
| R6 | Slip ceiling: 40 legs per slip (Bookie allows 50; the pipeline ceiling is 40, a maximum never a quota). | Standing rules |
| R7 | No diversity cap. The loop must never optimise for market diversity. | Peter, market-concentration fix, 3 Dec |
| R8 | No AGREE / MODIFY / REJECT labels. Plain selections or No bet with the reason. | Peter, 1 Dec |
| R9 | Unavailable data is recorded as "Not publicly available", never invented. | Standing rules |
| R10 | The market checklist (§6 rule 13) must be priced per fixture: Double Chance, Win Either Half, Result & Total Goals combos, Goal Bounds, To Qualify, Asian Handicap at every offered line, Asian Totals at every line (incl. whole-number Over 2 / Over 3 with the push as a refund), Both Halves Under 1.5 on both sides — each recorded evaluated-not-selected with a reason. | Peter, 1 Dec |
| R11 | Calibration: stated confidence is discounted by the interim implied-probability band map until ~30 scored days allow a fitted calibration; picks with implied probability below 30% can never anchor a slip; corner picks get a further ~4-point discount. | Peter, 1 Dec |
| R12 | The loop optimises for hit-rate accuracy under the approved objective — never for diversity, never by tuning to a specific output. | Task brief |

## 1.3 What "good" looks like (Karpathy's bar, translated)

Karpathy's run kept ~20 of ~700 experiments (~2.9% keep rate) and every kept change
was additive and transferred to a larger model. The GOAT AI analogue: most proposed
changes will be discarded, a small number will survive, and a surviving change must
(a) improve the metric on held-out scored picks, (b) survive the full test suite,
and (c) be explainable in plain English in the experiment log. A loop that keeps
everything is not learning; a loop that keeps nothing for weeks is telling us the
search space or the evaluator is wrong — that is the outer loop's signal.

## 1.4 The metric and the gate (plan §2, approved D2 / D15)

- **Primary gate metric: log-loss** on held-out scored picks, lower is better.
  RPS is reporting secondary. Calibration, CLV and hit-rate-vs-confidence are the
  published scoreboard around it.
- **Gate rule:** no weight moves below n ≥ 300 decisive rows, with bootstrap
  confidence intervals (1,000 resamples, seed 7); "the gate never auto-applies".
  Until 30 scored days exist, every "keep" is labelled **PROVISIONAL** — an
  improvement on a thin archive, not a fitted result. The label travels with the
  candidate to the weekly review.
- **Held-out set: cumulative (expanding window).** The held-out set is all decisive
  rows across all scored days from 2 Dec 2026 onward — never a single day, never a
  rolling window. The set only grows, never drops data, so a keep validated on it
  stays validated. The baseline (log-loss model vs market) is re-computed on the
  cumulative set and re-pinned at each Sunday weekly review. (Peter, 4 Dec 2026;
  implemented as evaluator v1.0.4, n=183 on 2+3 Dec.)
- **The loop must NEVER optimise for:** diversity; a specific output (market, slip
  shape, odds band, fixture count); ROI or profit directly (reported, never the
  gate); the evaluator itself (§7); closing prices it cannot see (no price-based
  feature fitted on non-closing averages — price replay forbidden).

## 1.5 The evaluator — prepare.py principle (plan §7, approved D8, non-negotiable)

The evaluator is four things, treated as one frozen unit, pinned at a version
recorded in every experiment-log entry:
1. The scored-picks archive (the historical DB — the evaluator reads ONLY the DB).
2. The scoring/calibration machinery (`calibration_gate.py`,
   `calibration_diagnostics.py`, `clv.py`, `closing_odds.py`, `backtest_harness.py`,
   `day30_fit_runbook.md`).
3. The Goal Verifier (E7 harness + frozen golden master).
4. The test suite (2,503 tests at last count, skipped=3).

**The loop agent MUST NOT touch the evaluator.** Not the DB schema, not the scoring
code, not the gate thresholds, not the verifier, not the test suite, not the golden
master, not the calibration tracker. A proposal touching any of these is discarded,
logged as a violation, and the run is flagged for human review.

### 1.5.1 Evaluator / generator separation (H4 — Hermes import, non-negotiable)

The evaluator is frozen and independent. The proposer never grades its own work.
Judgement is on held-out data the proposer never saw. A generative judge may
propose and explain, never score, keep or discard. This separation is
non-negotiable: it is the guard against the same-model plateau (Hermes
12-cycle experiment finding F2 — a generator grading its own output stalls and
self-congratulates). No future import may weaken it. Any proposal that lets the
proposer score its own change, or that routes a judgement through a model that
also proposed the change, is discarded as a violation under §1.5.

## 1.6 The editable surface (plan §4.2)

The loop may change ONLY, in priority order:
1. Scoring/selection weights and thresholds (e.g. the `combined_score`
   decomposition, the band-discount map values, the corner discount, pivot rules).
2. Feature inputs to scoring (which enrichment features feed the score, and how).
3. Story-selection logic (HALVES / GOALS / RESULT_HANDICAP / BTTS and per-fixture λ).
4. Calibration inputs — only as *proposals* for the 30-day fitted calibration; the
   interim band map itself is changed only by Peter's approval, never by the loop.
5. Slip compilation — which legs enter each slip, in what order, and how
   many legs are taken given the pool (rank key, take policy). Measured on
   the legs' individual outcomes (log-loss on the compiled legs), never on
   acca wins. The slip STRUCTURE (the 10 slips, their tiers, odds targets,
   leg caps as ceilings, the nesting cap, and supported-only eligibility)
   is a standing decision by Peter and is NEVER changed by the loop.

The loop may NEVER change: the objective (§1.1), the standing rules (§1.2), the
evaluator (§1.5), the fixture source, the market checklist's *coverage*, the slip structure (the 10 slips, their tiers, odds targets, caps, nesting cap, and supported-only eligibility), or any live file.

## 1.7 Experiment protocol (plan §4.3)

1. **Propose.** Maker reads the experiment log + this file, picks one change, writes
   it in plain English first (what, why, what it expects to move), then implements
   it in staging — one change, one experiment.
2. **Run.** Evaluated on the held-out scored-picks archive via the frozen evaluator.
   Fixed budget: **30 minutes wall-clock** per experiment. Exceed it → kill, record
   as crash/discard.
3. **Score.** The evaluator returns log-loss (primary) + the §2.1 scoreboard. The
   maker does not compute its own score.
4. **Keep or discard.** Improved log-loss with gate conditions met → the checker
   independently re-runs the evaluator on the same change; if it confirms, the
   experiment is recorded as **keep** and queued as a *candidate* for the weekly
   review. Equal or worse → **discard**, staging reverted. Crash → **crash**, logged.
5. **Log.** Every experiment lands in the experiment log in plain English with
   before/after numbers, whether kept or discarded. No experiment without a log
   entry counts.
6. **Repeat** until the scheduled window ends. No per-experiment human approval
   inside a run; human checkpoints are the daily scoring and the Sunday weekly review.

## 1.8 Comprehension debt (plan §6.1, approved D16)

Every experiment is logged in plain English with before/after numbers. Every *kept*
candidate reaching the weekly review carries a one-paragraph plain-English mechanism
explanation ("this change helps because…"). A change nobody can explain is held,
even if it works — an unexplained win is a future bug with a delay, not a result.

## 1.9 Promotion path (plan §11, approved D15)

Checker-confirmed keep → full suite green → evaluator confirmation → golden-master
regression clean → weekly review → **approval under §1.11** → the main agent/coordinator applies
(never the loop agent). Anything changing the objective needs Peter's explicit
approval as a separate decision. The loop never books, never sends, never posts.
Its only output is a proposal + evidence.

## 1.10 Proposal hygiene — what the loop must NOT capture, and how it updates the hypothesis store (Hermes import H1, H2)

### 1.10.1 Do-NOT-capture blocklist (H1)

Lifted from Hermes Agent's review prompt (`_DO_NOT_CAPTURE_BLOCK`, the most
mature part of its design). It prevents bad learnings at write time, which is
cheaper than catching them at verdict time. The loop must NOT propose, and must
NOT record as a learning in the experiment log or the hypothesis/proposal store:

1. **Environment-dependent failures** — a run that failed because of setup
   state (a missing file, a rate limit, an unconfigured credential, a fresh
   install, a broken API key). If a tool failed because of setup state,
   capture the FIX, never "this tool does not work" as a standalone constraint.
2. **Negative claims about tools** — "the evaluator does not work", "the DB
   is wrong", "the verifier is broken" as standalone constraints. A claim that
   a tool is broken is only a learning if it is verified against the tool's
   actual behaviour and recorded with the evidence.
3. **Transient errors that resolved** — a failure that cleared on retry, or a
   one-off timeout, is not a rule.
4. **One-off task narratives** — the story of a single session is not a
   reusable procedure. A learning must be generalisable to a class of task.
5. **Unresolved failures** — a run that ended without a working method must
   not be written up as a "reliable workflow". If it did not work, it is not
   a learning; it is a discard with the reason recorded.

A proposal that violates this blocklist is discarded at the propose step
(§1.7 step 1), before it consumes an experiment budget. The checker treats a
blocklist violation the same way it treats an evaluator-touching proposal: a
discard, logged with the reason.

### 1.10.2 Hypothesis-store update ladder (H2)

When a run produces a learning worth keeping, the loop updates the
hypothesis/proposal store in this preference order (Hermes' skill-update
preference ladder, adapted):

1. **Patch a currently-loaded hypothesis** — the hypothesis the run was
   testing or the one it most closely relates to.
2. **Patch an existing umbrella hypothesis** — the class-level hypothesis that
   covers this family of change.
3. **Add a support file** — a note, a worked example, or a reference under
   the governing hypothesis.
4. **Only then create a new hypothesis** — and it must be *class-level*.

Names must be class-level — never a session number, an experiment number, an
error string, a codename, or a `fix-X / debug-Y / audit-Z-today` session
artifact. Read before writing: before patching an existing hypothesis, the
maker must read the current text of that hypothesis in the same run; a
transcript quote does not count. Never delete a hypothesis here — overlap is
noted for the weekly review (the curator's job, not the proposer's). This
ladder counters hypothesis-store sprawl: without it, every run that succeeds
adds a new item and the store rots into duplicates, narrow one-offs and stale
guidance.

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
1. Any change to a standing rule Peter set — the story-first objective,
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

## 1.12 Targeted research trigger (Peter, 4 Dec 2026)

Research fires ONLY where the Loop is stuck on a METHOD question, never
where it is stuck on thin data. A component (a transform family) is
stuck when any of these holds on the experiment log:
- **T1 — direction refuted:** the family's most recent experiment on
  the largest-n held-out set made log-loss worse (delta_logloss > 0).
- **T2 — exhausted without signal:** >= 3 distinct (spec, snapshot)
  attempts, all discarded, best delta > -0.005. (A re-run of the same
  spec on the same snapshot is a reproduction, not a distinct attempt;
  machinery/control entries do not count.)
- **T3 — hypothesis refuted as stated**, recorded in refutations.json
  (hypothesis id + reason + evidence).
The trigger fires when the gate is met (n >= 300) or when a T-condition
holds — a T-condition IS a method block. Thin-data noise discards do not
fire; H6's "hold for re-test at n>=300" already covers them.
Research only ever PROPOSES. A research candidate carries the exact
transform, the expectation, the falsifier, and the sources (each with
applies_why); it is validated (H1 blocklist, H4 guard) and emitted
through H7 as STAGED_FOR_REVIEW, then graded by the SAME frozen
evaluator, gate, and checker as any other experiment. The research step
never scores, keeps, discards, or touches the evaluator, the DB, or the
gate (§1.5.1, non-negotiable).

---

*Document history: created 3 Dec 2026 by Slice D (Phase 1, Step 6) from plan §1 +
standing rules R1–R12, per approved D1. Human-edited only; loop read-only.
Hermes import Phase 1 (H1, H2, H4) added 3 Dec 2026 per Peter's approval of
decisions H1–H12 (decision sheet
~/workspace/user/files/goat-hermes-loop-import-decisions-2026-12-03.md); staged
in ~/workspace/scratch/hermes-import-phase1-2026-12-03/program.md, landing in
live files only at the Phase 1 exit review.
Primary objective §1.1.1 and weekly-review delegation §1.11 added 3 Dec 2026
per Peter's decisions (~12:34 WAT and ~11:47 WAT); staged in
~/workspace/scratch/karpathy-exit-review-prep-2026-12-03/program.md, landing in
live files only at the Phase 1 exit review.*

## 1.13 Current rules addendum (13 Dec 2026, Slice 6 re-pin disposition)

This addendum brings program.md level with the rules the engine actually
runs under. Where it conflicts with earlier sections, this section wins;
the loop still never edits this file.

- **C-plus every-fixture rule (Peter, 12 Dec 2026).** every fixture is
  analysed and the story selector assigns its market. Negative EV, value,
  confidence, thin-data, story or evidence labels are ranking penalties
  only — they never block analysis, assignment or slip fill-up; slips fill
  cleanest-first. A no-bet is only for kicked-off, no-markets, no-data or
  SRL fixtures. The loop must never propose reintroducing a blocking gate
  the C-plus rule removed; it may propose better penalty weights, measured
  on labelled vs clean rows (evaluator v1.1 by_shadow split).
- **Stale-odds gate removed (12 Dec 2026).** Analysis uses the day's
  acquired odds however old; booking live-checks only market-gone and the
  kickoff buffer. The stale-odds gate is not a loop variable.
- **Story-first, measured by regime.** Selections are story-assigned
  across every offered family; the same market may ship on two fixtures
  that genuinely tell the same story, but false concentration is a defect.
  Evaluator v1.1 reports legacy / story-first / C-plus regimes separately
  so a pooled improvement cannot hide a regime regression.
- **Evaluator v1.1 (13 Dec 2026).** evaluator v1.1 is a reporting layer
  over the frozen v1.0.5 arithmetic: regime, family, story (pivoted),
  shadow (thin-data), CLV with coverage, binary RPS (equal to Brier on
  win/lose rows, labelled as such) and counterfactual transforms. The
  gate is unchanged: log-loss primary, n >= 300, bootstrap 1,000 seed 7,
  checker confirmation, weekly-review promotion. CLV with zero joined
  coverage reports None — never imputed, never zero.
- **P2-201 disposition.** P2-201 (temp_shrink T=1.5, alpha=0.5) is a
  checker-confirmed KEEP, approved under standing delegation, landing
  HELD until a landing-surface test (confidence vs ranking) plus full
  suite and golden-master evidence exist. P2-203 is its component, never
  double-landed. P2-202 temperature-only is discarded. The queue of record
  is hypothesis_queue.json; every entry carries status, falsifier and
  next step.
- **H7 disposition.** H7-RT01 conditional_temperature is implemented as
  an allow-listed walk-forward transform (prior-day gap only, no
  same-day leakage) and graded by the same frozen evaluator; its own
  falsifier retires it if it beats neither raw nor global T=1.5.
  H7-RT02 (drop band_temperature) is accepted.
- **Re-pin disposition, 12-13 Dec.** The 12 Dec scored day (18 picks, 14
  decisive) is re-pinned into the held-out on 13 Dec 2026. The 13 Dec
  board is NOT in the held-out until canonical scoring lands in the DB;
  partial-cutoff audits never enter the evaluator. Per-day baseline rows
  are recomputed for every held-out day at each re-pin.
