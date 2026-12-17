# Ops and security pack, beta slice 7

Localhost first, zero spend. Code: `src/ops-security.mjs`, tests:
`test/ops-security.test.mjs`, scripts: `security-scan`, `backup-drill`,
`setup-local`. Nothing here proves a live vendor, host or domain. Gated
items name their owner at the end.

## Owned items and where each lands

- Q07 backup restore, Q40 encrypted backups and PITR, Q75 RPO and RTO:
  AES-256-GCM backup (file mode 0600, plaintext hash kept separate from
  the ciphertext) plus a drill that restores to a temp file on disk,
  verifies checksum and byte equality, and times that restore only.
  `npm run drill` prints dated evidence. The timed number is a local
  synthetic restore time, not a real R2 or database restore RTO. Targets: RPO 1h
  money tables, RTO 4h beta. Honest PITR limit: hourly money-table dumps
  plus daily full is point-in-time to the last dump, not continuous WAL,
  until the database plan proves otherwise. Alert when backup age passes
  25h (`backupFreshness`). Real off-machine R2 restore drill is gated on
  deploy keys. Owner: Peter for keys, then ops.
- Q29 email deliverability: Resend outbox shape with suppression list,
  one-click unsubscribe headers, bad address rejection. Subdomain, SPF,
  DKIM and staged DMARC need the domain. Gated: domain and DNS, owner Peter.
- Q32 lifecycle reminders: consented schedule only, expiry minus 24h, at
  expiry, win-back day 7. No consent means no reminders, tested.
- Q42 metrics as code: `METRIC_DEFINITIONS` plus `metrics.sql` versioned
  views feeding Metabase. Funnels: checkout to activation, webhook to
  activation p95.
- Q44 licence register: `LICENCE_REGISTER` in code, terms and risk per
  source. Any public data may be used; the operator carries the risk.
- Q53 secrets rotation: env names only everywhere, `rotationDue` calendar
  check at 90 days, canary token idea recorded here: plant a fake key in a
  private paste and alert if it is ever used. Agents hold no production
  secrets. Rotation itself is Peter's step in Secure Vault.
- Q56 headers and no-secrets CI: `security-headers.mjs` validator plus
  `scripts/security-scan.mjs` in App CI, scanning app/ source across
  .mjs/.cjs/.js/.ts/.mts/.tsx/.jsx/.json/.md/.yml/.yaml/.html/.css/.svg/.sql/.sh/.py/.env files and Dockerfile,
  tests included, with a short named fixture allowlist in the script. Source maps go to Sentry only,
  never public. DAST prep is the local headers scan; a real DAST run
  against staging is gated on staging existing.
- Q57 CODEOWNERS: `.github/CODEOWNERS` names the human owner on
  `app/auth/`, `app/packages/payments/`, `app/payments/`,
  `app/backend/platform/` (billing and entitlement),
  `app/beta-ops/scripts/`, `qa.toml`,
  `.github/pull_request_template.md`, `app/packages/bundle/` and
  `app/bundle-bridge/` (bundle signing paths), vendors, ops-security
  and workflow paths. Branch protection
  turning it into a required review is a GitHub settings step, owner Peter.
- Q59 signing key drill: custody is two encrypted offline copies until an
  HSM or KMS is bought. Drill: quarterly, restore a copy on a clean
  machine, sign a test payload, verify, wipe. Compromise runbook: revoke,
  rotate, re-sign releases, tell users in the incident pack voice.
  Hardware keys gated on spend, owner Peter.
- Q62 incident pack drills: pack exists in `INCIDENT-PACK.md`. Two tabletop
  drills scripted here: (1) payment webhook down at board time, (2) leaked
  key found in a log. Each drill ends with severity call, breach clock
  start time written down, and one fix filed as an issue. Breach clock
  wording is draft legal text, lawyer later.
- Q64 host as code: `host/compose.local.yml` is the local shape of the
  Hetzner Frankfurt host, one-command rebuild is compose up plus restore
  drill. Patch SLA: critical 24h, rest weekly. Host spend gated, owner Peter.
- Q65 CI image by digest: build on CI, deploy pulls a digest, rollback is
  the previous digest (`rollbackPlan`). No builds on the host.
- Q66 tunnel decision: Cloudflare Tunnel plus Access for admin, no inbound
  ports, origin locked to the tunnel. Headscale stays the fallback if free
  plan limits bite. Revisit trigger: tunnel limits or Access seat cost.
- Q68 job queue lanes: `createJobQueue` is an in-memory local queue, not
  a durable Postgres queue. Priority lanes with starvation cap and FIFO
  inside a lane, idempotency keys, dead-letter after max attempts with
  the payload redacted before it is stored. Bounds: depth capped
  (default 1000, full queue rejects without burning the idempotency
  key), seen keys and dead letters pruned oldest first, retry backoff
  capped and never blocking ready jobs in other lanes, unknown lanes
  refused. Durability seam: the caller persists `snapshot()` and
  restores it with `createJobQueue({ snapshot })`; without that, a
  restart loses jobs, seen keys and dead letters. Snapshots carry raw
  job payloads, so store them private and never log them. The Postgres
  queue is gated deploy work. Inngest trigger: queue depth sustained
  over 1000 or multi-step workflows that Postgres polling cannot
  express cleanly.
- Q70 preview and staging synthetic: `syntheticSeedCheck` refuses
  non-example emails in seed data. No production data or keys outside
  production. Neon branch previews gated on deploy.
- Q71 supply chain: SBOM emit (CycloneDX shape) from
  every package.json under app/, secret scan blocking in CI, zero
  dependencies in this package. Lockfile-level transitive inventory
  lands with the first lockfile. Pin Actions by SHA and add
  vulnerability scan when the first lockfile lands. Critical patch 24h.
- Q72 edge checklist: DNSSEC on, CAA limited to the chosen CA, TLS 1.2 or
  newer, HSTS staged then full, WAF managed rules, Turnstile on auth and
  chat, origin locked to tunnel. Every item needs the domain, gated.
- Q73 R2 hygiene: separate buckets for backups, bundles and uploads,
  scoped tokens per bucket, presigned GET capped at 900 seconds in code,
  lifecycle rules delete old bundle versions, EXIF strip on upload.
- Q74 watchdog runbook: semantic check by 06:30 WAT, board present, codes
  loadable, ledger agrees. Manual re-run steps live with the engine
  runbooks; this pack only records the alert route, Sev-2 message.
- Q76 load and soak local: `loadSoakLocal` small in-process run only,
  200 jobs, bounded worker pool honouring the concurrency argument,
  peak concurrency reported and tested. Board-release burst and 10x beta
  concurrency run against staging later, gated. Nigerian mobile budget:
  LCP 2.5s on mid-range Android 4G is the gate.
- Q77 vendor exit: `VENDOR_EXIT` in code plus `VENDOR-EXIT-TABLE.md`.
  Each export path gets proven with a real export at deploy.
- Q78 tracing: `startSpan`, reference id equals trace id, so a support
  reference finds the trace. Instrument web, worker, bot and adapters at
  wiring time.
- Q79 LLM observability: route, model, tokens, latency and prompt hash
  only, HMAC keyed (caller key from Secure Vault, else an ephemeral
  per-process key), never an unsalted hash. Prompt text never logged.
  Debug retention 14 to 30 days.
  Structured logs are allowlist based, tested against email and password
  fields.
- Q80 SLOs: board by 07:00 WAT on 99 percent of days, webhook to
  activation 60s p95. Public wording is gated on measurement: unmeasured
  says so, measured quotes the measured p95. No unmeasured speed claim.
- Q81 monitoring and status: `status.html` placeholder exists. External
  synthetic monitors and a hosted status page outside the main host are
  gated on deploy.
- Q82 alerting and canaries: Sev-1 page, Sev-2 message, Sev-3 digest
  (`alertRoute`). Nightly golden-slip and test-payment canaries
  (`canaryCheck`). Game day quarterly.
- Q97 shared policy boundary: `policyBoundaryScan` in CI refuses direct
  database or provider SDK imports, in every import form (static,
  side-effect, re-export, dynamic, require), and an unknown layer fails
  closed. True scope, code files only: `bot/` as the bot layer, and
  `public-app/`, `web-home/`, `user-dashboard/`, `admin-ui/` and
  `beta-ops/src/` as the web layer. Every other `app/` tree is outside
  this check; the scan summary reports `boundary=` with the file count
  it actually judged. One shared policy implementation, enforced by
  tooling inside that named scope, no wider claim.
- Q99 ADRs: repo `docs/adr/` is the one home, tunnel record is ADR 0002
  decision. Format: status, context, decision, consequences, revisit
  trigger.
- Q100 definition of done: PR template now carries the DoD checklist.
- Q101 trunk and releases: trunk flow, Conventional Commits, semantic
  tags drive deploys, changelog from commits. Merge queue and branch
  rulesets are GitHub settings, owner Peter.
- Q102 issue tracking: labels `sev1` `sev2` `sev3` `money-path` `gated`
  `ops` `security`; bug SLA by severity matches alert routes; support
  reference links to the issue. Creating labels is a GitHub step.
- Q103 money-path test harness: property style checks live with payments
  slice; here the harness rules are recorded: contract tests per webhook,
  mutation spot checks on entitlement maths, weakened-test flag in PR
  template, Playwright on checkout when staging exists.
- Q104 baseline CI: this package now runs in App CI. Engine known-failure
  baseline file stays with the engine slice; rule here: CI fails on any
  new failure, baseline burns down with owners and dates.
- Q105 one-command local setup: `npm run setup` checks node, prints
  provider modes by env name, mocked providers by default, seed is
  synthetic only.
- Q106 DORA metrics: `doraMetrics` computes deploy frequency, lead time,
  change-failure rate and restore time. Reviewed monthly.
- Q108 release and device matrix: `RELEASE-CHECKLIST.md` exists; matrix
  runs on real devices per release candidate, gated on devices.
- Q109 OpenAPI validate: `validateOpenApi` runs in the security scan
  against `openapi.json`. Generate from schemas and validate against the
  running API at deploy; docs stay behind admin auth.
- Q118 resequencing: Phase 0a unblock, crypto 2b, conversion spike two
  directions offline, measure before any public claim. Order held in the
  beta checklist section H; this pack does not reorder it.

## Vendor shapes, section F

R2 presign, Resend outbox, Upstash limiter contract, Sentry envelope with
redaction, Umami and Clarity consent gated placeholders, Metabase fed by
metrics as code, Cloudflare edge checklist above. Missing config fails
safe to local placeholder with zero network calls, tested. No live vendor
write was made in this slice.

## Gates, section G

27-point checklist evidence: `SECURITY-CHECKLIST-27.md`. Backup restore
dated: drill script output. Cost caps: `costCapCheck` alerts at 80
percent, blocks at 100, no cap set is itself an alert. Incident rehearsal:
Q62 drills above. Beta exit scorecard feed: metrics definitions plus SLO
evaluation. Launch claims gate: `claimsGate` refuses a claim without
evidence. Rollback rehearsal local: `rollbackPlan` tested, real digest
rollback gated on deploy.

## Gated next steps and owners

- Hetzner and Coolify or Dokploy deploy spend: Peter.
- Domain, DNS, SPF, DKIM, DMARC, edge items: Peter.
- Pen test on staging and any spend: Peter.
- Hardware signing keys: Peter.
- Licence register and bookmaker logos: public data, operator carries the risk. Draft legal text, lawyer later.
- GitHub settings: branch protection, CODEOWNERS required review, labels,
  merge queue: Peter, or an agent with his say-so in the browser.
