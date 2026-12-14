# Doctrine replay — 14 Dec 2026 board (audit slice 5/7)

Rules implemented in `files/doctrine.py`, wired into `p0_live.py`
(selection) and `slip_builder.py` (slip ranking + cap). Kill switches:
`GOAT_AUDIT_DOCTRINE=0` (all), `GOAT_DOCTRINE_STORY_FIRST=0`,
`GOAT_DOCTRINE_EV_RANK=0`, `GOAT_DOCTRINE_AH_CAP=0`,
`GOAT_DOCTRINE_AH_CAP_PCT` (default 35).

**No edge is claimed. ŵ = 0.000** (872 picks / 9 days, market beats
engine). Every number below is on the engine's own claimed chances;
a less-negative mean EV is arithmetic hygiene, not proof of edge.

## Method

Selections: shipped `verdicts.json` (68 SELECTION of 107) + batch
candidate pools + `events.json` from `daily-runs/2026-12-14/`, run
through `p0_live.apply_global_argmax` with doctrine on. EV recomputed
uniformly both sides with `coherence_gate.candidate_ev` (stamped
`ev_value` basis in the audit gave 54/68 negative, mean −4.25 pts;
recomputed basis gives 56/68, mean −4.55 pts — basis difference only).
Slips: `slip_builder.build_slips` rebuilt both sides in the same
environment (doctrine off + shipped selections vs doctrine on +
doctrine selections), so the delta is like-for-like; absolute leg
counts differ from the shipped/booked slips (111 rebuilt vs 98 booked
instances in the audit — corners flag, booking drops/backfills and
kickoff timing are not replayed).

## Selections before → after

| Metric | Before | After |
|---|---|---|
| Selections (board complete) | 68 | 68 |
| Asian Handicap | 24 (35.3%) | 12 (17.6%) |
| Handicap total (AH + 3-way) | 30 (44.1%) | 20 (29.4%) |
| Negative-EV (recomputed) | 56/68 (82%) | 55/68 (81%) |
| Mean EV (pts/unit) | −4.55 | −3.40 |
| Median EV (pts/unit) | −5.35 | −5.20 |
| Under shipped | 0 | 0 |
| Story-aligned argmax / fall-through | — | 68 / 0 |
| Under-argmax pivots → non-handicap / handicap | — | 20 / 6 |
| Picks changed vs shipped | — | 45/68 |

The story itself is handicap-heavy (RESULT_HANDICAP 35/68 story
picks), so story-first alone does not cut handicap share; the cut
comes from the never-Under pivot preferring a supported same-side
non-handicap landing (DNB/DC/1X2) over AH cover. Majority of picks
remain negative-EV on own numbers — printed, not hidden; every
fixture still analysed, nothing blocked.

## Slips before → after (rebuilt, like-for-like)

| Slip | Legs | Handicap before → after | Neg-EV legs before → after |
|---|---|---|---|
| hundred_odds | 14 → 12 | 8 (57%) → 4 (33%) | 6 → 3 |
| thousand_odds | 21 → 18 | 8 (38%) → 5 (28%) | 10 → 7 |
| lottery_ticket | 31 → 33 | 15 (48%) → 11 (33%) | 20 → 20 (EV-exempt, labelled) |
| defensible_10 | 10 → 10 | 7 (70%) → 3 (30%) | 4 → 3 |
| match_result_10 | 9 → 8 | 0 → 0 | 1 → 0 |
| halves_10 | 10 → 10 | 0 → 0 | 4 → 3 |
| corners_10 | 9 → 10 | 0 → 0 | 2 → 0 |
| three_odds | 4 → 4 | 0 → 0 | 4 → 4 |
| nonsenior | 3 → 5 | 1 (33%) → 1 (20%) | 2 → 5 |
| **Total** | **111 → 110** | **39 (35.1%) → 24 (21.8%)** | **53 → 45** |

Every slip is at or under the 35% handicap cap after; no cap-unmet
labels were needed on this board. Each slip carries a doctrine note
(cap outcome + negative-EV leg count, ŵ=0); the Lottery ticket
carries its EV-exemption label. Band slips that lost legs to the cap
(hundred/thousand) book shorter — the cap replaces first and only
drops when no story-aligned alternative exists.

## Honest limits

- Replay starts from shipped verdicts, not a full re-analysis; story
  picks, candidate pools and odds are the shipped ones.
- EV ranking uses shrunk lower-bound EV (claim shrunk 0.7 toward the
  fair price, minus 1 sd). With ŵ=0 this is a ranking hygiene rule,
  not an edge model.
- Negative-EV legs still fill slips when nothing better exists
  (ranking only, per doctrine); they are counted on the slip note.
