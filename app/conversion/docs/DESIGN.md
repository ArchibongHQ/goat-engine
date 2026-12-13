# Conversion design (foundations stub)

## Rules encoded

1. **Equivalent markets only, flagged.** The mapping table is the
   single source of truth per bookmaker pair. `exact` maps clean;
   `equivalent` maps with an `equivalent-market` flag shown to the
   user before they place anything; `none` / unmapped refuses the
   leg honestly. No silent substitution, ever.
2. **Quota charged on any attempt** (Peter, 13 Dec 2026): complete,
   partial and failed attempts all consume one quota unit, charged
   before the attempt starts. This must be printed clearly before
   the convert button in the UI. Only a quota-exhausted refusal —
   where no attempt is made — is uncharged. An idempotency key per
   attempt prevents a network retry double-charging the same attempt.
3. **Logged-out only.** No bookmaker credentials are accepted,
   stored or forwarded, at registration or request time. Conversion
   loads a code / builds a slip in a logged-out session; the user
   places any bet themselves on the target bookmaker.
4. **Human pace.** Legs are processed sequentially
   (maxConcurrent 1) with a minimum delay between legs
   (`minDelayMs`, default 800 ms in the stub; live values set per
   adapter when that phase is gated in). No burst automation.
5. **No fabricated codes.** The local stub returns `code: null`.
   A real target code only ever comes from a live adapter in the
   gated phase, reload-verified like the engine's own booking.

## What waits

- Live adapters per bookmaker (launch set + Betway link, Stake off
  per approved plan): gated on counsel opinion + per-bookmaker ToS
  clearance. Adapters are learned in advance, never at request time.
- Mapping-table content per pair: authored from each bookmaker's
  offered markets when its adapter is built; versioned, reviewed.
- Quota persistence: ledger here is in-memory; production ledger
  lands with the DB schema / billing phase (money gated).
- UI copy: quota-on-attempt wording printed before convert;
  flags rendered per leg.

## Security touchpoints (27-point)

- 6 server-side validation: request shape, authMode, credential
  fields rejected. 8 logging: attempt outcome + flags are the audit
  record shape. 12 rate limiting: human-pace sequential design +
  quota. 19 server-side amounts: quota charged server-side only.
  26/27: reviewed + tests per rule above.
