# Security Enforcement scanner

Run the scan on the exact head before merge and release, tracked
blobs only, so ignored test residue and untracked folders in a
working tree cannot fail an otherwise clean head:

    python3 .security/security_enforcement.py scan . --tracked-only --baseline .security/baseline.json --expect-head "$(git rev-parse HEAD)"

Tracked-only scope reads git blobs, never working tree bytes. When
an expected head is named, the blobs come from that exact commit.
Otherwise they come from the stage zero index, and unmerged stages
refuse. A supplied empty expected head refuses instead of silently
downgrading to an index scan. Hidden index flags refuse the scan:
assume-unchanged and skip-worktree entries in scope must be cleared
first, which also means a sparse checkout must widen before this
gate can pass, because those flags hide working tree differences
from the dirty judgement. Staged content and working tree encoding
transforms cannot hide tracked content from blob reading. A
git large file storage pointer is a named coverage gap, never
counted as scanned, because its payload lives outside the git
object store. Content with null bytes is a named undecodable gap
for the same reason, and every skipped binary file is a named
coverage gap. Lock files are text and are scanned. A secret in a
tracked file still fails. A secret sitting only in an
untracked or ignored file is outside this scope and cannot ship in
a commit until it is added, at which point it is tracked and the
scan sees it. The scan path must be the git top level. A narrower
tracked subfolder scan must name that scope explicitly with
--tracked-subfolder beside --tracked-only, and its report says
explicit subfolder, so it can never be mistaken for a repository
scan. Findings in a subfolder scan carry repository relative
paths, so one baseline serves both scopes. Every inherited git
environment variable is removed before any git call, because the
scanner only runs local read-only git commands and needs none of
them, and replacement objects are disabled on every git call so a
replacement reference inside the checkout cannot make a staged
difference from the expected head read clean. A tracked scan that
cannot determine the dirty state refuses instead of reading the
failure as a clean tree. Dropping --tracked-only scans the whole
tree under the path, which suits an ad hoc check of an export
folder. Whole-tree scope deliberately excludes the version control,
dependency, virtual environment, worktree, cache and build
directories named in the scanner, and it names unreadable and
symbolic link directories as coverage gaps instead of omitting
them silently. A tracked-only scan outside a git checkout, or at an
unnamed subfolder inside a checkout, fails closed with exit 3
instead of reporting a clean head it never read.

Exit codes: 0 means ship, 1 means ship with named warnings, 2 means do
not ship, and 3 means a usage error, a scan refusal or an exact-head
mismatch.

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
