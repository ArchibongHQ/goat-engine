# Verifier label stamping fix, 24 December 2026

Worktree: `~/workspace/scratch/verifier-label-stamp-20261224`.
Branch: `fix/verifier-label-stamp-20261224`, cut from main `4bcec964`.
Built only. Nothing in this lane was merged, synced live, booked or
delivered, so the 01:00 WAT main pipeline on 24 December 2026 runs
exactly as it would have without this work.

## What happened tonight

The Goal Verifier returned PASS_LABELLED and promoted the early board
with two labelled legs. The supported-only rebuild then found zero
eligible legs, which was the honest outcome, and no code was minted.
The final validator still exited 1 with three R27 failures, because
the shipped selections carried their pre-verifier gate labels. The
missing labels were `verifier_labelled` on Waterhouse FC v Humble
Lions FC, and `m1_hard_trigger` plus `audit_weakly_supported` on Liga
Deportiva Alajuelense v CS Cartagines.

Two boundaries each assumed the other had stamped the labels. The
verifier wrote its goal_verifier blocks after the merge-time gate had
labelled the board, and promotion copied the swapped board without
restamping. The early rebuild did re-gate the promoted verdicts, but
it gated in memory and wrote only the slips, so the gated verdicts
were discarded and the canonical early_verdicts.json never changed.

## The fix

Promotion now stamps every current selection violation into
gate_labels before anything is staged or copied, through the new
`board_gate.stamp_missing_gate_labels`. The stamp only adds missing
labels, collapses duplicates, and refreshes the ranking penalty from
the final label count. It never changes a pick, a claim field, the
rationale, or supported-only eligibility, and a clean selection is
left unchanged. A second run adds nothing. If the board gate cannot
load, promotion refuses and copies nothing, rather than shipping
unlabelled verifier violations.

The early rebuild now also writes its gated verdicts back to
early_verdicts.json, preserving the envelope exactly, before it
builds slips. The gate result can no longer be computed and thrown
away.

Labelled legs stay ineligible for supported slips exactly as before.
Eligibility still reads the verifier action and the bound audit, so
both of tonight's legs remain keep_labelled and the eligible count
stays zero. No selection rule, slip rule, Arbiter rule or Oracle
rule changed, and the bookers, slip builder and Arbiter producer
were not touched.

## Pipeline health early stage

The early cron has recorded `--stage early` since 11 December 2026,
but pipeline_health.py accepted only the five main stages, so the
recording silently did nothing. The code now accepts early as a
recordable stage and reports it on its own as `early_stage`. The
main stage list is unchanged, the stopped_at marker still reads main
stages only, and early recording never touches the main outcome or
consecutive-failure count, which the 01:00 pipeline owns. The cron
prose needed no change, because it already named the right stage.

## Proof

The new regression file is
`files/tests/test_verifier_label_stamp_20261224.py`. Before the fix
it failed with four failures and one error, matching tonight. After
the fix all seven tests pass. The tests cover tonight's two-leg
shape with zero eligible legs, a clean supported leg left unchanged,
an idempotent rerun, a swapped leg whose target audit is weakly
supported, a missing verifier record that stamps no verifier label,
duplicate labels collapsing, and early stage recording isolated from
main counting through both the function and the command line.

Copies of tonight's artefacts were promoted in a scratch folder, and
the run folder itself was only read. Before promotion the copies
reproduced the exact three R27 failures from the final validator
log. After promotion the three missing labels were present, the R27
failure list was empty, eligibility stayed at zero with the same two
keep_labelled reasons, and a second promotion produced identical
verdicts.

Adjacent targeted tests also pass: goal verifier promotion, pipeline
health, the bound audit gate, stage delivery bookkeeping, the board
gate batch and early gating. No full suite ran in this lane, by
design, to protect the 01:00 WAT pipeline. The coordinator gates
after the main pipeline completes its booking stage.
