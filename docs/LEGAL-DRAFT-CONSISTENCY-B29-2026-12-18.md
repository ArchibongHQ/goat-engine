# Legal draft consistency, B29, 18 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts stand at DONE 37, BUILT 216, BLOCKED 20. This slice moves no
count. Promise 27, Q93, Q110, Q111, Q112 and G303 stay BUILT.

## What was wrong

Four drafts (terms, privacy, refund and responsible use) named an old
proposed provider in the header line. The privacy package note also
read as stale and partial beside drafts that already exist.

## What changed

- Every legal draft now carries one bracketed placeholder:
  [OPERATING ENTITY LEGAL NAME - to be completed from the verified
  CAC record before live money; no entity name is claimed in this
  draft]. It sits in terms, privacy, refund, responsible use, RoPA,
  DPIA, the DPA register and the subprocessors draft.
- The old proposed provider name is gone from all eight drafts. No
  company name, registration number or address is claimed before the
  verified record exists.
- Each draft still says draft text, lawyer later, and that no lawyer
  opinion exists. Nothing here is legal advice.
- The Q111 privacy package note now says BUILT as drafts, with the
  counsel and live gates named. The Q110 counsel brief and Q112 terms
  specifics point at the same drafts and the same placeholder.

## Exact remaining gates

- Lawyer review of every draft before live money.
- The verified entity name, registration number, registered address
  and support address replace the placeholders only from the CAC
  record, in one change across all drafts.
- Live proof needs the deployed public legal pages opened on a
  surface a subscriber can reach, after deploy and lawyer review.
  Live proof count today: 0.

## Proof commands

node --test app/public-app/test/counsel-draft.test.mjs
node --test app/public-app/test/trust-pages-cp17.test.mjs
python3 .qa/qa_enforcement.py writing-scan --paths app/legal docs/LEGAL-DRAFT-CONSISTENCY-B29-2026-12-18.md
