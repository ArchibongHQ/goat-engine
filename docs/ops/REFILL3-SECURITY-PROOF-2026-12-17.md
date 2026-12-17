# Refill 3 security proof, 17 Dec 2026

Claimed after PR #579, outside the running board, onboarding,
conversion, dashboard and next-queue slices: ref 125 Q47, plus
regression pins for ref 134 Q56 and ref 124 Q46. Those two landed
in PR #581 while this slice was building, with the same escaping
and CSP shape, so the duplicate code was dropped at merge and
only the tests and the Q47 pin remain. Strict counts do not move. DONE 34, BUILT 219,
BLOCKED 20, total 273. Localhost proof is BUILT, never DONE.

## What changed

- Q56 (PR #581, pinned here): the public app sends a Content-Security-Policy on every
  response, with the header set it already had. External scripts,
  objects, frames and form targets are locked to this origin or
  none. The page is still one inline file with onclick handlers, so
  script and style keep unsafe-inline for now. That limit is named
  in the code. Extract the inline page to nonce or hashed assets
  before deploy, then drop it. HSTS stays production only.
- Q46 (PR #581, pinned here): Code Hub entries and dashboard slip codes are user or board
  data. They reached innerHTML unescaped, and a code was copied by
  interpolating it into an onclick handler. Both now escape first
  and use data attributes with one delegated click handler. Tier,
  category and reward names escape too.
- Q47: auth and money routes now reject unknown fields outright
  with 422 unknown_fields: register, login, payments checkout and
  billing checkout. A smuggled tier, role, amount or entitlement
  field makes no account and no checkout. Tests also pin that
  write routes do not answer reads and unknown API paths return a
  plain 404. The method part already held; the field fence is new.
- Q56 client scan: the shipped page carries no secret-shaped
  strings. The test checks the common shapes on every run.

## Proof

`node --test --test-concurrency=2 app/public-app/test/refill3-security.test.mjs`
passes 4 of 4. The two new-behaviour tests failed before the change
and pass after it.

## Still gated

Deploy and edge headers, source maps to the error tracker only,
dropping unsafe-inline, and any live subscriber proof. No spend,
no secret, no vendor call in this slice.
