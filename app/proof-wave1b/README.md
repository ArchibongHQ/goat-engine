# Wave 1B proof harness

Local proof for audit findings PROD-022, PROD-023, PROD-024,
PROD-027, PROD-028, PROD-029, PROD-032 and PROD-033. Every scenario
is fake and named fake. Nothing here is deployed, live, booked,
purchased or provisioned, and no real user, key, balance or
Paperclip is touched. The harness reads the real product modules
and changes none of them. Fixes it calls for belong to the owning
lanes named below.

Run from `app/`:

```bash
node --test --test-concurrency=2 proof-wave1b/test/proof-wave1b.test.mjs
node proof-wave1b/run.mjs
```

The runner prints one JSON record. A passing harness means the
checks below behaved as stated on fake data. It never means the
product is deployed or proven with real users.

## Status by finding

| Finding | Built in this lane | Still blocked, and on whom |
| --- | --- | --- |
| PROD-022 Ledger, challenge, Code Hub, loyalty | `rewards-trust-proof.mjs`: betting earn, caller set points, money metadata and cash redeem refuse; earn four Lagos days, redeem once, replay free, tampered hash chain fails; subscriber ledger maths with an empty sample reading null rates | Live proof with real settled history. Final challenge rules and prize budget are a Peter decision. Code Hub live proof needs real subscribers |
| PROD-023 Trust, legal, support surface | Trust page checks: draft legal text labelled draft on every page, eighteen plus stated, no unverified help line number printed, betting losses never refunded, no profit promise | Final legal text needs Peter and a lawyer. A help line number prints only after Peter verifies a real contact. One canonical support desk staffed and answering needs a Peter staffing decision, then a deployed drill |
| PROD-024 Credit, public API, developer kits | `durable-api-credit.mjs`: hash only keys shown once, revoke and erase, idempotency replay after restart, same key with a different body refuses, credits reserve all or nothing, failed target refunds, repeated settle returns the first receipt, corrupt store fails closed and never resets balances | Not wired into the public application. The owning lane wires it on the canonical database with transactions and unique constraints, then proves it with an outside developer. No live route is claimed |
| PROD-027 God Mode wall deployed proof | `godmode-proof.mjs` injected failures against the real home record: missing record reads unknown, withheld board reads failed, failed stage reads failed, no slip code or subscriber identity leaks onto the home record | Deployed injected failure proof needs a deployed God Mode surface. This lane creates none |
| PROD-028 Drill down freshness, placeholder risk | `freshness-detector.mjs` plus injected stale and placeholder scenarios. Stale, missing, unknown and placeholder evidence never reads green | Product findings below need a fix in the admin surface, owned by the operations lane. This lane edits no admin source |
| PROD-029 God Mode access proof | `access-matrix.mjs`: 28 rows over anonymous, unknown role, viewer, support, operator, admin, live and expired and revoked grants, recertification overdue, export purpose and case, step up fresh and stale, and the owner allowed all 88 catalogue permissions. Money panel hidden from anonymous and viewer, shown to a payments grant and the owner | Deployed proof with real sign-in on the deployed surface. One observation for the owning lane: the owner check allows a permission outside the catalogue, because the owner branch runs before the catalogue check |
| PROD-032 Paperclip provisioning and connection | Status wording proof: not configured, unknown and stale never read available; fresh read only sync may read available and dispatch still defaults off | Real provisioning needs a hosting purchase and Peter approval. Real connection proof needs a real Paperclip. Neither happens in this lane |
| PROD-033 Dual mode fake proof quality | `paperclip-proof.mjs` adds the cases the existing fake proof missed: authentication refusal, budget pause, pending approval named as pending, retry after an outage creating exactly one fake issue, every one of the 11 forbidden touches refusing before the fake client is called, garbage driver config falling back to off, sync down reading unknown with stale tasks | Same real Paperclip block as PROD-032. Fake proof is named fake everywhere and proves the seam only |

## Product findings the detector named

These come from the real home record on fake injected records.
They are defects for the operations lane to fix in the admin
surface, then rerun this harness to prove the fix.

1. Headline reads passed on verdicts three days old when delivery
   passed. Stale evidence must read stale or unknown, never passed.
2. The event feed reads joined while its freshness reads missing.
3. The calendar reads fresh with no age recorded, even when the
   newest run is old.
4. The fixture ring tabs for the two engines and for booked state,
   and each kickoff deadline row, read joined or lit with a source
   named and no freshness recorded.

## Boundaries kept

No merge, no push, no live change, no booking, no purchase, no
provisioning, no secret read or written. No admin or public
application source edited. No engine selection code touched. New
files live only in `app/proof-wave1b/`.
