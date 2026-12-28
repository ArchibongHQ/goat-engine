// Beta checklist gap coverage, local only, $0 spend.
// Covers the 25 matrix items with no refill PR coverage outside payments
// (19, slice 2) and admin (21, slice 5). Reuses checklist-closeout and
// qqueue helpers where they already exist; adds only the missing wiring.
// Nothing here calls a vendor, moves money, or proves live behaviour.
// shortcut: in-memory and pure functions, upgrade to the owning slice
// services when those PRs merge and live proof runs.
import {
  earlyReport, responsibleControls, clarityTag, metabaseViews,
  edgeChecklist, betaConsent, quotaTuning, supportRota,
  launchClaims,
} from "../checklist-closeout/closeout.mjs";
import { WebhookGuard } from "../qqueue/ai-security/src/webhook.mjs";

export const GAP_ITEMS = [
  [105, "Promise 16: Early report, night-before board", "earlyReportPlan", "night run scheduling, tier fence, stale labelling"],
  [131, "Q14 Harm by design", "harmOrder", "UI order, explicit lottery acknowledgement, self-exclusion cannot reverse early"],
  [137, "Q20 Pricing research in beta plus FX guard", "pricingResearch", "day-5 questions, consented interviews, quarterly and 10 percent naira-move price review"],
  [146, "Q29 Email deliverability", "emailPlan", "staged DMARC, bounce suppression, one-click unsubscribe; gate: domain (Q02)"],
  [154, "Q37 Pass edge cases and single reset clock 00:00 WAT", "nextResetWat", "stack, upgrade conversion, queue rules, time-travel tests, one entitlement snapshot endpoint"],
  [175, "Q58 Webhook hardening and replay simulation", "webhookReplay", "timestamp window, raw-body hash, constant-time compare, redacted payload replay in CI"],
  [176, "Q59 Signing-key custody and rotation drill", "custodyDrill", "gate: HSM or KMS if available, else encrypted offline copies x2, compromise runbook rehearsed"],
  [180, "Q63 Conversion adapter sandbox, no-credential-custody attestation, MCP stance", "adapterAttestation", "isolated adapters, schema grep attestation, no external MCP in subscriber path"],
  [191, "Q74 Engine runtime resilience and board watchdog", "boardWatchdog", "semantic watchdog alert by 06:30 WAT, manual re-run runbook"],
  [214, "Q97 One implementation enforced by tooling, shared policy package", "boundaryCheck", "CI boundary rule, web and bot never touch DB or provider SDKs directly"],
  [218, "Q101 Trunk flow, merge queue, automated releases and changelog", "changelog", "branch rulesets, Conventional Commits release notes, semantic tags drive deploys"],
  [219, "Q102 Lightweight task tracking in GitHub Issues and Projects", "issueSla", "fixed labels, bug SLA by severity, support reference links to issue"],
  [220, "Q103 Money-path tests", "moneyPathPlan", "billing dispute end-to-end, Pidgin support routing, weakened-test CI flag"],
  [221, "Q104 Baseline-gated CI for engine", "baselineGate", "known failures baseline file, CI fails on any new failure, burn down with owners and dates"],
  [225, "Q108 Release checklist and device matrix", "deviceMatrix", "run matrix on real devices per release candidate"],
  [235, "Q118 Re-sequenced delivery", "conversionSpike", "conversion spike two directions offline, measure before public claim"],
  [244, "Umami analytics", "umamiEvent", "consent-gated live, no tracking before consent"],
  [245, "Clarity session insight", "clarityPlan", "consent-gated script, masking proven"],
  [246, "Metabase dashboards", "metabasePlan", "metric views as code, Q42 feed dashboards"],
  [251, "Cloudflare edge, DNS, WAF, tunnel decision", "edgePlan", "Q66 and Q72 checklist proven item by item; gate: domain"],
  [255, "Beta cohort: 50 founding users recruited, price lock recorded", "betaCohortPlan", "founding flag, badge promise 21, support windows staffed"],
  [256, "Beta consent: logging, retention and chat evaluation use stated", "betaConsentPlan", "Q93 beta terms signed at entry"],
  [257, "Quota and delay tuning from real beta use", "quotaPlan", "cost per query by tier Q50, JJC margin checked"],
  [258, "Support windows staffed per tier promise", "supportPlan", "rota, macros Q31, in-window percent measured Q12"],
  [273, "Launch claims pass claims and proof policy", "launchClaimPlan", "Q09 and Q10 evidence linked from every public number"],
].map(([id, title, fn, next]) => ({ id, title, fn, next, local: `app/beta-gaps/gaps.mjs ${fn}(), app/tests/beta-gaps.test.mjs` }));

// 105 Promise 16: night-before run at 22:00 WAT, closeout tier fence inside.
const TIERS = new Set(["free_trial", "jjc", "obong_owo", "odogwu"]);
export const earlyReportPlan = (bundle, tier) => {
  if (!TIERS.has(tier)) throw new Error(`unknown tier: ${tier}`);
  return { ...earlyReport(bundle, tier), runAtWat: "22:00", staleLabel: bundle.stale
    ? "Night-before board; odds may move." : "Night-before board." };
};

// 131 Q14: lower variance first; Lottery needs an explicit tap; exclusion holds.
export const harmOrder = (slips) => [...slips].sort((a, b) =>
  (Number.isFinite(a.variance) ? a.variance : Infinity) -
  (Number.isFinite(b.variance) ? b.variance : Infinity));
export const lotteryGate = ({ acknowledged }) => acknowledged === true
  ? { allowed: true } : { allowed: false, reason: "explicit lottery acknowledgement required" };
export const coolingOff = () => responsibleControls();

// 137 Q20: day-5 questions, interviews only with consent, FX guard at 10%.
export const pricingResearch = ({ joinedDay, todayDay, consented }) => {
  const due = todayDay - joinedDay >= 5;
  return { due, invite: due && consented === true, reviewCadence: "quarterly" };
};
export const fxGuard = (baseline, current) => {
  if (!(baseline > 0) || !Number.isFinite(current)) throw new RangeError("fx baseline must be positive");
  const movePct = Math.abs(current - baseline) / baseline * 100;
  return { movePct, review: movePct >= 10 };
};

// 146 Q29: plan only until the domain gate opens. No DNS is touched here.
const HOSTNAME = /^(?=.{1,253}$)([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/i;
export const emailPlan = ({ domain }) => ({
  gate: domain && HOSTNAME.test(domain) ? null : "domain (Q02)",
  subdomain: domain && HOSTNAME.test(domain) ? `mail.${domain}` : null,
  records: ["SPF", "DKIM", "DMARC"], dmarcStages: ["none", "quarantine", "reject"],
  secondProvider: "placeholder",
});
export const suppressBounce = (rows) => rows.filter((r) => r.hard)
  .map((r) => ({ email: r.email, suppressed: true, reason: "hard bounce" }));
export const unsubscribe = ({ email }) => ({ email, oneClick: true, header: "List-Unsubscribe-Post" });

// 154 Q37: one reset clock, 00:00 Africa/Lagos (UTC+1, no DST).
export function nextResetWat(from = new Date()) {
  const wat = new Date(from.getTime() + 3600e3);
  wat.setUTCHours(24, 0, 0, 0);
  return new Date(wat.getTime() - 3600e3);
}
export const stackPasses = (passes) => {
  if (passes.some((p) => !Number.isInteger(p.days) || p.days <= 0)) {
    throw new RangeError("pass days must be a positive integer");
  }
  return { totalDays: passes.reduce((n, p) => n + p.days, 0),
    queueRule: "passes run in purchase order" };
};
export const upgradeConversion = ({ from, to, daysLeft }) => ({
  from, to, daysLeft, snapshotDoors: ["web", "telegram"],
  note: "one entitlement snapshot serves both doors; auth slice owns the endpoint",
});

// 175 Q58: redacted replay fixture through the existing qqueue guard.
export function webhookReplay({ secret, now }) {
  const guard = new WebhookGuard({ secret });
  const body = JSON.stringify({ event: "redacted-fixture", ref: "[redacted]" });
  const mk = (ts, id) => ({ timestamp: ts, rawBody: body, signature: guard.sign(ts, body), eventId: id, now });
  return [guard.verify(mk(now, "evt-1")), guard.verify(mk(now, "evt-1")),
    guard.verify(mk(now - 10 * 60e3, "evt-2"))];
}

// 176 Q59: drill record. Key material never enters this module.
export const custodyDrill = ({ copies, kms, rehearsed }) => ({
  gate: kms === true ? null : "HSM or KMS if available",
  offlineCopies: copies, copiesOk: Number.isInteger(copies) && copies >= 2,
  runbook: ["detect", "freeze signing", "rotate", "republish fingerprint", "post-incident review"],
  rehearsedLocal: rehearsed === true,
});

// 180 Q63: schema must carry no credential fields; no MCP in subscriber path.
const CREDENTIAL_FIELDS = /password|passwd|pwd|secret|token|api[_-]?key|credential|private[_-]?key|bearer|session|cookie|otp|\bauth\b|pin\b/i;
export const adapterAttestation = ({ schema } = {}) => {
  const raw = Array.isArray(schema?.fields) ? schema.fields
    : schema && typeof schema === "object" ? Object.keys(schema) : [];
  const fields = raw.map((f) => typeof f === "string" ? f : f?.name).filter(Boolean);
  const hits = fields.filter((f) => CREDENTIAL_FIELDS.test(f));
  return { ok: fields.length > 0 && hits.length === 0, credentialFields: hits,
    isolated: true, mcpInSubscriberPath: false };
};

// 191 Q74: semantic watchdog. Alert when 06:30 WAT passes with no board,
// or a withheld board carries no cause. Reads state only, touches no pipeline.
export const boardWatchdog = ({ atWat, board }) => {
  const m = /^(\d{1,2}):(\d{2})$/.exec(atWat ?? "");
  if (!m || +m[1] > 23 || +m[2] > 59) throw new RangeError(`invalid atWat: ${atWat}`);
  const late = +m[1] * 60 + +m[2] >= 6 * 60 + 30;
  const hasBoard = board && (board.slips > 0 || board.slips?.length > 0 || board.withheld);
  const alert = Boolean(late && (!hasBoard ||
    (board.withheld && !String(board.withheldCause ?? "").trim())));
  return { alert, atWat, runbook: ["check run ledger", "read withheld cause", "manual re-run", "escalate if second miss"] };
};

// 214 Q97: boundary rule as a pure check CI can run over web and bot sources.
const FORBIDDEN_IMPORTS = /(?:from\s+|import\s*\(?\s*|require\s*\(\s*)['"](pg|mysql2?|mongodb|@supabase\/|stripe|paystack|@clerk\/)(?:['"/])/;
export function boundaryCheck(files) {
  const violations = files.filter((f) => /(^|\/)(web|bot)\//.test(f.path) && FORBIDDEN_IMPORTS.test(f.source))
    .map((f) => ({ path: f.path, rule: "web and bot use the shared policy package, never DB or provider SDKs" }));
  return { ok: violations.length === 0, violations };
}

// 218 Q101: Conventional Commits changelog and semantic tag shape.
export function changelog(subjects) {
  const out = { feat: [], fix: [], docs: [], other: [] };
  for (const s of subjects) {
    const m = s.match(/^(feat|fix|docs)(\([^)]*\))?!?:\s*(.+)$/);
    out[m ? m[1] : "other"].push(m ? m[3] : s);
  }
  return out;
}
export const validTag = (tag) => /^v\d+\.\d+\.\d+$/.test(tag);

// 219 Q102: fixed labels, severity SLA, support reference to issue link.
export const issueLabels = () => ["bug", "sev1", "sev2", "sev3", "support", "beta"];
export const issueSla = (sev) => {
  const hours = { sev1: 4, sev2: 24, sev3: 72 }[String(sev).toLowerCase()];
  if (!hours) throw new RangeError(`unknown severity: ${sev}`);
  return { sev, hours };
};
export const supportRefLink = (ref, url) => ({ ref, url, ok: /^SUP-\d+$/.test(ref) && /^https:\/\//.test(url) });

// 220 Q103: money-path test kinds and a weakened-assertion flag for diffs.
export const moneyPathPlan = () => ({
  kinds: ["property", "mutation", "contract", "visual", "playwright"],
  flows: ["billing dispute end-to-end", "Pidgin support routing"],
});
export const weakenedTestFlag = (diff) => {
  const removedStrong = /^-\s*.*assert\.(equal|deepEqual|throws)/m.test(diff);
  const addedStrong = /^\+\s*.*assert\.(equal|deepEqual|throws)/m.test(diff);
  return { flagged: removedStrong && !addedStrong };
};

// 221 Q104: baseline gate. Baseline entries need an owner and a burn-down date.
export function baselineGate({ baseline, failures }) {
  const ids = baseline.map((b) => {
    if (typeof b === "object" && (!b.owner || !b.date)) throw new Error("baseline entry needs owner and date");
    return typeof b === "object" ? b.id : b;
  });
  const newFailures = failures.filter((f) => !ids.includes(f));
  return { ok: newFailures.length === 0, newFailures };
}

// 225 Q108: matrix rows only. Proven stays false until real devices run it.
export const deviceMatrix = (rc) => ({
  rc, proven: false, gate: "real devices per release candidate",
  rows: ["android-low", "android-mid", "iphone-safari", "desktop-chrome"]
    .map((device) => ({ device, checks: ["home", "board", "chat", "paywall"], result: null })),
});

// 235 Q118: offline spike measurement. No public claim from a spike.
export const conversionSpike = (runs) => ({
  measured: runs.length, ok: runs.filter((r) => r.ok).length,
  directions: [...new Set(runs.map((r) => r.direction))], publicClaim: false,
});

// 244 Umami: consent first, local outbox only, nothing sent from here.
export const umamiEvent = ({ consent, name }) => consent === true
  ? { sent: false, queued: false, name, reason: "analytics_not_configured", note: "nothing queued; live send needs consent-gated deploy" }
  : { sent: false, queued: false, name, note: "no tracking before consent" };

// 245 Clarity: closeout consent gate plus masking proof list.
export const clarityPlan = ({ consent, projectId }) => {
  const tag = clarityTag({ consent: consent === true, projectId });
  return { load: !!tag.script, script: tag.script, consentGated: true,
    masking: ["strict masking on", "inputs masked", "board codes masked"] };
};

// 246 Metabase: metric views as code from closeout, feed named.
export const metabasePlan = () => metabaseViews().map((v) => ({ ...v, feed: "Q42 metric views" }));

// 251 Cloudflare: closeout edge checklist, domain gate named.
export const edgePlan = (cfg = {}) => ({ gate: cfg.domain ? null : "domain", items: edgeChecklist(cfg) });

// 255 to 258 beta operations: closeout cores, honest counts.
export const betaCohortPlan = (members = []) => {
  return { max: 50, recruited: Math.min(members.length, 50),
    overCapacity: members.length > 50, foundingFlag: true,
    priceLock: "recorded at join", supportWindows: supportRota().windows };
};
export const betaConsentPlan = (userId, consented) => consented === true
  ? { ...betaConsent(userId), consented: true, signedTermsGate: "Q93 beta terms signed at entry" }
  : { userId, consented: false, signedTermsGate: "Q93 beta terms signed at entry" };
export const quotaPlan = (usage) => quotaTuning(usage).map((row, i) => ({
  ...row,
  costPerQuery: usage[i].queries > 0 ? row.costPerQuery : null,
  marginOk: usage[i].cost >= 0 && usage[i].revenue > usage[i].cost,
}));
export const supportPlan = (tickets = []) => ({
  ...supportRota(),
  inWindowPct: tickets.length ? Math.round(tickets.filter((t) => t.inWindow).length / tickets.length * 100) : null,
});

// 273 Launch claims: closeout gate plus an evidence link on every number.
export const launchClaimPlan = (claims) => launchClaims(claims)
  .map((c) => ({ ...c, publishable: c.publishable && typeof c.sample === "number" && /^https:\/\//.test(c.evidenceUrl ?? "") }));
