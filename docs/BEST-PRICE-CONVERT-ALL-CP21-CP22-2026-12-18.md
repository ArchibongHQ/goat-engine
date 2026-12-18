# Best price and convert to all, CP-21 and CP-22, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

## Why this gap

Every P0 parity item with no owner had landed or sat with another
owner. CP-08 and CP-13 stayed blocked and untouched. CP-21 and
CP-22 were the next missing pair, and they share one run: rank the
same slip at every eligible bookmaker, best price first.

## What shipped locally

`POST /api/slip/best-price` in the public app. The user supplies
one slip and one quote per bookmaker for the same legs. Eligible
quotes rank by total odds, highest first, equal totals keep the
order supplied. The best price is named with the return per 1,000
staked and the difference against the source slip total.

Convert to all accounting runs in the same call. Every eligible
bookmaker ends up ranked, failed with a reason, or named as not
quoted. A quote missing a leg names the missing legs. A quote with
an extra leg, a duplicate bookmaker, an unknown bookmaker, the
source bookmaker as target, or Betway as target each fail with
their own reason. Nothing is dropped in silence.

Eligible targets come from the same bookmaker wall the coverage
page and fan out use, minus the source bookmaker and Betway,
which stays by link. Legs and prices pass the share card
allowlist, so account data cannot ride inside free text. The route
sits in the guest rate bucket with the other slip tools, and the
home page card runs it.

## Honest limits

Built locally and tested on localhost only. No live price is read
here, so a ranking is only as good as the quotes supplied, and the
result says so. No booking code is minted, so CP-22 codes out for
every bookmaker still wait on live routes and pair fixtures.
Live prices, live proof and route growth stay owed. Strict beta
counts do not move on a local build: 34 DONE proven, 219 BUILT
awaiting live proof, 20 BLOCKED gated.

## Tests

`app/public-app/test/best-price-cp21-cp22.test.mjs`: ranking with
best price and return per 1,000, full eligible accounting with
failures and not quoted named, extra legs and source quote named,
refusals, route and rate bucket.
