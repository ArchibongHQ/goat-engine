# Defter brand kit (Q91)

Owner: Peter Archibong (ArchibongHQ)
Status: built locally, 17 Dec 2026. Publishing the kit on a live site
waits on the domain and deploy. Trademark filing stays gated (Q115).

## Name and taglines

- Name: Defter. Wordmark: lowercase defter with a sky blue period.
- Short tagline, for bot profiles and social cards where the long line
  truncates: "Honest football analysis, every fixture."
- Long line, for the home hero: "Analyze. Convert. Book. Minus the stress."
- One-sentence definition: Defter is a football analysis service to help
  Nigerian punters who bet on daily fixtures pick the market the match
  story supports, with a scored public record and slip code conversion
  between bookmakers.

## Mark and colour

The decisive D, logo pack v1.2. Black #000000 is the mark and wordmark.
Sky Blue #2E96FF appears once, small: the dot and the period. White
#FFFFFF is the light ground. Descriptor Grey #5B6B7A is for the
TECHNOLOGIES descriptor only, never the mark. Flat colour only, no
gradient. Keep clear space of twice the dot diameter on every side.
Symbol alone minimum 16px on screen.

## Assets in this repo

- Favicon: `app/web-home/favicon.svg` (decisive D app icon).
- Social card image: `app/web-home/og.svg`, 1200 by 630, black ground,
  wordmark, short tagline, 18+ line. No performance number on the card.
  Public numbers follow `docs/claims-policy.md`.
- Full logo pack (icon, horizontal, mono, app icon, favicon PNG and ICO)
  lives outside the repo in the final logo pack, version 1.2.

## Bot identity

- Display name: Defter.
- Description: "Daily football analysis and slip code conversion. No
  pick is a guaranteed win. 18+."
- Avatar: decisive D app icon, black ground, sky blue dot.
- Commands: /today, /convert, /help, /support. Each command answers in
  plain words and names the next step. No command promises a result.

## Voice

Plain, calm, numeric. Say what is known, what is not, and what it
costs. Short sentences. A number always carries its date and sample.

## Never-say list

Never in copy, cards, bot text or support macros: guaranteed, sure
odds, banker, fixed match, risk free, 100% win, cannot lose,
guaranteed win, sure win, free money, profit guaranteed, no risk,
insider tip, vip tip. Enforced by `scanCopy` in
`app/qqueue/ux-eng-legal/src/brand.mjs`. The word profit is never a
claim, at any sample size (claims policy). Conversion wording: SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven. That wording stays until more routes pass pair fixtures.
