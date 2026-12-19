# Best price shadow comparison, 19 December 2026 WAT

Status: merged into main as shadow only, by owner decision on
19 December 2026 WAT, over a red infrastructure gate check that
failed with no runner assigned and no failed step. Not wired to any
route, and no public claim is allowed yet. Every result carries
`shadow: true`, `pickChanges: 0`, `affectsSelection: false` and
`claimAllowed: false`. It changes no pick.

## What this is

Before a slip is booked, the same leg often pays a different price
at another book. This feature compares that price across eight
books: SportyBet, BetKing, Bet9ja, MSport, Football.com, Bangbet,
Betway and betPawa. It runs in shadow first. Shadow means it records
and shows the comparison, tagged `shadow`, with `pickChanges: 0`.
Selection, slip building and booking never read it.

The code is one isolated module,
`app/best-price-shadow/best-price-shadow.mjs`. It touches no adapter
file and fetches nothing. Adapters hand it snapshots they already
hold, so adapter work in flight cannot conflict with it. The older
bundle based table in `app/public-app/best-price.mjs` stays as it is.
This module adds the parts that table does not have: exact identity,
the eight named books, reprice handling, a bonus value hook and the
proof gate.

## Exact identity, or the quote is refused

A quote only counts when it is the same bet, not a similar one:

- Fixture: home, away and kickoff minute must match. When the leg
  carries a Sportradar event id, the quote must carry the same id.
  A quote with no id against a leg with an id is refused, because
  name matching alone is not exact.
- Market: market name plus specifier plus outcome must all match,
  word for word after case and spacing are normalised. The
  specifier is the line, for example `total=2.5`. An empty specifier
  means the market truly has no line, and it must still match.
- A market id on its own is never identity. It may ride along for
  adapter debugging. It is never used to match, because ids differ
  per book and lines move under the same id.

Refused quotes come back in `rejected` with a reason such as
`fixture_mismatch`, `market_mismatch` or `book_not_in_scope`.
Nothing is substituted silently. An equivalent market is a
conversion decision for the adapter contract, not for this module.

## Stale, suspended, kicked off and repriced

- Every price carries `capturedAt`, `ageSeconds` and `stale`. A
  price older than 15 minutes is stale. It is shown, labelled, and
  it can never be the best price.
- A capture time more than 5 minutes in the future is refused. A
  clock that wrong cannot be trusted as fresh.
- Suspended or closed markets are shown with their status and
  never win. Once kickoff passes, no price on the leg wins.
- A quote may carry `previousOdds`. When it differs, the price is
  flagged `repriced` with a direction, up or down.
- `diffSnapshots` compares two snapshots of one leg and reports
  `new`, `repriced`, `stale`, `status` and `dropped` changes. A
  reprice, a drop or a status change sets `needsReconfirm`. The
  caller shows what moved and asks again. It never rebooks a
  changed slip on its own.

## Bonus value hook

A bonus can make a lower raw price worth more, but only under its
terms. So bonus value never folds into the headline best price:

- A quote may carry `bonus: { type, boostPct, termsRef, minLegs }`.
  With a boost figure, `effectiveOdds` applies the boost to profit
  only and is flagged `bonusDependent`.
- A caller may inject a `bonusValuer` for richer terms. Its result
  is validated, and if it throws, the raw price stands and the note
  says bonus value is unavailable.
- The row reports `bestOdds` and `bestBooks` from raw prices, and
  `bestEffectiveOdds` and `bestEffectiveBook` apart. The UI must
  show the terms reference beside any effective price.

## API contract

Pure function, no network, no storage:

```js
import { compareShadowPrices, diffSnapshots, evaluateProofGate }
  from '../best-price-shadow/best-price-shadow.mjs';

compareShadowPrices({ legs }, { nowMs, bonusValuer })
```

Each leg: `{ fixture, market, pickOdds?, quotes }`. Each quote:
`{ book, fixture, market, odds, previousOdds?, capturedAt, status?,
bonus? }`. At most 50 legs, at most one quote per book per leg,
unknown fields refused whole. Odds must be over 1 and at most 1000.

A future HTTP route, when wiring is approved, should be a thin
wrapper: `POST /api/best-price/shadow` with the same body, the same
response, rate limited like the other public tools, and no book
fetching inside the request. Wiring is out of scope for this slice.

Response shape, trimmed:

```json
{
  "ok": true, "shadow": true, "mode": "shadow", "pickChanges": 0,
  "affectsSelection": false, "claimAllowed": false,
  "generatedAt": "2026-12-19T12:00:00.000Z", "staleAfterMinutes": 15,
  "books": [{ "id": "betking", "name": "BetKing", "route": "code",
              "routeProof": "unproven" }],
  "rows": [{
    "fixture": { "eventId": "sr:match:123", "home": "Arsenal",
                 "away": "Chelsea", "kickoffAt": "..." },
    "market": { "name": "Over/Under", "specifier": "total=2.5",
                "outcome": "Over" },
    "pickOdds": 1.9, "bestOdds": 1.98, "bestBooks": ["betking"],
    "gainVsPickPct": 4.21,
    "prices": [{ "book": "betking", "odds": 1.98, "best": true,
                 "stale": false, "capturedAt": "...",
                 "ageSeconds": 120, "eligible": true }],
    "rejected": [{ "book": "msport", "reason": "market_mismatch" }],
    "coverage": { "quoted": 3, "ofBooks": 8,
                  "missingBooks": ["msport"], "eligibleBooks": 3 }
  }],
  "coverage": { "sampleLegs": 1, "legsWithBestPrice": 1,
                "bookCoveragePct": { "betking": 100 } },
  "label": "Shadow comparison only. ..."
}
```

## UI contract

- Show the shadow label and the capture time beside every price.
  A price with no visible time must not render.
- Best price gets one clear mark. Stale, suspended and kicked off
  prices stay visible, greyed, with the reason in words.
- Missing books read as no price captured, never as zero or an
  estimate. Coverage reads as quoted books out of eight.
- Betway is link only. Its row offers a link, never a code action.
  Books with `routeProof: "unproven"` offer no booking action at
  all in shadow.
- Effective bonus prices render apart from raw prices, with the
  terms reference. Never sort the table by effective price alone.
- All names are plain text. The UI escapes them like any other
  adapter supplied string.

## Proof gate before any claim

`evaluateProofGate` keeps `claimAllowed: false` until both hold:

1. Adapter proof: every one of the eight books passes 20 of 20
   exact legs, both directions, exact fixture, market, specifier
   and outcome on reload, no extra legs, code or link loads logged
   out. That is the roadmap proof bar, applied per book.
2. Coverage proof: a real sample of at least 20 legs where every
   book quoted at least once, with `bookCoveragePct` reported from
   that sample, not from fixtures in a test.

Until then the honest wording stays as recorded: 8 conversion
bookies plus Betway by link, and this comparison is shadow only.
Synthetic test quotes prove matching and refusal logic. They prove
no live route and no real coverage.

## Security notes

No credentials, no login, no stake, no fetching, no storage. Input
is bounded and unknown fields are refused, so a caller cannot smuggle
extra data into a row. Adapter error text never reaches the output.
Reasons are fixed codes. The bonus valuer is caller code, isolated
so its failure cannot break the comparison or move a pick.

## Proof in this slice

`node --test app/best-price-shadow/test/best-price-shadow.test.mjs`
covers the eight books, exact identity refusals, stale and
suspended handling, kickoff, reprice and snapshot diff, the bonus
hook, coverage counting, the claim gate and input immutability.
Live proof still waits on adapter snapshots from real routes and
the 20 of 20 proof per book.
