# Local CI gate

GitHub Actions minutes are exhausted on this private repository.
Hosted jobs instant-fail in seconds with zero steps run. The owner
chose a local-only gate on 16 Dec 2026. Hosted workflows stay in
the repo as manual-only tools and burn no minutes on push or pull
request.

## Merge road

1. Run `scripts/local-ci-gate.sh pr` on a clean tree at the exact
   pull request head commit.
2. The gate runs weaken-scan against the base branch, writing-scan,
   the QA-015 skip register truth check
   (`files/skip_register_truth.py --root .`, step name
   `skip-register-truth`, fails closed on any register violation),
   the QA gate tests, and the app test, liveproof, lint and
   typecheck suites. One gate runs at a time on the box.
3. Proof lands in `.qa/local-gate-proof-<short-sha>.json`, bound to
   the full head commit, with every step named pass or fail.
4. Paste that proof into the pull request. Merge only on status
   pass at the exact head. A new commit needs a new gate run.
5. Never merge on a stale proof, a dirty tree, or a skipped step.

## Nightly equivalent

Run `scripts/local-ci-gate.sh nightly` once a night from the local
scheduler at 03:17 WAT. It runs the full Python suite with feature
flags off and on, plus every app suite. A red nightly means main
is broken. Fix it before merging anything else. The hosted nightly
workflow is manual-only and is not the nightly of record.

## Burn cuts

- Hosted workflows trigger on manual dispatch only. No push, pull
  request or schedule triggers remain.
- If hosted runs ever return, keep Linux runners only, path
  filters on, and cancel-in-progress concurrency, so one push
  cannot queue duplicate full suites.
- Local proof files and logs are git-ignored. They are evidence in
  the pull request, not source.
