# CI and supply chain (Q71)

Current state, checked 17 Dec 2026: workflows use tag-pinned actions
(actions/checkout@v4, actions/setup-node@v4, actions/setup-python@v5,
actions/upload-artifact@v4). Tags can move. That is the gap.

## To close
1. Pin every action to a full commit SHA with the version in a
   comment. Verify each SHA against the action repository release
   before committing it. Never copy a SHA from memory.
2. Add Dependabot for github-actions and each package ecosystem,
   weekly, grouped minor and patch.
3. SBOM: security-scan already emits CycloneDX shape from every
   package.json under app/. Upload it as a CI artifact per run.
4. Scans blocking: secret scan already blocks. Add dependency
   vulnerability scan once the first lockfile lands; npm audit in
   app-ci is conditional on a lockfile today.
5. Least privilege: contents read is set on qa, qa-nightly and
   pglite workflows. Add explicit permissions to app-ci and ci.

## Patch SLA
- Critical vulnerability: patch or mitigate inside 24 hours.
- High: 7 days. Rest: monthly batch.
- Clock starts when the scan or advisory lands. Owner records
  start, fix commit and deploy time in WAT in the issue.
