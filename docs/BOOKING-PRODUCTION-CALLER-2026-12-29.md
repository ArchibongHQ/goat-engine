# Booking production caller wiring design, 29 December 2026

Status: landed in the serial slot, 30 December 2026. The old
booking loop and Oracle native daily call are deleted;
book_slips_api.py keeps gate composition, backfill, journal
lock, booking log and codes merge, and mints only through
booking_production_caller over the shared dated journal.

## The problem in plain words

The booking and delivery caller built on 29 December 2026 can gate
a board on the enrichment census, book Oracle native and GOAT
entries once per distinct leg set, journal intent before mint,
prove exact reload identity, and record delivery receipts once.
But no production path calls it. The pipeline book step still runs
book_slips_api.py, whose loop books GOAT slips through its own
path and Oracle native categories through the native caller.

Wiring the new caller beside that loop would mint the same leg
sets twice. That is the one outcome this design forbids.

## The replacement, landed in one serial slot

1. The production entrypoint is booking_production_caller.py. In
   this preparation it assembles the real run-folder entries,
   slips.json for GOAT, oracle_native_categories.json for
   Oracle native, and verdicts.json for the Arbiter signed
   finals and acquired fixture universe, and runs every
   pre-mint gate with no mint seam. A ready board refuses at
   the missing mint seam by name, which proves the census and
   signed-final gates passed. An empty or malformed population
   and an absent signed-final artefact refuse by name, and
   every refusal exits nonzero. Nothing is written.
2. In the slot, the entrypoint builds the bind adapter over the
   existing book_slips_api.bind_leg seam, with the same event
   cache, listing, reprice context and fetcher the loop uses
   today. Mint and reload come from make_booker_mint and
   make_booker_reload, which already default to the existing
   booker create_code and share-read. No second minting path.
3. In the same change, the old GOAT booking loop and the native
   daily call come out of book_slips_api.py. Its gate
   composition, journal lock, booking log and codes merge stay.
   One shared journal path means intent and ambiguous records
   from either era block duplicate mints, and identical leg sets
   alias to the first code.
4. Signed finals and the acquired fixture universe already
   load from verdicts.json in check mode; keep that binding
   in the slot so the signed-final guard and the census bind
   to the same board date and generation. Enrichment gaps proceed named, printed Not
   publicly available, weight zero, never invented. A missing,
   unbound, stale or unreconciled census refuses with zero side
   effects.
5. Delivery goes through send_board_once only after booking rows
   carry reload-verified codes and SportyBet links on every
   booked category. Receipts record once and never resend.
   Before any resend decision, receipts reconcile against the
   delivery ledger; the ledger is the resend authority, never
   the sender return value alone. A corrected board supersedes
   the recorded withheld message by name.
6. Rollback is the predecessor head. The old loop returns whole,
   and the shared journal makes already-minted leg sets alias
   instead of re-minting.

## Blockers named for the slot

- The bind adapter must prove it binds by exact market name,
  specifier and outcome through the existing seam, with bind
  refusal retryable and no partial slip minted.
- Entry assembly must prove the adopted 51 categories plus the
  featured 12 view reach the caller exactly, thin slips ship
  short, identical sets alias one code, and no selected leg is
  silently dropped. A named exception is the only lawful drop.
- The booking log and codes merge must consume caller rows
  without a second category claim on one code.
- Receipts must reconcile with the delivery ledger on a fresh
  board before Tier 2 can be claimed.
- Manifest recount moves with the actual predecessor. On this
  preparation base the recount is 61 core plus 383 import
  closure equals 444 unique names. The slot recounts by name,
  never copies this total.

## Proof owed before merge

Fresh and security review on the restacked head, scanner,
targeted tests below load 8, exact suite as sole heavy work or
sharded continuous integration proof, signed merge, push, live
drift zero, held codes zero, then an isolated one-fixture proof
and only then a fresh board booked once, delivered and scored.
Tier 1 and Tier 2 stay separate until that board exists.
