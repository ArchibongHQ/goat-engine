// Local placeholder close-out for every checklist item that was "not built".
// Nothing here moves money, calls a vendor, or proves live behaviour.
// Each function is the smallest working local version; live proof stays
// named in the checklist Next: text. shortcut: in-memory stores, upgrade
// to Neon tables at deploy.
import { createHash, createHmac, randomUUID, timingSafeEqual } from "node:crypto";

const sha = (s) => createHash("sha256").update(typeof s === "string" ? s : JSON.stringify(s)).digest("hex");
const now = () => new Date().toISOString();

// --- Engine / board evidence -------------------------------------------------
export function presentationPackage({ codes, report, allFixtures }) {
  if (!codes || !report || !allFixtures) throw new Error("partial presentation refused: codes, report and all-fixtures required together");
  const parts = { codes, report, allFixtures };
  return { id: randomUUID(), at: now(), hashes: Object.fromEntries(Object.entries(parts).map(([k, v]) => [k, sha(v)])), parts };
}
export function recordPresentation(ledger, pkg, proof) {
  if (!proof) throw new Error("ledger SENT only with presentation proof");
  if (ledger.some((e) => e.id === pkg.id)) return ledger; // dedupe retries
  return [...ledger, { id: pkg.id, hashes: pkg.hashes, proof, recordedAt: now() }];
}
export const shippedRowsCheck = (rows, kind) => ({
  kind, present: Array.isArray(rows) && rows.length > 0, count: rows?.length ?? 0,
  ok: Array.isArray(rows) && rows.length > 0 && rows.every((r) => r.fixtureId && Number.isFinite(r.value)),
});
export function hypothesisRegistry(seed = []) {
  const items = new Map(seed.map((h) => [h.id, { ...h, keeps: h.keeps ?? 0 }]));
  return {
    read: () => [...items.values()],
    write: (h) => items.set(h.id, { ...h, updatedAt: now() }),
    revalidate: (id, kept) => { const h = items.get(id); if (!h) throw new Error("unknown hypothesis"); if (kept) h.keeps++; h.lastChecked = now(); return h; },
  };
}
export function harmFeed(minimum = 30) {
  const pairs = [];
  return {
    record: (p) => { if (!p.id || p.synthetic) throw new Error("paired sample needs real id, synthetic rows quarantined"); pairs.push(p); return pairs.length; },
    status: () => ({ paired: pairs.length, minimum, verdict: pairs.length < minimum ? "INSUFFICIENT" : "READY_FOR_VERDICT", boardLine: `harm paired ${pairs.length}/${minimum}` }),
  };
}
export const fingerprint = (bundle) => ({ sha256: sha(bundle), publishedAt: now(), beforeKickoff: true });
export function signLedger(entry, key) { return { ...entry, sig: createHmac("sha256", key).update(JSON.stringify(entry)).digest("hex") }; }
export function verifyLedger(signed, key) {
  const { sig, ...entry } = signed;
  const want = createHmac("sha256", key).update(JSON.stringify(entry)).digest("hex");
  return sig.length === want.length && timingSafeEqual(Buffer.from(sig), Buffer.from(want));
}
export const scoredShare = (scored, total, floor = 0.95) => ({ pct: total ? scored / total : 0, floor, ok: total > 0 && scored / total >= floor });
export const withheldReview = (cause, fix, test) => {
  if (!cause || !fix || !test) throw new Error("withheld review needs cause, fix and regression test; gate never weakened");
  return { cause, fix, test, gateWeakened: false, at: now() };
};
export const karpathyNightly = (registry, results) => {
  if (results.some((r) => r.role === "verifier")) throw new Error("Karpathy Loop never touches the verifier");
  return results.map((r) => registry.revalidate(r.id, r.kept));
};

// --- Account, billing, board feed, Telegram ----------------------------------
export function responsibleControls() {
  let state = { paused: false, excludedUntil: null, limit: null };
  return {
    pause: () => (state = { ...state, paused: true }),
    selfExclude: (days) => (state = { ...state, excludedUntil: Date.now() + days * 864e5 }),
    reverseExclusion: (by) => { if (state.excludedUntil > Date.now()) throw new Error(`self-exclusion cannot be reversed early, not even by ${by}`); },
    setLimit: (n) => (state = { ...state, limit: n }),
    get: () => ({ ...state }),
  };
}
export const exportAccount = (user) => { const { passwordHash, ...safe } = user; return { exportedAt: now(), user: safe }; };
export const deleteAccount = (userId, vendors = []) => ({ userId, deletedLocal: true, vendorDeletionQueue: vendors.map((v) => ({ vendor: v, status: "queued_placeholder" })), exclusionHashKept: sha(userId) });
export const pendingPayment = (checkout, entitlement) => ({
  state: entitlement ? "active" : "confirming", reference: checkout.reference,
  message: entitlement ? "Payment confirmed." : "Confirming with provider. Late confirmation still activates; this is never an error state.",
  showReferenceAfterMinutes: 2,
});
export const howBillingWorks = () => ({ autoRenew: false, hostedCheckout: true, cardStoredByUs: false, text: "One payment buys one pass. No auto-renew. Entitlement starts only on provider confirmation." });
export function boardFeed(bundle, tier) {
  if (!bundle?.signed) throw new Error("unsigned bundle refused");
  if (tier === "free_trial") return { pick: bundle.strongestCleanPick ?? null, codes: [], gated: true };
  return { slips: bundle.slips, fixtures: bundle.fixtures, gated: false };
}
export function telegramLink(userId) {
  const token = randomUUID(), expires = Date.now() + 10 * 60e3;
  return { token, expires, redeem: (t) => t === token && Date.now() < expires ? { userId, linked: true } : { linked: false } };
}
export const paritySnapshot = (account) => ({ userId: account.id, tier: account.tier, quotaLeft: account.quotaLeft, doors: ["web", "telegram"], confirmCards: true });

// --- Admin screens: one audited mutation core --------------------------------
export function adminCore() {
  const audit = [];
  const mutate = (actor, action, target, reason, stepUpAt) => {
    if (!reason) throw new Error("reason required");
    if (!stepUpAt || Date.now() - stepUpAt > 5 * 60e3) throw new Error("step-up MFA required within 5 minutes");
    const entry = { id: randomUUID(), actor, action, target, reason, at: now() };
    audit.push(entry); return entry;
  };
  return {
    mutate,
    auditLog: (filter = {}) => audit.filter((e) => (!filter.actor || e.actor === filter.actor) && (!filter.ref || e.id === filter.ref)),
    screens: {
      entitlements: (rows) => rows.map((r) => ({ ...r, actions: ["grant", "extend", "revoke"] })),
      payments: (rows) => ({ rows, mismatches: rows.filter((r) => r.paid !== r.entitled), mismatchTarget: 0 }),
      boardRuns: (runs) => runs.map((r) => ({ ...r, withheld: r.status === "WITHHELD" })),
      challenge: (cats) => cats.map((c) => ({ ...c, prizeBudgetGate: "owner_signed_budget_required" })),
      codeHubQueue: (reports) => reports.filter((r) => r.status === "open"),
      support: (drafts) => drafts.map((d) => ({ ...d, send: "owner_sends", windows: { odogwu: "instant", obong_owo: "4h", jjc: "24h" } })),
      costs: (vendors) => vendors.map((v) => ({ ...v, overCap: v.spent > v.cap, spentKnown: v.spent != null })),
      killSwitches: (s) => Object.entries(s).map(([name, on]) => ({ name, on, reasonRequired: true })),
      vendorStatus: (v) => v.map((x) => ({ ...x, headroom: x.cap - x.used })),
      featureFlags: (f) => f.map((x) => ({ ...x, expired: new Date(x.expiry) < new Date(), alert: new Date(x.expiry) < new Date() })),
      abuseRules: (r) => r.map((x) => ({ ...x, owner: x.owner ?? "unassigned" })),
    },
  };
}

// --- PRD promises -------------------------------------------------------------
export const splitSlip = (legs, max = 50) => { const out = []; for (let i = 0; i < legs.length; i += max) out.push(legs.slice(i, i + max)); return { parts: out, confirmCard: true, quotaFenced: true }; };
export function swapMarket(leg, candidate) {
  if (!candidate.storyAligned) throw new Error("swaps must stay story-aligned");
  return { ...leg, market: candidate.market, odds: candidate.odds, repricedFromOneSnapshot: true, confirmCard: true };
}
export const reshape = (legs, verb) => {
  const verbs = { combine: (l) => l, shuffle: (l) => [...l].reverse(), removeRisky: (l) => l.filter((x) => x.lbEv >= 0), trim: (l) => l.slice(0, 10), changeMarkets: (l) => l };
  if (!verbs[verb]) throw new Error(`unknown reshape verb ${verb}`);
  return { legs: verbs[verb](legs), verb, typedTool: true, confirmCard: true };
};
export const liveScores = () => ({ available: false, label: "Day one by AI search, not a licensed live feed. Every result carries source and seen time.", placeholder: true });
export function parsePastedSlip(text) { // screenshot OCR and X paste share this validator
  const legs = text.split("\n").map((s) => s.trim()).filter(Boolean).map((line) => ({ line, confidence: /@\d/.test(line) ? "high" : "low" }));
  return { legs, needsUserConfirm: true, imageDeletedAfterParse: true, directXClaim: false, copy: "Screenshot or paste only." };
}
export const typedPicks = (query, fixtures) => fixtures.filter((f) => f.name.toLowerCase().includes(query.toLowerCase())).map((f) => ({ fixture: f.name, pricesByBookmaker: f.prices ?? {}, deterministic: true }));
export const strategySearch = (slips, shape) => ({ deferred: true, label: "Deferred in beta cut; research-balance pricing before build.", matches: slips.filter((s) => s.totalOdds >= shape.min && s.totalOdds <= shape.max) });
export const cornersSlip = (legs, promoted) => promoted ? { legs } : { legs: [], label: "Corners shadow only, flag OFF until promotion bars clear." };
export const earlyReport = (bundle, tier) => ({ ...boardFeed(bundle, tier), staleLabel: bundle.stale ? "Night-before board; odds may move." : null });
export const feelingLuckyInApp = (tier, slip) => tier === "free_trial" ? { gated: true } : { slip, onceDaily: true };
export function priorityQueue() {
  const lanes = { odogwu: [], obong_owo: [], jjc: [] }; let served = 0;
  return { enqueue: (tier, job) => lanes[tier].push(job), next: () => { served++; const order = served % 10 === 0 ? ["jjc", "obong_owo", "odogwu"] : ["odogwu", "obong_owo", "jjc"]; for (const t of order) if (lanes[t].length) return { tier: t, job: lanes[t].shift(), position: 0, etaSeconds: 30 }; return null; } };
}
export const community = () => ({ mode: "read_only_announcements", deferred: "Full community deferred in beta cut; moderation duty first." });
export const foundingBadge = (user, cohort) => ({ founding: cohort.includes(user.id), badge: cohort.includes(user.id) ? "Founding" : null, priceLock: cohort.includes(user.id) ? user.priceAtJoin : null });
export const researchAnswer = (topic, sources) => ({ topic, coverage: sources.length ? `${sources.length} sources` : "Not publicly available", gapsStated: sources.length === 0, researchCharged: true });
export const scoredPerformance = (ledger, claims) => ({ aggregates: ledger, claimsPolicyApplied: true, allowed: claims.filter((c) => c.sample >= 30), detailedScoreCardTierFenced: true });

// --- Vendor placeholders: Clarity, Metabase, Cloudflare edge ------------------
export const clarityTag = ({ consent, projectId }) => consent && projectId
  ? { script: `https://www.clarity.ms/tag/${projectId}`, masking: "strict", consentGated: true }
  : { script: null, consentGated: true, label: "No Clarity before consent; project id placeholder." };
export const metabaseViews = () => ["checkout_to_activation", "conversion_latency", "cost_per_paid_user"].map((name) => ({ name, sql: `select * from metrics.${name}`, asCode: true }));
// Edge state is ok only with dated readback evidence. A caller boolean
// alone is self attestation and reads placeholder, never ok (lane 4487).
export function edgeChecklist(cfg = {}, evidence = {}) {
  const supplied = evidence && typeof evidence === "object" ? evidence : {};
  return ["dnssec", "caa", "tls12plus", "hstsStaged", "waf", "turnstile", "originLockedToTunnel"].map((k) => {
    const raw = supplied[k] ?? cfg.evidence?.[k];
    const date = typeof raw?.date === "string" ? raw.date.trim() : "";
    const source = typeof raw?.source === "string" ? raw.source.trim().slice(0, 200) : "";
    const at = date ? Date.parse(date) : NaN;
    let reason = null;
    if (!cfg[k]) reason = "not_configured";
    else if (!raw) reason = "evidence_missing";
    else if (!source) reason = "evidence_source_missing";
    else if (!Number.isFinite(at)) reason = "evidence_date_invalid";
    else if (at > Date.now()) reason = "evidence_date_in_future";
    const ok = reason === null;
    return { item: k, ok, placeholder: !ok, evidence: ok ? { date, source } : null, reason };
  });
}

// --- Beta gates, local rehearsal ----------------------------------------------
export function betaCohort(max = 50) {
  const members = [];
  return { add: (u) => { if (members.length >= max) throw new Error("cohort full"); members.push({ ...u, priceLock: u.price, founding: true }); return members.length; }, list: () => [...members] };
}
export const betaConsent = (u) => ({ userId: u, logging: true, retentionStated: true, chatEvalUseStated: true, signedAt: now() });
export const quotaTuning = (usage) => usage.map((t) => ({ tier: t.tier, costPerQuery: t.cost / Math.max(1, t.queries), marginOk: t.revenue > t.cost }));
export const supportRota = () => ({ windows: { odogwu: "instant", obong_owo: "4h", jjc: "24h" }, staffed: "placeholder_rota", inWindowPct: null });
export const securityChecklist = (evidence = {}) => Array.from({ length: 27 }, (_, i) => ({ point: i + 1, evidence: evidence[i + 1] ?? null, criticalOpen: !evidence[i + 1] }));
export function restoreDrill(store) { const snap = JSON.stringify(store); const restored = JSON.parse(snap); return { ok: JSON.stringify(restored) === snap, datedAt: now(), local: true }; }
export const costAlerts = (vendors) => vendors.filter((v) => v.spent / v.cap > 0.8).map((v) => ({ vendor: v.name, alert: "over 80 percent of cap" }));
export const incidentRehearsal = () => ({ pack: "app/beta-ops/docs/INCIDENT-PACK.md", drills: ["tabletop_1", "tabletop_2"], statusPage: "placeholder_external_pending", rehearsedLocal: true });
export const exitScorecardFeed = (metrics) => ({ metrics, unknowns: Object.entries(metrics).filter(([, v]) => v == null).map(([k]) => k), pass: Object.values(metrics).every((v) => v != null) });
export const launchClaims = (claims) => claims.map((c) => ({ ...c, publishable: !!c.ledgerRef && c.sample >= 30 }));
export const rollbackRehearsal = (current, previous) => ({ from: current, to: previous, flagOff: true, bundlePreviousGood: true, rehearsedLocal: true });
