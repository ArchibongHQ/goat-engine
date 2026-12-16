# Definition of Ready and Done (Q100 local skeleton)

## Ready

- [ ] One-line outcome and the user it serves.
- [ ] Tier fence, quota cost and kill switch named, or explicitly none.
- [ ] Acceptance test written before the build starts.
- [ ] Copy changes listed; no claim without proof (Q09).

## Done

- [ ] Tests pass, including a failing-first test for any bug fix.
- [ ] Security touchpoint recorded for auth, payments, entitlement, signing,
      RLS or bridge changes; human approval on crown-jewel paths (Q57).
- [ ] Website and help copy updated in the same release, no drift.
- [ ] Analytics events added with PII-free names (Q42).
- [ ] Runbook or flag documented; owner and expiry on every flag (Q94).
- [ ] Status stated honestly in the report: recorded, built, merged, live,
      enabled, proven. Merged is never reported as live.
- [ ] Writing scan clean on shipping prose; no banned characters.
- [ ] Rollback step named and, for money paths, rehearsed in test mode.
