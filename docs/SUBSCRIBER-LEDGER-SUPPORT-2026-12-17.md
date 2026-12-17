# Subscriber ledger and support thread, 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
slice is offline localhost work, so no count moves. DONE still
means live-proven on a surface a subscriber can open.

## What was missing

Two PRD subscriber items had no working local surface. CP-12, the
bankroll and results ledger, did not exist. CP-18, support that
answers in thread, accepted a report and threw it away. No thread
was stored, no reference could be quoted back, and the user had no
way to add to the same report.

## What now works on localhost

- CP-12: a signed-in user logs a placed code with bookmaker, stake
  in naira and combined odds, then records won, lost or void. The
  summary shows settled count, staked, returned, profit, ROI and
  win rate. Add and settle are idempotent. A settled entry cannot
  flip to another result. The ledger never holds money and never
  places a bet. Results are user-reported, never invented here.
- CP-18: a problem report opens a stored thread with a reference
  like SUP-1A2B3C. The user can list their threads, add messages
  to the same thread, and close or reopen it with the satisfaction
  answer. One user cannot read or reply to another user thread.
- Both surfaces sit in the dashboard and help sections of the app
  page, ride the data export, and are removed on account delete.
- Routes are in the OpenAPI table. Unknown fields are refused on
  the write routes. Identity comes from the session only.

## Exact remaining gates

- CP-12 live proof needs the deployed app with real accounts and
  the database. Nothing here needs a vendor key, a purchase or a
  phone check.
- CP-18 staff replies still need the admin queue to read this same
  store, so a reply lands in the user thread. Until then a thread
  reads pending. It never claims support has answered. Email
  support stays behind the Resend and domain gates named in the
  vendor proof note.

## Proof commands

node --test app/public-app/test/subscriber-ledger-support.test.mjs
node app/scripts/check-openapi.mjs
