// Local beta-readiness check. Prints what is valid locally and every
// blocker that needs the owner (hosting, money, secrets, drills).
// Exit 0 means every printed check is ok and no blocker remains. A
// printed failure or a listed blocker exits 1, so wiring this script
// into a gate can never read green over a known gap.
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { validateHostSpec, validateCiImages, validateTunnelDecision, betaBlockers } from "../src/spec.mjs";
import { checkRecovery, checkVendorExit } from "../src/ops.mjs";
import { validateAlertRules, gameDaysDue } from "../src/observability.mjs";

// betaBlockers() covers Q64 to Q72. The recovery, vendor and game day
// blockers are added here, where those checks already run, so the list
// a reader acts on names every open item the script printed. Missing
// or malformed inputs read as blockers, never as clear.
export function collectBlockers({ beta, recovery, vendors, gameDays } = {}) {
  const blockers = Array.isArray(beta) ? [...beta] : ["beta blocker list unreadable"];
  const problems = Array.isArray(recovery?.problems) ? recovery.problems : null;
  if (!problems || (recovery.ok !== true && problems.length === 0)) {
    blockers.push("Q75 recovery: check result unreadable");
  } else {
    for (const problem of problems) blockers.push(`Q75 recovery: ${problem}`);
  }
  const incomplete = Array.isArray(vendors?.incomplete) ? vendors.incomplete : null;
  const untested = Array.isArray(vendors?.untested) ? vendors.untested : null;
  if (!incomplete || !untested) {
    blockers.push("Q77 vendor exit: check result unreadable");
  } else {
    for (const name of incomplete) blockers.push(`Q77 vendor exit incomplete: ${name}`);
    for (const name of untested) blockers.push(`Q77 vendor export untested: ${name}`);
  }
  if (!Array.isArray(gameDays)) {
    blockers.push("Q82 game days: check result unreadable");
  } else {
    for (const name of gameDays) blockers.push(`Q82 game day due: ${name}`);
  }
  return blockers;
}

const CHECK_KEYS = ["host", "images", "tunnel", "recovery", "vendors", "alerts"];

export function checkExitCode(checks, blockers) {
  if (!checks || typeof checks !== "object" || !Array.isArray(blockers)) return 1;
  if (blockers.length > 0) return 1;
  return CHECK_KEYS.every((key) => checks[key]?.ok === true) ? 0 : 1;
}

function main() {
  const now = new Date().toISOString();
  const host = validateHostSpec();
  const images = validateCiImages();
  const tunnel = validateTunnelDecision();
  const recovery = checkRecovery(undefined, now);
  const vendors = checkVendorExit();
  const alerts = validateAlertRules();
  const gameDays = gameDaysDue({}, now);
  const blockers = collectBlockers({ beta: betaBlockers(), recovery, vendors, gameDays });

  console.log(`Q64 host spec valid: ${host.ok}${host.errors.length ? " " + host.errors.join("; ") : ""}`);
  console.log(`Q65 CI images well-formed: ${images.ok}; unpinned placeholders: ${images.placeholders.join(", ") || "none"}`);
  console.log(`Q66 tunnel decision valid: ${tunnel.ok}; placeholders: ${tunnel.placeholders.join(", ") || "none"}`);
  console.log(`Q75 recovery: ${recovery.ok ? "ok" : recovery.problems.join("; ")}`);
  console.log(`Q77 vendor exit complete: ${vendors.ok}; incomplete: ${vendors.incomplete.join(", ") || "none"}; export untested: ${vendors.untested.join(", ") || "none"}`);
  console.log(`Q82 alert rules valid: ${alerts.ok}; game days due: ${gameDays.join(", ") || "none"}`);
  console.log("Beta blockers (need the owner: hosting, money, secrets or drills):");
  for (const b of blockers) console.log(`- ${b}`);
  process.exit(checkExitCode({ host, images, tunnel, recovery, vendors, alerts }, blockers));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) main();
