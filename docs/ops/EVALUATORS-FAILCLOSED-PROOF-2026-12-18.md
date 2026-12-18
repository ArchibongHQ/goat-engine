# Beta-ops evaluators fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice touches only the
beta-ops evaluators and the DORA report script, so the files held by
the A11, A13, A18 and A19 branches stay untouched, and its tests sit
in a new file. The A20 scorecard worktree was left alone.

Mapping: ongoing 148, overall 188 (Q71 supply chain allowlist);
ongoing 152, overall 192 (Q75 recovery targets); ongoing 159,
overall 199 (Q82 alerting and canaries). The cost cap (Q83), SLO
(Q80), DORA (Q106) and rotation (Q53) evaluators sit in the same
file, so this slice is cross-cutting and no single item owns it.

## Gap found

The evaluators in `app/beta-ops/src/ops-security.mjs` read bad
inputs as good news. A NaN or negative spend passed the cost cap
with no alert and no block, because the ratio was NaN and both
comparisons came out false. An SLO with 101 on-time days out of 100
read as ok, and a webhook p95 of minus 5 seconds or the string "30"
read as measured and inside target. DORA turned NaN deploys, more
change failures than deploys, and NaN lead times into numbers a
report would print. A backup dated tomorrow read as fresh, and a
rotation dated next year read as not due. A canary reported as the
string "false" read as passing, because a non-empty string is
truthy. An allowlist entry with a garbage expiry date never
expired, because the date comparison came out false.

## Fix

In `app/beta-ops/src/ops-security.mjs`, each evaluator now takes
only real evidence:

- Cost cap: spend and cap must be finite numbers at or above zero,
  and the cap must be above zero. Anything else alerts and blocks.
- SLO: day counts must be whole numbers with on-time at or below
  total. A webhook p95 counts as measured only as a finite number
  at or above zero; anything else reads as not yet measured.
- DORA: deploys and change failures must be whole counts with
  failures at or below deploys, the window must be a real number of
  days, and each hours list must hold only finite numbers at or
  above zero. Bad or missing inputs read as null, which callers
  print as not measured. Missing deploys no longer default to a
  measured zero.
- Backup freshness and rotation: a future date, an unreadable date
  or an unreadable age bar alerts and reads as due.
- Canary: only a true boolean is evidence.
- Allowlist: the pin must be a 64 character hex hash, the owner
  must be named, and the expiry and the check date must both parse.
  A garbage expiry invalidates the exemption.
- A null or non-object input reads as no evidence in each
  evaluator, never as a crash. The DORA report script does the
  same for a null or list shaped inputs file.

No gate was weakened. Honest inputs keep their old answers, which
the new tests pin beside the bad ones.

## Proof

Five tests were written first in
`app/beta-ops/test/evaluators-failclosed.test.mjs` and seen red on
the old code, 0 of 5 passing. They cover the cost cap, the SLO,
DORA, freshness and rotation, and the canary and allowlist. After
the fix they pass 5 of 5. The beta-ops suites pass 77 of 77 with
`node --test --test-concurrency=2`. The backup drill still passes
with a fresh backup quiet and a 26 hour old backup alerting. The
DORA report prints not measured on every line for a garbage inputs
file and for a null inputs file.

The security scan exits 1 on this branch and on main with the same
four findings in files this slice does not touch. That is a
pre-existing baseline, named here so nobody reads it as new, and
fixing those fixtures is separate work.

## Still gated

Real caps, real SLO measurement, the first real restore, vendor
billing alerts and live canaries stay deploy and owner steps. This
slice only stops the local evaluators from calling bad evidence
good. It claims no live proof.
