// Live-proof harness for Section A engine checklist items.
// Deterministic, dependency free, fail closed: missing or malformed
// evidence is FAIL or INSUFFICIENT, never PASS, and never a crash.
// Types are strict: a string "true", a string number, or a garbage
// date is malformed evidence, not a coerced pass. This module proves
// an artifact satisfies a contract; it never proves live behaviour by
// itself. Only a bundle with fixtureOnly exactly false can be proven.
import { createHash, createHmac, randomUUID, timingSafeEqual } from "node:crypto";
import { closeSync, fsyncSync, openSync, readFileSync, renameSync, writeSync } from "node:fs";

const isObj = (v) => typeof v === "object" && v !== null && !Array.isArray(v);
const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const isInt = (v) => Number.isInteger(v);
const isStr = (v) => typeof v === "string" && v.trim().length > 0;
const isProb = (v) => isNum(v) && v >= 0 && v <= 1;
const isOutcome = (v) => v === 0 || v === 1;
const arr = (v) => (Array.isArray(v) ? v : null);
const verdict = (item, status, evidence, liveGate) => ({ item, status, evidence, liveGate });

// Strict calendar day: YYYY-MM-DD and a real date (2026-02-30 fails,
// a timestamp in a day field fails). Returns epoch day number or null.
function dayNum(v) {
  if (typeof v !== "string") return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v);
  if (!m) return null;
  const [y, mo, d] = [+m[1], +m[2], +m[3]];
  const t = Date.UTC(y, mo - 1, d);
  const dt = new Date(t);
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === mo - 1 && dt.getUTCDate() === d
    ? t / 86400000 : null;
}
// Strict instant: ISO date-time with an explicit timezone, real date
// and time. Returns epoch milliseconds or null. Compared as instants,
// never as strings, so offsets cannot hide a late publish.
function instantMs(v) {
  if (typeof v !== "string") return null;
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/.exec(v);
  if (!m || dayNum(m[1]) === null) return null;
  if (+m[2] > 23 || +m[3] > 59 || +(m[4] ?? 0) > 59) return null;
  if (m[5] !== "Z" && (+m[5].slice(1, 3) > 14 || +m[5].slice(4, 6) > 59)) return null;
  const t = Date.parse(v);
  return Number.isFinite(t) ? t : null;
}
// Canonical JSON: object keys sorted at every depth, so a signature
// does not depend on the key order a producer happened to emit.
function canonical(v) {
  if (Array.isArray(v)) return `[${v.map(canonical).join(",")}]`;
  if (isObj(v))
    return `{${Object.keys(v).sort().filter((k) => v[k] !== undefined)
      .map((k) => `${JSON.stringify(k)}:${canonical(v[k])}`).join(",")}}`;
  return JSON.stringify(v) ?? "null";
}
export const sha256 = (v) =>
  createHash("sha256").update(typeof v === "string" ? v : canonical(v)).digest("hex");

// Global guards, applied to every bundle: never Under, negative
// lower-bound EV legs only on a labelled Lottery slip, max 50 legs.
// A missing slips block or a leg with missing or mistyped fields is a
// problem, not a pass. Malformed shapes report, never throw.
const isUnderMarket = (market) => {
  const m = market.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
  // under, under2.5, under_2.5, under-2.5-goals, undergoals; not underdog.
  return /(^|[^a-z])under(?![a-z])/.test(m) || /(^|[^a-z])under(?=goals?|total)/.test(m);
};
export function guardSlips(slips) {
  if (!arr(slips) || !slips.length) return ["slips block missing or empty"];
  const problems = [];
  for (const slip of slips) {
    if (!isObj(slip) || !isStr(slip.id) || !arr(slip.legs) || !slip.legs.length) {
      problems.push(`malformed slip ${isObj(slip) && isStr(slip.id) ? slip.id : "?"}`);
      continue;
    }
    if (slip.legs.length > 50) problems.push(`slip ${slip.id} over 50 legs`);
    for (const leg of slip.legs) {
      if (!isObj(leg) || !isStr(leg.fixtureId) || !isStr(leg.market) || !isNum(leg.lbEv) || leg.lbEv < -1) {
        problems.push(`malformed leg on slip ${slip.id}`);
        continue;
      }
      if (isUnderMarket(leg.market)) problems.push(`Under leg ${leg.fixtureId}`);
      if (leg.lbEv < 0 && !(slip.kind === "lottery" && slip.labelled === true))
        problems.push(`negative lb_ev outside labelled Lottery: ${leg.fixtureId}`);
    }
  }
  return problems;
}

// 1. xG join: coverage by eventId, stale or missing report FAILs,
// failed-and-disclosed is INSUFFICIENT, invented rows FAIL wherever
// they hide (duplicate or unknown eventId included), negative xG is
// malformed, picks hashes must be present and identical.
export function checkXg(b) {
  const gate = "Live gate: Peter decision on credit top-up or free source promotion, then one real shipped run with coverage above 0 and report date equal to board date.";
  const x = isObj(b) ? b.xg : null;
  if (!isObj(x) || !arr(x.rows) || !arr(b.fixtures) || !b.fixtures.length)
    return verdict("xg", "FAIL", "xg rows or fixtures missing", gate);
  if (dayNum(x.reportDate) === null || x.reportDate !== b.boardDate)
    return verdict("xg", "FAIL", `xg report date ${x.reportDate ?? "missing"} is not board date ${b.boardDate}`, gate);
  if (x.failedDisclosed !== undefined && typeof x.failedDisclosed !== "boolean")
    return verdict("xg", "FAIL", "failedDisclosed is not a boolean", gate);
  const fixtureIds = new Set();
  for (const f of b.fixtures) {
    if (!isObj(f) || !isStr(f.eventId) || fixtureIds.has(f.eventId))
      return verdict("xg", "FAIL", "fixture row malformed or duplicated", gate);
    fixtureIds.add(f.eventId);
  }
  const seen = new Set();
  let covered = 0;
  for (const r of x.rows) {
    if (!isObj(r) || !isStr(r.eventId) || !isStr(r.source))
      return verdict("xg", "FAIL", "xg row malformed", gate);
    if (seen.has(r.eventId)) return verdict("xg", "FAIL", `duplicate xg row ${r.eventId}`, gate);
    seen.add(r.eventId);
    if (!fixtureIds.has(r.eventId)) return verdict("xg", "FAIL", `xg row for unknown fixture ${r.eventId}`, gate);
    if (["invented", "fake", "fabricated", "synthetic", "madeup"].includes(r.source.toLowerCase().replace(/[^a-z]/g, "")))
      return verdict("xg", "FAIL", `invented xg row ${r.eventId}`, gate);
    const hasHome = r.homeXg !== null && r.homeXg !== undefined;
    const hasAway = r.awayXg !== null && r.awayXg !== undefined;
    if (hasHome !== hasAway || (hasHome && !(isNum(r.homeXg) && isNum(r.awayXg) &&
        r.homeXg >= 0 && r.awayXg >= 0 && r.homeXg <= 20 && r.awayXg <= 20)))
      return verdict("xg", "FAIL", `xg values malformed for ${r.eventId}`, gate);
    if (hasHome) covered++;
  }
  if (!isStr(x.picksHashBefore) || !isStr(x.picksHashAfter))
    return verdict("xg", "FAIL", "picks hash missing around xg join", gate);
  if (x.picksHashBefore !== x.picksHashAfter) return verdict("xg", "FAIL", "picks changed by xg join", gate);
  if (covered === 0)
    return x.failedDisclosed === true
      ? verdict("xg", "INSUFFICIENT", `honest empty coverage 0/${b.fixtures.length}, failure disclosed`, gate)
      : verdict("xg", "FAIL", "zero coverage without disclosure", gate);
  return verdict("xg", "PASS", `coverage ${covered}/${b.fixtures.length} (${(covered / b.fixtures.length * 100).toFixed(1)}%), picks unchanged`, gate);
}

// 2. Main-chat one presentation: exactly one ledger record per board
// date, its hash equals the presented bundle hash. Hashes must be
// present non-empty strings; two missing hashes do not match.
export function checkPresentation(b) {
  const gate = "Live gate: next real final board presented once in main chat, record written by the delivery path, read back and matched.";
  const p = isObj(b) ? b.presentation : null;
  if (!isObj(p) || !arr(p.ledger) || !isStr(p.bundleHash) || dayNum(b.boardDate) === null)
    return verdict("presentation", "FAIL", "presentation ledger or bundle hash missing", gate);
  for (const e of p.ledger)
    if (!isObj(e) || dayNum(e.boardDate) === null || !isStr(e.bundleHash))
      return verdict("presentation", "FAIL", "presentation ledger entry malformed", gate);
  const rows = p.ledger.filter((e) => e.boardDate === b.boardDate);
  if (rows.length !== 1) return verdict("presentation", "FAIL", `${rows.length} presentation records for ${b.boardDate}, want exactly 1`, gate);
  if (rows[0].bundleHash !== p.bundleHash) return verdict("presentation", "FAIL", "ledger hash does not match presented bundle", gate);
  return verdict("presentation", "PASS", `one record, hash ${p.bundleHash.slice(0, 12)} matches`, gate);
}

// 3. Calibration: Brier, log loss, ECE over scored picks; interim band
// map applied; fitted calibration refused below 30 scored days.
// Probabilities must lie in [0,1] and days must be real calendar
// days, so 30 timestamps on one day are not 30 scored days.
export function calibrationMetrics(rows) {
  const n = rows.length;
  let brier = 0, logLoss = 0;
  const bins = Array.from({ length: 10 }, () => ({ n: 0, p: 0, y: 0 }));
  for (const r of rows) {
    const p = Math.min(0.999, Math.max(0.001, r.prob));
    brier += (p - r.outcome) ** 2;
    logLoss += -(r.outcome * Math.log(p) + (1 - r.outcome) * Math.log(1 - p));
    const bin = bins[Math.min(9, Math.floor(p * 10))];
    bin.n++; bin.p += p; bin.y += r.outcome;
  }
  const ece = bins.reduce((s, bin) => (bin.n ? s + (bin.n / n) * Math.abs(bin.p / bin.n - bin.y / bin.n) : s), 0);
  return { n, brier: brier / n, logLoss: logLoss / n, ece };
}
export function checkCalibration(b) {
  const gate = "Live gate: about 30 scored days of real picks before fitted calibration; until then interim band map only, no proven edge claimed.";
  const c = isObj(b) ? b.calibration : null;
  if (!isObj(c) || c.scored === undefined || (arr(c.scored) && !c.scored.length))
    return verdict("calibration", "INSUFFICIENT", "no scored picks supplied", gate);
  if (!arr(c.scored) || (c.fitted !== undefined && typeof c.fitted !== "boolean") ||
      c.scored.some((r) => !isObj(r) || !isProb(r.prob) || !isOutcome(r.outcome) || dayNum(r.day) === null))
    return verdict("calibration", "FAIL", "scored row malformed", gate);
  const days = new Set(c.scored.map((r) => r.day)).size;
  const m = calibrationMetrics(c.scored);
  const ev = `${days} scored days, n=${m.n}, Brier ${m.brier.toFixed(4)}, logLoss ${m.logLoss.toFixed(4)}, ECE ${m.ece.toFixed(4)}`;
  if (c.fitted === true && days < 30) return verdict("calibration", "FAIL", `fitted calibration claimed at ${days} days: ${ev}`, gate);
  if (days < 30) return verdict("calibration", "INSUFFICIENT", `${ev}; interim band map, not proven`, gate);
  return verdict("calibration", "PASS", ev, gate);
}

// 4. Corners and APWin shadow: flag must be OFF, shadow rows labelled
// with real scored days, and no shadow fixture on a live slip under
// any leg source label. Promotion needs 7 scored days.
export function checkShadow(b) {
  const gate = "Live gate: 7 scored shadow days plus the other promotion bars, then Peter promotion decision; corners flag stays OFF until then.";
  const s = isObj(b) ? b.shadow : null;
  if (!isObj(s)) return verdict("corners-apwin-shadow", "FAIL", "shadow block missing", gate);
  if (s.cornersFlag !== "OFF") return verdict("corners-apwin-shadow", "FAIL", "corners flag is not OFF", gate);
  if (s.rows !== undefined && !arr(s.rows)) return verdict("corners-apwin-shadow", "FAIL", "shadow rows malformed", gate);
  const rows = s.rows ?? [];
  for (const r of rows)
    if (!isObj(r) || !isStr(r.fixtureId) || r.label !== "shadow" || dayNum(r.day) === null ||
        (r.outcome !== undefined && !isOutcome(r.outcome)))
      return verdict("corners-apwin-shadow", "FAIL", "shadow row malformed or unlabelled", gate);
  if (!arr(b.slips)) return verdict("corners-apwin-shadow", "FAIL", "slips missing, shadow leakage cannot be checked", gate);
  const shadowIds = new Set(rows.map((r) => r.fixtureId));
  for (const slip of b.slips) {
    if (!isObj(slip) || !arr(slip.legs)) return verdict("corners-apwin-shadow", "FAIL", "slip malformed, shadow leakage cannot be checked", gate);
    for (const leg of slip.legs)
      if (!isObj(leg) || !isStr(leg.fixtureId))
        return verdict("corners-apwin-shadow", "FAIL", "leg malformed, shadow leakage cannot be checked", gate);
      else if (shadowIds.has(leg.fixtureId))
        return verdict("corners-apwin-shadow", "FAIL", `shadow fixture on live slip ${slip.id ?? "?"}`, gate);
  }
  const days = new Set(rows.filter((r) => isOutcome(r.outcome)).map((r) => r.day)).size;
  if (days < 7) return verdict("corners-apwin-shadow", "INSUFFICIENT", `${days}/7 scored shadow days, flag OFF, labelled only`, gate);
  return verdict("corners-apwin-shadow", "PASS", `${days} scored shadow days, flag OFF, no live leakage`, gate);
}

// 5 and 9. Harm monitor and paired feed: dedupe by id, synthetic rows
// quarantined, verdict refused below 30 real pairs; paired difference
// in Brier once the floor is met. A synthetic flag that is not exactly
// false or absent, and probabilities outside [0,1], are quarantined.
export function ingestPairs(existing, incoming) {
  const kept = (arr(existing) ?? []).filter((p) => isObj(p) && isStr(p.id));
  const seen = new Set(kept.map((p) => p.id));
  const accepted = [], quarantined = [];
  if (!arr(incoming)) return { pairs: kept, accepted: 0, quarantined: [null] };
  for (const p of incoming) {
    if (!isObj(p) || !isStr(p.id) || seen.has(p.id) ||
        (p.synthetic !== undefined && p.synthetic !== false) ||
        !isProb(p.withProb) || !isProb(p.withoutProb) || !isOutcome(p.outcome)) {
      quarantined.push(isObj(p) && isStr(p.id) ? p.id : null);
      continue;
    }
    seen.add(p.id); accepted.push(p);
  }
  return { pairs: [...kept, ...accepted], accepted: accepted.length, quarantined };
}
export function checkHarm(b) {
  const gate = "Live gate: paired feed flowing daily on real fixtures until 30 real pairs, count printed on the board each day.";
  const h = isObj(b) ? b.harm : null;
  if (!isObj(h) || h.pairs === undefined) return verdict("harm", "INSUFFICIENT", "no paired samples supplied, 0/30", gate);
  if (!arr(h.pairs)) return verdict("harm", "FAIL", "paired samples malformed", gate);
  const { pairs, quarantined } = ingestPairs([], h.pairs);
  const boardLine = `harm paired ${pairs.length}/30`;
  if (pairs.length < 30)
    return verdict("harm", "INSUFFICIENT", `${boardLine}, ${quarantined.length} quarantined, verdict refused`, gate);
  let wins = 0, losses = 0, diff = 0;
  for (const p of pairs) {
    const d = (p.withoutProb - p.outcome) ** 2 - (p.withProb - p.outcome) ** 2;
    diff += d; if (d > 0) wins++; else if (d < 0) losses++;
  }
  return verdict("harm", "PASS", `${boardLine}, mean Brier gain ${(diff / pairs.length).toFixed(4)}, pairs better/worse ${wins}/${losses}`, gate);
}

// 6. NB corners shipped rows: recompute the negative binomial pmf
// from shipped mean and dispersion; shipped probabilities must be
// numbers, match, and cover at least 95 percent of the distribution,
// so an empty or truncated pmf is not a shipped distribution.
function lgamma(x) { // Lanczos
  const c = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
  if (x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgamma(1 - x);
  x -= 1; let a = c[0]; const t = x + 7.5;
  for (let i = 1; i < 9; i++) a += c[i] / (x + i);
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
}
export const nbPmf = (k, mean, dispersion) => {
  const r = dispersion, p = r / (r + mean);
  return Math.exp(lgamma(k + r) - lgamma(r) - lgamma(k + 1) + r * Math.log(p) + k * Math.log(1 - p));
};
export function checkNbCorners(b) {
  const gate = "Live gate: rows present in one real shipped run audit output, recomputed by this harness from that run file.";
  const rows = isObj(b) && isObj(b.nbCorners) ? arr(b.nbCorners.rows) : null;
  if (!rows?.length) return verdict("nb-corners-rows", "FAIL", "no NB corners rows in shipped run", gate);
  const seen = new Set();
  for (const r of rows) {
    if (!isObj(r) || !isStr(r.fixtureId) || seen.has(r.fixtureId) ||
        !isNum(r.mean) || !isNum(r.dispersion) || r.mean <= 0 || r.mean > 50 ||
        r.dispersion <= 0 || !arr(r.pmf) || !r.pmf.length)
      return verdict("nb-corners-rows", "FAIL", `malformed NB row ${isObj(r) && isStr(r.fixtureId) ? r.fixtureId : "?"}`, gate);
    seen.add(r.fixtureId);
    let sum = 0;
    for (let k = 0; k < r.pmf.length; k++) {
      if (!isProb(r.pmf[k])) return verdict("nb-corners-rows", "FAIL", `NB pmf entry malformed ${r.fixtureId} k=${k}`, gate);
      sum += r.pmf[k];
      if (Math.abs(r.pmf[k] - nbPmf(k, r.mean, r.dispersion)) > 1e-6)
        return verdict("nb-corners-rows", "FAIL", `NB pmf mismatch ${r.fixtureId} k=${k}`, gate);
    }
    if (sum > 1 + 1e-9 || sum < 0.95)
      return verdict("nb-corners-rows", "FAIL", `NB pmf covers ${sum.toFixed(4)} of the distribution for ${r.fixtureId}`, gate);
  }
  return verdict("nb-corners-rows", "PASS", `${rows.length} rows recomputed and matched`, gate);
}

// 7. Dixon-Coles shipped rows: tau-corrected low-score matrix must
// recompute from shipped lambdas and rho, be square and not truncated
// to a token size, hold only probabilities, and sum to 1. Lambdas
// must be positive and rho must keep every tau factor non-negative.
export function dixonColesMatrix(lambdaHome, lambdaAway, rho, maxGoals = 10) {
  const pois = (k, l) => Math.exp(-l + k * Math.log(l) - lgamma(k + 1));
  const tau = (h, a) =>
    h === 0 && a === 0 ? 1 - lambdaHome * lambdaAway * rho :
    h === 0 && a === 1 ? 1 + lambdaHome * rho :
    h === 1 && a === 0 ? 1 + lambdaAway * rho :
    h === 1 && a === 1 ? 1 - rho : 1;
  const m = [];
  let total = 0;
  for (let h = 0; h <= maxGoals; h++) { m.push([]); for (let a = 0; a <= maxGoals; a++) { const v = tau(h, a) * pois(h, lambdaHome) * pois(a, lambdaAway); m[h].push(v); total += v; } }
  return m.map((row) => row.map((v) => v / total));
}
export function checkDixonColes(b) {
  const gate = "Live gate: rows present in one real shipped run audit output, recomputed by this harness from that run file.";
  const rows = isObj(b) && isObj(b.dixonColes) ? arr(b.dixonColes.rows) : null;
  if (!rows?.length) return verdict("dixon-coles-rows", "FAIL", "no Dixon-Coles rows in shipped run", gate);
  const seen = new Set();
  for (const r of rows) {
    if (!isObj(r) || !isStr(r.fixtureId) || seen.has(r.fixtureId) ||
        ![r.lambdaHome, r.lambdaAway, r.rho].every(isNum) ||
        r.lambdaHome <= 0 || r.lambdaAway <= 0 || r.lambdaHome > 20 || r.lambdaAway > 20 ||
        1 - r.lambdaHome * r.lambdaAway * r.rho < 0 || 1 + r.lambdaHome * r.rho < 0 ||
        1 + r.lambdaAway * r.rho < 0 || 1 - r.rho < 0 ||
        !arr(r.matrix) || r.matrix.length < 3 ||
        r.matrix.some((row) => !arr(row) || row.length !== r.matrix.length || row.some((v) => !isProb(v))))
      return verdict("dixon-coles-rows", "FAIL", `malformed Dixon-Coles row ${isObj(r) && isStr(r.fixtureId) ? r.fixtureId : "?"}`, gate);
    seen.add(r.fixtureId);
    const want = dixonColesMatrix(r.lambdaHome, r.lambdaAway, r.rho, r.matrix.length - 1);
    let sum = 0;
    for (let h = 0; h < want.length; h++) for (let a = 0; a < want.length; a++) {
      sum += r.matrix[h][a];
      if (Math.abs(r.matrix[h][a] - want[h][a]) > 1e-9)
        return verdict("dixon-coles-rows", "FAIL", `matrix mismatch ${r.fixtureId} ${h}-${a}`, gate);
    }
    if (Math.abs(sum - 1) > 1e-9) return verdict("dixon-coles-rows", "FAIL", `matrix sums to ${sum} for ${r.fixtureId}`, gate);
  }
  return verdict("dixon-coles-rows", "PASS", `${rows.length} rows recomputed, each sums to 1`, gate);
}

// 8 and 13. Hypothesis registry, file backed with atomic write, plus
// Karpathy nightly revalidation. The Loop never takes verifier role,
// in any capitalisation. A refused nightly run mutates nothing: every
// result is validated before any hypothesis is touched, and a
// duplicate result in one night counts once.
export function loadRegistry(path) {
  const data = JSON.parse(readFileSync(path, "utf8"));
  if (!isObj(data) || !arr(data.hypotheses)) throw new Error("registry file malformed: hypotheses array required");
  return data;
}
export function saveRegistry(path, data) {
  if (!isObj(data) || !arr(data.hypotheses)) throw new Error("registry malformed: hypotheses array required");
  const tmp = `${path}.tmp-${process.pid}-${randomUUID()}`;
  const fd = openSync(tmp, "w");
  try { writeSync(fd, JSON.stringify(data, null, 2) + "\n"); fsyncSync(fd); }
  finally { closeSync(fd); }
  renameSync(tmp, path);
}
const isVerifierRole = (role) => typeof role === "string" && role.trim().toLowerCase() === "verifier";
export function karpathyNightly(registry, results, at) {
  if (!isObj(registry) || !arr(registry.hypotheses)) throw new Error("registry malformed: hypotheses array required");
  if (!arr(results)) throw new Error("nightly results malformed: array required");
  const byId = new Map();
  for (const h of registry.hypotheses) {
    if (!isObj(h) || !isStr(h.id) || byId.has(h.id) || (h.keeps !== undefined && (!isInt(h.keeps) || h.keeps < 0)))
      throw new Error("registry hypothesis malformed or duplicated");
    byId.set(h.id, h);
  }
  const deduped = new Map();
  for (const r of results) {
    if (isObj(r) && isVerifierRole(r.role)) throw new Error("Karpathy Loop never touches the verifier");
    if (!isObj(r) || !isStr(r.id)) throw new Error("nightly result malformed");
    if (!byId.has(r.id)) throw new Error(`unknown hypothesis ${r.id}`);
    if (typeof r.kept !== "boolean") throw new Error(`nightly result for ${r.id} missing kept boolean`);
    if (!deduped.has(r.id)) deduped.set(r.id, r);
  }
  if (instantMs(at) === null) throw new Error("nightly run stamp is not a valid instant");
  for (const r of deduped.values()) {
    const h = byId.get(r.id);
    h.lastChecked = at;
    h.keeps = r.kept ? (h.keeps ?? 0) + 1 : 0;
  }
  registry.lastNightlyRun = at;
  return registry;
}
export function checkRegistry(b) {
  const gate = "Live gate: registry file read and written by one real nightly run, keeps revalidated, run log stamped.";
  const r = isObj(b) ? b.registry : null;
  if (!isObj(r) || !arr(r.hypotheses) || !r.hypotheses.length) return verdict("hypothesis-registry", "FAIL", "registry empty or missing", gate);
  const seen = new Set();
  for (const h of r.hypotheses) {
    if (!isObj(h) || !isStr(h.id) || seen.has(h.id) || !isStr(h.statement) || !isInt(h.keeps) || h.keeps < 0)
      return verdict("hypothesis-registry", "FAIL", "hypothesis row malformed", gate);
    seen.add(h.id);
    if (h.lastChecked !== undefined && instantMs(h.lastChecked) === null)
      return verdict("hypothesis-registry", "FAIL", `hypothesis ${h.id} lastChecked is not a valid instant`, gate);
  }
  if (r.lastNightlyRun === undefined)
    return verdict("hypothesis-registry", "INSUFFICIENT", `${r.hypotheses.length} hypotheses, no nightly run stamped`, gate);
  if (instantMs(r.lastNightlyRun) === null)
    return verdict("hypothesis-registry", "FAIL", "lastNightlyRun is not a valid instant", gate);
  const stale = r.hypotheses.filter((h) => h.lastChecked === undefined);
  if (stale.length) return verdict("hypothesis-registry", "INSUFFICIENT", `${stale.length} hypotheses never revalidated`, gate);
  return verdict("hypothesis-registry", "PASS", `${r.hypotheses.length} hypotheses, nightly ${r.lastNightlyRun}, all revalidated`, gate);
}
export function checkKarpathy(b) {
  const gate = "Live gate: one real nightly cycle in the run log with registry write-back and no verifier role.";
  const k = isObj(b) ? b.karpathy : null;
  if (!isObj(k) || k.runs === undefined || (arr(k.runs) && !k.runs.length))
    return verdict("karpathy-loop", "INSUFFICIENT", "no nightly runs supplied", gate);
  if (!arr(k.runs)) return verdict("karpathy-loop", "FAIL", "nightly runs malformed", gate);
  for (const r of k.runs) {
    if (isObj(r) && isVerifierRole(r.role)) return verdict("karpathy-loop", "FAIL", "Loop took verifier role", gate);
    if (!isObj(r) || instantMs(r.at) === null || !isStr(r.role) ||
        !isInt(r.revalidated) || r.revalidated < 0 || r.registryWritten !== true)
      return verdict("karpathy-loop", "FAIL", "nightly run missing valid stamp, role, count or registry write-back", gate);
  }
  return verdict("karpathy-loop", "PASS", `${k.runs.length} nightly runs, last revalidated ${k.runs.at(-1).revalidated}`, gate);
}

// 10. Signed pre-kickoff ledger: HMAC over the canonical entry, key
// passed in by caller and never stored; the entry must be for this
// board date and the fingerprint must predate kickoff as instants.
const isKey = (key) => (typeof key === "string" && key.length > 0) || key instanceof Uint8Array;
export function signEntry(entry, key) {
  if (!isObj(entry)) throw new Error("ledger entry malformed: object required");
  if (!isKey(key)) throw new Error("signing key missing");
  return { ...entry, sig: createHmac("sha256", key).update(canonical(entry)).digest("hex") };
}
export function verifyEntry(signed, key) {
  if (!isObj(signed) || !isKey(key) || typeof signed.sig !== "string" || !/^[0-9a-f]{64}$/.test(signed.sig))
    return false;
  const { sig, ...entry } = signed;
  const want = createHmac("sha256", key).update(canonical(entry)).digest("hex");
  return timingSafeEqual(Buffer.from(sig), Buffer.from(want));
}
export function checkSignedLedger(b, key) {
  const gate = "Live gate: signing key in Secure Vault, fingerprint published before earliest kickoff on a real board day, third party can verify.";
  const l = isObj(b) ? b.signedLedger : null;
  if (!isObj(l) || !isObj(l.entry)) return verdict("signed-ledger", "FAIL", "signed ledger block incomplete", gate);
  const published = instantMs(l.publishedAt), kickoff = instantMs(l.earliestKickoff);
  if (published === null || kickoff === null)
    return verdict("signed-ledger", "FAIL", "publish or kickoff stamp is not a valid instant", gate);
  if (!(published < kickoff)) return verdict("signed-ledger", "FAIL", "fingerprint not published before kickoff", gate);
  if (l.entry.boardDate !== b.boardDate || dayNum(l.entry.boardDate) === null)
    return verdict("signed-ledger", "FAIL", "ledger entry is for a different board date", gate);
  if (!isStr(l.entry.bundle) || !isStr(l.entry.bundleHash) || l.entry.bundleHash !== sha256(l.entry.bundle))
    return verdict("signed-ledger", "FAIL", "bundle hash mismatch", gate);
  if (!key) return verdict("signed-ledger", "INSUFFICIENT", "no verification key supplied to harness", gate);
  if (!verifyEntry(l.entry, key)) return verdict("signed-ledger", "FAIL", "signature does not verify", gate);
  return verdict("signed-ledger", "PASS", `signed, published ${l.publishedAt} before kickoff ${l.earliestKickoff}`, gate);
}

// 11. Scored-share coverage: percent per day, floor held for a run of
// consecutive calendar days before it counts as held. The same day
// repeated, or monthly gaps, are not straight days.
export function checkScoredShare(b, floor = 0.95, holdDays = 7) {
  const gate = `Live gate: coverage percent reported daily on real boards until floor ${(floor * 100).toFixed(0)}% held ${holdDays} straight days.`;
  const days = isObj(b) && isObj(b.scoredShare) ? b.scoredShare.days : undefined;
  if (days === undefined || (arr(days) && !days.length))
    return verdict("scored-share", "INSUFFICIENT", "no coverage days supplied", gate);
  if (!arr(days) || days.some((d) => !isObj(d) || dayNum(d.day) === null ||
      !isInt(d.scored) || !isInt(d.total) || d.scored < 0 || d.total <= 0 || d.scored > d.total))
    return verdict("scored-share", "FAIL", "coverage day malformed", gate);
  const sorted = [...days].sort((a, c) => dayNum(a.day) - dayNum(c.day));
  let run = 0, best = 0, prev = null;
  for (const d of sorted) {
    const n = dayNum(d.day);
    if (n === prev) return verdict("scored-share", "FAIL", `duplicate coverage day ${d.day}`, gate);
    run = d.scored / d.total >= floor ? (prev !== null && n === prev + 1 ? run + 1 : 1) : 0;
    best = Math.max(best, run);
    prev = n;
  }
  const last = sorted.at(-1);
  const ev = `latest ${(last.scored / last.total * 100).toFixed(1)}%, best run at floor ${best}/${holdDays} straight days over ${sorted.length} days`;
  return best >= holdDays ? verdict("scored-share", "PASS", ev, gate) : verdict("scored-share", "INSUFFICIENT", ev, gate);
}

// 12. Board review loop: every withheld day carries cause, fix and a
// regression test reference; gate weakening is refused outright, and
// a truthy non-boolean gateWeakened is weakening, not a pass.
export function checkBoardReview(b) {
  const gate = "Live gate: each real withheld day closed with cause, fix and regression test in the run record; gate never weakened.";
  const rows = isObj(b) && isObj(b.boardReview) ? arr(b.boardReview.withheld) : null;
  if (!rows) return verdict("board-review", "FAIL", "withheld review record missing", gate);
  const seen = new Set();
  for (const r of rows) {
    if (!isObj(r)) return verdict("board-review", "FAIL", "withheld row malformed", gate);
    if (r.gateWeakened) return verdict("board-review", "FAIL", `gate weakened for ${r.day ?? "?"}`, gate);
    if (dayNum(r.day) === null || seen.has(r.day) || !isStr(r.cause) || !isStr(r.fix) ||
        !isStr(r.regressionTest) || r.gateWeakened !== false)
      return verdict("board-review", "INSUFFICIENT", `withheld ${r.day ?? "?"} missing cause, fix, regression test or gate attestation`, gate);
    seen.add(r.day);
  }
  return verdict("board-review", "PASS", `${rows.length} withheld days fully closed, no gate weakened`, gate);
}

export function evaluateBundle(b, { ledgerKey = null } = {}) {
  if (!isObj(b) || dayNum(b.boardDate) === null)
    return { proven: false, results: [verdict("bundle", "FAIL", "bundle missing a valid boardDate", "Supply a shipped-run bundle.")] };
  // A check that throws on malformed evidence is a FAIL for that
  // item, never a crash that takes the whole evaluation down.
  const safe = (item, fn) => {
    try { return fn(); }
    catch (e) { return verdict(item, "FAIL", `check failed closed: ${e.message}`, "Fix the malformed evidence and rerun."); }
  };
  const guard = guardSlips(b.slips);
  const results = [
    guard.length
      ? verdict("slip-guards", "FAIL", guard.join("; "), "Fix slips; never Under, negative lb_ev Lottery labelled only.")
      : verdict("slip-guards", "PASS", "never Under and lb_ev rules hold", "Holds on every real board."),
    safe("xg", () => checkXg(b)),
    safe("presentation", () => checkPresentation(b)),
    safe("calibration", () => checkCalibration(b)),
    safe("corners-apwin-shadow", () => checkShadow(b)),
    safe("harm", () => checkHarm(b)),
    safe("nb-corners-rows", () => checkNbCorners(b)),
    safe("dixon-coles-rows", () => checkDixonColes(b)),
    safe("hypothesis-registry", () => checkRegistry(b)),
    safe("karpathy-loop", () => checkKarpathy(b)),
    safe("signed-ledger", () => checkSignedLedger(b, ledgerKey)),
    safe("scored-share", () => checkScoredShare(b)),
    safe("board-review", () => checkBoardReview(b)),
  ];
  const proven = b.fixtureOnly === false && results.every((r) => r.status === "PASS");
  return { boardDate: b.boardDate, fixtureOnly: b.fixtureOnly !== false, proven, results };
}
