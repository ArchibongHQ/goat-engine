# G.O.A.T. Karpathy Loop — Implementation Plan

**Date:** 3 December 2026 (WAT)
**Author:** Agent D — synthesis + implementation plan
**Status:** DRAFT — for Peter's approval. Nothing in this plan is implemented; no code, cron, booking or login changes follow from it until approved.
**Inputs (read in full):**
- Agent A — Karpathy AutoResearch verification: `../agent-a-karpathy/report.md`
- Agent B — Sportradar + SportyBet endpoint probe: `../agent-b-endpoints/endpoints.md`
- Agent C — Data + database inventory: `../agent-c-inventory/inventory.md`

---

## 0. What this is, in one paragraph

Karpathy's AutoResearch is a ratchet, not magic: one editable file, one frozen evaluator the agent cannot touch, one scalar metric, a fixed time budget per experiment, and a keep-or-discard rule the loop cannot rewrite. Left running for ~2 days it ran ~700 experiments, kept ~20, and cut "time to GPT-2" from 2.02 h to 1.80 h (~11%) on a project Karpathy already considered well-tuned. This plan ports that ratchet to G.O.A.T.: the "editable file" becomes the engine/selection/scoring code in staging; the "frozen evaluator" becomes the scored-picks archive + scoring/calibration machinery + Goal Verifier + test suite, which the loop agent must never touch; the scalar metric is log-loss (per approved D15), with calibration, CLV and hit-rate-vs-confidence as the scoreboard around it. A second, outer loop watches the inner loop's search patterns and changes *how* it searches — the Bilevel idea — but only after the inner loop is proven on the archive. Everything lands in live files only through the existing human gates: the 06:30 daily scoring and the Sunday weekly review, with Peter's approval for anything that changes the objective.

## 1. The `program.md` equivalent — the objective and the standing rules

Karpathy's `program.md` is the human-written instruction file the agent reads every run and the human iterates on. G.O.A.T.'s equivalent is **plan §1 plus the standing rules below**. It is a document, not code, and it is edited by Peter (with Jarvis drafting), never by the loop agent. Any loop proposal that contradicts this section is discarded by definition — the loop optimises *inside* these rules, never *against* them.

### 1.1 Objective (plan §1, accuracy-first)

> Select, for each fixture, the market most likely to win at honest odds.

Success is measured **first** by hit rate against claimed confidence (calibration), **second** by closing-line value (CLV). Expected value is a ranking input, never a filter. There is no odds ceiling, no odds floor, no odds gate deciding a selection.

### 1.2 Standing rules the loop must respect

| # | Rule | Source |
|---|---|---|
| R1 | SportyBet Nigeria is the only fixture source. Other sources enrich only and never add fixtures. Booking is done on Nigeria SportyBet. | Peter, 1 Dec |
| R2 | SRL (simulated) fixtures are NEVER acquired, analysed or booked. | Peter, 1 Dec |
| R3 | Rule 17: no Under markets. A would-be Under pick is pivoted to an Asian Handicap pick. | Plan §6 rule 13 / standing rules |
| R4 | Supported-only slips. A slip books short rather than padding with unsupported legs. | Standing rules |
| R5 | Flat 1-unit stakes. No Kelly, no confidence-weighted stakes until the 30-day fitted calibration exists. | Standing rules |
| R6 | Slip ceiling: 40 legs per slip (SportyBet allows 50; the pipeline ceiling is 40, a maximum never a quota). | Standing rules |
| R7 | No diversity cap. The loop must never optimise for market diversity. | Peter, market-concentration fix, 3 Dec |
| R8 | No AGREE / MODIFY / REJECT labels. Plain selections or No bet with the reason. | Peter, 1 Dec |
| R9 | Unavailable data is recorded as "Not publicly available", never invented. | Standing rules |
| R10 | The market checklist (§6 rule 13) must be priced per fixture: Double Chance, Win Either Half, Result & Total Goals combos, Goal Bounds, To Qualify, Asian Handicap at every offered line, Asian Totals at every line (incl. whole-number Over 2 / Over 3 with the push as a refund), Both Halves Under 1.5 on both sides — each recorded evaluated-not-selected with a reason. | Peter, 1 Dec |
| R11 | Calibration: stated confidence is discounted by the interim implied-probability band map until ~30 scored days allow a fitted calibration; picks with implied probability below 30% can never anchor a slip; corner picks get a further ~4-point discount. | Peter, 1 Dec |
| R12 | The loop optimises for hit-rate accuracy under the approved objective — never for diversity, never by tuning to a specific output. | Task brief |

### 1.3 What "good" looks like (Karpathy's bar, translated)

Karpathy's run kept ~20 of ~700 experiments (~2.9% keep rate) and every kept change was additive and transferred to a larger model. The G.O.A.T. analogue: most proposed changes will be discarded, a small number will survive, and a surviving change must (a) improve the metric on held-out scored picks, (b) survive the full test suite, and (c) be explainable in plain English in the experiment log. A loop that keeps everything is not learning; a loop that keeps nothing for weeks is telling us the search space or the evaluator is wrong — that is the outer loop's signal (see §6).

---

## 2. The objective metric — and what it must never optimise for

### 2.1 Primary metric: log-loss (approved D15)

Per approved decision D15 (3 Dec decision sheet), **log-loss is the primary gate metric**; RPS is demoted to reporting secondary. The loop's keep/discard decision is made on log-loss measured on the held-out scored-picks archive, with the following as the published scoreboard around it:

| Metric | Role | Current state (Agent C) |
|---|---|---|
| **Log-loss** | **Primary gate metric** — keep/discard decision | 2 Dec: 0.5960 (G.O.A.T.) vs 0.5982 (market); 1 Dec calibration block reports n=0 decisive by its field definition |
| Calibration (hit rate vs claimed confidence, by band) | First success measure (plan §1) | 2 Dec: n=96 decisive rows; claimed edge +1.46% vs realised −8.49%, edge gap −9.95 pp (SE 4.47 pp); verdict "market beat G.O.A.T." |
| Brier score | Reporting secondary | 2 Dec: oracle 0.1999 vs market 0.1967 (skill −0.0164) |
| CLV (closing-line value) | Second success measure (plan §1) | 1 Dec coverage 0.0% (0/134 picks); 2 Dec 22.4% (28/125), mean +1.8%; sharp CLV 1 Dec 20 picks mean −3.92%, 2 Dec 7 picks mean −4.79% |
| Hit rate / ROI per market family, odds band, direction, pivot, thin-data | Diagnostics, never the gate | 226 graded picks total: 1 Dec 65 W / 61 L / 2 push (51.6%, ROI −12.0%); 2 Dec 68 W / 28 L / 2 push (70.8%, ROI −8.7% — not comparable: 97/125 picks at odds <1.30 and 26 halves picks ungradeable) |
| Slip-level outcomes | Reporting only | Scored as wholes in `scores.json` |

### 2.2 The gate rule (from the existing calibration gate)

The existing gate already states the discipline the loop inherits: **no weight moves below n ≥ 300 decisive rows**, with bootstrap confidence intervals (1,000 resamples, seed 7 in the 2 Dec gate file), and "the gate never auto-applies". The loop's evaluator applies the same rule: a candidate change is *kept in staging* only if it improves log-loss on held-out data with the gate's minimum-n and CI conditions met; it is *promoted to live* only through §10 (weekly review + Peter's approval). Until 30 scored days exist, the fitted calibration stays out of reach and the interim band map stays in force.

### 2.3 What the loop must NEVER optimise for

- **Diversity.** No diversity cap, no diversity bonus, no penalty for market concentration. The 3 Dec market-concentration probe found concentration is largely a scoring-bias artefact to be fixed at the engine level (Option A + Option E, approved); the loop must not re-introduce a diversity objective through the back door.
- **A specific output.** Never tuning to produce a particular market, slip shape, odds band or fixture count.
- **ROI or profit directly.** ROI is reported, never the gate — a high-ROI fluke on 226 picks is noise, and optimising for it invites overfitting to two thin days.
- **The evaluator itself.** See §7 — the loop agent must not touch the evaluator, the verifier, the test suite, or the scoring code. Any proposal that edits those is discarded and logged as a violation, not evaluated.
- **Closing prices it cannot see.** No price-based feature may be fitted on adamgbor's non-closing averages (price replay forbidden, enforced by the `price_basis` flag in the DB) or on any odds history that does not exist (see §8.1).

---

## 3. The five building blocks, mapped to G.O.A.T.

Agent A established that the "five building blocks" are Addy Osmani's "Loop Engineering" (7 June 2026, building on Boris Cherny and Peter Steinberger) — **not Karpathy's** — and that the article which popularised them alongside the Karpathy story changed the list: it substituted **Verifier** for **Worktrees** and dropped **memory/state** entirely. The mapping below is honest about that: it uses Osmani's real list, keeps the article's Verifier as a genuine G.O.A.T. block (it is load-bearing here), and restores the two dropped blocks rather than pretending the article's five were Osmani's.

| # | Osmani's block | G.O.A.T. mapping | Status |
|---|---|---|---|
| 1 | **Automations** — schedule; discovery + triage by themselves; the heartbeat that makes a loop a loop rather than one run | The existing crons: 06:00 daily run, 06:30 scoring, 12:00 midday refresh, 22:00 night-before early pass, Sunday weekly review. The loop itself runs as a scheduled job in staging (Phase 1–3), never as an ad-hoc session. | **Exists** — reuse, do not rebuild |
| 2 | **Worktrees** — parallel agents don't collide (separate checkout per agent) | **Staging directories, not git worktrees.** G.O.A.T. has no git repo; the equivalent is the standing rule already in force: every agent gets its own staging directory and its own slice, no shared writable resource (AGENTS.md, 2 Dec lesson — parallel builders running the full suite at once OOM-killed one). The loop's worktrees are `~/workspace/scratch/karpathy-loop-*/` staging folders plus per-experiment subdirectories; live files are read-only to the loop. | **Exists as a convention — formalise it for the loop** (see §5.4) |
| 3 | **Skills** — project knowledge written once, read every run ("the conventions, the build steps, the 'we don't do it like this because of that one incident'") | The plan docs themselves: `daily-oracle-plan/` (plan §1, §6 rule 13, stake-booking guide, day-30 fit runbook) plus this plan document. The loop agent reads the plan + this document at the start of every run; the plan is the skill. | **Exists** — this plan becomes part of it |
| 4 | **Plugins / connectors (MCP)** — plug into tools you already use; "the difference between an agent that says 'here is the fix' and a loop that opens the PR…" | Telegram (delivery + ledger), SportyBet Nigeria API (fixtures/odds/results), Sportradar (gismo enrichment today; Soccer API trial in Phase 1), OddsPapi (sharp closes, quota-capped). Note the G.O.A.T. difference: connectors here are *data* connectors, not *action* connectors — the loop never books, never sends, never posts. Its only output is a proposal + evidence. | **Exists for data; deliberately absent for action** |
| 5 | **Sub-agents** — one has the idea, a different one checks it; "the most useful structural thing in a loop, by far… the model that wrote the code is way too nice grading its own homework" | **Maker vs checker split, enforced by role, not by hope.** The loop agent (maker: fast, cheap) proposes a change and runs it in staging. A separate checker — a different agent/session, slow and strict — re-runs the evaluator independently and reviews the diff before anything is recorded as "kept". The maker never grades its own homework; the checker never proposes changes. This mirrors the existing G.O.A.T. practice of fan-out with a coordinator verifying. | **To be built in Phase 1** |
| 6 | **Memory / state** (Osmani's "sixth thing", dropped by the article) — "a markdown file or Linear board holding what's done and what's next; the model forgets everything between runs so the memory has to be on disk and not in the context"; "the spine of the whole thing" | The **experiment log** (§5.5) + the **calibration tracker** (`hidden_files/calibration_tracker.json`, currently 2 rows) + the **historical DB** (§8). The experiment log is a plain-English, append-only record on disk: every experiment, its before/after numbers, keep/discard, and why. Tomorrow resumes from the log instead of restarting. | **To be built in Phase 1** |
| — | *(Article's substitution)* **Verifier** — the gate: test, type check, lint or build that automatically rejects bad work | The test suite (2,503 tests, full suite) + the evaluator (§7) + the Goal Verifier (E7 harness + frozen golden master). Osmani has no separate verifier block — verification is the checker sub-agent's job plus `/goal`'s independent evaluator model. In G.O.A.T. the verifier is genuinely a separate block because the Goal Verifier is a distinct, frozen artefact with its own harness. The mapping keeps it, and says so, rather than claiming Osmani listed it. | **Exists** — to be frozen for the loop (§7) |

**Honest differences from Osmani's list, stated plainly:** (1) no git worktrees — G.O.A.T. has no git repo, so isolation is by staging directory, not by checkout; (2) memory/state is restored as a first-class block, not dropped; (3) the verifier is promoted to a block, which is the article's edit, not Osmani's; (4) connectors are read-only for the loop — Osmani's connectors act in the world (open the PR, ping the channel), but the G.O.A.T. loop's only act is a proposal, because booking/sending are Peter-gated human actions.

---

## 4. The inner loop

Karpathy's loop, verbatim from the README: *"It modifies the code, trains for 5 minutes, checks if the result improved, keeps or discards, and repeats."* `program.md` spells out the mechanics: tune `train.py` → `git commit` → run → read the metric → if improved, advance the branch keeping the commit; if equal or worse, `git reset` back. Every experiment is a commit; the branch is the experiment log.

### 4.1 The G.O.A.T. translation

| Karpathy | G.O.A.T. inner loop |
|---|---|
| `train.py` (single editable file, 630 lines) | The engine/selection/scoring code **in staging** — a single, named, versioned copy of the pipeline code under the loop's staging directory. One change per experiment. |
| `prepare.py` (fixed evaluator, read-only) | The evaluator (§7): scored-picks archive + scoring/calibration machinery + Goal Verifier + test suite. **Read-only to the loop agent. Never edited, never reconfigured, never re-pointed.** |
| `program.md` (human-written instructions) | §1 of this plan + the standing rules (§1.1–1.2). Edited by Peter/Jarvis only. |
| `val_bpb`, lower is better | Log-loss on held-out scored picks, lower is better (§2.1). |
| Fixed 5-minute budget; kill after 10 min, treat as failure | Fixed budget per experiment (see §4.3). A run that exceeds its budget or crashes is a discard, recorded as such — never retried silently, never edited into passing. |
| `results.tsv` (commit / val_bpb / memory / status / description; keep / discard / crash) | The experiment log (§5.5): experiment id / change description / before-log-loss / after-log-loss / status (keep / discard / crash) / plain-English rationale. The log is the branch. |
| ~12 experiments/hour, ~100 overnight | Staging throughput target, not a promise: the loop runs unattended in staging on a schedule; volume is whatever the evaluator can score honestly. Speed is never bought by weakening the evaluator. |

### 4.2 What the loop may change (the editable surface)

The loop proposes changes **only** to, in priority order:

1. **Scoring/selection weights and thresholds** — e.g. the `combined_score` decomposition (Edge / Confidence / LowVar), the band-discount map values, the corner discount, the pivot rules. (This is where the 3 Dec market-concentration probe found the live defects: Edge dead in 93/99 comparisons, Confidence ≈ 0.30×raw_prob deciding 68/99 near-ties, LowVar a raw-probability step function — the loop's first natural hunting ground, *after* the approved Option A + E fixes land.)
2. **Feature inputs to scoring** — which enrichment features feed the score, and how (e.g. pi-ratings, form, rest, injuries), within the feature-discipline rules (approved D6).
3. **Story-selection logic** — the story selector (HALVES / GOALS / RESULT_HANDICAP / BTTS) and its per-fixture λ, within the approved Option E scope.
4. **Calibration inputs** — only as *proposals* for the 30-day fitted calibration; the interim band map itself is changed only by Peter's approval, never by the loop alone.

The loop may **never** change: the objective (§1), the standing rules (§1.2), the evaluator (§7), the fixture source, the market checklist's *coverage* (it may propose better pricing of a family, never dropping a family from the checklist), or any live file.

### 4.3 Experiment protocol (one iteration)

1. **Propose.** The maker reads the experiment log + §1, picks one change, writes it in plain English first (what, why, what it expects to move), then implements it in staging — one change, one experiment.
2. **Run.** The change is evaluated on the held-out scored-picks archive via the frozen evaluator. Fixed budget per experiment: **30 minutes wall-clock** (not Karpathy's 5 — G.O.A.T. evaluation is a backtest replay, not a 5-minute train; the budget is set so a runaway experiment is killed, not nursed). Exceed it → kill, record as crash/discard.
3. **Score.** The evaluator returns log-loss (primary) + the §2.1 scoreboard. The maker does not compute its own score.
4. **Keep or discard.** Improved log-loss with the gate conditions met (§2.2) → the checker independently re-runs the evaluator on the same change; if it confirms, the experiment is recorded as **keep** and the change is queued as a *candidate* for the weekly review. Equal or worse → **discard**, staging reverted to the pre-experiment state. Crash → **crash**, logged with the failure.
5. **Log.** Every experiment lands in the experiment log (§5.5) in plain English with before/after numbers, whether kept or discarded. No experiment without a log entry counts.
6. **Repeat.** The loop continues until its scheduled window ends or it is stopped. There is no "ask the human whether to continue" inside a run — Karpathy's "NEVER STOP" applies *within* a scheduled staging run; the human checkpoints are the daily scoring and the Sunday weekly review (§10), not per-experiment approval.

### 4.4 Keep-rate expectations (calibrated, not promised)

Karpathy kept ~20/700 (~2.9%); Lutke kept enough of 37 experiments overnight to gain 19% on an internal model. G.O.A.T. should expect a **low single-digit keep rate** and plan the weekly review around it: most weeks, the loop will produce a handful of candidates or none. A week with zero keeps is a normal outcome, not a failure — it is evidence the current engine is hard to beat on the current archive, which is itself informative. Conversely, a sudden high keep rate is a red flag (evaluator leak, overfitting to 226 picks, or a broken gate) and triggers the outer loop (§6) and a human look before any promotion.

### 4.5 Isolation (the Worktrees block, G.O.A.T. form)

- One staging directory per loop run; one experiment subdirectory per iteration; no shared writable resource between the maker, the checker, and the daily pipeline.
- The full test suite is run only by the checker (or serialised through the coordinator), never by two agents at once — the 2 Dec OOM lesson (parallel full-suite runs killed a builder) applies here with force.
- Live files (`~/workspace/goals/daily-oracle-report-pipeline/files/`, `~/workspace/daily-runs/`) are **read-only** to every loop agent, in every phase, until Phase 4 promotion — and then only by Jarvis/the coordinator under Peter's approval, never by the loop agent itself.

---

## 5. The outer (bilevel) loop

### 5.1 What the Bilevel paper actually showed

"Bilevel Autoresearch: Meta-Autoresearching Itself" (arXiv:2603.23420, Qu & Lu, v1 24 Mar 2026, v2 2 Jun 2026) adds a meta-loop on top of Karpathy's inner loop. Its headline: the outer loop achieved a **5× improvement over the inner loop alone (−0.045 vs −0.009 val_bpb)**. Agent A verified the arithmetic (0.045/0.009 = 5.0×) but also verified the error bars that matter: **n=3 repeats per group**, Group C SD ±0.030 (67% of its mean), a single benchmark (50M parameters, RTX 5090, 300-second budget), and the authors' own limitation that "three repeats per group is insufficient for rigorous statistical comparison" (n ≥ 10 needed). The 5× is the paper's reported headline, **not a statistically confirmed finding**. Treat it as exploratory evidence that an outer loop *can* help, not as a promised multiplier.

### 5.2 What the outer loop actually did (the mechanism worth copying)

The paper's Level 1 is the standard inner loop. Level 1.5 (every 5 inner iterations) adjusts search *parameters* — freeze stalled parameters, redirect diversity — but cannot change proposal logic; tellingly, it did *worse* than the bare inner loop (−0.006 vs −0.009), because it froze `TOTAL_BATCH_SIZE` after a failed *increase* and blocked the decrease direction entirely. Level 2 (every 2 outer cycles) does a 4-round LLM dialogue that researches and writes a **brand-new search mechanism as code**, import-validates it, and injects it at runtime. The decisive discovery was reducing `TOTAL_BATCH_SIZE` from 2^19 to 2^17–2^18, worth −0.039 to −0.065 val_bpb — roughly 5–8× any single change the inner loop found — which Groups A and B both missed because the LLM's default search path tries a batch-size *increase* first (an implicit "larger batch is better" bias). The three generated mechanisms were: a **Tabu Search Manager** (tabu list of recently visited regions — stop re-proposing the same changes), a **Multi-Scale Bandit Proposer** (balances exploration/exploitation across parameters at different scales), and **Systematic Orthogonal Exploration** (forces exploration of orthogonal dimensions). The abstract's summary is the design principle: the mechanisms work "by breaking the inner loop's deterministic search patterns, forcing exploration of directions the LLM's priors systematically avoid."

The G.O.A.T. analogue of the paper's Group A failure mode is already visible in our own data: the inner loop, given the same state, will generate nearly the same proposals every time — the paper records up to **22 consecutive discards** from repeating the same two changes. The outer loop exists to notice that pattern and break it.

### 5.3 The G.O.A.T. outer loop (design)

The outer loop runs **less often and more slowly** than the inner loop, and it never touches the engine directly. Its inputs are the experiment log and the inner loop's search trace; its outputs are changes to *how the inner loop searches*:

1. **Trace analysis (every outer cycle).** Read the experiment log: which change families were proposed, in what order, with what keep/discard pattern? Flag: (a) repeated proposals of the same change family (the tabu signal), (b) long discard streaks on one family (the stuck signal — the paper's 22-consecutive-discards pattern), (c) families never proposed at all (the unexplored-directions signal — e.g. if the loop never touches story selection, or never touches a market family), (d) keeps clustering in one family (the overfitting signal).
2. **Mechanism proposals.** On a stuck or unexplored signal, the outer loop proposes a *search mechanism*, not an engine change — in the paper's spirit: a tabu list (do not re-propose a change family discarded N times in a row), a bandit-style allocation (spend more experiments on families with a better keep rate, but reserve a fixed share for unexplored families), or an orthogonal sweep (force one experiment per cycle from a family the loop has never tried). Parameter-only tweaks (freeze a parameter, nudge a threshold) are Level 1.5: allowed, but recorded as such, and never mistaken for a mechanism change — the paper showed they can actively hurt.
3. **Validation.** A proposed mechanism is itself validated: run the inner loop with the new mechanism for a fixed window and compare its keep-rate and log-loss improvement against the previous window. A mechanism that does not improve the inner loop's *search* is discarded like any other experiment. The outer loop does not get a free pass because it is "meta".
4. **Cadence.** Outer cycles run **weekly**, aligned with the Sunday weekly review — not continuously. The inner loop generates the evidence; the outer loop reads it once a week; Peter reviews both at the same checkpoint (§10). This is deliberately slower than the paper (Level 2 every 2 outer cycles) because our evaluator is starved (226 graded picks) and a fast outer loop would overfit to noise.

### 5.4 What the outer loop must never do

- Never edit the evaluator, the objective, or the standing rules. It changes *search*, not *truth*.
- Never "fix" a stuck inner loop by weakening the gate, lowering the minimum n, or redefining the metric. A stuck loop with a strict gate is honest; a moving loop with a weakened gate is self-deception.
- Never recurse without approval. The paper explicitly leaves "full recursive self-application to future work" — an outer loop improving the outer loop is out of scope for this plan. If the outer loop itself gets stuck, that is a human decision at the weekly review, not a third loop.

---

## 6. Safety: comprehension debt, cognitive surrender, and the risk the article dropped

Agent A verified that "comprehension debt" and "cognitive surrender" are **Addy Osmani's words, not Karpathy's** (Loop Engineering, 7 June 2026), and that the article drops the first of Osmani's *three* risks. All three apply to G.O.A.T. and all three get a countermeasure in this plan.

### 6.1 Comprehension debt

> "The faster the loop ships code you did not write, the bigger the gap between what exists and what you actually get. That's comprehension debt and a smooth loop just makes it grow faster unless you read what the loop made." — Osmani

**Countermeasure — the experiment log as a comprehension instrument, not a paper trail.** Every experiment is logged in plain English with before/after numbers (§5.5): what changed, why, what it was expected to do, what it actually did, keep or discard. The log is written for a human who was not in the room. In addition: every *kept* candidate that reaches the weekly review carries a one-paragraph plain-English explanation of the mechanism ("this change helps because…"), and the review does not approve a change nobody can explain. If a change works but nobody understands why, it is flagged as such and held — an unexplained win is a future bug with a delay, not a result.

### 6.2 Cognitive surrender

> "When the loop runs itself it's very tempting to stop having an opinion and just take whatever it gives back. I called that cognitive surrender. Designing the loop is the cure when you do it with judgement and the accelerant when you do it to avoid thinking, same action, opposite result." — Osmani

**Countermeasure — the weekly review is the human decision point, and it is a decision, not a rubber stamp.** The loop never lands a change in live files by itself. Every promotion requires: full suite green + evaluator confirmation + Peter's approval (§10). The review's job is to form an independent opinion: does this change make sense given the football, not just the numbers? The loop's numbers are evidence for a human judgement, not a substitute for it. Peter's standing posture — decide from the research, present each decision for approval — is the operating mode here, not an aspiration.

### 6.3 The risk the article dropped: verification is still on you

> "Verification is still on you. A loop running unattended is also a loop making mistakes unattended… 'done' is a claim and not a proof." — Osmani

This matters more for G.O.A.T. than the other two, because the evaluator is thin (226 graded picks) and the cost of a bad promotion is a live board Peter bets from. Countermeasures: the evaluator is frozen and untouchable (§7); the checker independently re-runs every keep; the gate's minimum-n and bootstrap-CI rules apply to every candidate; and the golden master regression (E7 harness, §7.3) runs on every candidate so a "better" board that breaks the verifier's behaviour is caught before it reaches the review. A loop that is wrong unattended is worse than no loop — the plan budgets human review as a first-class cost, not an afterthought.

---

## 7. The evaluator — and the prepare.py principle

Karpathy's `prepare.py` holds `evaluate_bpb`, "the ground truth metric", and `program.md` forbids touching it: "Modify `prepare.py`. It is read-only. It contains the fixed evaluation, data loading, tokenizer, and training constants." The rationale, in the article's paraphrase: if the agent could touch it, "it would just make the test easier instead of making the model better."

### 7.1 What the G.O.A.T. evaluator is

The evaluator is four things, treated as one frozen unit:

1. **The scored-picks archive** — the historical DB (§8): fixtures, verdicts, grades, outcome rows, closing prices, calibration_daily. The evaluator reads *only* the DB, never raw run-folder JSONs.
2. **The scoring/calibration machinery** — the existing code that computes log-loss, Brier, calibration bands, edge gap, CLV and the gate (`calibration_gate.py`, `calibration_diagnostics.py`, `clv.py`, `closing_odds.py`, `backtest_harness.py`, `day30_fit_runbook.md`). Frozen at a pinned version for the loop; any change to it is a human decision logged as an evaluator version bump, with the experiment log noting which evaluator version scored each experiment.
3. **The Goal Verifier** — the E7 harness + frozen golden master (1 Dec corrected board, 124 verdicts, status KNOWN_FAILING). Every candidate change is run through the verifier regression: a candidate that improves log-loss but changes verifier behaviour on the frozen board is flagged, not silently promoted.
4. **The test suite** — full suite (2,503 tests at last count, skipped=3) must be green for any candidate to reach the weekly review. The suite is the "build that automatically rejects bad work" in the article's verifier block.

### 7.2 The prepare.py principle (non-negotiable)

**The loop agent MUST NOT touch the evaluator.** Not the DB schema, not the scoring code, not the gate thresholds, not the verifier, not the test suite, not the golden master, not the calibration tracker. If a loop agent proposes a change to any of these, the proposal is discarded, logged as a violation, and the run is flagged for human review. This is the single most important rule in the plan: a loop that can rewrite its own test will always pass it, and the pass will mean nothing. The evaluator is versioned and pinned; evaluator changes happen only by human decision, outside any loop run, with a version bump and a note in the experiment log.

### 7.3 Evaluation splits (so the loop cannot overfit to 226 picks)

With only 226 graded picks, a single train/test split is fragile. The evaluator uses:

- **Held-out scored picks:** the most recent scored day(s) are held out from any fitting the loop does; a candidate is scored on held-out picks it did not tune against. As scored days accumulate, the holdout grows.
- **External-corpus backtest:** the mechanical estimator replays against `external_matches` (football-data closes, adamgbor results-only with price replay forbidden, Football Charts rates-only) as a *secondary* check — a candidate that improves G.O.A.T.'s own picks but collapses on 36,064 settled football-data matches is suspect, not confirmed. The backtest is a stand-in for agent judgement (its own words), so it can veto, never approve on its own.
- **Counterfactuals:** `outcome_rows` (1,377 rows 1 Dec + 993 rows 2 Dec) answer "what would the 2nd choice have done" for the two scored days; for older data the answer is recorded as "not available", never invented.
- **Golden-master regression:** the E7 harness re-runs the frozen 1 Dec board through the verifier on every candidate.

Until the archive reaches the 30-day / n≥300 gate, every "keep" is explicitly labelled **provisional** — an improvement on a thin archive, not a fitted result. The label travels with the candidate to the weekly review.

---

## 8. Phase 1 — Build the historical database + evaluator isolation + inner loop in staging

Phase 1 is all staging, all read-only on live files. It has three workstreams in a strict order: **(A) the odds-forwards constraint first, then (B) the historical DB, then (C) evaluator isolation and the inner loop.** The order matters: the DB's shape is decided by what can actually be backfilled (§8.1), and the loop cannot run until the evaluator it is scored against exists and is frozen.

### 8.1 Step 0 — Accept the odds constraint (decides the shape of everything)

Agent B's headline finding, stated plainly: **no probed source can backfill SportyBet's historical odds. Odds can only be built forwards from the pipeline's own daily captures.**

- SportyBet E2 returns settled scores after completion but `markets: []` — the odds are gone.
- `eventResultList` has no odds fields at all.
- Sportradar Odds Comparison removes odds 24 hours after completion (official FAQ) and covers main markets only — no corners/cards/halves/specials.
- Gismo has no odds anywhere.
- Therefore the database's odds columns can only be populated **forwards** from the daily pipeline's own E2 captures (already stored per run day since 30 Nov 2026). Any model that needs historical odds must wait for the forward archive to mature, or be fitted on Sportradar model probabilities instead (Probabilities package, sales-only trial — not a substitute for odds, and not to be confused with them).

**Standing forward-capture rule (new, for approval):** every day's E2 board + every day's `eventResultList` pull is archived the same day (results within 24 h, while the index is fresh — Agent B observed `totalNum` instability suggesting the index decays live, so same-day capture is the reliable path). After ~30–90 days this becomes the only SportyBet odds+outcomes history in existence for G.O.A.T. It is the asset; protect it.

### 8.2 Step 1 — FREE: SportyBet results backfill, ~6–12 months ($0, no key, do first)

From Agent B's acquisition plan, in order:

1. `sportResultOption` (1 GET) → freeze the tournament tree (796 tournaments; note the Nigeria/NPFL ids — `sr:category:532` "Nigeria" → "Premier League").
2. `eventResultList` day-by-day backwards from 2 Dec 2026, `pageSize=100`, `pageNum=1..N` **until a page returns no events** — never trust `totalNum` (observed: identical 30 Nov query returned `totalNum: 1121` with 28 Nov matches at ~08:15 WAT and `totalNum: 193` with 30 Nov matches at ~08:20 WAT). Paginate to exhaustion, dedupe by `eventId`, re-pull a day to confirm before treating it as complete. Expect ~180 days × ~2–11 pages/day ≈ **~400–2,000 GETs**. Retention bracketed: present 2026-06-01 (totalNum 140), empty 2025-11-30 and 2024-08-03 — exact cutoff unpinned (see §11).
3. For every returned `eventId`, one E2 call → settled score + **half-time splits** (`gameScore`), tournament/category ids, venue. ~40k–90k GETs (free but slow; polite rate, curl-with-retries pattern, resumable by date, over days). Optional: skip E2 where `eventResultList` already gives the full-time score; E2's added value is the half splits + venue + team ids. Note E2's retention is a happy accident, not a contract — it returned scores for Aug 2024 matches on 3 Dec, but that could end at any time, so this step runs promptly while it works.
4. **Yield:** every SportyBet football result for ~6–12 months with FT + HT scores, keyed by the same `sr:match:` ids the pipeline already uses — directly joinable to past and future daily boards. **No odds, by construction.**

### 8.3 Step 2 — FREE: gismo current-season stats for every league in scope ($0, no key)

1. From Step 1's eventIds (or the daily sweep), take each match's `match_info` → `season_id`.
2. `stats_season_fixtures/{season_id}` (1 call per season, cached) → full season fixture list with results + half scores; plus the other `stats_season_*` queries per season (tables, goals, O/U, team stats, top scorers/assists, injuries).
3. Per-team `stats_team_info` / `stats_team_averagesquad` / `stats_team_nextx` for form features.
4. **Yield:** rich per-match/per-team/per-season stats for the **current season only** (gismo verified current-season only — `match_info` returns "No such match" for Mar 2025 and Aug 2024 matches; how to discover past season ids is unknown). **Caveat:** gismo is Sportradar's widget backend, not a licensed API — bulk use should be checked against its terms, and it must never be the only copy of anything (it can disappear or change without notice). The official Soccer API (Step 3) is the licensed route for the same data; treat gismo as enrichment, not as the system of record.

### 8.4 Step 3 — TRIAL ($0): Sportradar Soccer API — validate shape, pull focused history

1. Create a Marketplace account; add the **Soccer API** trial (self-serve). Do **not** start with Odds Comparison (its data expires in 24 h; it cannot backfill anything).
2. First ~50 calls on discovery: `Competitions` → confirm **NPFL presence** (unverified — see §11; the decisive test is one call, needs a trial key) and the exact competition ids for every league G.O.A.T. books; `Competition Seasons` for those leagues → confirm the 3-season window per league.
3. Bulk (~90–180 calls) on `Season Summaries` for the focused league set (top European leagues + NPFL + the long tail that actually appears on SportyBet) × current + 2 previous seasons → all matches + match-level stats, back to ~2023/24 for most leagues (some competitions to 2007).
4. **Trial budget (verified from primary docs):** 30 days, 1,000 requests per rolling 30 days, 1 QPS, per API product. The full catalogue (~650 competitions × 3 seasons ≈ 1,950 Season Summaries calls) does **not** fit in one trial; the focused set (~90–180) fits comfortably. Per-match `Summary`/`Timeline` at scale (tens of thousands of calls) needs a production quota. The trial is a proof-of-integration allowance, not a backfill allowance.
5. **Yield:** a licensed, structured stats/outcomes archive 2–3 seasons deep for the leagues that matter, plus a verified answer on NPFL-in-Soccer-API.

### 8.5 Step 4 — PAID (quote-only): Sportradar production — only if Steps 1–3 prove the need

Request a sales quote scoped to Soccer API (Base + Extended Historical package if the 3-season window is insufficient — its depth is unstated, so the quote request must ask for the year range per competition in writing), **excluding** Odds Comparison (no backfill value) and Probabilities (only if model probabilities are wanted as an odds substitute). Pricing beyond trial is quote-only; third-party estimates (~$10k–$30k+/mo, ~$25k+/yr) are **not vendor-confirmed and must not be planned around**. With a production quota, the remaining bulk jobs become possible: full-catalogue Season Summaries (~1,950 calls), then per-match `Summary`/`Timeline` where lineups/events matter.

### 8.6 Step 5 — Build the historical database (Agent C's sketch, adopted)

**Engine:** SQLite or DuckDB, single-file store, versioned schema, migrations, no server. (Agent C's recommendation; the A4 Postgres product schema is overkill for a single-user backtest store, but its `fixtures`/`selections`/`slips` table *shapes* are the compatibility target if the loop must share the multi-user service later. DuckDB is already the named tool for archangel Parquet in the D3 design.)

**Schema (14 tables, from Agent C §12 — adopted as the build spec):**

| Table | Grain | Notes |
|---|---|---|
| `fixtures` | 1 row / fixture / day | `fixture_id` (`sr:match:`), run_date, home/away, league, country, kickoff_wat, source, `is_synthetic`, `in_events_json`, board_version, early_pass |
| `offered_odds` | 1 row / fixture / market / outcome | Odds acquired/booked/close; pointer to source `events.json` sha256, not the blob |
| `verdicts` | 1 row / fixture / board version | Full verdict fields incl. `score_breakdown` (JSON), `p_win`/`p_draw`, pivoted, thin_data, `evaluated_families`, rationale, schema_version, `goal_verifier`, `flag_for_review` |
| `slips` / `slip_legs` | 1 row / slip; 1 row / leg | Slip name, run_date, code, `code_empty` (record empty strings, do not drop the row), legs, booking-journal pointer |
| `results` | 1 row / fixture | FT + **HT** scores (the HT fields are what make halves picks gradeable — see gap 6 below), source, second source, fetched_at, status, missing_reason |
| `pick_grades` | 1 row / pick | Grade (win/loss/push/half_win/half_loss/ungraded), profit_units, `not_gradeable_reason` (nullable — this is how the halves hole gets surfaced, not hidden) |
| `outcome_rows` | 1 row / fixture / candidate | Load `outcome_rows.json` verbatim; the counterfactual table |
| `closing_prices` | 1 row / fixture / market | Close odds, close source, CLV log/pct, per-pick coverage flag (so CLV 0% days stay visible) |
| `enrichment_features` | 1 row / fixture / source / as-of | Normalised out of `enrichment_v2.json`, keyed so the evaluator can test "pick with vs without enrichment" |
| `external_matches` | 1 row / match | Three corpora in one shape, with a **`price_basis` flag** (`closing_avg` / `closing_b365` / `avg_non_closing` / `pinnacle_close` / `none`) and licence + provenance pointer. The flag enforces the adamgbor no-price-replay rule in queries, not just in docs |
| `external_prices` | 1 row / match / market / book (archangel only) | Parquet-backed or chunked; never loaded whole; populated only if archangel is downloaded |
| `calibration_daily` | 1 row / scored day | Flattened `calibration_tracker.json` `days[]` — **this table is the loop's scoreboard** |
| `gate_decisions` | 1 row / review | Load `gate_2026-12-02.json` as row 1 (accept: false, n=0, minN 300) |
| `golden_master` | 1 row / frozen board | Pointer table (master version, board hash, manifest sha256, status KNOWN_FAILING), not a copy of 177 MB |
| `ingest_log` / `api_calls` | 1 row / load / call | Rows loaded/dropped + drop reason, sha256, API/endpoint, quota cost, calls remaining — closes the quota-blindness gap |

**Loader (one script, idempotent, canonical paths only):** run-folder JSONs → fixtures/verdicts/slips/results/pick_grades/outcome_rows/closing_prices, normalising the verdict schema drift (1 Dec raw lacks B1 fields; only `verdicts_v6_corrected.json` has them; 2–3 Dec use `run` instead of `schema_version`) and flagging `board_version` and empty codes; `databases/` lakes → `external_matches` (with `price_basis` + licence flags); `calibration_tracker.json` → `calibration_daily`; golden-master manifest → `golden_master` pointer row. Every load writes `ingest_log` with row counts and drop reasons (so the 1-row blank-FTR drop and the 35,970 adamgbor dedup drops are recorded, not silent). Never ingest from `builds/` or `scratch/` — canonical paths only (the adamgbor double-count trap: naive `lake/**/*.csv` returned 405,776 rows because `adamgbor_features.csv` sits in the same tree; the lake is 202,888 rows, the features file is a sidecar).

**Seed data (verified by Agent C, re-measured from disk):**

| Source | Rows | What it can / cannot do |
|---|---|---|
| G.O.A.T. own boards (1–3 Dec) | 259 selections, 226 graded picks; outcome_rows 1,377 + 993 | All families at SportyBet acquisition odds; only 2 scored days; CLV 0% / 22.4% |
| football-data.co.uk CSVs | 38,675 rows; 36,064 settled (2122–2526) | 1X2 / O-U 2.5 at closes on 21 divisions; **AH columns empty in all 36,064**; no Pinnacle |
| adamgbor lake | 202,888 rows, 38 divisions, 2000–2026 | Results + non-closing averages; **price replay forbidden**; stats only on 21 divisions |
| Football Charts | 76,991 matches, 92 leagues, to 2026-07-05 | Halves/goal-timing rates only; **no odds**; stale by design |
| archangel | **Not downloaded** — code + synthetic fixtures only | 1X2 / AH / O-U Pinnacle closes + movement, 63,597 matches, 2018–2026, **only if downloaded** (licence gate first) |
| Golden master | 1 day, 124 verdicts, 177 MB, KNOWN_FAILING | Regression lock, not a dataset |

**Retention:** in the DB (queryable, kept indefinitely): fixtures, verdicts, grades, outcome rows, closing prices, calibration_daily, gate decisions — kilobytes per day. In the DB as pointers + hashes: `events.json` (90–186 MB/day), `raw/gismo/` (2,859 files/day), enrichment blobs, report HTMLs. Nothing in the DB expires before 30 scored days exist; the files (not the DB) are the growth problem (~1.5–2 GB/day; 30 days ≈ 45–60 GB; 143 GB free on a 150 GB volume today).

**Gaps the DB build must close (Agent C §11, carried as build requirements):** (1) no queryable store at all; (2) two scored days is not a backtest — plan the first loop iterations around the external corpora + mechanical backtest, not G.O.A.T.'s own picks; (3) no historical SportyBet odds (§8.1); (4) AH has zero historical evidence — download archangel (licence gate first) or AH rules stay unevidenced; (5) candidate-level outcomes only for 2 days; (6) halves picks ungradeable (26/26 on 2 Dec) — the DB must store raw HT/FT goals so halves can be graded, or the loop flies blind on its most-selected story (HALVES was 138/179 stories on 2 Dec); (7) CLV mostly unmeasurable — closing-price ingestion with per-pick coverage flags; (8) schema drift across days; (9) version sprawl (only the delivered board version per day is scored); (10) enrichment unconsolidated; (11) licences unresolved for both Kaggle corpora (carry licence/provenance per row-source so a later decision can quarantine a corpus without rebuilding); (12) quota blindness (OddsPapi remaining unknown, <237 — log every external call with cost); (13) no retention policy; (14) duplicate/staging copies inflate naive counts.

### 8.7 Step 6 — Evaluator isolation + inner loop in staging

1. **Pin the evaluator** (§7) at a version; record the version in every experiment-log entry. The evaluator reads only the DB.
2. **Build the inner loop in staging** on the recorded 2–3 Dec data: maker + checker roles (§3, block 5), fixed 30-minute experiment budget (§4.3), experiment log (§5.5), staging-directory isolation (§4.5).
3. **Dry-run the loop end-to-end on the archive before it is allowed to propose live candidates:** a fixed number of trial experiments (e.g. 20) run purely to validate the machinery — that the evaluator scores, the checker re-runs, the log records, discards revert, and a deliberately-bad change is rejected. A loop whose machinery cannot reject a bad change is not ready.
4. **Baseline measurement first:** before any experiment, record the baseline log-loss / calibration / CLV on the held-out archive under the *current* engine. Every later "improvement" is measured against this pinned baseline, not against a moving target.

### 8.8 Phase 1 exit criteria

- [ ] Historical DB built and loaded with the seed data above; loader idempotent; `ingest_log` complete.
- [ ] SportyBet results backfill (Step 1) complete or explicitly time-boxed with coverage recorded per day.
- [ ] Gismo current-season stats loaded (Step 2) with terms check recorded.
- [ ] Sportradar trial decision made (Step 3: go / defer) and, if go, NPFL presence answered.
- [ ] Evaluator pinned, versioned, and verified to reject a deliberately-bad change.
- [ ] Inner loop dry-run complete in staging; experiment log working; baseline pinned.
- [ ] No live file touched. (Verified by inspection, not by assertion.)

---

## 9. Phase 2 — Run the inner loop on the archive

- The inner loop runs in staging on the historical DB + held-out scored picks, on its schedule (overnight windows, mirroring Karpathy's ~100-experiments-while-you-sleep pattern at whatever volume the evaluator honestly supports).
- Candidates are **queued, not promoted**: each keep is checker-confirmed and logged, then waits for the Sunday weekly review.
- The loop's first hunting ground is the known defect surface (the 3 Dec market-concentration probe's ten defects, esp. D1/D2/D3/D6) — but the loop is not *told* to fix those defects; it is told the objective and the editable surface, and its proposals are judged on the metric. (Telling it the answer would be tuning to a specific output.)
- **Phase 2 exit criteria:** a stable keep/discard pattern over at least two weekly cycles; at least one checker-confirmed keep *or* a documented finding that the current engine is not beatable on the current archive (both are reportable outcomes); no evaluator violation logged; the experiment log readable end-to-end by a human who was not in the room.

## 10. Phase 3 — The outer loop

- The outer loop is built only after Phase 2 has produced a real search trace to analyse — an outer loop with no trace to read is speculation.
- Weekly cadence, aligned with the Sunday review (§5.3): trace analysis → mechanism proposal (tabu / bandit / orthogonal, in the paper's spirit) → validation window → keep/discard the mechanism itself.
- Level 1.5 parameter tweaks are allowed but labelled as such and never mistaken for mechanism changes.
- No recursion (no loop improving the outer loop) without a separate approval.
- **Phase 3 exit criteria:** at least one outer-loop cycle completed with a mechanism validated or discarded on evidence; the inner loop's discard-streak pattern measurably changed (or a documented finding that it did not, with the reason).

## 11. Phase 4 — Live deployment, with the weekly review as the gate

- A candidate reaches live files **only** through this path: checker-confirmed keep → full suite green → evaluator confirmation → golden-master regression clean → weekly review → **Peter's approval** → Jarvis/coordinator applies the change to live files (never the loop agent) → the next daily run scores it in the 06:30 scoring.
- **Anything that changes the objective** (§1) needs Peter's explicit approval as a separate decision — the loop can propose an objective change as a *discussion item* for the review, but it cannot implement one, and no approval of a candidate implies approval of an objective change.
- After promotion, the change is scored on live scored days like any other engine change; if live results contradict the staging result, the change is reverted at the next weekly review and the discrepancy is logged as an experiment in its own right (staging-vs-live divergence is data, not embarrassment).
- The loop never books, never sends, never posts. Its only live-adjacent effect is a proposal in the review.

---

## 12. Post-mortem result review — the human checkpoints

The loop's experiment log feeds both existing checkpoints; no new meeting is created.

### 12.1 The 06:30 daily scoring (measurement, not judgement)

- Each morning the pipeline scores yesterday's board (results fetched ~03:19–03:23 UTC; scoring runs 06:30 WAT) and appends a row to `calibration_daily` in the DB.
- The scoring step also appends the day's picks to the held-out archive, so the evaluator's holdout grows by one day at a time. The loop's next run sees a slightly larger archive — the ratchet tightens daily.
- The daily scoring does **not** approve or reject loop candidates. It measures. Judgement is weekly.

### 12.2 The Sunday weekly review (judgement — the human decision point)

- **Inputs:** the week's experiment log (keeps + discards + crashes, with before/after numbers), the week's `calibration_daily` rows, the outer-loop trace analysis (Phase 3+), and any candidate queued for promotion — each with its plain-English mechanism explanation (§6.1).
- **Decisions made here:** approve / defer / reject each queued candidate; approve / defer / reject each outer-loop mechanism; whether the loop's search pattern needs a human redirect (e.g. "spend next week on story selection, not scoring weights"); whether the objective (§1) needs revisiting (a separate decision, §11).
- **Outputs:** the decision sheet updated (approve/defer/reject per candidate), the experiment log annotated with the decisions, and the loop's brief for the next week (which families to explore, which to rest).
- **First weekly review:** Sunday 6 December 2026 (the already-scheduled first weekly review) — Phase 1 progress is reported there, not candidates (no candidate can exist before the evaluator is pinned).

---

## 13. Risks and failure modes

| Risk | How it shows up | Mitigation in this plan |
|---|---|---|
| Evaluator overfitting to 226 picks | High keep rate on the archive, collapse on live days | Held-out splits (§7.3); external-corpus veto; provisional label until n≥300; live-vs-staging divergence logged |
| Loop rewrites its own test | Any proposal touching the evaluator | Prepare.py principle (§7.2): discard + log as violation + flag run for human review |
| Comprehension debt | Kept changes nobody can explain | Plain-English log + mechanism paragraph per keep (§6.1); unexplained wins held |
| Cognitive surrender | Review becomes a rubber stamp | Review is a decision with approve/defer/reject per candidate (§12.2); independent-opinion expectation (§6.2) |
| Stuck inner loop (22-discard pattern) | Repeated proposals, long discard streaks | Outer loop tabu/bandit/orthogonal mechanisms (§5); weekly trace analysis |
| Outer loop overfits to noise | Mechanisms churn weekly on a thin archive | Weekly cadence only; mechanisms validated like experiments (§5.3); no recursion |
| Odds history never matures | Forward archive too thin for price-based features | Accept the constraint (§8.1); price-based features wait; Sportradar probabilities as a labelled substitute only |
| Gismo / SportyBet endpoints change or gate | Backfill stalls mid-Phase 1 | Licensed route (Soccer API) is the system of record; gismo is enrichment-only; polite rates; resumable by date |
| Archangel licence stays unclear | AH replay permanently unevidenced | AH rules stay unevidenced and labelled as such; no AH claim without evidence (§8.6 gap 4) |
| OddsPapi quota burns | Sharp-CLV checks eat the 250/month cap | Reserve OddsPapi for live sharp checks only; log every call with cost (§8.6); on-disk closes preferred |
| Scope creep into live deployment | Loop agent touches live files "just to test" | Read-only enforcement (§4.5); promotion path only via §11; Phase 1 exit criterion verified by inspection |

---

## 14. What could not be verified — open questions (carried from A, B and C, not facts)

### From Agent A (Karpathy research)
1. **X posts, read directly.** x.com is policy-blocked in this environment. Karpathy's announcement post (status `2030371219518931079`, 7 Mar 2026), his results post (`2031135152349524125`, 10 Mar 2026) and Lutke's post (`2030771823151853938`, 8 Mar 2026) were verified via verbatim archived copies / verbatim quotes in reputable secondary sources, not by reading X. A direct read of those three status IDs is the single highest-value confirmation step if X access becomes available.
2. **The Fortune article, read directly.** fortune.com is blocked here. Verified via the y0.exchange mirror and concordant secondary citations of the same headline/author/date/URL.
3. **Live star count via the GitHub API.** `api.github.com` returned HTTP 403. The 100,978-star figure (3 Dec 2026) comes from a direct fetch of the repo page.
4. **"More than 80,000 stars by early April"** (TechTimes / Mogaz). Contradicts three concordant 66k sources; treated as unverified.
5. **First-night experiment counts.** 83 vs 89 vs 126 across sources; unresolved — depends on which session/run is counted.
6. **Lutke's 19% as an independently reproducible result.** Self-report on internal data, no published technical details, no independent reproduction.
7. **The Bilevel 5× as a robust effect.** n=3 per group, Group C SD ±0.030 (67% of its mean), single benchmark, Group D confound, authors' own limitations. Headline, not a confirmed finding.
8. **"A model he had tuned by hand for two decades."** Overstatement vs Karpathy's own words (two decades refers to the practice of manual optimisation, not this model).
9. **The five-blocks / honest-part material as Karpathy's.** It is Osmani's (June 2026); the article's five differ from Osmani's five (verifier in, worktrees and memory out).
10. **Whether Karpathy used the phrase "The Karpathy Loop".** No evidence found; the naming is Fortune's.

### From Agent B (endpoints)
11. **NPFL in the Sportradar Soccer API** (trial or any package). Coverage matrix loads as an empty JS table; third-party pages claim coverage; sportradar.com consumer pages show NPFL fixtures — proving NPFL is in Sportradar's data universe, not which API package/tier carries it or whether a trial key can see it. Decisive test (1 call, needs a trial key): `Competitions`, search for Nigeria — first job in Phase 1 Step 3.
12. **Exact `eventResultList` retention cutoff.** Bracketed only: present 2026-06-01, absent 2025-11-30. Pinning it needs a binary search over ~6 months (~8 more day-probes).
13. **Per-tournament `eventResultList` filtering via GET.** The site's POST body supports `tournamentId`; the GET variant ignored it (EPL-filtered GET returned empty). Whether GET accepts a differently-named param, or only POST supports it, is unverified (POST was forbidden by the probe task).
14. **Depth of the `Soccer Extended Historical` package.** Marketplace names it; no year range is published anywhere found.
15. **Production pricing.** Quote-only; no list prices exist. Third-party estimates are not vendor-confirmed.
16. **Whether E2 returns scores older than Aug 2024.** No older eventId was available to test.
17. **Gismo past-season discovery.** No endpoint found listing past seasons; past-season gismo pulls are blocked on knowing old season ids.
18. **OC Prematch bookmaker list for soccer / whether SportyBet is a configured book.** Unverified; moot for backfill (24 h deletion).

### From Agent C (inventory)
19. **OddsPapi remaining quota.** Last known 13 used / 237 remaining as of 1 Dec ~22:30 WAT; the true remaining on 3 Dec is unknown and lower. Do not quote 237 as current. (Also: per-run call counting does not exist yet.)
20. **Archangel licence.** Status unclear (no licence text on the dataset page, checked 1 Dec); dataset not downloaded. Proceeds under Peter ruling 4; the licence gate must flip to permissive with licence text before download.
21. **Adamgbor licence.** Unverified; proceeds under Peter ruling 4.
22. **3 Dec figures are a snapshot.** All 3 Dec counts are as of ~09:15–09:45 WAT 3 Dec (last file mtimes ~08:12 WAT); the 3 Dec run was in progress, no results/scores yet.
23. **The D3 results-database design referenced in the brief does not exist as a schema document.** The design that exists (`goat_databases_integration_design.md`) is an integration design for the three external datasets with zero `CREATE TABLE` statements. The 14-table schema in §8.6 is Agent C's sketch, adopted here as the build spec — it is a design proposal, not a verified prior artefact.

### Consequences for the plan
- Nothing in §14 is load-bearing for Phase 1: the DB build, the evaluator freeze and the inner-loop dry run do not depend on any open question. Items 11–13 and 19–20 are the first things Phase 1 resolves (NPFL test, cutoff binary search, quota reconciliation, licence gates) and their answers are recorded in the experiment log / ingest log when they land.
- If item 11 (NPFL in the Soccer API) comes back negative, Step 3's focused pull drops NPFL and NPFL history stays on the free SportyBet-results route only — the plan does not assume it.

---

## 15. Decision points

The companion **decision sheet** (`decision-sheet.md`, same directory) lists the numbered decision cards for Peter's approval, each with recommendation, what it changes, what it risks, and the approve / defer / reject choice — modelled on the 3 Dec engine & verifier decision sheet. The plan does not proceed past Phase 1 Step 6 (inner-loop dry run) without the Phase 1 cards approved; Phases 2–4 are separate approval points at the weekly review.

---

## Appendix — source map (where every load-bearing claim comes from)

| Claim | Source |
|---|---|
| Repo, 630 lines, 100,978 stars, 700/20, 11%, QK-norm 1.15, prepare.py untouchable, program.md, NEVER STOP | Agent A §1–§3 (repo page, README, program.md, Karpathy 10 Mar 2026 post via verbatim archive) |
| Lutke 37 experiments, 19%, 0.8B vs 1.6B | Agent A §4 (Fortune + concordant secondary sources; X post not read directly) |
| Bilevel 5×, n=3, ±0.030, mechanisms, batch-size discovery | Agent A §5 (arXiv:2603.23420 v2, read in full) |
| Five blocks are Osmani's; verifier-for-worktrees swap; memory dropped; comprehension debt / cognitive surrender are Osmani's; "verification is still on you" dropped by the article | Agent A §6–§7 (Osmani, Loop Engineering, 7 Jun 2026, read in full) |
| No historical SportyBet odds; eventResultList ~6–12 mo, totalNum unstable; E2 to Aug 2024, markets: []; gismo current-season only; Soccer API 3-season window, ~1,950 vs 1,000 trial, focused ~90–180; OC 24 h removal; quote-only pricing; NPFL unverified | Agent B §1–§5 (live probes 3 Dec + primary Sportradar docs) |
| No DB; 4.4 GB flat files; 226 graded picks; 28 days short of 30-day calibration; football-data 21 divs / 38,675 rows / 36,064 settled; golden master 177 MB KNOWN_FAILING; CLV 0% / 22.4%; 14-table sketch; archangel not downloaded; adamgbor price replay forbidden; halves ungradeable 26/26 | Agent C §1–§12 (re-measured from disk 3 Dec) |
| Plan §1 objective; standing rules; D15 log-loss primary; 06:30 scoring; Sunday weekly review (first 6 Dec) | G.O.A.T. standing context (MEMORY.md / plan docs) |
