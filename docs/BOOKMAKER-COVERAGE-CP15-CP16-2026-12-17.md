# Supported bookmakers and market coverage, 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What was missing

CP-15 and CP-16 had no user surface. The bookmaker wall named the
routes and said health was unknown, but nothing told a user what
each route can do, or which markets carry over and which stay
behind. A user could read the proven wording and still guess that
every market converts everywhere. It does not.

## What now works on localhost

- GET /bookmakers and GET /api/bookmakers/coverage list all 8
  routes with convert, book, view and track flags. The flags
  follow the wiring. SportyBet is the source, and board slips
  book and view there. The six adapter targets read local-shape
  for convert, with book, view and track false, because no code
  is minted and no live bookmaker call runs. Betway is by link.
- Markets that carry come from the same mapping table the
  conversion service uses, so the list cannot drift from the
  service. Today that is 1x2 only. Over-under, BTTS, double
  chance, draw no bet, Asian handicap, corners, cards, team
  goals and half goals stay behind, named per route.
- The count stays honest. Listed is 8, live proven routes is 0,
  and the label keeps the proven wording: 8 bookies plus Betway
  by link. Nothing here claims 19 or 61.
- The guest conversion card on the home page links to the list,
  so a guest sees the limits before spending the free run.
- Both routes are public and read only. They carry no user data,
  store nothing and make no bookmaker call. Routes sit in the
  OpenAPI table.

## Exact remaining gates

- Live proof needs the deployed app: the list open on a surface
  a subscriber can open, flags still matching the live routes.
- A flag flips only when its route proves it. Book, view and
  track need live adapters and pair fixtures per route. Market
  carry grows one mapping row and one pair test at a time.
- Route growth to 19, then 61, stays behind counsel clearance
  and the adapter work. This slice claims none of it.

## Proof commands

node --test app/public-app/test/bookmaker-coverage.test.mjs
node --test app/public-app/test/guest-conversion.test.mjs app/public-app/test/product-prd-gaps.test.mjs
node app/scripts/check-openapi.mjs
