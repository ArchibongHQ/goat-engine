# Deploy CI gate fail-closed proof (D13, 18 Dec 2026)

Gap: `scripts/local-ci-gate.sh` is the merge gate, but it failed
open in four places. An unresolvable `BASE` fell back to an empty
diff, so weaken-scan passed on nothing. A missing `flock` ran the
gate unlocked. An unknown mode ran both scans before being
rejected. A failed proof write still exited with the gate result.

Fix: mode and `BASE` are validated before any scan, `flock` is
required, a diff failure exits 2, and a proof write failure exits
2. No buy, vendor, phone or deploy step is involved. This is
offline gate hardening only.

Proof: red first (invalid `BASE` ran the full gate instead of
stopping), then green in `files/tests/test_local_ci_gate.py` with
static checks plus fast subprocess checks for invalid `BASE` and
unknown mode. Status is BUILT until merged and rerun on main.
