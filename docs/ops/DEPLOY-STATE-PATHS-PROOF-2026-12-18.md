# Deploy state paths proof, 18 Dec 2026

## The gap

The env contract in deploy/DEPLOY.md named GOAT_RUNS_DIR, the
daily-runs folder the public record reads scores from. Neither the
image nor the compose file set it. In the container the public
record would fall back to a repo-relative daily-runs folder that
the image does not carry, on a read-only filesystem, so the record
page would read empty on the VPS for good while localhost, where
that folder exists, looked fine.

The other three state paths were set in both files, but nothing
guarded them. Any one could be dropped or pointed off the volume
in a later edit and only buy day would show it.

## The fix

- deploy/Dockerfile sets GOAT_RUNS_DIR=/data/runs and creates
  /data/runs beside /data/board, so the named volume inherits node
  ownership for both.
- deploy/docker-compose.coolify.yml sets GOAT_RUNS_DIR: "/data/runs".
- deploy/validate-config.mjs refuses any of the four state paths
  unset, set twice in compose, or pointed off the /data volume in
  either file, and refuses an image that does not create both
  state directories.
- deploy/DEPLOY.md board sync step now publishes each settled
  day's scores.json under /data/runs as well as the board bundle
  under /data/board.

This slice does not touch the build context exclusions or the
container resource bounds. Those branches stay as they are.

## Proof

Test first: app/public-app/test/deploy-state-paths.test.mjs, four
tests, all red on the old files, then green after the fix.
Neighbours deploy-proof and deploy-staging-contract green in the
same run, 13 tests passed, 0 failed.
`node deploy/validate-config.mjs` exits 0.

Localhost 8788 was down at the start of this slice. The supervisor
was restarted and /health answered 200 with ok true. Admin stays
held without its password hash, which is the safe state.

## Counts and mapping

Strict counts do not move: total 273, DONE 34, BUILT 219,
BLOCKED 20. This is offline config proof, so it stays BUILT.
Mapping: deploy refill D8, public record surface CP-07 and CP-20,
deploy config proof family DEPLOY65.

## Still gated

No Docker on this VM, so the image build, the volume ownership on
first mount, and the record page on the public URL stay unproven
until buy day. Nothing was bought, sent or deployed. The domain
and host purchase stay held until Peter says buy.
