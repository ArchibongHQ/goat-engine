# Credit metering (CP-34), 18 December 2026

Built locally in `app/conversion/src/credits.js`, wired into the
conversion service as an optional credit ledger beside tier quota.
Live proof is still owed. This note is built evidence only.

## Charge order

1. Reserve one credit per target, in the order the caller lists the
   targets. The reservation is all or nothing: if the balance cannot
   cover every target, nothing is reserved, nothing is charged and
   no conversion is attempted.
2. Run the attempt. Tier quota rules stay as they were.
3. Settle. A target that completed or partly converted is charged.
   A failed, killed or unknown-status target is refunded in full,
   so a failed target costs nothing.
4. Every result carries the receipt: reserved, charged, refunded,
   balance after the movement, and one line per target in charge
   order with its outcome.

Cache hits and kill-switch refusals make no attempt, so they charge
nothing and still show the balance on the receipt.

## Safety rules

- The same idempotency key with the same targets replays the same
  reservation. The same key with different targets is refused.
- Settling twice returns the first receipt. Credits never move twice
  for one reservation.
- Bad balances, costs, names and duplicate targets are refused
  before any credit moves.
- Credits are tool credits only. They are not money, and the ledger
  never holds money.

## Tests

`app/conversion/test/credits.test.js` covers reserve and settle with
a refunded failed target, insufficient balance reserving nothing,
idempotent replay, bad input refusal, unknown status refund, and
the service wiring for failed, complete and refused conversions.
