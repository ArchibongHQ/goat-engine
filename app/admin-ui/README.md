# GOAT AI admin UI (local beta)

GOAT AI admin UI is local operations software to help beta operators run the
service safely with role gates, reason-required actions and an audit log.

Standalone. No dependencies. In-memory state seeded empty and labelled local
placeholder on every screen. No invented users, wins or money. No vendor keys
are read, and no money moves here.

## Run

```bash
cd app/admin-ui
node server.mjs
```

Open http://127.0.0.1:8789. Set `PORT` to use another port.

Local placeholder accounts, one per role: `viewer`, `operator`, `admin`.
Password for all three: `local-admin-placeholder`, unless
`ADMIN_UI_LOCAL_PASSWORD` is set in the local environment. This login is a
placeholder for local rehearsal only. At deploy it is replaced by the real
auth provider with role claims, MFA step-up and a private network.

## Screens

Overview, users and tiers, entitlements, payments and reconciliation, board
runs and withheld incidents, Challenge moderation and prize fulfilment, Code
Hub moderation queue, support queue with draft approval, costs vs caps, kill
switches, audit log viewer, vendor status, feature flags.

## Rules enforced by the server

- Every API route except health and login needs a session token.
- Roles rank viewer, then operator, then admin. Viewer is read only.
  Moderation, support draft decisions and incident acknowledgement need
  operator or above. Kill switches, feature flags, user tier and suspension,
  entitlement revocation, payment reconciliation and prize fulfilment need
  admin.
- Every mutation needs a written reason. No reason, no action (HTTP 422).
- Admin mutations also need a step-up confirmation within the last 5 minutes
  (placeholder MFA; real MFA plugs in at deploy).
- Every mutation appends an audit entry with actor, role, action, target and
  reason. The audit log is admin only and has no delete route.
- Costs show spend as unknown until a billing feed is wired. Unknown is
  never replaced with a guessed number.
- Support draft approval is local only. Nothing is sent from this UI.
- Queue rehearsal: operator and admin can add a clearly labelled local
  placeholder queue item (Challenge, Code Hub, support, incident, prize) so
  moderation flows can be exercised before real records exist. Placeholder
  items are never presented as real users, wins or payments.

## API shape

- `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`,
  `POST /api/auth/step-up`
- Reads: `GET /api/overview`, `/api/users`, `/api/entitlements`,
  `/api/payments`, `/api/board-runs`, `/api/challenge`, `/api/code-hub`,
  `/api/support`, `/api/costs`, `/api/kill-switches` (operator and above),
  `/api/audit` (admin), `/api/vendors`, `/api/feature-flags`
- Mutations, all reason-required and audited:
  `POST /api/kill-switches/:name`, `POST /api/feature-flags/:name`,
  `POST /api/users/:id/tier`, `POST /api/users/:id/suspend`,
  `POST /api/entitlements/:id/revoke`, `POST /api/payments/:id/reconcile`,
  `POST /api/board-runs/incidents/:id/acknowledge`,
  `POST /api/challenge/moderation/:id`,
  `POST /api/challenge/prizes/:id/fulfil`,
  `POST /api/code-hub/moderation/:id`,
  `POST /api/support/:id/draft-approve`, `POST /api/support/:id/draft-reject`,
  `POST /api/local-placeholder/queue-item`

## Tests

```bash
node --test
```

Covers the auth gate, role gate, step-up gate, reason-required rule, audit
entry on kill switch toggle, moderation approve and reject, support draft
approval, feature flag toggle, honest empty state and screen presence.

## Deploy notes

Vendor status lists every placeholder with the env var name its key will use.
Keys plug in through the secure vault at deploy, never in code, chat or logs.
State moves to the real database, sessions to the real auth provider, and
the surface stays off the public internet.
