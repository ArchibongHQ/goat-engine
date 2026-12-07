# Hermes Loop Import Plan — Optimising the Karpathy Loop from Hermes Agent's Self-Improving Loop

**Date:** 3 Dec 2026
**Status:** Plan for Peter's approval (decisions H1–H10 below; each to be approved, amended or rejected)
**Research:** Three parallel tracks, all read-only, all verified against primary sources.
- Track A — Hermes core loop, code-read at `NousResearch/hermes-agent` HEAD `403e2102` (cloned). `RESEARCH_A.md` (572 lines) in `~/workspace/scratch/hermes-loop-research-2026-12-03/agent-a-core-loop/`.
- Track B — GEPA/DSPy self-evolution + the 12-cycle experiment. `RESEARCH_B.md` (36 KB) in `~/workspace/scratch/hermes-loop-research-2026-12-03/agent-b-gepa-experiment/`; repo cloned (`NousResearch/hermes-agent-self-evolution`); GEPA paper arXiv:2507.19457 (ICLR 2026 Oral).
- Track C — Karpathy Loop gap analysis (read-only; no Loop/live/staging file modified). `RESEARCH_C.md` (495 lines) in `~/workspace/scratch/hermes-loop-research-2026-12-03/agent-c-karpathy-gap/`.

## 1. The structural complement (why this import makes sense)

Hermes captures learnings cheaply and automatically but **never checks whether they helped** (fire-and-forget; usage-decay only; no verdict, no scoring, no A/B). The Karpathy Loop checks rigorously (frozen evaluator, log-loss, bootstrap CI, minN gate) but **only learns when an experiment is deliberately proposed**. The importable direction is one-way: Hermes' **capture machinery** feeding into the Karpathy Loop's **evaluation machinery**. Capture cheap and automatic, then still grade it. Nothing in this plan lets a Hermes mechanism score, keep, or discard — that stays with the frozen evaluator.

## 2. Corrections to the secondary literature (verified against code)

These matter because the plan does not import claims that turned out to be wrong:
- There is **no `skill_generation` config key and no "disabled by default"** in current Hermes HEAD. `memory_enabled`/`user_profile_enabled` default TRUE; `background_review.enabled` is fail-open TRUE. The "disabled by default" claim is stale (old TOML config).
- **"Auto-generates a skill after 5+ repeated tool calls" is a paraphrase, not a mechanism.** The "5" is the foreground guidance threshold (a complex task = 5+ tool calls); the background trigger is 10 tool iterations. Skill creation is always a model decision.
- **"Convergence detection as a state machine" was NOT found in the core loop code.** Budgets and curator snapshot/rollback are real, but no file monitors capability deltas or terminates on plateau/oscillation. Do not import that claim as a Hermes fact. The stop rule in H6 below is therefore **our own design**, not a Hermes import.
- Trigger code has moved since the June 2026 ax study: it now lives in `agent/review_signals.py`, `agent/turn_finalizer.py`, `agent/turn_context.py`, `agent/turn_iteration_prep.py`.

## 3. Audit findings that shape the plan (from Track B's 12-cycle experiment)

- **F1 — Seed contamination beats ten cycles of optimisation.** Wrong reference attributes ("red eyes, green cap" vs correct "green eyes, no hat") sent Cycles 1–10 toward the wrong target; one seed correction in Cycle 11 beat them all. *Implication:* the frozen evaluator, the held-out-set definition and program.md are the Loop's seed. If any is wrong the Loop converges on the wrong target while its metrics look good, and no loop-internal check can detect it. → H10.
- **F2 — Same-model generation + evaluation plateaus.** Scores stuck at 6.0 for five cycles; an external evaluator alone did not break it; only switching the *generator* to a different model broke through to 8.0. *Implication:* keep the evaluator frozen and independent; the proposer must never grade its own work. → H11 (confirm/lock).
- **F3 — Silent context truncation corrupts the evaluator.** A `skill_md[:1500]` cut hid earlier cycles' notes; the evaluator then wrote confident, wrong analysis from a partial view. *Implication:* assert completeness of every input the evaluator sees. → H12.
- **F4 — The metric is not the goal.** CLIP 0.8614 was celebrated as a pass while three details were missing — a structural backend limitation, not a prompt problem. The score improved because the *backend* changed. *Implication:* a metric improvement that comes from a changed backend/assumption is not a model improvement; the evaluator must record what changed.
- **F5 — Human-in-the-loop works as one line of permission, not a rewrite.** A single line granting permission to recommend a backend switch was enough; the next cycle the evaluator proposed it as its own judgement. *Implication:* keep the human gate narrow and explicit (the weekly review already does this).

## 4. Decisions for approval

### Phase 1 — Quick wins (low risk, high ROI; land first)

**H1 — Lift the do-NOT-capture blocklist into program.md / experiment guidance. RECOMMEND: APPROVE.**
Hermes' review prompt forbids capturing environment-dependent failures, negative claims about tools, transient errors that resolved, one-off task narratives, and unresolved failures. The ax authors call it "highest ROI, lowest effort" — it prevents bad learnings at write time, cheaper than catching them at verdict time. Lift verbatim. Cost: a program.md edit (human-edited, as D1 requires). Risk: none to the evaluator; it only constrains what gets proposed.

**H2 — Apply the skill-update preference ladder + class-level umbrella discipline to the Loop's hypothesis/proposal store. RECOMMEND: APPROVE.**
Patch a loaded hypothesis → patch an umbrella → add a support file → only then create a new class-level item, never named after today's task/session. Counters knowledge-base sprawl. Cost: a program.md / experiment-guidance edit. Risk: low.

**H3 — Seed verification before a window runs. RECOMMEND: APPROVE.**
Before the Loop runs a window, verify the seed (frozen evaluator pin, held-out-set definition, program.md) against ground truth independently — a coding-agent check at the weekly review / Phase 2 gate, not a loop-internal check (F1: no loop-internal check can detect seed contamination). This directly protects against the wrong-target disaster. Cost: one checklist item at the review. Risk: none.

**H4 — Confirm and lock evaluator/generator separation as non-negotiable. RECOMMEND: CONFIRM.**
The evaluator is frozen and independent; the proposer never grades its own work; judgement is on held-out data the proposer never saw. This already exists in the design (Track C: EXISTS). This decision locks it as a rule that no future import may weaken. Cost: none (a restatement in program.md). Risk: none.

**H5 — Assert context completeness for the evaluator. RECOMMEND: APPROVE.**
Assert completeness of every input the evaluator sees; never pass a silently cut context; treat confident judgements from a partial view as suspect (F3). Implement as an engineering check in the evaluator harness (fail loudly on truncation, do not silently truncate). Cost: small harness change, in staging first. Risk: low.

### Phase 2 — Loop upgrades (build after Phase 1)

**H6 — Add a post-window background review fork (curator-shaped). RECOMMEND: APPROVE.**
Fills gap (a): nothing currently closes the loop between runs. After each Loop window, a fork (own context, never touches the active run / evaluator / program.md) reads the run log + experiment log and proposes candidate hypotheses for the next window, staged for the weekly review. Built using Hermes' isolation recipe (H8). Cost: one model fork per window (~30K-token equivalent in Hermes; in our runtime, one review pass per window). Risk: medium — mitigated by H8 (isolation) and by the fact that its outputs are proposals only, graded by the frozen evaluator.

**H7 — Add a GEPA-style reflective proposer (trace-reading, proposer-only). RECOMMEND: APPROVE.**
Fills gap (j), the top-ranked gap. A proposer that reads failed/discarded experiments' execution traces in natural language, diagnoses *why* a change failed, and proposes better candidates. It proposes only; keep/discard stays with the frozen evaluator. GEPA works with as few as 3 examples and optimises prompt/text only (no weight training). Cost: the reflection pass per proposal batch. Risk: medium — mitigated by keeping it proposer-only and by H4 (it never scores). Licence: DSPy + GEPA are MIT (importable cleanly).

**H8 — Use Hermes' background-fork isolation recipe for H6. RECOMMEND: APPROVE (as the implementation recipe for H6).**
Daemon thread after delivery; narrow dispatch-side tool whitelist (memory/skills only, plus read-only file reads — the read path must stay open or the whitelist starves the loop, per the measured denial storm: ~142 denials + ~204 refusals over 2 days); persistence detached; nudge intervals zeroed (no review-of-the-review); whole-review token budget; provenance marking (`background_review` vs `foreground`); dangerous commands auto-deny. Cost: part of building H6. Risk: low (it is the safety recipe, not a new capability).

**H9 — Add provenance + curator lifecycle for autonomous-pass writes. RECOMMEND: APPROVE.**
Mark autonomous-pass writes with provenance; the curator touches only agent-created items, never user/human-owned content; archive-never-delete; pinned exempt; snapshot-before-mutate with rollback. Gives the Loop a safe way to let an autonomous pass write while keeping human-owned content untouchable. Cost: part of building H6. Risk: low.

**H10 — Add a convergence stop rule (our own design, NOT a Hermes import). RECOMMEND: APPROVE.**
Fills gap (i). An in-run stop rule in program.md: stop after N consecutive noise-discards / same-family repeats / oscillation, reported as an event, not a failure. On a thin archive a full window is mostly noise discards. Track A proved Hermes does not have this as a state machine in the core loop, so this is designed here, not imported. Cost: a program.md rule + a counter in the run log. Risk: low.

### Phase 2b — Verification hardening (build with H7)

**H11 — Auto-revert with per-category verification. RECOMMEND: APPROVE.**
When a landed keep later regresses, revert if *any* category regresses (not just the aggregate), and never verify in quiet mode. Strengthens the existing revert path (benchmark → diagnose → patch → verify → revert already exists in staging). Cost: small harness change. Risk: low.

**H12 — Session mining that generates (not adopts) new benchmarks. RECOMMEND: APPROVE, generation only.**
Mine real run failures into new held-out benchmark cases in a fixed schema (id, prompt, validator, ground_truth, failure_example + source session id, with provenance). ADOPTION is a versioned evaluator bump by human decision only — never auto-adopt (see R3). This imports the generation half of Hermes' session mining while respecting the frozen-evaluator boundary. Cost: a mining pass per window. Risk: low (generation only).

## 5. NOT imported (rejected, with reasons)

- **R1 — LLM-as-judge as a scoring authority.** Breaks the frozen-evaluator principle (D8, non-negotiable). A generative judge can be gamed and cannot be hashed into the evaluator pin. Generative judgement may propose and explain, never score/keep/discard.
- **R2 — Auto skill generation writing the Loop's own instructions.** The Loop's "skills" are program.md + the plan + the transform allow-list (D1: human-edited only). Auto-writing there lets the loop rewrite its own rules. Import as proposed-only, staged for approval.
- **R3 — Session mining that auto-adopts new benchmarks.** The benchmark set is part of the frozen evaluator; auto-adoption lets the loop redefine "good" (Goodhart) and would pre-empt the pending weekly-review ruling on the held-out-set definition (n=96 vs 122). Generation only (H12); adoption is a human decision.
- **R4 — Darwinian Evolver code import.** AGPL-3.0. It may only ever be a black-box CLI subprocess, never imported. Not needed for H1–H12.
- **R5 — "Convergence detection as a Hermes state machine."** Not a Hermes fact (Track A verified it is absent from the core loop). Do not cite Hermes for it. The stop rule (H10) is our own design.
- **R6 — Hermes' fire-and-forget evaluation / usage-decay lifecycle.** Do not regress toward it. The Karpathy evaluator stays the judge; capture Hermes-style, grade Karpathy-style.
- **R7 — Hermes' shipped GEPA metric (keyword-overlap heuristic).** It rewards word overlap, not real improvement. Wire our own evaluator (log-loss) instead.

## 6. Licence and cost notes

- DSPy + GEPA + the agentic self-improvement skill: **MIT** — importable cleanly.
- Darwinian Evolver: **AGPL-3.0** — black-box CLI only, never imported. Not used by this plan.
- Hermes agent itself: **MIT** — the core loop mechanisms (review fork, curator, prompts) are importable as design; the plan imports the design, not the code, and adapts it to the Loop's Python harness.
- No GPU training anywhere (GEPA optimises text only, via API calls). No new signup, credential, or payment is needed for H1–H12. The review/proposer passes run inside the existing Muse runtime.
- Hermes' measured review cost (~30K tokens per fork) is a budgeting reference only; our per-window cost will be measured on the first H6 run and reported at the weekly review.

## 7. Sequencing

1. Peter approves H1–H12 (or amends/rejects individual items).
2. Phase 1 (H1–H5): program.md / guidance edits + the evaluator context-completeness check. Land in staging, verify, then land in live files at the Phase 1 exit review (which is still awaiting Peter).
3. Phase 2 (H6–H10): build the post-window fork + GEPA proposer + stop rule in staging; dry-run on the existing experiment log; report at the weekly review.
4. Phase 2b (H11–H12): verification hardening alongside H7.
5. Nothing in this plan changes the verifier, the frozen evaluator, the gate (n≥300), the provisional-keeps rule, or the weekly-review delegation. Those stand.

## 8. What this plan does not do

- It does not clone or fork the Hermes repos into G.O.A.T. (the design is ported, as with the autoresearch ratchet).
- It does not let the Loop rewrite program.md, the plan, or the evaluator.
- It does not add a daily Loop report (reporting stays weekly at the Sunday review, plus an immediate message if a real improvement lands or a gate trips).
- It does not change the 06:00 daily board pipeline.
