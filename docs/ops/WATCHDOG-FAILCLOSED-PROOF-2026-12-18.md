# Watchdog fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. Claimed after PR #619, outside
the running board enrichment and deploy resource bounds slices.

Mapping: ongoing 151 and 152, overall 191 and 192 (Q74 board
watchdog, Q75 recovery targets).

## Gap found

The Q74 watchdog read an unreadable clock as a healthy board. A
nowWat of "garbage" gave waitedMinutes NaN, state pending and
escalate false, so a missing board would page nobody. A slot of
"25:99" read as pending too. The semantic check had the same hole:
a bad clock skipped the unpublished bundle problem, and half a
fixture plus NaN selections read as ok. Q75 recovery was no better.
An unreadable or future restore drill date read as healthy, and a
NaN backup cadence compared false against every limit.

## Fix

In `app/qqueue/infra-obs/src/ops.mjs`:

- Slot, now and delivered times must match HH:MM in range, checked
  before any state is returned, withheld included. A bad time
  throws and names the field.
- The semantic check refuses a bad clock the same way. Fixture and
  selection counts must be positive integers, and bundlePublished
  must be a true boolean, or the check escalates with the problem
  named.
- Recovery targets must be positive numbers. An unreadable now
  time, an unreadable drill date and a drill date in the future
  each land in the problems list instead of reading as healthy.

## Proof

Three tests were written first and seen red on the old code. The
infra-obs suites pass 38 of 38 and the Q infra plus ops partials
proof suites pass 14 of 14, both with
`node --test --test-concurrency=2`. The local check script still
reports the honest blocker, no restore drill recorded.

## Still gated

This is the local evaluator contract. No live watchdog runs it yet,
no alert channel is wired, and no restore drill has happened. The
first live page and the first real drill stay deploy steps, as
named in the Q74 and Q75 decision records.
