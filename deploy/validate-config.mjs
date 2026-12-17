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
  console.log(r.ok ? "deploy config ok: non-root, staging, volume, healthcheck, no public admin, no secret values" : r.problems.join("\n"));
  process.exit(r.ok ? 0 : 1);
}
