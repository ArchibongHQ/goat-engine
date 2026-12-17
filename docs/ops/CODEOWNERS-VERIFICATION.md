# Crown-jewel approval verification (Q57)

.github/CODEOWNERS names the owner on auth, payments, platform
billing, bundle signing paths, vendors, ops-security, qa.toml, the
PR template and workflows. The file alone enforces nothing.

Owner settings checklist, record date and time WAT per line:
- [ ] Branch protection on main: require a pull request.
- [ ] Require review from Code Owners.
- [ ] Require approvals, dismiss stale reviews on new commits.
- [ ] Block force pushes and branch deletion.
- [ ] Proof PR touching app/payments/ cannot merge without the
      owner review. Keep the PR link as evidence.
