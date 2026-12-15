// GOAT AI Q-queue slice 1: Direction Q03-Q21. Local only.
// No money moves, no hosting, no secrets, no live vendor calls.
// Anything needing Peter, counsel, a name, or money is a labelled placeholder.
import { createHash, randomUUID } from "node:crypto";

export const PLACEHOLDER = "PLACEHOLDER";
const DAY = 86400000;
const canonical = (v) => JSON.stringify(v, Object.keys(v ?? {}).sort());
function stable(v) {
  if (Array.isArray(v)) return `[${v.map(stable).join(",")}]`;
  if (v && typeof v === "object") return `{${Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + stable(v[k])).join(",")}}`;
  return JSON.stringify(v);
}
export const sha256 = (v) => createHash("sha256").update(typeof v === "string" ? v : stable(v)).digest("hex");
const median = (xs) => { if (!xs.length) return null; const s=[...xs].sort((a,b)=>a-b); const m=s.length>>1; return s.length%2?s[m]:(s[m-1]+s[m])/2; };

// Q03 spend envelope + per-vendor virtual cards (placeholder cards, no numbers)
export class SpendEnvelope {
  constructor({ monthlyCapUsd = 100, betaCapUsd = 20, vendors = {} } = {}) {
    this.monthlyCapUsd = monthlyCapUsd; this.betaCapUsd = betaCapUsd;
    this.vendors = new Map(); this.spent = 0; this.betaSpent = 0; this.log = [];
    for (const [name, capUsd] of Object.entries(vendors)) this.addVendor(name, capUsd);
  }
  addVendor(name, capUsd) {
    if (!(capUsd > 0)) throw new Error("vendor cap must be positive");
    this.vendors.set(name, { name, capUsd, spentUsd: 0,
      virtualCard: { status: PLACEHOLDER, note: "Peter issues a capped virtual card per vendor. No card number is stored here." } });
    return this.vendors.get(name);
  }
  check({ vendor, amountUsd, beta = false }) {
    const v = this.vendors.get(vendor);
    if (!v) return { allowed: false, reason: "unknown vendor, add it with a cap first" };
    if (!(amountUsd > 0)) return { allowed: false, reason: "amount must be positive" };
    if (v.spentUsd + amountUsd > v.capUsd) return { allowed: false, reason: "vendor cap reached" };
    if (this.spent + amountUsd > this.monthlyCapUsd) return { allowed: false, reason: "monthly envelope reached, Peter approval needed" };
    if (beta && this.betaSpent + amountUsd > this.betaCapUsd) return { allowed: false, reason: "beta cap reached" };
    return { allowed: true };
  }
  record({ vendor, amountUsd, beta = false, purpose = "" }) {
    const c = this.check({ vendor, amountUsd, beta });
    if (!c.allowed) return { recorded: false, ...c };
    const v = this.vendors.get(vendor); v.spentUsd += amountUsd; this.spent += amountUsd;
    if (beta) this.betaSpent += amountUsd;
    const entry = { id: randomUUID(), vendor, amountUsd, beta, purpose, at: new Date().toISOString() };
    this.log.push(entry);
    return { recorded: true, entry, alerts: this.alerts() };
  }
  alerts() {
    const out = [];
    if (this.spent >= this.monthlyCapUsd) out.push("monthly envelope exhausted");
    else if (this.spent >= 0.8 * this.monthlyCapUsd) out.push("monthly envelope at or above 80 percent");
    if (this.betaSpent >= 0.8 * this.betaCapUsd) out.push("beta cap at or above 80 percent");
    for (const v of this.vendors.values()) if (v.spentUsd >= 0.8 * v.capUsd) out.push(`vendor ${v.name} at or above 80 percent of cap`);
    return out;
  }
  summary() { return { monthlyCapUsd: this.monthlyCapUsd, spentUsd: this.spent, betaCapUsd: this.betaCapUsd,
    betaSpentUsd: this.betaSpent, vendors: [...this.vendors.values()], alerts: this.alerts() }; }
}

// Q04 paid no-training tier for paying users; Q05 fallback gets no personal data
export function aiTierFor({ paying = false, purpose = "chat" } = {}) {
  if (paying) return { tier: "paid_no_training", provider: PLACEHOLDER,
    note: "Paying users are served only by a paid tier whose terms bar training on prompts. Verify current terms before first beta user." };
  return { tier: "free_testing_only", provider: PLACEHOLDER, purpose,
    note: "Free tier is for testing and trial only, never for paying users." };
}
export function redactPersonalData(text = "") {
  return String(text)
    .replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "[email]")
    .replace(/(\+?234|0)[789][01]\d{8}/g, "[phone]")
    .replace(/\b\d{10,}\b/g, "[number]");
}
export function fallbackPayload(text = "") {
  const redacted = redactPersonalData(text);
  // Peter decision: DeepSeek fallback, no personal data. If redaction changed
  // nothing suspicious we still send only the redacted text, never the raw.
  return { provider: "deepseek_fallback_placeholder", send: redacted, rawSent: false,
    note: "PLACEHOLDER wiring. Only redacted text may go to the fallback." };
}

// Q06 template-first routing
const TEMPLATE_INTENTS = [
  [/today.*(code|slip|pick)|codes?\b/i, "todays_codes"],
  [/balance|quota|left|remaining/i, "balance"],
  [/expir|when does.*end|pass.*end/i, "expiry"],
  [/^(help|menu|start)\b/i, "help"],
  [/price|how much|tiers?|plans?\b/i, "pricing"],
];
export function routeQuery(text = "", ctx = {}) {
  for (const [re, intent] of TEMPLATE_INTENTS) if (re.test(text)) {
    return { route: "template", intent, model: null, answer: renderTemplate(intent, ctx),
      log: { route: "template", intent, at: new Date().toISOString() } };
  }
  if (/why|explain|rationale|reason/i.test(text))
    return { route: "large_model_explain", intent: "explain", model: PLACEHOLDER, answer: null,
      log: { route: "large_model_explain", intent: "explain", at: new Date().toISOString() } };
  return { route: "small_model_understand", intent: "free_text", model: PLACEHOLDER, answer: null,
    log: { route: "small_model_understand", intent: "free_text", at: new Date().toISOString() } };
}
export function renderTemplate(intent, ctx = {}) {
  switch (intent) {
    case "todays_codes": return ctx.codes?.length
      ? "Today codes: " + ctx.codes.map(c => `${c.label} ${c.code}`).join("; ")
      : "No board published yet today. We will message you when it lands.";
    case "balance": return ctx.balance == null ? "Sign in to see your balance." : `You have ${ctx.balance} units left.`;
    case "expiry": return ctx.expiresAt ? `Your pass expires ${ctx.expiresAt} (WAT).` : "You have no active pass.";
    case "pricing": return "Tiers and prices are on the pricing page. Founding prices stay locked for founding users.";
    default: return "Ask for today codes, your balance, or your pass expiry. Or type your question in plain words.";
  }
}

// Q07 backup restore placeholder gate; Q08 account hardware keys placeholder gate
export function backupHealth({ lastBackupAt, lastVerifiedRestoreAt, now = Date.now() } = {}) {
  const ageH = lastBackupAt ? (now - new Date(lastBackupAt).getTime()) / 3600000 : Infinity;
  return { ok: ageH <= 25 && Boolean(lastVerifiedRestoreAt), backupAgeHours: ageH === Infinity ? null : ageH,
    alert: ageH > 25 ? "backup older than 25 hours" : null,
    lastVerifiedRestoreAt: lastVerifiedRestoreAt ?? null,
    note: "PLACEHOLDER check. Encrypted versioned off-machine backup plus weekly restore test must be proven live." };
}
export const ACCOUNT_LOCKDOWN = ["github","google","cloudflare","registrar","neon","clerk","paystack"].map(account => ({
  account, hardwareKey: PLACEHOLDER, registrarLock: account === "registrar" ? PLACEHOLDER : "n/a",
  offlineRecoveryCodes: PLACEHOLDER, separateAdminProfile: PLACEHOLDER }));
export const accountLockdownStatus = (rows = ACCOUNT_LOCKDOWN) => ({
  done: rows.filter(r => r.hardwareKey === "done").length, total: rows.length,
  gated: "Peter physically enrols hardware keys. Nothing here can do that step." });

// Q09 claims and proof policy gate
export const BANNED_CLAIM_WORDS = ["guaranteed","sure odds","banker","fixed match","profit","sure win","risk free","100%"];
export function checkClaim(claim = {}) {
  const reasons = [];
  const text = `${claim.headline ?? ""} ${claim.body ?? ""}`.toLowerCase();
  for (const w of BANNED_CLAIM_WORDS) if (text.includes(w)) reasons.push(`banned word: ${w}`);
  if (claim.kind === "performance") {
    if (!(claim.sampleSize >= 30)) reasons.push("sample below minimum 30 scored picks, show no figure");
    for (const f of ["hitRate","statedConfidence","clv","coveragePct","flatStakeRoi","asOfDate"])
      if (claim[f] == null) reasons.push(`missing required field: ${f}`);
    if (claim.reproducible !== true) reasons.push("figure must be reproducible from the ledger");
  }
  if (claim.kind === "testimonial" && claim.permissioned !== true)
    reasons.push("testimonial needs written permission on file");
  if (claim.kind === "design_example" && claim.labelled !== true)
    reasons.push("design examples must carry the design-examples label");
  return { allowed: reasons.length === 0, reasons };
}

// Q10 tamper-evident ledger: hash chain, fingerprint before kickoff, score after
export class ResultsLedger {
  constructor() { this.entries = []; }
  append(type, payload, at = new Date().toISOString()) {
    const prevHash = this.entries.at(-1)?.hash ?? "GENESIS";
    const entry = { seq: this.entries.length + 1, type, payload, at, prevHash };
    entry.hash = sha256({ seq: entry.seq, type, payload, at, prevHash });
    this.entries.push(entry); return entry;
  }
  publishBundle(date, bundle) {
    const fingerprint = sha256(bundle);
    return { fingerprint, entry: this.append("bundle_fingerprint", { date, fingerprint }) };
  }
  publishScore(date, fingerprint, score) {
    const known = this.entries.some(e => e.type === "bundle_fingerprint" && e.payload.fingerprint === fingerprint);
    if (!known) return { ok: false, reason: "score fingerprint was never published before kickoff" };
    return { ok: true, entry: this.append("daily_score", { date, fingerprint, score }) };
  }
  verify(entries = this.entries) {
    let prev = "GENESIS";
    for (const e of entries) {
      if (e.prevHash !== prev) return { ok: false, atSeq: e.seq, reason: "chain broken" };
      if (e.hash !== sha256({ seq: e.seq, type: e.type, payload: e.payload, at: e.at, prevHash: e.prevHash }))
        return { ok: false, atSeq: e.seq, reason: "entry altered" };
      prev = e.hash;
    }
    return { ok: true, count: entries.length };
  }
}

// Q11 beta cut list
export const BETA_CUT_LIST = {
  inBeta: ["daily reports","chat","tiers and passes","screenshot import","split and trim","code conversion","quota meters","challenge","code hub"],
  deferred: [
    { feature: "voice input", why: "Pidgin speech quality unproven" },
    { feature: "community group", why: "moderation duty; read-only announcement channel instead" },
    { feature: "live scores", why: "needs a licensed live feed we do not have" },
    { feature: "direct X links", why: "screenshot import covers it, copy must say so" },
    { feature: "strategy search", why: "heaviest AI jobs" },
    { feature: "basketball", why: "later phase, see Q18 trigger" },
  ]};
export const isInBeta = (f) => BETA_CUT_LIST.inBeta.includes(String(f).toLowerCase());

// Q12 beta exit scorecard
export const EXIT_THRESHOLDS = { crashFreePct: 99.5, sev1FreeDays: 14, unresolvedPaymentMismatches: 0,
  medianPaymentToFirstCodeMin: 10, supportInWindowPct: 95, auditCoveragePct: 100,
  injectionSuitePct: 100, restoreDrillMaxAgeDays: 30 };
export function exitScorecard(m = {}) {
  const checks = [
    ["crashFreePct", m.crashFreePct >= EXIT_THRESHOLDS.crashFreePct],
    ["sev1FreeDays", m.sev1FreeDays >= EXIT_THRESHOLDS.sev1FreeDays],
    ["unresolvedPaymentMismatches", m.unresolvedPaymentMismatches === 0],
    ["medianPaymentToFirstCodeMin", m.medianPaymentToFirstCodeMin <= EXIT_THRESHOLDS.medianPaymentToFirstCodeMin],
    ["supportInWindowPct", m.supportInWindowPct >= EXIT_THRESHOLDS.supportInWindowPct],
    ["auditCoveragePct", m.auditCoveragePct >= 100],
    ["injectionSuitePct", m.injectionSuitePct >= 100],
    ["restoreDrillMaxAgeDays", m.restoreDrillAgeDays <= EXIT_THRESHOLDS.restoreDrillMaxAgeDays],
  ].map(([name, pass]) => ({ name, pass: Boolean(pass), value: m[name === "restoreDrillMaxAgeDays" ? "restoreDrillAgeDays" : name] ?? null }));
  return { go: checks.every(c => c.pass), checks, failed: checks.filter(c => !c.pass).map(c => c.name) };
}

// Q13 north-star and activation
export function northStar(events = [], { now = Date.now() } = {}) {
  const weekAgo = now - 7 * DAY;
  const engaged = new Set(events.filter(e => e.paying && e.at >= weekAgo &&
    ["code_copied","converted","imported","asked"].includes(e.type)).map(e => e.userId));
  const activations = [];
  const paidAt = new Map(events.filter(e => e.type === "payment_verified").map(e => [e.userId, e.at]));
  for (const e of events) if (e.type === "code_copied" && paidAt.has(e.userId) && e.at >= paidAt.get(e.userId))
    activations.push((e.at - paidAt.get(e.userId)) / 60000);
  return { weeklyEngagedPayingSubscribers: engaged.size,
    medianActivationMinutes: median(activations),
    qualityMetric: "calibration: hit rate against stated confidence, then closing-line value" };
}

// Q14 harm by design
export function orderSlipsForDisplay(slips = []) {
  return [...slips].sort((a, b) => (a.variance ?? a.odds ?? 0) - (b.variance ?? b.odds ?? 0));
}
export function lotteryGate(slip = {}, { acknowledged = false } = {}) {
  const isLottery = slip.label === "Lottery" || (slip.odds ?? 0) >= 1000;
  if (!isLottery) return { show: true };
  return acknowledged ? { show: true } : { show: false,
    prompt: "I understand this is a lottery ticket. Most such tickets lose." };
}
export function selfExclude({ until, now = Date.now() } = {}) {
  const end = new Date(until).getTime();
  return { excludedUntil: new Date(end).toISOString(),
    canReverseEarly: false, supportCanReverse: false,
    active: end > now, note: "Cooling-off and self-exclusion cannot be reversed early, not even by support." };
}
export const sessionReminder = ({ minutesActive = 0, spendInfoNgn = null } = {}) =>
  minutesActive >= 60 ? { remind: true, message: `You have been here ${minutesActive} minutes. ` +
    (spendInfoNgn == null ? "We never see your stakes." : `Pass spend so far: ${spendInfoNgn} naira. We never see your stakes.`) }
  : { remind: false };

// Q15 missed-board credit, idempotent per board date and pass
export class MissedBoardCredit {
  constructor() { this.applied = new Set(); }
  apply({ boardDate, passes = [] }) {
    const credited = [], skipped = [];
    for (const p of passes) {
      const key = `${boardDate}:${p.id}`;
      if (!p.active) { skipped.push({ id: p.id, reason: "pass not active" }); continue; }
      if (this.applied.has(key)) { skipped.push({ id: p.id, reason: "already credited for this board date" }); continue; }
      this.applied.add(key);
      credited.push({ id: p.id, userId: p.userId, oldExpiry: p.expiresAt,
        newExpiry: new Date(new Date(p.expiresAt).getTime() + DAY).toISOString(),
        notify: `Board missed on ${boardDate}. We added one day to your pass. No action needed.` });
    }
    return { boardDate, credited, skipped };
  }
}

// Q16 continuity plan placeholder
export const CONTINUITY_PLAN = { status: PLACEHOLDER,
  deputy: PLACEHOLDER + ": Peter names a deputy with read access to runbooks and dashboards",
  breakGlassFolder: PLACEHOLDER + ": offline folder, location known to Peter and deputy only",
  passwordManagerEmergencyKit: PLACEHOLDER,
  ownerUnreachable72h: "Deputy keeps board and support running from runbooks, makes no money or legal decisions, tells users plainly if service pauses.",
  vendorAccountsOnCompanyEmail: PLACEHOLDER + ": after rebrand name and domain" };

// Q17 no affiliate income, never list
export const NEVER_LIST = ["bookmaker affiliate or referral income","bet placement","holding user funds",
  "odds comparison as primary feature","tipster marketplace","bookmaker credential custody"];
export function checkRevenueSource(source = "") {
  const s = String(source).toLowerCase();
  const bad = /affiliate|referral|bookmaker|commission from/.test(s);
  return { allowed: !bad && /subscription|pass/.test(s),
    reason: bad ? "affiliate and bookmaker income are on the never list" :
      /subscription|pass/.test(s) ? "subscription revenue" : "unknown source, Peter must approve against the never list" };
}

// Q18 basketball trigger
export function basketballTrigger({ clvPositiveScoredDays = 0, calibrationDays = 0 } = {}) {
  const ready = clvPositiveScoredDays >= 30;
  return { phase: "Phase 6 or later", footballOnlyAtLaunch: true, triggerMet: ready,
    trigger: "football closing-line value positive over 30 scored days, then a scoping brief for engine coverage, market taxonomy and calibration",
    progress: { clvPositiveScoredDays, calibrationDays } };
}

// Q19 free trial conversion preview: one attempt, per-leg report, no code minted
export class FreeTrialPreview {
  constructor() { this.usedBy = new Set(); this.leads = new Map(); }
  preview({ userId, legs = [] }) {
    if (this.usedBy.has(userId)) return { ok: false, reason: "free conversion preview already used, upgrade to convert" };
    this.usedBy.add(userId);
    return { ok: true, codeMinted: false, code: null,
      perLeg: legs.map(l => ({ leg: l.selection ?? l, status: l.available === false ? "unavailable at target book" : "available (preview)",
        oddsShown: l.odds ?? null })),
      note: "Preview only. No code is created on the free trial." };
  }
  captureLead(email) { // only lead capture, double opt-in placeholder
    const token = sha256(email + randomUUID()).slice(0, 16);
    this.leads.set(email, { confirmed: false, token });
    return { status: PLACEHOLDER, doubleOptIn: true, note: "Send confirmation email via Resend after domain exists. No separate waitlist." };
  }
  confirmLead(email, token) {
    const lead = this.leads.get(email);
    if (!lead || lead.token !== token) return { ok: false };
    lead.confirmed = true; return { ok: true };
  }
}

// Q20 pricing research and FX guard placeholders
export const PRICING_SURVEY = { status: PLACEHOLDER, sendOnDay: 5, foundingPricesLocked: true,
  questions: ["Which pass did you buy, and why that one?",
    "What nearly stopped you paying?",
    "What price would feel too high for this pass?",
    "What one thing would make you renew?"],
  interviews: PLACEHOLDER + ": five-minute consented interviews with beta users" };
export function fxGuard({ baselineNgnPerUsd, currentNgnPerUsd, costUsdPerPaidUser, revenueNgnPerPaidUser } = {}) {
  const movePct = baselineNgnPerUsd ? Math.abs(currentNgnPerUsd - baselineNgnPerUsd) / baselineNgnPerUsd * 100 : null;
  return { movePct, reviewPrices: movePct != null && movePct >= 10,
    quarterlyReview: true,
    costPerPaidUser: { usd: costUsdPerPaidUser ?? null,
      ngn: costUsdPerPaidUser != null && currentNgnPerUsd ? costUsdPerPaidUser * currentNgnPerUsd : null,
      revenueNgn: revenueNgnPerPaidUser ?? null } };
}

// Q21 moat register, no competitor allegations
export const MOAT = [
  { name: "public tamper-evident track record", proof: "Q10 ledger fingerprints published before kickoff" },
  { name: "conversion breadth and health", proof: "per-direction outcome and latency, shown in aggregate" },
  { name: "local payment rails", proof: "naira passes, billing policy page, clear refund policy" },
  { name: "honest UX", proof: "claims gate Q09, harm design Q14, human-in-loop support in beta" },
];
export function checkPositioningCopy(text = "") {
  const t = String(text).toLowerCase();
  const allegation = /scam|fraud|steal|cheat/.test(t) && /competitor|they|other/.test(t);
  return { allowed: !allegation, reason: allegation ?
    "never publish allegations about a competitor; claim the honesty lane with receipts" : "ok" };
}
export const strengthensMoat = (feature = "") =>
  MOAT.some(m => feature.toLowerCase().split(/\W+/).some(w => w.length > 4 && m.name.includes(w)))
    ? { keep: true } : { keep: false, note: "cut candidate unless it strengthens a named moat or a beta promise" };

export const Q_COVERAGE = {
  Q03: "built: SpendEnvelope with vendor caps, beta cap, alerts; virtual cards placeholder",
  Q04: "built policy gate; paid tier wiring placeholder, terms verify gated",
  Q05: "built redaction; fallback wiring placeholder per Peter decision",
  Q06: "built: template-first router with route log",
  Q07: "built health check; live backup and restore proof gated",
  Q08: "placeholder checklist; Peter enrols keys",
  Q09: "built: claims and proof gate",
  Q10: "built: hash-chain ledger, fingerprint then score, tamper check",
  Q11: "built: beta cut list data and lookup",
  Q12: "built: exit scorecard evaluator",
  Q13: "built: north-star and activation from events",
  Q14: "built: variance order, lottery gate, self-exclude, reminders",
  Q15: "built: idempotent plus-one-day credit with notify text",
  Q16: "placeholder plan; deputy and break-glass gated on Peter",
  Q17: "built: never list and revenue source check",
  Q18: "built: basketball trigger evaluator, football only at launch",
  Q19: "built: one free preview, no code minted; double opt-in placeholder",
  Q20: "placeholder survey plus built FX guard and cost per paid user",
  Q21: "built: moat register, positioning check, cut-candidate test",
};
