# Karpathy Loop disposition — 13 Dec 2026 (Slice 6)

## Re-pin (12 Dec in, 13 Dec held out)
Re-pinned 13 Dec 2026 22:16 WAT: n_picks 2407 -> 2425, heldout_date
2026-12-11 -> 2026-12-12, held-out decisive 2177 -> 2193 (1598 W / 595 L).
Baseline log-loss model 0.539674 vs market 0.527560; Brier 0.180964 vs
0.175051; hit rate 72.9%. Backups written beside pin/baseline.
The 13 Dec board is NOT in the held-out: canonical scoring has not landed
in the DB (pick_grades ends 12 Dec). The 13 Dec partial-cutoff audit
(576 decisive) is evidence for the regime queue entry only; partial audits
never enter the evaluator. Next re-pin after canonical 13 Dec scoring.
Fix landed with this re-pin: baseline per_day now recomputes every
held-out day (it summed to 1,827 against a 2,177 total before).

## P2-201 / P2-202 / P2-203
P2-201-R2193 KEEP: delta -0.013488, CI [-0.019230, -0.007857], checker
CONFIRM, digest match. Approved under standing delegation, landing HELD
for the landing-surface test + full suite/golden evidence. P2-203 is its
component (delta -0.010848 alone), never double-land. P2-202 global
temperature-only delta +0.003366 at n=2193: DISCARD stands.

## H7
H7-RT01 conditional_temperature implemented (allow-listed, prior-day-only
map, leakage unit-tested) and graded: H7-RT01-R2193 DISCARD-noise, delta
-0.001669, CI [-0.004329, +0.000813], checker CONFIRM. It beat global
T=1.5 (+0.003366) and raw on point estimate, so its falsifier does not
retire it yet; one re-test after the 13 Dec canonical re-pin, then retire
if the CI still includes zero. H7-RT02 drop of band_temperature accepted.

## Evaluator v1.1 (reporting layer, frozen arithmetic unchanged)
evaluator_v11.py + evaluator_v11_report.json. Regime: legacy (n=1050)
0.465826 vs market 0.465577; story_first (n=1129) 0.608187 vs 0.584862;
cplus (n=14) 0.553143 vs 0.555312. Worst families: corners (n=65)
0.950685 vs 0.700978, unknown (n=24) 0.702019 vs 0.551496, both_halves
0.691340 vs 0.660880. Shadow: thin_data 934 of 2193 decisive. CLV
coverage 0.0 (not joined per pick; mean None, never imputed). RPS binary
= Brier 0.180964 vs 0.175051, labelled as such.

## MSport path fix + early prep rerun
msport.py/early_msport.py hardcoded WORK to the 2026-12-06 run folder and
executed on import. Fixed: GOAT_RUN_DIR env wins, else script folder;
main() guarded. Fixed copies synced to daily-runs/2026-12-14 and early
prep rerun verified 13 Dec 21:19 UTC: 5/6 priced, comparison rewritten
in the 2026-12-14 folder.
