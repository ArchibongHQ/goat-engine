# Rate limits (CP-39), 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## Why this gap next

Guest conversion (CP-02) and the share card (CP-04) both named the
same missing seam: public rate limits at deploy, under CP-39. Both
routes now sit behind the limiter, along with the other writes a
stranger can hammer. Cancellation records stay in the queue. They
are a support follow-on with no CP number, and cancellation itself
is support-chat only, so nothing about that wall changes here.

## What now works on localhost

- Every API write runs through one gate in the public app server,
  before any handler or body read. Policies by route group, each a
  fixed one-minute window: auth 30, guest work 30, chat 600, support
  20, money routes 30, every other API write 180. Chat sits high
  on purpose: tier quota is the product cap, and the limiter is
  only a burst brake above a full day of quota spent in a minute.
- The count is per caller on three dimensions at once: socket
  address, signed-in account when a session is presented, and API
  key when one is sent. A request denied on one dimension spends
  nothing on the others.
- Over the limit gets 429 with `Retry-After` and a plain note.
  Allowed writes carry `RateLimit-Limit`, `RateLimit-Remaining` and
  `RateLimit-Reset`, so a client can slow down before it is stopped.
- No raw address, account id or key is stored. Bucket keys are
  hashes. Forwarded headers are not trusted, so a caller cannot
  mint a fresh identity by setting one.
- A policy the limiter cannot read, or a bucket map full of live
  buckets, denies instead of waving traffic through. Memory stays
  bounded: expired buckets are pruned, live counts are never
  forgotten to make room.

## What is deliberately not limited

- Provider webhooks. They are signature checked in their handlers,
  and a counter must never drop a payment event.
- Plain reads. The board, tiers and pages are the public shop
  window. The guest daily cap and tier quotas still apply on top of
  these limits; they answer a different question.

## Exact remaining gates

- The counter is local memory. At deploy it swaps for the edge or
  Upstash counter behind the same policy table, and trusted edge
  identity replaces the socket address seam. Upstash already has a
  fail-closed rate limit client in the vendor layer, unproven live.
- CP-39 is wider than this slice. Bot challenge on signup still
  needs a provider decision and a live surface. Keys hashed at
  rest, webhook signatures and the no-bookmaker-passwords rule
  stand in their own slices with their own proof.
- Live proof needs the deployed app: a real caller stopped at the
  limit, then let through after the window, on a surface a
  subscriber can open.

## Proof commands

node --test app/public-app/test/rate-limits-cp39.test.mjs
node --test app/public-app/test/guest-conversion.test.mjs app/public-app/test/share-card.test.mjs
