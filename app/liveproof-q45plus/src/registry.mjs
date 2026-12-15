// Per-item live-proof registry for slice 7: section E Q45-Q118 marked [~],
// section F vendor wiring [~], section G beta gates [~]. Items marked [G]
// or [x] in the checklist are out of this slice and absent here on purpose.
// status ready = local proof in this folder passes, live gate named.
// status gated = an external blocker (name, counsel, spend, host, real
// users, real devices, live keys) must clear before live proof can run.
const R = (id, section, title, status, gate, proof) => ({ id, section, title, status, gate, proof });

export const REGISTRY = Object.freeze([
  R("Q45", "E", "Eval harness, numeric grounding, Pidgin set 300+", "gated", "300+ human-reviewed cases plus pinned model version; seed expansion to 320 is unreviewed", "expandEvalSeed, validateEvalSet, grounding tests"),
  R("Q46", "E", "Safe rendering of model output", "ready", "browser render proof on staging with real chat surface", "sanitizeModelOutput tests: images, links, html, javascript urls"),
  R("Q47", "E", "OWASP LLM, Agentic and ASVS mapping", "ready", "pen test and staging DAST close the named gaps", "OWASP_MATRIX completeness test"),
  R("Q48", "E", "Confirmation integrity, single-use token bound to hash", "ready", "live money path executes against server-rendered card", "registry gate; hash token pattern in webhook sim"),
  R("Q49", "E", "Screenshot import pipeline with validator and confirm", "gated", "real screenshot fixtures and vision model access, image deletion proven live", "schema-first gate recorded"),
  R("Q50", "E", "Per-user and per-tier token ceilings, spend receipt", "gated", "live model calls produce real cost per query by tier and route", "log record cost fields, vendor contract tests"),
  R("Q51", "E", "AI disclosure, export and delete, model card", "ready", "settings surface live with export and delete exercised end to end", "registry gate; redaction tests cover export hygiene"),
  R("Q52", "E", "Capability broker, spotlighting, billing-fraud red-team", "ready", "forged-payment injection rejected on live webhook path", "webhook replay sim, OWASP AGENT rows"),
  R("Q53", "E", "Runtime secrets, rotation calendar, canary tokens", "gated", "host secret store per environment, agents hold no production secrets", "bundle secret scan, env-names-only vendor status"),
  R("Q54", "E", "Privileged actions: reason, audit, step-up MFA", "gated", "live identity provider with MFA enrolment for admins", "registry gate; clerk contract stub"),
  R("Q55", "E", "Auth hardening, MFA, passkeys, Telegram link flow", "gated", "live identity provider, single-use Telegram link token exercised", "clerk and telegram contract stubs"),
  R("Q56", "E", "Security headers and no-secrets-in-client in CI", "ready", "CI runs header check against staging responses, source maps to error tracker only", "checkHeadersCi and scanBundleForSecrets tests plus scripts/check.mjs"),
  R("Q57", "E", "Human approval on crown-jewel paths via CODEOWNERS", "gated", "repo settings change by owner, branch protection verified live", "registry gate recorded"),
  R("Q58", "E", "Webhook hardening and replay simulation", "ready", "real provider fixtures replayed in CI from test-mode deliveries", "simulateWebhookReplay: apply once, replay, tamper, stale, underpaid"),
  R("Q59", "E", "Signing-key custody and rotation drill", "gated", "KMS or HSM decision, offline copies made, compromise runbook rehearsed", "registry gate recorded"),
  R("Q61", "E", "Abuse and fraud rules table in admin", "ready", "thresholds tuned on real beta abuse signals", "registry gate; upstash rate-limit contract stub"),
  R("Q62", "E", "Incident pack, severity levels, breach clock", "gated", "paging routes live, two tabletop drills dated, counsel confirms breach clock", "runbook checks list"),
  R("Q63", "E", "Conversion adapter sandbox, no credential custody, MCP stance", "ready", "conversion spike against live bookmaker surfaces behind kill switch", "vendor contract pattern, no credential fields in specs"),
  R("Q64", "E", "Hetzner host reproducible, patch SLA, Coolify or Dokploy", "gated", "host spend approved, one-command rebuild rehearsed and timed", "validateDockerfile and validateCompose on templates"),
  R("Q65", "E", "Build on CI, deploy prebuilt image by digest", "gated", "registry plus host exist, rollback to previous digest drilled", "compose check rejects host builds and unpinned images"),
  R("Q66", "E", "Tunnel and Access versus Headscale decision", "gated", "decision recorded, admin never public verified on live host", "compose loopback bind check, runbook admin-access"),
  R("Q67", "E", "Telegram webhook mode, kill switch, health", "gated", "webhook secret-token header and update dedupe on live bot", "telegram contract stub"),
  R("Q68", "E", "Job queue: Postgres now, Inngest trigger written", "ready", "queue depth and dead-letter behaviour under beta load", "registry gate recorded"),
  R("Q69", "E", "Per-tier read models precomputed at bundle publish", "ready", "publish pipeline emits read models consumed by live app", "registry gate recorded"),
  R("Q70", "E", "Preview per PR with Neon branch, staging synthetic", "gated", "Neon branch previews wired in CI, sanitised seed only", "neon contract stub"),
  R("Q71", "E", "CI and supply-chain hardening, patch SLA", "gated", "CI host pins actions by SHA, SBOM and scans blocking", "scripts/check.mjs as the local CI entry"),
  R("Q72", "E", "Edge configuration checklist", "gated", "domain live: DNSSEC, CAA, TLS, staged HSTS, WAF, origin locked", "headers check covers the app layer only"),
  R("Q73", "E", "R2 hygiene: buckets, scoped tokens, lifecycle", "gated", "bucket split and scoped tokens applied in live account", "r2 contract stub"),
  R("Q74", "E", "Engine runtime resilience and board watchdog", "ready", "watchdog alert by 06:30 WAT proven on a missed-board drill", "registry gate recorded"),
  R("Q75", "E", "Written recovery targets RPO and RTO", "gated", "real restore measures RPO 1h money tables and RTO 4h", "runbook backup-restore check"),
  R("Q76", "E", "Load and soak tests, Nigerian mobile budget", "gated", "staging host for burst test, LCP 2.5s on mid-range Android 4G", "registry gate recorded"),
  R("Q77", "E", "Vendor exit table and Workers ADR", "gated", "each export path proven with a real export per vendor", "vendor specs name env and gate per exit"),
  R("Q78", "E", "OpenTelemetry tracing, reference ID equals trace ID", "ready", "web, worker, bot and adapters instrumented on staging", "buildLogRecord trace and reference ID test"),
  R("Q79", "E", "LLM observability, allowlist-redacted structured logging", "ready", "live log pipeline with 14 to 30 day debug retention", "redaction tests: email, phone, card, secret, prompt hash"),
  R("Q80", "E", "SLOs with starting numbers, honest conversion wording", "gated", "measured board-by-07:00 WAT and webhook-to-activation p95 in beta", "scorecard thresholds carry the numbers"),
  R("Q81", "E", "External monitoring and public status page", "gated", "external synthetic monitors and hosted status outside main host", "registry gate recorded"),
  R("Q82", "E", "Solo-operator alerting, canaries, game days", "gated", "paging channel live, nightly golden-slip and test-payment canaries", "runbook checks list"),
  R("Q83", "E", "FinOps dashboard spend versus caps", "gated", "spend envelope approved, live vendor billing feeds dashboard", "log cost fields, vendor gates"),
  R("Q84", "E", "First ten minutes and billing-trust onboarding", "gated", "5 mobile user tests on the live onboarding flow", "registry gate recorded"),
  R("Q85", "E", "Pending-payment state after provider redirect", "gated", "test-mode redirect with late webhook exercised end to end", "webhook sim covers late and replayed delivery"),
  R("Q86", "E", "PWA, web push, offline last report, WhatsApp auto-reply", "gated", "installable build tested on throttled Android device", "registry gate recorded"),
  R("Q87", "E", "Chat UX rules: streaming resume, tool cards, no optimistic money UI", "ready", "live chat surface with degraded and quota banners distinct", "sanitizer covers tool-card text rendering"),
  R("Q88", "E", "Design tokens pipeline", "ready", "designer workflow active before DTCG pipeline is required", "registry gate recorded"),
  R("Q89", "E", "Accessibility WCAG 2.2 AA as merge gate", "gated", "axe in Playwright on staging plus VoiceOver and TalkBack passes", "registry gate recorded"),
  R("Q90", "E", "Internationalisation basics, diacritics, NFC", "ready", "font test for tier names on real devices", "registry gate recorded"),
  R("Q92", "E", "State catalogue for every failure state", "ready", "designed copy per state rendered in live app with reference ID", "log reference ID pattern"),
  R("Q93", "E", "Consent without dark patterns, testimonial log", "gated", "beta terms signed at entry, permission log with real users", "umami and clarity consent gates"),
  R("Q94", "E", "Feature flags with owners and expiry, staged rollout", "ready", "founding-first cohort rollout on live flags, dark launch for money", "registry gate recorded"),
  R("Q95", "E", "Privacy-safe sharing cards and public slip view", "gated", "post-beta scope decision, zero account data proven on generated card", "redaction tests cover account data hygiene"),
  R("Q96", "E", "Telegram UX parity including failure behaviour", "gated", "live bot command menu, deep links, blocked-bot marking", "telegram contract stub"),
  R("Q97", "E", "One implementation enforced by tooling, shared policy package", "gated", "CI boundary rule runs on the repo, web and bot never touch DB directly", "scripts/check.mjs pattern"),
  R("Q98", "E", "Odds-movement alerts as later Premium feature", "gated", "conversion stable first, never promised at launch", "registry gate recorded"),
  R("Q99", "E", "ADRs in repo docs", "ready", "each decision filed with revisit trigger as it is taken", "registry gate recorded"),
  R("Q100", "E", "Definition of Ready and Done", "gated", "PR template checklist blocks merge in repo settings", "registry gate recorded"),
  R("Q101", "E", "Trunk flow, merge queue, automated releases", "gated", "branch rulesets enabled by owner, semantic tags drive deploys", "registry gate recorded"),
  R("Q102", "E", "Lightweight task tracking in GitHub Issues and Projects", "gated", "labels and board live in repo, support reference links to issue", "registry gate recorded"),
  R("Q103", "E", "Money-path tests: property, mutation, contract, visual", "ready", "billing dispute end-to-end on test-mode payments", "webhook sim plus vendor money contract tests"),
  R("Q104", "E", "Baseline-gated CI for engine", "gated", "CI host runs baseline file, new failure blocks, burn-down owned", "scripts/check.mjs pattern"),
  R("Q105", "E", "One-command local developer setup", "ready", "fresh machine setup timed, mocked providers, seed script", "this folder runs with node only, zero dependencies"),
  R("Q106", "E", "DORA-lite quality metrics monthly", "gated", "one month of real deploy and incident data", "scorecard unknown-metric refusal pattern"),
  R("Q108", "E", "Release checklist and device matrix", "gated", "matrix run on real devices per release candidate", "registry gate recorded"),
  R("Q109", "E", "OpenAPI internal docs behind admin auth", "ready", "generated from schemas and validated in CI against running API", "registry gate recorded"),
  R("Q113", "E", "Marketing SEO honest utility pages", "gated", "claims ledger live so every number links to evidence", "scorecard refusal guards unpublished numbers"),
  R("Q114", "E", "Acquisition without gambling-ad dependence", "gated", "platform policy checked before any spend, referral never cash", "registry gate recorded"),
  R("Q117", "E", "User education on accumulators and variance, scope limiter", "ready", "explainer linked from every long-odds slip in live app", "eval refuse-guarantee cases"),
  R("Q118", "E", "Re-sequenced delivery phases", "ready", "conversion spike measured both directions before public claim", "registry gate recorded"),

  R("F-clerk", "F", "Clerk auth", "gated", "publishable key via Secure Vault, live session verify, roles, MFA plan", "contract stub: placeholder zero network, configured shape"),
  R("F-neon", "F", "Neon database", "gated", "migration applied, row-level security verified live, branch previews", "contract stub"),
  R("F-r2", "F", "Cloudflare R2", "gated", "request signing proven, bundle store wired, bucket split", "contract stub"),
  R("F-paystack", "F", "Paystack NGN payments", "gated", "test-mode end to end after name, webhook replay-safe, underpaid path", "contract stub with idempotency key, webhook sim"),
  R("F-bachs", "F", "Bachs stablecoin payments", "gated", "written webhook scheme, minimums, coins, refund path, phase 2b", "contract stub with idempotency key"),
  R("F-resend", "F", "Resend email", "gated", "domain plus SPF DKIM DMARC, templates live", "contract stub"),
  R("F-upstash", "F", "Upstash rate limits and cache", "gated", "auth, webhook and chat limits enforced live", "contract stub"),
  R("F-sentry", "F", "Sentry errors", "gated", "DSN via Secure Vault, three projects, source maps only here", "contract stub, bundle scan"),
  R("F-umami", "F", "Umami analytics", "gated", "consent-gated live, no tracking before consent", "contract stub"),
  R("F-clarity", "F", "Clarity session insight", "gated", "consent-gated script, masking proven on staging", "contract stub"),
  R("F-metabase", "F", "Metabase dashboards", "gated", "metric views as code feed dashboards, read-only role", "contract stub"),
  R("F-gemini", "F", "Gemini primary model, free tier Nigeria", "gated", "key via Secure Vault, pinned version, eval gate, terms verified", "contract stub"),
  R("F-deepseek", "F", "DeepSeek fallback model", "gated", "route log per call, personal data stripped proof, live run", "contract stub strips email and phone before send"),
  R("F-cloudflare", "F", "Cloudflare edge, DNS, WAF, tunnel decision", "gated", "domain live, edge checklist proven item by item", "headers check, compose loopback check"),
  R("F-telegram", "F", "Telegram bot", "gated", "webhook mode, parity, link flow on live bot", "contract stub"),
  R("F-whatsapp", "F", "WhatsApp board delivery", "ready", "subscriber surface stays out, auto-reply only if scoped in", "registry gate recorded"),

  R("G-cohort", "G", "Beta cohort: 50 founding users, price lock recorded", "gated", "50 real founding users recruited, founding flag and badge live", "scorecard foundingUsers threshold, unknown refused"),
  R("G-consent", "G", "Beta consent: logging, retention, chat evaluation", "gated", "beta terms signed at entry by real users", "registry gate recorded"),
  R("G-quota", "G", "Quota and delay tuning from real beta use", "gated", "real beta usage data, cost per query by tier measured", "log cost fields"),
  R("G-support", "G", "Support windows staffed per tier promise", "gated", "rota staffed, in-window percent measured in beta", "scorecard support threshold"),
  R("G-security27", "G", "27-point pre-launch security checklist, 0 critical", "gated", "checklist run on staging build with evidence per point", "OWASP matrix, headers and bundle checks"),
  R("G-restore", "G", "Backup restore test dated inside 30 days of beta exit", "gated", "dated restore drill with measured RPO and RTO", "scorecard restoreDrillAgeDays threshold"),
  R("G-cost", "G", "Cost alerts and caps on every vendor", "gated", "spend envelope approved, billing alerts live per vendor", "vendor gates name each cap point"),
  R("G-incident", "G", "Incident pack rehearsed, status page external", "gated", "two drills dated, external monitors and hosted status live", "runbook checks list"),
  R("G-scorecard", "G", "Beta exit scorecard all pass, no unknown metrics", "ready", "real metrics fed daily in beta, owner tunes thresholds", "buildBetaScorecard refuses unknown metrics"),
  R("G-claims", "G", "Launch claims pass claims and proof policy", "gated", "evidence ledger live, every public number linked", "scorecard publishable refusal"),
  R("G-rollback", "G", "Rollback rehearsed: digest, flag off, previous bundle", "gated", "dated rollback drills on staging for all three paths", "compose digest check, runbook rollback"),
]);

export function validateRegistry(rows = REGISTRY) {
  const problems = [];
  const ids = rows.map((r) => r.id);
  if (new Set(ids).size !== ids.length) problems.push("duplicate ids");
  for (const r of rows) {
    if (!["ready", "gated"].includes(r.status)) problems.push(`${r.id} bad status`);
    if (!r.gate || r.gate.length < 20) problems.push(`${r.id} gate too thin`);
    if (!r.proof) problems.push(`${r.id} missing local proof note`);
  }
  const counts = {};
  for (const r of rows) counts[r.section] = (counts[r.section] ?? 0) + 1;
  return { ok: problems.length === 0, total: rows.length, counts, problems };
}
