# Task tracking (lightweight)

GitHub Issues and Projects only. A separate tracker only when there
are more than three builders.

Fixed labels, no others without a reason recorded here:

- Type: `bug`, `task`, `docs`, `chore`
- Severity: `sev-1`, `sev-2`, `sev-3`
- Area: `engine`, `app`, `payments`, `ops`, `support`
- State: `blocked`, `needs-owner`

Bug response targets (WAT, solo operator):

- Sev-1 (money wrong, board missing, payments down): acknowledge
  within 1 hour in waking hours, fix or roll back same day.
- Sev-2 (degraded, workaround exists): acknowledge same day.
- Sev-3 (minor): acknowledge within 3 days, batch into the week.

Support link: every support reply carries the reference ID the user
saw; the issue filed for it carries the same reference in the bug
template field, so support, issue and trace join on one value.

Escaped defects for DORA-lite are bugs labelled `bug` filed after
the change merged; count them monthly by severity.
