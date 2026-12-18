# BG-02 slip trimmer warning, 18 Dec 2026

Owner: Peter Archibong (ArchibongHQ). Launch phase item from
docs/goat-prd-final.md, acceptance test AT-BG-02.

## What is built

The public app slip view (POST /api/slip/view) now reads the
confidencePct value already carried on board and strategy legs.
When every leg has one, the view shows the full slip win chance as
one number: the product of the leg confidence values. The number
is labelled interim, because calibration is not fitted yet. A leg
with no confidence means no number is shown. Nothing is guessed
from the odds, and a confidence outside 1 to 100 refuses.

A trim is suggested only when the slip is long and fragile: at
least 5 legs and a full slip win chance under 25 percent. The
warning names the three weakest legs. The trimmed version keeps
the strongest half of the legs, in the order supplied, and shows
its own full slip win chance and total odds beside the original.
The trimmed slip is shorter, not safe, and no booking code is
minted. Short slips and slips with missing confidence get no trim
warning.

Worked example from the tests: six legs at 80, 75, 70, 65, 60 and
50 percent confidence give a full slip win chance of 8.19 percent.
The trimmed three legs at 80, 75 and 70 percent give 42 percent.

## Proof state

Built locally and covered by
app/public-app/test/slip-trimmer-bg02.test.mjs. Subscriber proof
on the live surface is still owed, so BG-02 is not done and the
strict DONE count does not move. The booking flow guard in the
implementation plan still needs the same warning wired where a
subscriber books, with confidence carried from the board legs.
