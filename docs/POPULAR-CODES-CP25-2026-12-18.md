# Most loaded codes, CP-25, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
slice moves no item to done. It is built and tested locally only.

## What shipped locally

`POST /api/slip/popular` in the public app. The reader supplies
the popular slips for the day, each with its bookmaker, booking
code, load count and legs, plus an optional date. The list comes
back ranked most loaded first, ready for the morning page. Equal
load counts keep the order supplied, so the ranking never invents
a tie break the source did not give.

Every slip is labelled an other player slip, not a Defter pick,
and the pack label says popularity is not a sign a slip will win.
Each slip carries the CP-23 conversion pack: the supplied source
code on its own bookmaker only, no code minted for any target,
and Betway by link. The plain lines name the rank, bookmaker,
code, load count as supplied, leg count and total odds per slip.

A slip with no load count, a load count of zero, no code, a
bookmaker the product does not list, a duplicate bookmaker and
code pair, or a field outside the allowlist refuses the whole
list, so nothing drops in silence. The list is capped at 20
slips and a load count is capped at 10,000,000.

## Honest limits

Nothing is fetched from a bookmaker popular list. The bookmaker
terms check for that source is still owed, and until it passes
and a fetched list is proven, this is a ranking and conversion
pack over slips a person supplies, not a live morning page fed
by bookmaker lists. Load counts, codes, legs and odds are as
supplied and not verified here. No booking code is minted, so
target entries do not load yet. Nothing is stored and no
bookmaker is called.

Built locally and tested on localhost only. The terms check, a
fetched popular list with a named source and time per slip,
minted target codes and live proof are still owed.

## Tests

`app/public-app/test/popular-codes-cp25.test.mjs`: ranking by
loads with equal loads keeping supplied order, other player
labelling on every slip, load counts marked not verified,
conversion entries carrying the source code only on its own
bookmaker with Betway by link, no safe or guaranteed wording in
the lines, missing and zero loads, missing code, unknown
bookmaker, duplicate code, smuggled account field, bad date and
too many slips all refusing, route and guest rate bucket.
