// Docker and Coolify config correctness without a server (DEPLOY65).
// Pure checks over file text, so CI and localhost prove the shape
// before buy day. It never builds, pulls or contacts a host.
import { readFileSync } from "node:fs";

const DIGEST = /^sha256:[0-9a-f]{64}$/;
export const isPinnedDigest = (d) =>
  DIGEST.test(String(d ?? "")) && d !== `sha256:${"0".repeat(64)}`;

export function validateDeployConfig(input = {}) {
  const problems = [];
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    return { ok: false, problems: ["deploy config input must be an object"] };
  }
  let { dockerfile = "", compose = "", dockerignore = "", manifest = null } = input;
  for (const [name, value] of [["dockerfile", dockerfile], ["compose", compose], ["dockerignore", dockerignore]]) {
    if (typeof value !== "string") problems.push(`${name} must be file text`);
  }
  if (typeof dockerfile !== "string") dockerfile = "";
  if (typeof compose !== "string") compose = "";
  if (typeof dockerignore !== "string") dockerignore = "";
  // The last USER wins in Docker, so an early USER node proves
  // nothing if a later line switches back to root.
  const users = [...dockerfile.matchAll(/^USER\s+(\S+)\s*$/gm)].map((m) => m[1]);
  if (users.at(-1) !== "node") problems.push("image must run as non-root USER node");
  if (/GOAT_ENV=production|NODE_ENV=production/.test(dockerfile)
    || /^ENV\s+.*\b(GOAT_ENV|NODE_ENV)\s+production\b/m.test(dockerfile)) problems.push("production must not be baked into the image");
  if (/^HEALTHCHECK\s+NONE\b/mi.test(dockerfile)) problems.push("image healthcheck must not be disabled with HEALTHCHECK NONE");
  // ADD can fetch a remote file or unpack a tarball past the
  // build-context exclusions. The image copies app/ and nothing else.
  if (/^ADD\s/m.test(dockerfile)) problems.push("image must COPY, never ADD");
  if (!/HEALTHCHECK[\s\S]*127\.0\.0\.1:8788\/health/.test(dockerfile)) problems.push("image healthcheck must hit 127.0.0.1:8788/health");
  if (/COPY\s+\.\s/.test(dockerfile)) problems.push("image must not copy the whole build context");
  if (!/GOAT_ENV:\s*"staging"/.test(compose)) problems.push("compose must default GOAT_ENV staging");
  // Staging is public: local stand-ins, simulate, live keys and
  // placeholder values must never ride into the compose file, and a
  // second GOAT_ENV line must not override the staging default.
  if ((compose.match(/^\s+GOAT_ENV:/gm) || []).length !== 1) problems.push("compose must set GOAT_ENV exactly once");
  if (/GOAT_ALLOW_SIMULATE\s*[:=]\s*["']?(1|true|yes|on)/i.test(compose)) problems.push("compose must not enable simulate in staging");
  if (/\b(GOAT_LOCAL_WEBHOOK_SECRET|GOAT_LOCAL_CONFIRM_SECRET|GOAT_TEST_EMAIL|GOAT_TEST_CLERK_SESSION_ID|PAYSTACK_HELPER_PATH|LEDGER_KEY|PROMISES_CONFIRM_SECRET)\s*[:=]/.test(compose)) problems.push("compose must not carry local-only env names");
  if (/^\s*-\s*["']?GOAT_ENV=/m.test(compose)) problems.push("compose must set GOAT_ENV exactly once");
  // A local env file would carry workstation secrets onto the host.
  // Coolify secrets are the only env source beside this file.
  if (/^\s+env_file:/m.test(compose)) problems.push("compose must not load an env_file; Coolify secrets only");
  // A prebuilt image bypasses every Dockerfile check above.
  if (/^\s+image:/m.test(compose)) problems.push("compose must build from deploy/Dockerfile, never pull a prebuilt image");
  if (!/^\s+context:\s*\.\.\s*$/m.test(compose) || !/^\s+dockerfile:\s*deploy\/Dockerfile\s*$/m.test(compose)) problems.push("compose build must use the repo root context and deploy/Dockerfile");
  if (!/^\s+restart:\s*["']?unless-stopped["']?\s*$/m.test(compose)) problems.push("compose restart must be unless-stopped");
  if (/^\s+disable:\s*["']?true["']?\s*$/m.test(compose) || /test:\s*\[\s*["']NONE["']/.test(compose)) problems.push("compose healthcheck must not be disabled");
  // Duplicate keys read differently across YAML parsers. A second
  // read_only line must not quietly undo the first.
  for (const key of ["read_only", "restart", "privileged", "network_mode", "stop_grace_period"]) {
    if ((compose.match(new RegExp(`^\\s+${key}:`, "gm")) || []).length > 1) problems.push(`compose must set ${key} exactly once`);
  }
  if (/sk_live_|pk_live_|local-placeholder/.test(compose)) problems.push("compose must not carry live keys or placeholder secrets in staging");
  if (/^\s+privileged:\s*["']?true["']?\s*$/m.test(compose)) problems.push("compose must not run privileged");
  if (/^\s+network_mode:\s*["']?host/m.test(compose)) problems.push("compose must not use host networking");
  if (/^\s+cap_add:/m.test(compose)) problems.push("compose must not add Linux capabilities");
  if (/^\s+-\s*\/(?!tmp\b)[^\s:]*:/m.test(compose)
    || /^\s+-\s*["']\/(?!tmp\b)/m.test(compose)
    || /^\s+-?\s*type:\s*["']?bind\b/m.test(compose)) problems.push("compose must not bind-mount host paths; state lives on app-data");
  if (/^\s+ports:/m.test(compose)) problems.push("compose must expose, not publish, ports; Coolify owns the edge");
  if (!/app-data:\/data/.test(compose)) problems.push("compose must mount app-data at /data");
  if (/admin/i.test(compose.replace(/#.*$/gm, ""))) problems.push("admin must never be a public compose service");
  if (/(SECRET|TOKEN|PASSWORD|_KEY)\s*:\s*["']?[A-Za-z0-9_\-]{8,}/.test(compose)) problems.push("compose must not carry a secret value");
  // A default inside interpolation is a hardcoded value wearing a
  // variable costume. Plain pass-through with no default is fine.
  if (/\$\{[A-Z][A-Z0-9_]*:?-/.test(compose)) problems.push("compose must not carry a secret value as an interpolation default");
  if (/[a-z][a-z0-9+.-]*:\/\/[^/\s:@"']+:[^/\s:@"']+@/.test(compose)) problems.push("compose must not carry a credential inside a URL");
  if (!/read_only:\s*true/.test(compose)) problems.push("compose root filesystem must be read_only; state lives on /data");
  if (!/tmpfs:[\s\S]*?-\s*\/tmp\b/.test(compose)) problems.push("compose must give the read-only container a tmpfs /tmp");
  if (!/cap_drop:[\s\S]*?-\s*ALL\b/.test(compose)) problems.push("compose must drop all Linux capabilities");
  if (!/no-new-privileges:true/.test(compose)) problems.push("compose must set no-new-privileges");
  if (!/max-size:\s*["']?[1-9][0-9]*[kmg]["']?/i.test(compose) || !/max-file:\s*["']?[1-9]/.test(compose)) problems.push("compose logs must rotate with max-size and max-file");
  // Graceful stop: the app drains for up to 8s after SIGTERM, so
  // compose grace must cover it, and the image CMD must be exec
  // form or a shell sits at PID 1 and swallows the stop signal.
  const grace = compose.match(/^\s+stop_grace_period:\s*["']?(\d+)(s|m)["']?\s*$/m);
  const graceSeconds = grace ? Number(grace[1]) * (grace[2] === "m" ? 60 : 1) : 0;
  if (graceSeconds < 10) problems.push("compose stop_grace_period must be at least 10s to cover the 8s drain");
  if (!/^CMD \["node", "app\/public-app\/server\.mjs"\]$/m.test(dockerfile)) problems.push("image CMD must be exec form so the stop signal reaches node");
  for (const need of [".git", ".env", "**/.env", "**/.env.*", "files", "worktrees"]) {
    if (!dockerignore.split(/\r?\n/).includes(need)) problems.push(`.dockerignore must exclude ${need}`);
  }
  if (manifest !== null && (typeof manifest !== "object" || Array.isArray(manifest))) {
    problems.push("rollback manifest must be an object");
  } else if (manifest !== null) {
    if (!isPinnedDigest(manifest.currentDigest)) problems.push("manifest currentDigest must be a pinned sha256 digest");
    if (!isPinnedDigest(manifest.previousDigest)) problems.push("manifest previousDigest must be a pinned sha256 digest for rollback");
    if (manifest.currentDigest && manifest.currentDigest === manifest.previousDigest) problems.push("rollback digest must differ from current digest");
    if (manifest.image && !/@sha256:[0-9a-f]{64}$/.test(manifest.image)) problems.push("manifest image must be pinned by digest, never a floating tag");
  }
  return { ok: problems.length === 0, problems };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const root = new URL("..", import.meta.url).pathname;
  const read = (p) => readFileSync(root + p, "utf8");
  const manifest = process.argv[2] ? JSON.parse(readFileSync(process.argv[2], "utf8")) : null;
  const r = validateDeployConfig({
    dockerfile: read("deploy/Dockerfile"),
    compose: read("deploy/docker-compose.coolify.yml"),
    dockerignore: read(".dockerignore"),
    manifest,
  });
  console.log(r.ok ? "deploy config ok: non-root, staging, volume, healthcheck, no public admin, no secret values" : r.problems.join("\n"));
  process.exit(r.ok ? 0 : 1);
}
