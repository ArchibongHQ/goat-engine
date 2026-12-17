# Live tracking alerts (CP-11), 18 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## Why this gap next

CP-05 landed in PR #626. CP-13 and the A11 ops slice are in flight
with other owners, and PR #616 stays blocked and untouched. CP-11
was the next P0 gap with no owner. One-shot slip tracking already
existed, but a user could not watch a slip and get told when
something changed. That is the whole point of tracking.

## What now works on localhost

- A signed-in user watches 1 to 50 supplied legs, with Telegram,
  WhatsApp or both as channels. Ten active watches per user. The
  same legs and channels twice return the same watch instead of a
  duplicate. A pasted code can ride along as a label. It is not
  resolved to legs, and the reply says so.
- Each poll runs the same sourced tracking as before and diffs the
  new snapshot against the last one. Alerts fire once per change:
  kick-off seen, first sourced score, goal, score correction, leg
  cut, leg landed, stale score and full time. Polling the same
  score again raises nothing. An older score that arrives late is
  ignored, so a match never rewinds.
- Cut and landed are called only where the score settles it for
  good: goal totals past the line and both teams scored. A 1x2 leg
  is never called before full time, and no alert settles a slip.
  Settlement stays with the scored record.
- Every alert carries its source link and the time the score was
  seen. Scores still come from AI search, not a licensed feed, and
  the label says so.
- Delivery is honest. With no sender wired, each channel records
  not sent, with the reason. When a sender is injected, success,
  refusal and failure are recorded per channel. Nothing claims a
  message went out that did not.
- Routes: POST /api/live-scores/watch, GET /api/live-scores/watches,
  POST /api/live-scores/unwatch and POST /api/live-scores/poll.
  All need auth. A user only ever sees their own watches.

## Exact remaining gates

- No live score provider is wired in the server yet, so a real
  poll today answers unavailable and guesses nothing. Wiring the
  AI search provider is the next step, then a licensed feed when
  one is bought.
- No Telegram or WhatsApp sender is wired to these alerts yet.
  The sender seam is tested with a fake. Live proof needs the
  deployed bot, its token through Secure Vault, and a real chat
  check on both channels.
- A pasted code still cannot be resolved to legs offline. That
  needs the live, counsel-cleared bookmaker adapters, the same
  gate as CP-01.
- Polling is user driven. A background poller that pushes alerts
  without the user asking is owed with the sender wiring.

## Proof commands

node --test app/public-app/test/tracking-alerts-cp11.test.mjs
node --test app/public-app/test/conversion-live.test.mjs app/public-app/test/product-prd-gaps.test.mjs
