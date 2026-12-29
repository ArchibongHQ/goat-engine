# Local flawless surface sweep 2026-12-29

- Head: `a8debd0eff690bb273bbbb703d94a840fe57be87`
- Date (Africa/Lagos): 2026-12-29
- Run id: `ae3c4d4face4`
- Spend: false (this sweep never buys, deploys, books or sends anything)
- Overall ready: false
- Command: `node scripts/local-flawless-sweep.mjs --out-dir artifacts/local-flawless-sweeps/2026-12-29`

## Surface verdicts

Each row is a live probe of the running app at this head, not a hand-made fixture shape. The raw HTTP responses and test logs were written under the run directory and their hashes are bound in each surface file.

| Surface | Verdict | Probes passed | Tests passed / total | Tests failed | Tests skipped | Reasons |
|---|---|---|---|---|---|---|
| frontend | PASS | 5/5 | not run | 0 | 0 | none |
| backend | PASS | 8/8 | 58/58 | 0 | 0 | none |
| user-chats | PASS | 6/6 | 33/33 | 0 | 0 | none |
| dashboard | PASS | 5/5 | 15/15 | 0 | 0 | none |
| god-mode | FAIL | 7/7 | 307/319 | 10 | 2 | tests-failed:10 |

## Per-surface evidence

### frontend

- Verdict: pass
- Checks: root-status-200=ok (status 200); root-is-html=ok (text/html; charset=utf-8); root-has-goat-shell=ok (55443 bytes); app-js-status-200=ok (status 200); app-js-has-escape-helper=ok (50224 bytes)
- Tests: none for this surface; live probes only.
- Raw responses and logs: `frontend-root.html` 55443 bytes sha256 4aa4ab87c66fbafb0eb6a7611c10f5c90be8e316f6020175171be6fc31a59726; `frontend-app.js` 50224 bytes sha256 dd1dd574f5554f50aae34bff8bbe8ebf8155e9a6887cfb835e60b188593b0f22

### backend

- Verdict: pass
- Checks: health-status-200=ok (status 200); health-app-public=ok (public); health-no-money=ok (false); health-no-subscriber-data=ok (false); board-status-200=ok (status 200); board-app-produced-access=ok (none); vendors-status-200=ok (status 200); vendors-returns-names-not-values=ok (auth,database,payments,bachs,email,cache,errors,storage,analytics,ai)
- Tests: node --test --test-concurrency=2 app/support/test/articles.test.js app/support/test/reply-clock.test.js app/support/test/reviewer.test.js app/support/test/support.test.js
- Counts: total 58, pass 58, fail 0, skipped 0, exit 0
- Raw responses and logs: `backend-health.json` 232 bytes sha256 18be5e9870a04107088bc19acb3f300fc2634fdd164ef89829ceae7e91685f25; `backend-board.json` 28659 bytes sha256 559ef5345bf707b2fc081873a5bd3620c221a78f583c084dbe9c6c30192690b6; `backend-vendors.json` 2038 bytes sha256 42c4646428b0cd3ba8205ff6d7924336a463aeac20218acdc66f92cad592a0a9; `backend-support.tap` 11555 bytes sha256 76d6bdfb38be105b8f90436b36a22d3fea2b1d2710da9aa3bfe352c0b3ee7c05

### user-chats

- Verdict: pass
- Checks: register-201=ok (status 201); checkout-local-created=ok (status 201); local-simulate-grants=ok (status 200); chat-status-200=ok (status 200); chat-answered=ok (answered); chat-local-placeholder=ok (local-placeholder)
- Tests: node --test --test-concurrency=2 app/tests/board-chat-integration.test.mjs app/tests/board-chat-refresh.test.mjs app/tests/board-chat-reviewer.test.mjs app/tests/board-chat-sequence-store.test.mjs app/tests/board-chat-local-entry.test.mjs
- Counts: total 33, pass 33, fail 0, skipped 0, exit 0
- Raw responses and logs: `chats-reply.json` 1130 bytes sha256 e53a9f3bf7e6b4c949fbb8a332f54156674632f6489617e32120f76b06aa912b; `user-chats-board-chat.tap` 6786 bytes sha256 5dd4abfe3c05695813102085904eb0ce26e96141cd98a743f80c67432f78cd1d

### dashboard

- Verdict: pass
- Checks: page-status-200=ok (status 200); page-title=ok (26962 bytes); health-status-200=ok (status 200); api-dashboard-200=ok (status 200); board-feed-200=ok (status 200)
- Tests: node --test --test-concurrency=2 app/user-dashboard/test/dashboard.test.mjs
- Counts: total 15, pass 15, fail 0, skipped 0, exit 0
- Raw responses and logs: `dashboard.html` 26962 bytes sha256 fa275f00e7c6a523cee4197a456389de15633eca54e9665de4373e0dbab9903c; `dashboard-health.json` 191 bytes sha256 f3eddf172c8832dfd01e60356d5a0bdc5767984edb075041b46434363278a417; `dashboard-api.json` 4415 bytes sha256 304abf0257125c76ddde7aae4d29de996befadc96640e87894250ad7b22f77c6; `dashboard-board-feed.json` 862 bytes sha256 dc2acdb0f1cf557e02c3e8a3be50d4db9462a13547ca7969e8e878bcd9d69a93; `dashboard.tap` 2839 bytes sha256 ecc8a8a5b80020a33b36f99be9cf1177bdba60f85c9b26e6808f264e6960f959

### god-mode

- Verdict: fail
- Checks: setup-panel-served=ok (status 200); setup-created=ok (status 201); owner-login-200=ok (status 200); admin-page-title=ok (status 200); overview-200=ok (status 200); trinity-200=ok (status 200); operations-200=ok (status 200)
- Tests: node --test --test-concurrency=2 app/admin-ui/test/abuse-action-durable.test.mjs app/admin-ui/test/account-records.test.mjs app/admin-ui/test/admin-ui.test.mjs app/admin-ui/test/all-screens-mobile.test.mjs app/admin-ui/test/analytics-clarity.test.mjs app/admin-ui/test/audit-store-reviewer.test.mjs app/admin-ui/test/audit-store.test.mjs app/admin-ui/test/auto-repair-router.test.mjs app/admin-ui/test/autonomous-operations.test.mjs app/admin-ui/test/beta-admin-support.test.mjs app/admin-ui/test/board-runs.test.mjs app/admin-ui/test/cancellation-support-queue.test.mjs app/admin-ui/test/challenge-queue-b39.test.mjs app/admin-ui/test/controls-durable.test.mjs app/admin-ui/test/dashboard-gaps-b24.test.mjs app/admin-ui/test/entitlement-extend-exclusion.test.mjs app/admin-ui/test/entitlement-lifecycle.test.mjs app/admin-ui/test/evaluations.test.mjs app/admin-ui/test/exclusion-lifecycle.test.mjs app/admin-ui/test/first-run-setup.test.mjs app/admin-ui/test/flag-lifecycle.test.mjs app/admin-ui/test/goat-mcp-policy.test.mjs app/admin-ui/test/goat-mcp-server.test.mjs app/admin-ui/test/god-mode-canonical.test.mjs app/admin-ui/test/god-mode-hardening.test.mjs app/admin-ui/test/god-mode-herdr-repair.test.mjs app/admin-ui/test/god-mode-presentation.test.mjs app/admin-ui/test/god-mode.test.mjs app/admin-ui/test/harm-consent-join.test.mjs app/admin-ui/test/heartbeat.test.mjs app/admin-ui/test/herdr-agents.test.mjs app/admin-ui/test/home-record.test.mjs app/admin-ui/test/incident-auto-caller.test.mjs app/admin-ui/test/latest-model-dashboard.test.mjs app/admin-ui/test/local-accounts-durable.test.mjs app/admin-ui/test/login-lockout-durable.test.mjs app/admin-ui/test/login-lockout-expiry.test.mjs app/admin-ui/test/login-lockout-race-window.test.mjs app/admin-ui/test/milestone-releases.test.mjs app/admin-ui/test/notification-rbac.test.mjs app/admin-ui/test/overview-count-session-expiry.test.mjs app/admin-ui/test/paperclip-dispatch.test.mjs app/admin-ui/test/password-hash.test.mjs app/admin-ui/test/payment-lifecycle.test.mjs app/admin-ui/test/pr436-reviewer.test.mjs app/admin-ui/test/proof-off-port.test.mjs app/admin-ui/test/queues-durable.test.mjs app/admin-ui/test/real-incident-ack.test.mjs app/admin-ui/test/records-durable.test.mjs app/admin-ui/test/repair-controller.test.mjs app/admin-ui/test/session-cap.test.mjs app/admin-ui/test/session-idle.test.mjs app/admin-ui/test/session-lifecycle.test.mjs app/admin-ui/test/session-revoke-all.test.mjs app/admin-ui/test/step-up-failed-audit.test.mjs app/admin-ui/test/support-mobile.test.mjs app/admin-ui/test/support-thread-join.test.mjs app/admin-ui/test/trinity-dashboard.test.mjs app/admin-ui/test/vendor-status.test.mjs
- Counts: total 319, pass 307, fail 10, skipped 2, exit 1
- Failing test names: private admin separation: public app carries no admin surface; cancel request opens a referenced thread the queue can answer; challenge entry joins admin queue for real, second decision 409; settings fields exist, save, and prefill from the dashboard; code hub survives restart, has copy button, moderates for real; setup stores only the hash at mode 0600, locks forever, login then works; grants, restrictions, denied attempts, exports and router state persist; off-port proof CLI exits 0 and prints the same proof as JSON; staff reply lands in the user thread under the same reference; account delete removes the thread and the save merge cannot resurrect it
- Raw responses and logs: `god-mode.html` 91877 bytes sha256 8c3216a23f5b3901bd55b2b6110ca604954e13593f35660933b578ff052edc07; `god-mode-overview.json` 1976 bytes sha256 ec5badb323df10e4e84025e9f7a13dd13c1e416f23e16d30717febb7900643ee; `god-mode-trinity.json` 6185 bytes sha256 6d67f3d8b53cf33adc9116fdf93b53ab0bfc4a49ec2221c28935431df8e483ba; `god-mode-operations.json` 6536 bytes sha256 2efb582c6da4c75a0bc32a3f7b8efb79cf2ff30e17213e0227c0f30fcd1056a4; `god-mode-admin.tap` 72807 bytes sha256 d42bac502c16114c634d02623bf310fd27b3fde5182a07e4814eb100e6bcfdb0

## Verification

- Verification result: not ready
- Verification reasons: tests-failed:god-mode; surface-verdict-fail:god-mode

## Limits

- This proves only the local sweep at this head and date. It does not prove deployment, live providers, payment, booking or delivery.
- A failing surface keeps overall ready false and exits non-zero. A missing raw response, corrupted binding, wiring-check label, stale date or wrong run id fails closed by name.
