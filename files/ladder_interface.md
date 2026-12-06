# E5 ladder interface — for the B1 builder (pool pricing) and the C1 verifier

**Module:** `builds/holistic/E5/ladder.py` (staged; version
`0.2.0-e5-staged-p3`) · **Status:** built, 35/35 tests pass ·
**Date:** 1 Dec 2026
**Copy:** this file also lives at `builds/holistic/B1/ladder_interface.md`
so the B1 builder finds it from either side.

## 0. The one-paragraph contract

B1 step 1 (pool pricing) and the verifier's re-derivation must NEVER
normalise across the rungs of a nested market. For every market in the
SportyBet inventory, call `detect_ladder_groups` first; if it returns
a group, price it with `devig_ladder_market` and take `p_fair` from
that result; if it returns nothing, price the market with
`devig_market` (default OO-EPC — see §1). A ladder's conditional
shares are never probabilities: any value with
`absolute_probability == False` must never enter `p_fair`, an edge, a
confidence, or a combined score. The module is pure stdlib, no I/O,
no network, no booking, no selection — it cannot pick an Under, stake
money, or touch a live file.

## 1. The default de-vig call (P3 — OO-EPC is the default)

Peter approved arXiv proposal P3 on 1 Dec 2026 ~19:50 WAT: OO-EPC
replaces proportional de-vig immediately, wherever a fair price is
computed. The default call for B1 step 1, C1 `p_mm` and A5 `clv.py`
is therefore:

```python
from ladder import devig_market

res = devig_market(odds)            # odds: list[float] > 1.0, k defaults to 1
res["probabilities"]                # list[float], sums to k
res["fair_odds"]                    # [1/p ...]
res["method"]                       # "oo_epc", or "proportional" on fallback
res["fallback"]                     # None, or "oo-epc-constraint-failed"
res["booksum"]                      # sum(1/odds)
```

### `devig_market(odds, method=None, k=1) -> dict`
- `odds`: decimal odds, every value finite and > 1.0 (else
  `ValueError`). Odds of 0.0 / 1.00 on the live feed are suspended /
  placeholder prices, not inputs — drop them upstream (the ladder
  path does this itself; see §3).
- `method`: `"oo_epc"` (default when None) | `"proportional"` |
  `"power"` | `"shin"`. An explicit method overrides the default.
- `k`: number of simultaneous winners. `k=1` normal; `k=2` for Double
  Chance (probabilities sum to 2 — the ORACLE-measured DC ×2 trap:
  never normalise DC fairs to 1). Shin returns `None` for `k != 1`
  and `devig_market` falls back to proportional, recording
  `fallback="shin-undefined-for-k!=1"`.
- OO-EPC fallback: when Goto's constraint fails (heavy overround +
  deep longshot), the paper prescribes falling back to
  multiplicative; the result records `method="proportional"` and
  `fallback="oo-epc-constraint-failed"`. Callers must NOT silently
  re-label a fallback result as OO-EPC — the `method` field is the
  truth, `method_requested` is the ask.
- **Validation condition (binding):** OO-EPC's evidence is 1X2-only
  and not universal (Goto Table 1: Shin/power beat it for Bet365).
  The per-family log-loss comparison (§5) must be run on G.O.A.T.'s
  own scored fixtures; any family where OO-EPC does not win reverts
  to the legacy mapping for that family. Until that run, the default
  is approved-but-unvalidated on SportyBet Nigeria prices
  (findings entry F-E5-1, draft in `research_note.md` §4).

### `b1_method_for(n_outcomes, k=1) -> str`
Returns `"oo_epc"` (P3 default). Kept so B1's step-1 code has one
obvious call for "the default method".

### `legacy_b1_method_for(n_outcomes, k=1) -> str`
Pre-P3 B1 mapping (ORACLE `p_fair_of`): `"proportional"` for two-way
/ multi-winner (`n == 2` or `k != 1`), `"shin"` for three-way,
`"power"` for many-way. The comparison arm of the validation test
and the per-family fallback. NOT the default.

### The three legacy methods (direct calls, all tested against published values)
- `devig_proportional(odds, k=1)` — p_i = π_i / Σπ × k.
- `devig_power(odds, k=1)` — p_i = π_i^e, e bisected so Σ p_i = k.
  Verified: 1.50/4.20/6.50 → 0.649/0.216/0.135.
- `devig_shin(odds, k=1)` — single-winner only (returns `None` for
  `k != 1`); z bisected, capped at `SHIN_Z_MAX = 0.35`.
  Verified: 1.50/4.20/7.00 → 0.647/0.223/0.129 (published 12.95%).
- `devig_oo_epc(odds, k=1) -> (probabilities, used_fallback: bool)` —
  Goto Algorithm 5; see `research_note.md` §1.1 for the formula.

## 2. Ladder detection and classification

### `detect_ladder_groups(markets, event_id=None) -> list[group]`
- `markets`: one fixture's SportyBet `odds.markets` list (dicts with
  `id` / `name` / `outcomes`). Groups by `(id, name)`; parses outcome
  labels `Over <line>` / `Under <line>`; drops odds ≤ 1.0
  (placeholders). Returns a group only when ≥ 2 lines survive.
  Single-line Over/Under books are NOT returned — they are plain
  two-way books for `devig_market`.
- `group` shape: `{"event_id", "market_id", "market_name",
  "lines": [{"line": float, "over_odds": float|None,
  "under_odds": float|None}]}` (lines sorted ascending).

### `classify_ladder(rungs, side="Over") -> dict`
- `rungs`: `[{"line": float, "odds": float}]`, one side only.
- Returns `{"kind", "booksum", "n_rungs", "nested", "monotonic",
  "margin_small", "refused", "reason", "gaps", "lines"}`.
- `kind`: `"cumulative"` (nested rungs — the ladder case),
  `"unknown"` (over-rounds past 1.15 with no nested family —
  deliberately unchanged, per ORACLE), `"not_a_ladder"` (< 2 rungs).
- `booksum` is the cross-rung Σ 1/odds — reported for audit, NEVER
  a divisor. `margin_small` is True when booksum ≤ 1.15
  (`PARTITION_BOOKSUM_MAX`).
- `refused == True` (kind `"unknown"`) means a deeper rung is priced
  shorter than a shallower one: stale/corrupt feed. Do not price
  that rung set; record the reason and move on.

### `parse_over_under_label(label) -> {"side", "line"} | None`
Parses `"Over 8.5"` / `"Under 2.5"`. Returns `None` for anything
else (`"Home"`, `"0-8"`, `"Home (-0.5)"`, …).

## 3. Ladder-aware pricing (the B1 call)

### `devig_ladder_market(group, method=None) -> dict`
THE main entry. `method` defaults to OO-EPC (P3); pass an explicit
method only for the validation comparison arms.

```python
from ladder import detect_ladder_groups, devig_ladder_market

for group in detect_ladder_groups(fixture["odds"]["markets"],
                                  event_id=fixture["eventId"]):
    priced = devig_ladder_market(group)
    for row in priced["lines"]:
        p_fair_over = row["p_fair_over"]      # None if unanchored
        assert row["absolute_probability"]    # never use a None / False row
```

Per-line row fields: `line`, `over_odds`, `under_odds`,
`p_fair_over`, `p_fair_under`, `fair_odds_over`, `fair_odds_under`,
`per_line_booksum` (that line's own Over+Under booksum, ~1.06–1.09),
`method`, `margin_source`, `absolute_probability`,
`naive_booksum_over` (cross-rung Σ 1/odds, audit only),
`p_naive_over` (the WRONG price, audit only).

`margin_source` values and what they mean:
- `"ladder-per-line-anchor"` — both sides present; the rung is
  priced from its own two-way book. This is the SportyBet-normal
  case (every ladder line on the 1 Dec board has both sides).
- `"ladder-ratio-anchored"` — one side only; recovered by
  ratio-chaining from the nearest anchored line
  (`P(Over L) = P_anchor × π_L / π_anchor`). Exact under the
  proportional-margin assumption; flagged so B1 can down-weight or
  log it.
- `"ladder-conditional-only"` — NO anchor anywhere in the ladder.
  `p_fair_*` are `None` and `absolute_probability` is `False`. B1
  must NOT invent a price: the leg is unpriceable from the market
  and the story engine must fall back to its model-only path for
  that leg (flagged), never to the conditional shares.
- Top-level fields: `classification_over`, `classification_under`,
  `conditional_shares_over` (ORACLE `fair_cumulative` — shares, NOT
  probabilities), `dropped_unusable_sides` (count of ≤ 1.0 odds
  dropped).

### `fair_cumulative(rungs, side="Over") -> dict`
ORACLE's conditional shares: `q_i = inv_i / Σ_{j≥i} inv_j`
(Under rungs tail the other way). Returns
`{"shares": [...], "margin", "margin_source": "ladder-cumulative",
"absolute_probability": False}` or `{"error": ...}` on refusal.
The deepest rung's share is 1.0 BY CONSTRUCTION — the signature
that this is not a probability. B1/C1 may use shares ONLY for
cross-rung consistency checks (e.g. monotonicity), never as `p_fair`.

### `naive_ladder_fair(rungs) -> list`
THE WRONG BASELINE, for measurement and mutation tests only:
normalises all same-side rungs by their joint booksum. Never use
for pricing. It exists so the error stays measurable and so a
regression back to naive pricing fails the mutation tests.

### `anchor_fair_two_way(over_odds, under_odds, method=None) -> dict`
Fair `P(Over L)` from one line's own pair. `{"p_over", "p_under",
"fair_odds_over", "fair_odds_under", "booksum", "method"}`.

### `ladder_levels(rungs, anchor_line, anchor_p_over) -> dict`
Absolute `P(Over L)` for every rung by ratio-chaining from one
anchor, plus exact level masses `P(L_i < X ≤ L_{i+1})` between
adjacent listed rungs. Returns `{"error": ...}` when the anchor
line is not among the rungs or the anchor probability is not in
(0, 1). A gap between listed lines does NOT refuse (deviation
D-E5-1: SportyBet bookings ladders skip lines, e.g. 1.5/2.5/3.5/5.5;
the interval mass is simply coarser).

## 4. How B1 step 1 calls it (pool pricing)

In `story_selector.py` step 1, per fixture, replace the current
"de-vig every market" loop with:

```python
groups = {g["market_id"]: g for g in detect_ladder_groups(inventory)}
priced_ladders = {mid: devig_ladder_market(g) for mid, g in groups.items()}
# For each market in the inventory:
#   - if market_id in priced_ladders: p_fair comes from the ladder
#     result for that line (Over side; Under side likewise). The
#     market's booksum for reporting is the PER-LINE booksum, never
#     the cross-rung sum.
#   - elif the market is a partition (Corner Range, Exact Goals, ...):
#     devig_market(odds, k=1) on its mutually-exclusive outcomes.
#   - else: devig_market(odds, k=k) with k = number of simultaneous
#     winners (DC k=2; everything else k=1). DNB/DC fairs are derived
#     from the ONCE-de-vigged 1X2 (grading.dc_fair_odds_from_1x2),
#     never by de-vigging the DC/DNB ladder itself.
# Record on every priced leg: p_fair, fair_odds, method actually used,
# margin_source, absolute_probability, and (for ladder legs) the
# naive_booksum_over for audit.
```

Worked example (1 Dec board, Holstein Kiel v Cologne, Corners
Over/Under, market 166): naive booksum 2.588. Over 8.5: naive 0.282,
ladder-aware 0.698 (OO-EPC on 1.37/2.85, per-line booksum 1.081).
Over 10.5: naive 0.198, ladder-aware 0.471. The naive error on the
middle rung averages −11.9pp across the board's 1,253 ladder groups
(worst −54.1pp) — see `measurement.json`.

## 5. How the verifier (C1) calls it — D2/D3 re-derivation

- **D2 (DNB) / D3 (DC):** unchanged in shape — re-derive from the
  live 1X2 via `grading.devig_1x2` + `dc_fair_odds_from_1x2` /
  `dnb_fair_odds`. E5's contribution is negative and must be
  asserted in a C1 test: the verifier must NEVER de-vig a DC/DNB
  ladder by itself (the double-de-vig trap, already documented in
  `grading.py`). If a future C1 change touches D2/D3, the regression
  test `test_double_chance_sums_to_two` (DC fairs sum to 2) is the
  tripwire.
- **Ladder legs (corners/cards/shots/fouls/offsides/goals Over
  lines):** the verifier re-derives `p_fair` independently by
  calling `detect_ladder_groups` + `devig_ladder_market` on the LIVE
  inventory snapshot (same code, fresh inputs — the re-derivation
  is independent because the inputs are re-fetched, not because the
  function differs; the alternative independent path is the
  per-line `anchor_fair_two_way` on the same line, which must agree
  to within 0.5pp). A leg whose recorded `p_fair` differs from the
  re-derived value by more than the D2/D3 tolerance (±1.5pp) is a
  mismatch; a leg recorded with a `p_fair` equal (within 0.5pp) to
  `p_naive_over` is an ENGINE_MISMATCH-class error (the naive price
  shipped as fair). A leg with `absolute_probability == False` that
  carries a `p_fair` at all is a hard failure.
- **C1 `p_mm` and A5 `clv.py`:** both consume the default de-vig
  call — `devig_market(odds)` (OO-EPC default, §1). No separate
  ladder handling is needed inside `p_mm`/`clv.py` for ladder legs:
  they receive the already-ladder-corrected `p_fair` from B1 step 1;
  if they ever price a ladder market directly, they must go through
  §3, not `devig_market` on the rung list.

## 6. FL-GLM — fitted at the 30-day gate (designed now)

```python
from ladder import fit_fl_glm, fl_glm_gate, fl_glm_probabilities

fit = fit_fl_glm(rows, n_bootstrap=100, seed=7)
# rows: [(odds_list, winner_index), ...] — SCORED fixtures only,
# one market family (and one league) per fit.
# fit -> {"beta", "delta", "loglik", "loglik_beta_1",
#         "loglik_gain_per_row", "n", "ci_low", "ci_high",
#         "ci_excludes_zero", ...}
gate = fl_glm_gate(fit)   # {"switch": bool, "beta", "delta", "reasons"}
```

- `fl_glm_probabilities(odds, beta)`: p_i = π_i^β / Σ π_j^β.
  β = 1 is exactly multiplicative.
- Switch rule (binding): a family switches from OO-EPC to its fitted
  FL-GLM only when `n >= 300` (A4 minN) AND the bootstrap CI on
  δ = β−1 excludes 0. The gate returns a decision dict; it never
  auto-applies — the A4 significance gate / owner review acts on it.
- Cardozo caution (binding): β is fitted per family on SportyBet
  Nigeria football, NEVER imported with an assumed sign. β < 1 is
  accepted if the data says so.

## 7. Validation harness (the P3 test, built now, run on scored data)

```python
from ladder import compare_devig_logloss
out = compare_devig_logloss(rows)   # rows: scored (odds, winner) of ONE family
# out -> {"n", "oo_epc": mean log-loss, "proportional": ..., "shin": ...,
#         "power": ..., "winner": ..., "oo_epc_wins": bool}
```

- Run per family on G.O.A.T.'s scored fixtures when they exist
  (first scored morning: 3 Dec 2026). OO-EPC must win on 1X2 before
  it is treated as settled anywhere; a family where it loses reverts
  to `legacy_b1_method_for` for that family, with the negative result
  recorded in the findings register (F-E5-1).
- `devig_logloss(odds, winner, method, beta=None)`: −log p_winner
  for one scored book (single-winner only).
- Mutation test (in `test_ladder.py`, passing): a deliberately
  biased anti-power de-vig (p ∝ π^0.5) scores measurably worse than
  OO-EPC on longshot-heavy scored books (> 0.01 log-loss).

## 8. Deviations from ORACLE (recorded, deliberate)

- **D-E5-1** Missing rung: ORACLE refuses a ladder with a missing
  rung. G.O.A.T. does not refuse the anchored path on a gap
  (SportyBet bookings ladders skip lines). Ratio-chaining needs no
  adjacency; exact-level masses are still only between adjacent
  listed rungs.
- **D-E5-2** Booksum ≤ 1.15: ORACLE keeps the existing de-vig path
  untouched. G.O.A.T. classifies a nested set as `cumulative`
  whatever its booksum (the per-line anchor price is the same maths
  either way); `margin_small` flags when the ORACLE gate would not
  have fired.
- **D-E5-3** Anchor arithmetic: ORACLE's `ladder_levels` recovers
  absolute levels from conditional shares + anchor. G.O.A.T.
  ratio-chains raw implied probabilities from the anchor instead —
  exact under the proportional-margin assumption the pipeline
  already makes, and needing no adjacency. Same refusal when
  unanchored.
- **P3 default:** ORACLE's `p_fair_of` mapping (proportional /
  Shin / power) is superseded as the DEFAULT by OO-EPC (Peter's P3
  approval). The mapping survives as `legacy_b1_method_for`.

## 9. What this module does NOT do (so B1/C1 don't assume it)

- No selection, no Under-direction anything, no staking, no booking.
- No fetching, no file I/O, no state. Pure functions over odds.
- No partition detection: Corner Range / Exact Goals / Correct
  Score bands are mutually exclusive and are priced by plain
  `devig_market` — B1 must not route them through
  `devig_ladder_market` (their labels don't parse as Over/Under, so
  `detect_ladder_groups` correctly ignores them).
- No AH-ladder handling beyond the above: Asian handicap lines on
  SportyBet are separate two-way books per line; each is priced by
  `devig_market` on its own pair. (The closing-odds snapshot's
  `ah_ladder` is a different, display-side structure.)
- `detect_ladder_groups` groups by `(market id, market name)` only.
  Two different scopes sharing an id+name on one fixture would
  merge; none exists on the 1 Dec board, but B1 should assert
  group sizes look sane (2–8 lines) and log anything outside that.
