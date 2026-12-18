# Ledger bounds, CP-12 and CP-18

Date: 18 December 2026, WAT. Stage: built locally, not live, not proven.

## What changed

The bankroll ledger and the support thread in
`app/public-app/subscriber-ledger.mjs` write into one local store
file that the app reloads. Nothing capped what one account could
add to it, and two inputs were quietly cut down instead of
refused. A long idempotency key was truncated to 80 characters,
so two different keys could collapse into one and replay the
wrong entry. A support reply past 1000 characters was stored
cut short, with no word to the user.

`addBankroll` now refuses, and stores nothing, when:

- the user already holds 1000 entries (`too_many_entries`). A
  replay of a stored entry still works at the cap, because it
  is not a new slot. The cap is per user;
- an idempotency key is present but is not a string of 1 to 80
  characters (`invalid_idempotency_key`);
- the stake rounds to zero kobo (`invalid_stake`, same reason
  as other bad stakes);
- the code or bookmaker is not a string (`invalid_code` or
  `invalid_bookmaker`, same reasons as before).

`replySupportThread` now refuses, and stores nothing, when:

- the message runs past 1000 characters (`message_too_long`);
- the thread already holds 200 messages (`too_many_messages`).

## What did not change

No route, payload shape or permission rule changed. The ledger
still records only what the user says they placed and how it
settled. It never holds money and never places a bet. Support
replies still land in the same thread under the same reference,
and a reply to a closed thread still reopens it. Opening a new
support thread has no cap yet. That route answers with the
thread itself, so a refusal shape needs a route change first.
It stays a named gap, not a silent one.

## Honest limits

The caps bound one account in the local store. They are not a
rate limit and they do not stop many accounts. Durable storage
and live proof are still owed, so this stays BUILT.

## Proof

`app/public-app/test/ledger-bounds-cp12-cp18.test.mjs` covers
the per user cap with replay at cap, refused keys, a stake that
rounds to zero, non-string fields, the message cap and the
overlong message. It failed before the change and passes after.
`app/public-app/test/subscriber-ledger-support.test.mjs` still
passes, so the served CP-12 and CP-18 shape is unchanged.
