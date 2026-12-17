# GOAT AI live-proof admin

GOAT AI live-proof admin is local operations software to help beta operators
prove every admin screen, role gate and privileged action before deploy, with
step-up, a written reason and an audit entry on every mutation.

It is a guard in front of `app/admin-ui`. It adds what upstream alone does
not enforce, and it keeps one session store and one audit log upstream, so
there is no second copy to drift.

## Run

```bash
cd app/liveproof-admin
node server.mjs
```

Open http://127.0.0.1:8790. Set `PORT` to use another port. Local placeholder
accounts are `viewer`, `operator` and `admin`, password from
`ADMIN_UI_LOCAL_PASSWORD`, which must be set or boot fails closed. No real keys are
read. No money moves. No subscriber data is seeded.

## Separate origin, never public

- This server binds `127.0.0.1` only. There is no flag to bind a public
  interface.
- At deploy, admin serves on its own private origin, separate from the
  public subscriber origin: separate hostname, separate cookies, no public
  DNS record or CDN route, reachable only over the private network.
- Real auth provider role claims replace the placeholder login. Real MFA
  replaces the placeholder step-up password check. The guard contract stays
  the same: step-up within 5 minutes, reason required, audit entry written.
- Edge adds CSP and HSTS. Responses already send no-store, nosniff,
  frame DENY and no-referrer.

## What the guard enforces

- Every `POST /api/*` mutation except login, step-up and logout needs a
  session token, a step-up confirmation within the last 5 minutes, and a
  non-empty written reason. Refusals happen before forwarding, so a refused
  mutation changes no state and writes no audit entry. Operator mutations
  are covered too. Upstream alone only step-up gates admin mutations.
- Role checks stay upstream: viewer read only, operator moderation,
  support draft preparation and incidents, admin kill switches, flags,
  tiers, suspension, entitlement revocation, reconciliation, prize
  fulfilment and support draft approval (owner-only: operators prepare,
  only the admin role approves or rejects). The audit log is admin only,
  filterable by actor, reference and action, and has no delete route.
- Every successful mutation writes an audit entry upstream with actor, role,
  action, target, reason and time.

## Screens and endpoints

`policy.mjs` is the canonical map: every Section C screen, its route and its
minimum role, plus every admin POST route exactly once with its role, reason,
step-up and audit requirements, audit action and status. Step-up itself is
the one exempt row: it is the gate, and upstream audits it. The matrix tests
iterate that map and compare it with the admin route manifest, so a new
route without a policy row fails a test, not a silent gap.

Liveproof endpoints, role checked from the upstream session:

- `GET /liveproof/policy` (viewer): screens and mutations map.
- `GET /liveproof/reconciliation` (operator): mismatch queue, oldest first,
  target zero, owner and next action per row. Kinds: duplicate reference,
  paid with no entitlement, entitled with no payment, amount mismatch,
  stale pending, unreconciled. Rows without enough evidence count as
  insufficient data, never guessed into the queue.
- `GET /liveproof/vendors` (viewer): health, last successful call and cap
  headroom. Unknown facts stay null until a vendor is configured and called.
- `GET /liveproof/flags` (viewer): owner, expiry, cohort and alerts per flag.
  Owner and expiry are not recorded upstream yet, so they read unassigned
  and null with alerts, until a flag registry is wired.
- `GET /liveproof/abuse-rules` (viewer): rule shapes with signal, action,
  threshold, window and owner. Thresholds and owners wait on approval, so
  they stay null and unassigned with blockers listed.
- `GET /liveproof/audit?actor=&ref=&action=` (admin): audit filter. Ref
  matches the audit id or the target.

## Gated, with blockers

- Entitlement grant, entitlement extend, payment refund and user role change
  have no upstream route yet. The guard still refuses them without step-up
  and reason, and a stepped-up admin gets a clean 404. No fake success.
  Blocker: backend routes in the admin backend, outside this folder.
- Real auth roles, real MFA enrolment and challenge, private network and
  the private admin origin are deploy gates. Placeholder login proves the
  shape only.
- Vendor health, last successful call, cap headroom and costs need vendor
  keys through the secure vault and a billing feed at deploy.
- Flag owner, expiry and rollout cohorts need a flag registry record.
- Abuse thresholds, windows and owners need owner approval per rule.
- Reconciliation needs the vendor poller and signed webhooks at deploy. The
  queue logic here is ready for those records.

## Honest empty states

State seeds empty. Counts read zero, queues read empty with a note, spend and
vendor facts read null. Nothing is invented: no users, wins, payments or
thresholds.

## Tests

```bash
node --test --test-concurrency=1
```

Covers the read RBAC matrix for anon, viewer, operator and admin on every
read, the mutation refusal matrix on every ready mutation, gated mutation
refusals, success plus audit entry per mutation, audit filters, the
reconciliation queue kinds and drain order, vendor and flag unknowns, abuse
rule blockers, honest empty states, step-up expiry and loopback-only bind.
