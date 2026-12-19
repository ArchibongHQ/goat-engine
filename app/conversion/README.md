# Conversion adapter framework (local stub)

Phase 1 foundations. No live bookmaker calls, no accounts, no spend,
no subscriber data. Live adapters are a later phase gated on
counsel/ToS clearance.

What is here:

- `src/mapping.js`: versioned equivalent-market mapping table.
  Exact/equivalent markets only, always flagged; a market with no
  equivalent is refused, never silently substituted.
- `src/adapter.js`: adapter registry. Foundations phase accepts
  only `local-stub`, `logged-out` adapters; credentials are refused
  at registration. Stub adapters never fabricate a booking code.
- `src/service.js`: conversion service. Quota charged on **any**
  attempt (complete, partial or failed), charged before the attempt;
  quota-exhausted refusal is the only uncharged path; idempotency
  key prevents double-charge on retry. Legs run sequentially with a
  minimum human-pace delay. Every result is flagged
  (`equivalent-market`, `odds-may-differ`, `market-unavailable`,
  `not-equivalent`, …) and `code` is always `null` in this phase.

- `src/spike.js`: offline conversion spike (Promise 5, 18, 24):
  synthetic pair fixtures with converted and skipped assertions,
  a pollable multi-book fan-out job with one quota charge and a
  per-target time budget, and bookmaker wall health derived only
  from canary records. Synthetic fixtures prove mapping logic, not
  a live route. Proven wording: SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven.

- `src/spike.js` fan-out queue (CP-36) - bounded bulk work. At most
  2 jobs run at once in FIFO order, at most 20 wait, and one user
  holds at most 5 places, so a single account cannot fill the
  backlog. A full queue refuses with `queue-full` before any quota
  moves and leaves the idempotency key unrecorded for a later retry.
  Quota charges when a job leaves the queue, so cancelling a queued
  job costs nothing. Polls carry queue position, progress and a
  `sinceDirection` cursor for partial results. Finished jobs expire
  after 30 minutes, retention is capped at 200, and adapter error
  text never reaches a job view. Queue stats expose counts and
  limits only. The queue is in memory: a restart drops waiting jobs,
  so durable queueing stays with the deploy wiring.

- `src/ops.js` - short-life cache and pair telemetry (CP-37, CP-38).
  Same code inside 30 minutes books once and charges nothing, with
  odds age on the result. Failed results are never cached. Every
  direction attempt logs request id, pair, leg counts, skipped
  reasons, latency and failure class. The pair summary shows success
  rate per route, and three straight failures on one route fire the
  alert callback once per streak. Counts and flags only, no user
  ids, codes or legs in telemetry.

- `src/pair-dashboard.js` - pair-summary dashboard surface (CP-38).
  Turns the telemetry summary into the view an operator reads:
  broken routes first (failure streak at the alert threshold), then
  degraded, healthy and idle, with the success rate per pair
  recomputed from the counts. Only whitelisted count and flag fields
  survive, so no user id, code, leg or secret can ride in, and the
  HTML render escapes every name it prints. The admin route
  `GET /admin/conversion/pairs` (operator, JSON or `?format=html`)
  serves it from injected telemetry and fails closed with a 503 when
  telemetry is unwired or broken. A live alert sink is still owed.

- `src/webhooks.js` - signed outbound webhooks (CP-40). Track and
  settlement events only, signed the same way the auth webhook check
  verifies: HMAC-SHA256 over id, timestamp and payload, secret in the
  `whsec_` form. The event id and body stay the same across retries
  so a receiver can dedupe, and each attempt gets a fresh timestamp
  and signature. Retries back off with jitter, honour a capped
  `Retry-After`, and stop at once on a plain 4xx. The receiver check
  refuses tampered, stale and replayed deliveries by name. Results
  carry no secret, no url and no transport error detail.

- `src/webhook-transport.js` - guarded send transport for the
  dispatcher (CP-40 egress). Https on port 443 only, no credentials
  or fragment, and no private, loopback, link-local, metadata or
  reserved destination, in the URL text or in any DNS answer.
  Redirects are never followed, one deadline covers lookup and send,
  only the four webhook headers may ride, and the reply comes back
  as status plus a numeric `Retry-After` with the body unread.
  Errors are fixed strings with no url or upstream detail. Offline
  proof only: the checked DNS answers are not pinned into the
  socket yet, so live wiring still owes a pinning fetch and a
  rebinding fixture before live delivery is claimed.

- `src/betking-betway.js` - Phase 1 routes (19 Dec 2026 roadmap).
  BetKing creates logged out through an injected transport learned
  from a logged-out capture, then reloads and verifies exact
  fixture, market name, specifier and outcome before handing over
  the code. Dropped legs are named; over 25 percent dropped asks
  first; extra or moved legs withhold the code. Betway load is
  logged out, Betway create is refused because it needs login, and
  the Betway target is a slip link from a captured template only,
  never a fabricated link or code. Synthetic tests prove the logic
  and the 20 of 20 bar. Live proof is still owed: 0 of these routes
  count as proven until a logged-out 20 of 20 exact reload passes
  on the real bookmaker in each direction the route allows.

Design notes: `docs/DESIGN.md`. Tests: `node --test` (zero deps).

- `src/betpawa.js`, `src/sportradar-family.js`,
  `src/phase1-live-transport.js`, `src/betking-betway-transport.js` -
  Phase 1 live-capture adapters (19 Dec 2026). betPawa load and
  create proven logged out (6H5TFRN reload 2 of 2, load 153EKJD
  20 of 20), shadow day still owed. MSport and Bangbet proven
  20 of 20 both directions logged out: MSport created B2TXC8Z,
  Bangbet created M838c5, each reloaded exact event, market,
  specifier and outcome, odds current and outside identity.
  Football.com loads NDMN4P and KSVSS0 exact 2 of 2 repriced
  through the adapter. Its create shape is now wired from the
  full public bundle closure fetched 19 Dec 2026: POST
  /api/ng/orders/share with OperId 8, Platform wap and ClientId
  wap, body selections of eventId, marketId, specifier trimmed
  or null, and outcomeId, reply bizCode 10000 with
  data.shareCode. The live API returned a CloudFront 403 from
  this machine, a hard stop, so no live create was attempted
  and no 20 of 20 exact reload exists. The transport allows
  that one create path for the future proof, but the adapter
  keeps canCreate false and create stays refused and unproven
  until a logged-out live create reloads 20 of 20 exact.
  BetKing RN1VRC and
  Bet9ja 66BCFRL and 66BDRFN browser codes only, exact 2 of 2 in
  the UI, Cloudflare and Akamai block curl, endpoint shapes
  uncaptured, transports refuse, no bypass. Betway create needs
  login, link and load only; load BW8AC9AAC5 exact 8 of 8 through
  the adapter, no public 20 outcome code, so Betway load is not
  20 of 20 proven.
  Honest count, unchanged by the Football.com create shape:
  2 routes proven 20 of 20 both directions (MSport, Bangbet),
  plus betPawa load 20 of 20 pending shadow.
