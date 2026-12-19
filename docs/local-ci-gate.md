# Local CI gate

GitHub Actions minutes were exhausted while this repository was
private, and hosted jobs instant-failed with zero steps run. The
owner chose a local-only gate on 16 Dec 2026. On 30 Dec 2026 the
owner accepted temporary public visibility to restore hosted runs,
and the exact suite now runs as four parallel matrix shards on
standard hosted runners for every pull request to main, every
push to main, the merge queue and manual dispatch. The push
trigger (1 Jan 2027) gives every merged head its own hosted run
at its exact sha; before it, a merged head had zero hosted runs
and an empty status was not green. The other hosted workflows stay
manual-only tools. The local gate below remains the merge road
proof beside the hosted shards.

## Merge road

1. Run `scripts/local-ci-gate.sh pr` on a clean tree at the exact
   pull request head commit.
2. The gate runs weaken-scan against the base branch, writing-scan,
   the QA-015 skip register truth check
   (`files/skip_register_truth.py --root .`, step name
   `skip-register-truth`, fails closed on any register violation),
   the ci-gates checks (CODEOWNERS, webhook replay, pinned actions,
   Ready and Done boxes, baseline shape), the security and boundary
   scan with an SBOM in the gate log folder, the baseline gate pair,
   the QA gate tests, and the app test, liveproof, lint and
   typecheck suites. Pass the exact pull request body as PR_BODY,
   because the Ready and Done check reads it and fails closed
   without it. One gate runs at a time on the box.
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

- ci.yml is the one canonical exact-suite route on pull requests
  and on pushes to main, as four Python shards plus the Node
  suite once on standard Linux runners. The cheap gates in
  ci-gates.yml also run on every pull request and every push to
  main, with Q100 (the pull request body check) running on
  pull_request events only, and the PGlite proof runs on labelled
  pull requests touching its paths. No other workflow triggers
  on push, no schedule triggers remain, and no self-hosted
  runner is ever attached while the repository is public.
- Cancel-in-progress concurrency stays on for pull request runs,
  so a newer branch push cannot queue duplicate full suites on
  the same ref. Push runs on main group by exact sha and never
  cancel, so every merged head completes its own hosted run.
- Local proof files and logs are git-ignored. They are evidence in
  the pull request, not source.

## Temporary public window (30 Dec 2026)

While the repository is temporarily public, hosted runners are
available again and ci.yml runs the canonical exact suite on every
pull request and every push to main: the Python regression suite
in four hosted shards and the Node app suite once, checked out at
the exact pull request head commit or the exact merged sha,
followed by one aggregate job named canonical-gate that passes
only when both suites pass. The cheap gates in ci-gates.yml run
on every pull request, on the pull request merge commit, and on
every push to main, with Q100 on pull_request events only. Merge
on canonical-gate green at the exact head plus the cheap gates
green; a new commit needs a new run, a newer branch push cancels
the older pull request run for the same branch, and the merge
itself then starts a fresh push run on the new main head without
manual dispatch. Earlier merged heads keep their named gap: the
push trigger does not backfill them.

Do not dispatch qa.yml or app-ci.yml for a head that ci.yml already
ran during the drain. qa.yml runs the Python suite twice and
app-ci.yml repeats the Node suite, and one canonical exact suite
per exact head is the rule while stacks drain in parallel.

When the repository returns to private, decide in the same change:
if hosted minutes are not restored, remove the pull_request, push
and merge_group triggers from ci.yml and the pull_request and push
triggers from ci-gates.yml again, because a billing-blocked run
instant-fails with zero steps on every pull request and merge.
Every merge also reruns the hosted canonical suite on the merge
commit, so after a private return that is hosted minutes per
merge on top of the pull request run; keeping per-merged-head
proof is the owner's decision at that time. The local gate above
is the merge road again from that point.
