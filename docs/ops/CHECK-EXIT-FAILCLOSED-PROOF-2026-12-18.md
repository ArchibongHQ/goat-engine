# Check script exit fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice touches only the
infra-obs check script, so the files held by the A11, A13 and A18
branches stay untouched, and its tests sit in a new file.

Mapping: ongoing 152, overall 192 (Q75 recovery targets); ongoing
154, overall 194 (Q77 vendor exit); ongoing 159, overall 199 (Q82
alerting and game days). The check script is the cross-cutting reader
for those items, so no single item owns this slice.

## Gap found

The beta-readiness check printed failures it did not act on. On the
base head it printed "Q75 recovery: no restore drill recorded", five
untested vendor exports and four game days due, then exited 0. Only
the host, image, tunnel and alert checks gated the exit code. The
recovery and vendor results were printed and ignored, so any gate
wired to this script read green over a known gap. The blocker list
had the same hole. It named the Q64 to Q72 placeholders and stopped,
so the drill, the untested exports and the game days never reached
the list a reader acts on. The vendor line also hid the incomplete
names behind the untested list.

## Fix

In `app/qqueue/infra-obs/scripts/check.mjs`:

- The exit code is 0 only when every printed check is ok and no
  blocker remains. A missing or malformed check result exits 1. It
  never crashes and never passes by default.
- The blocker list now adds the Q75 recovery problems, the Q77
  incomplete and untested vendor exports, and the Q82 game days due,
  beside the Q64 to Q72 placeholders it already named. Missing or
  malformed inputs read as blockers, not as clear.
- The vendor line names incomplete vendors as well as untested ones.
- The verdict and blocker collection are exported pure functions, so
  tests judge them directly. The script body runs only when the file
  is the entry point, and a relative entry path still runs it.

No check was weakened. The script is stricter than before, and it now
exits 1 on the current tree because owner blockers remain. That is the
honest reading. Green now means beta-ready, not merely coherent.

## Proof

Four tests were written first in
`app/qqueue/infra-obs/test/check-exit-failclosed.test.mjs` and seen
red on the old script, 0 of 4 passing. They cover the exit verdict
for each check, malformed inputs, the full blocker list, and the
script itself exiting 1 with the Q75, Q77 and Q82 blockers listed.
The infra-obs suites pass with `node --test --test-concurrency=2`.
The check script prints the full blocker list and exits 1.

## Still gated

The blockers themselves stay owner steps: host, digests, tunnel
approval and token, edge checklist, first restore drill, vendor
export tests and game days. This slice only stops the check from
calling that state green. It claims no live proof.
