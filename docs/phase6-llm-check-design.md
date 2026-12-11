# Phase 6 — The LLM check: design + scaffolding

**Plan:** `IMPLEMENTATION-PLAN.md` §8 (Phase 6), decision 10 / Q5 layer 2.
**Base:** origin/main `727d15d` (rebased 10 Dec 2026 ~23:50 WAT; was
`dca9c8d` when first cut). **Branch:** `feat/phase6-llm-check`.
**Status:** design + scaffolding ONLY, plus the grading scaffolding
(§11). No live LLM call is wired anywhere in this repo yet. The real
advisor is a follow-up job, after Peter decides (§8).

**Shape — DECIDED by Peter 10 Dec 2026 ~23:39 WAT** (delegated
decision, "decide what's best"): advisory only, gated short list
only, strict per-check limit 20s + per-run cap 600s, fallback
records "LLM check did not run", no secrets in code, deterministic
checks untouched. The 20s/600s numbers are the design's numbers (§5);
they stand as decided. What is still open is §8: which LLM /
connection, and the budget confirmation.

**Files in this PR:**
- `files/llm_check.py` — the step (flag, short list, evidence payload,
  advisory application, record, time limits). Stdlib only.
- `files/llm_grading.py` — the grading (§11): hit rate taken vs not
  taken, calibrated-edge delta and CLV delta of taken modifies vs the
  engine-alone baseline, trust verdict. Stdlib only. Fake data in
  tests; reads only recorded verdicts + existing scoring + existing
  closing prices.
- `files/tests/test_phase6_llm_check.py` — 33 targeted tests, fake LLM only.
- `files/tests/test_phase6_llm_grading.py` — 12 targeted tests, fake data only.
- `files/merge_main.py` — one fail-open call site after `normalise_board`.
- `files/build_report.py` — `render_llm_check_line(v)`, one call site.
- `docs/phase6-llm-check-design.md` — this document, in the repo.

---

## 1. The job, narrowly

The LLM check reads **one pick at a time** with its evidence and answers
two things: **keep or modify** — and if modify, **which market**, with the
**evidence-backed facts** that support the change.

**It receives** (one pick, nothing else — see `build_llm_check_input`):
fixture, league, kickoff; the pick (market, outcome, line, odds,
calibrated edge, confidence, implied/raw probability); the story (name
+ central numbers μ home / μ away / μ total / μ corners, or
"not available" when there is no story verdict); the rationale; the
data sources (previews found, thin-data flag, evaluated family names
only — names, not the full per-family blobs, to keep the payload lean).

**It never does:** set odds; invent data; touch the board; see another
fixture, a slip, or the board; re-derive numbers; audit evidence;
gate anything. The deterministic checks (Phase 5) are untouched and
stay LLM-free. The LLM is a second pair of eyes, not a second engine.

**Advisor interface contract** (for the follow-up job that builds the
real advisor): a callable `advisor(payload, timeout_s) -> dict`, where
payload is the JSON-safe dict above and the return is
`{"verdict": "keep"|"modify", "market": str, "outcome": str,
"facts": [{"claim": str, "field": str, "value": number|str}, ...]}`.
`market`/`outcome` are required for a modify; `facts` may be empty.
Anything else is recorded as **unusable** and the pick stands.
The advisor receives the per-call timeout and is expected to stop at
it; the runner enforces it regardless (daemon thread + queue).

## 2. Short list — the exact rule

A pick is checked iff **all three** hold:

1. `verdict == "SELECTION"` (a shipped pick, not a No bet);
2. it passes the Phase 3 edge gate — calibrated edge (`value_edge`)
   **strictly > 0**, the same bar as `goat_scoring.edge_gate_passes`.
   No odds floor, no odds ceiling;
3. it is the **final** pick after the merge-time story application
   (the step runs in `merge_main.py`, after the final pick is settled
   — fall-through swaps and story binds are already reflected).

**Measured size on the recorded boards** (proof script
`proof_flag_off.py`, run 10 Dec 2026): **131 picks (9 Dec, 142
fixtures)** and **88 picks (10 Dec, 100 fixtures)** — so roughly
**90–130 LLM calls per board**. The short list is the whole gated
board. Any narrowing (slip legs only, top-N by edge) is Peter's call;
it would cut calls and cost roughly in proportion, but the check's
value — catching a bad pick before it ships — applies to every shipped
pick, not just slip legs. This design adopts the plan's rule as-is.

## 3. Advisory only — how the engine decides

The engine reads the recommendation and applies it only on its own
terms (`apply_llm_recommendation`):

- **keep** → taken, action "kept". The pick is unchanged.
- **modify** → the engine takes it **only when both** hold:
  - **(a) every cited fact verifies** against the engine's own data
    (`default_verify_fact`: numbers within 0.05 of the engine's
    number — tighter than the one-decimal rounding the engine prints;
    strings exact, case-insensitive; an unknown field or a malformed
    fact never verifies). **One unverifiable fact declines the whole
    recommendation** — the engine never takes half a case.
  - **(b) the recommended (market, outcome) is one the engine itself
    priced** (a candidate in the engine's priced pool for that
    fixture). The new odds / edge / confidence come from **that
    candidate** — the LLM never sets a number. A market the engine
    never priced is declined: the LLM cannot invent a market.
- **Anything else declines**: the engine keeps its pick, records
  `taken: false`, `action: "kept"`, and the reason
  (`decline_reason` names the unverifiable field(s), or "recommended
  market not in the engine's priced pool", or "no priced pool
  supplied to re-price the recommended market").
- `decision_reason` is **not** rewritten by this step — the record and
  the board line carry the change (the follow-up job's call).
- A taken modify also moves `market_id` / `specifier` to the
  candidate's (when the candidate carries them). Found by the
  grading work (§11): without this the verdict kept the engine
  pick's market_id on the new market, and the CLV match — which keys
  on market_id + specifier + outcome — could never find the shipped
  pick's close.

**Priced-pool wiring (open point, stated plainly):** the merge hook
today passes no candidate pool (`candidates_by_event=None`), so until
the follow-up wires the pool lookup in, **every modify is declined**
with "no priced pool supplied". That is deliberate: a modify must
never be taken on trust. The take path is proven in tests with an
explicit pool (`test_modify_verifiable_facts_is_taken`).

## 4. The record — verdict fields + board line

Every short-listed pick gains a `verdict["llm_check"]` record
(JSON-safe, every field always present):

| Field | Meaning |
|---|---|
| `status` | `ran` / `not_run` / `timed_out` / `unavailable` / `unusable` |
| `reason` | why it did not run / why unusable / advisor failure **type only** (never the message — it could carry a credential) |
| `recommendation` | `keep` / `modify` / null |
| `recommended_market`, `recommended_outcome` | the modify target, or null |
| `facts` | the advisor's facts, as returned (only when ran) |
| `facts_verified` | bool / null |
| `unverifiable_facts` | the facts that did not verify |
| `decline_reason` | why a modify was not taken |
| `taken` | true = engine followed it; false = declined; null = no recommendation |
| `action` | `kept` / `modified` / null |
| `changed_from` | the engine-alone pick in full — `{market, outcome, market_id, specifier, odds, value_edge, confidence, raw_prob, implied_prob}` before a taken modify, or null. Market/outcome alone would leave the grading baseline uncomputable once the verdict is overwritten (§11). |

**Board line** (`build_report.render_llm_check_line`, next to the
goal-verifier block — a line on the evidence, never a verdict of its
own):

- no record (flag OFF, old boards) → **no line at all** (byte-identical);
- `not_run` / `timed_out` / `unavailable` / `unusable` →
  **"LLM check did not run"** + the reason in parentheses. The board
  never silently pretends the check ran;
- `ran` + keep → "LLM check: keep";
- `ran` + modify + taken → "LLM check: modify to \<market outcome\> — taken";
- `ran` + modify + declined → "LLM check: modify to \<market outcome\>
  — declined (\<reason\>)".

The validator does not reject unknown verdict keys (checked:
`validate_board.py` enforces no verdict key set), so the record
cannot fail a board on shape. The checklist reads the record, not a
new gate: there is **no blocking gate** on the LLM check — a board
whose check did not run still ships, honestly labelled.

## 5. Fallback + time limits (DECIDED — Peter, 10 Dec 2026 ~23:39 WAT)

- **Unavailable / slow / unusable:** the run still completes. The
  pick stands, the record says so, the board prints "LLM check did
  not run". The step never fails the merge (the hook is fail-open:
  an exception in the step is counted, picks stand, only the
  exception type is recorded).
- **Per-call timeout (20 seconds**, `GOAT_PHASE6_LLM_TIMEOUT_S`,
  default 20): a short evidence prompt should answer in 2–5s; 20s is
  4–10× headroom, and a slower call is cut before it can eat the
  board window. Enforced by a daemon thread + queue, so a hung call
  can neither stall the run nor block process exit. **Decided** —
  this is the design's number, confirmed by Peter's 23:39 WAT
  delegation (the grading spec sets no time limits; these numbers
  stand as the design's).
- **Total budget (600 seconds / 10 minutes per board**,
  `GOAT_PHASE6_LLM_BUDGET_S`, default 600): at a typical 3s/call the
  ~90–130-call short list finishes in ~5–6 minutes; when the budget
  is spent, the remaining picks record "did not run" (reason: time
  budget exhausted) and the step stops. The morning board window
  tolerates 10 minutes; the budget caps the worst case. **Decided**,
  same delegation.
- **Sequential in this scaffold.** Parallel calls (e.g. 5 concurrent)
  would cut wall time but add failure modes; they are a follow-up
  optimisation, not assumed here.

## 6. Secrets + approved connection — BLOCKED on Peter's step

- **No API key, token or password** appears in code, files, logs or
  chat. The real advisor will read its key through the approved
  connection only (`goat_env.get(...)` — name only, never the value,
  never printed). This module reads no key at all.
- **No approved connection exists for any LLM today.** There is no
  `custom.meta-model-api` connector, and no Anthropic/Claude API
  connector, in `~/workspace/custom-connectors/`. No key is on file.
  That is recorded here as blocked on Peter's step, not worked around.
- **Reachability, verified 10 Dec 2026 ~21:35 WAT from this VM:**
  general egress works (`example.com` 200), but `api.meta.ai` is
  **blocked at the egress proxy** (CONNECT returns 403 Forbidden;
  same finding as 7 Dec, now with the cause). `api.anthropic.com`
  **is reachable** (405 on a bare GET — the endpoint answers) and
  `api.openai.com` is reachable (401). So the Meta route needs an
  egress allow-listing as well as a key; the Anthropic route needs
  only the key. Re-check both when the key lands.

## 7. Cost / budget estimate (honest, with the arithmetic shown)

**Calls per board:** 88–131 measured (§2); planning figure **110**.

**Tokens per call (planning estimate):** ~2,000 input / ~250 output.
Basis: rationale median ~1,250 chars (~310 tokens) on the recorded
boards; story + central numbers + structured fields ~400; prompt
instructions + JSON shape ~800–1,000; output (keep/modify + market +
1–3 facts) ~150–300. **This is an estimate, not a measurement** — the
first live trial must log token counts per call (counts only, never
prompt content) and re-state the estimate from measured counts.

| LLM (Standard tier) | In / Out per 1M tokens | Per call | Per board (110 calls) | Per day (2 boards) | Per month |
|---|---|---|---|---|---|
| **Muse Spark 1.3 Standard** (Meta Model API) | $1.25 / $4.25 | $0.0036 | **~$0.39** | ~$0.78 | **~$23** |
| **Claude Haiku 4.5** (Anthropic) | $1.00 / $5.00 | $0.0033 | **~$0.36** | ~$0.72 | **~$22** |
| Muse Ember 1.1 (Meta, cheapest) | $0.07 / $0.35 | $0.00023 | ~$0.03 | ~$0.05 | ~$1.50 |
| Muse Wonder 1.0 (Meta, frontier) | $4.00 / $20.00 | $0.013 | ~$1.43 | ~$2.86 | ~$86 |

Prices cross-checked 10 Dec 2026 against multiple published rate
cards (Meta Model API: Spark $1.25/$4.25, cached input $0.15;
Ember 1.1 $0.07/$0.35; Wonder $4.00/$20.00. Anthropic: Haiku 4.5
$1.00/$5.00, cached input $0.10). Re-verify against the provider's
own pricing page before budgeting — prices move.

**Notes:** Spark Contributor ($0.10/$0.20) is **not recommended**:
it lets Meta train on prompts, and board evidence is the user's own
work — Standard is the right tier. Meta offers $20 in free starter
credits for new Model API accounts (about 50 boards at the Spark
rate). Ember's free period ends 15 Dec 2026 — do not budget on it.
Cached input ($0.15/M Spark, $0.10/M Haiku) will cut the real bill
further once the repeated prompt prefix is cached; the estimate above
assumes **no caching**, so it is an upper bound on that side and a
planning estimate on the token side.

**Budget recommendation:** approve **$25/month** for the two daily
boards at the Spark or Haiku rate, with a hard stop: if a month's
measured spend passes $25, the step is switched off until Peter
reviews (the flag is the switch). The real cost driver is calls per
board, which is fixed by the short-list rule — the budget cannot
drift unless the rule changes.

## 8. RECOMMENDATION — the exact decisions Peter must still make

The shape is **decided** (10 Dec 2026 ~23:39 WAT, delegated):
advisory only, gated short list only, 20s per call / 600s per board,
fallback "LLM check did not run", no secrets, deterministic checks
untouched. Two decisions remain open — one answer each:

1. **Which LLM (which connection)?** Recommended: **Claude Haiku 4.5
   via the Anthropic API first** — because its endpoint is reachable
   from this VM today and it costs the same as Spark (~$0.36 vs
   ~$0.39 per board). **Muse Spark 1.3 Standard via the Meta Model
   API** is the preferred long-term home (same model family as the
   agent that powers this system; Standard tier does not train on
   prompts) — switch to it once `api.meta.ai` is allow-listed through
   egress. Do **not** use Spark Contributor (training rights) or
   Wonder (3.7× the cost for no needed gain). Ember 1.1 is a trial
   option only after the step proves itself on Haiku/Spark.
2. **Budget?** Recommended: **$25/month** for the two daily boards,
   flag-off as the hard stop (§7).

**Decided already (not re-asked):** the short-list rule — the gated
picks from Phase 3, exactly as §2 states (88–131 calls/board);
Peter may still choose slip legs only (roughly halves calls and
cost). The time limits — 20s per call, 600s total per board (§5);
both are env vars, Peter may set either number.

**Peter's steps once he decides:** (a) supply the API key for the
chosen LLM **via a Secure Vault card** (never paste it in chat);
(b) confirm the tier (Standard, not Contributor, for Meta);
(c) confirm the budget. The follow-up job
then: registers the connector, builds the advisor behind the flag
(still OFF), wires the priced pool into the merge hook, runs a trial
on a past board with token counts logged, and brings the measured
cost + the trial's take/decline counts back to Peter before the flag
is ever flipped on live.

## 9. What is NOT built here (do not mistake the scaffold for the step)

- No advisor implementation, no HTTP call, no SDK import, no key.
- No parallel calls, no prompt caching, no cost logging (token counts
  are a follow-up job's first trial output).
- No priced-pool wiring in the merge hook (see §3) — every modify is
  declined until that lands.
- No change to the deterministic checks, the gate, the story, the
  slips, or the checklist gates. No new blocking gate.
- No promotion mechanism for the LLM layer (§11): whatever the
  grading says, recommendations stay advisory. Promotion is a future
  decision, out of scope here.
- No register entry: this is a new feature, not a defect found, and
  the in-flight numbers are spoken for (F-287 by PRs #123/#125,
  F-288 by PR #128; F-289 by PR #125's renumber, F-290 claimed by
  both PR #133 and PR #139) — filing one here would collide.

## 10. Proof bar (plan §8, adapted to scaffolding)

All with a **fake LLM, never a real call**. Targeted suites (from
`files/`): `tests.test_phase6_llm_check`: **33/33 pass**;
`tests.test_phase6_llm_grading`: **12/12 pass** (45/45 together,
0.188s). Neighbours: `tests.test_build_report` +
`tests.test_phase3_edge_gate`: **56/56 pass**.

| Proof | Result |
|---|---|
| (a) fake modify, verifiable facts → taken, change + facts recorded | PASS — market/outcome/odds/edge taken from the engine's candidate (1.25 odds, edge 12.4); `changed_from` the full engine pick {1X2, Home, market_id, specifier, odds 1.82, edge 18.9, confidence 70.0, raw_prob 81.2, implied_prob 51.3}; 2 facts recorded, `facts_verified` true |
| (b) fake modify, unverifiable facts → kept, decline recorded | PASS — pick unchanged; decline names `value_edge` and `ppda`; board line shows "declined (fact(s) not verifiable…)" |
| (c) LLM unavailable → run completes, "LLM check did not run" | PASS — advisor raising `ConnectionError` on every pick: run completes, 2/2 `unavailable`, picks unchanged, board line "LLM check did not run (advisor failed (ConnectionError))". Also flag ON with no advisor: 131/131 (9 Dec) and 88/88 (10 Dec) `not_run` |
| (d) slow fake LLM → time limit fires, run not stalled | PASS — fake sleeps 0.6s/call, limit 0.05s: 2/2 `timed_out`, whole step < 1s (limit, not the 1.2s of sleeps) |
| Flag OFF byte-identical on the 9 + 10 Dec boards | PASS — proof script `proof_flag_off.py`: deep-equal on both boards, no `llm_check` key added anywhere, even with an advisor passed in |
| Short list on the real boards | 131 (9 Dec) / 88 (10 Dec) gated picks; fake keep-advisor end-to-end: 131/131 and 88/88 ran + taken, picks unchanged |
| Unusable recommendation / unknown market / no priced pool / budget exhausted | PASS — each declines or records correctly, pick unchanged (tests in the suite) |
| Grading: trust flips the right way (§11) | PASS — synthetic graded data: an improving fake advisor (taken modify, edge +3.1, CLV +0.045) is `trusted`; a worsening one (edge −6.5, CLV negative) is `not_trusted`; edge-up-but-CLV-down is `not_trusted` (both measures must pass); no taken modify / no close at all is `insufficient_data` |
| Grading on the recorded 9 + 10 Dec boards | PASS — proof script `proof_grading.py`: fake taken-modify (3), declined (2), keep-taken (2), not-run (rest) per board per scenario; CLV deltas match an independent `log(odds/close)` computation from the raw closing entries; hit rates match a direct count from scores.json; trust `trusted` on the improving scenario and `not_trusted` on the worsening one, on both boards. 10 Dec has no scores.json yet (unscored), so its hit rates are None and only edge/CLV deltas are verified there |
| Grading record round-trips to disk | PASS — `llm_grading_<date>.json` writes and reloads JSON-safe |

**Not run (stated plainly):** the full suite — free memory was 750 MB
at run time, below the gate's 1000 MB floor (load 3.57 was inside
the gate). Only the targeted modules + two neighbour modules ran.
The parent verifies CI on the PR. **Rebase (done 10 Dec ~23:44 WAT):**
rebased cleanly onto origin/main `727d15d` (PR #125 Phase 4, PR #123,
PR #128, PR #132, PR #134, PR #136 merged since the branch was cut).
Re-verified after the rebase: the merge hook still sits after
`normalise_board` and the final pick is settled (merge_main.py
~line 423, before verdicts.json is written), and the short-list rule
still matches the Phase 3 gate (`value_edge` strictly > 0, the same
bar as `goat_scoring.edge_gate_passes` with threshold 0.0). Targeted
33/33 + neighbours 56/56 + proof script re-run after the rebase —
no drift.

## 11. Grading the LLM check — the spec, folded in

**Source:** `LAST30DAYS-DECISIONS.md` §2 (decided 10 Dec 2026
~21:30 WAT, under Peter's delegation): "The grading itself lands
with the Phase 6 build." The four spec bullets, verbatim in
substance, then how this build implements each:

1. **"When the LLM check runs, record every keep/modify
   recommendation per fixture: what the engine picked, what the LLM
   recommended, whether the engine took it."** — the record is
   `verdict["llm_check"]` (§4): `recommendation` (keep/modify),
   `taken`, `action`, and — this is the gap the grading work found
   and closed — `changed_from` now carries the engine-alone pick in
   full (market, outcome, market_id, specifier, odds, value_edge,
   confidence, raw_prob, implied_prob), not just market/outcome.
   Without the full snapshot the engine-alone baseline would be
   uncomputable after a taken modify overwrites the verdict. A taken
   modify also moves `market_id` / `specifier` to the candidate's
   (§3), so the shipped pick's close can be matched at all.
2. **"Grade the LLM on the same fixtures: hit rate of
   recommendations taken vs not taken, and — the deciding measure —
   whether taking the recommendation improved calibrated edge and
   closing-line value, not broad accuracy."** — `files/llm_grading.py`
   (`grade_board`):
   - **Hit rate** (reported, never deciding): taken (keep-taken +
     modify-taken, shipped pick won / graded) vs declined (engine
     pick won / graded — the pick was unchanged, so the result IS
     the engine pick's result). Ungraded fixtures are excluded and
     counted. Not-run picks enter neither rate.
   - **Calibrated-edge delta** (deciding, per taken modify):
     shipped `value_edge` − `changed_from` `value_edge`. Both
     numbers are the engine's own.
   - **CLV delta** (deciding, per taken modify): shipped CLV −
     engine-alone CLV, both computed from `closing_prices.json`
     with ONE matcher (eventId + market_id + specifier + outcome,
     snapshot strictly before kickoff — the same rule as
     `clv.match_closing_price`). One matcher both sides keeps the
     delta unbiased: if the shipped side came from scores.json and
     the baseline from closing prices, a difference in matching
     rules could manufacture or hide a delta. Where scores.json
     also carries a `clv_log` for the shipped pick it is
     cross-checked and mismatches are counted, but the delta uses
     the computed value. If the shipped pick's CLV is computable
     from neither source it is unavailable, and the fixture is
     excluded from the CLV mean with its reason counted. CLV is the
     log form, `log(odds_taken / odds_close)` — the plan's
     definition, verbatim.
3. **"The LLM layer is trusted only if its graded record beats the
   engine alone on those measures. If it does not, its
   recommendations stay advisory and are not promoted."** — the
   trust rule: `trusted` only when BOTH deciding measures are
   computable and positive on the taken modifies (mean edge delta
   > 0 AND mean CLV delta > 0). Either computable mean ≤ 0 →
   `not_trusted`. No taken modify, or neither measure computable
   (and neither failed) → `insufficient_data`: the layer stays
   advisory, trust is never assumed by default. Hit rate is
   reported alongside and never decides trust. There is **no
   promotion mechanism** in this job — whatever the verdict,
   recommendations stay advisory; promotion is a future decision,
   out of scope.
4. **"The grading rides on the existing scoring (same fixtures,
   same results, same closing prices) — no new data source."** —
   the module reads only `verdicts.json` (the llm_check records),
   `scores.json` (results, plus the shipped-CLV cross-check) and
   `closing_prices.json` (both sides of the CLV delta). No new
   fetch, no new file family, no re-grading of markets.

**The record** — one per board, `llm_grading_<date>.json` in the
run folder, written by `llm_grading.write_grading_record`
(`python3 llm_grading.py <run_dir>` after scoring, when results
and closing prices exist):

| Field | Meaning |
|---|---|
| `date` | board date |
| `generated_from` | which three inputs were read (verdicts / scores / closing prices) |
| `counts` | short_listed, ran, taken_keep, taken_modify, declined, not_run, timed_out, unavailable, unusable, graded, ungraded |
| `hit_rate.taken` / `.declined` / `.taken_modify` / `.taken_keep` | `{n_graded, n_win, hit_rate}` each (hit_rate null when n_graded is 0) |
| `edge_delta` | `{n, mean, per_fixture: [{eventId, fixture, engine_edge, shipped_edge, delta}]}` over taken modifies |
| `clv_delta` | `{n, mean, n_excluded_no_close, cross_check_mismatches, per_fixture: [{eventId, fixture, engine_clv_log, shipped_clv_log, delta, shipped_source, engine_source}]}` over taken modifies |
| `trust` | `{verdict: trusted / not_trusted / insufficient_data, reason, promotion: "none — recommendations stay advisory; promotion is a future decision, out of scope"}` |
| `rows` | one row per short-listed pick: eventId, fixture, status, recommendation, taken, action, cohort, engine_pick, shipped_pick, result, shipped_clv_log, engine_clv_log, edge_delta, clv_delta, clv_sources |

**What grading does NOT do:** it never calls an LLM, never changes
a pick, never re-grades a market (the result comes from the existing
scoring), never adds a gate — a board whose check did not run still
ships, and a board with no taken modifies grades as
`insufficient_data`, not as a failure.

## 12. Advisor built 11 Dec 2026 — Muse Spark via Muse tokens ($0)

Peter approved continuation. Transport is a file bridge
(`files/llm_advisor.py`): the pipeline agent (Muse Spark on Muse
tokens, no API key, $0) answers one request JSON per pick; missing
response fails open as "did not run". Priced pool wired in
`merge_main.py` from batch candidates (168 fixtures on 11 Dec board).
Flag `GOAT_PHASE6_LLM_CHECK` stays OFF; advisor additionally requires
`GOAT_PHASE6_ADVISOR=filebridge` + bridge dir. Trust only when
calibrated-edge delta AND CLV delta of taken modifies are both
positive and computable (`trust_verdict`, llm_grading).

Trial 11 Dec recorded board, 20 short-listed picks: pass 1 no
responses -> 20 unavailable, picks stand (fail-open). Pass 2 with
advisor responses -> 20 ran, 18 keep, 2 modify taken through priced
pool (Cluj 17% conf 1X2 Home @6.25 -> Over/Under Over 3.5 @2.05;
Shkendija 17.4% DNB Away @5.8 -> Handicap Away (+1.5) @1.76).
Tokens: 13,814 input / ~700 output for 20 calls (~691 in, ~35 out
per call, estimator-labelled), cost $0. Full-board projection at
~110 calls: ~76k input tokens/board.

Research grounding: previous — value audit 5 Dec (CLV second,
calibration first), story-first design (advisory only, deterministic
checks LLM-free). Real-time web 11 Dec: LLM-as-judge reliability
audits show verdict instability and judge error even with ground
truth (arxiv.org/pdf/2610.12083; agussudjianto.substack.com/p/
when-the-judge-is-wrong), supporting advisory-only + fact
verification + priced-pool-only, never gating. CLV/calibration
evaluation research (sportslabshq.com/media/research/
SportsLabs-SLR-2026-01-Pricing-Mispricing-Staking.pdf;
zippyoddsapi.com/blog/sports-betting-model/) supports trust only on
positive calibrated-edge AND CLV deltas, not hit rate alone.
