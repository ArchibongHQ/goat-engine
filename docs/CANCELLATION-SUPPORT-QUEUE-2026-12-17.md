# Cancellation records in the support queue, 17 Dec 2026 WAT

Strict counts stand at DONE 34, BUILT 219, BLOCKED 20 of 273. This
is offline localhost work, so no count moves. DONE still means
live-proven on a surface a subscriber can open.

## What was missing

Cancellation is support-chat only (Decision 48), but the request
itself went nowhere staff could act on. It stored a bare record
with no reference and no message, so the admin support queue
filtered it out and the user had nothing to quote back. The rate
limit slice (CP-39, PR #610) named this as the next queue item.

## What now works on localhost

- A cancel request opens a real support thread: a SUP reference,
  an account tag, the request as the first message, pending
  status. The hard wall is unchanged. No self-serve cancel exists
  and the pass is never touched by the request.
- A repeat tap while a request is open or answered reuses that
  thread. The queue gets one item, not one per tap.
- The admin queue lists cancellation threads with kind
  cancellation, under the same draft, owner approve and send flow
  as any user thread. The staff reply lands in the user thread,
  where support confirms the cancellation with the reference.
- Bare cancellation records written before this slice join the
  queue as pending requests. The first staff action gives the
  record a reference, summary and opening message, once, so the
  reply reaches a thread the user can read. Unreferenced records
  of any other kind stay out of the queue.

## Exact remaining gates

- Confirming a cancellation still ends access only when the paid
  days run out, and no refund path opens here. The entitlement
  change itself stays a support action at deploy, behind the
  database adapter that replaces the shared file seam.
- Live proof needs the deployed app and admin with real accounts:
  a cancel request answered in thread on a surface a subscriber
  can open.

## Proof commands

node --test app/admin-ui/test/cancellation-support-queue.test.mjs
node --test app/admin-ui/test/support-thread-join.test.mjs app/public-app/test/product-prd-gaps.test.mjs
