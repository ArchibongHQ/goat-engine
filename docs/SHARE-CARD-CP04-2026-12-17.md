# Shareable slip image (CP-04), 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What now works on localhost

- The home page carries a Share card form under guest conversion.
  One tap on Make share card sends the title, bookmaker, code and
  legs to `POST /api/share-card` and gets a PNG back. Where the
  browser supports file sharing, the card opens the share sheet,
  so WhatsApp is one more tap. Where it does not, the PNG
  downloads and a preview shows on the page.
- The PNG is 1080 pixels wide, black with sky blue and white, and
  carries the code, every game with its market, selection and
  odds, and the total odds. The total is computed from the legs.
  A supplied total that disagrees is refused, so the card cannot
  state a total its own legs do not support.
- No account is needed and nothing is stored. The card is built
  from an allowlist only. Smuggled fields are refused, account
  data inside free text is stripped, and no bookmaker is called.

## Honest labels

- The code and odds are as supplied by the user. The card says
  they are not verified here and tells the reader to check the
  odds on the bookmaker before placing. No code is minted. With
  no code supplied, the card says so instead of inventing one.
- The footer carries analysis only, picks can lose, and 18+. No
  testimonial, result or proof claim is added to the card.

## Exact remaining gates

- Live proof needs the deployed app and a phone check of the
  share sheet into WhatsApp. Localhost proof is the PNG bytes,
  the route, and the page wiring.
- A pasted booking code still cannot be resolved to legs offline,
  the same gate as CP-01 and CP-02. Until then the user supplies
  the legs and odds, and the card labels them as supplied.
- Public rate limits replace the local seam at deploy (CP-39).
  The route is already bounded: 20 legs at most, short text
  fields, and the shared 64 KB body cap.

## Proof commands

node --test app/public-app/test/share-card.test.mjs
node --test app/public-app/test/guest-conversion.test.mjs
