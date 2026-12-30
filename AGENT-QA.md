# QA rules for coding agents

These rules apply to every change in this repository, whoever or whatever
writes it. They exist so regressions cannot reach the main branch quietly.

## The one road in

- Nothing lands on the main branch except through a merged pull request.
- A pull request merges only when the local gate passed on its exact
  head commit: `scripts/local-ci-gate.sh pr`, proof pasted into the
  pull request. The exact suite also runs hosted as four parallel
  shards on standard runners for every pull request; the other
  hosted workflows are manual only. Never merge on red, missing, or stale
  proof. Detail: docs/local-ci-gate.md.
- The nightly of record is local at 03:17 WAT:
  `scripts/local-ci-gate.sh nightly`, full suite in both flag
  environment modes plus app suites. Both modes run the same
  canonical suite because the runner strips rollout flags (QA-014,
  docs/qa-flag-modes.md), so never quote the pair as distinct
  flag-on proof. A red nightly means main is broken: fix it
  before merging more.

## How tests are written

1. Test-first: write the test, watch it fail, then write the code.
   A bug fix starts with a failing test that reproduces the bug.
2. A separate reviewer (not the author) proposes and writes additional
   tests. Nobody is the only reviewer of their own code.
3. Unit tests are the bulk; integration tests cover the seams; sites get
   Playwright end-to-end tests for core flows.
4. Run the full suite after a change. If the suite is slow, run the
   impact-selected tests during development and the full suite before merge:
   `python3 .qa/qa_enforcement.py affected --changed <files...>`.
5. Keep the code-to-test map current:
   `python3 .qa/qa_enforcement.py test-map` writes `qa-test-map.json`.
6. Never delete, skip, xfail, or weaken a test to get green. If a test
   change is genuinely right, name the reason in the pull request body on
   its own line: `Test-change-reason: <why>`. CI refuses otherwise.
7. Before calling anything deployed, check the live copy matches the repo:
   `python3 .qa/qa_enforcement.py drift --live <dir> --repo .`.

## Research-backed additions

- Baseline first: run the suite on a clean tree before starting; only
  new failures are yours to fix. Never fix pre-existing red by
  weakening a test.
- Existing tests are frozen for the implementer. If a requirement
  truly changed, stop and get a named `Test-change-reason:` approved.
- Declare a scope allowlist of files you may touch; flag out-of-scope
  edits before asking for review.
- Flaky test? Quarantine with owner and expiry, keep it running
  non-blocking. Never retry-until-green.
- Prefer property-based tests where a rule can be stated; treat
  coverage percentage as a weak, gameable signal.

## Writing enforcement

- Prose surfaces (README, docs, markdown, text, HTML copy, templates,
  letters) must pass `python3 .qa/qa_enforcement.py writing-scan`.
  It refuses banned patterns (default: the em dash character) with
  file and line. Code, code blocks, string literals where needed,
  and test fixtures for the gate itself are exempt.
- Configure patterns, paths, and exclusions in qa.toml [writing].
  Changing that config is a gate change and needs a named reason.

### Writing scope in this repo

- The scan covers the cleaned surfaces named in qa.toml [writing]
  paths: README.md, AGENT-QA.md, the pull request template, the
  scaffold templates under .qa/templates, the Slice C QA docs, and
  the clean app READMEs added 15 Dec 2026, and the website surfaces
  added 16 Dec 2026 (web-home, public-app, user-dashboard and
  admin-ui HTML and READMEs, measured zero first;
  app/web-home/SPENDA-PASS.md cleaned and added 16 Dec 2026).
  Both the em dash (U+2014)
  and the en dash (U+2013) are banned; en dash coverage is proven by
  files/tests/test_qa_gates_slice_c.py, which also fails if scope
  ever expands onto a dirty surface.
- Legacy prose is not yet in scope. Measured on 15 Dec 2026 at
  b2f1cab, tracked prose outside the scoped paths holds 5,454 banned
  character occurrences raw, 5,156 on prose lines the scan reads,
  much of it in legacy plans, logs, frozen outputs and cron prompts.
  The surface-by-surface cleaning order, with frozen evidence exempt
  by named decision, is docs/qa-writing-scope-plan.md. That prose is
  cleaned in its own slices, never by a blind rewrite.
- Expansion rule: a surface joins [writing] paths only when it is
  cleaned to zero, and no new prose file ships outside the scan. A
  new prose file is either added to paths in the same pull request
  (clean to zero) or the pull request states why it is exempt.

## Directive trace and slip league audit

- Recorded is not live. A directive counts as live only when a
  shipped artefact proves it: files/directive_trace_gate.py checks
  files/directive_trace_register.json against supplied board
  artefacts. Code presence, a tick, and merged pull requests are
  forbidden evidence kinds and FAIL the gate.
- three_odds and goal_rush are priority-first (15 Dec 2026).
  files/slip_league_audit.py reports per-slip priority classes,
  registry resolution, and unknown country, and FAILs when an
  unmeasured or measured-low leg shipped while an unexplained
  priority pool leg was bypassed. It runs in validate_board.py as
  R31 (stamps and classes; bypass needs the pool). Detail:
  docs/qa-gates-slice-c.md.

## Delivery truth (Slice 7, 15 Dec 2026)

- A stale withheld notice, a hashless SENT, or a SENT whose
  fingerprint does not match the current artefact never reads
  complete. WhatsApp and main board records are immediate and
  source-file bound. A checklist without a matching board
  fingerprint withholds. Saved cron bodies sync by
  files/sync_saved_crons.py, dry run first, body only, live
  frontmatter preserved. Detail: docs/delivery-truth-slice7.md.
