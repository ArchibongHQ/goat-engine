# Free guest conversion (CP-02), 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## Why this gap first

The queue held three offline product gaps. Share card is CP-04,
guest conversion is CP-02, and cancellation records are a support
follow-on with no CP number of their own. CP-02 and CP-04 are both
P0. CP-02 ranks first, and a guest who can convert is the top of
the funnel the share card would feed.

## What now works on localhost

- `GET /api/convert/guest` needs no account. It shows the cap
  before any run: 1 free guest conversion a day, used and left
  counts, the Lagos day, and the reset time at Lagos midnight.
- `POST /api/convert/guest` converts one SportyBet slip, given as
  legs, to one target bookmaker. It reuses the real conversion
  service and mapping table. Stub adapters make no live bookmaker
  call and mint no code, so the result is a per-leg report with
  `code: null`, never a fake code. Betway stays link only and is
  refused before the cap moves, with the reason named.
- The home page carries the guest card above the trial preview,
  with the cap line updating after a run. No sign in is asked for.
- The cap holds. Bad input, an unknown bookmaker, a smuggled tier
  field and the link-only target burn nothing. A replay with the
  same idempotency key and slip returns the stored result free.
  The same key with a different slip is refused. A second
  conversion the same day gets 429 with a plain sign-up prompt.
  Two parallel calls from one guest cannot both pass: the slot is
  reserved before the conversion runs.
- The visitor key is a hash of address plus browser string, hashed
  again with the Lagos day before storage. No raw address or
  browser string is kept, rows older than today are pruned on the
  next write, and the cap survives a restart through the local
  store file. Forwarded headers are not trusted, so a caller
  cannot mint a fresh identity by setting one.

## Exact remaining gates

- A pasted booking code still cannot be resolved to legs offline.
  That needs the live, counsel-cleared bookmaker adapters, the
  same gate as CP-01. Until then the guest sends legs, and the
  copy says no code is minted here.
- Live proof needs the deployed app. At deploy the address seam is
  replaced by trusted edge identity plus rate limits (CP-39), and
  the local store file by the database adapter.
- Proven wording stays 8 bookies plus Betway by link.

## Proof commands

node --test app/public-app/test/guest-conversion.test.mjs
node --test app/public-app/test/conversion-live.test.mjs app/public-app/test/product-prd-gaps.test.mjs
