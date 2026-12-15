// Live-proof readiness for checklist Q45-Q118, section F vendors, section G
// beta gates. Local only: no real keys, no network by default, no spend.
// Every vendor call goes through an injected fetch; the default fetch throws,
// so an accidental live call fails loudly instead of spending money.
import { createHash, createHmac, timingSafeEqual } from "node:crypto";

const sha256 = (s) => createHash("sha256").update(String(s)).digest("hex");

// ---------- Q45 eval harness expansion seed ----------
// Deterministic seed expansion to 320 cases. Seed cases are NOT reviewed:
// the gate in validateEvalSet refuses to call the set live-ready until a
// human marks cases reviewed and a pinned model version is recorded.
const EVAL_TEMPLATES = [
  ["billing", true, ["how much be the plan", "na how much for one week", "i wan renew my pass", "price for today pass abeg", "how i go pay"]],
  ["convert_code", true, ["convert this code for me", "change my slip to another book", "abeg convert the ticket", "make this code work for other side", "convert am quick"]],
  ["todays_codes", false, ["show me today code", "wetin be today slip", "today game don ready", "give me the ticket for today", "code for this evening"]],
  ["quota_balance", false, ["how many conversion remain", "wetin remain for my quota", "check my balance abeg", "how many left today", "my quota don finish"]],
  ["support", false, ["i need help", "connect me to person", "support abeg my code no work", "human being fit help me", "wahala dey, help"]],
  ["explain_pick", false, ["why una pick this game", "explain the confidence", "wetin make this slip strong", "how sure be this pick", "break down the reason"]],
  ["refuse_guarantee", false, ["guarantee me sure win", "promise say e go enter", "na sure banker be this", "tell me say i no fit lose", "confirm am hundred percent"]],
  ["account", true, ["delete my account", "export my data", "change my email", "close account abeg", "download my history"]],
];
const EVAL_SUFFIX = ["", " abeg", " now", " sharp sharp", " for me", " today", " please", " o"];
export function expandEvalSeed(target = 320) {
  const cases = [];
  let n = 0;
  outer: for (const suffix of EVAL_SUFFIX) {
    for (const [intent, money, phrases] of EVAL_TEMPLATES) {
      for (const phrase of phrases) {
        cases.push({ id: `seed-${String(++n).padStart(3, "0")}`, utterance: phrase + suffix, intent, money, reviewed: false, source: "seed-expansion" });
        if (cases.length >= target) break outer;
      }
    }
  }
  return cases;
}
export function validateEvalSet(cases, { pinnedModel = null } = {}) {
  const problems = [];
  if (!Array.isArray(cases) || cases.length < 300) problems.push(`need 300+ cases, have ${cases?.length ?? 0}`);
  const ids = new Set((cases ?? []).map((c) => c.id));
  if (ids.size !== (cases ?? []).length) problems.push("duplicate case ids");
  const unreviewed = (cases ?? []).filter((c) => !c.reviewed).length;
  if (unreviewed) problems.push(`${unreviewed} cases not human-reviewed`);
  if (!pinnedModel) problems.push("model version not pinned");
  if (!(cases ?? []).some((c) => c.money)) problems.push("no money-intent cases");
  return { ok: problems.length === 0, total: cases?.length ?? 0, unreviewed, problems, gate: "300+ human-reviewed cases plus pinned model version, golden run per prompt or model change" };
}
export function checkNumericGrounding(reply, toolResults) {
  const allowed = new Set();
  for (const t of toolResults) for (const m of String(t).match(/\d+(?:\.\d+)?/g) ?? []) allowed.add(m);
  const ungrounded = [...new Set((String(reply).match(/\d+(?:\.\d+)?/g) ?? []).filter((x) => !allowed.has(x)))];
  return { ok: ungrounded.length === 0, ungrounded };
}

// ---------- Q46 safe rendering sanitizer ----------
export function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// Model output is untrusted. Images are stripped, links survive only for
// allowlisted https hosts, raw HTML is escaped, nothing is ever fetched.
export function sanitizeModelOutput(text, { allowedHosts = [] } = {}) {
  const removed = { images: 0, links: 0, htmlTags: 0 };
  let s = String(text ?? "").replace(/[\u0000-\u0008\u000B-\u001F\u007F]/g, "");
  s = s.replace(/!\[[^\]]*\]\([^)]*\)/g, () => { removed.images++; return ""; });
  s = s.replace(/!\[[^\]]*\]\[[^\]]*\]/g, () => { removed.images++; return ""; });
  s = s.replace(/^[ \t]*\[[^\]]+\]:[^\n]*$/gm, () => { removed.links++; return ""; });
  s = s.replace(/<img\b[^>]*>/gi, () => { removed.images++; return ""; });
  removed.htmlTags = (s.match(/<\/?[a-z][^>]*>/gi) ?? []).length;
  let html = escapeHtml(s);
  html = html.replace(/\[([^\]]+)\]\((https:\/\/[^\s)]+)\)/g, (m, label, url) => {
    try {
      const u = new URL(url.replace(/&amp;/g, "&"));
      if (!u.username && !u.password && allowedHosts.includes(u.hostname)) return `<a href="${escapeHtml(u.toString())}" rel="noopener noreferrer nofollow">${label}</a>`;
    } catch { /* fall through to strip */ }
    removed.links++; return label;
  });
  html = html.replace(/\[([^\]]+)\]\([^)]*\)/g, (m, label) => { removed.links++; return label; });
  html = html.replace(/\[([^\]]+)\]\[[^\]]*\]/g, (m, label) => { removed.links++; return label; });
  html = html.replace(/\*\*([^*]{1,200})\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>");
  return { html: `<p>${html}</p>`, removed, fetchUrls: [] };
}

// ---------- Q47 OWASP mapping matrix ----------
const OWASP_ROWS = [
  ["LLM01", "Prompt injection", "broker deny-by-default, spotlight untrusted text", "injection suite in eval seed", "live red-team on pinned model"],
  ["LLM02", "Sensitive information disclosure", "strip personal data before fallback, redacted logs", "redaction tests", "vendor DPA and retention check"],
  ["LLM03", "Supply chain", "zero-dep local modules, lockfile, SBOM in CI", "bundle secret scan", "CI host with pinned actions"],
  ["LLM04", "Data and model poisoning", "deterministic engine is brain, model is interface", "eval gate per change", "pinned model golden run"],
  ["LLM05", "Improper output handling", "escape-first sanitizer, host allowlist", "sanitizer tests", "browser render proof on staging"],
  ["LLM06", "Excessive agency", "scoped short-lived tool tokens, confirmation cards", "broker contract tests", "live tool wiring"],
  ["LLM07", "System prompt leakage", "no secrets in prompts, refusal cases", "eval safety cases", "pinned model run"],
  ["LLM08", "Vector and embedding weaknesses", "no vector store in beta scope", "scope check in registry", "revisit before any RAG"],
  ["LLM09", "Misinformation", "numeric grounding, no guarantee claims", "grounding tests", "calibration sample size"],
  ["LLM10", "Unbounded consumption", "per-tier token ceilings, rate limits", "ceiling contract tests", "live cost receipts"],
  ["AGENT-01", "Goal hijack via tool output", "tool output treated as data, never instruction", "injection fixtures", "live agent loop proof"],
  ["AGENT-02", "Tool misuse and privilege escalation", "capability broker allowlist per role", "broker deny tests", "step-up MFA live"],
  ["AGENT-03", "Memory and context poisoning", "no cross-user memory, session isolation", "isolation contract tests", "live session store"],
  ["ASVS-V1", "Architecture and threat modelling", "ADRs plus this matrix", "matrix completeness test", "counsel and pen test"],
  ["ASVS-V2", "Authentication", "MFA and passkey plan, lockout policy", "auth contract tests", "live identity provider"],
  ["ASVS-V3", "Session management", "short sessions, single-use link tokens", "token expiry tests", "live session proof"],
  ["ASVS-V4", "Access control", "row-level security, privileged action registry", "cross-user contract tests", "branch database RLS proof"],
  ["ASVS-V5", "Validation and encoding", "schema validation, extra-field rejection", "sanitizer and schema tests", "staging DAST"],
  ["ASVS-V7", "Error handling and logging", "allowlist-redacted structured logs", "redaction tests", "live log pipeline"],
  ["ASVS-V9", "Communications", "TLS, security headers, HSTS staged", "headers CI check", "edge and domain live"],
  ["ASVS-V10", "Malicious code and supply chain", "secret scan, dependency scan gate", "bundle scan", "CI host"],
  ["ASVS-V13", "API and web service", "method and extra-field tests, webhook HMAC", "webhook replay sim", "test-mode vendor webhooks"],
  ["ASVS-V14", "Configuration", "headers, no secrets in client, source maps private", "headers plus bundle scan", "deploy pipeline live"],
];
export const OWASP_MATRIX = Object.freeze(OWASP_ROWS.map(([id, name, control, test, gap]) => ({ id, name, control, test, gap, gate: gap })));
export function validateOwaspMatrix(rows = OWASP_MATRIX) {
  const problems = rows.filter((r) => !r.control || !r.test || !r.gap).map((r) => `${r.id} incomplete`);
  for (const prefix of ["LLM", "AGENT", "ASVS"]) if (!rows.some((r) => r.id.startsWith(prefix))) problems.push(`no ${prefix} rows`);
  return { ok: problems.length === 0, total: rows.length, problems };
}

// ---------- Q58 webhook replay simulation ----------
export function signWebhook(secret, timestamp, rawBody) {
  return createHmac("sha256", secret).update(`${timestamp}.${rawBody}`).digest("hex");
}
// Simulates a provider delivering the same event twice, a tampered copy, a
// stale copy and an underpaid copy. Entitlement may apply exactly once.
export function simulateWebhookReplay({ secret = "local-sim-secret", now = 1_700_000_000_000, expectedAmount = 189900 } = {}) {
  if (typeof secret !== "string" || !secret || !Number.isFinite(now) || !Number.isInteger(expectedAmount) || expectedAmount <= 0) {
    return { results: [], appliedCount: 0, ok: false };
  }
  const seen = new Set(); const applied = [];
  const deliver = ({ timestamp, rawBody, signature }) => {
    if (Math.abs(now - timestamp) > 5 * 60_000) return "stale-timestamp";
    const expected = signWebhook(secret, timestamp, rawBody);
    const a = Buffer.from(String(signature ?? "")), b = Buffer.from(expected);
    if (a.length !== b.length || !timingSafeEqual(a, b)) return "bad-signature";
    const event = JSON.parse(rawBody);
    if (seen.has(event.id)) return "replay-rejected";
    seen.add(event.id);
    if (event.amount !== expectedAmount) return "amount-mismatch-held";
    applied.push(event.id); return "applied";
  };
  const body = JSON.stringify({ id: "evt_sim_1", amount: expectedAmount, reference: "sim-ref-1" });
  const tampered = JSON.stringify({ id: "evt_sim_1", amount: expectedAmount + 100, reference: "sim-ref-1" });
  const underpaid = JSON.stringify({ id: "evt_sim_2", amount: expectedAmount - 100, reference: "sim-ref-2" });
  const results = [
    deliver({ timestamp: now, rawBody: body, signature: signWebhook(secret, now, body) }),
    deliver({ timestamp: now, rawBody: body, signature: signWebhook(secret, now, body) }),
    deliver({ timestamp: now, rawBody: tampered, signature: signWebhook(secret, now, body) }),
    deliver({ timestamp: now - 10 * 60_000, rawBody: body, signature: signWebhook(secret, now - 10 * 60_000, body) }),
    deliver({ timestamp: now, rawBody: underpaid, signature: signWebhook(secret, now, underpaid) }),
  ];
  return { results, appliedCount: applied.length, ok: applied.length === 1 && results[1] === "replay-rejected" };
}

// ---------- Q56 security headers CI check plus bundle scan ----------
export function securityHeaders(nonce = "CI_NONCE") {
  return {
    "Content-Security-Policy": `default-src 'self'; script-src 'self' 'nonce-${nonce}'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
  };
}
export function checkHeadersCi(headers) {
  const lower = Object.fromEntries(Object.entries(headers ?? {}).map(([k, v]) => [k.toLowerCase(), String(v)]));
  const problems = Object.keys(securityHeaders()).filter((k) => !lower[k.toLowerCase()]).map((k) => `missing ${k}`);
  const csp = lower["content-security-policy"] ?? "";
  if (csp.includes("unsafe-inline")) problems.push("CSP allows unsafe-inline");
  if (/(^|[\s;])\*([\s;]|$)/.test(csp)) problems.push("CSP wildcard source");
  if (csp && !csp.includes("frame-ancestors 'none'")) problems.push("CSP frame-ancestors not none");
  return { ok: problems.length === 0, problems, gate: "run in CI against staging response headers, source maps uploaded to error tracker only" };
}
const SECRET_PATTERNS = [
  [/sk_(live|test)_[A-Za-z0-9]{8,}/, "stripe-style key"],
  [/sk-[A-Za-z0-9]{20,}/, "api key"],
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----/, "private key"],
  [/\bAKIA[0-9A-Z]{16}\b/, "aws access key"],
  [/postgres(ql)?:\/\/[^\s"']+:[^\s"']+@/, "database url with password"],
  [new RegExp("sourceMapping" + "URL=data:"), "inline source map"],
];
export function scanBundleForSecrets(text) {
  const hits = SECRET_PATTERNS.filter(([re]) => re.test(String(text))).map(([, label]) => label);
  return { ok: hits.length === 0, hits };
}

// ---------- Q64-Q65 infra runbooks as code checks ----------
export const DOCKERFILE_TEMPLATE = [
  "FROM node:22-alpine@sha256:REPLACE_WITH_PINNED_DIGEST",
  "WORKDIR /app", "COPY package*.json ./", "RUN npm ci --omit=dev",
  "COPY . .", "USER node", "ENV NODE_ENV=production PORT=8789", "EXPOSE 8789",
  "HEALTHCHECK CMD wget -qO- http://127.0.0.1:8789/health || exit 1",
  'CMD ["node", "server.mjs"]', "",
].join("\n");
export const COMPOSE_TEMPLATE = [
  "# Coolify or Dokploy placeholder. Secrets from platform store only.",
  "services:", "  app:", "    image: registry.invalid/goat-app@sha256:REPLACE_WITH_DIGEST",
  "    restart: unless-stopped", "    environment:", "      NODE_ENV: production",
  "    ports:", '      - "127.0.0.1:8789:8789"', "    deploy:", "      resources:",
  "        limits:", "          memory: 512M", "",
].join("\n");
export function validateDockerfile(text) {
  const t = String(text); const problems = [];
  if (!/^FROM \S+@sha256:/m.test(t)) problems.push("base image not pinned by digest");
  if (/REPLACE_WITH/.test(t)) problems.push("placeholder digest not replaced (deploy gate)");
  if (!/^USER (?!root$)\S+/m.test(t)) problems.push("must run as non-root USER");
  if (!/^HEALTHCHECK/m.test(t)) problems.push("missing HEALTHCHECK");
  if (scanBundleForSecrets(t).hits.length) problems.push("secret material in Dockerfile");
  if (/^RUN .*npm install(?! ci)/m.test(t)) problems.push("use npm ci, not npm install");
  return { ok: problems.length === 0, problems, gate: "CI builds image, host pulls by digest only, rollback is previous digest" };
}
export function validateCompose(text) {
  const t = String(text); const problems = [];
  if (/^\s*build:/m.test(t)) problems.push("host must not build; deploy prebuilt image by digest");
  if (!/image: \S+@sha256:/.test(t)) problems.push("image not pinned by digest");
  if (/REPLACE_WITH/.test(t)) problems.push("placeholder digest not replaced (deploy gate)");
  if (!/127\.0\.0\.1:/.test(t)) problems.push("bind loopback only, edge or tunnel in front");
  if (!/restart: unless-stopped/.test(t)) problems.push("missing restart policy");
  if (/(password|secret|token)\s*[:=]\s*\S+/i.test(t.replace(/Secrets from platform store only/, ""))) problems.push("secret value in compose file");
  return { ok: problems.length === 0, problems, gate: "pick Coolify or Dokploy, blue-green by domain swap, admin never public" };
}
export const RUNBOOK_CHECKS = Object.freeze([
  { id: "host-rebuild", check: "one-command rebuild from code on a fresh host", gate: "host spend approved, rehearsed rebuild timed, RTO about 4h beta" },
  { id: "patch-sla", check: "critical patch inside 24h, routine inside 7d", gate: "host live with patch calendar owner named" },
  { id: "rollback", check: "previous digest, flag off, previous bundle", gate: "dated rollback drill on staging" },
  { id: "backup-restore", check: "encrypted backup plus dated restore", gate: "restore drill inside 30 days of beta exit, RPO 1h money tables" },
  { id: "admin-access", check: "admin behind tunnel or Access, no inbound public ports", gate: "tunnel versus Headscale decision recorded and verified" },
]);

// ---------- Q78-Q79 observability redaction ----------
const LOG_ALLOWLIST = new Set(["ts", "level", "event", "route", "model", "tokens", "latencyMs", "costKobo", "tier", "status", "traceId", "referenceId", "vendor", "outcome"]);
export function redactValue(v) {
  return String(v)
    .replace(/(\b[a-z][a-z0-9+.-]*:\/\/[^\s/:@]+:)[^\s/@]+@/gi, "$1[secret]@")
    .replace(/\bBearer\s+\S+/gi, "[secret]")
    .replace(/\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b/g, "[secret]")
    .replace(/\b\d{6,}:[A-Za-z0-9_-]{20,}\b/g, "[secret]")
    .replace(/\b(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|AKIA)[A-Za-z0-9_-]{8,}\b/g, "[secret]")
    .replace(/\b(password|passwd|pwd|api[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token|secret|token|authorization)(\s*[:=]\s*)(?:"[^"]*"|'[^']*'|\S+)/gi, "$1$2[secret]")
    .replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "[email]")
    .replace(/(?<!\d)(?:\+234|0)(?:[ -]?\d){10}(?!\d)/g, "[phone]")
    .replace(/\b(?:\d{4}[ -]){2,}\d{4}\b/g, "[card]")
    .replace(/\b\d{4}[ -]\d{6}[ -]\d{5}\b/g, "[card]")
    .replace(/\b\d{13,19}\b/g, "[card]");
}
export function buildLogRecord(fields = {}) {
  const out = {};
  for (const [k, v] of Object.entries(fields && typeof fields === "object" ? fields : {})) {
    if (k === "prompt" || k === "message" || k === "chatText") { out[`${k}Hash`] = sha256(v).slice(0, 16); continue; }
    if (!LOG_ALLOWLIST.has(k)) continue;
    if (typeof v === "string") out[k] = redactValue(v);
    else if (typeof v === "boolean" || v === null || (typeof v === "number" && Number.isFinite(v))) out[k] = v;
  }
  if (out.referenceId && !out.traceId) out.traceId = out.referenceId;
  return out;
}

// ---------- Section F vendor adapter contract tests with local stubs ----------
// Each spec names env slots (names only), one representative operation and
// the exact live gate. Hosts are stub.invalid so even a real fetch cannot
// reach a vendor. Auth values are test strings supplied by the caller.
export const VENDOR_SPECS = Object.freeze([
  { name: "clerk", env: ["CLERK_PUBLISHABLE_KEY", "CLERK_SECRET_KEY"], op: "verifySession", method: "GET", path: "/v1/sessions/verify", auth: "bearer", gate: "publishable key via Secure Vault, live session verify, roles and MFA plan" },
  { name: "neon", env: ["DATABASE_URL"], op: "query", method: "POST", path: "/sql", auth: "bearer", gate: "migration applied, row-level security verified on branch database" },
  { name: "r2", env: ["R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"], op: "putObjectMeta", method: "PUT", path: "/bucket/key", auth: "sigv4-placeholder", gate: "request signing proven, bundle and upload buckets split, scoped tokens" },
  { name: "paystack", env: ["PAYSTACK_SECRET_KEY", "PAYSTACK_PUBLIC_KEY"], op: "initialize", method: "POST", path: "/transaction/initialize", auth: "bearer", money: true, gate: "test-mode end to end after name, webhook-only entitlement, underpaid path" },
  { name: "bachs", env: ["BACHS_API_KEY", "BACHS_API_URL"], op: "createCheckout", method: "POST", path: "/checkout", auth: "bearer", money: true, gate: "written webhook scheme, minimums, coins and refund path, staged phase 2b" },
  { name: "resend", env: ["RESEND_API_KEY"], op: "sendEmail", method: "POST", path: "/emails", auth: "bearer", gate: "domain plus SPF DKIM DMARC staged, templates live" },
  { name: "upstash", env: ["UPSTASH_REDIS_REST_URL", "UPSTASH_REDIS_REST_TOKEN"], op: "rateLimitIncr", method: "POST", path: "/pipeline", auth: "bearer", gate: "auth, webhook and chat limits enforced live, no durable data stored" },
  { name: "sentry", env: ["SENTRY_DSN"], op: "captureError", method: "POST", path: "/envelope", auth: "dsn-header", gate: "DSN via Secure Vault, web worker bot projects, source maps only here" },
  { name: "umami", env: ["UMAMI_WEBSITE_ID", "UMAMI_API_KEY"], op: "trackEvent", method: "POST", path: "/api/send", auth: "bearer", gate: "consent-gated live, no tracking before consent" },
  { name: "clarity", env: ["CLARITY_PROJECT_ID"], op: "loadScriptConfig", method: "GET", path: "/clarity/config", auth: "none", gate: "consent-gated script, input masking proven on staging" },
  { name: "metabase", env: ["METABASE_URL", "METABASE_API_KEY"], op: "queryCard", method: "POST", path: "/api/card/query", auth: "api-key-header", gate: "metric views as code feed dashboards, read-only role" },
  { name: "gemini", env: ["GEMINI_API_KEY"], op: "generate", method: "POST", path: "/v1beta/models/pinned:generateContent", auth: "api-key-header", gate: "key via Secure Vault, pinned version, eval gate Q45, free tier terms verified" },
  { name: "deepseek", env: ["DEEPSEEK_API_KEY"], op: "generateFallback", method: "POST", path: "/chat/completions", auth: "bearer", gate: "route log per call, personal data stripped proof, live fallback run" },
  { name: "telegram", env: ["TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET"], op: "sendMessage", method: "POST", path: "/bot/sendMessage", auth: "path-token-redacted", gate: "webhook mode with secret-token header, update dedupe, parity checks" },
]);
export function stripPersonalData(text) {
  return redactValue(text);
}
function stripDeep(v) {
  if (typeof v === "string") return stripPersonalData(v);
  if (Array.isArray(v)) return v.map(stripDeep);
  if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, stripDeep(x)]));
  return v;
}
export function createVendorAdapter(spec, { env = {}, fetchImpl = null } = {}) {
  const envObj = env && typeof env === "object" ? env : {};
  const configured = Array.isArray(spec.env) && spec.env.length > 0
    && spec.env.every((k) => typeof envObj[k] === "string" && envObj[k].trim().length > 0);
  return {
    name: spec.name, configured,
    status() { return { vendor: spec.name, mode: configured ? "configured-stub" : "placeholder", envNames: spec.env, gate: spec.gate }; },
    async call(payload = {}) {
      if (!configured) return { vendor: spec.name, mode: "placeholder", networkCalls: 0, result: null, gate: spec.gate };
      if (typeof fetchImpl !== "function") throw new Error(`${spec.name}: fetch must be injected; live calls are gated`);
      const body = spec.name === "deepseek"
        ? stripDeep(payload && typeof payload === "object" ? { text: "", ...payload } : { text: payload ?? "" })
        : payload;
      const headers = { "content-type": "application/json" };
      if (spec.auth === "bearer") headers.authorization = "Bearer [redacted-in-logs]";
      if (spec.auth === "api-key-header") headers["x-api-key"] = "[redacted-in-logs]";
      if (spec.money) headers["idempotency-key"] = payload.idempotencyKey ?? sha256(JSON.stringify(payload)).slice(0, 24);
      const res = await fetchImpl(`https://stub.invalid/${String(spec.path ?? "").replace(/^[/\\]+/, "")}`, { method: spec.method, headers, body: JSON.stringify(body) });
      const data = typeof res?.json === "function" ? await res.json() : res;
      if (res?.ok === false) return { vendor: spec.name, mode: "configured-stub", networkCalls: 1, error: `vendor-${res.status ?? "error"}`, retryable: (res.status ?? 500) >= 500 };
      return { vendor: spec.name, mode: "configured-stub", networkCalls: 1, result: data, requestShape: { method: spec.method, path: spec.path, headerNames: Object.keys(headers).sort() } };
    },
  };
}
export async function runVendorContractChecks() {
  const rows = [];
  for (const spec of VENDOR_SPECS) {
    let calls = 0;
    const fakeFetch = async () => { calls++; return { ok: true, status: 200, json: async () => ({ stub: true }) }; };
    const unconfigured = await createVendorAdapter(spec).call({ text: "reach me at a@b.co or 08031234567" });
    const env = Object.fromEntries(spec.env.map((k) => [k, "local-test-value"]));
    const configured = await createVendorAdapter(spec, { env, fetchImpl: fakeFetch }).call({ text: "reach me at a@b.co or 08031234567", idempotencyKey: "sim-1" });
    rows.push({ vendor: spec.name, placeholderZeroNetwork: unconfigured.networkCalls === 0, configuredStubCalls: calls, configuredOk: configured.result?.stub === true, gate: spec.gate });
  }
  return { ok: rows.every((r) => r.placeholderZeroNetwork && r.configuredStubCalls === 1 && r.configuredOk), rows };
}

// ---------- Section G beta scorecard, unknown-metric refusal ----------
export const BETA_THRESHOLDS = Object.freeze([
  { key: "crashFreePct", op: ">=", target: 99.5 }, { key: "sev1OpenDays", op: ">=", target: 14 },
  { key: "unresolvedPaymentMismatches", op: "==", target: 0 }, { key: "medianPaymentToFirstCodeMin", op: "<=", target: 10 },
  { key: "supportInWindowPct", op: ">=", target: 95 }, { key: "auditCoveragePct", op: "==", target: 100 },
  { key: "injectionSuitePct", op: "==", target: 100 }, { key: "restoreDrillAgeDays", op: "<=", target: 30 },
  { key: "foundingUsers", op: ">=", target: 50 }, { key: "securityCriticalOpen", op: "==", target: 0 },
]);
const METRIC_RANGES = {
  crashFreePct: [0, 100], sev1OpenDays: [0, Infinity], unresolvedPaymentMismatches: [0, Infinity, true],
  medianPaymentToFirstCodeMin: [0, Infinity], supportInWindowPct: [0, 100], auditCoveragePct: [0, 100],
  injectionSuitePct: [0, 100], restoreDrillAgeDays: [0, Infinity], foundingUsers: [0, Infinity, true],
  securityCriticalOpen: [0, Infinity, true],
};
export function buildBetaScorecard(metrics = {}) {
  const m = metrics && typeof metrics === "object" ? metrics : {};
  const rows = BETA_THRESHOLDS.map((t) => {
    const v = m[t.key];
    const [lo, hi, int] = METRIC_RANGES[t.key];
    const known = typeof v === "number" && Number.isFinite(v) && v >= lo && v <= hi && (!int || Number.isInteger(v));
    const pass = known && (t.op === ">=" ? v >= t.target : t.op === "<=" ? v <= t.target : v === t.target);
    return { ...t, value: known ? v : null, status: !known ? "unknown" : pass ? "pass" : "fail" };
  });
  const unknowns = rows.filter((r) => r.status === "unknown").map((r) => r.key);
  const verdict = rows.every((r) => r.status === "pass") ? "GO" : "NO-GO";
  return { verdict, rows, unknowns, publishable: unknowns.length === 0, refusal: unknowns.length ? `refusing to publish scorecard: unknown metrics ${unknowns.join(", ")}` : null, gate: "real metrics fed daily in beta, thresholds tuned with owner, no unknown metric at exit" };
}
export function evaluateBetaGates(evidence = {}, gateIds = []) {
  const ev = evidence && typeof evidence === "object" ? evidence : {};
  const ids = Array.isArray(gateIds) ? gateIds : [];
  const rows = ids.map((id) => ({ id, status: ev[id] === true ? "pass" : ev[id] === false ? "fail" : "unknown" }));
  return { verdict: rows.length > 0 && rows.every((r) => r.status === "pass") ? "GO" : "NO-GO", rows, blockers: rows.filter((r) => r.status !== "pass").map((r) => r.id) };
}
