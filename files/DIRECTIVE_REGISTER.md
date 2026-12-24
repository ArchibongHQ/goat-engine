# Directive Register — GOAT AI board, labels, slips, scoring

Consolidated 12 Dec 2026 (Peter, option A); C-plus amendment 12 Dec 2026 16:18 WAT (Peter approved penalty ranking + story assignment fix): every fixture analysed, story selector assigns, negative EV never blocks analysis/assignment, and blocks slips only
through the clean-slip floor below (15/16 Dec 2026).
This file is the one place where directive precedence is stated.
When two rules appear to conflict, the higher number below wins;
the lower rule still applies everywhere it does not conflict.
Rule text lives in the code and docs named under each entry — this
register fixes their order, it does not replace them. Slip
definitions and parameters live only in `slips_config.json`.
Pipeline rules live in `~/workspace/daily-runs/AGENTS.md`.
All times WAT (Africa/Lagos).

## The consolidated directive (F-348 + C-plus F-350, Peter, 12 Dec 2026)

Every fixture is analysed and the story selector assigns its bet
market (story pick, else story-aligned fall-through). Negative EV,
value edge, confidence, data-thin, story labels, evidence delta and
raw edge never prevent analysis or assignment: they are printed
labels and ranking penalties, except the clean-slip floor (Peter,
15 Dec 2026; floor 16 Dec 09:15 WAT, PR #445): a clean slip leg
needs push-corrected lb_ev at least -0.218 (`leg_parity.clean_lb_ok`);
below that, Lottery-only labelled, with the already-booked
Overnight record as the one other label-only exception. No point-EV
requirement sits in the clean test. Slips fill penalty-ranked
cleanest-first from admitted selections. Full reconciliation:
`docs/audit-reconciliation-2026-12-16.md` (issue 459).
Headline scoring is slip legs as shipped with clean/labelled split
printed; board-only labelled selections are scored separately.

## Precedence

### 1. Exclusions that beat everything

SRL fixtures are never acquired, analysed or booked. A fixture
with no markets offered, no data at all, or a kickoff already
passed / inside the booking buffer is No bet with a structured
reason code. These are the only No bet outcomes.
Sources: `board_gate.py` `_no_market_or_data`, `acquire.py` SRL guard.

### 2. Every fixture analysed; story assigns the market

Every other fixture is analysed and is a SELECTION carrying the
story selector's market: story pick first, then story-aligned
fall-through in story order, then explicitly story-aligned
candidates. No max-edge assignment, no near-tie bar, no edge gate,
no eligibility veto, no odds ceiling/floor, no probability bar.
Under-direction story markets pivot to the next story-aligned
market (rule 17); if no story market is priced, the best available
non-Under market is assigned and labelled story-unaligned.
Thin/non-senior/no-story fixtures are analysed, labelled, and
routed (NONSENIOR), never excluded.
Sources: `goat_scoring.decide_pick`, `goat_merge._apply_story_phase3`,
`board_gate.py`, `story_gate.py`.

### 3. Labels + ranking penalty, never deletion or fencing

Every gate a selection fails is recorded in `gate_labels`
(negative EV/value, confidence, data-thin, story unaligned/against,
evidence delta, raw edge, M1, NOT_SUPPORTED audit, missing
verifier, coherence) with `ranking_penalty_pts` (25 per label).
Labels rank a selection below cleaner selections on every slip;
they never delete it, never make it board-only, and are printed
truthfully on board and slip legs.

### 4. Slips fill from all assigned selections

Every assigned SELECTION may make slips (Under-direction, GG-No and
cut-family product definitions excepted, and clean slips take only
legs inside the -0.218 floor above). Penalty ranking
cleanest-first fills each category to its max/band: Top 5 = 5,
family/defensible = 10, Lottery/NONSENIOR/Overnight = 40 quota/max,
band slips accumulate into [3,4) / [100,200) / [1000,2000) /
[20000,30000) with ceilings enforced (skip legs that overshoot;
rename only when the floor is genuinely unreachable, reason
recorded). M1 and evidence-delta are penalties, not blockers.
Sources: `slip_builder.eligibility`, `slip_eligibility.eligibility_v2`.

### 5. Integrity and balance rules kept

Halves at most 35% of non-lottery generic slip legs (guard swaps
for non-halves replacements; never empties a leg with no
replacement), family haircuts, raw-edge-over-10 demotion,
combined-odds cap 1000 where configured, leg caps (40 pipeline,
50 site), one leg per fixture per slip, dedup with F-342
keep-legs treatment for family products and Defensible, senior
routing, family definitions, Tier-1 calibrated-pool spec,
30-minute kickoff buffer and gone-market drop at booking, exact
bookAs matching, Nigeria share-code API only, never login/stake.

### 6. Scoring honest

Headline = slip legs as shipped, clean/labelled split printed
beside it; calibration/CLV/tracker follow shipped legs with the
labelled subset reported. Board-only labelled selections (assigned
but on no slip) are scored separately, never headline. Validator
R29 fails only untruthful story flags; unaligned/odds-implied are
labels (WARN). R30: every SELECTION is slip-eligible. R21: No bet
only kicked-off/no-markets/no-data/SRL.

### 7. Honesty rules bind every layer

No invented data; "Not publicly available" is valid. Figures carry
source/timestamp. Label counts, story exact/aligned rates, slip
fill and shortfalls are printed, not smoothed. Rationale appears
under every shipped pick, never compressed away.

## Superseded — do not reintroduce

- No bet / board-only fencing for negative EV or value, low
  confidence, story conflict, thin data, M1, evidence delta
  (superseded by C-plus F-350). Max-edge assignment and the
  5-point near-tie bar are deleted.
- KEEP_LABELLED never eligible (superseded 11 Dec 2026, rule 5).
- Tier 1 sourced from all fixtures regardless of board labels
  (superseded by the 12 Dec 2026 consolidation fix, rule 4).
- AGREE / MODIFY / REJECT board labels; Agree-only / Modify-only
  slips; nesting / exposure caps (retired 1–7 Dec 2026).
- Stale-odds gate (removed F-346): acquired day odds ship at any
  recorded age; booking live-verifies market existence and the
  kickoff buffer only.

## F-351 audit fixes (Peter, 12 Dec 2026)

- Push-market EV is unconditional everywhere:
  EV = P(win)*odds + P(push) - 1. Headline confidence is true
  win probability; win/push/lose printed for DNB/AH.
- One aligned definition: exact or chosen same-side fall-through;
  opposite-side/family-only is unaligned, labelled, penalty-ranked.
- Halves/both-halves claims shrink toward implied (keep 35% of
  excess) until 7 scored days prove otherwise.
- Booking backfills after drops from the penalty-ranked pool;
  shortfalls renamed to achieved odds on every surface; drop
  counts report unique tuples/instances/fixtures.
- Upstream batches carry no edge gate; cron bodies carry no gate
  flags. R27 warns labelled selections, fails unlabelled ones.
  Under legs pivot, never ship. Rationale regenerated from final
  assigned market/fields; leg-level labels for non-verdict legs.

## Changing this register

A new Peter directive that conflicts with a rule above is added
here with its date and the rule it supersedes, in the same change
that lands the code. A code change that alters precedence without
updating this file is incomplete.

## F-352 goals-rich leagues Option A (Peter, 12 Dec 2026 21:55 WAT)

- Soft dynamic prioritisation: Tier A/B goals-rich leagues get
  earlier enrichment/preview order and a ranking-only bonus in
  three_odds (A +1.50/B +0.75) and top_5 (A +1.00/B +0.50,
  goals-aligned markets only), inside the C-plus penalty tier.
- Never changes confidence/probability/EV/story/eligibility;
  cannot rescue a labelled/gated leg past a clean leg; labels
  printed as before. Max 2 legs/league/slip, relaxes rather than
  shipping short. No quota.
- Canonical country+competition+seniority registry
  (league_goals_registry.json); ambiguous bare names (Bundesliga,
  Premier League) get no bonus without a country hint. Austria
  watch = no boost. Premier League 2 non-senior, never bonused
  on senior slips.
- SHADOW-FIRST: shipped ranking unchanged, would-be legs logged
  in slip notes; promotion only after recorded-board backtest +
  14 scored shadow days + Peter decision. Kill switch in
  slips_config global.goals_rich.

## Goals-rich priority-first (Peter, 15 Dec 2026 12:34 WAT)

- Supersedes the soft-bonus-only reading above for three_odds and
  goal_rush: picks come from priority goals-rich leagues first.
  Order: registry Tier A, Tier B / measured goals-rich, measured-ok
  or strong-fixture evidence, unmeasured leagues as deprioritised
  fill, measured-low leagues last and excluded unless strong
  fixture evidence or exclusion would leave fewer than 3 legs.
- Registry expanded from settled history (sample >= 100 senior
  leagues, shrunk metrics); country is carried into the Tier 1
  pool so ambiguous league names resolve to the right country.
  A league with no sourced rate is unmeasured, never silently
  treated as goals-rich; the reason is stamped on every leg.
- Harm monitor unchanged: paired ON/OFF recording, INSUFFICIENT
  until 30 live paired units, kill switch human-only.

## GG-No banned, GG-Yes whitelisted (Peter, 16 Dec 2026 13:24 WAT)

BTTS/GG-No is banned exactly like Under: never select, book or ship,
in every spelling and compound (GG/NG No, BTTS No, Both Teams To
Score No, Home & No). Only GG-Yes is whitelisted and competes. A
story pick whose best expression is GG-No pivots to the best
dominant-team market the story supports, with the pivot and the
original GG-No recorded. Asian Handicap is preferred when it is
that market, not by default (Peter, 18 Dec 2026 18:45 WAT: 60 of 62
pivots on the shipped 18 Dec board landed non-handicap, 2 landed
handicap). The same pivot rule covers Under: never Under or GG-No,
pivot to the best dominant-team market, record the pivot. Half GG/NG mixed outcomes
(Yes/No, No/Yes) are not flagged by this ban. One shared classifier:
`market_register.is_gg_no`, used by board_gate, slip_builder,
merge_main, goat_merge, build_feeling_lucky, verify_board,
validate_board, safety_gates and the booking bind in
book_slips_api (drop reason `gg_no_banned`).

## Audit reconciliation (issue 459, 16 Dec 2026)

- Clean-slip floor as above: push-corrected lb_ev >= -0.218,
  `leg_parity.clean_lb_ok`, PR #445. This is the resolved rule; the
  unqualified C-plus slip text is superseded at slip membership only.
- Calibration: live map is F7 interim fitted (`F7_INTERIM_BANDS`,
  `F7_INTERIM_ENABLED = True` in `goat_scoring.py`); the old 9 to 33
  point band table is superseded for live picks, diagnostics only.
- Kickoff buffer: 30-minute kickoff buffer in the delivered-board
  booker (`KICKOFF_BUFFER_MIN = 30`); older 10-minute text is
  superseded for the main board.
- GG-No banned like Under, only GG-Yes whitelisted (section above).
- Dated record: `docs/audit-reconciliation-2026-12-16.md`. The
  daily-runs rules copy syncs from it after merge, with the code.

## Lottery sanity fence, Option A (Peter, 17 Dec 2026 09:49 WAT)

- The Lottery admits only odds 1.10 to 2.50, confidence at
  least 50 percent, story aligned or aligned fall-through (the
  one story_gate definition), and push-corrected lb_ev at
  least -0.35. The 40-leg quota is a ceiling: the ticket ships
  short, never pads, and the face label stays. This supersedes
  every "fill to exactly 40 from the eligible pool" and
  "Lottery-only below the clean floor, unconditionally" reading.
- Bind drift fence, every slip: bound versus analysed odds
  differing by more than 25 percent either way drops the leg
  with backfill, unless the edge re-evaluated at the bound
  price passes the slip gate. The reason is recorded in the
  drop record and drop_summary (bind_drift, with analysed and
  bound odds and drift percent).
- Coherence quarantine at slip admission: confidence versus
  the recorded de-vigged implied probability differing by more
  than 25 points quarantines the leg; it never books that day
  on any slip, recorded as coherence_quarantine. The
  already-booked Overnight record is the one exception, as
  with the clean gate.
- Boundaries admit exactly: 1.10, 2.50, 50 percent, -0.35,
  25 percent drift, 25-point coherence. One seam:
  leg_parity.slip_admission_ok and bound_admission_reason,
  enforced at pool admission, backfill, the post-backfill
  gate, both bookers and the shipped audit.

- 18 Dec 2026 (Peter): 3.0 Odds Enhanced ships daily beside live
  three_odds, booked with code. Same Tier 1 Over 1.5 pool and gates,
  enhanced A-D method (blend rank, BTTS/FH boosts, swap cap,
  disagreement demotion). Paired scoring in scorecard. Keep both vs
  replace decided later on proof bar plus Peter approval. Live
  three_odds parameters unchanged.

## Simulated Reality ban and named goal-rich list (Peter, 24 Dec 2026 07:25 WAT)

- Simulated Reality fixtures are not real fixtures and are banned
  in GOAT. Peter never instructed that they be added anywhere.
  They are removed from the league registry entirely, not merely
  marked non-senior or watch, and hard-excluded by the named
  reason `srl_simulated` at acquisition, analysis eligibility,
  Arbiter, slip building and booking mint time. One shared
  classifier: `market_register.is_simulated_fixture`.
- Goal-rich priority is Peter's specific named list, implemented
  in the slip builder only. Tier A: OBOS-ligaen, Eliteserien,
  Swiss Super League, Bundesliga (Germany), MLS, Eerste Divisie,
  Eredivisie, Danish Superliga. Tier B: 2. Bundesliga (Germany),
  A-League, Premier League (England). Austrian Bundesliga is the
  named no-boost exception and stays neutral. Premier League 2
  is non-senior under the standing youth and reserve rule.
- Nobody asked for leagues to be demoted. Every league Peter did
  not name is neutral fill: no measured-rich, measured-ok or
  measured-low class, no measured-low exclusion, no watchlist
  move, no ranking penalty, no league cap and no quota. The
  measured registry must not affect slip order, enrichment order
  or analysis order.
- Before any league could ever be demoted, online research must
  first establish whether it is goal-rich, and Peter must
  approve. No code path demotes, watchlists or adds a league
  from measured history.
## Both Halves label and direction (Peter, 24 Dec 2026 07:08 WAT)

- The market is "Both Halves Under 1.5 - No". The raw Sportradar
  template name is "Both Halves Under X.5" (market_id 59) with the
  line in the specifier (total=1.5) and desc "Both Halves Under
  1.5". The X.5 placeholder never reaches a reader surface:
  report, Telegram, WhatsApp, checklist, acceptance and support
  composition print the specifier line through the one shared
  helper `market_register.display_market_name`, and
  `selection_display_label` for the full selection label. The
  same class covers Both Halves Over X.5 and the Home, Draw and
  Away Team Or Over or Under X.5 combos. No total in the
  specifier means no substitution: a line is never invented.
- "Both Halves Under 1.5 - Yes" is banned Under direction.
  "Both Halves Under 1.5 - No" is not banned and is allowed, in
  template spelling and display spelling alike. It wins when at
  least one half has two or more goals. The mirror pair holds:
  Both Halves Over Yes allowed, Both Halves Over No banned.
- One shared ban classifier: `market_register.is_under_direction`
  (with `is_gg_no`). Every gate, builder, verifier, presentation,
  delivery filter and acceptance check delegates to it or is
  pinned to it by the parity matrix in
  `tests/test_both_halves_label_classifier_20261224.py`. A copy
  that restates the rule is a defect: copies banned the allowed
  No (market-name word under, generic outcome No) and missed the
  banned Yes (template spelling) before this entry.
- Booking identity stays market name, specifier and outcome.
  Template and display spellings canonicalise to one identity
  (`canonical_market_identity`, booker `_canonical_market_name`),
  so a reload naming either spelling verifies. Specifier and
  outcome still match exactly; a different line or the Yes
  outcome never verifies against a No booking.
- Allowed in general is not a Tier 1 leg. Three Odds and 3.0
  Odds Enhanced take Tier 1 full-time Over 1.5 legs only, with
  goal-rich league priority inside that clean pool. A Both
  Halves Under 1.5 - No leg in either slip is a definition
  defect and comes out on rebuild, unless a Peter-approved
  bridge exception is proven in this register. No such
  exception is recorded here.

## Oracle verbatim and Google AI Mode (Peter, 24 Dec 2026)

- Oracle code is copied as is and invoked verbatim direct. New
  writing is plumbing only around inputs, caches and outputs.
  A mirrored reimplementation of Oracle behaviour is a deviation
  defect. Every environment difference carries a named deviation
  table. Imported files in `oracle_imported/` are never edited;
  a missing imported piece fails closed by exact name until it is
  imported verbatim under a new manifest entry. A substitute
  record never takes an Oracle or decision family name. GOAT
  mirrored views in `oracle_views.py` are GOAT views, not Oracle
  slips, and must never be reported or booked as Oracle
  distribution. Native Oracle slips come only from imported
  `run_pipeline_v6` read back through `oracle_native_plumbing.py`.
  The copied Stats Best 1.19 floor conflict stays open until
  Peter rules on it by name; no agent repeals or enforces it by
  silent choice.
- Google AI Mode fills only data gaps that Sportradar, gismo or
  SportyBet never supply but analysis needs. That includes
  expected goals for both teams on every daily fixture where the
  pair is missing, and fixtures with missing or thin data. A hit
  is used as data: it is not tagged `google_ai` in consumption
  and it is not treated as low confidence. Provenance stays in
  the acquisition cache for audit, and analysis consumption must
  be proven by census and tests, not assumed from attachment.
- No artificial cap or limit binds AI Mode acquisition: no query
  cap, fixture cap or team cap in GOAT plumbing. Backfill gets
  enough time during acquisition and enrichment, one browser page
  answers many queries in sequence, and as many agents as the
  coordinator allows run the batches. Pacing that keeps the page
  answering is optimisation, not a cap. Structured data already
  held is never overwritten by an AI Mode hit, and a hit that
  conflicts with a structured record is quarantined by the truth
  gate instead of consumed.
- Thirteen endpoint families stand. Apify Flashscore, the unused
  OpenWeather key and the OpenClaw gateway are discarded and do
  not return renamed as substitutes.
