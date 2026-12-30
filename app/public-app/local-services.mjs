// Local beta services: auth, payments, database.
// Vendor accounts exist (Clerk, Neon, Paystack, Bachs, Resend, Upstash,
// Sentry, R2); their keys plug in through env at deploy, never in code.
// Until then these local placeholders run the same flows end to end:
// register, sign in, checkout, signed webhook, entitlement, chat gate.
// No real money, no subscriber data, no network calls.
import { createHash, createHmac, randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';
import { appendFileSync, closeSync, existsSync, fsyncSync, fstatSync, linkSync, lstatSync, mkdirSync, openSync, readFileSync, readlinkSync, realpathSync, renameSync, statSync, unlinkSync, utimesSync, writeSync } from 'node:fs';
import { hostname } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { createPremiumBenefits } from './premium-benefits.mjs';

export const VENDOR_SLOTS = Object.freeze({
  auth: ['CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET'],
  database: ['DATABASE_URL', 'DATABASE_URL_DIRECT'],
  payments: ['PAYSTACK_SECRET_KEY', 'PAYSTACK_HELPER_PATH', 'NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY'],
  bachs: ['BACHS_API_KEY', 'BACHS_API_URL', 'BACHS_WEBHOOK_SECRET'],
  email: ['RESEND_API_KEY', 'RESEND_FROM'],
  cache: ['UPSTASH_REDIS_REST_URL', 'UPSTASH_REDIS_REST_TOKEN'],
  errors: ['SENTRY_DSN'],
  storage: ['R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_BUCKET', 'R2_ENDPOINT'],
  analytics: ['UMAMI_URL', 'UMAMI_WEBSITE_ID'],
  ai: ['GEMINI_HELPER_PATH', 'GEMINI_API_KEY', 'DEEPSEEK_API_KEY'],
});

// Required names per group. Payments accepts the local Secure Vault
// helper instead of a raw Paystack key; ai accepts any one route for
// status, while production validation separately requires Gemini.
const VENDOR_REQUIRED = Object.freeze({
  auth: VENDOR_SLOTS.auth, database: VENDOR_SLOTS.database,
  payments: ['PAYSTACK_SECRET_KEY'], bachs: ['BACHS_API_KEY', 'BACHS_API_URL'],
  email: VENDOR_SLOTS.email, cache: VENDOR_SLOTS.cache, errors: VENDOR_SLOTS.errors,
  storage: VENDOR_SLOTS.storage, analytics: VENDOR_SLOTS.analytics, ai: ['GEMINI_HELPER_PATH'],
});

const vendorConfigured = (group, env) => group === 'payments'
  ? Boolean(env.PAYSTACK_SECRET_KEY || env.PAYSTACK_HELPER_PATH)
  : group === 'ai'
    ? VENDOR_SLOTS.ai.some((n) => Boolean(env[n]))
    : VENDOR_REQUIRED[group].every((n) => Boolean(env[n]));

// Reports only whether each vendor slot is configured. Values never
// leave. A partly filled group is named vendor-misconfigured, never
// a silent local placeholder, so a half-wired vendor fails closed.
export function vendorStatus(env = process.env) {
  return Object.fromEntries(Object.entries(VENDOR_SLOTS).map(([group, names]) => {
    const configured = vendorConfigured(group, env);
    const present = names.filter((n) => Boolean(env[n]));
    const partial = !configured && present.length > 0;
    const missing = configured ? []
      : VENDOR_REQUIRED[group].filter((n) => !env[n]);
    return [group, { configured, partial, missing, slots: names,
      mode: configured ? 'vendor' : partial ? 'vendor-misconfigured' : 'local-placeholder' }];
  }));
}

export const isProductionEnv = (env = process.env) =>
  env.NODE_ENV === 'production' || env.GOAT_ENV === 'production';

// Env validation with names and codes only, never values. Partial or
// malformed config is an issue in every environment. Production also
// requires every launch vendor, a Gemini primary route, no local
// helper routes, and no live Paystack key while live money is gated.
export function validateVendorEnv(env = process.env) {
  const production = isProductionEnv(env);
  const status = vendorStatus(env);
  const issues = [];
  const add = (vendor, code, missing) =>
    issues.push(missing ? { vendor, code, missing } : { vendor, code });
  for (const [group, st] of Object.entries(status)) {
    if (st.partial) add(group, 'partial_configuration', st.missing);
    else if (production && !st.configured && group !== 'bachs')
      add(group, 'vendor_not_configured', st.missing);
  }
  const httpsUrl = (vendor, name) => {
    if (!env[name]) return;
    try { if (new URL(env[name]).protocol !== 'https:') add(vendor, 'malformed_configuration'); }
    catch { add(vendor, 'malformed_configuration'); }
  };
  httpsUrl('cache', 'UPSTASH_REDIS_REST_URL');
  httpsUrl('storage', 'R2_ENDPOINT');
  // cloud.umami.is serves the browser script only. Server events
  // post to https://gateway.umami.is, so UMAMI_URL must be that
  // exact origin: https, that host, no userinfo, port, path,
  // query or hash. Anything else is malformed config and fails
  // closed, so events never post to a wrong or lookalike host.
  if (env.UMAMI_URL) {
    try {
      const u = new URL(env.UMAMI_URL);
      if (u.protocol !== 'https:' || u.hostname !== 'gateway.umami.is'
        || u.username || u.password || u.port || u.search || u.hash
        || (u.pathname !== '' && u.pathname !== '/'))
        add('analytics', 'malformed_configuration');
    } catch { add('analytics', 'malformed_configuration'); }
  }
  httpsUrl('bachs', 'BACHS_API_URL');
  if (env.SENTRY_DSN) {
    try {
      const dsn = new URL(env.SENTRY_DSN);
      if (dsn.protocol !== 'https:' || !dsn.username || !/^\/\d+$/.test(dsn.pathname))
        add('errors', 'malformed_configuration');
    } catch { add('errors', 'malformed_configuration'); }
  }
  if (env.RESEND_FROM && (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(env.RESEND_FROM.replace(/^.*<|>.*$/g, ''))
      || /example\.invalid/i.test(env.RESEND_FROM)))
    add('email', 'malformed_configuration');
  for (const name of ['DATABASE_URL', 'DATABASE_URL_DIRECT']) {
    if (env[name] && !/^postgres(ql)?:\/\//.test(env[name]))
      add('database', 'malformed_configuration');
  }
  if (env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY
      && !/^pk_(test|live)_/.test(env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY))
    add('auth', 'malformed_configuration');
  if (env.PAYSTACK_SECRET_KEY?.startsWith('sk_live_'))
    add('payments', 'live_money_gated');
  else if (env.PAYSTACK_SECRET_KEY && !env.PAYSTACK_SECRET_KEY.startsWith('sk_test_'))
    add('payments', 'malformed_configuration');
  for (const [vendor, name] of [['ai', 'GEMINI_CHAT_MODEL'], ['ai', 'GEMINI_LIVE_SCORES_MODEL'], ['ai', 'GEMINI_MODEL'], ['ai', 'DEEPSEEK_MODEL']]) {
    if (env[name] && !/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(env[name]))
      add(vendor, 'malformed_configuration');
  }
  if (production && !env.GEMINI_API_KEY) add('ai', 'gemini_primary_missing');
  if (production && (env.GEMINI_HELPER_PATH || env.PAYSTACK_HELPER_PATH))
    add(env.GEMINI_HELPER_PATH ? 'ai' : 'payments', 'helper_route_not_production');
  // One issue per vendor and code, however many names were malformed.
  const seen = new Set();
  const deduped = issues.filter((i) => {
    const k = `${i.vendor}:${i.code}`;
    return seen.has(k) ? false : (seen.add(k), true);
  });
  return { ok: deduped.length === 0, production, issues: deduped };
}

export const LEGAL_VERSION = '2026-12-draft';
const emptyDb = () => ({ users: [], sessions: [], checkouts: [], entitlements: [], webhookEvents: [], audit: [],
  telegramLinkTokens: [], dsrRequests: [], exclusionHashes: [], identityTombstones: [],
  recoveryRequests: [], usage: [], codeHubEntries: [],
  challengeEntries: [], codedDayRegistry: [], freeTrialClaims: [],
  freeTrialClaimIntents: [], premiumBenefits: [] });

// Local database placeholder for Neon. JSON file when a path is given
// (GOAT_LOCAL_DB), in memory otherwise. Same tables the Neon schema has:
// users, subscriptions (entitlements), audit_log, plus sessions/checkouts.
//
// Restore rule, same as the payments store: a file that exists but is
// torn, empty or the wrong shape refuses at boot and is left untouched.
// Booting empty over a bad backup copy would drop users, entitlements
// and webhook dedupe memory while health stays green, and the first
// save would overwrite the evidence. Only a missing file starts empty.
// Unknown keys survive, so a backup from a newer build still restores.
export const LOCAL_DB_COLLECTIONS = Object.freeze([
  ...Object.keys(emptyDb()),
  'bankrollEntries', 'canaryRecords', 'chatJobs', 'costFeed', 'founding', 'historyEvents', 'lifecycleAlerts', 'referrals',
  'referralEmails', 'researchLedger', 'supportThreads', 'telegramLinkAttempts',
  'vendorCalls',
  'telegramLinkCodes', 'telegramLinks', 'telegramUpdates', 'trackingWatches', 'trials',
]);
const DB_COLLECTIONS = LOCAL_DB_COLLECTIONS;
const corruptDb = (detail) => {
  const e = new Error(`local_db_corrupt: ${detail}`);
  e.code = 'local_db_corrupt';
  return e;
};
const localDbWriters = new Map();
export function canonicalLocalDbPath(path) {
  if (!path) return null;
  try { return realpathSync(path); } catch { /* file may not exist yet */ }
  try {
    const link = lstatSync(path);
    if (link.isSymbolicLink()) {
      const target = readlinkSync(path);
      return canonicalLocalDbPath(resolve(dirname(resolve(path)), target));
    }
  } catch { /* not a link */ }
  try { return join(realpathSync(dirname(resolve(path))), basename(path)); }
  catch { return resolve(path); }
}
const lockedDb = () => {
  const e = new Error('local_db_locked: another writer process owns this local database file');
  e.code = 'local_db_locked';
  return e;
};
function acquireLocalDbWriter(path) {
  if (!path) return null;
  const resolved = canonicalLocalDbPath(path);
  mkdirSync(dirname(resolved), { recursive: true });
  // No empty database file is created at open: a missing file
  // starts empty and the first save creates it atomically, so a
  // refused transaction leaves no file behind.
  try {
    if (statSync(resolved).nlink > 1) throw lockedDb();
  } catch (e) { if (e.code === 'local_db_locked') throw e; }
  const held = localDbWriters.get(resolved);
  if (held) { held.count += 1; return held; }
  // Distinct from the B8 claim transaction lock at `${path}.lock`:
  // this writer lock excludes a second writer process for the life
  // of the handle, the claim lock serialises one claim transaction,
  // and the save lock serialises one atomic replace. Lock order is
  // writer, then claim, then save, never reverse.
  const lockPath = `${resolved}.writer.lock`;
  const token = randomBytes(16).toString('hex');
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const fd = openSync(lockPath, 'wx', 0o600);
      try {
        writeSync(fd, JSON.stringify({ pid: process.pid, hostname: hostname(), token,
          createdAt: new Date().toISOString() }));
        fsyncSync(fd);
      } finally { closeSync(fd); }
      const writer = { path: resolved, key: resolved, lockPath, token, count: 1, api: null,
        heartbeat: setInterval(() => {
          try {
            const owner = JSON.parse(readFileSync(lockPath, 'utf8'));
            if (owner.token !== token) { clearInterval(writer.heartbeat); return; }
            const t = new Date(); utimesSync(lockPath, t, t);
          } catch { /* released */ }
        }, 5000) };
      writer.heartbeat.unref?.();
      localDbWriters.set(resolved, writer);
      return writer;
    } catch (e) {
      if (e.code !== 'EEXIST') throw e;
      let owner = null;
      let ageMs = 0;
      try {
        owner = JSON.parse(readFileSync(lockPath, 'utf8'));
        ageMs = Date.now() - statSync(lockPath).mtimeMs;
      } catch { /* malformed lock is handled by age below */ }
      const pid = Number(owner?.pid);
      let alive = false;
      if (owner?.hostname === hostname()
        && Number.isInteger(pid) && pid > 0 && pid !== process.pid) {
        try { process.kill(pid, 0); alive = true; } catch (err) { alive = err.code === 'EPERM'; }
      }
      const sameHostAlive = owner?.hostname === hostname() && alive;
      const stale = !sameHostAlive && ((pid === process.pid && ageMs > 30000)
        || (pid !== process.pid && ageMs > 30000)
        || (owner?.hostname === hostname()
          && Number.isInteger(pid) && pid > 0 && pid !== process.pid && !alive));
      if (!stale) throw lockedDb();
      const stalePath = `${lockPath}.stale-${token}`;
      try { renameSync(lockPath, stalePath); }
      catch (err) { if (err.code === 'ENOENT') continue; throw lockedDb(); }
      let moved = null;
      try { moved = JSON.parse(readFileSync(stalePath, 'utf8')); } catch { /* malformed */ }
      let movedAgeMs = Infinity;
      try { movedAgeMs = Date.now() - statSync(stalePath).mtimeMs; } catch { /* gone */ }
      if ((owner?.token && moved?.token !== owner.token)
        || (!moved?.token && movedAgeMs <= 10000)) {
        try { linkSync(stalePath, lockPath); } catch { /* another owner won */ }
        try { unlinkSync(stalePath); } catch { /* already gone */ }
        throw lockedDb();
      }
      try { unlinkSync(stalePath); } catch { /* already gone */ }
    }
  }
  throw lockedDb();
}
function releaseLocalDbWriter(writer) {
  if (!writer) return;
  writer.count -= 1;
  if (writer.count > 0) return;
  clearInterval(writer.heartbeat);
  localDbWriters.delete(writer.key || writer.path);
  try {
    const owner = JSON.parse(readFileSync(writer.lockPath, 'utf8'));
    if (owner.token === writer.token) unlinkSync(writer.lockPath);
  } catch { /* a missing or replaced lock is not ours to remove */ }
}
export function withLocalDbSaveLock(path, fn) {
  if (!path) return fn();
  const resolved = canonicalLocalDbPath(path);
  mkdirSync(dirname(resolved), { recursive: true });
  const lockPath = `${resolved}.save.lock`;
  const token = randomBytes(16).toString('hex');
  const deadline = Date.now() + 2000;
  for (;;) {
    try {
      const fd = openSync(lockPath, 'wx', 0o600);
      try {
        writeSync(fd, JSON.stringify({ pid: process.pid, hostname: hostname(), token,
          createdAt: new Date().toISOString() }));
        fsyncSync(fd);
      } finally { closeSync(fd); }
      break;
    } catch (e) {
      if (e.code !== 'EEXIST') throw e;
      let ageMs = 0;
      let owner = null;
      try {
        owner = JSON.parse(readFileSync(lockPath, 'utf8'));
        ageMs = Date.now() - statSync(lockPath).mtimeMs;
      } catch { /* malformed lock handled by age */ }
      const ownerPid = Number(owner?.pid);
      let ownerAlive = false;
      if (owner?.hostname === hostname() && Number.isInteger(ownerPid)
        && ownerPid > 0 && ownerPid !== process.pid) {
        try { process.kill(ownerPid, 0); ownerAlive = true; }
        catch (err) { ownerAlive = err.code === 'EPERM'; }
      }
      if (ageMs > 10000 && !ownerAlive
        && !(ownerPid === process.pid && ageMs <= 30000)) {
        const stalePath = `${lockPath}.stale-${token}`;
        try {
          renameSync(lockPath, stalePath);
          const moved = JSON.parse(readFileSync(stalePath, 'utf8').toString());
          let movedAgeMs = Infinity;
      try { movedAgeMs = Date.now() - statSync(stalePath).mtimeMs; } catch { /* gone */ }
      if ((owner?.token && moved?.token !== owner.token)
        || (!moved?.token && movedAgeMs <= 10000)) {
            try { linkSync(stalePath, lockPath); } catch { /* another owner won */ }
          }
          try { unlinkSync(stalePath); } catch { /* gone */ }
          continue;
        } catch { /* another contender won */ }
      }
      if (Date.now() >= deadline) throw lockedDb();
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 10);
    }
  }
  try {
    return fn();
  } finally {
    try {
      const owner = JSON.parse(readFileSync(lockPath, 'utf8'));
      if (owner.token === token) unlinkSync(lockPath);
    } catch { /* missing or replaced lock is not ours */ }
  }
}
export function createLocalDb({
  path: inputPath = null, initialData = null, onSave = null, mode = null,
  lockWaitMs = 10000, lockStaleMs = 30000,
} = {}) {
  const path = canonicalLocalDbPath(inputPath);
  const writer = acquireLocalDbWriter(path);
  if (writer?.api) {
    const handle = Object.create(writer.api);
    let handleClosed = false;
    handle.close = () => {
      if (handleClosed) return;
      handleClosed = true;
      releaseLocalDbWriter(writer);
    };
    return handle;
  }
  let data = emptyDb();
  try {
  if (initialData !== null) {
    if (!initialData || typeof initialData !== 'object' || Array.isArray(initialData))
      throw corruptDb('initial database shape is not an object');
    for (const key of DB_COLLECTIONS) {
      if (key in initialData && !Array.isArray(initialData[key]))
        throw corruptDb(`db collection ${key} is not an array`);
    }
    data = { ...emptyDb(), ...structuredClone(initialData) };
  }
  if (path) {
    let raw = null;
    try { raw = readFileSync(path, 'utf8'); } catch (e) {
      if (e.code !== 'ENOENT') throw corruptDb(`unreadable db file (${e.code || 'read_error'})`);
    }
    if (raw !== null && raw.trim() === '')
      throw corruptDb('db file is empty');
    if (raw !== null) {
      let parsed;
      try { parsed = JSON.parse(raw); } catch { throw corruptDb('db file is not valid JSON'); }
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
        throw corruptDb('db file shape is not an object');
      for (const key of DB_COLLECTIONS) {
        if (key in parsed && !Array.isArray(parsed[key]))
          throw corruptDb(`db collection ${key} is not an array`);
      }
      data = { ...emptyDb(), ...parsed };
    }
  }
  } catch (e) {
    releaseLocalDbWriter(writer);
    throw e;
  }
  // CP-18 join: admin writes staff replies and queue state into
  // this same file. A save here (even a session touch) must never
  // clobber them with stale memory, so support threads merge with
  // the disk copy first: union by id, newer updatedAt wins, then
  // more messages, then a version carrying queue state. Ids purged
  // on account delete stay deleted. The database adapter replaces
  // this file seam at deploy.
  const purgedThreadIds = new Set();
  const purgedCodeHubIds = new Set();
  const purgedReporterIds = new Set();
  const purgedChallengeIds = new Set();
  const mergeSupportThreads = () => {
    if (!existsSync(path)) return;
    let disk;
    try { disk = JSON.parse(readFileSync(path, 'utf8')).supportThreads; } catch { return; }
    if (!Array.isArray(disk)) return;
    const newer = (a, b) => {
      const at = String(a.updatedAt || ''), bt = String(b.updatedAt || '');
      if (at !== bt) return at > bt ? a : b;
      const am = (a.messages || []).length, bm = (b.messages || []).length;
      if (am !== bm) return am > bm ? a : b;
      if (Boolean(a.queueStatus) !== Boolean(b.queueStatus)) return a.queueStatus ? a : b;
      return a;
    };
    const byId = new Map();
    for (const t of disk) if (t?.id && !purgedThreadIds.has(t.id)) byId.set(t.id, t);
    for (const t of data.supportThreads || []) {
      if (!t?.id || purgedThreadIds.has(t.id)) continue;
      byId.set(t.id, byId.has(t.id) ? newer(t, byId.get(t.id)) : t);
    }
    data.supportThreads = [...byId.values()];
  };
  // Same join for Code Hub: admin moderation writes decisions into
  // this file, so a save here must not clobber them with stale
  // memory. Union by id; the copy with more moderation history
  // wins, then more reports, then memory.
  const mergeCodeHubEntries = () => {
    if (!existsSync(path)) return;
    let disk;
    try { disk = JSON.parse(readFileSync(path, 'utf8')).codeHubEntries; } catch { return; }
    if (!Array.isArray(disk)) return;
    // A deleted account reports must not resurrect from disk:
    // strip them from both copies before scoring (B46).
    const strip = (e) => {
      if (!purgedReporterIds.size || !(e.reports || []).some((r) => purgedReporterIds.has(r.reporterId))) return e;
      const reports = e.reports.filter((r) => !purgedReporterIds.has(r.reporterId));
      return { ...e, reports, reportCount: reports.length,
        activeReportCount: reports.filter((r) => r.active).length,
        ...(e.status === 'reported' && !reports.some((r) => r.active)
          ? { status: 'visible', moderation: 'unreviewed' } : {}) };
    };
    disk = disk.map(strip);
    data.codeHubEntries = (data.codeHubEntries || []).map(strip);
    const score = (e) => [(e.moderationHistory || []).length, (e.reports || []).length];
    const byId = new Map();
    for (const e of disk) if (e?.id && !purgedCodeHubIds.has(e.id)) byId.set(e.id, e);
    for (const e of data.codeHubEntries || []) {
      if (!e?.id || purgedCodeHubIds.has(e.id)) continue;
      const other = byId.get(e.id);
      if (!other) { byId.set(e.id, e); continue; }
      const [ah, ar] = score(e); const [bh, br] = score(other);
      if (ah > bh || (ah === bh && ar >= br)) byId.set(e.id, e);
    }
    data.codeHubEntries = [...byId.values()];
  };
  // Same join for Challenge entries (B39): admin moderation writes
  // decisions into this file, so a save here must not clobber them
  // with stale memory. Union by id; the copy with more moderation
  // history wins, then a settled copy, then memory.
  const mergeChallengeEntries = () => {
    if (!existsSync(path)) return;
    let disk;
    try { disk = JSON.parse(readFileSync(path, 'utf8')).challengeEntries; } catch { return; }
    if (!Array.isArray(disk)) return;
    const score = (e) => [(e.moderationHistory || []).length, e.settledAt ? 1 : 0];
    const byId = new Map();
    for (const e of disk) if (e?.id && !purgedChallengeIds.has(e.id)) byId.set(e.id, e);
    for (const e of data.challengeEntries || []) {
      if (!e?.id || purgedChallengeIds.has(e.id)) continue;
      const other = byId.get(e.id);
      if (!other) { byId.set(e.id, e); continue; }
      const [ah, as] = score(e); const [bh, bs] = score(other);
      if (ah > bh || (ah === bh && as >= bs)) byId.set(e.id, e);
    }
    data.challengeEntries = [...byId.values()];
  };
  // Admin-owned collections (cost feed, vendor call records) live in
  // the same shared file. A save from stale public app memory must
  // never clobber them: disk fills an empty memory copy, and when
  // both hold rows the newer updated stamp wins.
  const mergeAdminCollections = () => {
    if (!existsSync(path)) return;
    let disk;
    try { disk = JSON.parse(readFileSync(path, 'utf8')); } catch { return; }
    if (!disk || typeof disk !== 'object' || Array.isArray(disk)) return;
    for (const name of ['costFeed', 'vendorCalls']) {
      const diskRows = disk[name];
      if (!Array.isArray(diskRows)) continue;
      const memRows = Array.isArray(data[name]) ? data[name] : [];
      if (memRows.length === 0 && diskRows.length > 0) {
        data[name] = diskRows;
        const stamp = disk[`${name}UpdatedAt`];
        if (stamp !== undefined) data[`${name}UpdatedAt`] = stamp;
        continue;
      }
      if (memRows.length > 0 && diskRows.length > 0) {
        const at = String(data[`${name}UpdatedAt`] || '');
        const bt = String(disk[`${name}UpdatedAt`] || '');
        if (bt > at) {
          data[name] = diskRows;
          data[`${name}UpdatedAt`] = disk[`${name}UpdatedAt`];
        }
      }
    }
  };
  let transactionDepth = 0;
  const writerOwnsLock = () => {
    if (!writer) return true;
    try {
      return JSON.parse(readFileSync(writer.lockPath, 'utf8'))?.token
        === writer.token;
    } catch { return false; }
  };
  // Returns true once the rename has landed. A failure after that
  // point is an unknown commit outcome, never a clean rollback.
  const saveInternal = (onRenamed = null) => {
    if (!path) return false;
    mergeAdminCollections();
    if (!writerOwnsLock()) throw lockedDb();
    mergeSupportThreads();
    mergeCodeHubEntries();
    mergeChallengeEntries();
    mkdirSync(dirname(path), { recursive: true });
    // Atomic replace, owner only: the file holds password hashes and
    // session hashes. A crash mid save leaves the old or the new
    // state, never a torn file the next boot must refuse.
    const tmp = `${path}.tmp-${process.pid}-${randomBytes(6).toString('hex')}`;
    const fd = openSync(tmp, 'w', 0o600);
    try {
      writeSync(fd, JSON.stringify(data, null, 2));
      fsyncSync(fd);
    } finally { closeSync(fd); }
    if (writer) {
      let hardlinked = false;
      try { hardlinked = statSync(path).nlink > 1; } catch { /* replaced */ }
      if (!writerOwnsLock() || hardlinked) {
        try { unlinkSync(tmp); } catch { /* gone */ }
        throw lockedDb();
      }
    }
    renameSync(tmp, path);
    if (onRenamed) onRenamed();
    // Directory fsync is best effort: Windows returns EPERM or EINVAL
    // for a directory handle. The file data was already fsynced and
    // the rename landed, so only unsupported-platform errors are
    // ignored; every other error still surfaces.
    let dirFd;
    try {
      dirFd = openSync(dirname(path), 'r');
      fsyncSync(dirFd);
    } catch (error) {
      const unsupported = process.platform === 'win32'
        && ['EPERM', 'EINVAL', 'EISDIR', 'ENOTSUP'].includes(error?.code);
      if (!unsupported) throw error;
    } finally {
      if (dirFd !== undefined) closeSync(dirFd);
    }
    return true;
  };
  const save = ({ transient = false } = {}) => {
    if (transactionDepth > 0) return;
    if (path) withLocalDbSaveLock(path, () => saveInternal());
    // Production storage is asynchronous. The composition root marks
    // the snapshot dirty here and the HTTP response gate waits for the
    // Neon transaction before it sends a success response. A transient
    // save, such as a session last-seen touch, rides with the next
    // real commit instead of rewriting the whole snapshot on a read.
    if (onSave && !transient) onSave(data);
  };
  // B8 claim transaction. One cross-process exclusive lock file is
  // held across reload, evaluate, draft mutation, audit append, one
  // save, fsync, rename, and directory fsync, so stale process
  // memory cannot reveal twice. The mutator returns a result; a
  // result with commit false rolls the draft back with no save.
  // Audit rows are appended to data.audit inside the mutator and
  // commit in the same save, never separately before it. A save
  // failure before rename rolls back as claim_persistence_failed.
  // A failure after rename is claim_outcome_unknown: the caller
  // must not show the slip and must not reshow on retry. Lock
  // ownership is a random token written inside the lock file with
  // the owner process identifier and heartbeat time. A lock is
  // stolen only when its owner process is proven dead, or when no
  // owner can be read from it and its heartbeat is stale beyond
  // the named bound; every steal is recorded in a sidecar log
  // beside the database before the lock is removed. A live owner
  // is never stolen, however stale the heartbeat, because a slow
  // synchronous save cannot heartbeat while it runs; waiters time
  // out as claim_persistence_failed instead. Release removes the
  // lock only when token and inode still prove it is ours, and
  // ownership lost before the save fails closed as
  // claim_outcome_unknown with nothing written. A dead owner whose
  // process identifier was reused by a live process reads as live
  // and blocks until that process ends; that is the named limit
  // of the local adapter. The production database adapter
  // replaces this seam at deploy.
  const transact = (mutator) => {
    if (!path) {
      const snapshot = structuredClone(data);
      try {
        const result = mutator(data);
        if (result?.commit === false) data = snapshot;
        else if (onSave) onSave(data);
        return result;
      } catch (e) { data = snapshot; throw e; }
    }
    mkdirSync(dirname(path), { recursive: true });
    const lockPath = `${path}.lock`;
    const deadline = Date.now() + lockWaitMs;
    const lockToken = randomBytes(16).toString('hex');
    const parseLock = (raw) => {
      try {
        const parsed = JSON.parse(raw);
        if (parsed && Number.isInteger(parsed.pid)) return parsed;
      } catch { /* legacy shape below */ }
      const legacy = /^(\d+)\s+(\d+)$/.exec(String(raw).trim());
      return legacy ? { pid: Number(legacy[1]), token: null,
        heartbeatAt: Number(legacy[2]) } : null;
    };
    const pidAlive = (pid) => {
      if (!Number.isInteger(pid) || pid <= 0) return false;
      if (pid === process.pid) return true;
      try { process.kill(pid, 0); return true; }
      catch (e) { return e.code === 'EPERM'; }
    };
    let lockFd = null;
    // Every retry path in the acquire loop is bounded by the same
    // deadline and the same wait, including a steal whose sidecar
    // append or unlink throws and a lock read that keeps throwing.
    // Expiry throws claim_persistence_failed naming the lock and
    // sidecar state classes only, never raw lock content, and
    // nothing has been written. An unrecorded steal never happens:
    // a failed append leaves the lock in place until the deadline.
    const waitOrThrow = (detail) => {
      if (Date.now() > deadline) {
        const err = new Error('db_lock_timeout');
        err.code = 'claim_persistence_failed';
        err.detail = detail;
        throw err;
      }
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25);
    };
    // Steal records are appended once per exact judged lock
    // content, so an unlink that keeps throwing after a recorded
    // steal does not spam the sidecar on every retry.
    let recordedStealRaw = null;
    while (lockFd === null) {
      try {
        lockFd = openSync(lockPath, 'wx', 0o600);
        writeSync(lockFd, JSON.stringify({ pid: process.pid,
          token: lockToken, startedAt: Date.now(),
          heartbeatAt: Date.now() }));
        fsyncSync(lockFd);
      } catch (e) {
        if (e.code !== 'EEXIST') {
          // Create, write, or sync failed. Remove a partial lock
          // this process just created so it cannot block others
          // as an unowned stale lock, then fail by name.
          if (lockFd !== null) {
            try { closeSync(lockFd); } catch { /* already closed */ }
            lockFd = null;
            try {
              if (parseLock(readFileSync(lockPath, 'utf8'))?.token
                === lockToken) unlinkSync(lockPath);
            } catch { /* already gone or replaced */ }
          }
          const err = new Error('db_lock_create_failed');
          err.code = 'claim_persistence_failed';
          err.detail = { lock: 'create_failed', sidecar: 'not_attempted' };
          err.cause = e;
          throw err;
        }
        let raw = null; let mtimeMs = null;
        try { raw = readFileSync(lockPath, 'utf8');
          mtimeMs = statSync(lockPath).mtimeMs; }
        catch {
          waitOrThrow({ lock: 'unreadable', sidecar: 'not_attempted' });
          continue;
        }
        const owner = parseLock(raw);
        const stealReason = owner && !pidAlive(owner.pid) ? 'owner_dead'
          : !owner && Date.now() - mtimeMs > lockStaleMs
            ? 'heartbeat_stale_unowned' : null;
        if (stealReason) {
          const lockState = stealReason === 'owner_dead'
            ? 'dead_owner' : 'unowned_stale';
          if (recordedStealRaw !== raw) {
            try {
              appendFileSync(`${path}.lock-steals.log`,
                `${JSON.stringify({ at: new Date().toISOString(),
                  stolenPid: owner?.pid ?? null,
                  stolenTokenHash: owner?.token
                    ? createHash('sha256').update(owner.token).digest('hex')
                    : null,
                  reason: stealReason, byPid: process.pid })}\n`,
                { mode: 0o600 });
              recordedStealRaw = raw;
            } catch {
              waitOrThrow({ lock: lockState, sidecar: 'append_failed' });
              continue;
            }
          }
          // Remove only the exact lock judged stealable. If the
          // content changed, a new owner holds it; judge again
          // after the same bounded wait.
          let removed = false;
          try {
            if (readFileSync(lockPath, 'utf8') === raw) {
              unlinkSync(lockPath);
              removed = true;
            }
          } catch {
            waitOrThrow({ lock: lockState, sidecar: 'unlink_failed' });
            continue;
          }
          if (!removed) {
            waitOrThrow({ lock: 'replaced', sidecar: 'recorded' });
          }
          continue;
        }
        waitOrThrow({ lock: 'live_owner', sidecar: 'not_attempted' });
      }
    }
    const lockIsOurs = () => {
      try {
        return parseLock(readFileSync(lockPath, 'utf8'))?.token === lockToken
          && statSync(lockPath).ino === fstatSync(lockFd).ino;
      } catch { return false; }
    };
    try {
      if (existsSync(path)) {
        let parsed;
        try { parsed = JSON.parse(readFileSync(path, 'utf8')); }
        catch { throw corruptDb('db file is not valid JSON'); }
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
          throw corruptDb('db file shape is not an object');
        for (const key of DB_COLLECTIONS) {
          if (key in parsed && !Array.isArray(parsed[key]))
            throw corruptDb(`db collection ${key} is not an array`);
        }
        data = { ...emptyDb(), ...parsed };
      }
      const snapshot = structuredClone(data);
      let result;
      try { result = mutator(data); }
      catch (e) { data = snapshot; throw e; }
      if (result?.commit === false) { data = snapshot; return result; }
      if (!lockIsOurs()) {
        // Ownership was lost during the transaction. Another owner
        // may have committed from a newer reload, so this draft
        // must not land and the outcome is unknown, never a clean
        // rollback the caller could retry into a second reveal.
        data = snapshot;
        const err = new Error('claim_outcome_unknown');
        err.code = err.message;
        throw err;
      }
      let landed = false;
      try {
        saveInternal(() => { landed = true; });
        // A committed claim must also mark the production snapshot
        // dirty, or it would land only in local memory and file.
        if (onSave) onSave(data);
      }
      catch (e) {
        data = snapshot;
        // The rename is the commit point. Failure before it rolls
        // back cleanly; failure after it means the commit landed
        // and only its confirmation failed.
        const err = new Error(landed ? 'claim_outcome_unknown'
          : 'claim_persistence_failed');
        err.code = err.message;
        err.cause = e;
        throw err;
      }
      return result;
    } finally {
      // Never delete a lock this process does not own: a
      // replacement owner lock must survive this transaction.
      try { if (lockIsOurs()) unlinkSync(lockPath); } catch { /* gone */ }
      try { closeSync(lockFd); } catch { /* already closed */ }
    }
  };
  let closed = false;
  const api = {
    get data() { return data; },
    mode: mode || (path ? 'local-development-file' : 'local-development-memory'),
    save,
    transact,
    // One in-memory mutation and one atomic file replace. A failed
    // commit restores the pre-transaction snapshot in memory and the
    // file still holds that same state, so retry is idempotent.
    transaction(fn) {
      if (transactionDepth > 0) return fn();
      const snapshot = structuredClone(data);
      transactionDepth += 1;
      let result;
      try {
        result = fn();
      } catch (e) {
        transactionDepth -= 1;
        data = snapshot;
        throw e;
      }
      transactionDepth -= 1;
      try {
        api.save();
      } catch (e) {
        data = snapshot;
        throw e;
      }
      return result;
    },
    close() {
      if (closed) return;
      closed = true;
      releaseLocalDbWriter(writer);
    },
    // The admin support queue writes staff replies into this same
    // file (CP-18 join). Reload one collection from disk before a
    // support read or write, so a staff reply shows in the user
    // thread and the next save here cannot clobber it. A missing or
    // unreadable file keeps memory as is, never wipes it.
    // Account delete: drop the user threads and remember the ids,
    // so the save merge cannot resurrect them from disk.
    purgeSupportThreads(userId) {
      // Scan disk too: a thread only on disk must not resurrect.
      let disk = [];
      try { disk = JSON.parse(readFileSync(path, 'utf8')).supportThreads || []; } catch { /* memory only */ }
      for (const t of [...(data.supportThreads || []), ...disk])
        if (t?.userId === userId && t.id) purgedThreadIds.add(t.id);
      data.supportThreads = (data.supportThreads || []).filter((t) => t.userId !== userId);
    },
    purgeCodeHubEntries(userId) {
      purgedReporterIds.add(userId);
      let disk = [];
      try { disk = JSON.parse(readFileSync(path, 'utf8')).codeHubEntries || []; } catch { /* memory only */ }
      for (const e of [...(data.codeHubEntries || []), ...disk])
        if (e?.submitterId === userId && e.id) purgedCodeHubIds.add(e.id);
      data.codeHubEntries = (data.codeHubEntries || [])
        .filter((e) => e.submitterId !== userId);
    },
    purgeChallengeEntries(userId) {
      let disk = [];
      try { disk = JSON.parse(readFileSync(path, 'utf8')).challengeEntries || []; } catch { /* memory only */ }
      for (const e of [...(data.challengeEntries || []), ...disk])
        if (e?.userId === userId && e.id) purgedChallengeIds.add(e.id);
      data.challengeEntries = (data.challengeEntries || [])
        .filter((e) => e.userId !== userId);
    },
    reloadCollection(name) {
      if (!path || !existsSync(path)) return false;
      try {
        const fresh = JSON.parse(readFileSync(path, 'utf8'));
        if (!Array.isArray(fresh[name])) return false;
        data[name] = fresh[name];
        return true;
      } catch { return false; }
    },
    audit(action, detail = {}, nowMs = Date.now()) {
      data.audit.push({ id: data.audit.length + 1, action, detail, at: new Date(nowMs).toISOString() });
      api.save();
    },
    counts() {
      return { users: data.users.length, sessions: data.sessions.length, checkouts: data.checkouts.length, entitlements: data.entitlements.length, audit: data.audit.length, referralEmailDead: (data.referralEmails || []).filter((row) => row.status === 'failed').length };
    },
  };
  if (writer) writer.api = api;
  return api;
}

const hashToken = (t) => createHash('sha256').update(t).digest('hex');
// SEC-015 identity tombstones. Deleting an account must not reset
// the one-time trial or a self exclusion when the same identity
// rejoins. Only a salted-by-kind hash and two flags survive: no
// email, Clerk subject or Telegram identifier is retained in plain
// text. A brand new identity at the provider is a new person to
// this store; identity strength itself is the provider step.
export const identityHash = (kind, value) =>
  createHash('sha256').update(`${kind}:${String(value).trim().toLowerCase()}`).digest('hex');
export function tombstoneFor(db, kind, value) {
  if (value === null || value === undefined || String(value) === '') return null;
  const hash = identityHash(kind, value);
  return (db.data.identityTombstones || []).find((t) => t.hash === hash) || null;
}
export function recordTombstone(db, kind, value, { trialUsed = false, excluded = false,
  referralClaimUsed = false, referralRewardedCount = 0,
  referralRewardedAt = [], foundingSeq = null } = {}, at) {
  if (value === null || value === undefined || String(value) === '') return null;
  db.data.identityTombstones = db.data.identityTombstones || [];
  const hash = identityHash(kind, value);
  let row = db.data.identityTombstones.find((t) => t.hash === hash);
  if (!row) {
    row = { hash, kind, trialUsed: false, excluded: false,
      referralClaimUsed: false, referralRewardedCount: 0,
      referralRewardedAt: [], foundingSeq: null, deletedAt: at || null };
    db.data.identityTombstones.push(row);
  }
  row.trialUsed = row.trialUsed || trialUsed;
  row.excluded = row.excluded || excluded;
  row.referralClaimUsed = row.referralClaimUsed || referralClaimUsed;
  row.referralRewardedCount = Math.max(row.referralRewardedCount || 0,
    referralRewardedCount || 0);
  row.referralRewardedAt = [...new Set([
    ...(row.referralRewardedAt || []), ...(referralRewardedAt || []),
  ])].sort((a, b) => a - b).slice(-3);
  if (foundingSeq && !row.foundingSeq) row.foundingSeq = foundingSeq;
  if (at) row.deletedAt = at;
  return row;
}
const hashPassword = (password, salt = randomBytes(16).toString('hex')) =>
  ({ salt, hash: scryptSync(password, salt, 64).toString('hex') });
function passwordMatches(password, stored) {
  const candidate = Buffer.from(scryptSync(password, stored.salt, 64).toString('hex'));
  const expected = Buffer.from(stored.hash);
  return candidate.length === expected.length && timingSafeEqual(candidate, expected);
}
const publicUser = (u) => ({ id: u.id, email: u.email ?? null, createdAt: u.createdAt, ageDeclared18: true,
  authProvider: u.authProvider || 'local', roles: u.roles?.length ? u.roles : ['viewer'],
  displayName: u.displayName || '', emailConfirmed: Boolean(u.emailConfirmedAt),
  telegramLinked: Boolean(u.telegramId), legalAccepted: u.legalVersion === LEGAL_VERSION,
  legalVersion: u.legalVersion || null });

// Local auth placeholder for Clerk. Passwords are scrypt-hashed, session
// tokens are stored hashed, 18+ declaration is required, fail closed.
export function createLocalAuth({ db, now = () => Date.now(), sessionTtlMs = 12 * 3600e3,
  idleTtlMs = 30 * 60_000, maxLoginFailures = 5, lockoutMs = 30 * 60_000 } = {}) {
  db.data.telegramLinkTokens = db.data.telegramLinkTokens || [];
  db.data.dsrRequests = db.data.dsrRequests || [];
  db.data.exclusionHashes = db.data.exclusionHashes || [];
  const failures = new Map(); // email -> { count, lockedUntil }
  // MFA state from a verified Clerk exchange, strict shape only:
  // verified exactly true with a finite age at least 0, anything
  // else reads false with a null age. Recorded on the session row
  // so a later second factor check has evidence to read. No route
  // reads it yet, so behaviour is unchanged.
  const mfaRecord = (meta) => meta?.mfaVerified === true
    && Number.isFinite(meta.mfaAgeMin) && meta.mfaAgeMin >= 0
    ? { mfaVerified: true, mfaAgeMin: meta.mfaAgeMin }
    : { mfaVerified: false, mfaAgeMin: null };
  const issue = (user, mfaMeta) => {
    const token = randomBytes(32).toString('hex');
    const t = now();
    const mfa = mfaMeta === undefined ? {} : { ...mfaRecord(mfaMeta), mfaRecordedAt: t };
    db.data.sessions.push({ tokenHash: hashToken(token), userId: user.id, issuedAt: t, lastSeenAt: t, expiresAt: t + sessionTtlMs, ...mfa });
    db.save();
    return token;
  };
  return {
    register({ email, password, ageDeclared18, legalVersion } = {}) {
      if (ageDeclared18 !== true) return { ok: false, reason: 'age_declaration_required' };
      if (legalVersion !== undefined && legalVersion !== LEGAL_VERSION)
        return { ok: false, reason: 'legal_version_outdated', legalVersion: LEGAL_VERSION };
      const normalised = String(email || '').trim().toLowerCase();
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(normalised)) return { ok: false, reason: 'invalid_email' };
      if (!password || password.length < 8) return { ok: false, reason: 'password_too_short' };
      if (db.data.exclusionHashes.includes(hashToken(normalised))) return { ok: false, reason: 'account_excluded' };
      const tomb = tombstoneFor(db, 'email', normalised);
      if (tomb?.excluded) return { ok: false, reason: 'account_excluded' };
      if (db.data.users.some((u) => u.email === normalised)) return { ok: false, reason: 'email_taken' };
      const user = { id: `usr_${randomBytes(8).toString('hex')}`, email: normalised, password: hashPassword(password), createdAt: new Date(now()).toISOString(), paused: false, excluded: false,
        telegramId: null, emailConfirmedAt: null,
        trialUsedBeforeDeletion: Boolean(tomb?.trialUsed),
        referralClaimUsedBeforeDeletion: Boolean(tomb?.referralClaimUsed),
        referralRewardedBeforeDeletion: tomb?.referralRewardedCount || 0,
        referralRewardedAtBeforeDeletion: tomb?.referralRewardedAt || [],
        foundingSeqBeforeDeletion: tomb?.foundingSeq || null,
        legalVersion: legalVersion || null, legalAcceptedAt: legalVersion ? new Date(now()).toISOString() : null };
      db.data.users.push(user);
      db.audit('auth.register', { userId: user.id }, now());
      return { ok: true, user: publicUser(user), token: issue(user) };
    },
    login({ email, password } = {}) {
      const key = String(email || '').trim().toLowerCase();
      const gate = failures.get(key);
      if (gate && gate.lockedUntil > now())
        return { ok: false, reason: 'login_locked', retryAfterMs: gate.lockedUntil - now() };
      const user = db.data.users.find((u) => u.email === key);
      // Dummy hash keeps unknown-email timing close to wrong-password.
      const stored = user?.password || { salt: '0'.repeat(32), hash: '0'.repeat(128) };
      if (!user || !password || !passwordMatches(password, stored)) {
        const count = (gate?.count || 0) + 1;
        failures.set(key, { count, lockedUntil: count >= maxLoginFailures ? now() + lockoutMs : 0 });
        return { ok: false, reason: 'invalid_credentials' };
      }
      if (user.paused || user.excluded) return { ok: false, reason: 'account_paused_or_excluded' };
      failures.delete(key);
      db.audit('auth.login', { userId: user.id }, now());
      return { ok: true, user: publicUser(user), token: issue(user) };
    },
    // Clerk session route provisioning. The principal comes only from
    // a verified Clerk JWT (app/auth). First sight needs the same 18+
    // declaration and legal version as local register, then creates
    // the app user with viewer role by default. Admin arrives only
    // from a server-set claim, which the verifier already gates on a
    // fresh second factor. Claim tier is recorded for audit shape
    // only: it never grants an entitlement here. Paid tiers come
    // from the signed payment webhook, Free Trial from the trial
    // start the server runs after this returns. No password is ever
    // stored for a Clerk user, and no email is trusted from claims.
    provisionClerk(principal, { ageDeclared18, legalVersion } = {}, mfaMeta = null) {
      // mfaMeta is a separate argument from the client body on
      // purpose: only the server exchange route may pass the
      // verifier result fields, a body field can never forge them.
      if (!principal?.id || typeof principal.id !== 'string')
        return { ok: false, reason: 'missing_subject' };
      let user = db.data.users.find((u) => u.clerkId === principal.id);
      const roles = principal.roles?.length ? principal.roles : ['viewer'];
      const tomb = tombstoneFor(db, 'clerk', principal.id);
      if (!user && tomb?.excluded) return { ok: false, reason: 'account_excluded' };
      if (!user) {
        if (ageDeclared18 !== true) return { ok: false, reason: 'age_declaration_required' };
        if (legalVersion !== undefined && legalVersion !== LEGAL_VERSION)
          return { ok: false, reason: 'legal_version_outdated', legalVersion: LEGAL_VERSION };
        user = { id: `usr_${randomBytes(8).toString('hex')}`, clerkId: principal.id,
          authProvider: 'clerk', email: null, password: null, roles,
          clerkTier: principal.tier || null,
          createdAt: new Date(now()).toISOString(), paused: false, excluded: false,
          telegramId: null, emailConfirmedAt: null,
          trialUsedBeforeDeletion: Boolean(tomb?.trialUsed),
          referralClaimUsedBeforeDeletion: Boolean(tomb?.referralClaimUsed),
          referralRewardedBeforeDeletion: tomb?.referralRewardedCount || 0,
          referralRewardedAtBeforeDeletion: tomb?.referralRewardedAt || [],
          foundingSeqBeforeDeletion: tomb?.foundingSeq || null,
          legalVersion: legalVersion || null,
          legalAcceptedAt: legalVersion ? new Date(now()).toISOString() : null };
        db.data.users.push(user);
        db.audit('auth.clerk_provisioned', { userId: user.id }, now());
        return { ok: true, provisioned: true, trialAlreadyUsed: Boolean(tomb?.trialUsed),
          user: publicUser(user), token: issue(user, mfaMeta) };
      }
      if (user.paused || user.excluded) return { ok: false, reason: 'account_paused_or_excluded' };
      user.roles = roles;
      user.clerkTier = principal.tier || null;
      db.audit('auth.clerk_login', { userId: user.id }, now());
      return { ok: true, provisioned: false, user: publicUser(user), token: issue(user, mfaMeta) };
    },
    acceptLegal(userId, legalVersion) {
      const user = db.data.users.find((u) => u.id === userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      if (legalVersion !== LEGAL_VERSION) return { ok: false, reason: 'legal_version_outdated', legalVersion: LEGAL_VERSION };
      user.legalVersion = LEGAL_VERSION;
      user.legalAcceptedAt = new Date(now()).toISOString();
      db.audit('auth.legal_accepted', { userId }, now());
      db.save();
      return { ok: true, user: publicUser(user) };
    },
    issueTelegramLink(userId) {
      const user = db.data.users.find((u) => u.id === userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      // Reissue kills earlier unused tokens, same rule as app/auth.
      for (const row of db.data.telegramLinkTokens)
        if (row.userId === userId && !row.usedAt) row.usedAt = now();
      const token = randomBytes(24).toString('base64url');
      const expiresAt = now() + 10 * 60_000;
      db.data.telegramLinkTokens.push({ tokenHash: hashToken(token), userId, expiresAt, usedAt: null });
      db.save();
      return { ok: true, token, expiresAt };
    },
    redeemTelegramLink(token, telegramId) {
      if (!telegramId) return { ok: false, reason: 'missing_telegram_id' };
      const row = db.data.telegramLinkTokens.find((x) => x.tokenHash === hashToken(token || ''));
      if (!row || row.usedAt) return { ok: false, reason: 'token_used_or_unknown' };
      if (now() >= row.expiresAt) return { ok: false, reason: 'token_expired' };
      const holder = db.data.users.find((u) => u.telegramId === String(telegramId))
        || (db.data.telegramLinks || []).find((l) => String(l.telegramUserId) === String(telegramId));
      const holderId = holder ? (holder.id || holder.userId) : null;
      if (holderId && holderId !== row.userId) return { ok: false, reason: 'telegram_already_linked' };
      const user = db.data.users.find((u) => u.id === row.userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      if (user.excluded) return { ok: false, reason: 'account_self_excluded' };
      if (user.paused) return { ok: false, reason: 'account_paused' };
      const ownRow = (db.data.telegramLinks || []).find((l) => l.userId === user.id);
      if (ownRow && String(ownRow.telegramUserId) !== String(telegramId)) {
        return { ok: false, reason: 'account_already_linked' };
      }
      row.usedAt = now();
      user.telegramId = String(telegramId);
      db.audit('auth.telegram_linked', { userId: user.id }, now());
      db.save();
      return { ok: true, userId: user.id, telegramId: String(telegramId) };
    },
    unlinkTelegram(userId) {
      const user = db.data.users.find((u) => u.id === userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      const was = Boolean(user.telegramId)
        || (db.data.telegramLinks || []).some((l) => l.userId === userId);
      user.telegramId = null;
      // Clear the link row too, or legacy sync resurrects the link.
      db.data.telegramLinks = (db.data.telegramLinks || []).filter((l) => l.userId !== userId);
      db.audit('auth.telegram_unlinked', { userId }, now());
      db.save();
      return { ok: true, unlinked: was };
    },
    userByTelegramId(telegramId) {
      const user = db.data.users.find((u) => u.telegramId && u.telegramId === String(telegramId));
      return user && !user.paused && !user.excluded ? publicUser(user) : null;
    },
    // Internal only: maps a session user to the Clerk subject for
    // the Neon users.clerk_id lookup. Never added to publicUser,
    // never serialised in a response, log or error.
    identityFor(userId) {
      const user = db.data.users.find((u) => u.id === userId);
      if (!user) return null;
      return { clerkId: user.clerkId || null, email: user.email ?? null };
    },
    verify(token) {
      if (!token) return null;
      const s = db.data.sessions.find((x) => x.tokenHash === hashToken(token));
      if (!s || now() >= s.expiresAt || now() - (s.lastSeenAt ?? s.issuedAt) >= idleTtlMs) return null;
      s.lastSeenAt = now(); db.save({ transient: true });
      const user = db.data.users.find((u) => u.id === s.userId);
      if (!user || user.paused || user.excluded) return null;
      return publicUser(user);
    },
    logout(token) {
      const before = db.data.sessions.length;
      db.data.sessions = db.data.sessions.filter((x) => x.tokenHash !== hashToken(token || ''));
      db.save();
      return { ok: db.data.sessions.length < before };
    },
  };
}

// Local payments placeholder for Paystack (card, bank, naira) and Bachs
// (stablecoin). Hosted checkout shape, webhook-only entitlement: a client
// return grants nothing. Webhooks are HMAC-signed; locally the secret is a
// placeholder, at deploy it is PAYSTACK_SECRET_KEY / BACHS_WEBHOOK_SECRET.
export function createLocalPayments({ db, prices, now = () => Date.now(), bachsEnabled = false, webhookSecret = process.env.GOAT_LOCAL_WEBHOOK_SECRET || 'local-placeholder-webhook-secret' } = {}) {
  const sign = (rawBody) => createHmac('sha512', webhookSecret).update(rawBody).digest('hex');
  const entitlementView = (e, extra = {}) => e && ({
    userId: e.userId, tier: e.tier, reference: e.reference,
    provider: e.provider, grantedAt: e.grantedAt, expiresAt: e.expiresAt,
    source: e.source, ...extra,
  });
  const transact = (fn) => (typeof db.transaction === 'function' ? db.transaction(fn) : fn());
  const reverseCheckout = (checkout, action, detail = {}) => transact(() => {
    // Each dispute transition gets a cycle unique event identity.
    // The verified status route carries no provider event id, so
    // without the cycle a second dispute reuses the first event
    // key and referral clawback dedupes instead of clawing back.
    if (action === 'payment.disputed' && checkout.status !== 'disputed') {
      checkout.disputeCycle = (checkout.disputeCycle || 0) + 1;
    }
    if (!detail.eventId && action === 'payment.disputed') {
      detail = { ...detail,
        eventId: `verified:${checkout.reference}:dispute:${checkout.disputeCycle || 1}` };
    }
    if (!detail.eventId && action === 'payment.dispute_won') {
      detail = { ...detail,
        eventId: `verified:${checkout.reference}:dispute-won:${checkout.disputeCycle || 1}` };
    }
    if (action === 'payment.dispute_won') {
      if (checkout.status === 'disputed' && checkout.preSuccessReversal) {
        checkout.preSuccessReversal = false;
        checkout.paidClawedMs = (checkout.refundedMinor || 0) > 0
          ? checkout.days * 24 * 3600e3 : 0;
        checkout.disputeClawedMs = 0;
        checkout.status = 'pending';
        checkout.reversedAt = null;
        db.audit(action, { userId: checkout.userId, reference: checkout.reference,
          heldBeforeSuccess: true }, now());
        return { ok: true, deduped: false, restored: false, restoredMs: 0,
          heldBeforeSuccess: true, entitlementGranted: false,
          reference: checkout.reference, userId: checkout.userId, action,
          checkoutStatus: checkout.status, amountMinor: checkout.amountMinor,
          cumulativeRefundMinor: checkout.refundedMinor || 0,
          eventId: detail.eventId || null, checkoutStatus: checkout.status };
      }
      if (checkout.status !== 'disputed') {
        return { ok: true, deduped: true, restored: false, restoredMs: 0,
          entitlementGranted: false, reference: checkout.reference,
          userId: checkout.userId, action, amountMinor: checkout.amountMinor,
          cumulativeRefundMinor: checkout.refundedMinor || 0,
          eventId: detail.eventId || null, checkoutStatus: checkout.status };
      }
      const restoredMs = checkout.disputeClawedMs || 0;
      checkout.paidClawedMs = Math.max(0, (checkout.paidClawedMs || 0) - restoredMs);
      checkout.disputeClawedMs = 0;
      checkout.status = (checkout.refundedMinor || 0) > 0 ? 'partially_refunded' : 'paid';
      checkout.reversedAt = null;
      const entitlement = db.data.entitlements.find((e) => e.userId === checkout.userId
        && e.reference === checkout.reference);
      if (entitlement) {
        entitlement.expiresAt += restoredMs;
        entitlement.revoked = false;
        entitlement.noGrace = false;
      }
      db.audit(action, { userId: checkout.userId, reference: checkout.reference, restoredMs }, now());
      return { ok: true, restored: Boolean(entitlement), restoredMs,
        entitlementGranted: false, reference: checkout.reference,
        userId: checkout.userId, action, amountMinor: checkout.amountMinor,
        cumulativeRefundMinor: checkout.refundedMinor || 0,
        eventId: detail.eventId || null, checkoutStatus: checkout.status };
    }
    if (checkout.status === 'refunded'
      || (action === 'payment.disputed' && checkout.status === 'disputed')) {
      return { ok: true, deduped: true, revoked: true, entitlementGranted: false,
        reference: checkout.reference, userId: checkout.userId, action,
        amountMinor: checkout.amountMinor,
        cumulativeRefundMinor: checkout.refundedMinor || 0,
        eventId: detail.eventId || null, checkoutStatus: checkout.status };
    }
    if (!['paid', 'partially_refunded', 'disputed'].includes(checkout.status)) {
      const heldRefundMinor = action === 'payment.refunded'
        ? (detail.refundMinor ?? checkout.amountMinor) : null;
      if (action === 'payment.refunded'
        && (!Number.isInteger(heldRefundMinor) || heldRefundMinor <= 0
          || heldRefundMinor > checkout.amountMinor - (checkout.refundedMinor || 0))) {
        return { ok: false, reason: 'refund_amount_invalid', entitlementGranted: false,
          reference: checkout.reference, userId: checkout.userId, action: null,
          checkoutStatus: checkout.status };
      }
      if (action === 'payment.refunded' && heldRefundMinor < checkout.amountMinor) {
        checkout.refundedMinor = (checkout.refundedMinor || 0) + heldRefundMinor;
        checkout.paidClawedMs = checkout.days * 24 * 3600e3;
        db.audit('payment.partially_refunded', { userId: checkout.userId,
          reference: checkout.reference, heldBeforeSuccess: true,
          refundMinor: heldRefundMinor }, now());
        return { ok: true, revoked: false, clawedBackMs: 0, heldBeforeSuccess: true,
          entitlementGranted: false, reference: checkout.reference,
          userId: checkout.userId, action: 'payment.partially_refunded',
          checkoutStatus: checkout.status, amountMinor: checkout.amountMinor,
          refundMinor: heldRefundMinor,
          cumulativeRefundMinor: checkout.refundedMinor,
          eventId: detail.eventId || null, checkoutStatus: checkout.status };
      }
      checkout.preSuccessReversal = true;
      checkout.refundedMinor = action === 'payment.refunded'
        ? checkout.amountMinor : (checkout.refundedMinor || 0);
      checkout.paidClawedMs = checkout.days * 24 * 3600e3;
      checkout.disputeClawedMs = action === 'payment.disputed'
        ? Math.max(0, checkout.days * 24 * 3600e3
          - Math.round(checkout.days * 24 * 3600e3
            * (checkout.refundedMinor || 0) / checkout.amountMinor)) : 0;
      checkout.status = action === 'payment.refunded' ? 'refunded' : 'disputed';
      checkout.reversedAt = now();
      db.audit(action, { userId: checkout.userId, reference: checkout.reference,
        preSuccessReversal: true }, now());
      return { ok: true, revoked: false, clawedBackMs: 0,
        entitlementGranted: false, reference: checkout.reference,
        userId: checkout.userId, action, amountMinor: checkout.amountMinor,
        refundMinor: detail.refundMinor || null,
        cumulativeRefundMinor: checkout.refundedMinor || 0,
        eventId: detail.eventId || null, checkoutStatus: checkout.status };
    }
    const originalMs = checkout.days * 24 * 3600e3;
    let deltaMs = 0;
    let resultAction = action;
    if (action === 'payment.refunded') {
      const alreadyRefunded = checkout.refundedMinor || 0;
      const remainingMinor = checkout.amountMinor - alreadyRefunded;
      const refundMinor = detail.refundMinor === undefined || detail.refundMinor === null
        ? remainingMinor : detail.refundMinor;
      if (!Number.isInteger(refundMinor) || refundMinor <= 0 || refundMinor > remainingMinor) {
        return { ok: false, reason: 'refund_amount_invalid', entitlementGranted: false,
          reference: checkout.reference, userId: checkout.userId, action: null,
          checkoutStatus: checkout.status };
      }
      const wasDisputed = checkout.status === 'disputed';
      checkout.refundedMinor = alreadyRefunded + refundMinor;
      const targetClawedMs = Math.round(originalMs * checkout.refundedMinor / checkout.amountMinor);
      if (wasDisputed) {
        deltaMs = 0;
        checkout.disputeClawedMs = Math.max(0, originalMs - targetClawedMs);
        checkout.paidClawedMs = originalMs;
      } else {
        deltaMs = Math.max(0, targetClawedMs - (checkout.paidClawedMs || 0));
        checkout.paidClawedMs = (checkout.paidClawedMs || 0) + deltaMs;
      }
      resultAction = checkout.refundedMinor >= checkout.amountMinor
        ? 'payment.refunded' : 'payment.partially_refunded';
      checkout.status = checkout.refundedMinor >= checkout.amountMinor
        ? 'refunded' : (wasDisputed ? 'disputed' : 'partially_refunded');
      detail = { ...detail, refundMinor, cumulativeRefundMinor: checkout.refundedMinor };
    } else {
      deltaMs = Math.max(0, originalMs - (checkout.paidClawedMs || 0));
      checkout.disputeClawedMs = deltaMs;
      checkout.paidClawedMs = originalMs;
      checkout.status = 'disputed';
    }
    checkout.reversedAt = now();
    const entitlement = db.data.entitlements.find((e) => e.userId === checkout.userId
      && e.reference === checkout.reference);
    if (entitlement) {
      entitlement.expiresAt -= deltaMs;
      entitlement.revoked = !['partially_refunded'].includes(checkout.status) || deltaMs === 0 && checkout.status === 'disputed';
      entitlement.noGrace = checkout.status !== 'partially_refunded'
        || entitlement.expiresAt <= now();
    }
    db.audit(resultAction, { userId: checkout.userId, reference: checkout.reference,
      clawedBackMs: deltaMs, refundMinor: detail.refundMinor || null,
      cumulativeRefundMinor: checkout.refundedMinor || 0 }, now());
    return { ok: true, revoked: Boolean(entitlement), clawedBackMs: deltaMs,
      entitlementGranted: false, reference: checkout.reference,
      userId: checkout.userId, action: resultAction,
      amountMinor: checkout.amountMinor, refundMinor: detail.refundMinor || null,
      cumulativeRefundMinor: checkout.refundedMinor || 0,
      eventId: detail.eventId || null, checkoutStatus: checkout.status };
  });

  return {
    sign,
    startCheckout({ userId, tier, days, provider = 'paystack' } = {}) {
      if (!userId) return { ok: false, reason: 'auth_required' };
      if (!['paystack', 'bachs'].includes(provider)) return { ok: false, reason: 'unknown_provider' };
      const plan = (prices[tier] || []).find((p) => p.days === days && p.naira > 0);
      if (!plan) return { ok: false, reason: 'plan_not_found' };
      if (tier === 'jjc' && provider !== 'paystack') return { ok: false, reason: 'jjc_local_rails_only' };
      // SEC-005: Bachs webhook scheme is unconfirmed, so the rail
      // stays staged off on this route too, not only in billing.
      if (provider === 'bachs' && !bachsEnabled) return { ok: false, reason: 'bachs_staged_gated' };
      const t = now();
      if (tier === 'jjc' && db.data.checkouts.some((c) => c.userId === userId && c.tier === 'jjc' && t - c.createdAt < 7 * 24 * 3600e3)) {
        return { ok: false, reason: 'jjc_once_per_7_days' };
      }
      const checkout = {
        reference: `local_${provider}_${randomBytes(8).toString('hex')}`,
        userId, tier, days, provider, amountMinor: plan.naira * 100, currency: 'NGN',
        status: 'pending', createdAt: t,
      };
      db.data.checkouts.push(checkout);
      db.audit('payments.checkout_started', { reference: checkout.reference, tier, provider }, t);
      return { ok: true, checkout, hostedCheckoutUrl: `/pay/placeholder?reference=${checkout.reference}`, entitlementGranted: false, note: 'Local placeholder checkout. No money moves. Entitlement comes from the signed webhook only.' };
    },
    confirmFromClient() { return { ok: false, reason: 'webhook_only', entitlementGranted: false }; },
    // Paystack webhook verified through the Secure Vault helper verify
    // API (secret never in this process, so HMAC cannot be computed
    // here; provider verify plus amount/currency/reference match is
    // the proof). Entitlement only through this path. The verified
    // currency must be present and match the original checkout for
    // every status, including refunded, disputed and dispute won.
    // A missing currency is never assumed to be naira.
    grantVerifiedPaystack({ reference, amountMinor, currency, status, paidAt } = {}) {
      const checkout = db.data.checkouts.find((c) => c.reference === reference);
      if (!checkout) return { ok: false, reason: 'unknown_reference', entitlementGranted: false };
      if (currency !== checkout.currency
        || !Number.isInteger(amountMinor) || amountMinor <= 0
        || amountMinor > checkout.amountMinor
        || (status === 'success' && amountMinor !== checkout.amountMinor)) return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
      if (['reversed', 'refunded'].includes(status)) {
        // The verified amount is the cumulative refunded total, so a
        // repeated verify of the same partial refund adds nothing.
        const refundMinor = amountMinor - (checkout.refundedMinor || 0);
        if (refundMinor <= 0) {
          return { ok: true, deduped: true, revoked: true, entitlementGranted: false,
            reference: checkout.reference, userId: checkout.userId,
            action: checkout.status === 'refunded' ? 'payment.refunded' : 'payment.partially_refunded',
            checkoutStatus: checkout.status, amountMinor: checkout.amountMinor,
            refundMinor: 0, cumulativeRefundMinor: checkout.refundedMinor || 0,
            eventId: `verified:${reference}:${amountMinor}` };
        }
        return reverseCheckout(checkout, 'payment.refunded',
          { refundMinor, eventId: `verified:${reference}:${amountMinor}` });
      }
      if (status === 'disputed') return reverseCheckout(checkout, 'payment.disputed');
      if (['dispute_won', 'dispute_resolved'].includes(status)) return reverseCheckout(checkout, 'payment.dispute_won');
      if (['paid', 'partially_refunded'].includes(checkout.status)) return { ok: true, deduped: true, entitlementGranted: false };
      const heldDispute = Boolean(checkout.preSuccessReversal
        && (checkout.disputeClawedMs || 0) > 0);
      if (checkout.status === 'refunded' || (checkout.status === 'disputed' && !heldDispute)) {
        return { ok: true, deduped: true, revoked: true, entitlementGranted: false,
          reference: checkout.reference, userId: checkout.userId,
          action: checkout.status === 'refunded' ? 'payment.refunded' : 'payment.disputed',
          checkoutStatus: checkout.status };
      }
      if (status !== 'success') return { ok: false, reason: 'not_a_successful_charge', entitlementGranted: false };
      const heldPartialRefundMinor = (checkout.refundedMinor || 0) > 0
        && (checkout.paidClawedMs || 0) >= checkout.days * 24 * 3600e3
        ? checkout.refundedMinor : 0;
      const t = now();
      checkout.status = 'paid';
      checkout.paidAt = Number.isFinite(paidAt) && paidAt <= t + 5 * 60e3 ? paidAt : t;
      const entitlement = { userId: checkout.userId, tier: checkout.tier, reference: checkout.reference, provider: 'paystack', grantedAt: t, expiresAt: t + checkout.days * 24 * 3600e3, source: 'paystack_webhook_verified' };
      db.data.entitlements = db.data.entitlements.filter((e) => e.userId !== checkout.userId);
      db.data.entitlements.push(entitlement);
      db.audit('payments.entitlement_granted', { userId: checkout.userId, tier: checkout.tier }, t);
      db.save();
      let heldPartialReversal = null;
      if (heldPartialRefundMinor > 0) {
        checkout.refundedMinor = 0;
        checkout.paidClawedMs = 0;
        heldPartialReversal = reverseCheckout(checkout, 'payment.refunded',
          { refundMinor: heldPartialRefundMinor,
            eventId: `held-partial:${reference}:${heldPartialRefundMinor}` });
        if (!heldPartialReversal.ok) {
          return { ...heldPartialReversal, entitlementGranted: false,
            entitlement: entitlementView(entitlement) };
        }
      }
      if (heldDispute) {
        checkout.preSuccessReversal = false;
        checkout.paidClawedMs = Math.round(checkout.days * 24 * 3600e3
          * (checkout.refundedMinor || 0) / checkout.amountMinor);
        checkout.disputeClawedMs = 0;
        const reversal = reverseCheckout(checkout, 'payment.disputed',
          { eventId: `held-dispute:${reference}` });
        return { ...reversal, entitlementGranted: false,
          entitlement: entitlementView(entitlement), heldDispute: true,
          heldPartialRefund: heldPartialRefundMinor > 0 };
      }
      if (heldPartialReversal) {
        return { ...heldPartialReversal, entitlementGranted: true,
          entitlement: entitlementView(entitlement), heldPartialRefund: true };
      }
      return { ok: true, entitlementGranted: true, entitlement: entitlementView(entitlement) };
    },
    handleWebhook(rawBody, signature) {
      if (!webhookSecret) return { ok: false, reason: 'webhook_not_configured', entitlementGranted: false };
      const expected = Buffer.from(sign(rawBody));
      const given = Buffer.from(signature || '');
      if (given.length !== expected.length || !timingSafeEqual(given, expected)) return { ok: false, reason: 'bad_signature', entitlementGranted: false };
      let event;
      try { event = JSON.parse(rawBody); } catch { return { ok: false, reason: 'invalid_json', entitlementGranted: false }; }
      if (!event.id) return { ok: false, reason: 'missing_event_id', entitlementGranted: false };
      const reference = event.reference || event.data?.reference;
      const type = event.type || event.event;
      const amountMinor = event.amountMinor ?? event.data?.amount;
      const reversalType = ['refund.processed', 'refund.success',
        'charge.dispute.create', 'charge.dispute.resolve',
        'charge.dispute.won', 'dispute.won'].includes(type);
      // A signed reversal must name the original currency. Only a
      // success event keeps the historical naira default. The
      // refusal below happens before the event id is recorded, so
      // a corrected event with the same id can still be processed.
      const currency = event.currency ?? event.data?.currency
        ?? (reversalType ? null : 'NGN');
      const mappedAction = ['refund.processed', 'refund.success'].includes(type)
        ? 'payment.refunded'
        : type === 'charge.dispute.create' ? 'payment.disputed'
        : ['charge.dispute.resolve', 'charge.dispute.won', 'dispute.won'].includes(type)
          ? 'payment.dispute_won' : null;
      if (db.data.webhookEvents.includes(event.id)) {
        const known = db.data.checkouts.find((c) => c.reference === reference);
        return { ok: true, deduped: true, entitlementGranted: false,
          reference: reference || null, userId: known?.userId || null,
          action: mappedAction === 'payment.refunded' && (known?.status === 'partially_refunded'
            || (known?.status === 'disputed' && (known?.refundedMinor || 0) < (known?.amountMinor || 0)))
            ? 'payment.partially_refunded' : mappedAction,
          amountMinor: known?.amountMinor || null,
          refundMinor: mappedAction === 'payment.refunded' ? amountMinor : null,
          cumulativeRefundMinor: known?.refundedMinor || 0, eventId: event.id,
          checkoutStatus: known?.status || null };
      }
      const checkout = db.data.checkouts.find((c) => c.reference === reference);
      if (!checkout) return { ok: false, reason: 'unknown_reference', entitlementGranted: false };
      if (currency !== checkout.currency
        || !Number.isInteger(amountMinor) || amountMinor <= 0
        || amountMinor > checkout.amountMinor
        || (!reversalType && amountMinor !== checkout.amountMinor)) {
        return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
      }
      if (['refund.processed', 'refund.success'].includes(type)) {
        if (amountMinor > checkout.amountMinor - (checkout.refundedMinor || 0)) {
          return { ok: false, reason: 'refund_amount_invalid', entitlementGranted: false,
            reference, userId: checkout.userId, action: null, eventId: event.id };
        }
        return transact(() => {
          db.data.webhookEvents.push(event.id);
          return reverseCheckout(checkout, 'payment.refunded',
            { refundMinor: amountMinor, eventId: event.id });
        });
      }
      if (type === 'charge.dispute.create') {
        return transact(() => {
          db.data.webhookEvents.push(event.id);
          return reverseCheckout(checkout, 'payment.disputed', { eventId: event.id });
        });
      }
      if (['charge.dispute.resolve', 'charge.dispute.won', 'dispute.won'].includes(type)) {
        return transact(() => {
          db.data.webhookEvents.push(event.id);
          return reverseCheckout(checkout, 'payment.dispute_won', { eventId: event.id });
        });
      }
      // Paid is terminal for success and failure events. A replay
      // under a fresh event id grants nothing twice. Refund and
      // dispute events above are the only later events that move a
      // paid checkout, and they remove the paid slice.
      if (['paid', 'partially_refunded'].includes(checkout.status)) {
        db.data.webhookEvents.push(event.id); db.save();
        return { ok: true, deduped: true, entitlementGranted: false };
      }
      const heldDispute = Boolean(checkout.preSuccessReversal
        && (checkout.disputeClawedMs || 0) > 0);
      if (checkout.status === 'refunded' || (checkout.status === 'disputed' && !heldDispute)) {
        db.data.webhookEvents.push(event.id); db.save();
        return { ok: true, deduped: true, revoked: true, entitlementGranted: false,
          reference: checkout.reference, userId: checkout.userId,
          action: checkout.status === 'refunded' ? 'payment.refunded' : 'payment.disputed',
          checkoutStatus: checkout.status };
      }
      if (type !== 'charge.success' || (event.status || event.data?.status) !== 'success') {
        db.data.webhookEvents.push(event.id); checkout.status = 'failed'; db.save();
        return { ok: false, reason: 'not_a_successful_charge', entitlementGranted: false };
      }
      const heldPartialRefundMinor = (checkout.refundedMinor || 0) > 0
        && (checkout.paidClawedMs || 0) >= checkout.days * 24 * 3600e3
        ? checkout.refundedMinor : 0;
      const t = Number.isFinite(event.occurredAt) ? event.occurredAt : now();
      db.data.webhookEvents.push(event.id);
      checkout.status = 'paid';
      checkout.paidAt = t;
      const entitlement = { userId: checkout.userId, tier: checkout.tier, reference: checkout.reference, provider: checkout.provider, grantedAt: t, expiresAt: t + checkout.days * 24 * 3600e3, source: 'webhook' };
      db.data.entitlements = db.data.entitlements.filter((e) => e.userId !== checkout.userId);
      db.data.entitlements.push(entitlement);
      db.audit('payments.entitlement_granted', { userId: checkout.userId, tier: checkout.tier }, t);
      db.save();
      let heldPartialReversal = null;
      if (heldPartialRefundMinor > 0) {
        checkout.refundedMinor = 0;
        checkout.paidClawedMs = 0;
        heldPartialReversal = reverseCheckout(checkout, 'payment.refunded',
          { refundMinor: heldPartialRefundMinor,
            eventId: `held-partial:${reference}:${heldPartialRefundMinor}` });
        if (!heldPartialReversal.ok) {
          return { ...heldPartialReversal, entitlementGranted: false,
            entitlement: entitlementView(entitlement) };
        }
      }
      if (heldDispute) {
        checkout.preSuccessReversal = false;
        checkout.paidClawedMs = Math.round(checkout.days * 24 * 3600e3
          * (checkout.refundedMinor || 0) / checkout.amountMinor);
        checkout.disputeClawedMs = 0;
        const reversal = reverseCheckout(checkout, 'payment.disputed',
          { eventId: `held-dispute:${reference}` });
        return { ...reversal, entitlementGranted: false,
          entitlement: entitlementView(entitlement), heldDispute: true,
          heldPartialRefund: heldPartialRefundMinor > 0 };
      }
      if (heldPartialReversal) {
        return { ...heldPartialReversal, entitlementGranted: true,
          entitlement: entitlementView(entitlement), heldPartialRefund: true };
      }
      return { ok: true, entitlementGranted: true, entitlement: entitlementView(entitlement) };
    },
    // Reference lookup for the webhook fence: does this server know
    // the checkout at all, before any outbound provider verify.
    checkoutState(reference) {
      const checkout = db.data.checkouts.find((c) => c.reference === reference);
      return checkout ? { reference: checkout.reference, status: checkout.status } : null;
    },
    // Local only: stands in for the provider calling the webhook after a
    // hosted checkout. Clearly labelled, grants through the webhook path.
    simulateProviderSuccess(reference) {
      const checkout = db.data.checkouts.find((c) => c.reference === reference);
      if (!checkout) return { ok: false, reason: 'unknown_reference' };
      const raw = JSON.stringify({ id: `evt_${randomBytes(6).toString('hex')}`, type: 'charge.success', status: 'success', reference, amountMinor: checkout.amountMinor, currency: checkout.currency, occurredAt: now() });
      return this.handleWebhook(raw, sign(raw));
    },
    // Premium benefits consume the same persisted entitlement.
    premiumBenefits: createPremiumBenefits({ db, now }),
    entitlementFor(userId) {
      const e = db.data.entitlements.find((x) => x.userId === userId);
      if (!e || e.revoked) return null;
      // Frozen means paused: no tier, board or benefit access until
      // the freeze window ends. Expiry already moved by those days.
      if (this.premiumBenefits.isFrozen(userId)) return null;
      if (now() < e.expiresAt) return entitlementView(e);
      // Referral days and no-grace passes end at expiry. Paid
      // passes keep one grace authority: the tier policy. Premium
      // holds 2 days past expiry (website benefits govern); other
      // tiers hold none. Past grace the entitlement is gone and
      // callers downgrade.
      if (e.source === 'referral' || e.noGrace) return null;
      const state = this.premiumBenefits.entitlementState(userId);
      if (state.status === 'grace') {
        return entitlementView(e, { grace: true, graceEndsAt: state.graceEndsAt });
      }
      // A referral grant applied inside grace recorded the grace
      // window it interrupted. Clawing that grant back restores the
      // recorded window, so the member keeps the grace they had.
      const clawedBack = (e.referralRevokedKeys || []).length > 0
        || Object.values(e.referralPartialRevokedByKey || {})
          .some((state) => (state?.ms || 0) > 0);
      // Cap any recorded restore window at the D34 grace end:
      // Premium only, expiry plus two days. Older records written
      // with a longer window must not outlive the policy.
      const restoreCap = e.tier === 'odogwu' ? e.expiresAt + 2 * 86_400_000 : e.expiresAt;
      const restoreUntil = clawedBack ? Math.min(restoreCap, Math.max(0,
        ...Object.values(e.referralGraceRestoreByKey || {}),
        e.referralGraceRestoreUntil || 0)) : 0;
      return restoreUntil > now()
        ? entitlementView(e, { grace: true, graceEndsAt: restoreUntil }) : null;
    },
  };
}
