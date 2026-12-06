# D29 — Sim2Win team-agnostic tactical profiles (design now; validate at the 30-day gate)

**Status:** DESIGN ONLY. No code changed, no profile fitted, no selection influenced, no data feed acquired.
**Date:** 3 Dec 2026 (WAT).
**Decision:** D29, approved by Peter Archibong 3 Dec 2026 — "[Q3] Sim2Win team-agnostic tactical profiles — full proposal (specifies D13)" (`~/workspace/user/files/goat-engine-verifier-decisions-2026-12-03.md`). D13 (approved): "Cross-league ratings (modified Glicko ideas) + tactical profiles — design stage" — this document is the tactical-profiles half of D13; the cross-league ratings half (modified Glicko) is specified separately and is not designed here.
**Author:** Builder F (design docs), G.O.A.T. Phase 1 engine build.
**Staging:** `~/workspace/scratch/phase1-engine-build/slice-f-design-docs/`

## 0. What this document is

A full proposal for adding **team-agnostic tactical profiles** to G.O.A.T. as a second opinion for thin-data fixtures. It specifies:

- what a profile is (§2),
- Stage 1: what can be built now from aggregates already in the packets (§3),
- Stage 2: what needs a real event feed (§4),
- how profiles enter the engine — as a second λ-construction path for the story selector, never as a replacement for ratings (§5),
- the validation gate that must pass before profiles influence any selection (§6),
- and what is explicitly not imported from the paper (§7).

**Profiles influence no selection until the gate in §6 passes.** Until then they are a design and, at most, a reported diagnostic.

## 1. Sources

| Source | What it contributes |
|---|---|
| Zemzoumi & Abouaomar 2026, arXiv:2607.26061, "Sim2Win: A Team-Agnostic, Event-Based Pre-Match Outcome Prediction and Tactical Profiling System for Football" | The method: five-match rolling tactical profiles, four interpretable tactical feature ratios, eight playstyles via K-Means, thirteen classifiers on tactical matchup representations with no team identity features. Verified on arxiv.org/abs/2607.26061 by the arXiv probe (probe §Q3). |
| arXiv probe 2, 3 Dec 2026, §Q3 (`~/workspace/research_notes/goat-arxiv-probe-20261203/ARXIV_PROBE_20261203.md`) | Mapping onto G.O.A.T.: two stages (re-derive ratios from packet aggregates now; real event feed later); LOCO numbers must be re-tested on G.O.A.T.'s own leagues before profiles influence any selection (P1 gate); profiles are a second opinion for thin-data fixtures, not a replacement for ratings. |
| NE30 objective design §3.1 / §3.3 (`~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne30-objective-design/OBJECTIVE_DESIGN.md`) | λ construction (§3.1: xG first, else attack/defence vs league mean with shrinkage) and the story selector as co-selector (§3.3: second λ-construction path, its pick enters the candidate contest). Profiles slot into §3.3 as a second λ path. |
| D5 (approved) | Pi-ratings as enrichment in every packet — the ratings baseline the profiles complement, not replace. |
| D13 (approved) | Cross-league ratings + tactical profiles, design stage — this document specifies the tactical-profiles half. |
| D1 (approved) | P1 pool-weight gate: no model influences a pick until w > 0 vs the market. |

## 2. What a tactical profile is

**Per team, per fixture:** a profile built from that team's **last five matches** (five-match rolling window), expressed as **four interpretable tactical feature ratios** (the paper's ratios; exact definitions in §3–§4), clustered into one of **eight playstyles** (K-Means clusters, re-derived on G.O.A.T.'s own data — §7).

**Per fixture:** the **matchup** of the two teams' playstyles (home profile × away profile) plus the two teams' ratio vectors. The matchup is the predictive object — the paper estimates win/draw/loss from tactical matchup representations, with **no team names or identity features** anywhere in the model.

**Why this matters for G.O.A.T.** It is the first input in either arXiv sweep that generalises to teams the ratings have never seen: newly promoted sides, obscure leagues, cup ties against unknown opposition. Pi-ratings and Elo are thinnest exactly there — a team with no history in the ratings has no rating, and G.O.A.T.'s current response is the thin-data flag plus shrinkage toward the league mean. A tactical profile needs only five recent matches of event/aggregate data, not a ratings history, so it gives a second opinion precisely where the ratings are silent. On familiar teams with deep ratings history, the ratings remain primary (§5).

**The paper's headline numbers (context only — not G.O.A.T. performance, §7):** Leave-One-Competition-Out evaluation on StatsBomb open event data from eleven competitions (178 teams, 1,411 team-match records): mean ROC-AUC 0.704, mean accuracy 55.4% on completely unseen teams, outperforming Elo, pi-ratings and GAP baselines on all 21 ROC-AUC comparisons and 19 of 21 accuracy comparisons. CatBoost had the strongest in-distribution performance (60.90% accuracy). 1,411 team-match records is a small sample, and the evaluation is on StatsBomb's eleven competitions, not SportyBet's leagues.

## 3. Stage 1 — re-derive the four ratios from aggregates already in the packets (now)

**Goal:** a working profile pipeline built only from data G.O.A.T. already carries, so the method can be exercised, clustered, and backtested without any new feed.

**Available aggregates (verified read-only in the live code):**

| Packet field | Where it lives | Use for profiles |
|---|---|---|
| Shots on target / off target / blocked, per match | `ne2_packet_adapter.py:161–162` (`shots` = on + off + blocked aggregates); `build_fixtures_file.py:317–319` (shots on/off/blocked per-match stats); `results_fetch.py:278–280` (shots reconstructed from sot + off + blocked) | Shot volume and shot-quality mix (on-target share, blocked share) — the chance-creation axis. |
| Corners for/against, per match | `ne2_packet_adapter.py:163,166` (`corners`, `seq_corners`); `analyse_batch4.py:298`, `build_batch5.py:343–344` | Attacking pressure / territorial axis. |
| Possession % | `build_fixtures_file.py:322` (per-match stat in the enrichment) | Possession axis — **coverage to be verified at build time**: possession is present as a per-match enrichment stat, but its availability across all leagues and its presence in the `per_match` sequences the adapter reads must be confirmed before it is treated as a Stage 1 input. If possession coverage is thin, Stage 1 runs on the three confirmed axes and possession joins in Stage 2. |
| Goals for/against, per match (halves split) | `ne2_packet_adapter.py:125–145` (goal timing halves → goals for/against); `last5_for` | Outcome axis (finishing vs creation split — links to D30, §5). |
| Fouls, offsides, cards, per match | `ne2_packet_adapter.py:164–169` (fouls, offsides, cards + sequences) | Discipline / directness proxies — secondary, not core ratios. |

**The four ratios (Stage 1 definitions — proposed, to be fixed when the paper's exact ratio definitions are read from the full text):**

The paper uses four interpretable tactical feature ratios; the probe records the count and the role, not the formulae. Stage 1 defines four ratios from the aggregates above, designed to be interpretable and to span distinct tactical axes:

1. **Chance-creation ratio** — shots per match (or shots on target per match) relative to the league mean. Axis: how much a team creates.
2. **Shot-quality ratio** — on-target share of all shots (on-target / (on + off + blocked)), relative to the league mean. Axis: chance quality vs volume (links to D30's staged shot model: a team high on (1) but low on (2) creates a lot and converts poorly).
3. **Territorial ratio** — corners for per match relative to corners against (or corners for relative to the league mean). Axis: sustained attacking pressure.
4. **Possession ratio** — possession % relative to the league mean (if coverage allows; else **directness ratio**: shots per unit possession, or corners per shot as a fallback proxy for territorial efficiency). Axis: control vs directness.

Each ratio is computed over the team's **last five matches** (rolling window, most recent first; a team with fewer than five matches with data gets a shrunk profile — see §5 shrinkage), expressed **relative to the league mean** for that ratio (so a ratio of 1.0 is league-average on that axis), and **shrunk** toward 1.0 by the same empirical-Bayes rule as every other rate in the engine (NE30 §3.1: w = n/(n+K), K estimated from cross-team variance; n < 3 quarantined to the league mean). A profile built from 1–2 matches contributes almost nothing beyond the prior — the same discipline as halves/corners rates.

**Clustering (Stage 1):** K-Means over the four-ratio vectors of all teams in the covered leagues, k = 8 as the starting point (the paper's eight playstyles), **re-fitted on G.O.A.T.'s own data** — the paper's eight clusters are not imported; the number eight is a starting hypothesis to test, not a fixed taxonomy (§7). Cluster labels are descriptive (assigned from the centroid ratios, e.g. "high-volume low-quality + high corners" — the label is a human-readable summary of the centroid, not a claim about a real-world style). Re-cluster at the weekly review (same cadence as other parameters, NE30 §4.3), not daily — clusters must be stable enough to be interpretable week to week. Report cluster stability (how many teams change cluster week-on-week) as a diagnostic; a clustering where half the teams change cluster every week is not a profile, it is noise.

**Stage 1 deliverable (before the gate):** a profile table per fixture (home ratios + cluster, away ratios + cluster, matchup pair) computed offline from the packets, with coverage statistics (what share of fixtures have ≥5 matches of data per side, per league). No selection impact. This table is the input to the validation in §6.

## 4. Stage 2 — a real event feed (later)

**What Stage 2 adds:** the paper's actual inputs — full event streams (passes, carries, pressures, shot locations, defensive actions) from a StatsBomb-style feed — which let the four ratios be computed as the paper defines them (including passing-network and pressing measures the aggregates cannot express) and let the spatial/sequence structure of play be profiled.

**What it needs:** a real event feed for the leagues covered, **if one can be acquired free**. StatsBomb open data covers eleven competitions and does not cover most SportyBet leagues; a paid feed is a cost decision for Peter, not something this design assumes. Stage 2 does not start until (a) Stage 1 has passed its validation gate (§6) on aggregate-derived profiles — proving the profile *concept* earns its place before money or effort is spent on a feed — and (b) a feed's coverage of SportyBet's leagues and its cost/terms are established.

**What Stage 2 does not change:** the interface. Profiles still enter as a second λ-construction path for the story selector (§5) with the same four-ratio + cluster representation; Stage 2 improves the *measurement* of the ratios, not the shape of the input. A Stage 1 profile and a Stage 2 profile for the same team must be comparable (same ratio definitions, same cluster space, or an explicit mapping) so the validation in §6 is not invalidated by the feed switch.

## 5. How profiles enter the engine

**Slot: the story selector's second λ-construction path (NE30 §3.3).** The story selector already builds the fixture's score matrix independently (its own feature blending in `build_features`/`stats_lambdas`) and returns its objective-best market with ĉ and EV; that pick enters the batch builders' candidate contest as a candidate like any other. Profiles become an additional feature set inside that second construction:

- The story selector receives, per fixture, the home and away profiles (ratio vectors + clusters + matchup pair) alongside its existing features.
- The profile contributes a **λ adjustment**: the matchup pair maps to an attack/defence adjustment for each side, fitted on G.O.A.T.'s own scored data (per §6 — the mapping is fitted, never imported from the paper). The adjustment is recorded with provenance (profile source, cluster ids, ratio values) like every other λ adjustment (NE30 §3.1).
- The adjustment is **shrunk hard** toward zero when either side's profile is thin (fewer than five matches, or high shrinkage weight on the ratios) — the same discipline as every other rate. A thin-data fixture gets a small profile contribution, not a large one; the profile is a second opinion, and a second opinion built on two matches is barely an opinion.

**Profiles are a second opinion for thin-data fixtures, NOT a replacement for ratings:**

- On fixtures where both teams have deep ratings history (pi-ratings + Elo + full packet data), the ratings-based λ path dominates and the profile adjustment is small (shrunk toward zero by the fitted weight — the P1 gate in §6 decides the weight, and the weight is expected to be small here).
- On fixtures where the ratings are thin or absent (promoted sides, obscure leagues, cup ties vs unknown opposition — the thin-data flag is already raised), the profile adjustment carries more weight, because the ratings path has little to say and the profile is the only structured signal beyond the league mean.
- The profile never *replaces* the ratings λ, never overrides the Dixon–Coles grid, and never selects a market on its own. It adjusts λ inside the story selector's construction; the selection function (NE30 §1.2: honest set → max ĉ → EV tie-break) is unchanged.
- **D13 interaction (cross-league ratings):** the profiles and the modified-Glicko cross-league ratings are complementary, not alternatives. The cross-league rating gives an unknown team a *level* (how good is this team, in absolute terms); the profile gives it a *style* (how does this team play). A promoted side's rating is uncertain (wide prior); its profile is comparatively well-measured (five matches of aggregates exist even when no rating history does). The two combine inside the story selector's λ construction: rating sets the level, profile adjusts the shape. The Glicko half of D13 is specified separately; this document does not design it.

**Candidate feature for the A8 CatBoost model (P4):** the paper independently confirms CatBoost as the strongest learner on this task (60.90% in-distribution accuracy). The profile (ratio vectors + cluster ids + matchup pair) is a candidate feature for the fitted core at the 30-day gate (D9: xG Dixon–Coles + CatBoost on pi-ratings). It is a *candidate* — inclusion is decided by the gate (does it earn log-pool weight?), not by this design.

**Reporting:** the daily report shows the profile (clusters + key ratios) on thin-data fixtures as enrichment, alongside the thin-data flag, whether or not the profile influenced λ. A profile that is shown but did not influence anything is honest; a profile that influenced λ without being shown is not.

## 6. Validation — the gate profiles must pass before influencing any selection

**Re-test the LOCO numbers on G.O.A.T.'s own leagues (P1 gate).** The paper's Leave-One-Competition-Out result (ROC-AUC 0.704, accuracy 55.4% on unseen teams) is a claim about StatsBomb's eleven competitions. G.O.A.T. must reproduce the *test*, not import the *number*:

1. **Leave-one-league-out (LOLO) backtest on G.O.A.T.'s own scored data:** for each covered league in turn, fit the profile→outcome mapping (cluster matchup → win/draw/loss, or the profile λ adjustment) on all *other* leagues and test on the held-out league. Report ROC-AUC and accuracy per held-out league, and the mean. The test is passed per league, not just on average — a profile that works on the EPL but fails on the leagues SportyBet actually lists is not useful.
2. **Comparison against the ratings baselines on the same held-out leagues:** the profile mapping must beat Elo/pi-ratings on the *unseen-team* subset (teams with thin or no ratings history) — that is the paper's claim and the only claim that justifies the profiles' existence. On familiar teams, the profiles need only not hurt (the ratings remain primary there).
3. **P1 pool-weight gate (D1):** the story selector *with* profiles must earn log-pool weight w > 0 vs the market on the scored population, and the *incremental* weight of the profile feature (story-with-profiles vs story-without-profiles) must be positive. If the profiles add no weight, they stay a reporting diagnostic and never influence λ.
4. **Calibration check (D15/Q1):** the profile-adjusted ĉ must be no worse calibrated than the unadjusted ĉ (log-loss primary, per-cohort reliability). A profile that improves accuracy but worsens calibration fails — the objective is accuracy first *with* honest confidence (NE30 §1.3).

**Minimum data:** the LOLO backtest needs scored picks across enough leagues with enough unseen-team fixtures. As with D16, this is a data gate, not a date gate — if the 30-day scored population has too few unseen-team fixtures in a league, that league's profile stays reporting-only until the sample exists. Minimum n per held-out league to be fixed at the gate (proposed: ≥ 100 scored fixtures with at least one thin-data side); below that, no claim is made for that league.

**Cadence:** validation runs at the 30-day gate for the first decision, then at the weekly review for re-fits (cluster re-fit, mapping re-fit). Nothing auto-ships; Peter approves the first profile-influenced λ at the weekly review, with the LOLO numbers in front of him.

## 7. What NOT to adopt — stated plainly

1. **Do not import the 13-classifier ensemble.** The paper trains thirteen classifiers on tactical matchup representations. G.O.A.T. does not need thirteen classifiers — it needs one λ adjustment inside the story selector's existing construction. The ensemble is the paper's modelling choice for its own evaluation; importing it would add thirteen models to maintain for no reason. Take the *representation* (ratios + clusters + matchup), not the *ensemble*.
2. **Do not import the LOCO numbers as G.O.A.T. performance.** ROC-AUC 0.704 and accuracy 55.4% are StatsBomb-eleven-competitions numbers on 1,411 team-match records. They are the reason to *test* the method, not a performance claim for G.O.A.T.'s leagues. Any report, message, or board note that quotes 0.704 or 55.4% must label them as the paper's numbers on its own data, never as G.O.A.T.'s.
3. **Do not use team-agnostic profiles to replace ratings.** The paper beats Elo/pi-ratings on *unseen* teams, not on familiar ones. On familiar teams the ratings are better (deeper history, directly fitted). Profiles are a second opinion for thin-data fixtures in the story selector's slot — the same slot the story selector occupies relative to the engine.
4. **Do not treat the eight K-Means playstyles as a fixed taxonomy.** Re-cluster on G.O.A.T.'s own data. The paper's eight clusters are clusters of *its* competitions' ratio vectors; G.O.A.T.'s leagues have different playing styles, different data quality, and different ratio distributions. The number eight is a starting hypothesis; the fitted k is whatever the data supports (test k in a small range, e.g. 6–10, and pick by stability + LOLO performance, not by matching the paper).
5. **Do not treat a profile as a team identity.** The point of "team-agnostic" is that the profile describes *how a team has played in its last five matches*, not *who the team is*. A team's profile changes as its form and tactics change; a profile from five matches ago is stale. The five-match rolling window is part of the method, not a parameter to lengthen casually — lengthening the window trades recency for sample size, and the trade must be tested, not assumed.
6. **Do not build Stage 2 before Stage 1 validates.** A real event feed costs money and effort. It is justified only if aggregate-derived profiles already show signal on G.O.A.T.'s own leagues (§6). If Stage 1 fails the gate, Stage 2 does not start.

## 8. Waits for the gate

Everything in this section is **not done now** and must not be started before the 30-day calibration gate:

- [ ] Fitting the profile→λ mapping or the profile→outcome mapping on scored picks.
- [ ] Any profile influence on λ, on the story selector's pick, or on any selection.
- [ ] Including profile features in the A8 CatBoost model (D9, gate).
- [ ] The LOLO backtest (§6) — needs the scored population.
- [ ] Stage 2 (real event feed) — needs Stage 1 to have passed its gate first, plus a feed coverage/cost decision by Peter.
- [ ] Fixing the final four ratio definitions (needs the paper's full text for the exact formulae; Stage 1's proposed ratios in §3 are the working definitions until then).

**May proceed now (design-stage work, no selection impact):**

- [ ] Building the Stage 1 profile table offline from the packets (ratios + clusters, reporting only), with coverage statistics.
- [ ] Reading the paper's full text to fix the exact four ratio definitions.
- [ ] Verifying possession coverage in the packets (Stage 1 input check, §3).

## 9. Open questions (for Peter — do not guess)

1. **Stage 2 feed budget.** If Stage 1 validates, is there a budget for a paid event feed, or is Stage 2 limited to free feeds (StatsBomb open data, whose eleven competitions barely overlap SportyBet's leagues)? The answer decides whether Stage 2 is a real plan or a conditional hope. No feed should be bought on the strength of this design alone.
2. **How much weight may profiles carry on thin-data fixtures?** §5 says profiles carry more weight where ratings are thin, but the exact weight is fitted at the gate. Should there be a cap on the profile λ adjustment (e.g. never more than X points of λ) even after the gate, as a safety bound — or is the P1 gate alone sufficient?
3. **Cluster count.** Is k = 8 an acceptable starting hypothesis to test (6–10 range), or should the cluster count be set purely by the data with no anchor to the paper's eight? The difference matters only for interpretability — eight named playstyles are easier to report than an unanchored k.
4. **Cup ties vs unknown opposition.** Profiles are most valuable exactly here, but cup ties also have the least reliable five-match window (a lower-league side's last five league matches may not reflect cup play). Should cup-tie profiles be flagged as lower-confidence even when the five matches exist, or treated like any other fixture?

## 10. Decisions — Peter-approved 3 Dec 2026

Peter approved the D29 decisions on 3 Dec 2026, exactly as decided by Jarvis from the research. These are decisions only; nothing is fitted or wired until the 30-day calibration gate (§8 still applies in full).

- **Q2 — profile λ adjustment cap ±4% — DECIDED.** The profile→λ adjustment is capped at ±4% as a starting bound. It is a safety bound on top of the P1 gate, not a substitute for it, and it is revisable at the gate if the LOLO evidence says so.
- **Q3 — cluster count k = 8 — DECIDED as the starting hypothesis.** k = 8 (the paper's eight playstyles) is the anchor to test, over the range 6–10, picked by stability + LOLO performance at the gate — not set purely by the data with no anchor.
- **Q1 — Stage 2 feed budget — DECIDED: free-only until Stage 1 validates.** Stage 2 is limited to free feeds until Stage 1 passes its gate. The paid-feed question is re-decided at the gate, with the LOLO numbers in hand. No feed is bought on the strength of this design alone.
- **Q4 — cup ties vs unknown opposition — UNDECIDED.** This question was NOT among the approved decisions and is left open, explicitly marked undecided. No treatment for cup-tie profiles is decided here.

## 11. Sources cited

- Zemzoumi & Abouaomar 2026, arXiv:2607.26061 (Sim2Win) — five-match rolling profiles, four ratios, eight playstyles, LOCO ROC-AUC 0.704 / accuracy 55.4% on 1,411 team-match records; verified on arxiv.org/abs/2607.26061.
- G.O.A.T. arXiv probe 2, 3 Dec 2026, §Q3.
- NE30 objective design §3.1, §3.3 (`~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne30-objective-design/OBJECTIVE_DESIGN.md`).
- Decision sheet D13, D29, D1, D5 (`~/workspace/user/files/goat-engine-verifier-decisions-2026-12-03.md`).
- Live code (read-only reference): `ne2_packet_adapter.py:125–169` (last-5 aggregates incl. shots/corners/possession-adjacent fields); `build_fixtures_file.py:317–322` (per-match stats incl. possession); `results_fetch.py:278–280` (shots reconstruction).
