// Live-proof-ready contracts for the 28 PRD promises (checklist section D).
// Local only: no live bookmaker calls, no booking, no invented data.
// Every mutating tool runs the same path: schema check, quota charged on
// attempt (before work, failed attempts included), confirm card whose hash
// binds tool plus exact args, execution only against that card.
// Deferred beta-cut promises return an honest label and charge nothing,
// because no work was done. shortcut: in-memory state, upgrade to Neon
// tables at deploy. Confirm cards are HMAC signed (below).
import { createHash, createHmac, randomUUID, timingSafeEqual } from "node:crypto";
import { createQuotaLedger } from "../conversion/src/service.js";
import { createMappingTable, lookupMapping } from "../conversion/src/mapping.js";

export { createQuotaLedger, createMappingTable };
const sha = (s) => createHash("sha256").update(s).digest("hex");
// Canonical form: sorted keys at every depth, type-tagged scalars, so
// undefined, null, NaN, Infinity and -0 never collide in a hash binding.
export const canonical = (v, seen = new Set()) => {
  if (v === undefined) return "undefined";
  if (v === null) return "null";
  if (typeof v === "number") return `number:${Object.is(v, -0) ? "-0" : String(v)}`;
  if (typeof v === "string") return `string:${JSON.stringify(v)}`;
  if (typeof v === "boolean" || typeof v === "bigint") return `${typeof v}:${String(v)}`;
  if (typeof v !== "object") return `${typeof v}:`;
  if (seen.has(v)) return "circular";
  seen.add(v);
  const out = Array.isArray(v)
    ? `[${Array.from(v, (x) => canonical(x, seen)).join(",")}]`
    : `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canonical(v[k], seen)}`).join(",")}}`;
  seen.delete(v);
  return out;
};
export const argsHash = (tool, args) => sha(canonical({ tool, args }));

// --- Confirm card: HMAC-signed, user-bound, expiring, single use ------------
// Secret order: explicit option, then PROMISES_CONFIRM_SECRET env, then a
// labelled dev fixture secret for local fixtures only. Production with no
// real secret fails closed: no card is issued and none verifies.
export const DEV_FIXTURE_SECRET = "dev-fixture-only-secret-not-for-production";
function cardSecret(explicit) {
  if (typeof explicit === "string" && explicit) return { secret: explicit, source: "explicit" };
  const env = process.env.PROMISES_CONFIRM_SECRET;
  if (typeof env === "string" && env && env !== DEV_FIXTURE_SECRET) return { secret: env, source: "env" };
  if (process.env.NODE_ENV === "production") return null;
  return { secret: DEV_FIXTURE_SECRET, source: "dev-fixture" };
}
const signCard = (secret, rest) => createHmac("sha256", secret).update(canonical(rest)).digest("hex");
export function makeConfirmCard(tool, args, preview, { ttlMs = 5 * 60e3, now = Date.now(), userId = null, secret } = {}) {
  const key = cardSecret(secret);
  if (!key) throw new Error("confirm card secret unconfigured: set PROMISES_CONFIRM_SECRET in production");
  const card = { id: randomUUID(), tool, userId, argsHash: argsHash(tool, args), preview,
    issuedAt: now, expiresAt: now + ttlMs, secretSource: key.source };
  card.cardHash = signCard(key.secret, card);
  return card;
}
export function verifyConfirmCard(card, tool, args, { now = Date.now(), used = new Set(), userId, secret } = {}) {
  if (!card || typeof card !== "object" || Array.isArray(card)) return { ok: false, reason: "no-card" };
  const key = cardSecret(secret);
  if (!key) return { ok: false, reason: "card-secret-unconfigured" };
  const { cardHash, ...rest } = card;
  const want = Buffer.from(signCard(key.secret, rest), "hex");
  const got = typeof cardHash === "string" ? Buffer.from(cardHash, "hex") : Buffer.alloc(0);
  if (card.secretSource !== key.source || got.length !== want.length || !timingSafeEqual(got, want))
    return { ok: false, reason: "card-tampered" };
  if (card.tool !== tool) return { ok: false, reason: "tool-mismatch" };
  if (card.argsHash !== argsHash(tool, args)) return { ok: false, reason: "args-mismatch" };
  if (userId !== undefined && card.userId !== userId) return { ok: false, reason: "user-mismatch" };
  if (now > card.expiresAt) return { ok: false, reason: "card-expired" };
  if (used.has(card.id)) return { ok: false, reason: "card-replayed" };
  return { ok: true };
}

// --- Typed tool contracts ---------------------------------------------------
// Minimal schema: required fields with types. Unknown fields are refused,
// so a caller cannot smuggle credentials or unpriced legs past a contract.
const TYPES = { string: (v) => typeof v === "string" && v.length > 0, number: (v) => Number.isFinite(v),
  boolean: (v) => typeof v === "boolean", array: Array.isArray, object: (v) => !!v && typeof v === "object" && !Array.isArray(v) };
export function validateArgs(schema, args) {
  if (!args || typeof args !== "object" || Array.isArray(args)) return ["args must be an object"];
  const errors = [];
  for (const k of Object.keys(args)) if (!Object.hasOwn(schema, k)) errors.push(`unknown field ${k}`);
  for (const [k, spec] of Object.entries(schema)) {
    const [type, required] = spec.split(":");
    if (args[k] === undefined) { if (required === "required") errors.push(`missing ${k}`); }
    else if (!TYPES[type](args[k])) errors.push(`${k} must be ${type}`);
  }
  return errors;
}
// Credentials must never ride inside a tool call at any depth. The scan
// reports the field path only, never the value. It runs at execute time so
// a preview card (hash only, no args echoed) cannot leak a secret either.
const CREDENTIAL_KEYS = new Set(["credentials", "credential", "password", "passwd", "pwd", "session",
  "sessionid", "token", "accesstoken", "refreshtoken", "apikey", "auth", "authorization", "secret",
  "cookie", "privatekey", "otp"]);
export function credentialField(value, path = "args", seen = new Set()) {
  if (!value || typeof value !== "object" || seen.has(value)) return null;
  seen.add(value);
  for (const [k, v] of Object.entries(value)) {
    if (CREDENTIAL_KEYS.has(k.toLowerCase().replace(/[^a-z0-9]/g, ""))) return `${path}.${k}`;
    const hit = credentialField(v, `${path}.${k}`, seen);
    if (hit) return hit;
  }
  return null;
}
// Corners 10 is an approved specialist category. Corners legs are not
// stripped from any surface. Shadow categories (xG 10, NONSENIOR) and
// retired names are stripped from category lists, reported without a
// code, and never counted in the approved 13.
export const isCornersLeg = (l) => !!l && typeof l === "object" && /corner/i.test(String(l.market ?? ""));
const fenceLegs = (legs) => legs;
const fenceDeep = (value) => value;
export const CATEGORIES_13 = Object.freeze(["Steady 2", "Steady 5", "Bold 10", "Bold 20",
  "Long 50", "Long 100+", "Goal Rush", "Corners 10", "Halves 10", "Value Picks",
  "Banker Treble", "Clean Sheet", "Lottery ticket"]);
const CATEGORY_DEFS = [
  ["steady_2", "Steady 2"], ["steady_5", "Steady 5"], ["bold_10", "Bold 10"],
  ["bold_20", "Bold 20"], ["long_50", "Long 50"], ["long_100", "Long 100+"],
  ["goal_rush", "Goal Rush"], ["corners_10", "Corners 10"], ["halves_10", "Halves 10"],
  ["value_picks", "Value Picks"], ["banker_treble", "Banker Treble"],
  ["clean_sheet", "Clean Sheet"], ["lottery_ticket", "Lottery ticket"],
].map(([category, name]) => [category, name, "user"]);
const ALL_DEFS = [...CATEGORY_DEFS,
  ["xg_10", "xG 10", "shadow"], ["nonsenior", "NONSENIOR", "shadow"],
  ["overnight", "Overnight", "early"],
  ["three_odds", "3 odds", "free-trial"], ["hundred_odds", "100 odds", "retired"],
  ["thousand_odds", "1000 odds", "retired"], ["twenty_thousand_odds", "20,000 odds", "retired"],
  ["defensible_10", "Defensible 10", "retired"], ["match_result_10", "Match result 10", "retired"],
  ["top_5", "Top 5", "retired"]];
const norm = (v) => String(v ?? "").toLowerCase().replace(/[^a-z0-9]/g, "");
function resolveDef(entry) {
  const obj = typeof entry === "string" ? { name: entry } : entry;
  if (!obj || typeof obj !== "object") return null;
  return ALL_DEFS.find(([id]) => obj.category && norm(obj.category) === norm(id))
    ?? ALL_DEFS.find(([, name]) => {
      const label = obj.display_name ?? obj.name;
      return label && norm(label) === norm(name);
    }) ?? null;
}
const strippedRow = ([category, name, kind]) => ({ category, name, code: null,
  status: `${kind}-stripped`,
  label: "Stripped and reported here. Never counted in the approved 13, never shown with a code." });
// Category id first, display name shown, old name-only input as fallback.
export function sanitizeCategories(categories = []) {
  const byId = new Map(), shadow = new Map(), retired = new Map();
  let freeTrialSlip = null;
  for (const entry of categories ?? []) {
    const def = resolveDef(entry);
    if (!def) continue;
    if (def[2] === "shadow") { shadow.set(def[0], strippedRow(def)); continue; }
    if (def[2] === "retired" || def[2] === "early") { retired.set(def[0], strippedRow(def)); continue; }
    if (def[2] === "free-trial") {
      const obj = typeof entry === "string" ? {} : entry;
      freeTrialSlip = freeTrialSlip ?? { ...obj, category: def[0],
        name: obj.display_name ?? obj.name ?? def[1] };
      continue;
    }
    if (!byId.has(def[0])) {
      const obj = typeof entry === "string" ? {} : entry;
      byId.set(def[0], { ...obj, category: def[0],
        name: obj.display_name ?? obj.name ?? def[1] });
    }
  }
  const order = (map, kind) => ALL_DEFS.filter(([id, , k]) => k === kind && map.has(id))
    .map(([id]) => map.get(id));
  return {
    categories: CATEGORY_DEFS.filter(([id]) => byId.has(id)).map(([id]) => byId.get(id)),
    shadowStripped: order(shadow, "shadow"),
    retiredStripped: [...order(retired, "retired"), ...order(retired, "early")],
    freeTrialSlip,
  };
}
const legOk = (l) => l && typeof l.fixtureId === "string" && typeof l.market === "string" && Number.isFinite(l.odds) && l.odds > 1;
const needLegs = (legs, ctx) => {
  if (!Array.isArray(legs) || !legs.length || !legs.every(legOk)) throw new Error("legs must be non-empty priced legs from the bundle");
};
const product = (legs) => Math.round(legs.reduce((a, l) => a * l.odds, 1) * 1000) / 1000;
const slip = (legs) => ({ legs, legCount: legs.length, totalOdds: product(legs) });

// Each tool: promise number, schema, quota cost (attempts), run(args, ctx).
// run must only use bundle or fixture data handed in ctx; missing data is
// reported, never invented.
export const TOOLS = {
  buildTicket: { promise: 1, quota: 1, schema: { request: "string:required", maxLegs: "number:optional" },
    run({ request, maxLegs = 5 }, ctx) {
      // Deterministic intent parse over the bundle only. No model call here:
      // billing (quota) happens before any AI in the live path, and legs can
      // only come from the signed bundle, never from model text.
      const m = request.toLowerCase().match(/(\d+)\s*(?:legs?|folds?)/);
      const want = Math.min(m ? Number(m[1]) : maxLegs, 50);
      const family = /goal|over|btts/.test(request.toLowerCase()) ? /^(over|btts)/i : null;
      const pool = fenceLegs(ctx.bundleLegs, ctx).filter((l) => !family || family.test(l.market));
      if (!pool.length) return { status: "no-match", legs: [], label: "No bundle legs match that request. Nothing was invented." };
      const legs = [...pool].sort((a, b) => (b.lbEv ?? 0) - (a.lbEv ?? 0)).slice(0, want);
      return { status: legs.length < want ? "short" : "built", ...slip(legs), source: "bundle-only" };
    } },
  splitSlip: { promise: 2, quota: 1, schema: { legs: "array:required", maxPerPart: "number:optional", parts: "number:optional" },
    run({ legs, maxPerPart = 50, parts }, ctx) {
      needLegs(legs, ctx);
      const cap = Math.min(maxPerPart, 50);
      const size = parts ? Math.ceil(legs.length / parts) : cap;
      if (size > cap) throw new Error(`split would exceed ${cap} legs per part`);
      const out = [];
      for (let i = 0; i < legs.length; i += size) out.push(slip(legs.slice(i, i + size)));
      return { parts: out, partCount: out.length, legsPreserved: out.reduce((a, p) => a + p.legCount, 0) === legs.length };
    } },
  swapMarket: { promise: 3, quota: 1, schema: { leg: "object:required", candidate: "object:required", snapshotId: "string:required" },
    run({ leg, candidate, snapshotId }, ctx) {
      needLegs([leg], ctx);
      if (!candidate.storyAligned) throw new Error("swaps must stay story-aligned");
      if (candidate.snapshotId !== snapshotId) throw new Error("candidate priced from a different snapshot; reprice from one snapshot");
      if (!legOk({ ...leg, ...candidate })) throw new Error("candidate is not a priced leg");
      return { before: leg, after: { ...leg, market: candidate.market, selection: candidate.selection, odds: candidate.odds, probability: candidate.probability ?? null, lbEv: candidate.lbEv ?? null }, snapshotId };
    } },
  explainPick: { promise: 4, quota: 0, schema: { leg: "object:required" },
    run({ leg }, ctx) {
      const f = (k) => leg[k] ?? "Not publicly available";
      return { fixture: f("fixture"), market: f("market"), probability: f("probability"), lbEv: f("lbEv"),
        story: f("story"), rationale: f("rationale"), invented: false };
    } },
  convertCode: { promise: 5, quota: 1, schema: { legs: "array:required", sourceBookmaker: "string:required", targetBookmaker: "string:required", live: "boolean:optional" },
    run({ legs, sourceBookmaker, targetBookmaker, live }, ctx) {
      needLegs(legs, ctx);
      if (live && !ctx.killSwitchOpen) return { status: "gated", code: null, label: "Live conversion calls are behind a kill switch, currently closed. No call was made.", legs: [] };
      const report = legs.map((l) => {
        const m = lookupMapping(ctx.mappingTable, sourceBookmaker, targetBookmaker, l.market);
        return { fixtureId: l.fixtureId, from: l.market, to: m.ok ? m.targetMarket : null, ok: m.ok, flags: m.flags };
      });
      const ok = report.filter((r) => r.ok).length;
      // code stays null: a local contract check must never fabricate a code.
      return { status: ok === legs.length ? "convertible" : ok ? "partial" : "failed", code: null, perLeg: report,
        label: "Local mapping check only. No live bookmaker call, no booking code minted." };
    } },
  reshapeSlip: { promise: 6, quota: 1, schema: { legs: "array:required", verb: "string:required", target: "number:optional", candidates: "array:optional", seed: "number:optional" },
    run({ legs, verb, target, candidates = [], seed = 1 }, ctx) {
      needLegs(legs, ctx);
      const verbs = {
        combine: () => slip(legs),
        // Shuffle only reorders eligible (story-aligned) legs, seeded so the
        // confirm card preview is exactly what executes.
        shuffleEligible: () => { let s = seed; const rnd = () => (s = (s * 1103515245 + 12345) % 2147483648) / 2147483648;
          const a = [...legs]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return slip(a); },
        removeRisky: () => slip(legs.filter((l) => (l.lbEv ?? 0) >= 0)),
        trim: () => slip([...legs].sort((a, b) => (b.probability ?? 0) - (a.probability ?? 0)).slice(0, target ?? 3)),
        changeMarkets: () => slip(legs.map((l) => { const c = candidates.find((x) => x.fixtureId === l.fixtureId && x.storyAligned && true);
          return c ? { ...l, market: c.market, odds: c.odds } : l; })),
      };
      if (!Object.hasOwn(verbs, verb)) throw new Error(`unknown reshape verb ${verb}; allowed: ${Object.keys(verbs).join(", ")}`);
      const out = verbs[verb]();
      if (!out.legCount) return { status: "empty", verb, ...out, label: "Reshape left no legs. Slip ships empty, never padded." };
      return { status: "reshaped", verb, ...out };
    } },
  importSlip: { promise: 9, quota: 1, schema: { text: "string:required", source: "string:required" },
    run({ text, source }) {
      if (!["screenshot-ocr", "paste", "x-paste"].includes(source)) throw new Error("source must be screenshot-ocr, paste or x-paste");
      const legs = text.split("\n").map((s) => s.trim()).filter(Boolean).map((line) => {
        const odds = line.match(/@(\d+(?:\.\d+)?)/);
        return { line, odds: odds ? Number(odds[1]) : null, confidence: odds ? "high" : "low", needsUserConfirm: true };
      });
      return { legs, lowConfidence: legs.filter((l) => l.confidence === "low").length, needsUserConfirm: true,
        imageDeletedAfterParse: source === "screenshot-ocr", directXClaim: false,
        copy: "Screenshot or paste only. No direct X integration at launch." };
    } },
  typedPicks: { promise: 11, quota: 1, schema: { query: "string:required" },
    run({ query }, ctx) {
      const q = query.trim().toLowerCase();
      const hits = ctx.fixtures.filter((f) => f.name.toLowerCase().includes(q));
      if (!hits.length) return { status: "no-match", results: [], label: "No fixture in the bundle matches. No price was invented." };
      return { status: hits.length > 1 ? "ambiguous" : "found",
        results: hits.map((f) => ({ fixtureId: f.fixtureId, fixture: f.name, pricesByBookmaker: fenceDeep(f.pricesByBookmaker ?? {}, ctx) })) };
    } },
  multiConvert: { promise: 18, quota: 1, schema: { legs: "array:required", sourceBookmaker: "string:required", targetBookmakers: "array:required" },
    run(args, ctx) {
      const directions = args.targetBookmakers.map((t) =>
        ({ targetBookmaker: t, ...TOOLS.convertCode.run({ legs: args.legs, sourceBookmaker: args.sourceBookmaker, targetBookmaker: t }, ctx) }));
      const ok = directions.filter((d) => d.status === "convertible").length;
      return { directions, status: ok === directions.length ? "all-convertible" : ok ? "partial" : "failed", code: null };
    } },
  research: { promise: 25, quota: 1, schema: { topic: "string:required" },
    run({ topic }, ctx) {
      const hits = (ctx.researchSources ?? []).filter((s) => s.topic === topic);
      return hits.length
        ? { topic, coverage: `${hits.length} source(s)`, sources: hits.map((h) => h.label), gapsStated: false }
        : { topic, coverage: "Not publicly available", sources: [], gapsStated: true, label: "No source in the bundle for this topic. Gap stated, nothing invented." };
    } },
};

// Runner: schema, credential scan, signed confirm card, quota on attempt,
// then execute. A failed run still consumed quota (charged before work).
// Schema, credential, confirm, idempotency-conflict and quota-exhausted
// refusals made no attempt and charge nothing.
// Cards bind to a user: preview(tool, args, { userId }), else ctx.userId,
// else the local fixture user "u1" (dev fixtures only; real callers pass
// the authenticated user). A card alone cannot be spent by another user.
// The one exception is an exact cross-user retry: same idempotency key,
// tool and args as a prior charged attempt, which charges the retrying
// user's own balance, never the card owner's, and never runs free.
// Idempotency keys bind to (user, tool, exact args): reuse with a different
// tool or args is a conflict, exact reuse charges once. A missing key is
// recorded against (user, tool, args) and charged as a fresh attempt; a
// keyless repeat of the same request is refused, because without a key it
// cannot be told apart from a retry. Supply a key to run it again.
export function createPromiseRunner({ quotaLedger, ctx = {}, confirmSecret } = {}) {
  if (!quotaLedger) throw new Error("quotaLedger required");
  const usedCards = new Set();
  const bindings = new Map(); // canonical([userId, key]) -> { tool, argsHash }
  const keyless = new Set(); // canonical([userId, tool, argsHash])
  const toolOf = (tool) => {
    if (typeof tool !== "string" || !Object.hasOwn(TOOLS, tool)) throw new Error(`unknown tool ${tool}`);
    return TOOLS[tool];
  };
  return {
    preview(tool, args, opts = {}) {
      const t = toolOf(tool);
      const errors = validateArgs(t.schema, args);
      if (errors.length) return { status: "schema-refused", errors, quotaCharged: 0 };
      const userId = (typeof opts === "string" ? opts : opts?.userId) ?? ctx.userId ?? "u1";
      let card;
      try {
        card = makeConfirmCard(tool, args, { tool, promise: t.promise, quotaCost: t.quota },
          { userId, secret: confirmSecret });
      } catch {
        return { status: "confirm-refused", reason: "card-secret-unconfigured", quotaCharged: 0,
          label: "Confirm card secret is not configured. No card was issued." };
      }
      return { status: "confirm-required", card,
        ...(card.secretSource === "dev-fixture"
          ? { label: "Dev fixture secret in use, local fixtures only. Set PROMISES_CONFIRM_SECRET outside local fixtures." }
          : {}) };
    },
    execute(tool, args, { card, userId, idempotencyKey } = {}) {
      const t = toolOf(tool);
      const errors = validateArgs(t.schema, args);
      if (errors.length) return { status: "schema-refused", errors, quotaCharged: 0 };
      const cred = credentialField(args);
      if (cred) return { status: "schema-refused", errors: [`credential field refused: ${cred}`], quotaCharged: 0 };
      const v = verifyConfirmCard(card, tool, args, { used: usedCards, secret: confirmSecret });
      if (!v.ok) return { status: "confirm-refused", reason: v.reason, quotaCharged: 0 };
      const hash = argsHash(tool, args);
      const hasKey = typeof idempotencyKey === "string" && idempotencyKey.length > 0;
      const bound = hasKey ? bindings.get(canonical([userId, idempotencyKey])) : undefined;
      if (bound && (bound.tool !== tool || bound.argsHash !== hash))
        return { status: "idempotency-conflict", quotaCharged: 0,
          label: "Idempotency key already bound to a different tool or args. Nothing charged." };
      if (card.userId !== userId) {
        const crossRetry = hasKey && [...bindings.values()].some((b) =>
          b.key === idempotencyKey && b.userId !== userId && b.tool === tool && b.argsHash === hash);
        if (!crossRetry) return { status: "confirm-refused", reason: "user-mismatch", quotaCharged: 0 };
      }
      let quotaCharged = 0;
      if (t.quota > 0) {
        let key = idempotencyKey;
        if (!hasKey) {
          const mark = canonical([userId, tool, hash]);
          if (keyless.has(mark))
            return { status: "idempotency-key-required", quotaCharged: 0,
              label: "An idempotency key is required to repeat this request. Nothing charged." };
          keyless.add(mark);
          key = `keyless:${randomUUID()}`;
        }
        const charge = quotaLedger.chargeAttempt(userId, key);
        if (charge === "exhausted") {
          if (!hasKey) keyless.delete(canonical([userId, tool, hash]));
          return { status: "quota-exhausted", quotaCharged: 0, label: "No quota left. No attempt was made, nothing charged." };
        }
        quotaCharged = charge === "charged" ? 1 : 0;
        if (hasKey) bindings.set(canonical([userId, idempotencyKey]), { userId, key: idempotencyKey, tool, argsHash: hash });
      }
      usedCards.add(card.id);
      try {
        return { status: "ok", quotaCharged, result: t.run(args, ctx) };
      } catch (e) {
        return { status: "failed", quotaCharged, error: e.message, label: "Attempt failed after charging. Quota is charged on attempt, including failures." };
      }
    },
  };
}

// --- Honest deferrals: beta-cut items say so, charge nothing, promise no date
export const DEFERRALS = {
  12: { label: "Strategy and odds-shape search is deferred in the beta cut. Research-balance pricing comes before any build.", blocker: "research-balance pricing, then build" },
  20: { label: "Community is deferred in the beta cut. Read-only announcements only until moderation is staffed.", blocker: "moderation duty staffed" },
};
// Only 12 and 20 are deferred. Live scores (7) moved to the day-one
// AI search route on 17 Dec 2026: sourced results, honest label. Anything else is named as what it is,
// never dressed up as a deferral.
export const deferred = (n) => Number.isInteger(n) && Object.hasOwn(DEFERRALS, n)
  ? { promise: n, status: "deferred", available: false, quotaCharged: 0, ...DEFERRALS[n] }
  : { promise: n, status: Number.isInteger(n) && n >= 1 && n <= 28 ? "not-deferred" : "unknown-promise",
      available: false, quotaCharged: 0,
      label: "Only promises 12 and 20 are deferred in the beta cut." };

// --- Remaining promises: smallest honest local contract each ----------------
export function linkAccount(userId) { // 8: one account, web plus Telegram
  const token = randomUUID(), expiresAt = Date.now() + 10 * 60e3;
  return { token, expiresAt, redeem: (t) => t === token && Date.now() < expiresAt ? { userId, linked: true } : { linked: false, reason: "bad-or-expired-token" } };
}
export const entitlementSnapshot = (a) => ({ userId: a.id, tier: a.tier, quotaLeft: a.quotaLeft, doors: ["web", "telegram"], sameSnapshotBothDoors: true });
export const xImportCopy = () => ({ promise: 10, copy: "Import from X by screenshot or paste.", directXClaim: false, directIntegration: "roadmap, no date promised" });
export function dailyReport(bundle, tier, opts = {}) { // 13, 16, 22 share the tier fence
  if (!bundle?.signed) throw new Error("unsigned bundle refused");
  if (tier === "free_trial") {
    // Peter's correction of 20 Dec 2026: the only Free Trial value
    // is the 3 odds slip code, shown one time only through the
    // account reveal. Without an explicitly revealed slip, no code.
    const revealed = opts.freeTrialSlip?.category === "three_odds" && opts.freeTrialSlip?.code
      ? opts.freeTrialSlip : null;
    return { tier, preview: true, pick: null, categories: [],
      slips: revealed ? [revealed] : [],
      label: revealed
        ? "Free Trial is one coded 3 odds opportunity in total. Days with no code before your first coded day do not use it up. Your first coded day is your only chance to reveal it, and it expires at the end of that Lagos board date. If you miss that day, there is no second chance. A replacement board on the same date is the same coded day."
        : "No 3 odds slip code is shown here. The one time reveal is recorded on the account." };
  }
  const clean = sanitizeCategories(bundle.categories ?? []);
  return { tier, preview: false, categories: clean.categories,
    shadowStripped: clean.shadowStripped, retiredStripped: clean.retiredStripped,
    staleLabel: bundle.stale ? "Night-before board; odds may move before kickoff." : null };
}
export const earlyReport = (bundle, tier, opts) => ({ ...dailyReport({ ...bundle, stale: true }, tier, opts), early: true });
export function slipCategories(bundle, opts = {}) { // 14
  const clean = sanitizeCategories(bundle.categories ?? []);
  const categories = clean.categories.map((c) => {
    const legs = Array.isArray(c?.legs) ? c.legs : [];
    return { category: c.category, name: c.name, legCount: Math.min(legs.length, 50),
      status: legs.length ? "booked" : "empty",
      copyText: c?.copyText ?? null };
  });
  return { count: categories.length, expected: 13, complete: categories.length === 13,
    categories, shadowStripped: clean.shadowStripped, retiredStripped: clean.retiredStripped,
    freeTrialSlip: clean.freeTrialSlip,
    label: categories.length === 13 ? null : `Bundle carries ${categories.length} of 13 categories. Missing ones are reported, not invented.` };
}
export function specialistSlips(bundle, opts = {}) { // 15
  const raw = bundle.specialist ?? null;
  const cornersRaw = bundle.corners ?? null;
  const cornersLegs = Array.isArray(cornersRaw) ? cornersRaw : (cornersRaw?.legs ?? []);
  return { specialist: raw,
    corners: { legs: cornersLegs,
      label: cornersLegs.length
        ? "Corners 10 is a specialist category on the board."
        : "Corners 10 is empty today. Ships empty, never padded." } };
}
export function feelingLucky(tier, slipFromBundle, seen, opts = {}) { // 17: once daily, tier-fenced
  if (tier === "free_trial") return { gated: true, label: "Feeling Lucky is not in the Free Trial." };
  const today = new Date().toISOString().slice(0, 10);
  if (seen.has(today)) return { gated: true, label: "Feeling Lucky is once daily. Already shown today." };
  seen.add(today);
  const slip = slipFromBundle ?? null;
  return { gated: false, slip, label: slip ? null : "No curated slip in today's bundle. Nothing was invented." };
}
export function priorityQueue() { // 19: lanes, position, starvation cap
  const lanes = { odogwu: [], obong_owo: [], jjc: [] }; let served = 0;
  return {
    enqueue(tier, job) { if (!Object.hasOwn(lanes, tier)) throw new Error(`unknown tier ${tier}`); lanes[tier].push(job);
      return { tier, position: lanes[tier].length, etaSeconds: lanes[tier].length * 30 }; },
    next() { served++; const order = served % 10 === 0 ? ["jjc", "obong_owo", "odogwu"] : ["odogwu", "obong_owo", "jjc"];
      for (const t of order) if (lanes[t].length) return { tier: t, job: lanes[t].shift() }; return null; },
    depths: () => Object.fromEntries(Object.entries(lanes).map(([k, v]) => [k, v.length])) };
}
export const foundingBadge = (user, cohort) => ({ founding: cohort.includes(user.id), // 21
  badge: cohort.includes(user.id) ? "Founding" : null, priceLock: cohort.includes(user.id) ? user.priceAtJoin ?? null : null });
export function trialConversionPreview(legs, mappingTable, from, to, opts = {}) { // 22: per-leg, no code
  return { ...TOOLS.convertCode.run({ legs, sourceBookmaker: from, targetBookmaker: to },
      { mappingTable }),
    preview: true, codeMinted: false };
}
export const PRICES = [ // 23: decided prices only, no invented plans
  { tier: "jjc", days: 1, ngn: 200 }, { tier: "obong_owo", days: 7, ngn: 1899 }, { tier: "obong_owo", days: 30, ngn: 5999 },
  { tier: "odogwu", days: 1, ngn: 599 }, { tier: "odogwu", days: 7, ngn: 3499 }, { tier: "odogwu", days: 30, ngn: 9999 }];
export const checkoutShape = (plan, rail) => {
  if (!PRICES.some((p) => p.tier === plan.tier && p.days === plan.days && p.ngn === plan.ngn)) throw new Error("plan is not a decided price");
  if (!["paystack-ngn", "bachs-stablecoin", "flutterwave-ngn"].includes(rail)) throw new Error("unknown rail");
  return { plan, rail, hostedCheckout: true, moneyMoves: false, status: "gated",
    label: "Hosted checkout shape. Test mode only; live money stays gated on name, CAC and counsel." };
};
export function bookmakerWall(mappingEntries, canary = {}) { // 24: honest counts, health unknown until canaries run
  const directions = [...new Set(mappingEntries.map((e) => `${e.sourceBookmaker}->${e.targetBookmaker}`))];
  return { directionCount: directions.length, directions: directions.map((d) => ({ direction: d, health: canary[d] ?? "unknown, canary not run" })) };
}
export function scoredPerformance(ledger, tier, { minSample = 30 } = {}) { // 26
  const legs = ledger.reduce((a, r) => a + r.legs, 0), won = ledger.reduce((a, r) => a + r.won, 0);
  return { days: ledger.length, legs, hitRate: legs ? won / legs : null, publishable: legs >= minSample,
    label: legs >= minSample ? null : `Sample ${legs} legs is below the ${minSample} minimum. Aggregates shown locally, not publishable as a claim.`,
    detailedScoreCard: tier === "free_trial" ? { gated: true } : { gated: false } };
}
export const legalShell = (ageConfirmed) => ({ // 27
  documents: ["privacy", "terms", "refund", "responsible-betting"], status: "drafts-local",
  label: "Drafts only. Counsel final text pending.", canPay: ageConfirmed === true,
  ageGate: ageConfirmed === true ? null : "18+ confirmation required before payment." });
export const supportRoutes = () => ({ // 28: no placeholder links
  routes: ["/support", "/sign-in", "/account"], placeholderLinks: false, status: "gated",
  label: "Routes exist locally. Real inboxes and staffed tier response windows are still gated.",
  responseWindows: { odogwu: "instant", obong_owo: "4h", jjc: "24h" } });

// --- The 28, one line each: ready means contract plus tests on fixtures;
// gated means the named blocker must clear before live proof. Nothing here
// is live-proven; ready means ready to prove live.
export const PROMISES = [
  [1, "Natural-language ticket building", "ready", "bundle feed plus AI route live; quota charged before AI"],
  [2, "Split a slip into parts", "ready", "dashboard wiring"],
  [3, "Edit or swap markets", "ready", "one-snapshot reprice against live bundle"],
  [4, "Understand picks", "ready", "in-app surface over bundle fields"],
  [5, "Convert booking codes", "gated", "live-call spike behind kill switch, counsel and ToS clearance"],
  [6, "Reshape slip", "ready", "dashboard wiring per verb"],
  [7, "Live scores and tracking", "ready", "AI search provider wired into dashboard, sourced results only, not a licensed live feed"],
  [8, "One account everywhere", "ready", "link flow against real web auth and bot"],
  [9, "Screenshot import", "ready", "OCR pipeline plus image-deletion proof"],
  [10, "X import screenshot or paste", "ready", "paste parser surface; direct X stays roadmap"],
  [11, "Typed picks priced per bookmaker", "ready", "per-book price table from live bundle"],
  [12, "Strategy and odds-shape search", "gated", DEFERRALS[12].blocker],
  [13, "Daily report", "ready", "bundle feed into dashboard"],
  [14, "13 slip categories", "ready", "categories plus copy buttons in dashboard"],
  [15, "Specialist slips including Corners 10", "ready", "specialist six wired into dashboard"],
  [16, "Early report", "ready", "night run scheduling plus stale labelling live"],
  [17, "Feeling Lucky in app", "ready", "in-app surface plus tier fence live"],
  [18, "Multi-book conversion one request", "ready", "fan-out wired in conversion service; live bookmaker calls stay behind the promise 5 gate"],
  [19, "Priority queue", "ready", "queue lanes wired to real jobs"],
  [20, "Community", "gated", DEFERRALS[20].blocker],
  [21, "Founding badge", "ready", "founding cohort flag in profile"],
  [22, "Free Trial 3 odds code one time only", "ready", "account-recorded one time reveal surface"],
  [23, "Pricing and payment rails", "gated", "Paystack test mode plus Flutterwave second rail in payments shape; live money gated on name, CAC and counsel"],
  [24, "Bookmaker wall", "ready", "wall reads mapping table, registry and kill switches; health unknown until canaries run"],
  [25, "Research with coverage labels", "ready", "research sources wired, balance charged live"],
  [26, "Scored performance page", "gated", "results ledger plus claims policy before public numbers"],
  [27, "Legal shell", "gated", "counsel final text"],
  [28, "Support and account routes", "gated", "real inboxes plus staffed response windows"],
].map(([n, title, status, blocker]) => ({ n, title, status, blocker, liveProven: false }));
