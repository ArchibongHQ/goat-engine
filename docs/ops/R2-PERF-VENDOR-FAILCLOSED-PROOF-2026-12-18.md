# R2, perf and vendor exit fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice avoids the files held
by the A11 and A13 branches.

Mapping: ongoing 150, overall 190 (Q73 R2 hygiene); ongoing 153,
overall 193 (Q76 performance budget); ongoing 154, overall 194
(Q77 vendor exit).

## Gap found

Three evaluators in `app/qqueue/infra-obs/src/ops.mjs` still read bad
input as healthy. In `auditR2`, an unreadable clock made every age
NaN, so nothing expired. An orphan or an expired screenshot on its
own still returned ok, because only a bad prefix counted against it.
A NaN or negative size, an unreadable or future modified date, and a
duplicate key all passed without a mark. In `checkPerfBudget`, a NaN
measurement compares false against every budget, so a broken measure
read as inside budget. Measuring nothing at all, or typing the metric
name wrong, also read ok. In `checkVendorExit`, an empty vendor list
read as a complete exit plan, an object counted as an export format,
and the string "false" counted as a tested export.

## Fix

In `app/qqueue/infra-obs/src/ops.mjs`:

- `auditR2` refuses a non-array object list, a referenced value that
  is not a Set, an unreadable clock, and a policy with bad prefixes
  or missing retention. A row with a bad key, a duplicate key, a bad
  size, or an unreadable or future date lands in a new `invalid`
  list. Orphans, expired rows, bad prefixes and invalid rows each
  make `ok` false.
- `checkPerfBudget` refuses a measurement that is not a finite
  number at 0 or more, a load error rate outside 0 to 1, a bad
  budget value, and a measured object holding no known metric.
- `checkVendorExit` refuses an empty or non-array vendor list. A
  vendor with a blank or duplicate name, a non-string export format,
  blank or non-string exit steps, or a non-boolean `exportTested`
  lands in `incomplete`.

## Proof

Three tests were written first and seen red on the old code. The infra-obs
suites then pass 43 of 43 with `node --test --test-concurrency=2`,
and the ops partials proof suite passes 5 of 5. The check script still reports
the honest blockers: host not provisioned, CI digests not pinned,
tunnel not approved, edge checklist open.

## Still gated

Real buckets and scoped tokens, a load test on a real build, and a
read-back vendor export stay deploy steps. Until then these
evaluators judge plain data only and claim no live proof.
