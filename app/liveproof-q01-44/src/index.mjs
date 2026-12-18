// GOAT AI live-proof harnesses, checklist Section E Q01 to Q44.
// Local only: no vendor calls, no secrets, no money, no Neon call.
// Each harness proves the logic with fake fixtures and names the exact
// live gate (keys, users, spend, deploy) that still blocks live proof.
// Reuses the qqueue primitives instead of duplicating them (Ponytail).
import { createHash, createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { mkdtemp, writeFile, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  checkClaim, ResultsLedger, orderSlipsForDisplay, lotteryGate,
  selfExclude, sessionReminder, MissedBoardCredit, routeQuery, sha256 as stableSha256,
} from "../../qqueue/direction/src/index.mjs";
import { countryGate as legalCountryGate } from "../../legal/policy.mjs";
import {
  BillingAuditTrail, ReconciliationPoller, QuotaLedger,
  PoolGuard, FixtureLookup,
} from "../../qqueue/money-data/src/index.mjs";

export const sha256 = (v) =>
  createHash("sha256").update(typeof v === "string" ? v : JSON.stringify(v)).digest("hex");

// Q01 regions. Decided 17 Dec 2026: worldwide except blocked list.
// The list lives in app/legal/policy.mjs and is empty today, so any
// well-formed country code passes signup and checkout. A malformed
// or blocked code fails closed at both doors.
export function countryGate({ country, blocked } = {}) {
  return legalCountryGate({ country, blocked });
}
export const signupCountryCheck = (input) => ({ surface: "signup", ...countryGate(input) });
export const checkoutCountryCheck = (input) => ({ surface: "checkout", ...countryGate(input) });

// Q05 DeepSeek fallback PII strip proof. Strips, then proves nothing
// personal remains. If a residual pattern survives, it fails closed and
// nothing is sent. The proof log carries counts and a hash, never raw text.
const PII_PATTERNS = [
  ["iban", /\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?\b/gi],
  ["email", /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g],
  ["email", /\b[\w.+-]+\s*(?:\[at\]|\(at\)|\{at\})\s*[\w-]+\s*(?:\[dot\]|\(dot\)|\{dot\})\s*[A-Za-z]{2,}\b/gi],
  ["card", /\b\d(?:[ .-]?\d){12,18}\b/g],
  ["phone", /(?:\+?\d{1,3}[ .-]?)?(?:\(?\d{3}\)?[ .-]?){2}\d{4}\b/g],
  ["long_number", /\b\d{10,}\b/g],
  ["handle", /@[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*/g],
];
const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
function profileTokens(profile) {
  const values = [];
  const walk = (v) => {
    if (typeof v === "string" || typeof v === "number" || typeof v === "bigint") values.push(String(v));
    else if (v && typeof v === "object") Object.values(v).forEach(walk);
  };
  walk(profile ?? {});
  const skip = new Set(["com", "net", "org", "www", "the", "and"]);
  const tokens = new Set();
  for (const value of values) {
    if (value.trim().length > 2) tokens.add(value.trim());
    for (const token of value.split(/[^A-Za-z0-9_]+/))
      if (token.length > 2 && !skip.has(token.toLowerCase())) tokens.add(token);
  }
  return [...tokens].sort((a, b) => b.length - a.length);
}
export function stripForFallback({ text = "", profile = {} } = {}) {
  // NFKC folds fullwidth at signs and digits to ASCII so patterns see them.
  let out = String(text).normalize("NFKC").replace(/[​-‍﻿]/g, "");
  const stripped = {};
  const applyPatterns = () => {
    for (const [kind, re] of PII_PATTERNS) {
      re.lastIndex = 0;
      out = out.replace(re, () => { stripped[kind] = (stripped[kind] ?? 0) + 1; return `[${kind}]`; });
    }
  };
  applyPatterns();
  const tokens = profileTokens(profile);
  for (const token of tokens) {
    out = out.replace(new RegExp(escapeRe(token), "gi"), () => {
      stripped.profile_value = (stripped.profile_value ?? 0) + 1; return "[profile]";
    });
  }
  applyPatterns();
  const residual = PII_PATTERNS.filter(([, re]) => { re.lastIndex = 0; return re.test(out); })
    .map(([kind]) => kind);
  if (tokens.some((t) => out.toLowerCase().includes(t.toLowerCase()))) residual.push("profile_value");
  const proof = {
    provider: "deepseek_fallback", rawSent: false, stripped,
    payloadHash: sha256(out), residual, at: new Date().toISOString(),
  };
  if (residual.length)
    return { send: null, proof, blocked: true, reason: `residual PII pattern: ${residual.join(", ")}` };
  return { send: out, proof, blocked: false };
}

// Q06 template-first routing log. Every query gets one append-only,
// hash-chained log entry so template share is provable, not claimed.
export class RouteLog {
  constructor() { this.entries = []; }
  ask(text, ctx = {}) {
    const r = routeQuery(text, ctx);
    const prevHash = this.entries.at(-1)?.hash ?? "GENESIS";
    const base = { seq: this.entries.length + 1, route: r.route, intent: r.intent,
      queryHash: sha256(String(text)), at: new Date().toISOString(), prevHash };
    const entry = Object.freeze({ ...base, hash: sha256(base) });
    this.entries.push(entry);
    return { ...r, entry };
  }
  stats() {
    const total = this.entries.length;
    const template = this.entries.filter((e) => e.route === "template").length;
    return { total, template, model: total - template,
      templateSharePct: total ? Math.round((template / total) * 1000) / 10 : null };
  }
  verify() {
    let prev = "GENESIS";
    for (const e of this.entries) {
      const { hash, ...base } = e;
      if (e.prevHash !== prev || sha256(base) !== hash) return { ok: false, atSeq: e.seq };
      prev = hash;
    }
    return { ok: true, count: this.entries.length };
  }
}

// Q07 and Q40 backup restore drill, local harness. Encrypts a snapshot
// with a caller-supplied test key, restores it into a temp folder, and
// verifies row counts plus checksum. Live gate is the real R2 object
// and the real database, which this harness never touches.
export async function restoreDrill({ tables, key, now = new Date().toISOString(),
  lastBackupAt = now } = {}) {
  if (!Buffer.isBuffer(key) || key.length !== 32)
    throw new Error("drill key must be 32 bytes supplied by the caller, never stored here");
  const plain = JSON.stringify(tables);
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  const sealed = Buffer.concat([cipher.update(plain, "utf8"), cipher.final()]);
  const blob = { iv: iv.toString("hex"), tag: cipher.getAuthTag().toString("hex"),
    data: sealed.toString("hex"), checksum: sha256(plain), createdAt: lastBackupAt };
  const dir = await mkdtemp(join(tmpdir(), "goat-restore-drill-"));
  try {
    const file = join(dir, "snapshot.json");
    await writeFile(file, JSON.stringify(blob));
    const read = JSON.parse(await readFile(file, "utf8"));
    const decipher = createDecipheriv("aes-256-gcm", key, Buffer.from(read.iv, "hex"));
    decipher.setAuthTag(Buffer.from(read.tag, "hex"));
    const restoredText = Buffer.concat([
      decipher.update(Buffer.from(read.data, "hex")), decipher.final()]).toString("utf8");
    const restored = JSON.parse(restoredText);
    const rowCounts = Object.fromEntries(
      Object.entries(restored).map(([t, rows]) => [t, rows.length]));
    const ageHours = (Date.parse(now) - Date.parse(lastBackupAt)) / 3600000;
    return {
      ok: sha256(restoredText) === read.checksum,
      checksum: read.checksum, rowCounts,
      backupAgeHours: Math.round(ageHours * 10) / 10,
      alert: ageHours > 25 ? "backup older than 25 hours" : null,
      drillAt: now, scope: "local temp folder only, no R2 or database touched",
    };
  } finally { await rm(dir, { recursive: true, force: true }); }
}

// Q09 claims policy checker. Wraps the qqueue policy and adds a copy
// scan: any percentage or user-count claim in public copy must carry the
// full performance fields, or it is refused.
export function checkPublicCopy({ headline = "", body = "", claim = {} } = {}) {
  const reasons = [...checkClaim({ headline, body, ...claim }).reasons];
  const text = `${headline} ${body}`;
  if (/\d+(\.\d+)?\s?%/.test(text) && claim.kind !== "performance")
    reasons.push("percentage in copy without a performance claim record");
  if (/\b\d[\d,]*\+?\s+(users|subscribers|members)\b/i.test(text) && claim.kind !== "performance")
    reasons.push("user count in copy without a dated, reproducible record");
  return { allowed: reasons.length === 0, reasons };
}

// Q09 claims policy ledger. Every public-copy check is recorded on the
// hash-chained ResultsLedger before anything may publish, allowed or
// refused, so a refused claim cannot quietly ship later and an allowed
// claim carries the exact copy and fields it was checked with. The
// copy hash binds the verdict to that wording: edit the copy and the
// old verdict no longer covers it.
export class ClaimsLedger {
  constructor() { this.ledger = new ResultsLedger(); this.checks = new Map(); }
  record({ headline = "", body = "", claim = {}, surface = "unknown", at } = {}) {
    const verdict = checkPublicCopy({ headline, body, claim });
    const copyHash = sha256({ headline, body, claim });
    const entry = this.ledger.append("claims_check",
      { surface, copyHash, allowed: verdict.allowed, reasons: verdict.reasons },
      at ?? new Date().toISOString());
    const record = { seq: entry.seq, hash: entry.hash, surface, copyHash,
      allowed: verdict.allowed, reasons: verdict.reasons, at: entry.at };
    this.checks.set(entry.seq, record);
    return { ...record };
  }
  // Publish gate: only a recorded, allowed check whose hash still
  // matches the exact copy may publish. Anything else is refused.
  mayPublish(seq, { headline = "", body = "", claim = {} } = {}) {
    const record = this.checks.get(seq);
    if (!record) return { ok: false, reason: "no claims check recorded for this copy" };
    if (!record.allowed) return { ok: false, reason: "claims check refused this copy", reasons: record.reasons };
    if (sha256({ headline, body, claim }) !== record.copyHash)
      return { ok: false, reason: "copy changed since the claims check, check it again" };
    return { ok: true, seq: record.seq, hash: record.hash };
  }
  verify() { return this.ledger.verify(); }
  summary() {
    const all = [...this.checks.values()];
    return { checks: all.length, allowed: all.filter((c) => c.allowed).length,
      refused: all.filter((c) => !c.allowed).length };
  }
}

// Q10 ledger fingerprint with timing proof. Fingerprint must be
// published before first kickoff; the score must come after, against
// the same fingerprint. A late fingerprint proves nothing and is refused.
export class FingerprintProof {
  constructor() { this.ledger = new ResultsLedger(); this.published = new Map(); this.scored = new Map(); }
  publish(date, bundle, { firstKickoffAt, at } = {}) {
    const atMs = Date.parse(at), kickoffMs = Date.parse(firstKickoffAt);
    if (!Number.isFinite(atMs) || !Number.isFinite(kickoffMs))
      return { ok: false, reason: "publish and kickoff timestamps must both be valid, refused" };
    if (!bundle || typeof bundle !== "object" || (bundle.date !== undefined && bundle.date !== date))
      return { ok: false, reason: "bundle date disagrees with the publish date, refused" };
    if (atMs >= kickoffMs)
      return { ok: false, reason: "fingerprint at or after first kickoff proves nothing" };
    const prior = this.published.get(date);
    if (prior) {
      if (stableSha256(bundle) !== prior.fingerprint)
        return { ok: false, reason: "a different bundle is already published for this date, fingerprint is immutable" };
      return { ok: true, duplicate: true, fingerprint: prior.fingerprint,
        publishBeforeKickoffMinutes: Math.round((Date.parse(prior.firstKickoffAt) - Date.parse(prior.at)) / 60000) };
    }
    const { fingerprint, entry } = this.ledger.publishBundle(date, bundle);
    this.published.set(date, { fingerprint, at, firstKickoffAt });
    return { ok: true, fingerprint, entry, publishBeforeKickoffMinutes:
      Math.round((kickoffMs - atMs) / 60000) };
  }
  score(date, bundle, score, { at } = {}) {
    const pub = this.published.get(date);
    if (!pub) return { ok: false, reason: "no fingerprint published for this date" };
    if (!Number.isFinite(Date.parse(at)))
      return { ok: false, reason: "score timestamp must be valid, refused" };
    if (stableSha256(bundle) !== pub.fingerprint)
      return { ok: false, reason: "bundle does not match the published fingerprint" };
    if (Date.parse(at) <= Date.parse(pub.firstKickoffAt))
      return { ok: false, reason: "score recorded before kickoff, refused" };
    const prior = this.scored.get(date);
    if (prior) {
      if (stableSha256(score) !== prior.scoreHash)
        return { ok: false, reason: "a different score is already recorded for this date, refused" };
      return { ok: true, duplicate: true, entry: prior.entry };
    }
    const result = this.ledger.publishScore(date, pub.fingerprint, score);
    if (result.ok) this.scored.set(date, { scoreHash: stableSha256(score), entry: result.entry });
    return result;
  }
  verify() { return this.ledger.verify(); }
}

// Q14 harm UI rules as a checkable spec, not a promise. A screen spec
// passes only if lower-variance slips come first, Lottery is gated by
// an explicit tap, and self-exclusion has no early-reverse path.
export function harmUiCheck({ slips = [], lotteryAcknowledged = false,
  selfExclusion = null, minutesActive = 0 } = {}) {
  const ordered = orderSlipsForDisplay(slips);
  const problems = [];
  if (ordered[0] && (ordered[0].label === "Lottery" || (ordered[0].odds ?? 0) >= 1000))
    problems.push("lottery slip must never be first on screen");
  const lottery = slips.find((s) => s.label === "Lottery" || (s.odds ?? 0) >= 1000);
  const gate = lottery ? lotteryGate(lottery, { acknowledged: lotteryAcknowledged }) : { show: true };
  if (lottery && !lotteryAcknowledged && gate.show)
    problems.push("lottery visible without explicit acknowledgement");
  if (selfExclusion && (selfExclusion.canReverseEarly || selfExclusion.supportCanReverse))
    problems.push("self-exclusion must not reverse early, not even by support");
  return { ok: problems.length === 0, problems, orderedLabels: ordered.map((s) => s.label),
    lotteryVisible: gate.show, reminder: sessionReminder({ minutesActive }),
    exclusion: selfExclusion ? selfExclude({ until: selfExclusion.until }) : null };
}

// Q15 missed-board credit job. Idempotent per board date and pass,
// audit entry per credit, user message queued, rerun credits nobody twice.
export class MissedBoardJob {
  constructor() { this.credit = new MissedBoardCredit(); this.audit = []; this.messages = []; }
  run({ boardDate, boardPublished, passes = [] } = {}) {
    if (boardPublished) return { boardDate, credited: [], skipped: [], note: "board published, no credit due" };
    const result = this.credit.apply({ boardDate, passes });
    for (const c of result.credited) {
      this.audit.push({ type: "missed_board_credit", boardDate, passId: c.id,
        userId: c.userId, oldExpiry: c.oldExpiry, newExpiry: c.newExpiry });
      this.messages.push({ userId: c.userId, text: c.notify });
    }
    return result;
  }
}

// Q22 billing audit trail, user-visible view. Hash-chained entries,
// secrets refused by the underlying trail, cancellation proof included.
export class BillingProof {
  constructor() { this.trail = new BillingAuditTrail(); }
  record(event) { return this.trail.append(event); }
  userView(userId) {
    return this.trail.forUser(userId).map((e) => ({
      seq: e.seq, type: e.type, amountKobo: e.amountKobo, currency: e.currency,
      ref: e.ref, at: e.at, hash: e.hash.slice(0, 12),
    }));
  }
  cancellationProof(userId) {
    const entry = [...this.trail.forUser(userId)].reverse()
      .find((e) => e.type === "cancellation");
    return entry ? { cancelled: true, at: entry.at, ref: entry.ref, hash: entry.hash }
      : { cancelled: false, reason: "no cancellation entry for this user" };
  }
  verify() { return this.trail.verify(); }
}

// Q23 reconciliation poller logic on fake fixtures. Picks pending rows
// older than 10 minutes, checks webhook amount against the order, and
// polls a fake statement. It reports differences only. It never adjusts.
export function pendingToPoll(rows = [], { now = Date.now(), olderThanMinutes = 10 } = {}) {
  // An unparseable date is polled, never dropped: unknown age is not young.
  return rows.filter((r) => {
    if (r.status !== "pending") return false;
    const created = Date.parse(r.createdAt);
    return !Number.isFinite(created) || now - created > olderThanMinutes * 60000;
  });
}
const validKobo = (v) => Number.isSafeInteger(v) && v > 0;
export function webhookAmountCheck({ order, webhook } = {}) {
  const problems = [];
  if (!order?.ref || webhook?.ref !== order.ref) problems.push("reference mismatch");
  if (!validKobo(order?.amountKobo) || !validKobo(webhook?.amountKobo))
    problems.push("amount must be a positive whole number of kobo on both sides");
  else if (webhook.amountKobo !== order.amountKobo)
    problems.push(`amount mismatch: order ${order.amountKobo} kobo, webhook ${webhook.amountKobo} kobo`);
  if (webhook?.currency !== (order?.currency ?? "NGN")) problems.push("currency mismatch");
  return { ok: problems.length === 0, problems,
    action: problems.length ? "hold entitlement, human review" : "safe to grant entitlement" };
}
// Stricter local reconcile: a row matches only on a real reference, a
// whole-kobo amount, and agreeing currency and status where present.
export function reconcile(localRows = [], remoteRows = []) {
  const key = (r) => r?.providerRef ?? r?.ref;
  const local = new Map(), remote = new Map(), duplicates = [], invalid = [];
  const load = (rows, side, map) => {
    for (const r of rows ?? []) {
      const ref = key(r);
      if (typeof ref !== "string" || !ref.trim()) { invalid.push({ side, ref: ref ?? null }); continue; }
      if (map.has(ref)) duplicates.push({ side, ref });
      map.set(ref, r);
    }
  };
  load(localRows, "local", local);
  load(remoteRows, "remote", remote);
  const missingLocal = [], missingRemote = [], amountMismatch = [],
    currencyMismatch = [], statusMismatch = [], matched = [];
  const normStatus = (s) => ({ successful: "success", completed: "success", paid: "success",
    failure: "failed" })[String(s).toLowerCase()] ?? String(s).toLowerCase();
  for (const [ref, r] of remote) {
    const l = local.get(ref);
    if (!l) { missingLocal.push(ref); continue; }
    let ok = true;
    if (!Number.isSafeInteger(l.amountKobo) || !Number.isSafeInteger(r.amountKobo) ||
        l.amountKobo < 0 || r.amountKobo < 0 || l.amountKobo !== r.amountKobo) {
      amountMismatch.push({ ref, localKobo: l.amountKobo, remoteKobo: r.amountKobo }); ok = false;
    }
    if (l.currency && r.currency &&
        String(l.currency).toUpperCase() !== String(r.currency).toUpperCase()) {
      currencyMismatch.push({ ref, local: l.currency, remote: r.currency }); ok = false;
    }
    if (l.status && r.status && normStatus(l.status) !== normStatus(r.status)) {
      statusMismatch.push({ ref, local: l.status, remote: r.status }); ok = false;
    }
    if (ok) matched.push(ref);
  }
  for (const ref of local.keys()) if (!remote.has(ref)) missingRemote.push(ref);
  const clean = !missingLocal.length && !missingRemote.length && !amountMismatch.length &&
    !currencyMismatch.length && !statusMismatch.length && !duplicates.length && !invalid.length;
  return { clean, matched, missingLocal, missingRemote, amountMismatch,
    currencyMismatch, statusMismatch, duplicates, invalid,
    action: clean ? "none" : "human review required, no automatic adjustment" };
}
export async function pollFakeStatement({ localRows, fakeStatement }) {
  const poller = new ReconciliationPoller({
    provider: "fake_fixture", fetchStatement: async () => fakeStatement });
  const result = await poller.poll(localRows);
  return result.status === "ok" ? { ...result, ...reconcile(localRows, fakeStatement) } : result;
}

// Q35 RLS cross-user harness, local SQL and fixtures only, no Neon call.
// Generates the policy SQL and simulates the same predicate in memory so
// cross-user reads and writes are proven denied per table, including
// the pooling leak case where transaction-local context must die.
export const RLS_TABLES = ["passes", "quota_entries", "billing_events", "chat_messages"];
export function rlsSql(tables = RLS_TABLES) {
  const guard = new PoolGuard();
  return tables.flatMap((t) => guard.policySql(t)).join(";\n") + ";\n";
}
export class RlsSimulator {
  constructor(tables = RLS_TABLES) {
    this.tables = Object.fromEntries(tables.map((t) => [t, []]));
    this.guard = new PoolGuard();
  }
  seed(table, row) { this.rows(table).push(structuredClone(row)); }
  rows(table) {
    if (!Object.hasOwn(this.tables, table)) throw new Error(`bad table ${table}`);
    return this.tables[table];
  }
  // One pooled connection, reused across users in sequence. Context is
  // transaction-local, so user B must never see user A rows on reuse.
  // The lease and the view stay live until an async session settles,
  // and the view is dead the moment the session ends.
  session(connId, userId, fn) {
    this.guard.checkout(connId, userId);
    let active = true;
    const live = (table) => {
      if (!active) throw new Error("RLS session already checked in, view is dead");
      this.guard.assertOwns(connId, userId);
      return this.rows(table);
    };
    const own = (table, id, verb) => {
      const row = live(table).find((r) => r.id === id);
      if (!row || row.user_id !== userId)
        throw new Error(`RLS denied ${verb} on ${table} row owned by another user`);
      return row;
    };
    const view = {
      select: (table) => live(table)
        .filter((r) => r.user_id === userId).map((r) => structuredClone(r)),
      insert: (table, row) => {
        const rows = live(table);
        if (row?.user_id !== userId)
          throw new Error(`RLS WITH CHECK denied insert into ${table} for another user`);
        rows.push(structuredClone(row));
        return structuredClone(row);
      },
      update: (table, id, patch) => {
        const row = own(table, id, "update");
        if (patch?.user_id !== undefined && patch.user_id !== userId)
          throw new Error(`RLS WITH CHECK denied update on ${table}: ownership cannot transfer`);
        Object.assign(row, structuredClone(patch ?? {}));
        return structuredClone(row);
      },
      delete: (table, id) => {
        const row = own(table, id, "delete");
        const rows = this.tables[table];
        rows.splice(rows.indexOf(row), 1);
        return structuredClone(row);
      },
    };
    const close = () => { active = false; this.guard.checkin(connId); };
    let result;
    try { result = fn(view); } catch (err) { close(); throw err; }
    if (result && typeof result.then === "function")
      return result.finally(close);
    close();
    return result;
  }
  crossUserReport() {
    const report = [];
    for (const table of Object.keys(this.tables)) {
      const owners = [...new Set(this.tables[table].map((r) => r.user_id))];
      for (const owner of owners) {
        const other = owners.find((o) => o !== owner) ?? "intruder";
        const seen = this.session("conn-1", other, (v) => v.select(table))
          .filter((r) => r.user_id === owner).length;
        report.push({ table, owner, asUser: other, leakedRows: seen, ok: seen === 0 });
      }
    }
    return { ok: report.every((r) => r.ok), report };
  }
}

// Q36 quota ledger atomicity and idempotency under concurrency. Each
// post runs as one synchronous atomic section in call order, so
// parallel requests cannot double-spend or reorder; the underlying
// ledger keeps balances derived and entries immutable.
export class AtomicQuota {
  constructor() { this.ledger = new QuotaLedger(); }
  // The ledger post is synchronous, so running it at call time is the
  // atomic section: call order is execution order, a later grant can
  // never jump a spend already made, and no queue can be poisoned.
  // Deltas must be positive whole numbers; signs are never flipped.
  checkDelta(args) {
    if (!Number.isSafeInteger(args?.delta) || args.delta <= 0)
      throw new Error("delta must be a positive whole number");
  }
  grant(args) {
    this.checkDelta(args);
    return this.ledger.post({ ...args, delta: args.delta });
  }
  spend(args) {
    try {
      this.checkDelta(args);
      return Promise.resolve(this.ledger.post({ ...args, delta: -args.delta }));
    } catch (err) { return Promise.reject(err); }
  }
  balance(userId, quota) { return this.ledger.balance(userId, quota); }
  verify() { return this.ledger.verify(); }
}

// Q38 deterministic fixture lookup with aliases. Alias table plus
// trigram similarity, league and date filters, authorisation inside
// the query: a user only sees leagues their pass entitles them to.
export const TEAM_ALIASES = Object.freeze({
  "man utd": "Manchester United", "man united": "Manchester United",
  "spurs": "Tottenham Hotspur", "wolves": "Wolverhampton Wanderers",
  "brighton": "Brighton and Hove Albion", "newcastle": "Newcastle United",
});
const norm = (s) => String(s ?? "").toLowerCase().replace(/[^a-z0-9 ]/g, " ").replace(/\s+/g, " ").trim();
export const canonicalTeam = (name) => TEAM_ALIASES[norm(name)] ?? String(name).trim();
function trigrams(s) {
  const t = `  ${norm(s)} `;
  return new Set([...t].slice(0, -2).map((_, i) => t.slice(i, i + 3)));
}
export function trigramSimilarity(a, b) {
  const A = trigrams(a), B = trigrams(b);
  const hit = [...A].filter((g) => B.has(g)).length;
  return hit / Math.max(1, new Set([...A, ...B]).size);
}
export class AliasFixtureLookup {
  constructor() { this.lookup = new FixtureLookup(); this.meta = new Map(); }
  add(fixture) {
    const canonical = { ...fixture, home: canonicalTeam(fixture.home), away: canonicalTeam(fixture.away) };
    const result = this.lookup.add(canonical);
    if (result.added) this.meta.set(fixture.eventId, { league: fixture.league ?? null });
    return result;
  }
  search({ query = "", day = null, league = null, entitledLeagues = null, minSimilarity = 0.25 } = {}) {
    const q = canonicalTeam(query);
    return [...this.lookup.byId.values()]
      .filter((f) => !day || f.kickoff.startsWith(day))
      .filter((f) => !league || this.meta.get(f.eventId)?.league === league)
      .filter((f) => !entitledLeagues || entitledLeagues.includes(this.meta.get(f.eventId)?.league))
      .map((f) => ({ ...f, league: this.meta.get(f.eventId)?.league ?? null,
        similarity: Math.max(trigramSimilarity(q, f.home), trigramSimilarity(q, f.away)) }))
      .filter((f) => !query || f.similarity >= minSimilarity ||
        norm(f.home).includes(norm(q)) || norm(f.away).includes(norm(q)))
      // Deterministic: equal similarity breaks by kickoff, then eventId,
      // so the same query always returns the same order.
      .sort((a, b) => b.similarity - a.similarity
        || String(a.kickoff).localeCompare(String(b.kickoff))
        || String(a.eventId).localeCompare(String(b.eventId)));
  }
}

// Registry: every Q01 to Q44 item, ready or gated, exact live blocker.
// ready means the local harness in this folder proves the logic today.
// gated means live proof waits on the named human, key, or spend step.
const R = (proof, gate) => ({ status: "ready", proof, liveGate: gate });
const G = (blocker, proof = "logic or copy drafted locally, no live proof possible yet") =>
  ({ status: "gated", proof, liveGate: blocker });
export const Q01_44 = Object.freeze({
  Q01: R("countryGate worldwide except blocked list, signup and checkout checks tested",
    "real signup and checkout on the deployed surface"),
  Q02: G("Peter chooses the new name, then domain purchase and holding page go live"),
  Q03: G("Peter approves spend envelope and per-vendor virtual cards, $0 until launch gates"),
  Q04: G("spend approval for a paid no-training tier, plus Gemini terms verified in writing"),
  Q05: R("stripForFallback proof log, residual pattern fails closed, raw never sent",
    "DeepSeek key in Secure Vault and one real fallback call with the proof log attached"),
  Q06: R("RouteLog hash-chained per query, template share measured",
    "chat service wired to RouteLog with real user queries"),
  Q07: R("restoreDrill encrypts, restores, verifies checksum and row counts locally",
    "dated restore from the real R2 backup plus 25h age alert on the live store"),
  Q08: G("Peter physically enrols hardware keys, registrar lock, offline recovery codes"),
  Q09: R("checkPublicCopy refuses banned words, thin samples, unlabelled examples; ClaimsLedger records every verdict hash-chained and binds publish to the exact checked copy",
    "first public number published only with 30 plus scored picks and counsel-checked copy"),
  Q10: R("FingerprintProof refuses late fingerprints and mismatched bundles",
    "fingerprint published before kickoff on a real board day, scored after results"),
  Q11: G("Peter confirms the beta cut list in writing"),
  Q12: G("Peter tunes scorecard thresholds, then real beta metrics feed it"),
  Q13: R("north-star definition held in qqueue direction, events named",
    "event instrumentation live with paying users, dashboard tile on real data"),
  Q14: R("harmUiCheck proves order, lottery tap gate, irreversible exclusion",
    "rules rendered in the real UI and checked on a phone with a real account"),
  Q15: R("MissedBoardJob idempotent, audit and message per credit",
    "job scheduled against real passes, first real missed board or drill on staging passes"),
  Q16: G("Peter names a deputy and builds the offline break-glass folder"),
  Q17: G("never list written into PRD and merchant description, Peter signs the wording"),
  Q18: G("trigger written and Peter-approved, for example football CLV positive 30 scored days"),
  Q19: G("trial preview wired to real bundle, double opt-in, beta users for the A/B read"),
  Q20: G("beta users for day-5 pricing research, FX guard thresholds Peter-approved"),
  Q21: G("moat statement and billing policy page published, Peter approves final copy"),
  Q22: R("BillingProof user view and cancellation proof, hash-chained",
    "real payment_events from a live rail shown on the profile billing card"),
  Q23: R("pendingToPoll, webhookAmountCheck, pollFakeStatement on fake fixtures",
    "Paystack test-mode keys, then live keys after name and CAC steps, real webhook run"),
  Q24: R("no refunds credit only decided, credit path and chargeback freeze tested locally", "live money on a real rail"),
  Q25: G("second rail pre-qualified in writing on gambling-adjacent stance, account opened"),
  Q26: G("name chosen, then Bachs written terms: webhook, minimums, coins, refund path"),
  Q27: R("no KYC at all decided, Clerk sign-in with phone and username allowed and password and email codes off, checkout at any amount tested", "no KYC at all; sanctions screening scope for the crypto rail before that rail opens, Clerk sign-in live on the deployed surface"),
  Q28: G("counsel and accountant verify TIN, VAT line and sequential receipt numbers"),
  Q29: G("domain from Q02, then SPF, DKIM and staged DMARC records on the sending subdomain"),
  Q30: G("domain from Q02, then real support, privacy and legal inboxes with SLA timers staffed"),
  Q31: G("help articles published on the live site, support staffed to the SLA"),
  Q32: G("consented channel live (Telegram, email or push) with real pass holders"),
  Q33: G("live payments to reconcile daily, accountant engaged at incorporation"),
  Q34: G("conversion module storing per-leg outcome and quota charged for real users"),
  Q35: R("RlsSimulator cross-user denial per table plus generated policy SQL, no Neon call",
    "policies applied on a Neon branch database, cross-user tests green in CI there"),
  Q36: R("AtomicQuota serialises parallel spends, idempotent replay, no negative balance",
    "ledger table live with unique idempotency keys under real concurrent traffic"),
  Q37: G("pass rules wired to the live entitlement snapshot endpoint, time-travel tests on staging"),
  Q38: R("AliasFixtureLookup aliases, trigram match, league, date and entitlement filters",
    "alias table and trigram index in Postgres over the real fixture universe"),
  Q39: G("branch and staging database per migration, fake seed users loaded there"),
  Q40: R("restoreDrill covers the drill mechanics and age alert locally",
    "encrypted dumps to R2 from the real database, monthly dated restore drill"),
  Q41: R("keep everything 2 years decided, retention and erasure plan tested locally", "vendor deletion calls and DSR queue on live data"),
  Q42: G("versioned metric views over live billing and conversion data"),
  Q43: G("bundle signing keys and sequence checks enforced on the live publish path"),
  Q44: R("any public data, operator carries risk, licence register records sources", "register kept current as sources change"),
});
export function sliceStatus() {
  const items = Object.entries(Q01_44).map(([q, v]) => ({ q, ...v }));
  return { total: items.length,
    ready: items.filter((i) => i.status === "ready").map((i) => i.q),
    gated: items.filter((i) => i.status === "gated").map((i) => i.q), items };
}
