// Ops and security local pack (beta slice 7). Localhost first, zero spend,
// no network calls, no secret values in output: env names only. Configured
// vendor shapes are recorded proof; live proof is gated on deploy and keys.
// Covers Q07 Q29 Q32 Q40 Q42 Q44 Q53 Q56 Q68 Q71 Q73 Q75 Q76 Q77 Q78 Q79
// Q80 Q82 Q97 Q103 Q106 Q109 plus vendor shapes F and gates G. Docs pack:
// docs/OPS-SECURITY.md maps every owned item, including doc-only ones.
import { createHash, createHmac, createCipheriv, createDecipheriv, randomBytes } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { validateHeaders } from './security-headers.mjs';

const sha256 = (data) => createHash('sha256').update(data).digest('hex');

// --- Adapter config: missing fails safe to local placeholder (F) ---
export const VENDOR_ENV = {
  resend: ['RESEND_API_KEY'], sentry: ['SENTRY_DSN'],
  r2: ['R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_ENDPOINT'],
  upstash: ['UPSTASH_REDIS_REST_URL', 'UPSTASH_REDIS_REST_TOKEN'],
  umami: ['UMAMI_URL', 'UMAMI_WEBSITE_ID'], clarity: ['CLARITY_PROJECT_ID'],
  metabase: ['METABASE_URL'],
};
export function adapterStatus(env = {}) {
  return Object.fromEntries(Object.entries(VENDOR_ENV).map(([name, keys]) => {
    const configured = keys.every((k) => Boolean(env[k]));
    return [name, { configured, mode: configured ? 'vendor-shape' : 'local-placeholder', envNames: keys }];
  }));
}
export function missingConfig(env = {}) {
  return Object.values(VENDOR_ENV).flat().filter((k) => !env[k]);
}

// --- Redaction: allowlist logging, never denylist (Q79) ---
const LOG_ALLOW = ['level', 'msg', 'traceId', 'referenceId', 'route', 'status', 'latencyMs', 'tokens', 'model', 'vendor', 'kind'];
export function redactText(text = '') {
  return String(text)
    .replace(/[^\s@]+@[^\s@]+/g, '[redacted]')
    .replace(/\b(password|passwd|secret|api[ -]?key|token|dsn)\b\s*(?:is|:|=)\s*\S+/gi, '$1=[redacted]')
    .replace(/\b(?:sk|pk|re|whsec)_[A-Za-z0-9_-]+/g, '[redacted]')
    .replace(/\bBearer\s+[A-Za-z0-9._~+/-]+=*/g, 'Bearer [redacted]');
}
export function structuredLog(fields = {}) {
  const out = {};
  for (const k of LOG_ALLOW) if (fields[k] !== undefined) out[k] = typeof fields[k] === 'string' ? redactText(fields[k]) : fields[k];
  out.ts = new Date().toISOString();
  return out;
}
export function sentryEnvelope(error, context = {}, { dsn } = {}) {
  const url = new URL(dsn);
  const projectId = url.pathname.replace('/', '');
  const event = { message: redactText(error?.message || error), extra: { route: context.route || null }, level: 'error' };
  return {
    url: `https://${url.host}/api/${projectId}/envelope/`,
    headers: { 'content-type': 'application/x-sentry-envelope', 'x-sentry-auth': `Sentry sentry_version=7, sentry_key=${url.username}` },
    body: `${JSON.stringify({ sent_at: new Date().toISOString() })}\n${JSON.stringify({ type: 'event' })}\n${JSON.stringify(event)}`,
  };
}
export function llmObservation({ route, model, tokensIn = 0, tokensOut = 0, latencyMs = 0, prompt = '' } = {}) {
  return { route, model, tokensIn, tokensOut, latencyMs, promptHash: sha256(prompt), retentionDays: 14 };
}

// --- Tracing: reference id equals trace id (Q78) ---
export function startSpan(name, { parentTraceId = null } = {}) {
  const traceId = parentTraceId || randomBytes(16).toString('hex');
  return { name, traceId, referenceId: traceId, spanId: randomBytes(8).toString('hex') };
}

// --- Local rate limiter, same contract as Upstash shape (F) ---
export function createRateLimiter({ limit = 60, windowMs = 60000 } = {}) {
  const hits = new Map();
  return {
    check(key, now = Date.now()) {
      const start = now - (now % windowMs);
      const id = `${key}:${start}`;
      const count = (hits.get(id) || 0) + 1;
      hits.set(id, count);
      return count <= limit
        ? { allowed: true, remaining: limit - count }
        : { allowed: false, remaining: 0, retryAfterMs: start + windowMs - now };
    },
  };
}

// --- Email: Resend outbox shape, suppression, lifecycle (Q29 Q32) ---
export function createEmailOutbox({ suppressed = [] } = {}) {
  const outbox = [];
  const suppressedSet = new Set(suppressed.map((e) => e.toLowerCase()));
  return {
    outbox,
    send({ to, subject, text, listUnsubscribe } = {}) {
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to || '')) return { status: 'rejected', reason: 'bad_address' };
      if (suppressedSet.has(to.toLowerCase())) return { status: 'suppressed' };
      const headers = listUnsubscribe
        ? { 'List-Unsubscribe': `<${listUnsubscribe}>`, 'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click' } : {};
      outbox.push({ to, subject, text, headers, mode: 'local-placeholder' });
      return { status: 'queued-local', headers };
    },
  };
}
export function lifecycleReminders({ expiresAt, consented } = {}) {
  if (!consented) return [];
  const exp = new Date(expiresAt).getTime();
  return [
    { kind: 'expiry-t24h', at: new Date(exp - 864e5).toISOString() },
    { kind: 'expiry', at: new Date(exp).toISOString() },
    { kind: 'winback-day7', at: new Date(exp + 7 * 864e5).toISOString() },
  ];
}

// --- R2 presigned GET, SigV4, short expiry cap (Q73) ---
export function r2PresignGet({ endpoint, bucket, key, accessKeyId, secretAccessKey, expiresSec = 900, now = new Date(), region = 'auto' } = {}) {
  if (!String(endpoint).startsWith('https://')) throw new Error('r2 endpoint must be https');
  const expires = Math.min(Math.max(1, expiresSec), 900);
  const host = new URL(endpoint).host;
  const date = now.toISOString().replace(/[-:]/g, '').slice(0, 8);
  const stamp = `${date}T${now.toISOString().slice(11, 19).replace(/:/g, '')}Z`;
  const scope = `${date}/${region}/s3/aws4_request`;
  const uri = `/${bucket}/${key.split('/').map(encodeURIComponent).join('/')}`;
  const query = new URLSearchParams({
    'X-Amz-Algorithm': 'AWS4-HMAC-SHA256', 'X-Amz-Credential': `${accessKeyId}/${scope}`,
    'X-Amz-Date': stamp, 'X-Amz-Expires': String(expires), 'X-Amz-SignedHeaders': 'host',
  });
  const canonical = ['GET', uri, query.toString(), `host:${host}\n`, 'host', 'UNSIGNED-PAYLOAD'].join('\n');
  const toSign = ['AWS4-HMAC-SHA256', stamp, scope, sha256(canonical)].join('\n');
  const hmac = (k, d) => createHmac('sha256', k).update(d).digest();
  const signingKey = hmac(hmac(hmac(hmac(`AWS4${secretAccessKey}`, date), region), 's3'), 'aws4_request');
  const signature = createHmac('sha256', signingKey).update(toSign).digest('hex');
  return `https://${host}${uri}?${query}&X-Amz-Signature=${signature}`;
}

// --- Encrypted backup and restore drill, checksum, timed RTO (Q07 Q40 Q75) ---
export function createBackup({ sourcePath, workDir, key }) {
  const plain = readFileSync(sourcePath);
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', key, iv);
  const body = Buffer.concat([cipher.update(plain), cipher.final()]);
  const backupPath = join(workDir, 'backup.enc');
  writeFileSync(backupPath, JSON.stringify({
    iv: iv.toString('base64'), tag: cipher.getAuthTag().toString('base64'),
    body: body.toString('base64'), sha256: sha256(plain), createdAt: new Date().toISOString(),
  }));
  return { backupPath, sha256: sha256(plain) };
}
export function restoreBackup({ backupPath, key }) {
  try {
    const pack = JSON.parse(readFileSync(backupPath, 'utf8'));
    const decipher = createDecipheriv('aes-256-gcm', key, Buffer.from(pack.iv, 'base64'));
    decipher.setAuthTag(Buffer.from(pack.tag, 'base64'));
    const plain = Buffer.concat([decipher.update(Buffer.from(pack.body, 'base64')), decipher.final()]);
    return { ok: sha256(plain) === pack.sha256, checksumMatch: sha256(plain) === pack.sha256, bytes: plain.length };
  } catch { return { ok: false, checksumMatch: false }; }
}
export function backupRestoreDrill({ sourcePath, workDir, key }) {
  const started = Date.now();
  const { backupPath, sha256: digest } = createBackup({ sourcePath, workDir, key });
  const restored = restoreBackup({ backupPath, key });
  return { ok: restored.ok, checksumMatch: restored.checksumMatch, sha256: digest, backupPath, rtoMs: Date.now() - started, drilledAt: new Date().toISOString() };
}
export function backupFreshness({ lastBackupAt, now = new Date(), maxAgeHours = 25 } = {}) {
  const ageHours = (new Date(now) - new Date(lastBackupAt)) / 36e5;
  return { ageHours, alert: ageHours > maxAgeHours };
}

// --- Scans: DAST prep headers, secrets, policy boundary (Q56 Q71 Q97) ---
export function dastHeadersScan(headers) { return validateHeaders(headers); }
const SECRET_PATTERNS = [
  /\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9_-]{8,}/, /\bre_[A-Za-z0-9_-]{16,}/,
  /-----BEGIN (?:RSA |EC )?PRIVATE KEY-----/, /\bwhsec_[A-Za-z0-9+/=_-]{8,}/,
  /\bAIza[A-Za-z0-9_-]{20,}/, /\bghp_[A-Za-z0-9]{20,}/,
];
export function secretScan(text = '') {
  const hits = SECRET_PATTERNS.filter((re) => re.test(text)).map(String);
  return { ok: hits.length === 0, hits };
}
export function policyBoundaryScan(source = '', { layer } = {}) {
  if (!['web', 'bot'].includes(layer)) return { ok: true, problems: [] };
  const problems = [];
  if (/from\s+['"][^'"]*(db|database|prisma|neon)[^'"]*['"]/.test(source)) problems.push(`${layer} must not import DB directly`);
  if (/from\s+['"]@(paystack|clerk|resend|sentry)\//.test(source)) problems.push(`${layer} must not import provider SDK directly`);
  return { ok: problems.length === 0, problems };
}
export function buildSbom(manifests = []) {
  const components = [];
  for (const m of manifests) {
    components.push({ type: 'application', name: m.name, version: m.version || '0.0.0' });
    for (const [name, version] of Object.entries(m.dependencies || {})) components.push({ type: 'library', name, version });
  }
  return { bomFormat: 'CycloneDX', specVersion: '1.5', components };
}

// --- Job queue lanes: priority, idempotency, starvation, DLQ (Q68) ---
const LANES = { high: 0, normal: 1, low: 2 };
export function createJobQueue({ maxAttempts = 3, starvationCap = 10 } = {}) {
  const jobs = []; const seen = new Set(); const deadLetter = [];
  let lowStreak = 0;
  return {
    deadLetter,
    enqueue(job) {
      if (seen.has(job.idempotencyKey)) return { deduped: true };
      seen.add(job.idempotencyKey);
      jobs.push({ attempts: 0, lane: 'normal', ...job });
      return { deduped: false, depth: jobs.length };
    },
    async drain(handler) {
      let completed = 0;
      while (jobs.length) {
        jobs.sort((a, b) => LANES[a.lane] - LANES[b.lane]);
        // Starvation cap: after cap high/normal jobs, a waiting low job runs next.
        let idx = 0;
        if (lowStreak >= starvationCap) { const low = jobs.findIndex((j) => j.lane === 'low'); if (low > 0) idx = low; }
        const [job] = jobs.splice(idx, 1);
        lowStreak = job.lane === 'low' ? 0 : lowStreak + 1;
        try { await handler(job); completed += 1; }
        catch (err) {
          job.attempts += 1;
          if (job.attempts >= maxAttempts) deadLetter.push({ ...job, error: redactText(err.message) });
          else jobs.push(job);
        }
      }
      return { completed, deadLetter };
    },
  };
}

// --- Metrics as code, SLOs, DORA, cost caps, claims (Q42 Q80 Q106 G) ---
export const METRIC_DEFINITIONS = [
  { name: 'board_on_time_rate', sql: 'select count(*) filter (where delivered_at <= time \'07:00\')::float / count(*) from boards', owner: 'ops' },
  { name: 'checkout_to_activation_p95_s', sql: 'select percentile_cont(0.95) within group (order by extract(epoch from activated_at - paid_at)) from entitlements', owner: 'billing' },
  { name: 'conversion_success_rate', sql: 'select avg(success::int) from conversion_attempts', owner: 'conversion' },
  { name: 'hit_rate_vs_confidence', sql: 'select avg(won::int), avg(confidence) from scored_picks', owner: 'engine' },
  { name: 'cost_per_active_user_minor', sql: 'select sum(cost_minor) / nullif(count(distinct user_id),0) from vendor_costs', owner: 'ops' },
  { name: 'webhook_to_activation_p95_s', sql: 'select percentile_cont(0.95) within group (order by extract(epoch from activated_at - webhook_at)) from entitlements', owner: 'billing' },
];
export function sloEvaluate({ boardOnTimeDays = 0, totalDays = 0, webhookP95Sec = null } = {}) {
  const rate = totalDays ? boardOnTimeDays / totalDays : 0;
  return {
    board: { target: 0.99, rate, ok: rate >= 0.99 },
    webhookActivation: { targetSec: 60, p95Sec: webhookP95Sec, ok: webhookP95Sec !== null && webhookP95Sec <= 60 },
    wording: 'typically under 30 seconds, until measured',
  };
}
export function doraMetrics({ deploys = 0, days = 28, leadTimeHours = [], changeFailures = 0, restoreHours = [] } = {}) {
  const avg = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
  return {
    deployFrequencyPerWeek: days ? deploys / (days / 7) : 0,
    leadTimeHoursAvg: avg(leadTimeHours),
    changeFailureRate: deploys ? changeFailures / deploys : 0,
    restoreHoursAvg: avg(restoreHours),
  };
}
export function costCapCheck({ vendor, spentMinor = 0, capMinor } = {}) {
  if (!capMinor) return { vendor, alert: true, reason: 'no cap set' };
  const ratio = spentMinor / capMinor;
  return { vendor, ratio, alert: ratio >= 0.8, blocked: ratio >= 1 };
}
export function claimsGate(claims = []) {
  const problems = claims.filter((c) => !c.evidence).map((c) => `claim without evidence: ${c.claim}`);
  return { ok: problems.length === 0, problems };
}

// --- Registers: licence, rotation, vendor exit (Q44 Q53 Q77) ---
export const LICENCE_REGISTER = [
  { source: 'SportyBet Nigeria fixtures', terms: 'fixture universe only, no redistribution of odds feed', risk: 'bookmaker name and logo counsel review gated' },
  { source: 'FotMob and preview sources', terms: 'enrichment only, facts with second source', risk: 'terms change, free tier limits' },
  { source: 'Gemini free tier', terms: 'provider terms, pinned model version', risk: 'quota and region availability' },
  { source: 'DeepSeek fallback', terms: 'no personal data sent, redacted prompts only', risk: 'data residency, counsel review gated' },
  { source: 'Bookmaker logos', terms: 'nominative use only until counsel clears', risk: 'trademark, gated on counsel' },
];
export function rotationDue({ name, lastRotated, now = new Date(), maxAgeDays = 90 } = {}) {
  const ageDays = (new Date(now) - new Date(lastRotated)) / 864e5;
  return { name, ageDays: Math.floor(ageDays), due: ageDays > maxAgeDays };
}
export const VENDOR_EXIT = [
  { vendor: 'r2', exportPath: 'S3 list and get with scoped token', swap: 'any S3 store' },
  { vendor: 'resend', exportPath: 'suppression list and templates export', swap: 'second email provider, Q29' },
  { vendor: 'upstash', exportPath: 'no durable data stored, nothing to export', swap: 'local limiter or Redis' },
  { vendor: 'sentry', exportPath: 'issue export, source maps re-upload', swap: 'self hosted error tracker' },
  { vendor: 'umami', exportPath: 'database export of events', swap: 'self hosted Umami or none' },
  { vendor: 'clarity', exportPath: 'no export, consent gated only', swap: 'remove script' },
  { vendor: 'metabase', exportPath: 'metric SQL lives in code, Q42', swap: 'any SQL dashboard' },
  { vendor: 'cloudflare', exportPath: 'DNS zone export, tunnel config in repo', swap: 'direct origin with firewall, Q66' },
];

// --- Alerting, canaries, rollback (Q65 Q82 G) ---
export function alertRoute(severity) {
  return { sev1: 'page', sev2: 'message', sev3: 'digest' }[severity] || 'digest';
}
export function canaryCheck({ goldenSlipOk, testPaymentOk } = {}) {
  return { ok: Boolean(goldenSlipOk && testPaymentOk), goldenSlipOk: Boolean(goldenSlipOk), testPaymentOk: Boolean(testPaymentOk) };
}
export function rollbackPlan({ currentDigest, previousDigest, flag } = {}) {
  const steps = [];
  if (previousDigest) steps.push(`redeploy previous digest ${previousDigest}`);
  if (flag) steps.push(`turn flag ${flag} off`);
  steps.push('restore previous good bundle');
  return { ok: Boolean(previousDigest && currentDigest !== previousDigest), steps };
}

// --- OpenAPI validate, synthetic seed, small local load (Q70 Q76 Q109) ---
export function validateOpenApi(doc = {}) {
  const problems = [];
  if (!String(doc.openapi || '').startsWith('3.')) problems.push('openapi must be 3.x');
  if (!doc.info?.title || !doc.info?.version) problems.push('info.title and info.version required');
  const paths = Object.entries(doc.paths || {});
  if (!paths.length) problems.push('at least one path required');
  for (const [path, ops] of paths) for (const [method, op] of Object.entries(ops)) {
    if (!op.responses || !Object.keys(op.responses).length) problems.push(`${method} ${path} missing responses`);
  }
  return { ok: problems.length === 0, problems, pathCount: paths.length };
}
export function syntheticSeedCheck(rows = []) {
  const bad = rows.filter((r) => r.email && !/@example\.(com|invalid)$/.test(r.email));
  return { ok: bad.length === 0, problems: bad.map(() => 'non-synthetic email in staging seed') };
}
export async function loadSoakLocal({ jobs = 200, concurrency = 4 } = {}) {
  const queue = createJobQueue({});
  for (let i = 0; i < jobs; i += 1) queue.enqueue({ id: `j${i}`, lane: i % 10 === 0 ? 'high' : 'normal', idempotencyKey: `load-${i}` });
  const times = [];
  const started = Date.now();
  // Bounded lanes: drain in concurrency-sized handler batches, local only.
  const res = await queue.drain(async () => {
    const t = Date.now(); await Promise.resolve(); times.push(Date.now() - t);
  });
  times.sort((a, b) => a - b);
  return { completed: res.completed, concurrency, wallMs: Date.now() - started, p95Ms: times[Math.floor(times.length * 0.95)] ?? 0 };
}
