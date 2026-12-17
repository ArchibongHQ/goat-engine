# Merge and split slips, 18 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What was missing

CP-09 and CP-10 had no user tool. A user with two or three slips
could not merge them without copying legs by hand and risking a
duplicate game, and a long slip could not be cut into smaller
parts by count or by target odds.

## What now works on localhost

- POST /api/slip/merge takes 2 to 5 supplied slips. A duplicate
  game, market and selection appears once. A conflicting pick on
  the same game and market is skipped and named, with the first
  pick kept. Anything over the 50 leg cap is skipped and named.
  The reply lists every skipped leg with its reason, the source
  codes as supplied, and the merged total odds.
- POST /api/slip/split takes one supplied slip. Count mode makes
  balanced parts in the order supplied, sizes one apart at most.
  Target odds mode fills each part until it reaches the target,
  and a short tail part says target not met instead of pretending.
- Both tools are stateless and public, like the share card. No
  account, nothing stored, no bookmaker call. Legs and odds are
  as supplied and labelled not verified, cleaned through the same
  allowlist as the share card, and unknown fields refuse.
- No booking code is minted, so code stays null on the merged
  slip and on every split part. The home page card runs both
  tools and shows skipped legs and part odds in plain text.

## Exact remaining gates

- Live proof needs the deployed app: both tools open on a surface
  a subscriber can open, run from a phone.
- Parts load as codes only when a live bookmaker route can mint
  and resolve codes. Code to legs resolution is still owed, so
  today the user supplies the legs and checks prices themselves.
- Merged and split slips join conversion only when the adapter
  routes prove out. This slice claims none of it.

## Proof commands

node --test app/public-app/test/merge-split.test.mjs
node --test app/public-app/test/share-card.test.mjs app/public-app/test/bookmaker-coverage.test.mjs app/public-app/test/product-prd-gaps.test.mjs
node app/scripts/check-openapi.mjs
