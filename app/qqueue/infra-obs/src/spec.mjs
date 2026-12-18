// Q64-Q66, Q70-Q72: host spec, CI images, tunnel decision, preview
// environments, supply chain, edge checklist. Data plus pure validators.
// Every value that needs a real host, account or secret is a PLACEHOLDER
// string. betaBlockers() lists them; nothing here provisions anything.

export const PLACEHOLDER = "PLACEHOLDER";

// Q64 reproducible host spec. One small host class for beta; scale by
// measurement (Q76 load budget), not by guess.
export const HOST_SPEC = {
  id: "beta-host-v1",
  provider: "hetzner-frankfurt (placeholder, spend not pre-approved)",
  runtime: "coolify-recommended-pending-approval", // Q64 option A vs systemd
  patchSla: { osSecurityUpdates: "automatic", frameworkCriticalHours: 24, highDays: 7 },
  snapshotCadence: "weekly",
  rebuild: "one-command from host-as-code",
  exitTrigger: "patching effort over agreed hours per month moves web tier to managed host",
  os: "debian-12",
  arch: "x86_64",
  vcpu: 2,
  ramGb: 4,
  diskGb: 40,
  node: "22.x",
  timezone: "Africa/Lagos",
  inboundPorts: [], // outbound-only, see Q66 tunnel decision
  provisioning: "scripted-from-clean-image",
  configSource: "version-controlled, no hand edits on the host",
  hostAddress: PLACEHOLDER,
};

export function validateHostSpec(spec = HOST_SPEC) {
  const errors = [];
  if (!spec || typeof spec !== "object") return { ok: false, errors: ["host spec missing"] };
  if (!spec.id) errors.push("id missing");
  // Sizes must be real numbers: a string "99" coerces past a bare >=
  // check and would size a host on a typo.
  if (!(typeof spec.vcpu === "number" && spec.vcpu >= 1)) errors.push("vcpu must be at least 1");
  if (!(typeof spec.ramGb === "number" && spec.ramGb >= 2)) errors.push("ramGb must be at least 2");
  if (!(typeof spec.diskGb === "number" && spec.diskGb >= 20)) errors.push("diskGb must be at least 20");
  if (spec.timezone !== "Africa/Lagos") errors.push("timezone must be Africa/Lagos (WAT)");
  if (!Array.isArray(spec.inboundPorts) || spec.inboundPorts.length !== 0) {
    errors.push("inbound ports must stay closed; use the tunnel (Q66)");
  }
  if (typeof spec.node !== "string" || !/^\d+\.x$/.test(spec.node)) {
    errors.push("node must pin a major line like 22.x");
  }
  return { ok: errors.length === 0, errors };
}

// Q65 CI images. Pinned by digest, never by floating tag. The zero digest
// is a placeholder and fails the beta gate until a real digest is pinned.
export const CI_IMAGES = [
  { name: "node-ci", image: "node:22-bookworm-slim", digest: `sha256:${"0".repeat(64)}` },
  { name: "postgres-ci", image: "postgres:16-bookworm", digest: `sha256:${"0".repeat(64)}` },
];

export function validateCiImages(images = CI_IMAGES) {
  const errors = [];
  const placeholders = [];
  // An empty list proves nothing: no pinned image, no pass.
  if (!Array.isArray(images) || images.length === 0) {
    return { ok: false, errors: ["no CI images pinned"], placeholders };
  }
  for (const img of images) {
    const name = img?.name || "(unnamed)";
    if (!img?.name) errors.push("CI image name missing");
    if (typeof img?.image !== "string" || !img.image) errors.push(`${name}: image missing`);
    if (!/^sha256:[0-9a-f]{64}$/.test(img?.digest ?? "")) errors.push(`${name}: digest must be sha256 plus 64 hex chars`);
    if (typeof img?.image === "string" && /:latest$/.test(img.image)) errors.push(`${name}: floating latest tag banned`);
    if (img?.digest === `sha256:${"0".repeat(64)}`) placeholders.push(name);
  }
  return { ok: errors.length === 0, errors, placeholders };
}

// Q66 tunnel decision (placeholder decision, pending owner approval and a host).
// Outbound-only tunnel so the host opens no inbound ports. Revisit if
// latency from Nigeria or provider terms make it the wrong trade.
// Frozen: betaBlockers() reads this record, so a caller must not be
// able to approve the tunnel or clear its placeholders in place.
export const TUNNEL_DECISION = Object.freeze({
  status: "placeholder-pending-approval",
  choice: "cloudflare-tunnel-plus-access (Q66 recommended, reversal of headscale choice)",
  rejected: Object.freeze(["open inbound ports on the host", "public admin panel", "headscale unless non-HTTP shell access is needed"]),
  rationale: Object.freeze([
    "no inbound attack surface on a single beta host",
    "works behind NAT and on a home or office line for local beta",
    "TLS terminates at the edge; origin stays private",
  ]),
  revisitTriggers: Object.freeze(["p95 added latency over 150ms from Lagos", "provider terms change", "multi-host deploy"]),
  tunnelToken: PLACEHOLDER, // secret: Secure Vault only, never in this repo
  publicHostname: PLACEHOLDER,
});

const TUNNEL_STATUSES = new Set(["placeholder-pending-approval", "approved"]);
const PUBLIC_HOSTNAME = /^(?=.{1,253}$)([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/i;

export function validateTunnelDecision(decision = TUNNEL_DECISION) {
  const errors = [];
  const placeholders = [];
  if (!decision || typeof decision !== "object" || Array.isArray(decision)) {
    return { ok: false, errors: ["tunnel decision missing"], placeholders };
  }
  if (!TUNNEL_STATUSES.has(decision.status)) {
    errors.push("status must be placeholder-pending-approval or approved");
  }
  if (typeof decision.choice !== "string" || !decision.choice.includes("tunnel-plus-access")) {
    errors.push("choice must keep tunnel plus access; open inbound ports stay rejected (Q66)");
  }
  // The token is a secret. Only the placeholder may sit in this repo,
  // and a real value is refused without ever being echoed back.
  if (decision.tunnelToken === PLACEHOLDER) placeholders.push("tunnelToken");
  else errors.push("tunnelToken must stay PLACEHOLDER in the repo; the secret lives in Secure Vault");
  if (decision.publicHostname === PLACEHOLDER) placeholders.push("publicHostname");
  else if (typeof decision.publicHostname !== "string" || !PUBLIC_HOSTNAME.test(decision.publicHostname)
    || decision.publicHostname.toLowerCase().endsWith(".local")) {
    errors.push("publicHostname must be a bare public hostname, no scheme, port or path");
  }
  return { ok: errors.length === 0, errors, placeholders };
}

// Q70 preview environments. One per branch, synthetic data only, short TTL.
export const PREVIEW_POLICY = {
  naming: "preview-<branch-slug>",
  perPullRequest: true,
  database: "neon-branch-per-preview (placeholder)",
  staging: "persistent, synthetic data, provider test modes",
  ttlHours: 72,
  data: "synthetic-seed-only, no production data or keys outside production",
  secrets: "preview-scoped placeholders, never production values",
  teardown: "automatic at TTL or branch delete, whichever is first",
  maxConcurrent: 3,
};

export function previewName(branch) {
  const slug = String(branch).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  if (!slug) throw new Error("branch slug empty");
  return `preview-${slug}`;
}

export function previewExpired(createdAtIso, nowIso, ttlHours = PREVIEW_POLICY.ttlHours) {
  // A NaN TTL compares false against every age, so the preview would
  // never expire. Refuse it instead of keeping the preview alive.
  if (!Number.isFinite(ttlHours) || ttlHours <= 0) {
    throw new Error("ttlHours must be a finite number above 0");
  }
  const ageMs = Date.parse(nowIso) - Date.parse(createdAtIso);
  if (Number.isNaN(ageMs)) throw new Error("bad timestamp");
  return ageMs >= ttlHours * 3600_000;
}

// Q71 supply chain. Gates a release must pass; checked locally as data.
export const SUPPLY_CHAIN_GATES = [
  { id: "lockfile-committed", required: true },
  { id: "actions-pinned-by-sha", required: true },
  { id: "images-pinned-by-digest", required: true },
  { id: "sbom-generated", required: true },
  { id: "dependency-scan-clean-or-waived", required: true },
  { id: "no-install-scripts-from-untrusted-packages", required: true },
  { id: "no-pull-request-target-untrusted", required: true },
  { id: "minimal-ci-permissions-oidc-short-lived", required: true },
  { id: "min-package-age-7d-lifecycle-scripts-off", required: true },
  { id: "secret-scan-and-image-scan-blocking", required: true },
  { id: "patch-sla-critical-24h-high-7d", required: true },
  { id: "blue-green-health-gated-auto-rollback", required: true },
  { id: "expand-migrate-contract-migrations", required: true },
  { id: "provenance-attestation", required: false },
];

export function checkSupplyChain(evidence) {
  // Only a true boolean is evidence. The string "false" is truthy and
  // must not pass a gate it says failed.
  const missing = SUPPLY_CHAIN_GATES
    .filter((g) => g.required && evidence?.[g.id] !== true)
    .map((g) => g.id);
  return { ok: missing.length === 0, missing };
}

// Q72 edge checklist. Each item needs an owner and a state before beta.
export const EDGE_CHECKLIST = [
  "dnssec",
  "caa-records",
  "always-https-tls-1-2-plus",
  "staged-hsts",
  "security-headers",
  "managed-waf",
  "rate-limit-auth-webhook-chat",
  "turnstile-signup-trial-password",
  "request-size-limit",
  "cache-static-assets-only",
  "never-cache-board-or-account-pages",
  "origin-only-via-tunnel",
  "webhook-ip-allowlist-where-published",
].map((id) => ({ id, owner: PLACEHOLDER, state: "todo" }));

export function checkEdgeChecklist(items = EDGE_CHECKLIST) {
  const list = Array.isArray(items) ? items : [];
  // Every required item must be present. An empty or trimmed list
  // used to read as fully done, which waves the beta gate through.
  const present = new Set(list.map((i) => i?.id));
  const missing = EDGE_CHECKLIST.map((i) => i.id).filter((id) => !present.has(id));
  const open = [...missing, ...list.filter((i) => i?.state !== "done").map((i) => i?.id ?? "(unnamed)")];
  const unowned = list
    .filter((i) => !i?.owner || i.owner === PLACEHOLDER)
    .map((i) => i?.id ?? "(unnamed)");
  return { ok: open.length === 0 && unowned.length === 0, open, unowned };
}

// One gate that names every placeholder blocking a real beta deploy.
// Local work is done when this list is the only thing left, and every
// item on it needs the owner (hosting, money or secrets), not code.
export function betaBlockers(tunnelDecision = TUNNEL_DECISION) {
  const blockers = [];
  if (HOST_SPEC.hostAddress === PLACEHOLDER) blockers.push("Q64 host not provisioned (hosting decision and spend)");
  for (const name of validateCiImages().placeholders) blockers.push(`Q65 CI image digest not pinned: ${name}`);
  const tunnel = validateTunnelDecision(tunnelDecision);
  for (const error of tunnel.errors) blockers.push(`Q66 tunnel decision invalid: ${error}`);
  if (tunnelDecision?.status !== "approved") blockers.push("Q66 tunnel decision not approved");
  if (tunnel.placeholders.includes("tunnelToken")) blockers.push("Q66 tunnel token not in Secure Vault (secret)");
  if (tunnel.placeholders.includes("publicHostname")) blockers.push("Q66 tunnel public hostname not set");
  const edge = checkEdgeChecklist();
  if (!edge.ok) blockers.push(`Q72 edge checklist open: ${edge.open.length} items, ${edge.unowned.length} unowned`);
  return blockers;
}

// Q65 release model: CI builds the image, host only pulls by digest.
// Rollback is the previous digest. Host never builds.
export function validateRelease(release) {
  const errors = [];
  const zero = `sha256:${"0".repeat(64)}`;
  if (!/^sha256:[0-9a-f]{64}$/.test(release?.digest ?? "") || release?.digest === zero) {
    errors.push("release digest missing, malformed or still the placeholder");
  }
  if (release?.builtOn !== "ci") errors.push("image must be built on CI, never on the host");
  // The rollback target must be a real digest too. Rolling back to a
  // garbage string fails at the worst moment, mid-incident.
  if (!/^sha256:[0-9a-f]{64}$/.test(release?.previousDigest ?? "") || release?.previousDigest === zero) {
    errors.push("previous digest required for rollback, as a real sha256 digest");
  }
  if (release?.digest && release.digest === release?.previousDigest) {
    errors.push("digest must differ from previous digest");
  }
  return { ok: errors.length === 0, errors, rollbackTo: release?.previousDigest ?? null };
}
