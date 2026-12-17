## What changed and why

<!-- One or two sentences. Link the issue this closes, e.g. Closes #12. -->

## Definition of Ready (checked before the build started)

- [ ] One-line outcome and the user it serves.
- [ ] Tier fence, quota cost and kill switch named, or explicitly none.
- [ ] Acceptance test written before the build started.
- [ ] Copy changes listed; no claim without proof.

## QA checklist

Every change reaches the main branch one way only: a merged pull
request with green checks on its exact head commit. Tick each point,
or say why it does not apply.

- [ ] 1. Test-first: new behaviour has a test written before the code;
      a bug fix means a failing test first, reproducing the bug.
- [ ] 2. A separate reviewer (not the author) reviewed this change and
      proposed or wrote additional tests.
- [ ] 3. Test mix: unit tests are the bulk, integration tests cover
      the seams, sites have Playwright end-to-end tests for core flows.
- [ ] 4. The full suite ran after this change, or the impact-selected
      tests ran now and the full suite runs before merge.
- [ ] 5. The code-to-test map is current and affected tests ran.
- [ ] 6. The suite passes with all feature flags off and all on.
- [ ] 7. Writing-scan passes on prose surfaces. Code is exempt.
- [ ] 8. No test was deleted, skipped or weakened to get green, or
      the reason is named below.

## Definition of Done

- [ ] Tests pass, including a failing-first test for any bug fix.
- [ ] Security touchpoint recorded for auth, payments, entitlement,
      signing or access-control changes.
- [ ] Website and help copy updated in the same release, no drift.
- [ ] Analytics events added with personal-data-free names.
- [ ] Runbook or flag documented; owner and expiry on every flag.
- [ ] No secret values in code, logs or this pull request.
- [ ] Money-path change has contract or property tests, or says why not.
- [ ] Rollback named: previous digest, flag off, or previous bundle.
- [ ] Public claim in this change links its evidence, or there is none.
- [ ] Status stated honestly: recorded, built, merged, live, enabled,
      proven. Merged is never reported as live.

## Test changes

<!-- If any test was deleted, skipped, or its assertions loosened,
     the line below is required and must say why. CI enforces this. -->

Test-change-reason:
