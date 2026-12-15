# Release checklist (Q108 local skeleton)

Run for every release candidate. A box stays unticked until evidence exists.

## Code and tests

- [ ] Full test suite green, or baseline file shows zero new failures (Q104).
- [ ] Money-path tests pass: pricing, entitlement, quota ledger, webhook replay.
- [ ] Security headers validated on the running build (src/security-headers.mjs).
- [ ] Route catalogue regenerated and diff reviewed (npm run catalogue).
- [ ] No secrets in client bundle or source maps; secret scan clean (Q56).
- [ ] Writing scan clean on shipping prose.

## Device matrix

- [ ] Low-end Android, throttled 4G: sign in, pay (test mode), copy a code.
- [ ] Mid-range Android Chrome: chat, conversion report, Challenge entry.
- [ ] iPhone Safari: sign in, dashboard, copy code, Telegram link.
- [ ] Desktop Chrome and Firefox: admin screens, audit viewer.
- [ ] Offline: last report still readable if PWA offline mode has shipped (Q86).

## Release mechanics

- [ ] Image built on CI, digest recorded, previous digest kept for rollback (Q65).
- [ ] Database migration tested on a branch copy first (Q39).
- [ ] Feature flags set: dark launch, then founding cohort, then all (Q94).
- [ ] Status page and help articles updated in the same release.
- [ ] One exploratory testing charter run, findings filed as issues.
- [ ] Every Sev-1 or Sev-2 from the last release has a regression test.
