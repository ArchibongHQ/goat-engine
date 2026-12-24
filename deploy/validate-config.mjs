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
  let { dockerfile = "", compose = "", dockerignore = "", manifest = null,
    target = undefined, securityTxt = undefined } = input;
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
  // One pinned base image only. A floating tag, another registry
  // image, an ARG-indirected FROM or a second stage all change
  // what runs without changing any line checked above.
  const froms = dockerfile.match(/^FROM\s+.*$/gmi) || [];
  if (froms.length !== 1
    || !/^FROM\s+node:\d+-alpine(@sha256:[0-9a-f]{64})?(\s+AS\s+\S+)?\s*$/i.test(froms[0] || "")) {
    problems.push("image base must be one pinned node alpine FROM");
  }
  // The image copies app/ and nothing else. A second COPY can
  // bring run data, docs or a secret file into the image past
  // every compose check, and --from pulls another image in.
  const copies = dockerfile.match(/^COPY\s+.*$/gmi) || [];
  if (copies.length !== 1
    || !/^COPY\s+(--chown=\S+\s+)?app\/?\s+\.\/app\/?\s*$/i.test(copies[0] || "")) {
    problems.push("image must COPY app ./app exactly once and nothing else");
  }
  // An entrypoint replaces the exec-form CMD the drain proof
  // relies on, and a secret in ENV or ARG is baked into image
  // history for anyone who can pull it.
  if (/^ENTRYPOINT\s/mi.test(dockerfile)) problems.push("image must not set an ENTRYPOINT; CMD is the entry");
  if (/^(ENV|ARG)\s+.*\b[A-Z0-9_]*(SECRET|TOKEN|PASSWORD|_KEY)\s*=/m.test(dockerfile)) {
    problems.push("image must not bake a secret value into ENV or ARG");
  }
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
  if (/\b(GOAT_LOCAL_WEBHOOK_SECRET|GOAT_LOCAL_CONFIRM_SECRET|GOAT_TEST_EMAIL|GOAT_TEST_CLERK_SESSION_ID|PAYSTACK_HELPER_PATH|LEDGER_KEY|PROMISES_CONFIRM_SECRET|GOAT_TEST_USERS|GOAT_REPORT_RUN_DIR|GOAT_REPORT_DATE)\s*[:=]/.test(compose)) problems.push("compose must not carry local-only env names");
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
  for (const key of ["read_only", "restart", "privileged", "network_mode", "stop_grace_period", "user"]) {
    if ((compose.match(new RegExp(`^\\s+${key}:`, "gm")) || []).length > 1) problems.push(`compose must set ${key} exactly once`);
  }
  if (/sk_live_|pk_live_|local-placeholder/.test(compose)) problems.push("compose must not carry live keys or placeholder secrets in staging");
  if (/^\s+privileged:\s*["']?true["']?\s*$/m.test(compose)) problems.push("compose must not run privileged");
  if (/^\s+network_mode:\s*["']?host/m.test(compose)) problems.push("compose must not use host networking");
  if (/^\s+cap_add:/m.test(compose)) problems.push("compose must not add Linux capabilities");
  // Compose can undo the image USER, hand over host devices, or
  // share host namespaces and drop the syscall and MAC profiles.
  // Each reads as one ordinary line beside the safe shape.
  const composeUser = compose.match(/^\s+user:\s*["']?([^"'\s]+)["']?\s*$/m);
  if (composeUser && !/^(node|1000)(:(node|1000))?$/.test(composeUser[1])) {
    problems.push("compose user must be node, never root");
  }
  if (/^\s+devices:/m.test(compose)) problems.push("compose must not pass host devices to the container");
  if (/^\s+(pid|ipc|cgroup|uts):\s*["']?host\b/m.test(compose)) problems.push("compose must not share host namespaces");
  if (/(seccomp|apparmor)=unconfined|label:disable/.test(compose)) {
    problems.push("compose must not disable seccomp, apparmor or label confinement");
  }
  if (/^\s+-\s*\/(?!tmp\b)[^\s:]*:/m.test(compose)
    || /^\s+-\s*["']\/(?!tmp\b)/m.test(compose)
    || /^\s+-?\s*type:\s*["']?bind\b/m.test(compose)) problems.push("compose must not bind-mount host paths; state lives on app-data");
  if (/^\s+ports:/m.test(compose)) problems.push("compose must expose, not publish, ports; Coolify owns the edge");
  if (!/app-data:\/data/.test(compose)) problems.push("compose must mount app-data at /data");
  // W0-06 isolated stack: one named private network for this
  // project only, resource limits so one stack cannot starve its
  // neighbours, and the signed bundle board feed switched on with
  // the public key named for Coolify secrets, never valued here.
  if (!/^networks:\s*$/m.test(compose)
    || !/^\s{2}defter-private:\s*$/m.test(compose)
    || !/^\s+- defter-private\s*$/m.test(compose)) {
    problems.push("compose must define and join only its defter-private network");
  }
  if ((compose.match(/^\s+- [a-z0-9-]+-private\s*$/gm) || []).length !== 1) {
    problems.push("compose service must join exactly one private network");
  }
  if (!/^\s+mem_limit:\s*["']?[1-9][0-9]*[kmg]["']?\s*$/mi.test(compose)
    || !/^\s+cpus:\s*["']?[0-9]+(\.[0-9]+)?["']?\s*$/m.test(compose)
    || !/^\s+pids_limit:\s*[1-9][0-9]*\s*$/m.test(compose)) {
    problems.push("compose must set mem_limit, cpus and pids_limit for the isolated stack");
  }
  if (!/^\s+GOAT_BOARD_REQUIRE_SIGNED:\s*["']1["']\s*$/m.test(compose)) {
    problems.push("compose must require the signed board bundle in deployed mode");
  }
  if (!/^\s+BUNDLE_SIGNING_PUBLIC_KEY:\s*\$\{BUNDLE_SIGNING_PUBLIC_KEY\}\s*$/m.test(compose)) {
    problems.push("compose must name BUNDLE_SIGNING_PUBLIC_KEY for Coolify secrets with no value in file");
  }
  // Subscriber records belong in Neon in every deployed stack. A
  // local database or payments file in the image or compose file is
  // the exact audit defect this gate now refuses.
  if (!/^\s+GOAT_STORAGE_MODE:\s*["']neon["']\s*$/m.test(compose)
    || (compose.match(/^\s+GOAT_STORAGE_MODE:/gm) || []).length !== 1) {
    problems.push("compose must set GOAT_STORAGE_MODE neon exactly once");
  }
  if (!/^\s+DATABASE_URL:\s*\$\{DATABASE_URL\}\s*$/m.test(compose)) {
    problems.push("compose must name DATABASE_URL for Coolify secrets with no value in file");
  }
  if (!/^\s+GOAT_DB_SERVICE_USER_ID:\s*\$\{GOAT_DB_SERVICE_USER_ID\}\s*$/m.test(compose)) {
    problems.push("compose must name GOAT_DB_SERVICE_USER_ID for Coolify secrets with no value in file");
  }
  if (/\b(GOAT_LOCAL_DB|GOAT_PAYMENTS_STORE_PATH|GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH)\b/.test(compose)
    || /\b(GOAT_LOCAL_DB|GOAT_PAYMENTS_STORE_PATH|GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH)\b/.test(dockerfile)) {
    problems.push("deployed image and compose must not set local subscriber storage paths");
  }
  if (!/\bGOAT_STORAGE_MODE=neon\b/.test(dockerfile)) {
    problems.push("image must default GOAT_STORAGE_MODE to neon");
  }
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
  if (!/^CMD \["node", "app\/main\.mjs"\]$/m.test(dockerfile)) problems.push("image CMD must be exec form so the stop signal reaches node");
  for (const need of [".git", ".env", "**/.env", "**/.env.*", "files", "worktrees"]) {
    if (!dockerignore.split(/\r?\n/).includes(need)) problems.push(`.dockerignore must exclude ${need}`);
  }
  // A negation after an exclusion re-includes the file in the
  // build context. Only the example env file may come back.
  for (const line of dockerignore.split(/\r?\n/)) {
    const negation = line.trim();
    if (negation.startsWith("!")
      && negation !== "!.env.example" && negation !== "!**/.env.example") {
      problems.push(".dockerignore negation must not re-include an excluded path");
      break;
    }
  }
  if (manifest !== null && (typeof manifest !== "object" || Array.isArray(manifest))) {
    problems.push("rollback manifest must be an object");
  } else if (manifest !== null) {
    if (!isPinnedDigest(manifest.currentDigest)) problems.push("manifest currentDigest must be a pinned sha256 digest");
    if (!isPinnedDigest(manifest.previousDigest)) problems.push("manifest previousDigest must be a pinned sha256 digest for rollback");
    if (manifest.currentDigest && manifest.currentDigest === manifest.previousDigest) problems.push("rollback digest must differ from current digest");
    if (manifest.image && !/@sha256:[0-9a-f]{64}$/.test(manifest.image)) problems.push("manifest image must be pinned by digest, never a floating tag");
  }
  // Q101: security.txt still carries a placeholder contact on
  // example.invalid until the domain is bought and a monitored
  // mailbox exists. A public target (staging is public too) is
  // refused while that is true. Local beta keeps the placeholder
  // and the CLI labels it as not a public deploy. Callers that
  // name no target keep the old shape only contract; the CLI
  // always names one and defaults to public.
  if (target !== undefined) {
    if (target === "local-beta") {
      // Placeholder allowed locally, never presented as public.
    } else if (["public", "production", "staging"].includes(target)) {
      const text = typeof securityTxt === "string" ? securityTxt : "";
      const contacts = [...text.matchAll(/^Contact:\s*mailto:([^\s]+)\s*$/gmi)]
        .map((m) => m[1]);
      const placeholder = /placeholder/i.test(text)
        || /example\.invalid/i.test(text)
        || contacts.some((c) => !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(c)
          || /^(placeholder|security)@(.*\.)?example\.(invalid|com|org|net)$/i.test(c)
          || /^placeholder@/i.test(c)
          || /@(.*\.)?example\.(invalid|com|org|net)$/i.test(c));
      if (contacts.length === 0) {
        problems.push("security.txt must carry a Contact mailto line with a real monitored mailbox before public deploy");
      } else if (placeholder) {
        problems.push("security.txt still carries the placeholder contact on example.invalid; replace it with a real monitored mailbox before public deploy");
      }
    } else {
      problems.push("deploy target must be public, production, staging or local-beta");
    }
  }
  return { ok: problems.length === 0, problems };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const args = process.argv.slice(2);
  let target = "public";
  const positional = [];
  for (const arg of args) {
    if (arg === "--local-beta") target = "local-beta";
    else if (arg.startsWith("--target=")) target = arg.slice("--target=".length);
    else if (arg.startsWith("--")) positional.push(null);
    else positional.push(arg);
  }
  if (positional.length > 1 || positional.includes(null)
    || !["public", "production", "staging", "local-beta"].includes(target)) {
    console.log("usage: node deploy/validate-config.mjs [--local-beta|--target=public|production|staging|local-beta] [manifest.json]");
    process.exit(2);
  }
  const root = new URL("..", import.meta.url).pathname;
  const read = (p) => readFileSync(root + p, "utf8");
  const manifest = positional[0] ? JSON.parse(readFileSync(positional[0], "utf8")) : null;
  const r = validateDeployConfig({
    dockerfile: read("deploy/Dockerfile"),
    compose: read("deploy/docker-compose.coolify.yml"),
    dockerignore: read(".dockerignore"),
    securityTxt: read("app/public-app/.well-known/security.txt"),
    target,
    manifest,
  });
  const shape = "non-root, staging, volume, healthcheck, no public admin, no secret values";
  console.log(r.ok
    ? (target === "local-beta"
      ? `deploy config ok for local-beta only, not a public deploy: ${shape}; placeholder security.txt contact allowed locally`
      : `deploy config ok for ${target}: ${shape}; security.txt contact is not a placeholder`)
    : r.problems.join("\n"));
  process.exit(r.ok ? 0 : 1);
}
