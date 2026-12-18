# Decision gates fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written.

Mapping: Q18 basketball trigger and the xG decision in
`app/beta-ops/src/decisions.mjs`. This slice stays in that one file
with a new test file. The A25 checklist branch and the CP41 to CP48
partial work stay untouched.

## Gap found

`basketballTrigger` turned its input into a number before checking
it. Text reading 30, a fraction over 30, and Infinity all counted as
30 scored days, so weak evidence could open a second sport. A null
input crashed instead of reading as no evidence.

`xgLabel` printed whatever it was handed. Coverage of 50 of 40, a
negative count, a fraction, or text all printed as if measured. That
breaks the rule that absent data reads Not publicly available and is
never dressed up as a real count.

## Fix

In `app/beta-ops/src/decisions.mjs`:

- Scored days must be a whole number of at least 30. The other three
  checks already needed a real true and still do.
- A null, list or text input reads as no evidence, not a crash.
- xG coverage must be whole counts with covered between zero and
  total, and total above zero. Anything else reads not measured and
  Not publicly available, with the shadow warning kept.
- Honest inputs keep their old answers and wording.

No gate was weakened. Delivery order checks were pinned by test and
needed no change.

## Proof

Five tests were written first in
`app/beta-ops/test/decisions-failclosed.test.mjs` and seen red on
the old code, 3 of 5 passing. After the fix the new tests pass 5 of
5 and the beta-ops suites pass with
`node --test --test-concurrency=2`.

The security scan still exits 1 with the same findings in files
this slice does not touch, and none in the decision gates. That red
is a pre-existing baseline, named here so nobody reads it as new.

## Still gated

This is a local gate only. It does not prove 30 scored days exist,
that closing-line value is positive, or that a licensed basketball
source is in hand. Those stay live evidence steps. This slice only
stops bad inputs from reading as good evidence.
