# plan_patch_to_apply.md — v4 changes to the plan (NE1, integrated 2 Dec 2026)

**Do NOT edit the plan from this file in the integrated tree.** The plan
lives at `~/workspace/your_files/daily-oracle-plan/daily-oracle-plan-final-2026-12-01.md`.
The coordinator applies these edits at landing. Content below is NE1's
`PLAN_PATCH.md` verbatim (from `ne1-v4-scoring/PLAN_PATCH.md`).

---
# PLAN_PATCH.md — v4 changes to the plan (NE1, 2 Dec 2026)

Peter approved v4 outright 2 Dec 2026 ~07:39 WAT. This note lists the exact
plan lines to change. **Do NOT edit the plan from this note — the plan is
edited only on Peter's instruction.** All line numbers are for
`~/workspace/your_files/daily-oracle-plan/daily-oracle-plan-final-2026-12-01.md`
as read 2 Dec 2026.

v4 in one sentence: the value gate is judged on the RAW edge
(raw_prob − margin-removed implied probability, pass iff ≥ +3) and the
combined-score Edge component (30%) uses the CALIBRATED edge
(band-discounted confidence − margin-removed implied probability,
clipped [0,20] ×5, never double-discounted; corner picks −4 as before).
Band discounts apply only to displayed confidence and slip ranking,
never to the gate. For refund-bearing markets (DNB, DC, AH push lines,
whole-number totals) both the gate edge and the calibrated edge are the
rule-25 EV edge — raw, and recomputed with the band-discounted win
probability, respectively.

## Changes

### 1. §6 rule 22 — line 95 (THE change)

Current text (relevant fragment):

> "Edge: raw edge (estimated probability − margin-removed implied
> probability), clipped to [0, 20] and scaled ×5; negative edge scores 0
> (floor, not negative — a negative-edge market can still be selected on
> its other components). … Edge always uses the raw edge, never the
> calibrated value edge (the proposal's worked example originally used the
> calibrated edge and double-discounted confidence — corrected 1 Dec 2026;
> Finland Home Over 0.5 scores 87.55, not 74.8)."

Change to:

> "Edge: CALIBRATED edge (band-discounted confidence − margin-removed
> implied probability), clipped to [0, 20] and scaled ×5; negative edge
> scores 0 (floor, not negative — a negative-edge market can still be
> selected on its other components). For refund-bearing markets (DNB, DC,
> AH push lines, whole-number totals) the Edge component is the rule-25 EV
> edge recomputed with the band-discounted win probability (rule 25), never
> the not-lose edge. Do not subtract the band gap a second time: the
> recorded confidence value is already band-discounted (verified on v5/v6 —
> confidence = raw_prob − band gap within ±1 on 90/105 selections), and the
> corner −4 is applied once, in the confidence, never again in the edge.
> The 1 Dec correction is superseded by v4 (approved 2 Dec 2026): the
> Finland Home Over 0.5 worked example must be re-scored under the
> calibrated edge — its 87.55 was computed under the raw-edge rule and is
> no longer the reference number."

Why: adjudication defect 4 — the combined-score Edge component used the
raw edge while the calibrated confidence said negative value, so the score
and the calibration disagreed by construction. On the 2 Dec board the
defect-4 correction moves the mean combined score −6.30 pts (min −26.94,
max +0.95); the largest single move is Bodrum AH Away +2.0, raw edge 20.8
→ calibrated edge 2.0, combined −26.94. Full numbers:
`v4_recompute_report.md` in the NE1 staging dir.

### 2. §6 rule 1 — line 72 (confirm, no wording change needed)

> "1. Implied probability fixed: 100 ÷ odds, margin removed; the value
> gate runs on true implied probability."

No change: v4 keeps the gate on the margin-removed implied probability.
Note for the record: the 2 Dec board violated this rule in practice —
batch 1's 25 main-run verdicts used raw 1/odds, batch 6's overlap
families (DC/DNB/Goal Bounds) used raw 1/odds, and 28 verdicts record
`implied_prob` as a fraction (0.4667–0.9091) instead of a percent. v4
enforces the rule in code (`goat_scoring.margin_removed_implied*`, one
definition); the fraction recording is a data-hygiene fix for the merge
step, not a plan change.

### 3. §6 rule 21 — line 94 (confirm, no wording change needed)

> "The value gate (raw edge ≥ +3) is a RANKING input, not a filter …"

No change: v4's gate is the same raw-edge ≥ +3 threshold, still a ranking
input under rule 21. The v4 recompute shows the gate passing 114/184
picks (was 102/184 under the board's as-shipped edges), all 12 flips
fail→pass, 0 pass→fail — margin removal can only raise the raw edge
relative to raw 1/odds, so no shipped pick loses the gate under v4.

### 4. §6 rule 18 — line 91 and rule 19 — line 92 (confirm, no wording change)

Both cite the gate as "(raw edge ≥ +3)". No change: the pivot gate and
the low-variance gate are raw-edge gates under v4, exactly as written.
(The batch scripts' pivot gates now call `goat_scoring.value_gate_passes`
on the raw edge; no gate anywhere takes a band-discounted confidence.)

### 5. §6 rule 25 — line 98 (one sentence to add)

Current text (relevant fragment):

> "DNB edge (for the value gate and the combined-score Edge component):
> EV per unit stake = P(win) × (book DNB odds − fair DNB odds), in points."

Add after that sentence:

> "Under v4 (2 Dec 2026) the Edge-component edge is that EV edge
> recomputed with the band-discounted win probability: discount the win
> probability by the total actually applied to the confidence (band gap +
> corner −4 + extras), recompute the fair odds from the discounted win
> probability, and take the EV edge from the discounted win probability.
> The calibrated EV edge equals the raw EV edge minus discount × book odds
> (exact for DNB/DC; the same identity is the approximation for AH
> push lines, whose verdicts carry no p_win/p_push)."

Why: rule 25 as written defines the EV edge but does not say how the
calibrated (scoring) version is formed. Without the sentence, an
implementer could discount the not-lose probability (the forbidden
not-lose edge) or double-discount. The 2 Dec recompute applies the
discounted-win-probability form to all 27 EV-basis picks.

### 6. §6 rule 3 — line 74 (no change)

The 5-point lean margin is unchanged by v4. (Rule 3 is already superseded
in part by rule 21; v4 does not touch it.)

### 7. §14 slip structure — line 177 (SUPERSEDED — replace §14 wholesale)

> SUPERSEDED (review, 2 Dec 2026 — m1): this section originally said §14
> was "confirm-only" and quoted plan line 177 ("every slip ranks by the
> combined score (§6 rule 22), except Best value 5 and Value acca, which
> rank by the score's value-edge component"). That is wrong under the
> approved 10-slip structure (Peter, 2 Dec 2026 ~08:47 WAT): Best value 5
> and Value acca are RETIRED as slips — Best value 5 survives only as a
> POOL (ranked by the score's value-edge component) inside the 20,000-odds
> slip, and Value acca does not exist at all. The v4 recompute counts
> quoted below (strongest_5 2/5, top_3_treble 1/3, …) belong to the retired
> 22-category structure and are NOT carried forward. Replace §14 wholesale
> with the text below. (The plan itself is NOT edited — this patch file is
> the instruction the coordinator applies at landing.)

REPLACEMENT §14 — the board carries exactly 10 slips, all supported-only
(never pad with unsupported legs; a slip books short rather than pad):

- Tier 1 — 3 odds (3 legs, Over 1.5 only, top 3 by combined score, strong
  data + engine/verifier support, odds as they multiply toward ~3.00).
- Tier 2 — 100 odds (built from the Tier 4 lottery ticket's legs, to
  ~100, band 80–125, cap 20).
- Tier 3 — 1000 odds composite (3-odds legs + 100-odds legs + the rest
  from the Tier 5 pools, to ~1,000, band 800–1,250, cap 25, low variance,
  deduplicated).
- Tier 4 — lottery ticket (40 legs, low-variance + Goals only, top 40 by
  combined score, supported only; 40 is a QUOTA — fill to exactly 40; if
  fewer than 40 eligible legs exist, supported-only wins and it books
  short, never pads).
- Tier 5 — six slips, supported only: 20,000 odds (literally all 23 legs
  of the Strongest 5 + Top 3 + Best value 5 + Top 10 singles pools,
  deduplicated); Defensible 10; Match result 10; Halves 10 (incl. win
  either half); Corners 10; Overnight.

Ranking key: every slip ranks by the combined score (§6 rule 22), except
the Best value 5 POOL (inside the 20,000-odds slip), which ranks by the
score's value-edge component. Nested slips share legs by design (a leg
can appear on up to 5 slips; exposure can reach 6 — m2, coordinator
decides with the parent); the old 5-slip exposure cap is not applied to
the nesting. RETIRED (do not build): Morning / Afternoon / Night,
Top Best 20, Handicap & DNB, Team goals, Value acca, High-odds acca, and
the separate Strongest 5 / Top 3 / Best value 5 / Top 10 singles /
40 best / Goals slips. The 40-leg ceiling (§15) is a maximum, never a
quota, except for the Tier 4 lottery ticket where 40 is the quota above.

### 8. §15 pipeline step (4) — line 189 (one clause to fix)

Current text (relevant fragment):

> "(4) Value gate as a ranking input (v3 plan, approved 1 Dec 2026): true
> implied probability is 100 ÷ odds with the book's margin removed …
> the raw value edge (our estimated probability above the margin-removed
> implied probability) is the Edge component of the combined score (§6
> rule 22), not a filter …"

Change "the raw value edge … is the Edge component" to "the CALIBRATED
value edge (band-discounted confidence above the margin-removed implied
probability; the rule-25 EV edge with the band-discounted win probability
for refund-bearing markets) is the Edge component". The rest of the
sentence (not a filter; rule 21; the 5-point lean) is unchanged.

## Lines NOT changed

- §6 rules 2, 4–17, 20, 23, 24, 26: untouched by v4. (Rule 26's
  regression-test list — "DNB/DC identities and the EV edge (rule 25)" —
  now also covers the calibrated EV edge; that is a validator-test
  addition, not a plan-text change, and belongs to the verifier builder.)
- §14 slip categories: REPLACED wholesale per §7 above (approved 10-slip
  structure; the old 22-category list is retired) — the "untouched" line
  in the original patch is superseded by the m1 fix.
- §15 steps (1)–(3), (5)–(7): untouched.
- The §15 calibration map (interim bands): untouched — v4 uses the same
  bands and discounts; the 80%+ band still has no row in the map and the
  scoring convention (highest defined discount, 12) is unchanged.
