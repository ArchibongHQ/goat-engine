# Checklist doctrine — HARD and SOFT (H2, 14 Dec 2026)

The daily checklist has exactly two classes. The class of every item is
recorded in `files/checklist_classification.json` and mirrors the existing
`blocking` flag in `files/run_checklist.json`: **HARD = blocking (21 items),
SOFT = non-blocking (11 items)**. This classification is metadata: it names
the behaviour the validator already has and changes nothing about it.
`files/checklist_classification.py` fails its test if the two files drift
apart, so no gate can be silently weakened or strengthened by editing one
file. Reclassifying an item is a doctrine change: it needs explicit owner
approval and the validator change in the same pull request.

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

## Anomalies flagged, not changed

- `st-story-rules` is SOFT although its title includes no-Under; the HARD
  no-Under gate is `an-no-under`. Flagged for owner review.
- `slip-validate` is HARD but recorded a WARN on 14 Dec with validator
  exit 0; WARN on HARD ships labelled with owner + fix date, per above.
