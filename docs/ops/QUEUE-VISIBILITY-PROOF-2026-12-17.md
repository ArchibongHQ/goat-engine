# Queue visibility proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. Claimed after PR #611, outside
the running rate limit, board, rebook and graceful shutdown slices.

Mapping: ongoing 145, overall 185 (Q68 job queue).

## Gap found

The Q68 queue header promised a visibility timeout. The code never
kept that promise. A claimed job stayed running for good, so a worker
that died or hung took its job with it. Nothing reclaimed the job and
nothing dead-lettered it. The queue also let any caller settle any
job: a pending job could be marked done without running, and a done
job could be failed back to pending. Bad limits were accepted as
written, so a queue with zero attempts or a NaN drain bound quietly
did nothing. A reused idempotency key for a different job type
returned the first job and dropped the second piece of work without
a word.

## Fix

In `app/qqueue/infra-obs/src/queue.mjs`:

- A claim stamps `claimedAt`. The default visibility timeout is 30
  seconds, and a drill can set `visibilityTimeoutMs`.
- The next claim reclaims a running job past its timeout. The dead
  attempt still counts. The job returns to pending for another
  worker, or dead-letters with a visibility timeout reason when that
  was the last attempt.
- Only a running job can complete or fail. Settling a pending, done
  or dead job throws and names the state.
- `maxAttempts` must be an integer from 1 to 20. Backoff and
  visibility values must be finite and in range. `runAt` must be a
  finite time. The drain bound `maxJobs` must be a positive integer.
- A reused idempotency key for another job type throws. The same key
  for the same type still returns the first job as a duplicate.

## Proof

Four tests were written first and seen red on the old code. The
infra-obs suites plus the Q infra proof suite pass 41 of 41 with
`node --test --test-concurrency=2`. The reclaim case uses a fake
clock: inside the timeout the job stays invisible, at the timeout
the same job is claimed again as attempt 2, and it completes.

## Still gated

This is the in-memory reference contract. The durable Postgres queue,
its SKIP LOCKED claim query and the first live worker stay deploy
steps, as named in the Q68 decision record. Until then no live job
runs through this queue. A handler that hangs inside one drain call
still holds that call; the timeout frees the job for another worker,
it does not kill the hung handler.
