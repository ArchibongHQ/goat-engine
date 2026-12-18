# BG-06 tilt warning and BG-01 bankroll guardrail, 18 Dec 2026 WAT

PRD rows BG-06 and BG-01 in docs/goat-prd-final.md, acceptance tests
AT-BG-06 and AT-BG-01. Both are built as stateless supplied-input
checks in the public app. Neither is done under the strict rule:
there is no subscriber surface yet, no saved subscriber settings and
no booking flow hook. Strict DONE count change from this slice: +0.

## BG-06 tilt warning

POST /api/guardrail/tilt-check plus a home page card. The user
supplies the usual unit (or recent stakes, whose median stands in),
the planned next stake and recent bets oldest first, each a stake
and a result of won, lost or pending.

Triggers, stated in the code so anyone can check them:

- Tilt warning: planned stake at least twice the usual unit straight
  after a settled loss, or a stake above the last losing stake
  during a losing run of three or more.
- Watch: a stake jump, a chase above the last losing stake, or a
  losing run of three or more, on its own.
- None: a normal stake shows no warning, as AT-BG-06 requires.

The warning is plain words with a pause prompt. It never blocks a
booking, holds money or places a bet. Tuning the trigger on real
user behaviour, as the PRD phase note says, is still owed.

## BG-01 bankroll guardrail

POST /api/guardrail/bankroll plus a home page card. The user
supplies the bankroll, and optionally the unit percent, the daily
loss limit percent, the loss so far today, the current losing run
and a planned stake.

- Unit size is the unit percent of the bankroll. The suggested stake
  follows the unit, as AT-BG-01 requires.
- The daily loss limit is its percent of the bankroll. Hitting it
  shows the limit warning and the suggested stake drops to zero.
- A losing run of three or more shows the cool off prompt.
- Defaults, 1 percent unit and 5 percent daily loss limit, are
  labelled assumed in the output. They are starting points, not
  advice tuned to the user.

The CP-12 ledger at /api/dashboard/bankroll still exists beside
this. Wiring saved subscriber bankroll, unit and limit settings into
that ledger, and showing the guardrail inside the booking flow, is
the subscriber work still owed.

## Safety shape

Supplied numbers only. Nothing is stored, no account is read, no
bookmaker is called and no code is minted. Unknown fields refuse
with 422, out of range numbers refuse, and recent bets carry only a
stake and a result. Every answer carries the label: numbers as
supplied, not verified, not stored, analysis only, picks can lose,
18+.

## Proof

Targeted tests in app/public-app/test/guardrails-bg06-bg01.test.mjs
cover the AT-BG-06 jump after a loss, the normal stake with no
warning, loss chasing, the AT-BG-01 unit and limit maths, the limit
hit and cool off, labelled defaults, refusals and both routes over
HTTP. Localhost route proof after merge is recorded in the slice
report, not claimed here in advance.
