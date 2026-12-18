# Security surface B35, 18 Dec 2026

Evidence L19 named the gaps: no security.txt, no scanner config,
no history secret scan, no tags. This slice builds the first
three in the repo. Tags stay with Q101 and the owner release
step. Counts do not move on localhost proof: DONE 37, BUILT 216,
BLOCKED 20, total 273. Q60, Q101 and line 306 stay BUILT.

## What changed

- `app/public-app/.well-known/security.txt`, served at
  `/.well-known/security.txt` as plain text, byte for byte from
  the repo file. The contact is `security@example.invalid`, an
  honest placeholder: the domain is not bought and the mailbox
  does not exist. The file says so and names the gate. Replace
  it with a real monitored mailbox before public deploy and
  refresh Expires, set to 2027-06-17.
- `SECURITY.md` at the repo root says the same, lists what runs
  today, and states plainly that GitHub settings such as private
  vulnerability reporting and secret scanning alerts are owner
  settings nothing in this repo turns on.
- `scripts/history-secret-scan.py`, standard library only. It
  reads added lines from git history, so a secret committed and
  later removed still fails. Findings print commit, file and
  rule, never the value. Any git error exits 2. Modes: `--all`,
  `--range A..B`, `--staged` for pre-commit. A full-history run
  on 18 Dec 2026 found 39 findings, every one in a test, fixture
  or proof file, none in shipped source. They sit in
  `scripts/history-secret-baseline.txt` by exact commit, file
  and rule, owner named, expiry 2027-01-15. A new commit with
  the same shape still fails. The full run takes about two
  minutes on this box; the range form is seconds.
- `.gitleaks.toml` extends the gitleaks defaults with an
  allowlist for reserved placeholder domains, for local runs
  where the binary exists. The merge road does not need it.
- `.github/workflows/security-scan.yml`, manual and merge_group
  only like the other workflows, full history fetched, runs the
  history scan. The tree scan already runs in qa.yml and is red
  on main today in three test files this slice does not touch,
  so it is not repeated here. Hosted minutes are exhausted,
  so this is config, not a live check.
- Local route: `scripts/local-ci-gate.sh` runs the history scan
  on the pull request range, and `.pre-commit-config.yaml` runs
  the staged form.

## Proof

Tests were written first and seen red, then green:
`files/tests/test_history_secret_scan.py` (11 tests: clean
history, planted secret removed later still caught with the
value absent from output, range scope, staged scope, bad ref
and missing repo fail closed, config pins) and
`app/public-app/test/security-txt-b35.test.mjs` (2 tests: route,
content type, placeholder honesty, byte equality with the repo
file, read only, expiry inside a year).

## Still gated, count 0 live proof

Public deploy of security.txt, the real domain and mailbox, and
every GitHub settings item: private vulnerability reporting,
secret scanning alerts, branch protection, merge queue, first
tag and release. Those need Peter in the GitHub interface or a
bought domain. Nothing here claims any of them is done.
