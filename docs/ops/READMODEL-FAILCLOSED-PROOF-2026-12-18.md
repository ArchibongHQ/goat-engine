# Read model fence fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice avoids the
observability file held by the A11 branch.

Mapping: ongoing 146, overall 186 (Q69 per-tier read models).

## Gap found

The tier delay table in `app/qqueue/infra-obs/src/read-models.mjs`
was a plain exported object. Any caller could set the JJC delay to
0 at runtime, and the fence then released the board to that tier a
minute early. The check was run by hand before the fix and the
early view came back visible with its picks.

Smaller holes sat beside it. Inherited names such as `__proto__`
and `constructor` were read as tiers and crashed on an invalid
time. A garbage publish time crashed the same way instead of
naming the bad field. A garbage clock read as "delay not elapsed",
which hides a broken caller behind a normal-looking answer. A
board with no picks list released a view with no picks field, and
the row builder crashed on the same board. Rows could also be
built with no board id, so the audit table could hold rows tied to
nothing. A released view handed back the board's own picks list,
so editing the view edited the board.

## Fix

In `app/qqueue/infra-obs/src/read-models.mjs`:

- The tier table and each tier entry are frozen. Editing a delay
  at runtime throws.
- A tier name must be one of the four own keys. Inherited names
  are unknown tiers.
- Publish time, clock and picks list are checked before any view
  is built. Bad values throw an error naming the field.
- A released view carries a copy of the picks list.
- Row building requires a board id, a valid publish time and a
  picks list.

## Proof

One test was written first and seen red on the old code: the
delay table was not frozen. The infra-obs suites pass with
`node --test --test-concurrency=2`. The local check script still
reports the honest blockers: host not provisioned, CI digests not
pinned, tunnel not approved, edge checklist open.

## Still gated

This is a local evaluator contract. Trial scope still waits on
the product slice, as the Q69 decision record names, and no live
board reads through this layer yet.
