# Deploy: Coolify on Hetzner, domain usedefter.app

> Superseded note, 23 December 2026: the settled host wording below is superseded by C-10 and C-18 in `docs/canonical-decisions-2026-12-23.md`. One server with Docker and Coolify isolated stacks and Cloudflare edge is accepted. Provider, size, and exact total are blocked on load figures and exact quotes for Euronodes Lisbon with burn in beside Hetzner fallback. This guide is rewritten as the buy day runbook before buy day. Until then, read the host, price, and location lines below as history, not instruction. Nothing here authorises spend.

Settled 17 Dec 2026. Domain usedefter.app at Cloudflare, $8.20 first
year, $14.20 renewal, free privacy, not bought yet. Host: one Hetzner
VPS for all projects, Docker plus Coolify, CPX22 Helsinki, 2 vCPU,
4 GB, 80 GB, about EUR 20.39 a month with backups before VAT, inside
the EUR 25 cap. Peter held purchase and deploy on 17 Dec 2026: hold
everything until he says buy. Nothing in this file authorises spend.

Live payments stay off. First deploy runs test mode only. Live money
waits for entity, counsel sign-off and Paystack compliance.

## What is already proven without buying

- Localhost app on 8788 answers HTTP 200, health returns ok true,
  supervisor restarts the app after a crash. Admin on 8789 is not
  supervised and fails closed without ADMIN_UI_LOCAL_PASSWORD_HASH, so it
  answers only after Peter starts it with his own password. Down is
  the safe state, never a reason to invent one.
- Production mode fails closed: with GOAT_ENV or NODE_ENV set to
  production and any required slot missing or placeholder shaped,
  the app refuses to start. Tested in
  app/public-app/test/deploy-proof.test.mjs.
- Security headers ship on every response. HSTS ships only in
  production, where TLS ends at the edge.
- Phone-ready check: `node deploy/phone-ready-check.mjs` proves
  health, viewport meta, charset and page weight. It does not prove
  a real phone. That needs the public URL.
- Config shape proof: `node deploy/validate-config.mjs` checks
  non-root user, staging default, volume, healthcheck, no public
  admin and no secret values, with no server. A rollback manifest
  JSON can be passed as an argument; both digests must be pinned.
  The CLI defaults to a public target and refuses while
  security.txt still carries the placeholder contact on
  example.invalid (Q101). `node deploy/validate-config.mjs
  --local-beta` passes locally and labels the result as not a
  public deploy. A real monitored mailbox on the bought domain
  is what turns the public check green; no mailbox is invented
  in the repo.
- Fresh-boot proof: `node deploy/proof-local.mjs` boots the app on a
  spare port with a temp database, registers, signs in, reads the
  board, checks chat billing gate, backs up both state files
  (local-db.json and payments.json) with checksums, restores them
  onto fresh paths into a second boot, signs in on restored state,
  proves a torn copy is refused at boot, then rolls back to the
  previous good copy. Every stop in the proof is SIGTERM and must
  exit 0. The proof boots with an allowlisted environment (PATH
  plus its own staging shape and temp paths), so live vendor keys,
  the live-vendor flag, a production mode or real board paths in
  the caller shell never reach it. It takes a free port per run,
  refuses health from a child that already exited, times out hung
  calls and stops at the first failed step.
- One-command setup: `node app/beta-ops/scripts/setup-local.mjs`
  boots the app the same fail-closed way, with an allowlisted
  environment, temp state paths and a free port per run, and
  accepts health only as the local no-money shape from its own
  child. A production mode, live vendor flag or real state path
  in the caller shell never reaches the setup boot.
- Graceful stop: node is PID 1 in the image, so the app installs
  its own SIGTERM and SIGINT handler. First signal closes the
  listener, answers new work 503 draining, lets in-flight requests
  finish, force-closes stragglers at 8 seconds and exits 0. A
  second signal exits at once. Compose stop_grace_period is 15s
  and the config validator refuses a grace under 10s or a
  shell-form CMD, which would swallow the signal. A redeploy or
  rollback stop therefore drains instead of hard-killing a
  checkout or webhook mid-write.

- Vendor calls are time bounded: 10 seconds default, 5 for the
  rate limiter and error capture, 15 for R2 and payment provider
  calls, 60 for model generation. A hung vendor fails closed in
  the existing shapes, the limiter denies, a hung checkout
  initialize commits nothing, and a hung verify leaves the
  checkout pending for the next poll. A redeploy drain therefore
  never waits on a vendor that will never answer.

Not proven until buy day: Docker image build (this VM has no
Docker), container on the Hetzner host, public TLS, real phone,
webhooks from Paystack and Telegram, DNS.

## Buy day, in order, one sitting

Pause points are Peter steps. The agent drives, Peter enters codes and
payment himself. No secret ever goes in chat.

1. Cloudflare domain. Sign in to Cloudflare, pause on OTP. Register
   usedefter.app, 1 year, no upsells. Pause at checkout total:
   expect $8.20 first year. If the total differs, stop and ask
   Peter. Pay, pause on bank OTP or 3D Secure. Verify: registrar
   lock on, auto renew on, privacy on, expiry one year out.
   Cloudflare nameservers are required, which suits the edge plan.
2. Hetzner account. Create account with Peter real name and Nigerian
   billing address, no VPN. Currency euro, fixed at signup. Add
   payment method, pause on bank OTP. Identity check may appear:
   government ID or advance payment, Peter only, prefer ID route.
3. Hetzner server. Project defter-prod. Add SSH public key first
   (the agent supplies public key text only). Create CPX22 Helsinki
   HEL1, Ubuntu 24.04 LTS, backups on, IPv4 on, name defter-app-1.
   Pause at monthly total: expect EUR 20.39 before VAT. If Helsinki
   creation is blocked, try Nuremberg once at EUR 23.99 with
   backups. If both block, stop and report. Never buy a bigger plan
   above cap without Peter.
4. Harden. SSH key only, password login off. Firewall: 22, 80, 443
   only. Coolify ports 8000, 6001, 6002 never stay public. Automatic
   security updates on, fail2ban on SSH, log rotation on. Server
   timezone UTC, product times stay Africa/Lagos.
5. Coolify install. Read the installer before running it. Create the
   admin account immediately: first visitor to the registration page
   becomes admin, so it must never sit open on a public IP. Put the
   dashboard behind its own HTTPS hostname with a strong password,
   then firewall the direct ports.
6. DNS at Cloudflare. A record @ to server IPv4. AAAA @ to IPv6 if
   the proxy listens on IPv6. CNAME www to usedefter.app. CAA record
   limiting issuers to letsencrypt.org. Email records (SPF, DKIM,
   DMARC) come with the Resend setup, staged. DNSSEC on. Wait for
   propagation before asking Coolify for a certificate: .app refuses
   plain HTTP in browsers, so certificate order matters.
7. Deploy. New Coolify resource from deploy/docker-compose.coolify.yml,
   domain usedefter.app, port 8788. Set env values in Coolify
   secrets only, names in the contract below, values pasted by Peter
   from Secure Vault or typed by the agent from the vault route, never
   in repo, image or chat. GOAT_ENV stays staging for test mode.
   Deploy, watch build logs, health check on /health must pass.
8. Board sync. Engine stays on this VM. After the morning gate
   passes, publish the signed bundle into the app volume at
   /data/board/signed-bundle.json (GOAT_BOARD_DIR), with the board
   date, category version, thirteen category rows, and the codes
   and verdicts documents inside the signed payload. Withheld
   board publishes withheld state, never yesterday codes as today.
   Proof: test bundle shows new date within 5 minutes, and a
   forged, stale or unsigned bundle reads unknown with no codes.
9. Admin, never public. No admin domain in Coolify. Reach admin
   through Cloudflare Tunnel plus Access with Peter identity only.
   Proof: admin hostname refuses anonymous access, Peter passes.
10. Telegram. Bot token goes in Coolify secret env
    (TELEGRAM_BOT_TOKEN). The vault bridge is VM-only and must not
    be the VPS route. Set webhook to the public URL with the secret
    token header, prove one update end to end.
11. Phone proof, Peter phone. usedefter.app opens with padlock,
    register, board loads, chat answers, Paystack test checkout and
    verify, admin refused without Access. Screenshot each step.
12. Rollback drill same day. Redeploy previous image digest in
    Coolify, watch the old container log the drain and exit 0
    inside the grace period, health passes, board still today,
    then roll forward.
    Backup check: Hetzner backup exists, app volume snapshot taken,
    restore into a spare resource once.

Costs on buy day: domain $8.20 once for year one. Hetzner bills in
arrears, hourly to monthly cap, EUR 20.39 a month with backups
before VAT. No other spend. Vendor free tiers carry the rest until
launch gates.

## Env contract

Names only. Values live in Secure Vault and Coolify secrets. The deploy proof tests scan all shipped app source recursively for
env reads, test folders excluded, and fail if a name is missing
from this list. The image copies all of app, so the scan must too.

Required before GOAT_ENV flips to production (app refuses to start
without live-shaped values): CLERK_SECRET_KEY,
NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY, CLERK_WEBHOOK_SECRET,
DATABASE_URL, PAYSTACK_SECRET_KEY, NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY,
BACHS_API_KEY, BACHS_API_URL, BACHS_WEBHOOK_SECRET, GEMINI_API_KEY,
TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET.

Runtime: HOST, PORT, BASE_URL, GOAT_ENV, NODE_ENV, APP_ENV,
ENVIRONMENT, GOAT_BUILD_ID, GIT_SHA, GOAT_ALLOW_LIVE_VENDORS,
GOAT_ALLOW_SIMULATE, GOAT_BOARD_CHAT_ENABLED,
GOAT_SERVICE_USER_ID
(service context uuid for Neon provisioning, not a secret;
production with DATABASE_URL set refuses to boot without it),
GOAT_BOARD_IDENTITY_URL, GOAT_BOARD_IDENTITY_SECRET (board
identity publish route, secret through vault env only).
SUPPORT_RESPONSE_WINDOW_HOURS is optional: set it only when the
support response window and staffing rota are decided. Unset, the
cancellation and credit desk copy says plainly that the window is
not published yet.

Signed board bundle, required in deployed mode: the board feed
reads `signed-bundle.json` from GOAT_BOARD_DIR and nothing else.
BUNDLE_SIGNING_PUBLIC_KEY is the public half only, set through
Coolify secrets. BUNDLE_SIGNING_KEY_ID names the expected key.
GOAT_BOARD_REQUIRE_SIGNED set to 1 forces signed only reading in
any mode. A forged, stale, expired, unsigned or wrong category
version bundle reads unknown and serves no codes. The full
operations preparation, provider burn in, isolated stack rules,
migration, backup, rollback and alert steps live in
deploy/OPS-RUNBOOK-W0-06.md.

Board identity producer: GOAT_BOARD_IDENTITY_URL (internal publish endpoint), GOAT_BOARD_IDENTITY_SECRET (shared secret, secret env only, never in repo or chat).
Subscriber storage: GOAT_STORAGE_MODE (neon in staging and
production, local-development only for labelled local work),
GOAT_DB_SERVICE_USER_ID (uuid service context for Neon subscriber
storage, a config name and not a secret), and
GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH (local development file only,
refused beside Neon and in deployed mode).
State paths: GOAT_LOCAL_DB, GOAT_PAYMENTS_STORE_PATH, GOAT_BOARD_DIR,
GOAT_RUNS_DIR (daily-runs folder the public record reads scores
from, CP-07 and CP-20), GOAT_DELIVERY_LEDGER_PATH (optional private
path to the delivery ledger the admin operations wall reads for
channel receipts, with codes and chat identifiers stripped), and
GOAT_BACKUP_MANIFEST_PATH (optional private path to the backup
manifest the admin operations wall reads for backup record state),
and GOAT_KILL_SWITCH_PATH (shared kill-switch file the admin writes
and the public app reads fresh per gated request; health features
default open, unknown names and a corrupt file read engaged, and a
payment webhook stays open so a paid grant still lands),
GOAT_FEATURE_FLAGS_PATH (shared feature-flag file the admin
writes and the public app reads fresh per gated request; a separate
file from the kill switches so the two toggles never overwrite each
other, built surfaces default on, unbuilt surfaces default dark, an
unknown name and a corrupt file read off, a kill switch beats a
flag, and a payment webhook stays open so a paid grant still lands),
and GOAT_ANNOUNCEMENTS_PATH (shared announcement store the admin
writes and the public app reads fresh per request; a missing or
empty store serves the frozen service-fact list, a corrupt store
serves empty with a repair note and writes refuse).

Vendors, optional until their gate: CLERK_API_URL, CLERK_ISSUER_URL,
CLERK_AUTHORIZED_PARTIES, PAYSTACK_API_URL,
NEON_SQL_URL, GEMINI_API_URL, GEMINI_CHAT_MODEL,
GEMINI_LIVE_SCORES_MODEL, GEMINI_MODEL, GEMINI_AVAILABLE_MODELS,
GEMINI_CHAT_FALLBACK_MODEL, GEMINI_HELPER_PATH,
GEMINI_HELPER_TIMEOUT_MS, DEEPSEEK_API_KEY, DEEPSEEK_API_URL,
DEEPSEEK_MODEL, TELEGRAM_API_URL, RESEND_API_KEY, RESEND_FROM,
UPSTASH_REDIS_REST_URL, UPSTASH_REDIS_REST_TOKEN, SENTRY_DSN,
UMAMI_URL (set to https://gateway.umami.is for server events,
never the cloud.umami.is script host), UMAMI_WEBSITE_ID,
UMAMI_HOSTNAME (domain registered for the website), CLARITY_PROJECT_ID
(short alphanumeric Microsoft Clarity project identifier, public tag
loads only after analytics consent), R2_ENDPOINT, R2_BUCKET,
R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_KEY_PREFIX.

Gemini models: user chat defaults to gemini-helium at medium
thinking, with gemini-3.5-flash-lite only as a labelled fallback on
429, 503 or timeout. GEMINI_CHAT_MODEL overrides chat only. Live
scores default to Flash-Lite through GEMINI_LIVE_SCORES_MODEL, with
legacy GEMINI_MODEL still honoured there. GEMINI_AVAILABLE_MODELS
names the available model catalogue the latest model rule resolves
from at call time, and GEMINI_CHAT_FALLBACK_MODEL overrides the
labelled chat fallback model. Leave all of them unset for the
decided defaults.

Local and test only, never set on the VPS: GOAT_LOCAL_WEBHOOK_SECRET,
GOAT_LOCAL_CONFIRM_SECRET, GOAT_TEST_EMAIL, GOAT_TEST_CLERK_SESSION_ID,
GOAT_TEST_USERS, GOAT_REPORT_RUN_DIR, GOAT_REPORT_DATE,
PAYSTACK_HELPER_PATH,
CHROME, CHROME_PATH, LEDGER_KEY, PROMISES_CONFIRM_SECRET.
Local report proof in app/backend, which refuses to start in
production: GOAT_TEST_USERS (test user tiers as JSON, a stand-in
for real sign-in), GOAT_REPORT_RUN_DIR (folder holding the local
report files), GOAT_REPORT_DATE (report date, defaults to the
run folder name).

Admin, loopback only, never in the public compose file:
HERDR_BIN, HERDR_SESSION and HERDR_WORKSPACE_CWD are optional and
local to the admin machine only. HERDR_BIN names the Herdr command
line program and defaults to herdr on the path. HERDR_SESSION names
the Herdr session and defaults to the default session. The setting
HERDR_WORKSPACE_CWD names the folder a dispatched repair workspace
opens in and defaults to no folder override. None of the three is a
secret, none installs anything, and with Herdr absent the agents
section reads not installed or not running and invents no agent.
ADMIN_UI_LOCAL_PASSWORD_HASH (scrypt) is the normal credential, so
the running process never holds the plaintext. ADMIN_UI_LOCAL_PASSWORD
is accepted for local tests only, and boot refuses both at once.
With neither set, the hash file is the credential:
ADMIN_UI_LOCAL_PASSWORD_HASH_FILE overrides its path, default
admin-password-hash inside GOAT_ADMIN_STATE_DIR. With no hash file
either, boot serves the first-run setup panel only, on loopback,
and the panel locks forever once the password is set. A malformed
hash file fails closed at boot and never reopens setup. The value is
Peter-held, never in repo, image, chat or logs.
ADMIN_UI_LOCAL_PASSWORD_HASH_FILE is optional: it points at the
state-dir hash file when the default path inside GOAT_ADMIN_STATE_DIR
is not used. The file holds a hash only, at mode 0600, never a
plaintext value, and a malformed file fails closed at boot.
ADMIN_AUDIT_LOG_PATH is optional: set it to a private file path for
the durable hash-chained audit log. When GOAT_ADMIN_STATE_DIR is set
and no audit path is named, audit.jsonl inside the state folder is
used. Audit retention is append only for at least 365 days by
default, ADMIN_AUDIT_RETENTION_DAYS may raise the floor, and
deletion is disabled in the admin surface. Archive only after
export and chain verification. A corrupt audit file fails closed.
ADMIN_ACCESS_PATH is optional: set it to a private file path and
access grants, denied attempts, restriction toggles, export
records, notification registry, alerts, receipts, dead letters and
the quiet queue survive restart. When GOAT_ADMIN_STATE_DIR is set
and no access path is named, access.json inside the state folder
is used. A corrupt access file blocks mutations and is named in
health. ADMIN_UI_ACCOUNT_PASSWORD_HASHES and
ADMIN_UI_ACCOUNT_TOTP_SECRETS are secure configuration maps keyed
by username. A per account hash replaces the shared secret for
that account. TOTP secrets are enrolment material from secure
capture only, never repo, chat, logs or audit detail. An account
without its own credential or MFA reads as a named blocker.
ADMIN_CONTROLS_PATH is optional: set it to a private file path and
the kill switches, feature flags, cost feed, abuse rules, and harm
controls load from it at boot and every change is written back
atomically before its audit entry, so control settings survive a
restart. Leave it unset for in-memory only. A corrupt or
wrong-shaped controls file blocks control changes and is named in
health, instead of silently resetting an engaged kill switch to
its default.
ADMIN_RECORDS_PATH is optional: set it to a private file path and
the self-exclusions, announcements, and milestones load from it at
boot and every change is written back atomically, so those records
survive a restart. Leave it unset for in-memory only. A corrupt or
wrong-shaped records file is named in health instead of silently
resetting the records.
ADMIN_AGENT_REPAIR_PATH is optional: set it to a private file
path and the serial auto-repair queue survives restart with mode,
executor, and lease state. Leave it unset and the queue sits beside
ADMIN_RECORDS_PATH when that is set, otherwise in memory only. A
corrupt queue file blocks repair mutation and is named in health.
PAPERCLIP_CONNECTED is optional and defaults unset, meaning
standalone Herdr repair executes itself. Set it to 1 only after
Paperclip provisioning, secure capture, read-only sync proof, and
single-class handover proof pass, with the handover seam injected
server side. It is a mode switch, never a credential, and connected
mode without an injected seam queues honestly by name.
ADMIN_INCIDENT_QUEUE_PATH is optional: set it to a private file
path and the incident auto-caller queue survives restart, so a
detected break is never lost or dispatched twice after a crash.
Leave it unset and the queue sits beside ADMIN_RECORDS_PATH when
that is set, otherwise in memory only. A corrupt queue file blocks
queue mutation and is named in health. ADMIN_AUTONOMOUS_SCHEDULE is optional: set it to 1 and the
autonomous operations routine runs on Peter timing, morning sweep
at 06:30 Nigerian time after board delivery and daily digest at
20:00 Nigerian time after scoring, each once per Nigerian
calendar day. Board-blocking incidents raise immediately at any
hour through the incident auto-caller and never wait for the
routine. Leave it unset for manual sweep only.
ADMIN_AUTONOMOUS_OPS_PATH is optional: set it to a private file
path and autonomous operations phase one tasks and digest records
survive restart, so deduplication holds across a crash. Leave it
unset and the store sits beside ADMIN_RECORDS_PATH when that is
set, otherwise in memory only. A corrupt store file blocks sweep
mutation and is named in health. GOAT_SECURITY_ADVISORIES_PATH is
optional: it points at a recorded advisories JSON file, a list of
objects with id, package, fixedIn, severity and ref. The security
sweep reads local manifests and that recorded list only. Leave it
unset and the advisory source reads unknown. No advisory is
invented and nothing is installed.
ADMIN_INCIDENT_SWEEP_MS is
optional: set it to the detector sweep interval in milliseconds
and the auto-caller sweeps joined operations records on that timer
with no operator call. Leave it unset or zero for manual sweep
only. GOAT_PREFLIGHT_PATH is optional: it points at the board
preflight record, and a record reading not ok raises a preflight
incident. GOAT_SEQUENCER_HEARTBEAT_PATH is optional: it points at
the board sequencer heartbeat file, and a heartbeat older than
fifteen minutes raises a sequencer death incident.
GOAT_PUBLIC_HEALTH_URL is optional: the auto-caller probes that
loopback health address each sweep and raises a health port
incident when it does not answer. GOAT_PUBLIC_HEALTH_PORT names
the port in that incident and defaults to 8788. None of these is
a secret, and none belongs in the public compose file.

ADMIN_PAPERCLIP_MAPPINGS_PATH is optional: set it to a private file
path and God Mode incident to Paperclip task to run mappings survive
restart, so a retry cannot create a second task. Leave it unset for
in-memory only. A corrupt mappings file blocks Paperclip task
creation instead of risking a duplicate. Paperclip itself is an
isolated Docker stack on the shared server, with separate network,
volumes, database, environment, secrets, limits, and domain. One
shared private network joins only the God Mode server and Paperclip
server; no client stack joins it and no stack reaches another
database. The Paperclip interface stays private and the GOAT Model
Context Protocol endpoint is reachable only from the Paperclip
stack, never publicly. Directives go to the Paperclip Chief
Executive Officer only. Write tools start Ask first, destructive
tools start Off until provisioning policy is set. Peter decided the
Chief Executive Officer may then ship and deploy an allowed repair
automatically after independent review, exact head gate, tests, and
health proof, with a Slack notice to Peter. Boundary, money,
credential, and standing rule work stops and waits for Peter. Agent
runtime and model are Paperclip decisions and God Mode names none for connected execution. Task creation defaults off, and no Paperclip
address or credential is read by this setting.

Telegram switches: GOAT_TELEGRAM_BOT_DISABLED,
GOAT_TELEGRAM_WEBHOOK_SECRET, GOAT_TELEGRAM_PARITY_SECRET.
Bachs staging: BACHS_STAGED_ENABLED.
Second naira rail, test keys only, live keys refused in code:
FLUTTERWAVE_SECRET_KEY, FLUTTERWAVE_WEBHOOK_HASH. Alert routes,
optional until the paging gate, values are secret URLs:
GOAT_ALERT_TELEGRAM_WEBHOOK, GOAT_ALERT_PHONE_WEBHOOK,
GOAT_ALERT_DIGEST_WEBHOOK. Analytics, consent gated, optional:
NEXT_PUBLIC_POSTHOG_KEY. Admin local state path, loopback only:
GOAT_ADMIN_STATE_DIR. Admin board history, loopback only:
GOAT_DAILY_RUNS_DIR is optional: set it to the folder holding the
daily board run folders when they live outside the default place
beside the repository, and the admin overview and board runs
screens read run counts and status from it and never return slip
codes, fixture picks, credentials, or file paths. Admin durable
controls, loopback only: ADMIN_CONTROLS_PATH is optional: set it to
a private file path and the kill switches, feature flags, cost feed,
abuse rules, and harm controls are saved to that file on every change
and loaded again at boot, so an engaged kill switch survives restart.
A corrupt controls file is named in health and blocks control
changes, and leaving the setting unset keeps controls in memory only.
Admin durable records, loopback only: ADMIN_RECORDS_PATH is optional:
set it to a private file path and the self-exclusions, announcements,
and milestones are saved to that file on every change and loaded again
at boot, so those records survive restart. A corrupt records file is
named in health, and leaving the setting unset keeps records in
memory only.
Web push (Q86), optional until the push gate: GOAT_VAPID_PUBLIC_KEY
is the public half only and is served to browsers. The private half
never enters the public app process; sending stays gated on an
HTTPS origin and a sender holding the private key in Secure Vault.
Bundle publish gate, optional until the signing key gate:
BUNDLE_PUBLISH_PRIVATE_KEY_PEM, BUNDLE_PUBLISH_KEY_ID,
BUNDLE_PUBLISH_PUBLIC_KEY_PEM, BUNDLE_PUBLISH_KEY_NOT_BEFORE,
BUNDLE_PUBLISH_KEY_NOT_AFTER, BUNDLE_PUBLISH_SEQUENCE_STORE,
BUNDLE_PUBLISH_KILL_SWITCH. Names only here. Key values live in
Secure Vault and are never printed, logged or recorded. With any
slot missing the publish gate records signing_key_unavailable and
exits non-zero, so an unsigned bundle never passes as signed.

Fail-closed defaults: production without every required slot does
not boot. Live vendor calls refuse unless GOAT_ALLOW_LIVE_VENDORS=1
is set on purpose. Simulate flag in production is a boot error.
Telegram webhook without its secret is refused in production.
Unknown chat tier is refused. Chat checks billing before any AI
call, tier comes from entitlement, never from the request.

Staging is a public deploy, not a local mode. In staging the boot
refuses the simulate flag, every local and test only name above, a
live-shaped Paystack, Clerk or Flutterwave key, and a placeholder
webhook secret. Vendor slots stay optional at boot, but a route
whose secret is unset refuses: the simulate-success grant does not
exist in staging, and the repo-known placeholder webhook secrets
never answer there. The Telegram webhook reads
TELEGRAM_WEBHOOK_SECRET first, GOAT_TELEGRAM_WEBHOOK_SECRET as the
alias. Billing webhooks verify each rail with its own secret, so a
Paystack signature never satisfies the Bachs route. Health reports
envMode so staging, production and local are never confused.

## Edge checklist (Q72), prove item by item after domain

DNSSEC on, CAA to letsencrypt.org, TLS 1.2 minimum, HSTS staged
(short max-age first, raise after one clean week), Cloudflare WAF
on, Turnstile on auth forms, origin reachable only through
Cloudflare or tunnel, admin behind Tunnel plus Access, Coolify
dashboard not on a public port, security headers verified on the
public URL, not just localhost.

## Backup and rollback

Hetzner automatic backups: seven daily server copies, already in
the EUR 20.39. App state lives on the app-data volume
(local-db.json, payments.json, board). Until Neon is live, dump the
volume daily to R2 with a scoped token. Restore drill monthly,
dated. Rollback is the previous image digest in Coolify; state
volume is untouched by rollback. Database backups proper (hourly
money tables, encrypted, PITR limits stated) land with Neon.
A restored state file that is torn, empty or the wrong shape refuses
at boot with local_db_corrupt and is left untouched, same rule as the
payments store. Only a missing file starts empty. Health never goes
green over an empty database that a bad restore created, so rollback
is: stop, put the previous good copy back, boot, check health and
counts. Never delete a refused file before the good copy serves; it
is the evidence of what the backup held.

## Localhost supervisor

Start once per VM boot:

    nohup scripts/localhost-supervisor.sh > /tmp/goat-localhost.log 2>&1 &

It restarts the app 3 seconds after any crash and keeps the local DB
path and test helpers wired by path, no secret values.

## Gates that stay shut

Live money, live Paystack, public beta users: entity, bank, tax,
counsel text, Paystack compliance. CAC name reservation for Defter
Technologies Limited is not submitted; reopen when Peter is ready
to log in, pause on OTP and payment. Deploy proof uses test mode.
