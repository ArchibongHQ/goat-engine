# Security Enforcement scanner

Run the scan on the exact head before merge and release, tracked
files only, so ignored test residue and untracked folders in a
working tree cannot fail an otherwise clean head:

    python3 .security/security_enforcement.py scan . --tracked-only --baseline .security/baseline.json --expect-head "$(git rev-parse HEAD)"

Tracked-only scope is exactly the files git tracks in the index. A
secret in a tracked file still fails. A secret sitting only in an
untracked or ignored file is outside this scope and cannot ship in
a commit until it is added, at which point it is tracked and the
scan sees it. Dropping --tracked-only scans the whole tree under
the path, which suits an ad hoc check of an export folder. A
tracked-only scan outside a git checkout fails closed with exit 3
instead of reporting a clean head it never read.

Exit codes: 0 means ship, 1 means ship with named warnings, 2 means do
not ship, and 3 means a usage error or an exact-head mismatch.

A false positive gets a baseline entry in baseline.json with the rule,
path and fingerprint from the scan finding, a written reason, an expiry
date, and a reviewer who did not write the change. Expired or
incomplete entries are not applied and fail as high findings. An
inline allowance needs the rule identifier and a written reason on the
same line, in the form `security-allow: SEC-RULE-ID reason`.

The scanner is standard library only and offline. It never executes
what it scans, never opens a file whose name looks like a secret store,
and never prints a matched value. A clean scan is a floor, not a
certificate.

The scan is wired into the local merge gate
(`scripts/local-ci-gate.sh`), the pre-commit hooks and the manual
Security Scan workflow. Exit 1 passes those gates with the warnings
printed; exit 2 refuses. The baseline holds reviewed test fixtures
only, each entry bound to one rule, path and fingerprint with a
reason, an expiry date and a reviewer. There is no blanket path
suppression: a new finding in a baselined file still fails.
