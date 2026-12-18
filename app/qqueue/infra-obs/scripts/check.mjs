// Local beta-readiness check. Prints what is valid locally and the
// placeholder blockers that need the owner (hosting, money, secrets).
// Exit 0 means local config is coherent; blockers are reported, not hidden.
import { validateHostSpec, validateCiImages, validateTunnelDecision, betaBlockers } from "../src/spec.mjs";
import { checkRecovery, checkVendorExit } from "../src/ops.mjs";
import { validateAlertRules, gameDaysDue } from "../src/observability.mjs";

const now = new Date().toISOString();
const host = validateHostSpec();
const images = validateCiImages();
const tunnel = validateTunnelDecision();
const recovery = checkRecovery(undefined, now);
const vendors = checkVendorExit();
const alerts = validateAlertRules();

console.log(`Q64 host spec valid: ${host.ok}${host.errors.length ? " " + host.errors.join("; ") : ""}`);
console.log(`Q65 CI images well-formed: ${images.ok}; unpinned placeholders: ${images.placeholders.join(", ") || "none"}`);
console.log(`Q66 tunnel decision valid: ${tunnel.ok}; placeholders: ${tunnel.placeholders.join(", ") || "none"}`);
console.log(`Q75 recovery: ${recovery.ok ? "ok" : recovery.problems.join("; ")}`);
console.log(`Q77 vendor exit complete: ${vendors.ok}; export untested: ${vendors.untested.join(", ")}`);
console.log(`Q82 alert rules valid: ${alerts.ok}; game days due: ${gameDaysDue({}, now).join(", ")}`);
console.log("Beta blockers (need the owner: hosting, money or secrets):");
for (const b of betaBlockers()) console.log(`- ${b}`);
if (!host.ok || !images.ok || !tunnel.ok || !alerts.ok) process.exit(1);
