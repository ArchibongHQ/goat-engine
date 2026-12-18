# Pair fixture pack (CP-33), 18 December 2026

Built locally in `app/conversion/fixtures/pair-fixtures.json` with
the loader, validator and exact replay in
`app/conversion/src/pair-fixtures.js`. This is built evidence
only. No live bookmaker route is proven, and no count moves on
the strict ledger.

## What landed

- A saved fixture pack on disk: one slip shape per direction for
  the six spike targets, each with an exact market, an equivalent
  market, a market with no equivalent and a market with no
  mapping, so converted and skipped legs are both pinned.
- A strict validator. It refuses a duplicate pair or direction, a
  leg count outside 1 to 50, an expectation whose converted
  count, status and skipped list disagree with the legs, an
  unknown skipped flag, and any fixture carrying a credentials,
  password, session or code key.
- An exact replay through the real conversion service. Status,
  converted count, the full skipped set with reasons and a null
  code must all match the fixture. A mismatch lands on that pair
  in the report, never hidden behind the pairs that passed.
- The pack runs inside the conversion test suite, so the local
  CI gate replays it before any merge. A bad pack edit breaks
  the suite instead of quietly weakening the proof.

## Why provenance is synthetic only

AT-CP-33 asks for saved real codes per pair. Real codes stay
gated on counsel and bookmaker terms, and the local stub never
mints a code. The validator therefore refuses a saved-real
provenance claim outright. Accepting one now would let a local
stub pose as a proven route. Proven wording stays 8 bookies
plus Betway by link.

## Still owed

- Saved real codes per pair, captured after the terms gate
  clears, replayed against a live gated adapter.
- Route growth past the six spike directions, each new route
  joining the pack before it joins any proven count.
- Live proof for CP-01 parity per pair. This pack proves the
  mapping and skip logic offline, nothing more.

## Tests

`app/conversion/test/pair-fixtures-cp33.test.js` covers pack
load and direction coverage against the spike targets, exact
replay, refusal of saved-real provenance, duplicates, credential
keys and inconsistent expectations, and per pair mismatch
reporting.
