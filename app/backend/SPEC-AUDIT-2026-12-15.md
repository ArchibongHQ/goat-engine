# Backend spec audit, 15 Dec 2026

Audited PR #394 against holistic PRD, Claude/DeepSeek audit queue
(only approved items adopted; undecided queue items not silently built),
Weekly Challenge, Code Hub, Loyalty and chat-tier specs.

Gaps found and fixed test-first (spec-audit.test.js):
- JJC conversion taste 1/day and published quotas (PRD tier table).
- Loyalty earn actions and redeem catalogue now match Loyalty plan
  (participation only; GOAT-only rewards), not generic lesson/quiz/badge.
- Challenge tier eligibility: JJC/Obong Owo/Odogwu compete, Free Trial
  practice flagged and excluded from pools/leaderboards.
- Code Hub search, legs/totalOdds, sort newest/highest-odds/most-legs.
- Platform 18+ declaration, pause/self-exclusion, exact plan prices,
  JJC local-rails-only and once-per-7-days fence.

Still gated, not built live: Clerk/Neon/Paystack/Bachs/Sentry/PostHog
accounts, counsel, CAC, domain/hosting, prizes, persistence/RLS,
red-team/Pidgin eval, refund/chargeback. Undecided audit-queue items
(Q02 rebrand chosen by owner; Q03 onward) remain owner decisions.
