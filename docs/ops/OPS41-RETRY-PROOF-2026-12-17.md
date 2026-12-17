# Ops41 proof retry, 17 Dec 2026 (WAT)

Owner: Peter Archibong (ArchibongHQ)

Scope: the 41 ops-proof items. Counts at start and end: total 273,
DONE 34, BUILT 219, BLOCKED 20, DROPPED 1. This retry moves no item
to DONE. It fixes one defect found by re-running the drills, and it
names the exact blocker left on each drill below. Earlier records:
OPS-PROOF-2026-12-17.md, OPS-PROOF-ADVANCE-2026-12-17.md,
OPS-DRILLS-2026-12-17.md and OPS-PARTIALS-2026-12-17.md.

## Defect fixed

The checklist reconcile tool still expected the old labels. Run
against the labelled checklist it read only the 34 DONE lines and
failed: total 34, DONE 34, ONGOING 0, PENDING 0, exit 1. The fix
from the earlier unmerged ops41 branch is now on this branch: the
tool parses DONE, BUILT, BLOCKED and DROPPED, keeps ONGOING and
PENDING as aliases, and does not count DROPPED in the total. After
the fix, 17 Dec 2026 about 19:31 WAT: total 273, DONE 34, BUILT 219,
BLOCKED 20, DROPPED 1, ok true, exit 0. Tests for the tool pass in
app/beta-ops/test/ops-proof-advance.test.mjs.

## Drills re-run 17 Dec 2026 about 19:29 WAT

- Watchdog (Q74, Q82): 6 synthetic cases pass. Healthy board ok,
  missing board sev2, stale over 26 hours sev2, codeless board sev2,
  ledger mismatch sev2, thin board sev3 and never padded. Exit 0.
  Scope: synthetic boards on localhost, no alert sent. Blocker:
  live routing and the 06:30 WAT semantic check against the real
  bundle need the deploy and the alert channel values on the host.
- Withheld gate: emit-withheld, early-withheld-fix and board
  fingerprint stale gate tests pass, 28 tests, exit 0. The gate was
  not weakened. Blocker: none local. A withheld day still needs its
  cause fixed at the gate with a regression test, per standing rule.
- Backup restore part (Q07, Q40, Q75, ongoing 210): local synthetic
  drill pass. 500 rows, encrypted, deleted, restored to disk,
  checksum match true, temp folder cleaned, fresh backup does not
  alert, a 26 hour old backup alerts against the 25 hour bar.
  Measured local restore time 5 ms. Scope in plain words: this is
  not a real off-machine or database restore. Blocker: the real
  restore from the off-machine archive, dated, with checksum and
  measured recovery time, inside 30 days of beta exit.
- Security scan (Q56, Q71, ongoing 209): exit 0. Files 563,
  allowlisted 5, boundary files 67, headers ok, OpenAPI paths 30,
  SBOM manifests 47, components 53. Beta-ops tests pass 62 of 62.
  Blocker: the 27-point checklist still needs a staging build with
  evidence per point, and CI bundle scan proof at deploy.
- Claims audit (ongoing 214): claims bar tests pass, 15 tests.
  The public numbers still fail the policy bars in
  docs/claims-policy.md. The 15 Dec single-day 70.6 percent hit
  rate has no per-bin sample, no 30 scored days and no confidence
  interval beside it. The aggregate 71.3 percent hit against 66.3
  percent claimed prints no per-bin sample, scored days or interval.
  Mean closing-line value minus 0.11 percent at 17.5 percent
  coverage fails the 80 percent coverage bar and is not labelled
  soft. No copy was changed in this slice. Blocker: owner call,
  fix the copy or gather the proof, then every public number passes
  or comes down.
- DORA-lite (Q106): measured from git, 17 Nov to 17 Dec 2026.
  Commits 1876, merges 580, pull-request merges 422, tags 0,
  production deploys 0. Deploy frequency 0 per week. Lead time,
  change failure rate and time to restore print as not measured.
  No number was invented. Merges are not deploys. Blocker: first
  real deploy, then monthly measured inputs.
- Localhost health: public app on 127.0.0.1:8788 answers HTTP 200
  on /health, mode local-beta. Admin on 127.0.0.1:8789 is held
  fail-closed: ADMIN_UI_LOCAL_PASSWORD_HASH is not set in the
  supervisor environment, and the supervisor logs the hold and
  retries. Blocker: the owner sets his own admin password in a real
  terminal with node app/admin-ui/scripts/restart-local-admin.mjs.
  No password was invented, piped or filed.

## Suite and gate

Local gate nightly, head edc8eb1, 17 Dec 2026 19:43 to 20:18 WAT:
weaken scan pass with named reason, writing scan pass, app tests
291 pass, liveproof 645 pass, lint pass, typecheck pass. Python
suite both flag modes: 6358 tests, 11 skipped, 2 failures in each
mode. Both fixed at cause after the run, never by weakening a test:

1. Golden master byte-for-byte. The 17 Dec coherence quarantine
   makes shipped legs with no recorded de-vigged implied probability
   FAIL R31 parity fail-closed. On the frozen 1 Dec board that is
   606 FAIL to 656 FAIL, 51 WARN unchanged, board hash unchanged.
   Promoted v11 to v12 with the reason recorded in
   files/golden_master/promotion_log.json, test pins updated.
   Golden tests then pass 10 of 10.
2. Phase 1 pricing subprocess. It passed alone and failed in the
   suite worker: a leaked GOAT_RUN_DIR from an earlier test pointed
   build_batch5 at a temp run with no batch_5.json. The test now
   pins GOAT_RUN_DIR to the 2 Dec run it requires. Proven green
   under a deliberately leaked GOAT_RUN_DIR.

The e2e legal gate failure found by the earlier gate run is also
fixed in this branch: the fixture proves chat refuses with 403
legal_acceptance_required, accepts the current legal version, then
keeps every later assertion. A full suite re-run on the final head
is the merge proof; until it finishes green, suite green is not
claimed.

## Item movement

Zero items move. The 41 stay BUILT. Each still needs its named live
proof: real off-machine restore, host secret store and canary,
signing-key custody, staging browser checks, repository settings,
vendor exports, measured numbers after deploy, second incident
drill with live paging, external status page, real devices, and
the claims copy call. Payment items were out of scope.
