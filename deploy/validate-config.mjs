// Docker and Coolify config correctness without a server (DEPLOY65).
// Pure checks over file text, so CI and localhost prove the shape
// before buy day. It never builds, pulls or contacts a host.
import { readFileSync } from "node:fs";

const DIGEST = /^sha256:[0-9a-f]{64}$/;
export const isPinnedDigest = (d) =>
  DIGEST.test(String(d ?? "")) && d !== `sha256:${"0".repeat(64)}`;

export function validateDeployConfig({ dockerfile = "", compose = "", dockerignore = "", manifest = null } = {}) {
  const problems = [];
  if (!/^USER node$/m.test(dockerfile)) problems.push("image must run as non-root USER node");
  if (/GOAT_ENV=production|NODE_ENV=production/.test(dockerfile)) problems.push("production must not be baked into the image");
  if (!/HEALTHCHECK[\s\S]*127\.0\.0\.1:8788\/health/.test(dockerfile)) problems.push("image healthcheck must hit 127.0.0.1:8788/health");
  if (/COPY\s+\.\s/.test(dockerfile)) problems.push("image must not copy the whole build context");
  if (!/GOAT_ENV:\s*"staging"/.test(compose)) problems.push("compose must default GOAT_ENV staging");
  // Staging is public: local stand-ins, simulate, live keys and
  // placeholder values must never ride into the compose file, and a
  // second GOAT_ENV line must not override the staging default.
  if ((compose.match(/^\s+GOAT_ENV:/gm) || []).length !== 1) problems.push("compose must set GOAT_ENV exactly once");
  if (/GOAT_ALLOW_SIMULATE\s*:\s*["']?(1|true|yes|on)/i.test(compose)) problems.push("compose must not enable simulate in staging");
  if (/\b(GOAT_LOCAL_WEBHOOK_SECRET|GOAT_LOCAL_CONFIRM_SECRET|GOAT_TEST_EMAIL|GOAT_TEST_CLERK_SESSION_ID|PAYSTACK_HELPER_PATH|LEDGER_KEY|PROMISES_CONFIRM_SECRET)\s*:/.test(compose)) problems.push("compose must not carry local-only env names");
  if (/sk_live_|pk_live_|local-placeholder/.test(compose)) problems.push("compose must not carry live keys or placeholder secrets in staging");
  if (/^\s+privileged:\s*true/m.test(compose)) problems.push("compose must not run privileged");
  if (/^\s+network_mode:\s*["']?host/m.test(compose)) problems.push("compose must not use host networking");
  if (/^\s+cap_add:/m.test(compose)) problems.push("compose must not add Linux capabilities");
  if (/^\s+-\s*\/(?!tmp\b)[^\s:]*:/m.test(compose)) problems.push("compose must not bind-mount host paths; state lives on app-data");
  if (/^\s+ports:/m.test(compose)) problems.push("compose must expose, not publish, ports; Coolify owns the edge");
  if (!/app-data:\/data/.test(compose)) problems.push("compose must mount app-data at /data");
  if (/admin/i.test(compose.replace(/#.*$/gm, ""))) problems.push("admin must never be a public compose service");
  if (/(SECRET|TOKEN|PASSWORD|_KEY)\s*:\s*["']?[A-Za-z0-9_\-]{8,}/.test(compose)) problems.push("compose must not carry a secret value");
  // A default inside interpolation is a hardcoded value wearing a
  // variable costume. Plain pass-through with no default is fine.
  if (/\$\{[A-Z][A-Z0-9_]*:?-/.test(compose)) problems.push("compose must not carry a secret value as an interpolation default");
  if (/[a-z][a-z0-9+.-]*:\/\/[^/\s:@"']+:[^/\s:@"']+@/.test(compose)) problems.push("compose must not carry a credential inside a URL");
  if (!/read_only:\s*true/.test(compose)) problems.push("compose root filesystem must be read_only; state lives on /data");
  // Resource bounds for the one shared 2 vCPU, 4 GB host: this
  // container may take at most a quarter of the RAM and half the
  // CPU, with no swap past the memory bound, so a leak or a busy
  // loop hurts this container and never Coolify or a neighbour.
  // Floors stop a bound so small the app boot-loops instead.
  const bytes = (v) => {
    const m = String(v ?? "").match(/^(\d+(?:\.\d+)?)([bkmg])$/i);
    return m ? Number(m[1]) * { b: 1, k: 1024, m: 1024 ** 2, g: 1024 ** 3 }[m[2].toLowerCase()] : NaN;
  };
  const field = (name) => compose.match(new RegExp(`^\\s+${name}:\\s*["']?([^"'\\s]+)["']?\\s*$`, "m"))?.[1];
  const mem = bytes(field("mem_limit"));
  if (!(mem >= 256 * 1024 ** 2 && mem <= 1024 ** 3)) problems.push("compose mem_limit must be between 256m and 1g on the shared 4 GB host");
  if (bytes(field("memswap_limit")) !== mem) problems.push("compose memswap_limit must equal mem_limit; no swap past the memory bound");
  const cpus = Number(field("cpus"));
  if (!(cpus > 0 && cpus <= 1)) problems.push("compose cpus must be above 0 and at most 1.0 on the shared 2 vCPU host");
  const pids = Number(field("pids_limit"));
  if (!(Number.isInteger(pids) && pids >= 32 && pids <= 512)) problems.push("compose pids_limit must be between 32 and 512");
  // Bare tmpfs defaults to half the host RAM, executable, and
  // counts toward memory. Cap the size and shut the other doors.
  const tmpfs = compose.match(/tmpfs:[\s\S]*?-\s*\/tmp(?::([^\s]+))?/);
  const tmpOpts = (tmpfs?.[1] || "").split(",");
  const tmpSize = bytes(tmpOpts.find((o) => o.startsWith("size="))?.slice(5));
  if (!tmpfs || !["noexec", "nosuid", "nodev"].every((o) => tmpOpts.includes(o))
      || !(tmpSize > 0 && tmpSize <= 64 * 1024 ** 2)) {
    problems.push("compose tmpfs /tmp must be noexec,nosuid,nodev with size at most 64m");
  }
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
  if (manifest !== null) {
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
  console.log(r.ok ? "deploy config ok: non-root, staging, volume, healthcheck, bounded resources, no public admin, no secret values" : r.problems.join("\n"));
  process.exit(r.ok ? 0 : 1);
}
