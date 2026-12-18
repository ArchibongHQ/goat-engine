# Adapter contract per bookmaker (CP-31), 18 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
slice is built locally. It moves no strict count and claims no live
route.

Owner: Peter Archibong (ArchibongHQ).

## The gap

CP-31 asks for one adapter per bookmaker with load code, read slip,
search events, book code and status methods, plus a capability flag
table. The local stub had only convertLeg, so a caller could not ask
what a route can actually do, and adding a bookmaker had no fixed
shape to fill in.

CP-13 slip editing and CP-08 risk bands are in flight with other
owners. This slice touches none of their files. It stays inside the
conversion adapter and its tests.

## What shipped locally

In `app/conversion/src/adapter.js`:

- `ADAPTER_CAPABILITIES` names the six contract methods: loadCode,
  readSlip, searchEvents, bookCode, status and convertLeg.
- Every stub adapter carries all six methods and a boolean flag for
  each. A flag set false means the method answers
  capability-not-available, with no code, no legs and no events. It
  never invents a booking code or a live result.
- The stub sets loadCode, readSlip and bookCode false, because no
  live route exists. Status answers true and says live is false.
  Search answers true only when a local event catalogue was supplied
  with the adapter, and its results carry a local-catalogue-only
  flag. With no catalogue, search is unavailable, not an empty live
  result.
- `validateAdapterContract` names missing methods and bad flags,
  including a flag that is not a boolean and a capability nobody
  defined.
- The registry now returns `capabilityTable()`: one row per
  bookmaker with kind, auth mode, live false and a copy of the flags,
  so a caller cannot rewrite what a route claims to do.
- An older adapter with only convertLeg still registers. It is
  wrapped with every other flag false and unavailable answers, so the
  table never claims a route nobody built. Bad flags are refused at
  registration.
- Credentials, password and session keys are refused on the adapter
  itself, not only in the stub factory. Adapters stay logged out.

Adding a bookmaker is now one register call with its own flags. No
core code changes per bookmaker, which is the CP-31 acceptance test
at the local layer.

## Honest limits

Built locally and tested on localhost only. No live bookmaker call
was made and none is claimed. A live adapter still needs the terms
check per bookmaker, counsel clearance, pair fixtures under CP-33
and live proof before any flag for loading, reading or booking a
code may read true. The capability table is a local contract record,
not a public claim about supported routes. The public count wording
stays 8 bookies plus Betway by link.

This doc is not yet in the qa.toml writing paths. That file is being
edited by the CP-13 and CP-08 slices in flight, so this slice leaves
it alone and the doc was scanned by hand for the banned dash
characters instead: zero hits. It joins the scan when those slices
land.

## Tests

`app/conversion/test/adapter-contract.test.js`: contract methods and
honest flags, unavailable code handling with no minted code, local
catalogue search, search with no catalogue, missing methods and bad
flags named, capability table for a new bookmaker and a wrapped
legacy adapter, bad flag refused at registration.
