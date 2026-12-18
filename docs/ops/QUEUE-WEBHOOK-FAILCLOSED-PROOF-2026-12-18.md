# Queue and webhook fail-closed proof, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. This slice avoids the files held
by the A11 and A13 branches, and its tests sit in a new file so the
shared spec, queue and webhook test file stays untouched.

Mapping: ongoing 144, overall 184 (Q67 Telegram webhook);
ongoing 145, overall 185 (Q68 job queue).

## Gap found

The queue and the webhook still read bad input as safe. In the queue,
a blank or numeric job type queued work no handler could run. A falsy
idempotency key skipped dedupe, so the same work could run twice. A
broken clock queued jobs that no claim could ever reach. A bad handler
map was only found inside the drain loop, so it burned a real attempt
on every due job before dead-lettering it. In the webhook, an unknown
kill switch state accepted updates, because a missing value is falsy.
A negative fan-out seed made the jitter negative, so sends landed
before their slot. A queue with no enqueue, a seen store that was not
a Set, and a blank secret all passed setup. A numeric secret header
was coerced to text and could match.

## Fix

In `app/qqueue/infra-obs/src/queue.mjs`:

- The constructor refuses a clock that is not a function. Enqueue
  refuses non-object options, a blank or non-string type, an
  idempotency key that is not a non-empty string, and a clock that
  returns a non-finite time. Claim refuses a broken clock too.
- Drain checks the queue and every handler before it claims a job,
  so a bad handler map costs no attempts.

In `app/qqueue/infra-obs/src/telegram-webhook.mjs`:

- The bot gate refuses a kill switch or web health value that is not
  true or false. Unknown state now refuses instead of accepting.
- The fan-out plan refuses a negative or fractional seed.
- Handler setup refuses a queue without enqueue, a seen store that
  is not a Set, and a blank secret. Only the exact secret string
  matches; a numeric header value reads as a bad secret, and a
  malformed request shape reads as rejected, not as a crash.

## Proof

Four tests were written first in
`app/qqueue/infra-obs/test/queue-webhook-failclosed.test.mjs` and seen
red on the old code, 0 of 4 passing. The infra-obs suites then pass
47 of 47 with `node --test --test-concurrency=2`. The check script
still reports the honest blockers: host not provisioned, CI digests
not pinned, tunnel not approved, edge checklist open.

## Still gated

A real queue store, a public webhook hostname and the webhook secret
stay owner steps. Until then these checks judge plain data only and
claim no live proof.
