// Ops and security local pack (beta slice 7). Localhost first, zero spend,
// no network calls, no secret values in output: env names only. Configured
// vendor shapes are recorded proof; live proof is gated on deploy and keys.
// Covers Q07 Q29 Q32 Q40 Q42 Q44 Q53 Q56 Q68 Q71 Q73 Q75 Q76 Q77 Q78 Q79
// Q80 Q82 Q97 Q103 Q106 Q109 plus vendor shapes F and gates G. Docs pack:
// docs/OPS-SECURITY.md maps every owned item, including doc-only ones.
import { createHash, createHmac, createCipheriv, createDecipheriv, randomBytes } from 'node:crypto';
import { readFileSync, writeFileSync, chmodSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { validateHeaders } from './security-headers.mjs';

const sha256 = (data) => createHash('sha256').update(data).digest('hex');
// Evaluator inputs are evidence, not hints: only real numbers count, so
// NaN, strings and impossible counts fail closed instead of reading ok.
const isCount = (v) => Number.isInteger(v) && v >= 0;
const isMeasure = (v) => typeof v === 'number' && Number.isFinite(v) && v >= 0;
const asObject = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

// --- Adapter config: missing fails safe to local placeholder (F) ---
export const VENDOR_ENV = {
  resend: ['RESEND_API_KEY'], sentry: ['SENTRY_DSN'],
  r2: ['R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_ENDPOINT'],
  upstash: ['UPSTASH_REDIS_REST_URL', 'UPSTASH_REDIS_REST_TOKEN'],
  umami: ['UMAMI_URL', 'UMAMI_WEBSITE_ID'], clarity: ['CLARITY_PROJECT_ID'],
  metabase: ['METABASE_URL'],
};
// Placeholder, whitespace or malformed URL values fail closed: a vendor
// counts as configured only with a plausible real value for every key.
const PLACEHOLDER_VALUE = /placeholder|changeme|example|your[-_]|replace|dummy|fake|todo|xxx|^<.*>$/i;
function vendorValueOk(key, value) {
  const v = String(value ?? '').trim();
  if (!v || PLACEHOLDER_VALUE.test(v)) return false;
  if (/(DSN|URL|ENDPOINT)$/.test(key)) { try { return new URL(v).protocol === 'https:'; } catch { return false; } }
  return true;
}
export function adapterStatus(env = {}) {
  return Object.fromEntries(Object.entries(VENDOR_ENV).map(([name, keys]) => {
    const configured = keys.every((k) => vendorValueOk(k, env[k]));
    return [name, { configured, mode: configured ? 'vendor-shape' : 'local-placeholder', envNames: keys }];
  }));
}
export function missingConfig(env = {}) {
  return Object.values(VENDOR_ENV).flat().filter((k) => !vendorValueOk(k, env[k]));
}

// --- Redaction: allowlist logging, never denylist (Q79) ---
const LOG_ALLOW = ['level', 'msg', 'traceId', 'referenceId', 'route', 'status', 'latencyMs', 'tokens', 'model', 'vendor', 'kind'];
export function redactText(text = '') {
  return String(text)
    .replace(/\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/-]+=*/gi, (m) => `${m.split(/\s/)[0]} [redacted]`)
    .replace(/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}/g, '[redacted]')
    .replace(/\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]{16,}/g, '[redacted]')
    .replace(/\bAKIA[0-9A-Z]{16}\b/g, '[redacted]')
    .replace(/\bAIza[A-Za-z0-9_-]{16,}/g, '[redacted]')
    .replace(/\bxox[baprs]-[A-Za-z0-9-]{8,}/g, '[redacted]')
    .replace(/\b[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}/g, '[redacted]')
    .replace(/(?:\+234|\b0)[789][01]\d[ -]?\d{3}[ -]?\d{4}\b/g, '[redacted]')
    .replace(/[^\s@]+@[^\s@]+/g, '[redacted]')
    .replace(/((?:[\w-]*[_-])?(?:password|passwd|secret|api[ -]?key|token|dsn))\b\s*(?:is|:|=)?\s*\S+/gi, '$1=[redacted]')
    .replace(/\b(?:sk|pk|re|whsec)_[A-Za-z0-9_-]+/g, '[redacted]');
}
export function structuredLog(fields = {}) {
  const out = {};
  for (const k of LOG_ALLOW) { const v = fields[k]; if (typeof v === 'string') out[k] = redactText(v); else if (typeof v === 'number' || typeof v === 'boolean') out[k] = v; } // objects and arrays dropped, never logged nested
  out.ts = new Date().toISOString();
  return out;
}
export function sentryEnvelope(error, context = {}, { dsn } = {}) {
  const url = new URL(dsn);
  const projectId = url.pathname.replace('/', '');
  const event = { message: redactText(error?.message || error), extra: { route: context.route ? redactText(context.route) : null }, level: 'error' };
  return {
    url: `https://${url.host}/api/${projectId}/envelope/`,
    headers: { 'content-type': 'application/x-sentry-envelope', 'x-sentry-auth': `Sentry sentry_version=7, sentry_key=${url.username}` },
    body: `${JSON.stringify({ sent_at: new Date().toISOString() })}\n${JSON.stringify({ type: 'event' })}\n${JSON.stringify(event)}`,
  };
}
// Prompt hash is HMAC keyed, never unsalted SHA-256: short prompts are
// dictionary-reversible from a plain hash. Callers that need hashes
// comparable across restarts pass hashKey from Secure Vault; without one
// an ephemeral per-process key is used and hashes die with the process.
const EPHEMERAL_HASH_KEY = randomBytes(32);
export function llmObservation({ route, model, tokensIn = 0, tokensOut = 0, latencyMs = 0, prompt = '', hashKey } = {}) {
  const promptHash = createHmac('sha256', hashKey || EPHEMERAL_HASH_KEY).update(String(prompt)).digest('hex');
  return { route, model, tokensIn, tokensOut, latencyMs, promptHash, promptHashKeyed: true, retentionDays: 14 };
}

// --- Tracing: reference id equals trace id (Q78) ---
export function startSpan(name, { parentTraceId = null } = {}) {
  const traceId = parentTraceId || randomBytes(16).toString('hex');
  return { name, traceId, referenceId: traceId, spanId: randomBytes(8).toString('hex') };
}

// --- Local rate limiter, same contract as Upstash shape (F) ---
export function createRateLimiter({ limit = 60, windowMs = 60000 } = {}) {
  // Sliding window of hit timestamps per key: a burst across a fixed
  // window boundary cannot double the limit. Expired keys are swept at
  // most once per window, not on every check.
  const hits = new Map();
  let lastSweep = null;
  return {
    size() { return hits.size; },
    check(key, now = Date.now()) {
      if (lastSweep === null || now - lastSweep >= windowMs) {
        for (const [id, times] of hits) if (!times.some((t) => t > now - windowMs)) hits.delete(id);
        lastSweep = now;
      }
      const times = (hits.get(key) || []).filter((t) => t > now - windowMs);
      if (times.length >= limit) {
        hits.set(key, times);
        return { allowed: false, remaining: 0, retryAfterMs: times[0] + windowMs - now };
      }
      times.push(now);
      hits.set(key, times);
      return { allowed: true, remaining: limit - times.length };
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
      // Header injection guard: no CRLF or control chars in subject or
      // unsubscribe URL, and the URL must be a plain https URL.
      if (/[\r\n\x00-\x1f\x7f]/.test(String(subject ?? ''))) return { status: 'rejected', reason: 'bad_header' };
      if (listUnsubscribe !== undefined && listUnsubscribe !== null && listUnsubscribe !== '') {
        let unsubOk = false;
        try { unsubOk = new URL(listUnsubscribe).protocol === 'https:' && !/[\s<>]/.test(listUnsubscribe); } catch { unsubOk = false; }
        if (!unsubOk) return { status: 'rejected', reason: 'bad_header' };
      }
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
  if (!Number.isFinite(expiresSec)) throw new Error('expiresSec must be a finite number');
  if (!/^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$/.test(String(bucket ?? ''))) throw new Error('bucket must be a valid S3 bucket name');
  if (!key || typeof key !== 'string' || key.startsWith('/') || /[\x00-\x1f\x7f]/.test(key)) throw new Error('key must be a non-empty object key without a leading slash');
  const expires = Math.min(Math.max(1, Math.floor(expiresSec)), 900);
  const host = new URL(endpoint).host;
  const date = now.toISOString().replace(/[-:]/g, '').slice(0, 8);
  const stamp = `${date}T${now.toISOString().slice(11, 19).replace(/:/g, '')}Z`;
  const scope = `${date}/${region}/s3/aws4_request`;
  // SigV4 URI encoding: encodeURIComponent leaves !'()* unescaped.
  const sigv4Encode = (seg) => encodeURIComponent(seg).replace(/[!\'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);
  const uri = `/${bucket}/${key.split('/').map(sigv4Encode).join('/')}`;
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
  // Plaintext hash is returned to the caller for separate storage, never
  // written beside the ciphertext.
  writeFileSync(backupPath, JSON.stringify({
    iv: iv.toString('base64'), tag: cipher.getAuthTag().toString('base64'),
    body: body.toString('base64'), createdAt: new Date().toISOString(),
  }), { mode: 0o600 });
  chmodSync(backupPath, 0o600); // mode on write is ignored for existing files
  return { backupPath, sha256: sha256(plain) };
}
export function restoreBackup({ backupPath, key, expectedSha256, restoredPath }) {
  try {
    const pack = JSON.parse(readFileSync(backupPath, 'utf8'));
    const decipher = createDecipheriv('aes-256-gcm', key, Buffer.from(pack.iv, 'base64'));
    decipher.setAuthTag(Buffer.from(pack.tag, 'base64'));
    const plain = Buffer.concat([decipher.update(Buffer.from(pack.body, 'base64')), decipher.final()]);
    const digest = sha256(plain);
    const checksumMatch = expectedSha256 ? digest === expectedSha256 : null;
    // Never land plaintext on disk when the checksum does not match.
    if (restoredPath && checksumMatch !== false) { writeFileSync(restoredPath, plain, { mode: 0o600 }); chmodSync(restoredPath, 0o600); }
    return { ok: checksumMatch !== false, checksumMatch, sha256: digest, bytes: plain.length, restoredPath: restoredPath || null };
  } catch { return { ok: false, checksumMatch: false }; }
}
export function backupRestoreDrill({ sourcePath, workDir, key }) {
  const { backupPath, sha256: digest } = createBackup({ sourcePath, workDir, key });
  const restoredPath = join(workDir, 'restored.bin');
  const started = Date.now(); // RTO measures restore to disk only, local synthetic data
  const restored = restoreBackup({ backupPath, key, expectedSha256: digest, restoredPath });
  const rtoMs = Date.now() - started;
  const verified = restored.ok && existsSync(restoredPath) && readFileSync(restoredPath).equals(readFileSync(sourcePath));
  return { ok: verified, checksumMatch: restored.checksumMatch, sha256: digest, backupPath, restoredPath, rtoMs, rtoScope: 'local synthetic restore to disk, not a real R2 or database restore', drilledAt: new Date().toISOString() };
}
export function backupFreshness(input = {}) {
  const { lastBackupAt, now = new Date(), maxAgeHours = 25 } = asObject(input);
  const ageHours = (new Date(now) - new Date(lastBackupAt)) / 36e5;
  // Bad date, a future backup or an unreadable bar all alert: none of
  // them proves a fresh backup exists.
  if (!Number.isFinite(ageHours) || ageHours < 0 || !isMeasure(maxAgeHours) || maxAgeHours === 0) {
    return { ageHours: Number.isFinite(ageHours) ? ageHours : null, alert: true };
  }
  return { ageHours, alert: ageHours > maxAgeHours };
}

// --- Scans: DAST prep headers, secrets, policy boundary (Q56 Q71 Q97) ---
export function dastHeadersScan(headers) { return validateHeaders(headers); }
const SECRET_PATTERNS = [
  /\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9_-]{8,}/, /\bre_[A-Za-z0-9_-]{16,}/,
  /-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----/, /\bwhsec_[A-Za-z0-9+/=_-]{8,}/,
  /\bAIza[A-Za-z0-9_-]{20,}/, /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}/,
  /\bgithub_pat_[A-Za-z0-9_]{20,}/, /\bAKIA[0-9A-Z]{16}\b/,
  /\bxox[baprs]-[A-Za-z0-9-]{10,}/, /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/,
  /\b[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}/,
];
const GENERIC_SECRET = /\b(?:api[_-]?key|secret|access[_-]?token)['"]?\s*[:=]\s*['"]([A-Za-z0-9_\-]{16,})['"]/gi;
// A matched value that names itself fake inside the value (the auth test
// fixture style) is a fixture, not a secret, only when the marker words
// dominate the value: after the provider prefix, marker characters must
// be at least the remaining letters. Appending "fake" to a real-looking
// key therefore still flags. Nearby comments exempt nothing, and a real
// key in the same file still flags. This keeps the file allowlist from
// growing. Bare "test" and "example" are not provider markers: test keys
// are still keys, and the AWS documentation example key must keep flagging.
const FAKE_WORDS = ['should_not_appear', 'not_a_real', 'do_not_use', 'placeholder', 'changeme', 'redacted', 'dummy', 'fake'];
function markerDominates(value, extraWords = []) {
  let rest = String(value).toLowerCase().replace(/^[a-z]+_(?:live_|test_)?/, '');
  let markerChars = 0;
  for (const w of [...FAKE_WORDS, ...extraWords]) {
    const parts = rest.split(w);
    if (parts.length > 1) { markerChars += w.length * (parts.length - 1); rest = parts.join(''); }
  }
  const remainingLetters = rest.replace(/[^a-z]/g, '').length;
  return markerChars > 0 && remainingLetters <= markerChars;
}
export function secretScan(text = '') {
  const hits = SECRET_PATTERNS
    .filter((re) => [...String(text).matchAll(new RegExp(re.source, 'g'))]
      .some((m) => !markerDominates(m[0])))
    .map(String);
  for (const m of String(text).matchAll(GENERIC_SECRET)) {
    if (!markerDominates(m[1], ['test', 'example', 'local', 'sim'])) hits.push('generic api_key assignment');
  }
  return { ok: hits.length === 0, hits };
}
// Fixture allowlist entries are pinned: the exemption holds only while the
// file hash matches the pin and the entry has not expired, so any edit to
// an allowlisted file re-triggers scanning and review.
export function allowlistEntryValid(entry, text, now = new Date()) {
  if (!/^[0-9a-f]{64}$/.test(entry?.sha256 ?? '')) return false;
  if (typeof entry?.owner !== 'string' || entry.owner.trim() === '') return false;
  // A garbage expiry must not read as never expiring.
  const expires = new Date(`${entry?.expires}T23:59:59Z`);
  const at = new Date(now);
  if (!Number.isFinite(expires.getTime()) || !Number.isFinite(at.getTime())) return false;
  if (at > expires) return false;
  return sha256(String(text)) === entry.sha256;
}
// Scope honesty: this checks import specifiers in one source text, in
// every import form (static, side-effect, re-export, dynamic, require).
// Which files CI feeds it is named in scripts/security-scan.mjs and in
// docs/OPS-SECURITY.md Q97; an unknown layer fails closed, never passes.
export function policyBoundaryScan(source = '', { layer } = {}) {
  if (!['web', 'bot'].includes(layer)) return { ok: false, problems: [`unknown layer ${layer ?? 'missing'}: policy boundary not checked`] };
  const problems = [];
  const specs = [...String(source).matchAll(/(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)['"`]([^'"`]+)['"`]/g)].map((m) => m[1]);
  const isDb = (spec) => spec.split('/').some((seg) => {
    const s = seg.replace(/^@/, '').replace(/\.(mjs|js|ts|tsx|jsx)$/, '');
    return ['db', 'database', 'prisma', 'neon', 'pg', 'mysql2', 'sqlite3', 'mongoose'].includes(s) || s.startsWith('prisma') || s.startsWith('neon');
  });
  const isProvider = (spec) => ['paystack', 'clerk', 'resend', 'sentry']
    .some((name) => spec === name || spec.startsWith(`${name}/`) || spec.startsWith(`@${name}/`));
  if (specs.some(isDb)) problems.push(`${layer} must not import DB directly`);
  if (specs.some(isProvider)) problems.push(`${layer} must not import provider SDK directly`);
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
// Durability honesty: this queue is in-memory only. A restart loses jobs,
// seen keys and dead letters unless the caller persists snapshot() (the
// persistence seam) and restores it with createJobQueue({ snapshot }).
// Snapshots carry raw job payloads: store them private, never log them.
// The Postgres queue is gated work, not this code. Bounds: depth, seen
// keys and dead letters are capped and pruned oldest first, backoff is
// capped and never blocks ready jobs in other lanes.
const LANES = { high: 0, normal: 1, low: 2 };
const SENSITIVE_KEY = /pass|secret|token|api[-_]?key|authorization|email|phone|prompt|cookie|dsn/i;
function redactValue(value, depth = 0) {
  if (typeof value === 'string') return redactText(value);
  if (Array.isArray(value)) return depth > 5 ? '[redacted]' : value.map((v) => redactValue(v, depth + 1));
  if (value && typeof value === 'object') {
    if (depth > 5) return '[redacted]';
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, SENSITIVE_KEY.test(k) ? '[redacted]' : redactValue(v, depth + 1)]));
  }
  return value;
}
export function createJobQueue({
  maxAttempts = 3, starvationCap = 10, backoffMs = 50, maxBackoffMs = 30000,
  maxDepth = 1000, maxSeen = 10000, maxDeadLetter = 100, snapshot = null,
} = {}) {
  const cap = (v, fallback) => (Number.isFinite(v) && v > 0 ? Math.floor(v) : fallback);
  const limits = {
    attempts: cap(maxAttempts, 3), depth: cap(maxDepth, 1000),
    seen: cap(maxSeen, 10000), deadLetter: cap(maxDeadLetter, 100),
    backoff: cap(maxBackoffMs, 30000),
  };
  const jobs = []; const seen = new Set(); const deadLetter = [];
  let lowStreak = 0; let seq = 0;
  if (snapshot) {
    for (const job of snapshot.jobs || []) {
      if (job?.idempotencyKey && job.lane in LANES) jobs.push({ attempts: 0, readyAt: 0, ...job, seq: seq++ });
    }
    for (const key of (snapshot.seen || []).slice(-limits.seen)) seen.add(key);
    deadLetter.push(...(snapshot.deadLetter || []).slice(-limits.deadLetter));
  }
  const pruneSeen = () => { while (seen.size > limits.seen) seen.delete(seen.values().next().value); };
  return {
    deadLetter,
    durability: 'in-memory-snapshot-seam',
    depth() { return jobs.length; },
    snapshot() {
      return structuredClone({ version: 1, jobs, seen: [...seen], deadLetter });
    },
    enqueue(job) {
      if (!job?.idempotencyKey) throw new Error('idempotencyKey required');
      const lane = job.lane ?? 'normal';
      if (!(lane in LANES)) throw new Error(`unknown lane ${lane}`);
      if (seen.has(job.idempotencyKey)) return { deduped: true };
      if (jobs.length >= limits.depth) return { deduped: false, rejected: true, reason: 'queue_full', depth: jobs.length };
      seen.add(job.idempotencyKey); pruneSeen();
      jobs.push({ attempts: 0, readyAt: 0, ...job, lane, seq: seq++ });
      return { deduped: false, depth: jobs.length };
    },
    async drain(handler) {
      let completed = 0;
      while (jobs.length) {
        const now = Date.now();
        const ready = jobs.filter((j) => (j.readyAt || 0) <= now)
          .sort((a, b) => LANES[a.lane] - LANES[b.lane] || a.seq - b.seq);
        if (!ready.length) {
          const wait = Math.min(...jobs.map((j) => j.readyAt)) - now;
          await new Promise((r) => setTimeout(r, Math.max(1, wait)));
          continue;
        }
        // Starvation cap: after cap high/normal jobs, a waiting low job runs next.
        let job = ready[0];
        if (lowStreak >= starvationCap) job = ready.find((j) => j.lane === 'low') || job;
        jobs.splice(jobs.indexOf(job), 1);
        lowStreak = job.lane === 'low' ? 0 : lowStreak + 1;
        try { await handler(job); completed += 1; }
        catch (err) {
          job.attempts += 1;
          if (job.attempts >= limits.attempts) {
            const { seq: _seq, readyAt: _readyAt, ...rest } = job;
            deadLetter.push({ ...redactValue(rest), error: redactText(err?.message || err) });
            while (deadLetter.length > limits.deadLetter) deadLetter.shift();
          } else {
            // Retry waits in place; ready jobs in other lanes run first.
            job.readyAt = Date.now() + Math.min(backoffMs * job.attempts, limits.backoff);
            jobs.push(job);
          }
        }
      }
      return { completed, deadLetter };
    },
  };
}

// --- Metrics as code, SLOs, DORA, cost caps, claims (Q42 Q80 Q106 G) ---
export const METRIC_DEFINITIONS = [
  { name: 'board_on_time_rate', sql: 'select count(*) filter (where delivered_at::time <= time \'07:00\')::float / nullif(count(*), 0) as board_on_time_rate from boards', owner: 'ops' },
  { name: 'checkout_to_activation_p95_s', sql: 'select percentile_cont(0.95) within group (order by extract(epoch from activated_at - paid_at)) from entitlements', owner: 'billing' },
  { name: 'conversion_success_rate', sql: 'select avg(success::int) from conversion_attempts', owner: 'conversion' },
  { name: 'hit_rate_vs_confidence', sql: 'select avg(won::int), avg(confidence) from scored_picks', owner: 'engine' },
  { name: 'cost_per_active_user_minor', sql: 'select sum(cost_minor) / nullif(count(distinct user_id),0) from vendor_costs', owner: 'ops' },
  { name: 'webhook_to_activation_p95_s', sql: 'select percentile_cont(0.95) within group (order by extract(epoch from activated_at - webhook_at)) from entitlements', owner: 'billing' },
];
export function sloEvaluate(input = {}) {
  const { boardOnTimeDays = 0, totalDays = 0, webhookP95Sec = null } = asObject(input);
  const countsOk = isCount(boardOnTimeDays) && isCount(totalDays)
    && totalDays > 0 && boardOnTimeDays <= totalDays;
  const rate = countsOk ? boardOnTimeDays / totalDays : 0;
  const p95 = isMeasure(webhookP95Sec) ? webhookP95Sec : null;
  return {
    board: { target: 0.99, rate, ok: countsOk && rate >= 0.99 },
    webhookActivation: { targetSec: 60, p95Sec: p95, ok: p95 !== null && p95 <= 60 },
    wording: p95 === null ? 'activation time not yet measured' : `activation p95 ${p95}s measured`,
  };
}
export function doraMetrics(input = {}) {
  const { deploys, days, leadTimeHours = [], changeFailures, restoreHours = [] } = asObject(input);
  // Absence or garbage is not a measurement: the line reads null, which
  // callers print as not measured, never as a rate.
  const avg = (xs) => (Array.isArray(xs) && xs.length && xs.every(isMeasure)
    ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
  const windowOk = isCount(deploys) && isMeasure(days) && days > 0;
  return {
    deployFrequencyPerWeek: windowOk ? deploys / (days / 7) : null,
    leadTimeHoursAvg: avg(leadTimeHours),
    changeFailureRate: isCount(deploys) && deploys > 0 && isCount(changeFailures) && changeFailures <= deploys
      ? changeFailures / deploys : null,
    restoreHoursAvg: avg(restoreHours),
  };
}
export function costCapCheck(input = {}) {
  const { vendor, spentMinor, capMinor } = asObject(input);
  // Unreadable spend blocks like a missing cap: the cap is the real stop.
  if (!isMeasure(spentMinor) || !isMeasure(capMinor) || capMinor === 0) {
    return { vendor, ratio: null, alert: true, blocked: true, reason: 'spend or cap unreadable' };
  }
  const ratio = spentMinor / capMinor;
  return { vendor, ratio, alert: ratio >= 0.8, blocked: ratio >= 1 };
}
export function claimsGate(claims = []) {
  const problems = claims.filter((c) => !c.evidence).map((c) => `claim without evidence: ${c.claim}`);
  return { ok: problems.length === 0, problems };
}

// --- Registers: licence, rotation, vendor exit (Q44 Q53 Q77) ---
export const LICENCE_REGISTER = [
  { source: 'SportyBet Nigeria fixtures', terms: 'fixture universe only, no redistribution of odds feed', risk: 'public data, operator carries the risk' },
  { source: 'FotMob and preview sources', terms: 'enrichment only, facts with second source', risk: 'terms change, free tier limits' },
  { source: 'Gemini free tier', terms: 'provider terms, pinned model version', risk: 'quota and region availability' },
  { source: 'DeepSeek fallback', terms: 'no personal data sent, redacted prompts only', risk: 'data residency, no personal data sent' },
  { source: 'Bookmaker logos', terms: 'nominative use only', risk: 'trademark, operator carries the risk' },
];
export function rotationDue(input = {}) {
  const { name, lastRotated, now = new Date(), maxAgeDays = 90 } = asObject(input);
  const ageDays = (new Date(now) - new Date(lastRotated)) / 864e5;
  // Bad date, a future rotation or an unreadable bar all read as due.
  if (!Number.isFinite(ageDays) || ageDays < 0 || !isMeasure(maxAgeDays) || maxAgeDays === 0) {
    return { name, ageDays: Number.isFinite(ageDays) ? Math.floor(ageDays) : null, due: true };
  }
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
  // Unknown severity pages: a paging shape must fail loud, never digest.
  return { sev1: 'page', sev2: 'message', sev3: 'digest' }[severity] || 'page';
}
export function canaryCheck(input = {}) {
  const { goldenSlipOk, testPaymentOk } = asObject(input);
  // Only a true boolean is canary evidence; "false" is truthy.
  const golden = goldenSlipOk === true;
  const payment = testPaymentOk === true;
  return { ok: golden && payment, goldenSlipOk: golden, testPaymentOk: payment };
}
const DIGEST_RE = /^sha256:[0-9a-f]{64}$/;
export function isPinnedDigest(d) {
  return DIGEST_RE.test(String(d ?? '')) && d !== `sha256:${'0'.repeat(64)}`;
}
export function rollbackPlan({ currentDigest, previousDigest, flag } = {}) {
  const problems = [];
  if (!isPinnedDigest(currentDigest)) problems.push('current digest missing, malformed or zero placeholder');
  if (!isPinnedDigest(previousDigest)) problems.push('previous digest missing, malformed or zero placeholder');
  if (currentDigest && currentDigest === previousDigest) problems.push('previous digest equals current digest');
  const steps = [];
  if (isPinnedDigest(previousDigest)) steps.push(`redeploy previous digest ${previousDigest}`);
  if (flag) steps.push(`turn flag ${flag} off`);
  steps.push('restore previous good bundle');
  return { ok: problems.length === 0, problems, steps };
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
export async function loadSoakLocal({ jobs = 200, concurrency = 4, handler } = {}) {
  const workers = Math.max(1, Math.min(Math.floor(concurrency) || 1, jobs || 1));
  const run = handler || (async () => { await Promise.resolve(); });
  const times = [];
  let next = 0; let completed = 0; let active = 0; let maxConcurrent = 0;
  const started = Date.now();
  await Promise.all(Array.from({ length: workers }, async () => {
    while (next < jobs) {
      const i = next; next += 1;
      active += 1; maxConcurrent = Math.max(maxConcurrent, active);
      const t = Date.now();
      try { await run({ id: `j${i}`, lane: i % 10 === 0 ? 'high' : 'normal', idempotencyKey: `load-${i}` }); completed += 1; }
      finally { active -= 1; times.push(Date.now() - t); }
    }
  }));
  times.sort((a, b) => a - b);
  return { completed, concurrency: workers, maxConcurrent, wallMs: Date.now() - started, p95Ms: times[Math.floor(times.length * 0.95)] ?? 0 };
}
