# Tipster fan out, CP-23, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

## What shipped locally

`POST /api/slip/fan-out` in the public app. A tipster supplies one
slip, with its source bookmaker and code where they have them.
The pack comes back with one entry for every listed bookmaker.
Each entry holds a share card payload ready for the share card
route, the card lines in plain text, and a plain note on what
that entry is. The pack also holds ready to paste text for
Telegram, WhatsApp and X. The X text stays inside one post:
legs drop from the end with the count named, and the total odds
and the warning stay.

A target list can narrow the pack to named bookmakers. A name
the product does not list refuses the whole pack and names the
listed bookmakers, so no entry drops in silence.

## Honest limits

No booking code is minted here. The only code in the pack is
the source code the tipster supplied, and it rides on its own
bookmaker alone. Every other entry says code not minted yet
and tells the reader to build from the legs. Betway stays by
link, with no conversion. Legs and odds are as supplied and
labelled not verified. Nothing is stored and no bookmaker is
called.

Built locally and tested on localhost only. Target codes that
load, and live proof, are still owed. They wait on proven
bookmaker routes, the same gate the other slip tools wait on.

## Tests

`app/public-app/test/tipster-fanout-cp23.test.mjs`: full pack
across the listed bookmakers, source code carried once, Betway
by link, narrowed targets, unknown bookmaker refused, duplicate
legs refused, X text inside one post on a long slip, route and
rate bucket.
