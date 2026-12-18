# Checklist reconcile fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written.

Mapping: the checklist reconcile tool in
`app/beta-ops/src/checklist-reconcile.mjs`, the counter that guards
the DONE, BUILT and BLOCKED numbers above. The labelled checklist
is not in this repo, so no item number was rechecked against it
here and the mapping rests on the prior record. Blocked and
in-flight branches from earlier slices stay untouched.

## Gap found

The reconcile check passed when it should have refused. An empty
expected object passed an empty checklist. A partial expectation
passed a checklist with extra BUILT items hiding behind it, because
a label the caller left out was never checked. An unknown expected
label with an undefined value passed. A DONE line with no title
counted as done work. The same title listed twice counted twice.
A lower case label line, an indented label line and a label line
with a space before the colon were dropped in silence, so the
counts quietly shrank. A null checklist text read as an empty list
and passed against zero counts. Two items carrying the same BUILT
number mapped to the second one without a word, so a blocker
report number could land on the wrong item.

## Fix

In `app/beta-ops/src/checklist-reconcile.mjs`:

- Expected counts must be a non-empty object. Unknown labels,
  non-integer counts, negative counts and conflicting alias counts
  are named problems. A label the caller omits is expected to be
  zero, so extra items cannot hide.
- Checklist text must be a string.
- A line that looks like a checklist item but breaks the exact
  label form is a named malformed line problem, with its line
  number. It is never dropped in silence.
- An empty title and a duplicate title, compared without case or
  extra spaces, are named problems.
- Parsed items are frozen, so a caller cannot restamp a label or a
  number in place after parsing.
- Mapping BUILT numbers refuses a non-list input, a malformed item
  and a duplicate BUILT number instead of picking the last one.

No gate was weakened. The old ONGOING and PENDING labels still
parse, and an honest fixture with omitted zero labels still passes.

## Proof

Five tests were written first in
`app/beta-ops/test/checklist-failclosed.test.mjs` and seen red on
the old code, 1 of 5 passing. After the fix the new tests pass
5 of 5, the existing reconcile tests still pass, and the beta-ops
suites pass 88 of 88 with `node --test --test-concurrency=2`.

The beta-ops security scan still exits 1 with four findings in
files this slice does not touch, and none in the checklist tool.
That red is a pre-existing baseline, named here so nobody reads
it as new.

## Still gated

This is a local counter. It does not prove any checklist item is
live, shipped or seen by a subscriber, and it moves no count. It
only stops the counter from calling drifted numbers good.
