// The seven former decision-blocker items, all approved by the owner
// 17 Dec 2026 as part of the 62-decision queue. One source of truth so
// docs, gates and reports cannot drift back to "awaiting decision".
// Approved is not done: each item names its next real blocker.

export const DECISIONS = Object.freeze([
  { id: "xG", status: "approved", nextBlocker: "live data/board",
    decision: "No real xG in reachable free endpoints and no paid credit. APWin shadow only, labelled shadow, never on a live slip. Absent data reads Not publicly available, never invented." },
  { id: "Q11", status: "approved", nextBlocker: "deploy/hosting",
    decision: "Beta cut: live scores in from day one (supersedes the earlier deferral). Deferred: audio, community, direct X posting, heavy strategy search." },
  { id: "Q12", status: "approved", nextBlocker: "money/beta",
    decision: "Beta exit by numbers: the scorecard thresholds in scorecard.mjs stand as approved. Unknown metric blocks exit. Real metrics fed daily in beta." },
  { id: "Q18", status: "approved", nextBlocker: "live data/board",
    decision: "Football only until the trigger: 30 scored days with positive closing-line value, calibration fitted, licensed basketball source proven. No date promised." },
  { id: "Q21", status: "approved", nextBlocker: "ops proof",
    decision: "Moat is honesty in public: every fixture analysed, reasoning under every pick, scored record against claimed confidence, honest billing, no bookmaker affiliate income." },
  { id: "Q66", status: "approved", nextBlocker: "deploy/hosting",
    decision: "Admin via Cloudflare Tunnel plus Access, never public, no inbound ports. Headscale is the recorded fallback." },
  { id: "Q118", status: "approved", nextBlocker: "ops proof",
    decision: "Delivery order: Phase 0a unblock, local rails first, conversion spike offline, beta, crypto Phase 2b. Site and backend live as soon as ready." },
].map(Object.freeze));

export const BETA_SCOPE = Object.freeze({
  inBeta: Object.freeze(["daily board", "slip codes", "live scores", "conversion preview",
    "trial pick", "passes", "dashboard", "responsible betting controls", "billing trust screens"]),
  deferred: Object.freeze(["audio", "community", "direct X posting", "heavy strategy search"]),
});

export function basketballTrigger(m = {}) {
  const evidence = m && typeof m === "object" && !Array.isArray(m) ? m : {};
  const checks = {
    // A count of scored days is a whole number or it is not evidence.
    // Text, fractions and Infinity must not open a new sport.
    scoredDays30: Number.isInteger(evidence.scoredDays) && evidence.scoredDays >= 30,
    clvPositive: evidence.clvPositive === true,
    calibrationFitted: evidence.calibrationFitted === true,
    licensedSource: evidence.licensedSource === true,
  };
  return { met: Object.values(checks).every(Boolean), checks };
}

export function xgLabel(covered, total) {
  const measured = Number.isInteger(covered) && Number.isInteger(total)
    && total > 0 && covered >= 0 && covered <= total;
  if (!measured) return "xG coverage not measured: Not publicly available for these fixtures. APWin shadow only, no xG slip ships on absent data.";
  if (!covered) return `xG coverage 0 of ${total}: Not publicly available for these fixtures. APWin shadow only, no xG slip ships on absent data.`;
  return `xG coverage ${covered} of ${total} fixtures (APWin shadow, labelled, not on live slips).`;
}

export const DELIVERY_ORDER = Object.freeze(
  ["phase-0a-unblock", "local-rails", "conversion-spike-offline", "beta", "crypto-2b"]);

export function deliveryOrderValid(steps) {
  if (!Array.isArray(steps) || !steps.length) return false;
  const idx = steps.map((s) => DELIVERY_ORDER.indexOf(s));
  return idx.every((v, i) => v >= 0 && (i === 0 || v > idx[i - 1]));
}
