# BG-05 bonus real value calculator, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ). Betting-gap item from
docs/goat-prd-final.md, acceptance test AT-BG-05.

## BG01 to BG06 audit, 18 Dec 2026

| ID | State found | Evidence |
|---|---|---|
| BG-01 bankroll guardrail | planned, not built | CP-12 ledger exists (GET and POST /api/dashboard/bankroll, subscriber-ledger.mjs) but no unit size, daily loss limit or cool off prompt anywhere in code or routes |
| BG-02 slip trimmer | built locally, merged PR #731 | POST /api/slip/view, docs/SLIP-TRIMMER-BG02-2026-12-18.md. Live proof is another slice, not duplicated here |
| BG-03 best price before booking | planned, not built | CP-06 compare-odds and CP-26 margin exist on supplied prices, but no best proven price before booking with break even change. Needs proven bookie routes, so not safe to fake |
| BG-04 personal records | planned, not built | Ledger summary exists, no profit by market, closing line value or period view. Beta phase 2, needs subscriber history first |
| BG-05 bonus real value | built locally in this change | See below |
| BG-06 tilt warning | planned, not built | No stake jump check in code. Later phase, trigger waits for real user behaviour |

BG-05 was the smallest missing item that can be built safely with
no vendor keys and no user data: the terms are supplied, the maths
is stated, and nothing is stored.

## What is built

POST /api/bonus/real-value in the public app, with a Bonus real
value card on the home page. The user supplies bonus, wagering
multiple, wagering base (bonus, or deposit plus bonus with the
deposit), minimum odds, and optionally a stake cap, expiry days
and margin percent.

Method, shown in the result: clearing means betting the wagering
turnover, and every naira bet loses the margin on average, so the
expected cost of clearing is turnover times margin. Real value is
the bonus minus that cost. It can go negative, and then the result
says the bonus is worth less than nothing. The margin is supplied
or, when blank, an assumed 5 percent labelled as assumed. The
result names the terms that cut the value: turnover, minimum odds
with its break even win rate, stake cap with the minimum number of
bets, and expiry with turnover per day. Bad terms refuse. Unknown
fields refuse. Nothing is fetched from a bookmaker.

Worked example from the tests: a 10,000 naira bonus wagered 5 times
the bonus at a 5 percent margin means 50,000 turnover, about 2,500
expected clearing cost, real value about 7,500.

## Board and ops check, same day

Honesty feed: files/calibration_website.json is current to
18 Dec 2026 15:23 UTC, latest scored date 17 Dec, 17 scored days of
the 30 day target, status interim, claim says no proven edge yet.
Its tests pass (files.tests.test_calibration_website_feed, 2 tests)
and the app record routes that read the same scores pass
(public-record and board-feed tests, 10 tests). The feed data is
correct locally. What is still owed is the website Space republish
so the public page shows this feed, plus a phone check. That
publish step belongs to the parent agent. Until it runs, the
honesty record is built and correct, not live proven.

Daily board delivery: paths exist in repo (delivery ledger,
Telegram send scripts, WhatsApp job builder, withheld watchers in
crons/daily) and the delivery truth rules are recorded in
docs/delivery-truth-slice7.md. Repo presence is not delivery proof.
Proof stays the dated delivery record for each board, checked on
the surface the reader opens.

## Proof state

Built locally and covered by
app/public-app/test/bonus-real-value-bg05.test.mjs (6 tests, route
and page included). Subscriber proof on a live surface is still
owed, so BG-05 is not done under the strict rule and the DONE
count does not move.
