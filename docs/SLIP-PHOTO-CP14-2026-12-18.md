# Slip photo input, CP-14, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

## What shipped locally

`POST /api/slip/photo-text` in the public app. The user pastes the
text their phone read from a slip screenshot. Every selection comes
back read out in plain words, ready for the user to confirm leg by
leg. Ready legs use the same shape the view, merge and convert
tools take, so a confirmed slip hands straight over.

No image reaches the server. No OCR runs here. Nothing is stored
and no booking code is minted. The result says so in plain words.

## How a line is read

One leg per line: game, market, selection, then the price after
the at sign. The booking code and total odds are read where the
text carries them. Header lines a screenshot carries, such as the
stake line, are skipped.

A leg whose market was not read comes back flagged for checking
and stays out of the ready legs. The market is never invented. A
line that cannot be read whole is named with the reason: odds not
read, game not read, or a duplicate of a leg already read. A total
odds figure that does not match the ready legs is flagged, since a
leg may be missing or misread.

Ready legs pass the share card allowlist, so account data pasted
in with the slip text is stripped the same way as every other slip
tool. The text is capped at 8,000 characters and 60 lines. The
route sits in the guest rate bucket with the other slip tools.

## Honest limits

Built locally and tested on localhost only. Live OCR wiring, where
a screenshot itself is sent and read, is still owed, as is live
proof. Until then the home page card asks for the pasted text and
says no image is sent here.

## Tests

`app/public-app/test/slip-photo-cp14.test.mjs`: read back with code
and total, market not read, unread lines and duplicates named,
wrong total flagged, refusals, route and rate bucket.
