# Security Enforcement scanner

Run the full scan on the exact head before merge and release:

    python3 .security/security_enforcement.py scan . --baseline .security/baseline.json --expect-head "$(git rev-parse HEAD)"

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
