# Conversion and live scores proof, 17 December 2026 WAT

Scope: Promise 5, 7, 18 and 24, plus Q25, Q26 and the Q09 claims
policy ledger. Strict count stays 34 done, 219 built, 20 blocked of
273. Nothing in this slice moves an item to done. It is built and
tested locally. Live proof still waits on the gates named below.

## What was built

- Promise 5, conversion spike offline. `app/conversion/src/spike.js`
  holds one synthetic pair fixture per direction from SportyBet to
  Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Each
  fixture carries an exact market, an equivalent market, a market
  with no equivalent and a market with no mapping. The replay runs
  through the real conversion service and asserts the converted count
  and each skipped reason. Fixtures are labelled synthetic. They
  prove mapping and skip logic only, not a live route. No code is
  minted and no bookmaker is called.
- Promise 18, multi-book fan-out job. One request fans out to many
  bookmakers as a pollable job with progress, partial directions
  visible while it runs, a per-target time budget, one quota charge
  for the whole attempt, idempotent retry and an owner-only poll.
  Wired at `POST /api/convert/fan-out/job` and
  `GET /api/convert/fan-out/job?id=`. Betway stays link only and
  SportyBet stays the source row.
- Promise 24, bookmaker wall health. Health comes only from canary
  records with a time: unknown with no canary, stale when the last
  canary is old, degraded on a partial canary, down on a failed
  canary or a kill switch, healthy only on a fresh full canary.
  Wired at `GET /api/bookmakers/wall`. No canary has run locally, so
  every direction reads unknown. Proven wording stays 8 bookies plus
  Betway by link.
- Promise 7, live scores tracking. `app/public-app/live-tracking.mjs`
  tracks slip legs against an injected search provider. With no
  provider wired, a failed provider or no sourced result, the answer
  is unavailable and every leg stays unknown. Wired at
  `POST /api/live-scores/track`. Scores are never invented and a leg
  is never marked won or lost from a score alone.
- Q09, claims policy ledger. `ClaimsLedger` records every public
  copy check, allowed or refused, on the hash-chained results
  ledger. Publish is bound to the exact checked copy by hash, so
  edited copy needs a fresh check.
- Q25 and Q26, rail evidence gate. The second rail now needs written
  pre-qualification on its gambling-adjacent stance on record, not
  just an opened account. The crypto rail needs written terms naming
  webhook scheme, minimums, coins and refund path, not a bare flag.
  Routing reports the order it tried and every decision is audit
  logged. Note the numbering clash: Q25 in the checklist is the
  second rail, while Q25 in the money-data file is chargeback logic.
  Both are kept and named where they live.

## Proof

Affected suites, 2 workers, 54 tests, all pass: conversion,
conversion spike, public-app conversion-live, product PRD gaps,
liveproof Q01 to Q44, money-data. Localhost proof on the merged
build is recorded in the pull request.

## Blockers that stay

- Live bookmaker routes: counsel and bookmaker terms clearance, then
  saved real codes per pair before any route joins the proven count.
- Live scores: a wired AI search provider with sourced results. It
  is not a licensed feed and the copy says so.
- Q25: second rail pre-qualified in writing and account opened.
- Q26: name chosen, then written crypto terms.
- Q09: first public number only with the scored sample and
  counsel-checked copy.
