# Checklist doctrine — HARD and SOFT (H2, 14 Dec 2026)

The daily checklist has exactly two classes. The class of every item is
recorded in `files/checklist_classification.json` and mirrors the
`blocking` flag in `files/run_checklist.json`: **HARD = blocking (21 items),
SOFT = non-blocking (11 items)**, every item with an owner and a date
(SOFT items also carry a review-by date).
`files/checklist_classification.py` fails its test if the two files drift
apart, so no gate can be silently weakened or strengthened by editing one
file. Reclassifying an item is a doctrine change: it needs explicit owner
approval and the validator change in the same pull request.

## Live doctrine — global argmax + Under allowed (Peter override, 14 Dec 2026)

Peter's override: the rival doctrines go **live on today's board, not
shadow**. Story assignment no longer gates the pick (global argmax over
every candidate), and Under-direction selections are allowed. Owner:
Peter Archibong (decision), analysis owner (validator/checklist
implementation). Dated 2026-12-14, review by 2026-12-21.

What changed, and only this:

- **R17 / `an-no-under` (stays HARD/blocking):** Under is no longer
  banned. Every Under-direction selection is recorded as a labelled
  WARN (`doctrine:under_allowed`) and counted on the checklist item;
  zero Unders and labelled Unders both PASS, an R17 FAIL (a silent or
  unlabelled Under path) still FAILs the HARD item.
- **R29 story gate:** a story deviation (`story_unaligned`,
  `no_story_pick`, `odds_implied_only`) is a labelled record under
  global argmax — WARN when the violation itself is in `gate_labels`
  or a doctrine marker is stamped, **FAIL when unlabelled** (mirroring
  R27). `story_disagrees_untruthful` is dishonesty and always FAILs.
- **V-S1/V-S2/V-F1 (story validator):** no-story / global-argmax picks
  and Under selections are labelled WARNs, not FAILs. A retired or
  unknown story name still FAILs V-S1.
- **Contract for the selector/pipeline wiring:** stamp ONE of
  `gate_labels` containing `global_argmax` / `under_allowed` (or the
  `doctrine:`-prefixed forms), `doctrine` / `selection_doctrine` /
  `doctrine_mode` / `selection_mode` naming global-argmax/under-allowed,
  `global_argmax=true`, `argmax_rank`, or the integration
  wiring's `p0_live.selector = "global_argmax"` (PR #260) on doctrine picks. The
  validator accepts every spelling, so a wiring spelling choice can
  never withhold a live board; stamping nothing on a story-deviating
  pick is the unlabelled-violation FAIL.
- **Nothing else moved.** No item was reclassified
  (`hard_items_reclassified: []`, enforced by
  `checklist_classification.check_sync`), and every other HARD check —
  identity, SRL, no-bet reasons, score recompute, DNB/DC arithmetic,
  bookAs triples, raw_prob integrity, unverified odds, corners
  line-exact, eligibility coherence, slip caps, booking verification,
  delivery — is byte-for-byte the same severity as before.

### Root causes fixed with the doctrine change

- **12 unlabelled violations (14 Dec, 6 early fixtures).** The
  early-exempt path recorded violations without stamping `gate_labels`,
  and validator severity routing (R29) WARNed unconditionally while
  printing a "[labelled …]" note even with empty labels — unlabelled
  deviations shipped silently. R29 now routes exactly like R27:
  labelled WARN, unlabelled FAIL. A labelled degradation is honest; a
  silent one is a defect, whatever the doctrine.
- **R19 pivoted-leg defects.** (1) Producers annotate the original as
  `Home To Win Either Half No (Under-direction)`; the trailing
  parenthetical broke `is_under_text`'s endswith checks and FAILed a
  truthful pivot record in every slip carrying the leg. The annotation
  is stripped before classifying, and the annotation alone never makes
  a market Under-direction. (2) The original is also recorded inside
  `pivot_record` (`original_under_market` / `original_market`) and as
  `pivot_original_market`; R19/V-P1 read only the top-level field and
  FAILed truthful records as "records no original". Every recorded
  spelling is accepted; a pivoted leg with no original anywhere still
  FAILs — pivot auditability is HARD and was not weakened.
- **Dead dishonesty check:** `board_gate.selection_violations` stamps
  `story_disagrees` truthfully onto the verdict as a side effect, and
  R27 ran before R29 — so `story_disagrees_untruthful` could never
  fire. The validator now snapshots story violations before R27 and
  judges the snapshot. R27 also routes story deviations on
  doctrine-marked picks to labelled WARN (board_gate only knows
  `gate_labels`); every non-story R27 FAIL is untouched.
- **Story-validator crash:** a non-object story verdict hit `_gate`
  before it was bound (NameError) instead of failing closed.
- **Doc/code drift:** `is_labelled_board_only` claimed
  `slip_eligible=False` was required while R30 FAILs that as
  incoherent (C-plus labels are penalty-only); the template's
  `an-rule21` title said the same. Both now state C-plus as enforced.

## Ship rules

- **HARD FAIL** — the board does not ship. **HARD PENDING** on a `--final`
  run — the board does not ship; an unchecked blocking item is not a pass.
- **SOFT FAIL/WARN, and WARN on a HARD item** — may ship only labelled on
  the board/checklist, with a dated owner and a fix date recorded in
  `checklist_classification.json` (current fails) or the run log. A labelled
  degradation is honest; a silent one is a defect.
- There is no third state. "Shipped with FAILs" must always be readable as
  "shipped with SOFT FAILs, each owned and dated" — if a HARD item failed,
  the correct output is a withheld board, not a shipped one.

## Current FAILs — 14 Dec 2026 (all SOFT)

| Item | Class | Evidence | Owner | Fix by |
|---|---|---|---|---|
| acq-xg-fresh | SOFT | xg_join_2026-12-14.json missing — the xG join never ran; board shipped goals-only | data-acquisition owner | 2026-12-21 |
| an-scored-share | SOFT | scored_share.json missing/corrupt — board header carries no scored-share figure | analysis owner | 2026-12-21 |
| rep-fixtures | SOFT | all_fixtures_2026-12-14.html missing — fixtures file withheld, board unaffected | delivery owner | 2026-12-21 |

Fixes are spelled out per item in `checklist_classification.json`.

## Anomalies

- `st-story-rules` SOFT with a no-Under title: **resolved 14 Dec 2026**
  by the live doctrine — the title no longer claims no-Under, and the
  HARD Under check is `an-no-under` (labelled-and-counted). The item
  stays SOFT; nothing was reclassified.
- `slip-validate` is HARD but recorded a WARN on 14 Dec with validator
  exit 0; WARN on HARD ships labelled with owner + fix date, per above.
  Owner: booking owner. Review by 2026-12-21.
