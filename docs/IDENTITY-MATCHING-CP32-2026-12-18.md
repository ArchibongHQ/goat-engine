# Identity matching, CP-32, 18 December 2026

Owner: Peter Archibong (ArchibongHQ).

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
slice moves no item to done. It is built and tested locally only.

## What shipped locally

`app/conversion/src/identity.js`. A source leg matches a target
candidate only when all four identity parts are exact: the same
event id, the same market, the same specifier and the same outcome.
The event name alone never matches, so a candidate with no event id
drops as `event-id-missing` even when the names read the same.

Every refusal drops with a named reason and a log entry holding the
source bookmaker, event id, event name, market, specifier and
outcome, plus the target bookmakers and target names refused. The
reasons are `ambiguous-identity` when two candidates are exact and
picking one would be a guess, `specifier-mismatch`,
`outcome-mismatch` and `market-mismatch` for near matches on the
same event, `event-id-missing`, and `no-candidate-for-event`. A
batch helper matches a list of legs and keeps matched and dropped
apart, with one log entry per drop, so no leg disappears in
silence.

A specifier supplied as a number matches its exact string form,
because 2.5 and "2.5" are the same line. Nothing else is loosened:
a different specifier is a different bet and drops. Missing
identity fields refuse outright instead of matching loosely.

## Proof

Tests first: the new suite failed before the module existed, then
passed 10 of 10. The whole conversion suite passes 84 of 84, up
from the 74 of 74 baseline on the clean tree.

## Honest limits

Candidates are supplied facts. Nothing here fetches a target
bookmaker market list, calls a bookmaker, or mints a code, and the
matcher is not yet wired into the conversion service attempt path.
That wiring, live candidate fetching per pair, and pair fixture
replay under CP-33 are still owed. Until then this is the exact
identity rule with test proof, not a live conversion guarantee.
