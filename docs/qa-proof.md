# QA proof checks (QA-010 to QA-020)

One page for the checks in `.qa/qa_proof.py`. Each check answers one
audit finding with a measured or inspected result. Each entry says
what the check proves and what it does not prove, in plain words.
Recorded, built, merged, live, delivered, and proven are different
stages; nothing on this page claims a later stage than its evidence.

All commands run from the repository root with the standard library
only. Times are Nigerian time.

## QA-014 flag modes

Command: `python3 .qa/qa_proof.py flag-audit --root .`

Proves: both flag modes run the same canonical suite because the
runner strips rollout flags before discovery, and which flags have
internally pinned flag on tests found by line scan. Plain words:
`docs/qa-flag-modes.md`. Does not prove: distinct flag on behaviour
suite wide. That larger harness needs a named owner decision.

## QA-016 coverage

Command: see `docs/qa-coverage.md`.

Proves: measured line coverage for a named scope, head, and test
set. The first measured figure is 26.12 percent for the QA proof
tool scope named in that document. Does not prove: whole repository
coverage, branch coverage, or any floor. The floor is an owner
decision after measured figures for named critical paths exist.

## QA-010 silent data gaps

Command: `python3 .qa/qa_proof.py silent-gaps --input <board.json>`

Proves: a record or board whose expected goals, weather, market
manifest, or rationale is missing or zero with no provenance or gap
reason named fails, fixture by fixture. A named gap is reported as
named and does not fail this detector. Does not prove: that the
live pipeline writes provenance on every real board. That proof is
a fresh automatic board run through this detector, which is board
lane work and must not compete with board windows.

## QA-011 delivery ledger duplicates

Command: `python3 .qa/qa_proof.py delivery-ledger --input <ledger.json>`

Proves: a ledger export with a duplicate delivery for one date,
channel, and idempotency key fails, and a delivered entry with no
receipt fails. Does not prove: a real restart during delivery
suppresses the resend. That proof is a restart test in staging
shape against the real ledger, still owed.

## QA-012 proof environment

Command: `python3 .qa/qa_proof.py proof-env --root . --expected-head <head>`

Proves: before a proof run, the head is the named settled head, the
tree is clean, load is under the cap, workers are at most two, and
python3 is on the shell path. Does not prove: the suite itself
passes, or that heavy runs were kept out of board windows. The
person scheduling the run still owns the window rule.

## QA-013 repo and live drift

Command: `python3 .qa/qa_proof.py drift --repo <repo tree> --live <live tree>`

Proves: files that exist on one side only, or differ by content
hash, are named path by path. Calibration and shadow files cannot
hide as assumed identical. Does not prove: which side is correct.
That is a provenance decision for the owner, recorded per drifted
path before either side is overwritten.

## QA-015 skipped tests

Command: `python3 .qa/qa_proof.py skip-audit --root .` and the same
command with `--strict`.

Proves: every static skip site found by scan has a row in
`docs/qa-skip-register.md` (67 sites at the 23 December 2026 scan).
The strict form also fails while owner or expiry is UNKNOWN, which
is the current honest state: all 67 rows need a named owner, expiry,
and unskip condition from the test owners. Does not prove: the
runtime skipped count of any suite run. Static sites and runtime
skips are different numbers and are quoted separately.

## QA-017 flaky tests

Command: `python3 .qa/qa_proof.py flake-analyse --input <outcomes.jsonl>`

Proves: the flaky rate measured from recorded per test outcomes,
where flaky means pass and fail on the same head. With no recorded
outcomes the rate is reported as unknown, never as zero. Register
and rules: `docs/qa-flake-register.md`. Does not prove: any current
rate. Recording outcomes on every quoted suite run is the open
habit change that makes a future rate real.

## QA-019 input limits

Document: `docs/qa-input-matrix.md`, checked by the matrix check
command inside it.

Proves: the matrix covers the required fields and case classes, and
no row claims Proven without an existing evidence path. Does not
prove: any input limit behaviour. Every row is Not proven until its
named test exists and runs.

## QA-020 browser, device and keyboard

Document: `docs/qa-browser-matrix.md`, checked by the matrix check
command inside it.

Proves: the matrix covers the canonical surfaces, browsers, small
phone viewport, keyboard, and screen reader dimensions, with the
same no evidence, no Proven rule. Does not prove: any surface works
in any browser. Execution waits on the browser tool decision and
the owner phone eye check named in the matrix.

## Open owner decisions, named in one place

1. Coverage floor number, after measured critical path figures.
2. Skip register owners, expiry dates, and unskip conditions.
3. Whether a true flag on harness run is approved (QA-014).
4. Browser automation tool approval, or manual matrix proof.
5. Input limit values where product code does not state them.
6. Calibration provenance for any drifted path the drift check names.

None of these is decided by this page, by the checks, or by the
agent that built them.
