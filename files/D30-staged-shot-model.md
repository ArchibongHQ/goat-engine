# D30 — Staged shot model (framing now; full model only with shot-location data)

**Status:** DESIGN ONLY. No code changed, no stage rates fitted, no λ changed.
**Date:** 3 Dec 2026 (WAT).
**Decision:** D30, approved by Peter Archibong 3 Dec 2026 — "[Q5] Staged shot model (block → target → conversion) — framing now, full model with shot data" (`~/workspace/user/files/goat-engine-verifier-decisions-2026-12-03.md`).
**Author:** Builder F (design docs), G.O.A.T. Phase 1 engine build.
**Staging:** `~/workspace/scratch/phase1-engine-build/slice-f-design-docs/`

## 0. What this document is

This document adopts the **framing** of the staged shot model now and specifies the full model as a later build gated on shot-location data. It states:

- the three stages and what each one means (§2),
- what can be done now with the aggregates already in the packets (§3),
- what the full spatial IRT needs and why it waits (§4),
- where formation (Q4/D17) and game-state (Q8/D19) effects slot in — per stage, not as bolted-on adjustments (§5),
- and the hard boundary: the stages price a **shot**, not a match — the match λ still comes from the Dixon–Coles grid, with the staged model informing the attack/defence rates that feed it (§6).

## 1. Sources

| Source | What it contributes |
|---|---|
| Das & Mondal 2026, arXiv:2612.00732, "A Spatial Hierarchical Item Response Theory for Soccer Shot Outcomes" | The model: a realised shot proceeds through three conditional stages — avoiding a defensive block, reaching the target, converting an on-target shot into a goal — so the terminal goal probability is the product of three stage-specific probabilities; hierarchical spatial item-response models with separate spatial random fields per stage; stage-specific player/team/formation/home/game-state effects. Verified on arxiv.org/abs/2612.00732 by the arXiv probe (probe §Q5). Applied to eleven seasons of English Premier League shot data. |
| arXiv probe 2, 3 Dec 2026, §Q5 (`~/workspace/research_notes/goat-arxiv-probe-20261203/ARXIV_PROBE_20261203.md`) | Mapping onto G.O.A.T.: adoptable now is the staged *framing* (shots → shots on target → goals as three observed rates); the full spatial IRT is not implementable today; do not import EPL-only stage estimates; the stages price a shot, not a match. |
| NE30 objective design §3.1 (`~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne30-objective-design/OBJECTIVE_DESIGN.md`) | λ construction: one Dixon–Coles score matrix per fixture; λ_h, λ_a from xG first, else attack/defence vs league mean with shrinkage; every market probability is a sum over cells of the one grid. The staged model feeds the attack/defence rates that produce λ — it does not replace the grid. |
| Q4 / D17 (Ruiz-Menárguez & Badiella 2026, arXiv:2602.16830) | Formation effects — offensive formations → modest possession/corner gains, limited goal impact. Slots in per stage (§5). |
| Q8 / D19 (Maia et al. 2023, arXiv:2312.04338) | Game-state effects — red card → goal intensity −30%+; losing by 1 → +10%, by 2 → +20%. Slots in per stage (§5). |
| Q7 / D18 (Baron et al. 2023, arXiv:2308.01523) | Off-target shots carry skill signal — two-thirds of all shots; the shots input must not discard them. Directly supports the staged framing: off-target shots are informative *because* they are stage-2 failures, not noise. |
| D25 (approved) / Q18 | League points/position never a rating input — the staged rates are built from shot events, not league position. |

## 2. The three stages

A realised shot proceeds through three conditional stages. The terminal goal probability for a shot is the **product** of the three stage probabilities:

```
P(goal | shot) = P(avoid block | shot) × P(on target | unblocked) × P(goal | on target)
```

| Stage | What it measures | Whose skill it is |
|---|---|---|
| **1. Avoid the block** | P(a shot is not blocked by a defender) | Attacker's shot selection + release speed; defender's positioning and block rate. |
| **2. Reach the target** | P(an unblocked shot is on target) | Shooter's accuracy — this is where off-target shots carry signal (Q7/D18): a shot that misses by a foot is a different shooter from one that misses by five yards, and both are different from a shot on target. |
| **3. Convert** | P(an on-target shot becomes a goal) | Shooter's finishing + keeper's saving, given the shot is on target. |

**Why the decomposition matters.** The current single-rate λ conflates chance creation with finishing. Two teams with the same goals-per-match can have opposite profiles:

- **Team A** creates many shots but converts poorly (high stage-1 volume, low stage-2/3 rates) — its goals are fragile: if the volume drops (tough opponent, away fixture), the goals collapse.
- **Team B** creates few shots but converts well (low volume, high stage-2/3 rates) — its goals are efficient but volume-limited: it cannot scale up against a weak opponent the way Team A can.

A single attack rate cannot distinguish them; the staged rates can. That distinction is exactly what the totals and halves stories need: Team A's totals profile is volume-driven (high variance, opponent-dependent), Team B's is efficiency-driven (low variance, matchup-dependent). The decomposition also separates *opportunity generation* (how many shots a team takes) from *finishing* (what it does with them) — the two halves of attack strength that the λ construction currently merges into one number.

**Defence is the mirror image.** Each stage has a defensive counterpart: a defence can be good at blocking (stage 1), at forcing shots off target (stage 2 — pressuring the shooter, closing angles), or at saving on-target shots (stage 3 — keeper quality). A team that concedes few goals because its keeper saves everything (stage 3) is a different defensive profile from one that concedes few because it blocks everything (stage 1) — and the two fail differently against different opponents. The staged model gives the defence the same three-rate structure as the attack.

## 3. What can be done now — the staged framing on packet aggregates

**The packets do not have shot locations, but they do have the three stage counts.** Verified read-only in the live code:

| Aggregate | Where it lives | Stage it measures |
|---|---|---|
| Shots blocked (per match) | `ne2_packet_adapter.py:161–162` (`shots` aggregate includes `shots_blocked`); `build_fixtures_file.py:319`; `results_fetch.py:239, 278–280` | Stage 1: blocked share = blocked / all shots → P(avoid block) = 1 − blocked share. |
| Shots on target / off target (per match) | `ne2_packet_adapter.py:161–162`; `build_fixtures_file.py:317–318`; `results_fetch.py:239` | Stage 2: on-target share of unblocked shots = on-target / (on-target + off-target) → P(on target \| unblocked). |
| Goals (per match) | `ne2_packet_adapter.py:125–145` (goals for/against, halves split); everywhere in the pipeline | Stage 3: conversion = goals / shots on target → P(goal \| on target). |

**Adoptable now (framing, not a fitted model):**

1. **Record the three observed rates separately** in the story selector's shots story and in the λ-construction record, instead of collapsing shots into one "shots" number. Per team (last-5 rolling, same window as D29's profiles — the two designs share the window deliberately): shots per match, blocked share, on-target share of unblocked, conversion rate. Each rate is shrunk toward its league mean by the standard empirical-Bayes rule (NE30 §3.1: w = n/(n+K); n < 3 quarantined to the league mean). A conversion rate from five matches of ~5 shots on target each is a small sample — the shrinkage must be strong, and the report must show the shrunken rate with its n, not the raw rate.
2. **Use the staged rates as a diagnostic** in the totals and halves stories: when the engine's λ implies a goal expectation that the staged rates contradict (e.g. λ says 1.8 goals but the team's stage-2 rate is far below league average and its volume is ordinary), the story selector records the disagreement with the three rates shown. The disagreement is reported; it does not override λ until the mapping is fitted at the gate (§7).
3. **Keep off-target shots in the shots input (D18/Q7).** The attack-strength rate feeding λ gains an off-target term (shrunk like every other rate), and the story selector's shots story records on-target and off-target separately. Off-target volume is stage-2 information, not noise to discard — two-thirds of all shots are off target, and discarding them discards most of the shooting signal.
4. **Do not fit a stage→λ mapping now.** The mapping from staged rates to attack/defence rates (how much a stage-2 rate moves λ_h) is a fitted parameter. It waits for the 30-day gate with scored picks (§7). The framing now is structure + recording, not a fitted effect.

**What the aggregates cannot do (honest limit):** without shot locations, stage 2 cannot distinguish a shot missed by inches from one missed by yards (the trajectory information in Q7's full model), stage 3 cannot distinguish a tap-in from a 30-yarder, and no stage can be spatially modelled (no distance/angle effects). The aggregate rates are team-level averages over all shot qualities — useful as a decomposition, not as a spatial model. The report must not present aggregate stage rates as if they were the paper's spatial stage probabilities.

## 4. The full model — what it needs and why it waits

**The full spatial IRT (Das & Mondal 2026)** is a hierarchical spatial item-response model with **separate spatial random fields per stage**: each stage's probability varies smoothly over shot location (distance, angle), with stage-specific player, team, formation, home, game-state, shot-condition and spatial effects, fitted on eleven seasons of EPL shot data.

**What it needs:** shot-level data **with locations** (x, y coordinates per shot, plus shooter identity, for ~all fixtures) — StatsBomb-style. G.O.A.T. has shots on/off target aggregates, not locations. The full spatial IRT is therefore **not implementable today** and is not attempted.

**What would change if the data existed:** each stage's probability becomes a function of shot location and context (not just a team average), the three stage models feed team attack/defence rates that are location-aware (a team that creates high-quality locations is rated above one that creates the same shot count from poor locations), and the per-stage random fields give a principled uncertainty per stage. That is a medium–large build (hierarchical Bayesian fit, per-stage spatial fields) gated at the 30-day gate at the earliest, and only after a shot-location feed exists for the covered leagues.

**Dependency on D29 Stage 2:** the full staged model and D29's Stage 2 need the **same feed** (shot-level event data with locations). If a feed is acquired for one, it serves both — the acquisition decision should be taken once, jointly, not twice. Neither design assumes the feed exists.

## 5. Where formation (Q4/D17) and game-state (Q8/D19) effects slot in

Both slot in **per stage**, not as bolted-on adjustments to λ. This is the structural benefit of the staged framing: an effect that acts on one stage should move that stage's rate, not the whole λ.

**Formation (Q4/D17 — Ruiz-Menárguez & Badiella 2026):**

- **Corners/possession channel (stage 1, volume):** offensive formations (4-3-3, 4-2-3-1) generate modestly more possession and corners. In staged terms this is a **shot-volume** effect (more attacks → more shots attempted) and a **block-avoidance** effect (better positions → fewer blocks), not a finishing effect. The formation term enters stages 1–2 (volume + on-target share), not stage 3.
- **Goals channel (shrunk hard):** the paper finds the formation effect on goals is limited, and "parking the bus does not increase winning". The formation term on stage 3 (conversion) is therefore **shrunk hard toward zero** — the prior is that formation does not make finishers better. The paper's effect sizes must be read from the full text before wiring in (the abstract reports directions, not numbers — D17's condition) and re-fitted per league at the gate.
- **Red cards:** the paper finds no formation effect on red cards — no formation term enters any red-card expectation.

**Game-state (Q8/D19 — Maia et al. 2023):**

- **Red card → goal intensity −30%+:** in staged terms this is primarily a **volume** effect (a team down to ten men creates fewer shots) plus a **stage-2** effect (the shots it does create are worse — rushed, from distance). The red-card adjustment enters stages 1–2 for the affected side's attack and the corresponding defensive stages for the opponent. It belongs in the halves story as a *conditional* adjustment (if a red card occurs, the live λ moves) and in the pre-match record only as the base rate of red cards per team — a different number (probe §Q8, "what NOT to adopt").
- **Losing by 1 → +10%, by 2 → +20% goal rate:** a **volume** effect (chasing team shoots more) with a likely **stage-2 penalty** (chasing shots are worse quality — more speculative efforts). The net +10%/+20% is the product of a volume increase and a quality decrease; the staged framing records both halves of that product instead of a single net number, so the halves story can distinguish "chasing and creating well" from "chasing and shooting hopelessly". These are Brasileirão-fitted priors, re-fit per league at the gate.
- **Stoppage time (close games run 1+ min longer):** a volume effect on the second half — the effective second-half goal expectation is higher than a naive 45-minute λ implies. This enters the halves story's time base, not any shot stage.

**General rule:** any future effect (new paper, new data) is assigned to the stage(s) it acts on, with its direction and magnitude recorded per stage. An effect that cannot be assigned to a stage is recorded as a λ-level adjustment with provenance (the old way) and flagged as unassigned — the staged structure is the default, not a straitjacket.

## 6. The hard boundary — the stages price a SHOT, not a match

**The match λ still comes from the Dixon–Coles grid.** NE30 §3.1 is unchanged:

```
G(f) = DC-grid(λ_h, λ_a, ρ),   every market probability = sum over cells of G(f).
```

The staged shot model informs the **attack/defence rates that feed λ** — it does not replace the grid, the ρ correlation, or the cell-summing that prices every market. Concretely, the data flow is:

```
shot aggregates (per team, last-5)
    → three staged rates per side (attack) + three per side (defence), shrunk
    → attack/defence rates feeding λ_h, λ_a (alongside xG where covered, D9)
    → Dixon–Coles grid G(f)
    → every market probability, ĉ, selection (NE30 §1.2)
```

**What this forbids:**

- Do not compute a match probability as the product of stage probabilities. P(goal | shot) × shots-per-match is a *rate decomposition*, not a scoreline distribution — it has no draw probability, no correlation between the two teams' goals, and no low-score correction. The Dixon–Coles grid is what turns rates into a joint scoreline distribution; the staged model is an input to the rates, nothing more.
- Do not import the paper's EPL-only stage estimates as constants for other leagues. Stage rates (like every rate) are estimated per league from G.O.A.T.'s own data, shrunk toward the league mean.
- Do not use the staged model to price a market directly (e.g. "Over 2.5 from the staged rates"). Every market is priced from the one grid (NE30 §3.1, validator R-OBJ-2: every priced candidate's p recomputes from the fixture's recorded lambdas and grid parameters).
- Do not confuse the three-stage product with the score matrix (probe §Q5, "what NOT to adopt" — restated here because it is the most likely misreading of this design).

**Interaction with D29 (tactical profiles):** the staged rates and the tactical profiles share the last-5 window and complement each other — the profile says *how* a team plays (ratios + cluster), the staged rates say *how well each shot stage works* for that team. A high-volume low-quality profile (D29 ratio 1 high, ratio 2 low) should show up in the staged rates as high shot volume with low stage-2/3 rates; if it does not, one of the two measurements is wrong, and the discrepancy is a diagnostic. The two designs are consistent by construction; neither depends on the other shipping first.

## 7. Waits for the gate

Everything in this section is **not done now** and must not be started before the 30-day calibration gate:

- [ ] Fitting any stage→λ mapping (how much a stage rate moves attack/defence rates and hence λ).
- [ ] Any staged-rate influence on λ, on any selection, or on the story selector's pick.
- [ ] The full spatial IRT (needs shot-location data — §4; no feed exists today).
- [ ] Fitting formation (Q4) or game-state (Q8) effects per stage (needs the full-text numbers for Q4 and per-league re-fits for Q8; D17/D19's priors apply as priors now, per their own designs, not through the staged model).
- [ ] The P1 gate run for the staged mapping (does the stage-informed λ earn log-pool weight vs the market, incrementally over the current λ?).

**May proceed now (framing work, no selection impact):**

- [ ] Recording the three observed stage rates separately in the shots story and the λ-construction record (§3).
- [ ] Keeping off-target shots in the shots input (D18 — already approved as "counts in the attack rate now").
- [ ] Reporting staged-rate disagreements with λ as diagnostics in the totals/halves stories (§3 step 2).

## 8. Open questions (for Peter — do not guess)

1. **Shot-location feed.** As with D29 Stage 2: is there a budget for a paid shot-level feed, or is the full spatial IRT limited to free feeds (StatsBomb open data, eleven competitions, barely overlapping Bookie's leagues)? The full model cannot be built without an answer, and the answer should be taken jointly with D29's Stage 2 feed decision (§4).
2. **How much of λ may the staged rates move?** Once fitted, should the stage-informed adjustment to attack/defence rates be capped (e.g. λ moves at most X%) as a safety bound, or is the P1 gate alone sufficient? The staged rates are noisier than the goal rates (small samples per stage), so a cap is worth considering — but the cap value is a decision, not something this design sets.
3. **Stage-rate window.** §3 uses the last-5 window (shared with D29). Is five matches the right window for stage rates, or should conversion (stage 3) use a longer window because it is the noisiest stage (fewest events per match)? A longer window for stage 3 trades recency for stability; the trade must be tested at the gate, but Peter's preference on window discipline (recency vs stability) would guide the test.

## 9. Decisions — Peter-approved 3 Dec 2026

Peter approved the D30 decisions on 3 Dec 2026, exactly as decided by the main agent from the research. These are decisions only; nothing is fitted or wired until the 30-day calibration gate (§7 still applies in full).

- **Q2 — staged-rate λ move cap ±4% — DECIDED.** The stage-informed adjustment to attack/defence rates (hence λ) is capped at ±4% as a starting bound. It is a safety bound on top of the P1 gate, not a substitute for it, and it is revisable at the gate if the evidence says so.
- **Q3 — stage-rate window — DECIDED: stage 3 (conversion) uses a 10-match window; stages 1–2 stay at 5.** Conversion is the noisiest stage (fewest events per match), so it gets the longer window for stability; stages 1 (avoid block) and 2 (on target) keep the last-5 window shared with D29.
- **Q1 — shot-location feed — DECIDED: free-only until Stage 1 validates.** The full spatial IRT is limited to free feeds until Stage 1 validates. This is a joint decision with D29's Stage 2 feed decision — the paid-feed question for both is re-decided together at the gate.

## 10. Sources cited

- Das & Mondal 2026, arXiv:2612.00732 — three-stage shot model (avoid block → on target → convert), hierarchical spatial IRT, eleven EPL seasons; verified on arxiv.org/abs/2612.00732.
- G.O.A.T. arXiv probe 2, 3 Dec 2026, §Q5.
- NE30 objective design §3.1 (`~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne30-objective-design/OBJECTIVE_DESIGN.md`).
- Decision sheet D30, D17, D18, D19, D9 (`~/workspace/user/files/goat-engine-verifier-decisions-2026-12-03.md`).
- Live code (read-only reference): `ne2_packet_adapter.py:125–169` (last-5 aggregates incl. shots on/off/blocked, goals halves split); `build_fixtures_file.py:317–322` (per-match shot stats); `results_fetch.py:239, 278–280` (shots reconstruction).
