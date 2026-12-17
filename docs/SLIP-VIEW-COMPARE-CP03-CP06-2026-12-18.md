# View a slip and compare odds, 18 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What was missing

CP-03 had no standalone viewer. A user could not read a slip back
in plain text with kick off times and game status. CP-06 had no
side by side odds proof either. A conversion result did not show
source odds, target odds and the difference in one place.

## What now works on localhost

- POST /api/slip/view takes a supplied slip and returns readable
  lines: code and bookmaker as supplied, each game with market,
  selection and odds, kick off in Nigerian time (WAT) and status,
  then total odds. A leg with no kick off or status says not
  supplied. Nothing is guessed to fill the gap.
- Kick off must parse as a date and status must be one of
  scheduled, live, finished, postponed or cancelled. Free text
  cannot ride in through either field, and unknown fields refuse.
- POST /api/slip/compare-odds takes a source slip and a target
  slip. Legs match on game, market and selection. Each matched
  leg shows source odds, target odds, the difference and which
  side is better. Totals cover matched legs only, so a leg
  missing on one side cannot bend the comparison. Unmatched legs
  are named on their own side. The reply also shows the return
  on 1,000 naira at both prices.
- Both tools are stateless and public, like the share card. No
  account, nothing stored, no bookmaker call. Legs and odds are
  as supplied and labelled not verified, cleaned through the same
  allowlist as the share card.
- The four no-account slip tools (view, compare, merge, split)
  now sit in the guest rate bucket with the share card, 30 a
  minute, instead of the general write bucket.
- No booking code is minted, so code stays null on the compare
  reply. The home page card runs both tools and shows the lines
  in plain text.

## Exact remaining gates

- Live proof needs the deployed app: both tools open on a surface
  a subscriber can open, run from a phone.
- Viewing by code alone needs code to legs resolution from a live
  bookmaker route. Today the user supplies the legs, and kick off
  and status are only as good as what they paste.
- Compared prices are as supplied, not read from either
  bookmaker. Live prices join only when the adapter routes prove
  out. This slice claims none of it.

## Proof commands

node --test app/public-app/test/view-compare.test.mjs
node --test app/public-app/test/merge-split.test.mjs app/public-app/test/share-card.test.mjs app/public-app/test/rate-limits-cp39.test.mjs app/public-app/test/product-prd-gaps.test.mjs
node app/scripts/check-openapi.mjs
