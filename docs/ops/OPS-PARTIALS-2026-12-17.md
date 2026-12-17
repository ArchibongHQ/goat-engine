# Ops partials proof, 17 Dec 2026 (WAT)

Owner: Peter Archibong (ArchibongHQ)

Follow-up to the ops drills record. Each partial below had a movable
local remainder. Those remainders are done and measured here. What
still needs a browser, a repository setting or a live vendor is named
with the exact step. This record moves no count by itself; the parent
relabels from the proof below.

## Done locally, measured 18:40 WAT

- Q117 long-odds slip link. The explainer API existed with no link
  from any slip. Now a readable page serves at
  GET /explainer/accumulator-variance (200, same words as the API),
  and the dashboard slip cards, the strategy builder result and the
  daily board each show "Why long accumulators rarely land" when a
  slip is lottery-labelled or at 10 combined odds or more. Short
  slips show no link.
- Q51 settings surface. Profile and settings already saved, and the
  account could export and delete. Stored conversations now have
  their own controls in the same card: Export my conversations and
  Delete my conversations, backed by
  GET /api/dashboard/conversations/export and
  DELETE /api/dashboard/conversations. Drill: export returned 1
  stored conversation with the AI disclosure, delete returned
  deleted true count 1, a repeat delete returned deleted false
  count 0, another user conversation stayed untouched, anonymous
  delete got 401. Vendor-side deletion at Clerk and Neon stays
  queued placeholder until those accounts are live.
- Q82 alert channel wiring. `app/qqueue/infra-obs/src/alerts.mjs`
  dispatches by severity: sev-1 phone plus telegram, sev-2
  telegram, sev-3 daily digest. Channels come from env webhook URLs
  at deploy (GOAT_ALERT_TELEGRAM_WEBHOOK, GOAT_ALERT_PHONE_WEBHOOK,
  GOAT_ALERT_DIGEST_WEBHOOK). With none wired, the drill recorded
  all three severities to a local sink file, delivered false on
  each, wouldRouteTo correct, zero external sends, nobody paged.
  Ack is tracked per alert. An alert with no runbook is refused.
  Wiring a real channel and the first live page stay deploy steps;
  canaries and game days keep their cadence in the runbooks.
- Q49 screenshot fixtures. Three synthetic fixtures (clean slip,
  blurry leg, not a slip) now run through the real importScreenshot
  path in `app/chat-agent/src/screenshot-fixtures.mjs`: billing
  gate, strict schema, confirm card, image deleted with hash only
  kept. Drill: clean slip ok with 2 legs, blurry leg ok with 1 leg
  flagged needsReview, not-a-slip refused. The extractor in the
  fixture is labelled local-fixture. The live vision model call
  stays gated on the provider key at deploy; no fixture result is
  presented as a model result.
- Q101 tags and releases prep. `scripts/release-notes.mjs` groups
  Conventional Commits into Features, Fixes and the rest, drops
  merge commits, and prints a dry run with the exact tag commands.
  It never tags, pushes or publishes. CHANGELOG.md is seeded with
  an Unreleased section. Dry run for v0.1.0 on 17 Dec grouped the
  last 200 commits correctly, since no tag exists yet.

Tests: `app/tests/ops-partials-proof.test.mjs`, 5 tests, written
first and seen red (missing modules), then green. Affected suites
run beside it before merge; the full engine suite basis stays the
green run named in the drills record, with CI and the local gate as
the merge road.

## Exact remaining steps, browser or owner

- Q100 required checks (GitHub setting, browser). In the goat-engine
  repository: Settings, then Branches, then Add branch protection
  rule for main. Tick Require a pull request before merging, Require
  status checks to pass before merging, and Require branches to be
  up to date. Add the checks named App CI, CI and QA when GitHub
  offers them after a run on the branch. Tick Require conversation
  resolution. Save. Proof after: a pull request with a red check
  shows merge blocked, and the rule page screenshot or settings
  read-back goes in this record. The pull request template already
  carries the Definition of Ready and Done checklist; the setting
  is what makes it block.
- Q101 merge queue and first release (GitHub setting plus owner).
  Same branch rule page: tick Require merge queue if the plan
  offers it; the merge_group trigger already sits in app-ci and qa,
  inert until then. First release: run the release-notes dry run,
  paste the notes into CHANGELOG.md under the version, tag
  v0.1.0 on merged main, push the tag, then create the GitHub
  Release from the notes. No installer exists for this private
  engine yet; attach one when a build artefact does.
- Q48 browser card proof (browser, staging). Sign in on the staging
  public app, ask the assistant for an action that needs
  confirmation, and check the card shows the exact action, amount
  and expiry, rendered by the server and not by model text. Confirm
  once and see it execute. Confirm the same card again and see it
  refused as already used. Change one character of the action and
  see the hash mismatch refusal. The token store, single use, hash
  re-check and restart replay refusal are already proven locally;
  the vault key on staging and this browser pass are the remainder.
- Q82 first live page (deploy). Set the three alert webhook env
  values on the host, fire one sev-2 drill alert, confirm it lands
  on Telegram and the ack is recorded, then one sev-1 in a planned
  window. Until then the dispatcher records and sends nothing.
- Q49 live vision (deploy). Point the extractor at the vision
  provider with its key from the vault, rerun the three fixtures
  against real slip screenshots with account details cropped out,
  and compare legs and confidence against the fixture contract.
