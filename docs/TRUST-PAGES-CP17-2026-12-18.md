# Responsible play and trust pages, 18 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What was missing

CP-17 was partial. The legal drafts sat in app/legal with no public
page serving them. A visitor could not read the terms, privacy,
refund or cancel rules, and the responsible play signpost lived
only inside account settings.

## What now works on localhost

- GET /trust lists every trust page. Home nav links to it, and the
  trust page links each page, so every rule is two taps from home.
- GET /responsible-play carries the 18+ rule, warning signs, pause
  and self-exclusion, and the help signpost.
- GET /terms, /privacy and /refunds carry the decided rules in
  plain words. Cancel keeps its own page at /cancel and the refund
  page links to it.
- Every page says the legal text is draft and a lawyer reviews it
  before live money. Company name, registration number and support
  address join only once verified.
- No help line number is printed. The draft policy allows verified
  contacts only and none is verified today, so the page says that
  plainly and points to pause, self-exclusion and support chat
  instead of printing a number that might be wrong.
- GET /api/trust returns the same list as data, with the age gate,
  draft status and help line status. Pages are public, static and
  store nothing.

## Exact remaining gates

- Live proof needs the deployed app: pages open on a surface a
  subscriber can open, checked from a phone.
- A verified help line contact, Nigerian first, replaces the
  no-number note once one is checked.
- Lawyer review of the draft text before live money, then the
  verified company details join each page.

## Proof commands

node --test app/public-app/test/trust-pages-cp17.test.mjs
node app/scripts/check-openapi.mjs
