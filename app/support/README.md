# Support system (local stub)

> Stop-fix marker, 23 December 2026: this support stub is not a separate support surface. The launch support desk is in app threads with the God Mode queue under C-05 and C-20 in `docs/canonical-decisions-2026-12-23.md`. The rules recorded here port into that desk, then this stub retires as a surface. Staffing names and response windows are the blocked exact fact in that record. Nothing is deleted by this marker.

Phase 1 foundations structure for P1-33. Local only. **No live sending**.

- Instant acknowledgement for every tier (fixed template; ticket content is
  never interpolated into it).
- Response windows (Peter, 13 Dec 2026): Òdógwú instant, Ọbọñg Owo within
  4 hours. JJC and Free Trial have no support (website benefits govern, Peter 30 Dec 2026). Acknowledgement confirms receipt only; it
  is not a resolution promise.
- Queue order: tier priority, then FIFO. SLA breach listing by due time.
- Reply clock: each thread records its created time and, once staff
  reply, its first reply time. Both times come from the caller; the
  clock sends nothing. Elapsed time counts working hours only:
  Monday to Friday, 09:00 to 17:00 Africa/Lagos. Nights and weekends
  count as zero. A thread reads as `answered-inside-window`,
  `answered-breached`, `waiting`, or `breached`, measured against its
  tier window (top tier instant, next tier 4 working hours). An
  unanswered thread never reads as answered. `replyQueue` lists
  unanswered threads, top tier first, each with its clock flag.
- Drafting assistant drafts; owner approves/sends. Drafter cannot approve
  its own draft; outbound requires owner approval and is then
  `queued-not-sent` until real mailboxes/channels exist.
- Legal mailbox is owner-only: drafting disabled.
- Audit log records lifecycle events with ids only, never body content.

Waits on: domain + support/privacy/legal mailboxes, live channel wiring,
counsel-approved templates. Run: `node --test` (zero dependencies).
