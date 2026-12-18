# Margin transparency, CP-26, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

## What shipped locally

`POST /api/research/margin` in the public app. The reader supplies
one market priced at listed bookmakers, every outcome priced at
each one. The pack comes back ranked cheapest margin first. Each
quote shows its overround, its margin percent, what the margin
costs per 1,000 naira staked across the market, the return left
from that 1,000 naira, and fair probability and fair odds for
every outcome. The extra cost against the cheapest quote is named
per quote. The method and the source ride in every result, and
the plain lines read as a data story that can be published as is.

The method, in plain words: add 1 divided by the odds for every
outcome. That total is the overround. The share kept back on a
balanced book is 1 minus 1 divided by the overround, and that
share of 1,000 naira is the cost. Fair odds take the margin out,
so a fair price is longer than the book price.

Every bookmaker must price the same selections. A quote with a
missing or extra selection refuses the whole pack, because
margins on different selection sets are not like for like. A
bookmaker the product does not list also refuses, and names the
listed bookmakers.

## Honest limits

Prices are as supplied by the reader. Nothing is fetched from a
bookmaker, nothing is verified here, and a wrong price gives a
wrong margin. The result says so on every pack. Nothing is
stored and no bookmaker is called.

Built locally and tested on localhost only. A live price feed,
dated price snapshots with a named source per quote, and live
proof are still owed. Until then this is a calculator with a
publishable story shape, not a published price record.

## Tests

`app/public-app/test/margin-transparency-cp26.test.mjs`: ranking
cheapest first, cost and return per 1,000 naira adding back to
1,000, fair probabilities adding to 1, fair odds longer than the
book price, a two way market at 1.91 both sides costing 45 naira
per 1,000, unknown bookmaker, duplicate bookmaker, one outcome,
selection mismatch, bad odds and duplicate selection all
refusing, route and rate bucket.
