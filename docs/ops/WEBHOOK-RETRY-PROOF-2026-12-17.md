# Webhook retry proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was sent, bought or deployed.
No secret value was read or written. Claimed after PR #617, outside
the running board enrichment and deploy resource bounds slices.

Mapping: ongoing 144, overall 184 (Q67 Telegram webhook).

## Gap found

The Q67 handler marked an update as seen before it put the update on
the queue. If the queue threw, the update_id stayed burned. Telegram
would retry the same update, the handler would call it a duplicate,
and the update would be lost with no record anywhere. The secret
header check also read one exact header name, so a framework that
keeps the capitalised name would reject every real update as a bad
secret. Bad config passed silently too: a non-string secret could
never match, a maxSeen of zero evicted each update the moment it was
recorded, and the fan-out plan accepted a rate of zero, which put
every send at Infinity, and a negative recipient count, which
quietly planned no sends at all.

## Fix

In `app/qqueue/infra-obs/src/telegram-webhook.mjs`:

- The handler enqueues first and marks the update seen only after
  the queue accepts it. A failed enqueue leaves the update_id free,
  so the Telegram retry lands. The queue idempotency key still
  dedupes an update whose seen entry was evicted.
- The secret header name is matched without case. The compare stays
  constant time, and the secret value never enters a record.
- A non-string or empty secret is refused at setup, same as the
  placeholder. `maxSeen` must be a positive integer, and eviction
  runs until the set is back inside the bound.
- An update_id below 1 is refused. Telegram ids are positive.
- `fanOutPlan` refuses a negative or fractional recipient count, a
  rate that is not finite and above zero, negative jitter and a
  non-finite seed.

## Proof

Three tests were written first and seen red on the old code. The
retry case uses a queue that throws once: the first call throws, the
retry of the same update enqueues, and a third call reads as a
duplicate with one job pending. The infra-obs suites pass 35 of 35
and the Q infra plus ops partials proof suites pass 14 of 14, both
with `node --test --test-concurrency=2`.

## Still gated

This is the local handler contract. The public URL, the tunnel
hostname and the webhook secret in the Secure Vault stay deploy
steps, as named in the Q67 decision record. Polling stays the
fallback until then, and no live update has passed through this
handler.
