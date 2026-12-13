# Support system (local stub)

Phase 1 foundations structure for P1-33. Local only — **no live sending**.

- Instant acknowledgement for every tier (fixed template; ticket content is
  never interpolated into it).
- Response windows (Peter, 13 Dec 2026): Òdógwú instant, Ọbọñg Owo within
  4 hours, JJC within 24 hours. Acknowledgement confirms receipt only — it
  is not a resolution promise.
- Queue order: tier priority, then FIFO. SLA breach listing by due time.
- Drafting assistant drafts; owner approves/sends. Drafter cannot approve
  its own draft; outbound requires owner approval and is then
  `queued-not-sent` until real mailboxes/channels exist.
- Legal mailbox is owner-only: drafting disabled.
- Audit log records lifecycle events with ids only, never body content.

Waits on: domain + support/privacy/legal mailboxes, live channel wiring,
counsel-approved templates. Run: `node --test` (zero dependencies).
