# GOAT AI admin UI (local beta)

GOAT AI admin UI is local operations software to help beta operators run the
service safely with role gates, reason-required actions and an audit log.

Standalone. No dependencies. The overview, users and tiers, entitlements,
and payments screens read real account records from the public app store
named by `GOAT_LOCAL_DB` and the billing store named by
`GOAT_PAYMENTS_STORE_PATH`, plus any clearly labelled local placeholder
items. Real records are read only in admin until public app merge
protection makes write-through safe. Password material, session hashes,
provider event identifiers, and private account link identifiers are never
shown. The overview and board runs screens also read real summary history
from the local daily run folders, showing run status, fixture and selection
counts, booked slip count, checklist counts, withheld causes, and fix
attempt status. Slip codes and fixture picks are not shown on those admin
screens. Set `GOAT_DAILY_RUNS_DIR` when the daily run folders live somewhere
else. Vendor state remains local placeholder until the real providers are
wired. No invented users, wins or money. No vendor keys are read, and no
money moves here. Two local stores are durable when their paths are set.
Set `ADMIN_AUDIT_LOG_PATH` to a file path and the hash-chained audit entries
are appended to that file (one JSON entry per line, fsynced) and survive
restart. Set `ADMIN_CONTROLS_PATH` to a file path and the kill switches,
feature flags, cost feed, abuse rules, and harm controls are saved to that
file on every change and loaded again at boot. A corrupt controls file is
named in health and blocks control changes, so an engaged kill switch is
never silently reset by a bad file. Set `ADMIN_RECORDS_PATH` to a file
path and the self-exclusions, announcements, milestones, beta consent
records, local queue items and decisions, local account actions, and
sign-in and step-up lockouts are saved to that file on every change and
loaded again at boot, so a restart never hands back the password
guesses a lock had already taken away. A corrupt records
file is named in health and blocks record changes, so an active
self-exclusion is never silently dropped by a bad file. Without a path,
that part stays in memory, as before. The localhost supervisor sets all
three paths inside the admin state folder.

## Run

First run needs no terminal. With no `ADMIN_UI_LOCAL_PASSWORD_HASH` in the
environment and no hash file in the state dir
(`~/.local/state/goat-admin/admin-password-hash`, or `GOAT_ADMIN_STATE_DIR`),
the admin starts setup-only on 127.0.0.1:8789. Open it and set the admin
password twice in the panel. The server stores only the scrypt hash, in
that state-dir file at mode 0600, and the setup panel locks forever. On
later restarts the hash file is loaded when the env hash is unset. A
malformed hash file fails closed at boot and never reopens setup.
Anonymous milestones and heartbeat stay 401 in every mode.

Peter can also set his own password and restart the admin with one command,
typed in a real terminal on this machine:

```bash
node app/admin-ui/scripts/restart-local-admin.mjs
```

It asks for a password twice with the typing hidden, refuses piped input,
and hands the restarted process only a scrypt hash
(`ADMIN_UI_LOCAL_PASSWORD_HASH`). The plaintext is never printed, filed,
put on a command line or sent anywhere, so it never passes through chat.
The script proves the restart before it finishes: login page up, anonymous
milestones refused with 401, the new password logs in as `admin`. A
read-only status check needs no password:

```bash
node app/admin-ui/scripts/restart-local-admin.mjs --check
```

Hash import route, for when the operator cannot reach this machine at all:
open `tools/admin-hash-generator.html` on the operator's own device. It
runs only in that browser, makes no network calls and saves nothing. The
operator types a passphrase of at least 20 characters twice, the page
derives a key-stretched password hash (600,000 rounds, SHA-256,
WebCrypto) on that device,
and only the hash line travels back. Write that one line to the state-dir
hash file at mode 0600 and restart. Setup then stays locked, anonymous
routes stay 401, and the password itself has never left the operator's
device. The hash in transit is the residual risk, so the passphrase must
be long; the server refuses imported hashes under 100,000 rounds.

Off-port proof, no operator credential needed: boots the real admin on an
ephemeral loopback port with a throwaway in-process password (hash only
reaches the app, nothing printed), then checks anonymous heartbeat and
milestones refused with 401, hash-only login, authenticated milestones and
the first heartbeat tick. It proves the code path only, never live proof.

```bash
node app/admin-ui/scripts/proof-off-port.mjs
```

Open http://127.0.0.1:8789. Set `PORT` to use another port. The server
binds loopback only and is never public. Remote access, when Peter approves
it, goes through Cloudflare Tunnel plus Access; see
`docs/cloudflare-tunnel-access.md` (prep only, nothing created or bought).

Local placeholder accounts, one per role: `viewer`, `operator`, `admin`.
One password serves all three locally, and it is also the step-up
confirmation. Boot fails closed with a malformed hash, or with both the
hash and `ADMIN_UI_LOCAL_PASSWORD` set; with no credential at all it boots
setup-only, never open. The plaintext
variable stays for local tests only; the hash form is the one to run.
This login is a placeholder for local rehearsal only. At deploy it is
replaced by the real auth provider with role claims, MFA step-up and a
private network.

## Screens

Overview, users and tiers, entitlements, payments and reconciliation, board
runs and withheld incidents, Challenge moderation and prize fulfilment, Code
Hub moderation queue, support queue with draft approval, costs vs caps,
Trinity and Token Pass, Analytics, kill switches, audit log viewer, vendor
status, feature flags, abuse rules, harm controls, announcements, step-up
MFA. Plus the login shell.

The Analytics screen is one tab with two sub-tabs inside it. The Umami
counting sub-tab holds light aggregate counts of visits, pages, referrers,
and events. The Clarity behaviour sub-tab holds session recordings,
heatmaps, rage clicks, dead clicks, excessive scrolling, and JavaScript
errors, with deep links into Microsoft Clarity. Counting access and
recording access are separate section permissions, and the owner is
unfettered on both. No Clarity project identifier is hard coded. It
arrives through the secure configuration route as `CLARITY_PROJECT_ID`,
or through the owner setting on the Clarity sub-tab, which needs step-up
and a reason and writes an audit entry. Until the owner creates the
Clarity project at clarity.microsoft.com and supplies the identifier, the
Clarity sub-tab shows an honest not connected state naming that exact
step, and every summary count reads as unknown. On public pages the
Clarity tag loads only after analytics consent is granted and the project
is configured, with subscriber personal data, slip codes, and account
fields masked from session recording.
The support screen also carries the support operating system: 10 help
articles, macros, tags, tier routes and the rota shape.

## Rules enforced by the server

- Every API route except health and login needs a session token.
- Roles rank viewer, then operator, then admin. Viewer is read only.
  Moderation, support draft decisions and incident acknowledgement need
  operator or above. A real withheld incident from the daily run
  records can be acknowledged like a local placeholder incident. The
  acknowledgement is saved in the durable records file and overlays
  the incident status, so a restart cannot reopen it and the open
  incident count agrees with the screen. A second acknowledgement is
  refused, and a fixed incident is not open to acknowledge. Kill switches, feature flags, user tier and suspension,
  entitlement revocation, payment reconciliation and prize fulfilment need
  admin.
- Every mutation needs a written reason. No reason, no action (HTTP 422).
- Admin mutations also need a step-up confirmation within the last 5 minutes
  (placeholder MFA; real MFA plugs in at deploy).
- Ten failed sign-ins from one address inside 15 minutes, or ten
  failed step-up confirmations for one account inside 15 minutes,
  lock that path for 15 minutes. Failures older than that window stop
  counting. The refusal names the minutes left, and the lock expires
  on its own when they pass. A request that started before the lock
  cannot test its password after the lock. A successful sign-in or
  step-up clears its failure count. With `ADMIN_RECORDS_PATH` set, the
  failure counts and locks save with the durable admin records and load
  again at boot, with expired entries dropped, so restarting the admin
  does not clear a lock that still has minutes left.
- Sign-in, failed sign-in, step-up, failed step-up confirmation,
  sign-out, sign out everywhere, and a failed sign out everywhere
  confirmation each append an audit entry, so the log shows who
  entered and who tried. The attempted username is recorded, never
  the password, and a guessed password is never recorded. A written
  reason supplied with sign out everywhere is the recorded reason. Sessions expire after
  8 hours and an expired session is removed, not merely refused.
  A session also ends after 30 idle minutes, well inside its
  8 hours, and the ending is audited the same way wherever the
  dead session is found, whether a later request, a sign-out,
  the heartbeat, sign out everywhere, or the next sign-in
  discovers it, so no session vanishes from the log with no
  reason recorded. The overview board history open incident
  count reads the same joined incident list as the board screen
  and the shared counts, so an acknowledged real incident stops
  counting as open on every screen at once. Real use refreshes the idle
  clock, and the automatic heartbeat does not, because it ticks
  whether anyone is present or not. One account holds at most
  five live sessions, and a further sign-in ends that account
  oldest session, with the number ended recorded on the sign-in
  audit entry. Dead sessions, expired or idle, never count
  against that cap. The heartbeat stream ends when its session
  signs out, expires, or sits idle for 30 minutes, so counts
  never keep flowing to a dead session. Signing out everywhere
  ends every live session for the account, including the current
  one, after the password is confirmed again under the step-up
  lockout, and the number ended is audited. Nobody else is
  signed out.
- Every mutation appends a hash-chained audit entry with actor, role,
  action, reference and reason. Entries are frozen, the log is admin only,
  filterable by actor, reference and action, and has no update or delete
  route. Rewriting an entry breaks the chain and the verify route says so.
  With `ADMIN_AUDIT_LOG_PATH` set, appends are locked and fsynced so
  concurrent writers extend one chain, and a corrupt or tampered file
  fails closed: the app refuses to boot over it, the verify route returns
  503, and mutations are blocked before any state changes. The store
  adapter (`audit-store.mjs`) is the seam where Neon plugs in at deploy
  with a transactional insert; until then the Neon adapter refuses to run
  rather than falling back to memory.
- Entitlement grant, extend and revoke, credit recording, role change,
  beta cohort and founding badge need admin, step-up and a reason. No
  refunds, credit only: credit is recorded locally, no money moves here. An active self-exclusion
  blocks entitlement grants and entitlement extensions, with the
  extension denial audited, so the extension route cannot bypass
  the exclusion the grant route honours. A local entitlement whose end date has
  passed reads expired, the same derived status real public app and
  billing entitlements already carry. Revoking an entitlement that
  is already revoked or already expired is refused as already
  decided, so no settled record is decided twice. Extending an
  expired entitlement renews it from today, and extending a revoked
  one stays refused. Payment reconciliation settles a paid payment
  once. A payment that is not paid cannot be marked reconciled,
  because a pending checkout is awaiting the provider and a
  recorded credit is already settled, and reconciling a payment
  that is already reconciled is refused as already decided, so
  the first reconciliation time stands and no settled record is
  decided twice. Both refusals are audited. Credit recording
  accepts the same three settled spellings of paid that
  reconciliation accepts, so a payment recorded as success or
  successful can be credited the same way as a payment recorded
  as paid. A payment that has not settled, or whose credit is
  already recorded, cannot be credited.
- Harm controls: lower-variance first, Lottery tap gate, cooling-off.
  A self-exclusion cannot be reversed early by support or admin; the
  denial is audited. An exclusion whose end date has passed reads
  expired on the harm screen and stops counting as active in the
  shared counts, the same end the entitlement grant block already
  honours. A second active exclusion for the same user is refused
  and audited, so the record never splits. Starting an exclusion
  for a real public app user is refused as read only with the
  denial audited, never as user not found, because write-through
  is held until public app merge protection is proven.
- Abuse rules carry a threshold, action and owner. Applying one needs the
  threshold met and writes an audit entry. Suspend needs admin plus step-up.
  The abuse flag and its effect on the local user record save with the
  durable admin records, so a suspension, throttle, or warning survives
  restart instead of silently reverting.
- Costs read a labelled FinOps feed shape (vendor, spent, cap, currency,
  period, source, asOf). Warn at 80 percent of cap, breach at 100 percent,
  with alerts and cost per paid user. No feed line means spend is unknown,
  never guessed. Invalid feed lines are reported, not dropped silently.
- Feature flags carry an owner, expiry and rollout cohort. Expired,
  expiring and unassigned flags alert on the flags screen. A flag whose
  expiry has passed reads expired and not effectively enabled, whatever
  the stored switch says. Enabling it again is refused and audited
  until the expiry is extended in the same change. Disabling an
  expired flag stays allowed.
- Support drafts: operators prepare, only the owner role (admin, stepped
  up) approves or rejects. When GOAT_LOCAL_DB is set (the supervisor
  exports it to both processes), the queue lists real user threads from
  that shared store and send delivers the reply into the user thread
  under its reference. Placeholder items stay queued-not-sent, admin
  without the store says it is not joined, and a corrupt store returns
  503. There is no auto-send path.
- Beta consent records need the one tick box for all consent
  (legalAccept true) plus a consent version. Anything else records
  nothing.
- Community announcements are read-only with replies disabled. Challenge
  prize fulfilment is blocked until the prize budget gate opens.
- Challenge queue join (B39): with `GOAT_LOCAL_DB` set, real Challenge
  entries from the public app store reach the moderation queue with legs
  and decision history. One decision only, a second returns 409, and a
  rejected entry stops counting on the public leaderboard. Without the
  store the queue says it is not joined, and a corrupt store returns 503.
- Account record join: with `GOAT_LOCAL_DB` set, real users, legal consent
  records, founding rows, trial state, local checkouts, and local
  entitlements reach the admin screens. With `GOAT_PAYMENTS_STORE_PATH`
  set, billing checkouts, billing entitlements including queued passes,
  and the mismatch queue join the same screens. The localhost supervisor
  exports the billing path beside the public app store for both
  processes. Real records are read only, and a mutation aimed at one
  returns 409 after the normal role, step-up, and reason gate, with the
  denial written to audit. Placeholder records stay labelled and mutable
  for rehearsal. Without either path the screens say they are not joined.
  A corrupt account store returns 503 on the account routes and makes
  health account counts unknown, never zero.
- The public app carries no admin route, import or credential. A test
  scans it. Locally the admin server binds loopback only.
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
  `/api/audit` and `/api/audit/verify` (admin, filter by actor, reference,
  action), `/api/vendors`, `/api/feature-flags`, `/api/abuse-rules`,
  `/api/harm`, `/api/announcements`
- Mutations, all reason-required and audited:
  `POST /api/kill-switches/:name`, `POST /api/feature-flags/:name`,
  `POST /api/users/:id/tier`, `POST /api/users/:id/suspend`,
  `POST /api/users/:id/role`, `POST /api/users/:id/beta-cohort`,
  `POST /api/users/:id/founding-badge`, `POST /api/users/:id/beta-consent`,
  `POST /api/entitlements/grant`, `POST /api/entitlements/:id/extend`,
  `POST /api/entitlements/:id/revoke`, `POST /api/payments/:id/reconcile`,
  `POST /api/payments/:id/refund`,
  `POST /api/board-runs/incidents/:id/acknowledge`,
  `POST /api/challenge/moderation/:id`,
  `POST /api/challenge/prizes/:id/fulfil` (prize budget gate),
  `POST /api/code-hub/moderation/:id`,
  `POST /api/support/report-problem`, `POST /api/support/:id/draft-prepare`,
  `POST /api/support/:id/draft-approve`, `POST /api/support/:id/draft-reject`,
  `POST /api/support/:id/send` (delivers into a real user thread when joined, queued-not-sent for placeholders),
  `POST /api/abuse-rules/:id/apply`, `POST /api/abuse-rules/:id`,
  `POST /api/harm/controls`, `POST /api/harm/self-exclusions`,
  `POST /api/harm/self-exclusions/:id/reverse` (never early),
  `POST /api/announcements`, `POST /api/costs/feed`,
  `POST /api/local-placeholder/queue-item`
- The exported `ROUTES` manifest is the RBAC contract. Tests iterate it and
  prove anonymous and under-role callers are refused on every route.

## Tests

```bash
node --test
```

Covers the RBAC manifest on every route, privilege escalation attempts,
step-up expiry, reason required on grant, refund, kill switch and role
change, hash-chained audit with filters and tamper detection, durable
file audit across restart with corrupt-file refusal and concurrent-append
single-chain proof, owner-only
support approval with no auto-send, the support operating system, FinOps
warn and breach thresholds, flag owner and expiry alerts, abuse rule
application, harm controls and early-reversal refusal, founding badge,
beta cohort and consent, read-only announcements, the prize budget gate,
private admin separation from the public app, honest empty state, screen
presence and mobile layout rules. These suites also run in App CI through
`npm run test:liveproof`.

## Deploy notes

Vendor status lists every placeholder with the env var name its key will use.
Keys plug in through the secure vault at deploy, never in code, chat or logs.
Sessions move to the real auth provider, and the surface stays off the
public internet.

Deployed administrator starts through `app/admin-main.mjs`. That
composition root loads the Neon subscriber snapshot before boot and
injects administrator audit, controls, records and the named support,
Challenge, Code Hub and account joins through the same storage seam as
the public application. Staging and production refuse local or memory
administrator storage. Local development storage keeps an explicit
local development label in health. Named local audit, controls,
records, public database and payments paths refuse beside snapshot
storage because they would split truth. Access, agent repair, incident
queue, autonomous operations and Paperclip mappings load through the
same snapshot as singleton store documents, and their local paths
refuse beside any snapshot mode. Health reports mode, label, version,
cutover counts, the five snapshot stores, zero durable memory stores
when the snapshot itself is durable and all five counted as memory in
local development memory mode, and the single-writer limit. One active
writer only is allowed across public and administrator processes until
per-record updates land. A second writer fails closed on version
conflict and must restart to reload stored state. A corrupt store
document fails health closed and is never reset to empty by an
unrelated commit. Administrator sessions are the one named memory
exception, with expiry and revocation, because restart ending
sessions is a safe failure.

## Operations and accountability console

The operations screen joins one dated run record across acquisition,
enrichment, GOAT, Oracle, Arbiter, slips, booking, delivery, and
scoring, with internal monitoring for the failure loop, model
routing, Token Pass allowance, queues, backups, scheduled jobs,
security events, payments operations, and aggregate accounts, and
external monitoring for the public surface, bookmaker routes, vendor
health, delivery channels, and payment webhooks. Missing or stale
records read as missing or stale, never green. Slip codes, picks,
and subscriber identity are never shown by default. Every view and
action writes an append-only audit entry. Granular restriction
toggles control identity visibility, export, personal record
opening, role scope, alert routing, and external sharing, with safe
defaults and automatic expiry. Personal record opening needs a
permitted purpose and a case reference. Export needs the export
toggle, a purpose, a case reference, and a second approver.
Demonstration mode uses invented data and is marked on screen.

The instant auto-repair router assigns every detected break to a
default repair route by break class. Deterministic code repairs known
safe faults with no model. Joining plumbing code defects go to the
maker model with a separate checker model on hard cases. Analysis
failures go to the failure loop maker. Presentation faults go to flash
models with numeric grounding checks. Subscriber facing faults
escalate to the strongest chat model. Escalation moves one rung up on
low confidence, checker disagreement, repeated failure, or board
blocking severity, and it ends with Peter when authority runs out.
Auto-repair may restart, retry, requeue, rebuild derived records, fix
joining plumbing, and add regression tests. It may never change Oracle
code, Arbiter behaviour, bans, slip fences, Free Trial value, headline
odds bands, money movement, credentials, or standing rules. Those
repairs refuse, name the exact blocker, and wait for Peter approval.
Every detection, assignment, repair, test result, refusal, and
rollback writes a God Mode audit trail entry. A repair becomes merge
ready only after targeted tests pass, it joins the serial queue in
named order, it merges only on an exact head gate pass, and failed
tests roll it back.

Detection is automatic. The incident auto-caller sweeps the joined
operations records on a timer and raises withheld board, preflight
failure, health port failure, sequencer death, gate failure, booking
journal mismatch, missing delivery receipt, coverage collapse, vendor
error spike, model cap or timeout, and scoring anomaly into one
durable serial queue with trigger, target, task, touches, severity,
and evidence references. No operator call is needed. Duplicate
detector firings, retries, and restarts produce one task under one
execution lease. A forbidden touch refuses before dispatch and waits
for Peter. Every raise, queueing, refusal, dispatch, handover, and
outcome writes an audit entry, and Slack is the only alert channel.

The dispatcher never stops. Standalone, it passes each formed task
to the Herdr worker and reviewer build as built. Connected, it keeps
passing formed tasks to the Paperclip Chief Executive Officer to
execute and manage, with full scope inside the Herdr and repair
subsystem and the forbidden touch and Peter approval protections
still enforced by the tools. The handover seam is prepared only
until the interface scope is approved and Paperclip is provisioned,
so connected mode without an approved seam queues honestly by name
and never fakes a handover. On disconnect, new and unacknowledged
tasks fail back to standalone execution after five minutes without
heartbeat, board blocking tasks escalate to Peter on Slack at two
minutes, and acknowledged in-flight tasks read unknown rather than
being yanked back mid-flight. Agent runtime choice belongs to
Paperclip, so God Mode stays runtime neutral.

## Agents and APIs section

The dedicated Agents and APIs section is managed by Herdr. Herdr keeps real worker and reviewer agent terminals in its background server, reports whether each agent is working, blocked, done, idle, or unknown, and exposes a command line interface and a local socket application programming interface over the same control surface. The dashboard server calls the Herdr command line program with argument arrays and no shell, after role based access checks, and writes an audit entry for every view and action. The local Herdr socket is never exposed by the dashboard.

The section shows tokens used today, one row per agent with plan and state, session and weekly allowance bars with reset times, Vercel Token Pass session and monthly allowance, automatic model routing by job class, the auto-repair dispatch board, and the worker and reviewer flow. Worker and reviewer kinds differ so review is independent. Prompts are short and child-like, instructions are slim, a simplicity follow-up is asked on everything, independent review is required on most things, and ambition is maximum on outcome with minimum complexity in method.

Auto-repair dispatch goes through the standing repair router first. A repair touching Oracle code, Arbiter behaviour, bans, slip fences, Free Trial value, headline odds bands, money movement, credentials, or standing rules refuses before any Herdr pane opens and waits for Peter approval. A permitted repair opens a Herdr workspace, starts the worker agent in the root pane, splits a reviewer pane where review is required, starts the reviewer agent, and prompts both. Slack is the only push channel. Sound goes only to an individual user whose role based access assignment permits the agents section, never globally.

Herdr and repair remain as built, in dual mode with a single execution lease per task. The dispatcher never stops detecting, queueing, and forming tasks. Standalone, the repair agent executes itself through Herdr, including deterministic restart, retry, requeue, and rebuild actions and agent repair with worker and reviewer pairing. Connected through the Model Context Protocol server, the dispatcher keeps passing each task and defined function to the Paperclip Chief Executive Officer to execute and manage, with task-by-task acknowledgement. The Chief Executive Officer holds full scope inside the Herdr and repair subsystem without operator role, step-up, or reason gates on subsystem functions. The tools themselves still refuse forbidden touches and stop boundary, money, credential, and standing rule matters for Peter. Runtime, model, adapter, org chart, budgets, and routines inside Paperclip are Paperclip decisions, so God Mode names none of them for connected execution. On disconnect, board-blocking tasks escalate to Peter on Slack after two minutes without heartbeat, new and unacknowledged tasks fail back to the repair agent after five minutes, and acknowledged in-flight tasks read unknown rather than being yanked back. Peter can force either mode. Handover, failback, and forced changes audit and send Slack notice where the Slack route is wired. Detection covers a withheld board, health failure, booking mismatch, delivery failure, vendor error spike, and scoring anomaly. Detected repairs enter a serial queue persisted in `agent-repair.json` beside the other local admin state, or at `ADMIN_AGENT_REPAIR_PATH` when that path is set. A corrupt queue file blocks repair mutation and reads corrupt in health. It is never reset silently. The daily repair score counts the real audit record for the Nigerian calendar day.

Paperclip is not set up yet. One server will host isolated Docker stacks with separate networks, volumes, databases, environment, secrets, resource limits, and domains. One shared private network joins only the God Mode server and the Paperclip server. The Paperclip interface stays private, and the GOAT Model Context Protocol endpoint is reachable only from the Paperclip stack, never publicly. Peter approved building the Model Context Protocol server and dual-mode handover against a fake Paperclip on 23 December 2026. The fake simulator is proof only and is never presented as real Paperclip. Standalone remains the default executor: task creation defaults off for every class, no Paperclip address or credential is read by the local server, no MCP principal resolver is configured by default so POST /api/mcp refuses anonymous and wrong identity calls and audits each refusal, and no agent gains new power until real Paperclip is provisioned, connects through secure capture on the shared private network, and handover proof passes live. Incident to task to run mappings can persist through `ADMIN_PAPERCLIP_MAPPINGS_PATH`, which the localhost supervisor sets inside the admin state folder. Provisioning stays sequenced: isolated deployment first, read-only sync proof second, then one low-risk task class. The board token is captured through the secure credential route at setup and never enters this repository, the browser, a log, or a task body.

The Model Context Protocol server at POST /api/mcp exposes the Herdr and repair subsystem wholly to the Paperclip Chief Executive Officer: queue, incidents, workspaces, panes, sessions, worker and reviewer activity, attempts, escalation, proof, evaluations, model routes, receipts, audit slice, dispatch, prompt, pause, resume, stop, retry, requeue, tests, outcomes, prompt templates, and ship and deploy through the existing pipeline. It never exposes raw shell, database, Docker, arbitrary commands, credentials, money movement, or standing rule changes. Every call audits, including anonymous refusals, unknown methods, and malformed requests. Slack escalation state reads delivered only with a router receipt; a dead letter, a quiet-hours hold, and an unwired channel each read by name. Paperclip write actions start Ask first and destructive actions start Off before any agent receives the connection, while the GOAT tools still enforce forbidden touches and Peter approval matters themselves. Read routines report anomalies to the Chief Executive Officer and never duplicate GOAT production schedules. Paperclip notifications stay off so Slack remains the only operator alert channel. Peter decided the Chief Executive Officer may ship and deploy an allowed repair automatically after independent review, exact head gate, tests, and health proof, with a Slack notice to Peter. That tool still starts Off until provisioning policy is set on the GOAT server.

Herdr must be installed and running on the machine for live sessions. Until then the section reads not installed or not running and invents no agent. Token Pass must be purchased by Peter decision and its scoped key captured through Secure Vault before allowance figures can be live. Until then the allowance view reads not purchased with planned budget shares shown. No credential value belongs in this repository, a prompt, a log, or chat.

## Autonomous operations phase one

Phase one is the operations core only, approved by Peter on 23 December 2026. The morning sweep reads God Mode operations records, pipeline stage states, delivery receipts, vendor health and support cases with subscriber identity hidden, and forms deduplicated tasks with evidence references only. The security sweep reads local dependency manifests and recorded advisories only. It installs nothing and invents no advisory; without a recorded advisory source that source reads unknown. The analytics quality note scores each board on hit rate against claimed confidence, closing line value, coverage beside quality and calibration, with unknown where records are missing. Documentation currency checks create a task when a shipped operations route is missing from this document. The daily digest record covers board state, incidents, repairs, spend and blocked on Peter items, with honest unknown or not purchased spend. The digest is a record only and claims no delivery.

Autonomy is enforced in code. Reading records, creating deduplicated tasks, the quality note, documentation tasks and the digest record are automatic inside the fences. Price changes, public posts in Peter name, partnership outreach, user offers, advertising spend and contract changes ask first. Money movement, credentials, standing rules, Oracle code, Arbiter behaviour, subscriber identity and legal commitments are Peter only with no agent path. An unlisted action fails closed to Peter only. Tasks carry evidence references only, never slip codes, picks, subscriber identity or secrets. Deduplication survives rerun and restart. Missing or stale evidence reads unknown or stale, never green.

Peter decided the timing on 23 December 2026: routine morning sweep at 06:30 Nigerian time after board delivery, daily digest at 20:00 Nigerian time after scoring, and board-blocking incidents immediate at any hour through the incident auto-caller. Digest numbers are final after scoring. An unscored board is named unscored and is never estimated. A digest record formed before 20:00 reads provisional until the 20:00 digest.

Board production has absolute priority. The sweep pauses explicitly inside the early pass window and the main pipeline and delivery window, and when the one minute load average is above eight. The pause is named in sweep and digest state, and a paused sweep creates no tasks. Repair execution stays the existing Herdr and Repair dual mode. The Chief Executive Officer task seam is the merged Paperclip seam: standalone the repair agent executes itself, connected the dispatcher keeps passing formed tasks to the Chief Executive Officer under one execution lease per task. No fake Paperclip server is built in this phase and no fake contract is presented as approved. Growth, customer, finance and partnership department agents are not built in phase one.

Operations routes documented for the currency check: `/api/home`, `/api/operations`, `/api/operations/demo`, `/api/operations/restrictions`, `/api/operations/restrictions/:name`, `/api/operations/personal-record`, `/api/operations/export`, `/api/operations/injected-failure-proof`, `/api/operations/auto-repair-proof`, `/api/operations/auto-repair`, `/api/operations/incident-queue`, `/api/operations/incident-sweep`, `/api/operations/autonomous`, `/api/operations/autonomous-sweep`.
