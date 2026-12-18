# Security policy

## Reporting a problem

The public contact is a placeholder for now. The domain is not
bought yet, so `security@example.invalid` is not a real mailbox
and mail to it goes nowhere. The same placeholder sits in
`app/public-app/.well-known/security.txt`, served at
`/.well-known/security.txt`.

Before public deploy, the owner replaces both with a real
monitored mailbox on the real domain and refreshes the Expires
date. The deploy validator enforces that order: it defaults to a
public target and refuses while the placeholder contact remains,
while `--local-beta` passes locally and says it is not a public
deploy. Until then, anyone with repository access should report
through the owner directly and never open a public issue with
exploit detail.

## What runs today

- Tree secret scan: `node app/beta-ops/scripts/security-scan.mjs`
  in the QA workflow and the local gate bundle scan.
- History secret scan: `python3 scripts/history-secret-scan.py
  --all` for every ref, or `--range origin/main..HEAD` for one
  change. The local gate runs the range form on every pull
  request. Findings print commit, file and rule, never a value.
  Known test fixture findings sit in
  `scripts/history-secret-baseline.txt` by exact commit, with an
  expiry date. A new commit is never covered by an old line.
- Scanner config: `.gitleaks.toml` extends the gitleaks defaults
  for anyone running gitleaks locally. The manual Security Scan
  workflow runs the history scan with full history fetched.
- Dependency updates: `.github/dependabot.yml`, weekly.

GitHub settings such as private vulnerability reporting, secret
scanning alerts and branch protection are owner settings in the
GitHub interface. They are not set by anything in this repo, and
nothing here claims they are on.
