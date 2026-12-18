# Deploy proof fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written. This
slice touches only the fresh-boot proof script, one new test file,
the deploy notes and this record. It avoids the compose,
Dockerfile, dockerignore and phone-ready lines held by the blocked
D6, D7, D8 and D10 branches, which were not retried.

Mapping: DEPLOY65 deploy shape items, under BUILT until buy day.

## Gap found

`deploy/proof-local.mjs` is the pre-buy proof that a fresh boot,
backup, restore and rollback all work. It trusted its caller and
its port:

- It inherited the whole caller environment minus a short denylist.
  A shell holding live vendor keys, the live-vendor flag, a
  production mode, a database URL or the real board and runs paths
  passed all of that into the proof boot. The proof could then
  fail for the wrong reason, read the real board, or reach a live
  vendor from a script whose whole point is no spend.
- It used one fixed port. With a stranger already listening there,
  the proof child died on the bind error, the health poll answered
  from the stranger, and the proof went on to register, sign in
  and check out against that stranger. The new test recorded all
  of those calls on the old code.
- Its calls had no timeout, so a hung app hung the proof. A failed
  step set the exit code but the proof kept going, despite the
  header promising it stops at the first failure.

## Fix

In `deploy/proof-local.mjs` only:

- Boots get an allowlisted environment: PATH, the staging shape,
  and temp state, board and runs paths the proof sets itself.
- Each run takes a free port. Health only counts when the child
  is still alive after a short settle and reports staging mode.
- Every call times out. A failed step aborts the proof, prints one
  failure line and exits non-zero.

## Proof

One test file was written first and seen red on the old code:
`app/public-app/test/deploy-proof-failclosed.test.mjs`, 2 tests.
One runs the proof under a hostile caller environment and requires
every step to pass. One parks a stranger on the old fixed port and
requires the proof to send it nothing and still pass. Beside it,
the deploy proof, validator, staging contract, restore and
graceful shutdown suites pass. Together: 24 tests, 24 pass, with
`node --test --test-concurrency=2`. `node deploy/proof-local.mjs`
passes all 17 steps and `node deploy/validate-config.mjs` still
reports the shipped config ok.

## Still gated

Buy word for the domain and host, the Docker build on the server,
public TLS, DNS, the real phone check and public webhooks stay
buy-day steps. This proof only hardens the local fresh-boot gate
that runs before that day.
