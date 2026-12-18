# Money and Data, Q22 to Q44

Local beta build for the GOAT AI Q-queue, slice 2 of 5. Everything here
runs on this machine with no account, no secret, no hosting and no real
money. Anything that needs Peter, an accountant, a vendor
account or money is a labelled placeholder that fails closed.

Note on sources: the audit queue file and checklist section E were not
found in the scoped locations checked for this slice, so Q22 to Q44 are
mapped in order to the 23 Money and Data topics named in the slice
brief. If the queue numbering differs, only the labels move. The code
and tests stand either way.

## Run the tests

```bash
node --test test/*.test.mjs
```

Node 22 or newer. No dependencies.

## What is built

| Q | Topic | Built locally |
|---|-------|---------------|
| Q22 | Billing audit trail | Append-only, hash-chained, idempotent entries. Corrections are new entries. Card fields are refused. |
| Q23 | Reconciliation poller | Diff engine for local against provider rows, plus a poller shell with backoff. Reports only, never adjusts. |
| Q24 | Refund policy logic | No refunds, credit only, except where law requires a refund. Unknown cases go to a human. |
| Q25 | Chargeback policy logic | Entitlement freezes at once, evidence checklist, second chargeback bars the account, no auto re-charge. |
| Q26 | Second payment rail | Rail registry with fail-closed routing and fallback order. |
| Q27 | Crypto placeholder | Registered but gated behind account plus written provider terms. |
| Q28 | No KYC | Decision: no KYC at all, at any amount. No tiers, vendor or gate. Sign-in is through Clerk (Google, Apple, Facebook, X, phone, username; password and email codes off), identity documents are not collected. |
| Q29 | VAT placeholder | Kobo-exact VAT split once a rate is configured. Unset rate fails closed. |
| Q30 | Email audit | Template register, suppression, hard bounce and complaint handling, consent gate, deliverability checklist. |
| Q31 | Support audit | Category triage, SLA clocks, draft-only rule. The assistant drafts, Peter sends. |
| Q32 | Lifecycle | Legal state moves only, plus a day 0, 1, 3, 5, 7 dunning schedule and grace expiry. |
| Q33 | Conversion audit | Funnel rates plus a dark-pattern guard for price, renewal terms and cancel path. |
| Q34 | RLS pooling guard | Per-transaction user setting, lease ownership checks, reset on checkin, policy SQL generator. |
| Q35 | Quota ledger | Append-only, hash-chained, idempotent debits, balance always derived, never negative. |
| Q36 | Pass edge cases | Half-open pass windows, stacking from the current end, full days at any hour, WAT display. |
| Q37 | Backup and PITR | Policy as code with RPO, RTO, PITR window, snapshot keeps and restore drill health. |
| Q38 | Retention | Per-category retention rules, legal hold beats deletion. |
| Q39 | Erasure | Step plan with identity check, anonymised analytics, restricted billing records, audit record. |
| Q40 | Metrics as code | Metric register with owner and definition required, core metric set, MRR in kobo. |
| Q41 | Bundle hardening | Secret pattern scan, source map and env file refusal, size budget. |
| Q42 | Licence register | Dependency and data-source licences, copyleft and unknown licences block shipping. |
| Q43 | Fixture lookup | One fixture universe, other sources enrich only, senior beats junior on the same day. |
| Q44 | Migration discipline | Numbered filenames, checksums, expand then contract lint, rollback note required for destructive changes. |

## What stays gated

- Live payment rails, provider accounts and real reconciliation runs (Q23, Q26).
- Crypto enablement, pending written provider terms (Q27).
- VAT rate and treatment for digital subscriptions, pending an accountant (Q29).
- Sending domain DNS for SPF, DKIM and DMARC, plus warm-up (Q30).
- Live money on a real rail (Q24). No refunds, credit only is decided.
- Backup store, PITR and restore drills on a real database (Q37).
- Retention purge job on the live database (Q38, Q39). Keep everything 2 years is decided.

## Money rules used throughout

- Amounts are integer kobo. Floats are refused.
- Every money or quota write carries an idempotency key.
- Ledgers are append-only and hash-chained. Fixes are compensating entries.
- Unknown cases fail closed to a human. Nothing auto-refunds, auto-credits
  or auto-charges.
- Display times are Africa/Lagos (WAT). Stored times are UTC ISO strings.
