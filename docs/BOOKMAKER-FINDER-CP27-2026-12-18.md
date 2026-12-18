# Bookmaker finder and help guides, CP-27, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
slice moves no count. Localhost proof stays BUILT.

## What shipped locally

`GET /bookmakers/finder`, `GET /api/bookmakers/finder` and
`POST /api/bookmakers/finder` in the public app, plus a finder card
on the home page. The reader filters the listed bookmakers by USSD,
minimum stake, app and licence. Withdrawal and customer care guides
come back with every result and sit in full on the finder page.

Facts are as supplied by the reader. Each profile names a listed
bookmaker and carries an https source and a checked date for every
fact it claims. A claimed fact with no source, no date, a source
that is not https, or a future date refuses the whole pack. A
bookmaker the product does not list also refuses, and names the
listed bookmakers.

Every listed bookmaker comes back in one of two lists. Matched
bookmakers carry their facts with the source and checked date.
Excluded bookmakers carry the reason for each filter they failed.
An unknown fact never passes a filter: a bookmaker with no supplied
USSD fact is left out of a USSD filter as `ussd_unknown`, not waved
through and not dropped in silence.

The guides give steps a reader can act on without any invented
contact. Withdrawal: open the official app or site yourself, match
the account names, read limits, fees and bonus rules before
confirming, keep the reference, and never share a password or a
one-time code. Customer care: use the help page inside the official
app or site, state the problem with dates in WAT and references,
keep screenshots, ask for a case reference and a reply time, then
escalate in the same thread and check the licence complaints route.

## Honest limits

No USSD code, minimum stake, app claim or licence is verified here
today, and the finder page says so for every listed bookmaker.
Nothing is fetched from a bookmaker and nothing is stored. The
filter and the guides work now; a dated fact pack checked against
each bookmaker official site, refreshed on a schedule, and live
proof are still owed. Until then this is a finder over supplied
facts, not a verified directory.

## Tests

`app/public-app/test/bookmaker-finder-cp27.test.mjs`: all four
filters together, excluded reasons named, unknown facts excluded
with unknown reasons, no filter listing all 8 with facts unknown,
guides present with no invented phone or email, a claimed fact
without source or date refusing, unknown and duplicate bookmaker,
bad stake and bad USSD refusing, routes, page and guest rate bucket.
