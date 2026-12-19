// GOAT AI Q-queue slice 2: Money/Data Q22-Q44. Local only, beta ready.
// No money moves, no hosting, no secrets, no live vendor calls.
// Anything needing Peter, an account, or money is a labelled
// placeholder that fails closed until its gate is opened by a human.
import { createHash, randomUUID } from "node:crypto";

export const PLACEHOLDER = "PLACEHOLDER";
export const GATED = "GATED";
const DAY = 86400000;
function stable(v) {
  if (Array.isArray(v)) return `[${v.map(stable).join(",")}]`;
  if (v && typeof v === "object")
    return `{${Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + stable(v[k])).join(",")}}`;
  return JSON.stringify(v);
}
export const sha256 = (v) =>
  createHash("sha256").update(typeof v === "string" ? v : stable(v)).digest("hex");
const isKobo = (n) => Number.isSafeInteger(n) && n >= 0;
function requireKobo(n, name = "amountKobo") {
  if (!isKobo(n)) throw new Error(`${name} must be a non-negative integer of kobo, never a float`);
}
const FORBIDDEN_FIELDS = ["cardNumber", "pan", "cvv", "pin", "password", "secret", "apiKey", "token"];
function rejectSecrets(obj) {
  for (const k of Object.keys(obj ?? {}))
    if (FORBIDDEN_FIELDS.includes(k)) throw new Error(`field ${k} must never enter this system`);
}

// Q22 billing audit trail: append-only, hash chained, idempotent.
// Every money event is recorded once. Corrections are new entries that
// point at the entry they correct. Nothing is edited or deleted.
export class BillingAuditTrail {
  constructor() { this.entries = []; this.byKey = new Map(); }
  append({ idempotencyKey, type, userId, amountKobo = 0, currency = "NGN", ref = null, corrects = null, at = new Date().toISOString(), meta = {} }) {
    rejectSecrets(meta);
    if (!idempotencyKey) throw new Error("idempotencyKey is required");
    if (!type || !userId) throw new Error("type and userId are required");
    requireKobo(amountKobo);
    const prior = this.byKey.get(idempotencyKey);
    if (prior) {
      if (prior.type !== type || prior.amountKobo !== amountKobo || prior.userId !== userId)
        throw new Error("idempotency key reused with a different payload");
      return { entry: prior, duplicate: true };
    }
    const prevHash = this.entries.at(-1)?.hash ?? "GENESIS";
    const base = { seq: this.entries.length + 1, id: randomUUID(), idempotencyKey, type, userId,
      amountKobo, currency, ref, corrects, at, meta, prevHash };
    const entry = Object.freeze({ ...base, hash: sha256(base) });
    this.entries.push(entry); this.byKey.set(idempotencyKey, entry);
    return { entry, duplicate: false };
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
  forUser(userId) { return this.entries.filter((e) => e.userId === userId); }
  netKobo(userId, types = null) {
    return this.forUser(userId)
      .filter((e) => !types || types.includes(e.type))
      .reduce((s, e) => s + (e.type.startsWith("refund") || e.type.startsWith("chargeback") ? -e.amountKobo : e.amountKobo), 0);
  }
}

// Q23 reconciliation poller placeholder. Compares local ledger rows with a
// provider statement. It only reports differences. It never credits,
// debits, or fixes anything on its own. A human decides each difference.
export class ReconciliationPoller {
  constructor({ provider = PLACEHOLDER, fetchStatement = null, maxBackoffMs = 3600000 } = {}) {
    this.provider = provider; this.fetchStatement = fetchStatement;
    this.maxBackoffMs = maxBackoffMs; this.failures = 0; this.lastRun = null;
  }
  backoffMs() { return Math.min(this.maxBackoffMs, 1000 * 2 ** this.failures); }
  async poll(localRows) {
    if (!this.fetchStatement)
      return { status: GATED, provider: this.provider,
        note: "No provider account is connected. Connect one, then inject fetchStatement. Nothing was polled." };
    try {
      const remote = await this.fetchStatement();
      this.failures = 0; this.lastRun = new Date().toISOString();
      return { status: "ok", ...reconcile(localRows, remote) };
    } catch (err) {
      this.failures += 1;
      return { status: "error", error: String(err?.message ?? err), retryInMs: this.backoffMs() };
    }
  }
}
export function reconcile(localRows, remoteRows) {
  const key = (r) => r.providerRef ?? r.ref;
  const local = new Map(), remote = new Map(), duplicates = [];
  for (const r of localRows) { if (local.has(key(r))) duplicates.push({ side: "local", ref: key(r) }); local.set(key(r), r); }
  for (const r of remoteRows) { if (remote.has(key(r))) duplicates.push({ side: "remote", ref: key(r) }); remote.set(key(r), r); }
  const missingLocal = [], missingRemote = [], amountMismatch = [], matched = [];
  for (const [ref, r] of remote) {
    const l = local.get(ref);
    if (!l) missingLocal.push(ref);
    else if (l.amountKobo !== r.amountKobo) amountMismatch.push({ ref, localKobo: l.amountKobo, remoteKobo: r.amountKobo });
    else matched.push(ref);
  }
  for (const ref of local.keys()) if (!remote.has(ref)) missingRemote.push(ref);
  const clean = !missingLocal.length && !missingRemote.length && !amountMismatch.length && !duplicates.length;
  return { clean, matched, missingLocal, missingRemote, amountMismatch, duplicates,
    action: clean ? "none" : "human review required, no automatic adjustment" };
}

// Q24 refund policy. Decided 17 Dec 2026: no refunds, credit only,
// except where law requires a refund. Draft legal text, lawyer later.
// Unknown cases go to a human, never to an automatic cash refund.
export const REFUND_POLICY = Object.freeze({
  status: "draft_lawyer_later", refunds: "no_refunds_credit_only",
  note: "Service credit replaces cash refund, except where law requires otherwise.",
});
export function refundDecision({ reason, amountKobo, passUsed = false, duplicate = false, lawRequiresRefund = false } = {}) {
  requireKobo(amountKobo);
  if (lawRequiresRefund)
    return { decision: "refund_full", amountKobo, reason: "law requires a refund in this case" };
  if (duplicate || reason === "duplicate_charge")
    return { decision: "credit_only", amountKobo: 0, creditKobo: amountKobo, reason: "duplicate charge is credited, not refunded" };
  if (reason === "never_activated" && !passUsed)
    return { decision: "credit_only", amountKobo: 0, creditKobo: amountKobo, reason: "pass was never used, credit only" };
  if (reason === "service_outage")
    return { decision: "credit_only", amountKobo: 0, creditKobo: amountKobo, reason: "service failure is credited, not refunded" };
  if (reason === "changed_mind" && passUsed)
    return { decision: "decline", amountKobo: 0, reason: "pass already used, outside policy" };
  return { decision: "human_review", amountKobo: 0, reason: "case is outside written policy, a human decides" };
}

// Q25 chargeback policy logic. On a chargeback the entitlement is frozen
// at once, evidence is gathered, and repeat chargebacks bar the account.
// No automatic re-charge is ever attempted.
export function chargebackAction({ amountKobo, priorChargebacks = 0, evidence = {} } = {}) {
  requireKobo(amountKobo);
  const checklist = ["payment receipt", "terms acceptance record", "usage log for the pass period",
    "support thread if any", "refund policy shown at checkout"];
  const have = checklist.filter((c) => evidence[c]);
  return {
    freezeEntitlement: true, autoRecharge: false,
    accountAction: priorChargebacks >= 1 ? "bar_after_second_chargeback" : "warn_and_watch",
    evidenceReady: have, evidenceMissing: checklist.filter((c) => !evidence[c]),
    submitEvidence: have.length === checklist.length,
    note: "Representment deadlines and fees depend on the rail. Confirm per rail before launch.",
  };
}

// Q25 second rail, Q26 crypto rail (checklist numbering; this file
// also carries Q25 chargeback logic above). Rails are registered but
// disabled. Enabling one needs evidence on record, not a bare flag:
// the second rail needs written pre-qualification on its
// gambling-adjacent stance, the crypto rail needs written terms
// naming webhook scheme, minimums, coins and refund path. Routing
// skips disabled rails, reports the order it tried, and fails closed
// instead of pretending to charge. Every decision is audit logged.
export class RailRegistry {
  constructor() {
    this.rails = new Map([
      ["primary_hosted_checkout", { id: "primary_hosted_checkout", kind: "card_transfer_ussd", enabled: false, status: PLACEHOLDER }],
      ["second_rail", { id: "second_rail", kind: "card_transfer_ussd", enabled: false, status: GATED,
        note: "Second rail stays off until it is pre-qualified in writing on its gambling-adjacent stance and the account is opened." }],
      ["crypto_stablecoin", { id: "crypto_stablecoin", kind: "crypto", enabled: false, status: GATED,
        note: "Crypto stays off until written provider terms land: webhook scheme, minimums, coins, refund path." }],
    ]);
    this.audit = [];
  }
  enable(id, { accountConnected = false, writtenPrequalification = null, writtenTerms = null } = {}) {
    const rail = this.rails.get(id);
    if (!rail) throw new Error(`unknown rail ${id}`);
    const refuse = (reason, missing = []) => {
      this.audit.push({ action: "enable_refused", railId: id, reason, missing });
      return { enabled: false, reason, missing };
    };
    if (!accountConnected) return refuse("no connected account for this rail", ["account"]);
    if (id === "second_rail") {
      const missing = ["stance", "source", "at"].filter((f) => !writtenPrequalification?.[f]);
      if (writtenPrequalification && writtenPrequalification.stance !== "gambling-adjacent-accepted")
        missing.push("stance must accept gambling-adjacent business in writing");
      if (missing.length) return refuse("second rail needs written pre-qualification first", missing);
    }
    if (rail.kind === "crypto") {
      const missing = ["webhookScheme", "minimums", "coins", "refundPath"]
        .filter((f) => !writtenTerms?.[f]);
      if (missing.length) return refuse("crypto needs written provider terms first", missing);
    }
    rail.enabled = true; rail.status = "enabled_local";
    rail.evidence = id === "second_rail" ? { writtenPrequalification }
      : rail.kind === "crypto" ? { writtenTerms } : { accountConnected: true };
    this.audit.push({ action: "enabled", railId: id });
    return { enabled: true, rail: { ...rail } };
  }
  route({ prefer = "primary_hosted_checkout" } = {}) {
    const order = [prefer, ...[...this.rails.keys()].filter((id) => id !== prefer)];
    const tried = [];
    for (const id of order) {
      const rail = this.rails.get(id);
      tried.push({ railId: id, enabled: Boolean(rail?.enabled) });
      if (rail?.enabled) {
        this.audit.push({ action: "routed", railId: id, tried });
        return { routed: true, railId: id, tried };
      }
    }
    this.audit.push({ action: "route_refused", tried });
    return { routed: false, status: GATED, tried,
      reason: "no rail is enabled, checkout stays closed" };
  }
}

// Q28: no KYC at all, at any amount. Sign-in is through Clerk
// (Google, Apple, Facebook, X, phone, username; password and email
// codes off). There is no KYC tier, vendor or document store.

// Q29 VAT and tax placeholder. The rate is configuration, not code, and
// starts unset so invoices fail closed until an accountant confirms the
// treatment for digital subscriptions sold in Nigeria and abroad.
export function vatBreakdown({ grossKobo, rateBps = null, pricesIncludeVat = true } = {}) {
  requireKobo(grossKobo, "grossKobo");
  if (rateBps == null)
    return { status: GATED, reason: "VAT rate and treatment are not confirmed yet, do not issue tax invoices" };
  if (!Number.isSafeInteger(rateBps) || rateBps < 0 || rateBps > 10000)
    throw new Error("rateBps must be an integer between 0 and 10000");
  const vatKobo = pricesIncludeVat
    ? Math.round((grossKobo * rateBps) / (10000 + rateBps))
    : Math.round((grossKobo * rateBps) / 10000);
  const netKobo = pricesIncludeVat ? grossKobo - vatKobo : grossKobo;
  const totalKobo = pricesIncludeVat ? grossKobo : grossKobo + vatKobo;
  return { status: "computed", netKobo, vatKobo, totalKobo, rateBps, pricesIncludeVat };
}

// Q30 email audit: template register, suppression, bounce handling, and a
// deliverability checklist that stays PLACEHOLDER until DNS is real.
export const EMAIL_TEMPLATES = Object.freeze({
  receipt: { transactional: true, subject: "Your GOAT AI receipt" },
  pass_expiring: { transactional: true, subject: "Your pass ends soon" },
  dunning: { transactional: true, subject: "Payment problem, action needed" },
  winback: { transactional: false, subject: "Come back to GOAT AI" },
  board_ready: { transactional: false, subject: "Today board is ready" },
});
export class EmailAudit {
  constructor() { this.suppressed = new Set(); this.sent = []; }
  suppress(email, why) { this.suppressed.add(email.toLowerCase()); return { suppressed: email, why }; }
  handleBounce(email, kind) {
    if (kind === "hard" || kind === "complaint") this.suppress(email, kind);
    return { email, kind, suppressed: this.suppressed.has(email.toLowerCase()) };
  }
  canSend(email, template, { marketingConsent = false } = {}) {
    const t = EMAIL_TEMPLATES[template];
    if (!t) return { allowed: false, reason: "unknown template" };
    if (this.suppressed.has(String(email).toLowerCase()))
      return { allowed: false, reason: "address is suppressed" };
    if (!t.transactional && !marketingConsent)
      return { allowed: false, reason: "marketing email needs consent" };
    return { allowed: true };
  }
  deliverability() {
    return { spf: PLACEHOLDER, dkim: PLACEHOLDER, dmarc: PLACEHOLDER, customDomain: PLACEHOLDER,
      note: "Set SPF, DKIM and DMARC on the sending domain, then warm up. No domain is connected yet." };
  }
}

// Q31 support audit: triage, SLA clocks, and the standing rule that the
// assistant drafts and Peter sends. Nothing auto-sends to a user.
export const SUPPORT_SLA = Object.freeze({
  money: { firstResponseHours: 4, resolveHours: 48 },
  access: { firstResponseHours: 4, resolveHours: 24 },
  general: { firstResponseHours: 24, resolveHours: 72 },
});
export function triageTicket({ subject = "", body = "", at = new Date().toISOString() } = {}) {
  const text = `${subject} ${body}`.toLowerCase();
  const category = /refund|charge|payment|paid|money|debit/.test(text) ? "money"
    : /login|password|access|locked|code not/.test(text) ? "access" : "general";
  const sla = SUPPORT_SLA[category];
  const t = Date.parse(at);
  return { category, priority: category === "general" ? "normal" : "high",
    firstResponseBy: new Date(t + sla.firstResponseHours * 3600000).toISOString(),
    resolveBy: new Date(t + sla.resolveHours * 3600000).toISOString(),
    draftOnly: true, autoSend: false,
    note: "Assistant drafts the reply. Peter reviews and sends." };
}

// Q32 lifecycle and dunning state machine. Only listed moves are legal.
export const LIFECYCLE = Object.freeze({
  trial: ["paid", "expired", "cancelled"],
  paid: ["past_due", "cancelled", "expired"],
  past_due: ["paid", "grace", "cancelled"],
  grace: ["paid", "expired", "cancelled"],
  expired: ["paid", "winback"],
  winback: ["paid", "expired"],
  cancelled: ["paid"],
});
export function lifecycleMove(from, to) {
  if (!LIFECYCLE[from]) return { ok: false, reason: `unknown state ${from}` };
  return LIFECYCLE[from].includes(to)
    ? { ok: true, from, to }
    : { ok: false, reason: `move ${from} to ${to} is not allowed` };
}
export const DUNNING_SCHEDULE_DAYS = Object.freeze([0, 1, 3, 5, 7]);
export function dunningStep(daysPastDue) {
  if (daysPastDue < 0) return { step: "none" };
  const due = DUNNING_SCHEDULE_DAYS.filter((d) => d <= daysPastDue);
  if (daysPastDue > 7) return { step: "expire", note: "grace ended, move to expired, keep winback open" };
  return { step: `retry_and_email_day_${due.at(-1)}`, nextDay: DUNNING_SCHEDULE_DAYS.find((d) => d > daysPastDue) ?? null };
}

// Q33 conversion audit: funnel math plus a dark-pattern guard. Prices,
// renewal terms and the cancel path must be visible before payment.
export function funnel(events) {
  const count = (name) => events.filter((e) => e === name).length;
  const steps = ["visit", "trial_start", "checkout_start", "paid", "renewed"];
  const counts = Object.fromEntries(steps.map((s) => [s, count(s)]));
  const rate = (a, b) => (counts[b] ? +(counts[a] / counts[b]).toFixed(4) : null);
  return { counts, trialRate: rate("trial_start", "visit"), paidRate: rate("paid", "checkout_start"),
    renewalRate: rate("renewed", "paid") };
}
export function conversionGuard({ priceShownBeforePay, renewalTermsShown, cancelPathSteps, preTickedUpsell = false, countdownPressure = false } = {}) {
  const problems = [];
  if (!priceShownBeforePay) problems.push("price must show before payment");
  if (!renewalTermsShown) problems.push("renewal terms must show before payment");
  if (!(cancelPathSteps >= 1 && cancelPathSteps <= 3)) problems.push("cancel path must be 1 to 3 steps");
  if (preTickedUpsell) problems.push("pre-ticked upsells are banned");
  if (countdownPressure) problems.push("fake countdown pressure is banned");
  return { ok: problems.length === 0, problems };
}

// Q34 RLS pooling guard. With a transaction pooler, session state leaks
// between users unless the user id is set inside each transaction and
// cleared on checkin. This guard models that contract and emits the SQL.
export class PoolGuard {
  constructor({ poolMode = "transaction" } = {}) { this.poolMode = poolMode; this.leased = new Map(); }
  checkout(connId, userId) {
    if (!userId) throw new Error("refusing checkout without a user id, RLS would be blind");
    if (this.leased.has(connId)) throw new Error(`connection ${connId} is already leased`);
    this.leased.set(connId, userId);
    return { connId, userId, sql: [
      "BEGIN",
      `SELECT set_config('app.user_id', '${String(userId).replace(/'/g, "''")}', true)`,
    ], note: "set_config with is_local true dies with the transaction, so it cannot leak to the next user." };
  }
  assertOwns(connId, userId) {
    const owner = this.leased.get(connId);
    if (owner !== userId) throw new Error("connection belongs to another user or is not leased");
    return true;
  }
  checkin(connId) {
    this.leased.delete(connId);
    return { connId, sql: ["ROLLBACK", "RESET ALL"], note: "reset on checkin as a second line of defence" };
  }
  policySql(table) {
    if (!/^[a-z_][a-z0-9_]*$/.test(table)) throw new Error("bad table name");
    return [
      `ALTER TABLE ${table} ENABLE ROW LEVEL SECURITY`,
      `ALTER TABLE ${table} FORCE ROW LEVEL SECURITY`,
      `CREATE POLICY ${table}_own_rows ON ${table} USING (user_id = current_setting('app.user_id', true)) WITH CHECK (user_id = current_setting('app.user_id', true))`,
    ];
  }
}

// Q35 append-only quota ledger. Balance is always derived by summing
// entries. Debits are idempotent and can never drive a balance negative.
// Mistakes are fixed with a compensating credit, never an edit.
export class QuotaLedger {
  constructor() { this.entries = []; this.byKey = new Map(); }
  balance(userId, quota) {
    return this.entries.filter((e) => e.userId === userId && e.quota === quota)
      .reduce((s, e) => s + e.delta, 0);
  }
  post({ idempotencyKey, userId, quota, delta, reason = "" }) {
    if (!idempotencyKey || !userId || !quota) throw new Error("idempotencyKey, userId and quota are required");
    if (!Number.isSafeInteger(delta) || delta === 0) throw new Error("delta must be a non-zero integer");
    const prior = this.byKey.get(idempotencyKey);
    if (prior) {
      if (prior.userId !== userId || prior.quota !== quota || prior.delta !== delta)
        throw new Error("idempotency key reused with a different payload");
      return { entry: prior, duplicate: true, balance: this.balance(userId, quota) };
    }
    if (this.balance(userId, quota) + delta < 0)
      return { entry: null, duplicate: false, rejected: "insufficient quota", balance: this.balance(userId, quota) };
    const prevHash = this.entries.at(-1)?.hash ?? "GENESIS";
    const base = { seq: this.entries.length + 1, idempotencyKey, userId, quota, delta, reason, prevHash };
    const entry = Object.freeze({ ...base, hash: sha256(base) });
    this.entries.push(entry); this.byKey.set(idempotencyKey, entry);
    return { entry, duplicate: false, balance: this.balance(userId, quota) };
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

// Q37 pass edge cases. A pass is a window [startsAt, endsAt). Stacking a
// new pass extends from the later of now and the current end, so buying
// early never burns paid time. All display times are Africa/Lagos.
export function passWindow({ startsAt, days }) {
  const start = Date.parse(startsAt);
  if (Number.isNaN(start) || !(days > 0)) throw new Error("valid startsAt and positive days are required");
  return { startsAt: new Date(start).toISOString(), endsAt: new Date(start + days * DAY).toISOString(), days };
}
export function passActive(pass, at = new Date().toISOString()) {
  const t = Date.parse(at);
  return t >= Date.parse(pass.startsAt) && t < Date.parse(pass.endsAt);
}
export function stackPass(current, { days, at = new Date().toISOString() }) {
  const from = Math.max(Date.parse(at), current ? Date.parse(current.endsAt) : 0);
  return passWindow({ startsAt: new Date(from).toISOString(), days });
}
export function lagosTime(iso) {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Lagos", dateStyle: "medium", timeStyle: "short" })
    .format(new Date(iso)) + " WAT";
}
export function passEdgeCases() {
  return [
    "buying while a pass is active stacks from the current end, never overlaps",
    "the end instant itself is expired, the start instant is active",
    "a pass bought at 23:59 WAT still gets its full days, no calendar-day truncation",
    "chargeback or refund freezes the pass at once and records it in the audit trail",
    "self-exclusion and pause beat an active pass, access stops even with time left",
    "clock skew: server time decides, client time is display only",
  ];
}

// Q40 backup, PITR and restore drills. Policy as code. The store is a
// placeholder until hosting exists. A backup that was never restored in
// a drill counts as no backup.
export const BACKUP_POLICY = Object.freeze({
  store: PLACEHOLDER, rpoHours: 1, rtoHours: 4, pitrDays: 7,
  dailySnapshotKeepDays: 35, monthlySnapshotKeepMonths: 12,
  restoreDrillEveryDays: 30, encryptAtRest: true, separateAccountFromProd: true,
});
export function backupHealth({ lastBackupAt, lastDrillAt, now = new Date().toISOString() } = {}) {
  const t = Date.parse(now), problems = [];
  if (!lastBackupAt || t - Date.parse(lastBackupAt) > BACKUP_POLICY.rpoHours * 3600000)
    problems.push("backup is older than the RPO");
  if (!lastDrillAt || t - Date.parse(lastDrillAt) > BACKUP_POLICY.restoreDrillEveryDays * DAY)
    problems.push("no restore drill inside the drill window");
  return { ok: problems.length === 0, problems, policy: BACKUP_POLICY };
}

// Q38 retention, Q39 erasure. Decided 17 Dec 2026: keep everything
// 2 years, then delete or anonymise, except records law requires
// longer. Legal hold beats retention and erasure.
const TWO_YEARS = { days: 730, basis: "keep everything 2 years" };
export const RETENTION = Object.freeze({
  account: TWO_YEARS, billing_records: TWO_YEARS, chat_history: TWO_YEARS,
  support_threads: TWO_YEARS, product_analytics: TWO_YEARS,
  security_logs: TWO_YEARS, marketing_consent: TWO_YEARS,
});
export function retentionDue(category, createdAt, { legalHold = false, now = new Date().toISOString() } = {}) {
  const rule = RETENTION[category];
  if (!rule) throw new Error(`unknown retention category ${category}`);
  if (legalHold) return { due: false, reason: "legal hold blocks deletion" };
  if (rule.days == null) return { due: false, reason: rule.basis };
  return { due: Date.parse(now) - Date.parse(createdAt) >= rule.days * DAY, reason: rule.basis };
}
export function erasurePlan({ userId, legalHold = false } = {}) {
  if (!userId) throw new Error("userId is required");
  if (legalHold) return { userId, status: "blocked_legal_hold", steps: ["tell the user a legal hold applies and why, in plain words"] };
  return { userId, status: "ready", steps: [
    "verify identity before touching anything",
    "delete account profile, preferences and chat history",
    "anonymise analytics rows so aggregates survive without the person",
    "keep billing records 2 years, access restricted, then delete or anonymise",
    "suppress the email address so marketing never resumes by accident",
    "record the erasure in the audit trail without keeping the erased content",
    "confirm completion to the user with the date",
  ], deadlineDays: 30, note: "Draft legal text, lawyer later. No lawyer opinion exists." };
}

// Q40 metrics as code. One register, plain definitions, computed from
// events. A metric with no owner or no definition cannot be registered.
export class MetricsRegister {
  constructor() { this.defs = new Map(); }
  define({ id, name, definition, owner, unit }) {
    if (!id || !name || !definition || !owner || !unit)
      throw new Error("a metric needs id, name, definition, owner and unit");
    if (this.defs.has(id)) throw new Error(`metric ${id} is already defined, change it by review not overwrite`);
    const def = Object.freeze({ id, name, definition, owner, unit });
    this.defs.set(id, def); return def;
  }
  list() { return [...this.defs.values()]; }
}
export function coreMetrics() {
  const r = new MetricsRegister();
  r.define({ id: "mrr_kobo", name: "Monthly recurring revenue", definition: "Sum of active pass prices normalised to 30 days, in kobo", owner: "Peter", unit: "kobo" });
  r.define({ id: "paid_conversion", name: "Paid conversion", definition: "Paid users divided by checkout starts in the period", owner: "Peter", unit: "ratio" });
  r.define({ id: "renewal_rate", name: "Renewal rate", definition: "Renewed passes divided by passes that ended in the period", owner: "Peter", unit: "ratio" });
  r.define({ id: "hit_rate_vs_confidence", name: "Hit rate against claimed confidence", definition: "Scored selections that won, grouped by claimed confidence band", owner: "Peter", unit: "ratio" });
  r.define({ id: "closing_line_value", name: "Closing line value", definition: "Taken odds against closing odds on scored selections", owner: "Peter", unit: "ratio" });
  r.define({ id: "refund_rate", name: "Refund rate", definition: "Refunded payments divided by all payments in the period", owner: "Peter", unit: "ratio" });
  return r;
}
export function mrrKobo(activePasses) {
  return Math.round(activePasses.reduce((s, p) => s + (p.priceKobo * 30) / p.days, 0));
}

// Q41 bundle hardening: scan a bundle manifest before it ships. Secrets,
// source maps in production, and size blowouts block the ship.
const SECRET_PATTERNS = [
  /sk_(live|test)_[A-Za-z0-9]{8,}/, /AKIA[0-9A-Z]{16}/, /-----BEGIN (RSA |EC )?PRIVATE KEY-----/,
  /ghp_[A-Za-z0-9]{20,}/, /xox[baprs]-[A-Za-z0-9-]{10,}/,
];
export function bundleCheck({ files = [], maxTotalBytes = 2_000_000, production = true } = {}) {
  const problems = [];
  let total = 0;
  for (const f of files) {
    total += f.bytes ?? 0;
    if (production && f.name.endsWith(".map")) problems.push(`${f.name}: source map in production bundle`);
    if (f.name.includes(".env")) problems.push(`${f.name}: env file in bundle`);
    for (const pat of SECRET_PATTERNS)
      if (f.content && pat.test(f.content)) problems.push(`${f.name}: looks like a secret, rotate it and remove it`);
  }
  if (total > maxTotalBytes) problems.push(`bundle is ${total} bytes, budget is ${maxTotalBytes}`);
  return { ok: problems.length === 0, totalBytes: total, problems };
}

// Q42 licence register. Dependencies keep the copyleft and unknown
// block. Data sources follow the 17 Dec 2026 call: any public data
// may be used and the operator carries the risk, so a data source
// never blocks shipping here. The register still records it.
export class LicenceRegister {
  constructor() { this.entries = new Map(); }
  add({ name, kind = "dependency", licence, source = "", commercialUse = null }) {
    if (!name || !licence) throw new Error("name and licence are required");
    const risky = kind !== "data-source" && /gpl|agpl|unknown|proprietary/i.test(licence) && !/lgpl/i.test(licence);
    const entry = { name, kind, licence, source, commercialUse, needsClearance: kind !== "data-source" && (risky || commercialUse !== true), operatorRisk: kind === "data-source" };
    this.entries.set(name, entry); return entry;
  }
  blockers() { return [...this.entries.values()].filter((e) => e.needsClearance); }
  shipReady() { return { ok: this.blockers().length === 0, blockers: this.blockers() }; }
}

// Q43 fixture lookup. The fixture universe is one source only. Other
// sources enrich a fixture, they never add one. Senior beats Junior when
// the same pairing appears twice on one day.
export class FixtureLookup {
  constructor({ universeSource = "sportybet_ng" } = {}) {
    this.universeSource = universeSource; this.byId = new Map();
  }
  add(fixture) {
    const { eventId, home, away, kickoff, source, level = "senior" } = fixture ?? {};
    if (!eventId || !home || !away || !kickoff) throw new Error("eventId, home, away and kickoff are required");
    if (source !== this.universeSource)
      return { added: false, reason: "outside the fixture universe, enrichment only, never a new fixture" };
    const day = kickoff.slice(0, 10);
    const clash = [...this.byId.values()].find((f) =>
      f.home === home && f.away === away && f.kickoff.slice(0, 10) === day && f.eventId !== eventId);
    if (clash) {
      if (clash.level === "senior" && level !== "senior")
        return { added: false, reason: "senior fixture already present for this pairing and day" };
      if (level === "senior" && clash.level !== "senior") this.byId.delete(clash.eventId);
    }
    this.byId.set(eventId, { eventId, home, away, kickoff, source, level });
    return { added: true };
  }
  get(eventId) { return this.byId.get(eventId) ?? null; }
  byTeam(team) {
    const q = String(team).toLowerCase();
    return [...this.byId.values()].filter((f) => f.home.toLowerCase().includes(q) || f.away.toLowerCase().includes(q));
  }
  byDay(day) { return [...this.byId.values()].filter((f) => f.kickoff.startsWith(day)); }
}

// Q44 migration discipline. Numbered, checksummed, expand then contract.
// Destructive statements need an explicit contract-phase marker and a
// rollback note, or the lint refuses them.
export function migrationLint({ filename, sql = "", rollbackNote = "" } = {}) {
  const problems = [];
  if (!/^\d{4}_[a-z0-9_]+\.sql$/.test(filename ?? ""))
    problems.push("filename must look like 0002_add_billing_audit.sql");
  const destructive = /\b(drop\s+table|drop\s+column|truncate|delete\s+from)\b/i.test(sql);
  const contract = /--\s*phase:\s*contract/i.test(sql);
  if (destructive && !contract)
    problems.push("destructive statement needs a contract phase marker after the expand release is live");
  if (destructive && !rollbackNote) problems.push("destructive migration needs a rollback note");
  if (/alter\s+table[^;]*add\s+column[^;]*not\s+null(?![^;]*default)/i.test(sql))
    problems.push("adding a NOT NULL column without a default breaks old code, expand first");
  return { ok: problems.length === 0, problems, checksum: sha256(sql) };
}
export function migrationOrder(filenames) {
  const sorted = [...filenames].sort();
  const numbers = sorted.map((f) => f.slice(0, 4));
  const dupes = numbers.filter((n, i) => numbers.indexOf(n) !== i);
  return { ordered: sorted, ok: dupes.length === 0, duplicateNumbers: [...new Set(dupes)] };
}

// One-call status for the slice: what is built, what is gated, and why.
export function sliceStatus() {
  return {
    builtLocal: ["Q22 billing audit trail", "Q23 reconciliation diff and poller shell",
      "Q24 refund logic", "Q25 chargeback logic", "Q26 rail registry", "Q27 crypto gate",
      "Q28 no KYC, Clerk sign-in, password and email codes off", "Q29 VAT calculator", "Q30 email audit", "Q31 support triage",
      "Q32 lifecycle and dunning", "Q33 conversion audit", "Q34 RLS pooling guard",
      "Q35 quota ledger", "Q37 pass edge cases", "Q40 backup policy", "Q38 retention",
      "Q39 erasure plan", "Q40 metrics as code", "Q41 bundle hardening",
      "Q42 licence register", "Q43 fixture lookup", "Q44 migration discipline"],
    gated: [
      "live payment rails and accounts (Q23, Q26)",
      "crypto enablement, written provider terms (Q27)",
      "VAT rate and treatment, accountant (Q29)",
      "sending domain DNS for SPF, DKIM, DMARC (Q30)",
      "live money on a real rail (Q24 credit only policy is decided)",
      "backup store and PITR on a real database (Q40)",
      "retention purge job on the live database (Q38, Q39: 2 years decided)",
    ],
  };
}
