# Chat tiers

Pure JS ESM, deterministic, no dependencies. No I/O, no timers, no
network, no LLM call. Time enters only through an injected clock or
explicit millisecond timestamps.

## Policy

| Tier | Chat | Analyse / convert / book | Support |
| --- | --- | --- | --- |
| Free Trial | none (next day 3 odds code once, visible 24 hours) | no / no / no | none |
| JJC | 60 second delay | yes / yes (1/day) / no | instant acknowledgement, reply within 24 hours |
| Ọbọñg Owo | 10 second delay | yes / yes / yes | instant acknowledgement, reply within 4 hours |
| Òdógwú | instant | yes / yes / yes | instant |

Support windows are separate from chat delay. Tier names are accepted
in any case, with spaces, underscores or hyphens, with or without
diacritics (`Ọbọñg Owo`, `obong_owo` and `OBONG-OWO` are one tier).
Unknown tiers and actions throw, they never fall back to a default.

## Use

```js
import { createChatQueue } from './index.js';

const queue = createChatQueue({ now: () => Date.now() });

const result = queue.enqueue({
  id: requestId,
  tier: user.tier,
  action: 'chat', // or 'analyse', 'convert', 'book'
  subscription: user.subscription, // snapshot, checked before any LLM call
  payload: { message },
});
// result.status: 'ready' | 'queued' | 'rejected'
// result.releaseAtMs / result.waitMs say when a queued request may run.

// Poll, or schedule a wake-up at queue.nextReleaseAtMs():
for (const entry of queue.drainReady()) {
  // Billing was verified at enqueue and the tier delay has elapsed.
  // Only now may the request reach the LLM.
}
```

Also exported: `TIERS`, `normalizeTier`, `getTierPolicy`, `canPerform`,
`enforceDelay` (pure one-request delay decision) and `supportDeadline`.

## Billing-before-LLM stub

`checkBillingBeforeLlm` is a stub. It reads only the subscription
snapshot passed in (`{ tier, status, expiresAtMs }`), fails closed on
anything unverified, inactive, expired or tier-mismatched, and never
talks to a payment provider or a model. The queue runs it at enqueue
time, so an unpaid request is rejected before it can be queued.
Inject `checkBilling` into `createChatQueue` to swap in the real
lookup when payments wire up; keep the `{ allowed, reason }` shape.

## Notes

- The queue is in-memory and single-process. Persisting it, or
  re-checking billing at drain time for long delays, is wiring work
  outside this slice.
- A clock that steps backwards is clamped, so it can never release a
  request early.
- Duplicate pending ids are rejected. Omitted ids get deterministic
  `chat-1`, `chat-2`, ... ids.

## Tests

```sh
node --test index.test.js
```
