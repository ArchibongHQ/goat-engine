# Loyalty redeem and balance (CP-28), 18 Dec 2026 WAT

Built locally. Live proof is still owed. This note is built
evidence only.

## What was missing

CP-28 asks for loyalty points that earn and redeem by published
rules. Earn worked and the redeem catalogue was listed, but no
route could spend points and no route showed a user their own
balance. The Rewards page also sent earn with a typed user id and
no session, which the write guard rightly refused.

## What is built

- `GET /api/rewards/account` returns the signed-in user balance,
  available balance after aged points, streak and the catalogue.
  Identity comes from the verified session only.
- `POST /api/rewards/redeem` spends points by the catalogue rules
  in the loyalty ledger: cost fixed by the catalogue, per item
  window limits, expired points swept before spending, and no
  cash, betting credit or odds boost item can pass. A thin
  balance refuses at 402. A replayed idempotency key returns the
  first entry at 200 and debits nothing twice.
- The redeem route joins the session write guard, so a body user
  id that disagrees with the session refuses as spoofing, the
  same as earn, Challenge submit and Code Hub writes.
- Unknown fields refuse, so a caller-set points cost never
  reaches the ledger.
- The Rewards page sends earn with the session, shows the
  balance and streak, and puts a redeem button on each catalogue
  card. The result line names the item, the new balance and the
  fulfilment code.
- Both routes sit in the OpenAPI table, so the drift check covers
  them. The write route falls under the general write rate limit.

## Proof

`app/public-app/test/rewards-redeem-cp28.test.mjs` walks the real
path. Earn is capped at 300 points a Lagos day and the cheapest
item costs 1,000, so the test earns over four days with a fresh
sign-in each day, reaches 1,200 points, redeems the 1,000 point
chat priority pass, replays the same key with no second debit,
refuses a second redeem inside the item window, and checks a
second account sees only its own empty balance. Signed-out,
spoofed, caller-priced, cash and unknown item calls all refuse
with no debit. The session guard test now covers five write
routes.

## Still owed

- Live proof on the deployed app with real accounts.
- Fulfilment behind the code: subscription days, discount and
  merch items record the redemption here, and the grant itself
  lands with billing and operations wiring at deploy.
- Durable ledger storage. The ledger is in memory locally, like
  the other local stores, until the database adapter lands.
- Challenge settlement stays an operator path. No user route
  settles a Challenge entry, so nobody can mark their own slip
  a win.
