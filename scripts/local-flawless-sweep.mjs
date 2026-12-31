// Local flawless surface sweep. Runs five live surface probes in one
// process at one head and writes dated proof artefacts. It never
// spends, deploys, books, sends or buys anything; spend is false in
// every output. Verification detects stale, missing, corrupt or
// mismatched artefacts; it cannot by itself prove a folder was not
// fabricated, so keep the run output and report together. Run:
//   node scripts/local-flawless-sweep.mjs --out-dir artifacts/local-flawless-sweeps/YYYY-MM-DD
import { createHash, randomBytes } from 'node:crypto';
import {
  existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { execFileSync, spawnSync } from 'node:child_process';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const SURFACES = ['frontend', 'backend', 'user-chats', 'dashboard', 'god-mode'];

const sha256 = (value) => createHash('sha256').update(value).digest('hex');

export function lagosDate(now = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(now);
  const part = (type) => parts.find((p) => p.type === type)?.value;
  return `${part('year')}-${part('month')}-${part('day')}`;
}

function headCommit(root = ROOT) {
  return execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim();
}

export function validDate(value) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value || '');
}
export function validRunId(value) {
  return /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(value || '');
}
function contained(root, target) {
  const rel = relative(root, target);
  return rel === '' || (!rel.startsWith('..' + sep) && rel !== '..');
}
function cleanTree(root = ROOT) {
  return execFileSync('git', ['status', '--porcelain'], { cwd: root, encoding: 'utf8' }).trim() === '';
}
function scrubbedEnv() {
  const keep = ['PATH', 'TMPDIR', 'LANG', 'LC_ALL', 'TZ'];
  const env = {};
  for (const k of keep) if (process.env[k]) env[k] = process.env[k];
  env.NODE_ENV = 'test';
  return env;
}
function redact(text) {
  return String(text)
    .replace(/(Bearer\s+)[A-Za-z0-9._-]+/g, '$1[redacted]')
    .replace(/("(?:token|password|secret|api[_-]?key|authorization)"\s*:\s*")[^"]*"/gi, '$1[redacted]"')
    .replace(/\b(?:sk|ghp|gho|github_pat)[-_][A-Za-z0-9_-]{12,}\b/g, '[redacted]')
    .replace(/\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b/g, '[redacted]')
    .replace(/\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis):\/\/[^\s"']+/gi, '[redacted]')
    .replace(/("(?:accessToken|refreshToken|session|cookie|hash)"\s*:\s*")[^"]*"/gi, '$1[redacted]"');
}

function addRaw(ctx, file, body) {
  const text = redact(body);
  writeFileSync(join(ctx.outDir, file), text);
  const bytes = Buffer.from(text, 'utf8');
  ctx.rawFiles.push({ file, sha256: sha256(bytes), bytes: bytes.length });
}

function check(ctx, name, ok, detail = '') {
  ctx.checks.push({ name, ok: Boolean(ok), detail: redact(detail).slice(0, 400) });
}

async function withServer(server, fn) {
  await new Promise((resolveListen, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolveListen);
  });
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    return await fn(base);
  } finally {
    await new Promise((resolveClose) => server.close(resolveClose));
  }
}

async function request(base, path, options = {}) {
  const res = await fetch(base + path, {
    ...options,
    headers: { ...(options.body ? { 'content-type': 'application/json' } : {}), ...(options.headers || {}) },
    signal: AbortSignal.timeout(15000),
  });
  const text = await res.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* html or plain text */ }
  return { status: res.status, headers: res.headers, text, json };
}

function runTests(files) {
  if (!files.length) throw new Error('tests-missing: empty test file list');
  const rel = files.map((f) => relative(ROOT, f).replace(/\\/g, '/'));
  const result = spawnSync(process.execPath, ['--test', '--test-concurrency=2', '--test-reporter=tap', ...files], {
    cwd: ROOT,
    encoding: 'utf8',
    env: scrubbedEnv(),
    maxBuffer: 64 * 1024 * 1024,
    timeout: 300000,
  });
  const output = `${result.stdout || ''}${result.stderr || ''}`;
  const num = (label) => {
    const matches = [...output.matchAll(new RegExp(`^# ${label} (\\d+)\\s*$`, 'gm'))];
    return matches.length ? Number(matches[matches.length - 1][1]) : null;
  };
  const failedTests = [...output.matchAll(/^not ok \d+ - (.+?)\s*$/gm)]
    .map((m) => m[1].replace(/#.*$/, '').trim());
  return {
    command: `node --test --test-concurrency=2 ${rel.join(' ')}`,
    total: num('tests'),
    pass: num('pass'),
    fail: num('fail'),
    skipped: num('skipped'),
    exitCode: result.status,
    failedTests,
    output,
  };
}

function makeContext(surface, base) {
  return {
    surface,
    kind: 'live-probe',
    ...base,
    spend: false,
    checks: [],
    rawFiles: [],
    tests: null,
    verdict: 'fail',
    reasons: [],
  };
}

function finalizeSurface(ctx) {
  const failedChecks = ctx.checks.filter((c) => !c.ok).map((c) => c.name);
  const testsFailed = ctx.tests && ctx.tests.fail ? [`tests-failed:${ctx.tests.fail}`] : [];
  const testsMissing = ctx.tests && (ctx.tests.total === null || ctx.tests.pass === null)
    ? ['tests-unreadable'] : [];
  const testsExited = ctx.tests && ctx.tests.exitCode !== 0 && !ctx.tests.fail
    ? [`tests-exit-${ctx.tests.exitCode}`] : [];
  ctx.reasons = [...failedChecks.map((x) => `check-failed:${x}`), ...testsFailed, ...testsMissing, ...testsExited];
  ctx.verdict = ctx.reasons.length === 0 ? 'pass' : 'fail';
  return ctx;
}

async function sweepFrontend(base, outDir) {
  const ctx = makeContext('frontend', base);
  const source = await import(pathToFileURL(join(ROOT, 'app/public-app/server.mjs')).href);
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-frontend-'));
  const server = source.createApp({ env: {}, boardDir: join(dir, 'board'), dbPath: join(dir, 'local-db.json'), runsDir: join(dir, 'runs') });
  try {
    await withServer(server, async (url) => {
      const page = await request(url, '/');
      addRaw(ctx, 'frontend-root.html', page.text);
      check(ctx, 'root-status-200', page.status === 200, `status ${page.status}`);
      check(ctx, 'root-is-html', /text\/html/.test(page.headers.get('content-type') || ''), page.headers.get('content-type'));
      check(ctx, 'root-has-goat-shell', page.text.includes('<title>GOAT AI</title>') && page.text.includes('/app.js'), `${Buffer.byteLength(page.text)} bytes`);
      const js = await request(url, '/app.js');
      addRaw(ctx, 'frontend-app.js', js.text);
      check(ctx, 'app-js-status-200', js.status === 200, `status ${js.status}`);
      check(ctx, 'app-js-has-escape-helper', js.text.includes('const esc='), `${Buffer.byteLength(js.text)} bytes`);
    });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  return finalizeSurface(ctx);
}

async function sweepBackend(base, outDir) {
  const ctx = makeContext('backend', base);
  const source = await import(pathToFileURL(join(ROOT, 'app/public-app/server.mjs')).href);
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-backend-'));
  const server = source.createApp({ env: {}, boardDir: join(dir, 'board'), dbPath: join(dir, 'local-db.json'), runsDir: join(dir, 'runs') });
  try {
    await withServer(server, async (url) => {
      const health = await request(url, '/health');
      addRaw(ctx, 'backend-health.json', health.text);
      check(ctx, 'health-status-200', health.status === 200, `status ${health.status}`);
      check(ctx, 'health-app-public', health.json?.app === 'public', health.json?.app);
      check(ctx, 'health-no-money', health.json?.money === false, String(health.json?.money));
      check(ctx, 'health-no-subscriber-data', health.json?.subscriberData === false, String(health.json?.subscriberData));
      const board = await request(url, '/api/board');
      addRaw(ctx, 'backend-board.json', board.text);
      check(ctx, 'board-status-200', board.status === 200, `status ${board.status}`);
      check(ctx, 'board-app-produced-access', typeof board.json?.access === 'string', board.json?.access);
      const vendors = await request(url, '/api/vendors');
      addRaw(ctx, 'backend-vendors.json', vendors.text);
      check(ctx, 'vendors-status-200', vendors.status === 200, `status ${vendors.status}`);
      check(ctx, 'vendors-returns-names-not-values', vendors.json?.vendors && typeof vendors.json.vendors === 'object', Object.keys(vendors.json?.vendors || {}).join(','));
    });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  const files = readdirSync(join(ROOT, 'app/support/test'))
    .filter((f) => f.endsWith('.test.js'))
    .map((f) => join(ROOT, 'app/support/test', f));
  ctx.tests = publicTests(runTests(files), outDir, 'backend-support.tap');
  return finalizeSurface(ctx);
}

async function sweepUserChats(base, outDir) {
  const ctx = makeContext('user-chats', base);
  const source = await import(pathToFileURL(join(ROOT, 'app/public-app/server.mjs')).href);
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-chats-'));
  const server = source.createApp({ env: {}, boardDir: join(dir, 'board'), dbPath: join(dir, 'local-db.json'), runsDir: join(dir, 'runs') });
  try {
    await withServer(server, async (url) => {
      const email = `sweep-${base.runId}@example.com`;
      const reg = await request(url, '/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({ email, password: randomBytes(18).toString('base64url'), ageDeclared18: true, legalVersion: '2026-12-draft' }),
      });
      check(ctx, 'register-201', reg.status === 201 && Boolean(reg.json?.token), `status ${reg.status}`);
      const token = reg.json?.token;
      const checkout = await request(url, '/api/payments/checkout', {
        method: 'POST', headers: { authorization: `Bearer ${token}` },
        body: JSON.stringify({ tier: 'odogwu', days: 1, provider: 'paystack' }),
      });
      check(ctx, 'checkout-local-created', checkout.status === 201 && Boolean(checkout.json?.checkout?.reference), `status ${checkout.status}`);
      const reference = checkout.json?.checkout?.reference;
      const sim = await request(url, '/api/payments/simulate-success', {
        method: 'POST', body: JSON.stringify({ reference }),
      });
      check(ctx, 'local-simulate-grants', sim.status === 200 && sim.json?.entitlementGranted === true, `status ${sim.status}`);
      const reply = await request(url, '/api/chat', {
        method: 'POST', headers: { authorization: `Bearer ${token}` },
        body: JSON.stringify({ message: 'Local sweep chat proof' }),
      });
      addRaw(ctx, 'chats-reply.json', reply.text);
      check(ctx, 'chat-status-200', reply.status === 200, `status ${reply.status}`);
      check(ctx, 'chat-answered', reply.json?.ok === true && reply.json?.status === 'answered', reply.json?.status);
      check(ctx, 'chat-local-placeholder', reply.json?.aiMode === 'local-placeholder' && /Local placeholder/.test(reply.json?.reply || ''), reply.json?.aiMode);
    });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  const files = [
    'app/tests/board-chat-integration.test.mjs',
    'app/tests/board-chat-refresh.test.mjs',
    'app/tests/board-chat-reviewer.test.mjs',
    'app/tests/board-chat-sequence-store.test.mjs',
    'app/tests/board-chat-local-entry.test.mjs',
  ].map((f) => join(ROOT, f));
  ctx.tests = publicTests(runTests(files), outDir, 'user-chats-board-chat.tap');
  return finalizeSurface(ctx);
}

async function sweepDashboard(base, outDir) {
  const ctx = makeContext('dashboard', base);
  const source = await import(pathToFileURL(join(ROOT, 'app/user-dashboard/server.mjs')).href);
  const server = source.createApp({ env: {}, boardLoader: () => null });
  try {
    await withServer(server, async (url) => {
      const page = await request(url, '/');
      addRaw(ctx, 'dashboard.html', page.text);
      check(ctx, 'page-status-200', page.status === 200, `status ${page.status}`);
      check(ctx, 'page-title', page.text.includes('<title>GOAT AI user dashboard (local beta)</title>'), `${Buffer.byteLength(page.text)} bytes`);
      const health = await request(url, '/health');
      addRaw(ctx, 'dashboard-health.json', health.text);
      check(ctx, 'health-status-200', health.status === 200 && health.json?.app === 'user-dashboard', `status ${health.status}`);
      const api = await request(url, '/api/dashboard');
      addRaw(ctx, 'dashboard-api.json', api.text);
      check(ctx, 'api-dashboard-200', api.status === 200 && api.json?.ok === true && Boolean(api.json?.profile), `status ${api.status}`);
      const feed = await request(url, '/api/board-feed');
      addRaw(ctx, 'dashboard-board-feed.json', feed.text);
      check(ctx, 'board-feed-200', feed.status === 200 && feed.json?.ok === true, `status ${feed.status}`);
    });
  } finally {
    // no temp directory needed for the in-memory dashboard store
  }
  const files = readdirSync(join(ROOT, 'app/user-dashboard/test'))
    .filter((f) => f.endsWith('.test.mjs'))
    .map((f) => join(ROOT, 'app/user-dashboard/test', f));
  ctx.tests = publicTests(runTests(files), outDir, 'dashboard.tap');
  return finalizeSurface(ctx);
}

async function sweepGodMode(base, outDir) {
  const ctx = makeContext('god-mode', base);
  const source = await import(pathToFileURL(join(ROOT, 'app/admin-ui/server.mjs')).href);
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-god-'));
  const server = source.createApp({ env: { GOAT_ADMIN_STATE_DIR: dir, GOAT_DAILY_RUNS_DIR: join(dir, 'runs'), GOAT_BOARD_DIR: join(dir, 'runs', 'empty') } });
  try {
    await withServer(server, async (url) => {
      const setupPage = await request(url, '/');
      check(ctx, 'setup-panel-served', setupPage.status === 200 && setupPage.text.includes('Set the admin password'), `status ${setupPage.status}`);
      const password = randomBytes(24).toString('base64url');
      const setup = await request(url, '/api/auth/setup', {
        method: 'POST', body: JSON.stringify({ password, confirm: password }),
      });
      check(ctx, 'setup-created', setup.status === 201, `status ${setup.status}`);
      const login = await request(url, '/api/auth/login', {
        method: 'POST', body: JSON.stringify({ username: 'owner', password }),
      });
      check(ctx, 'owner-login-200', login.status === 200 && Boolean(login.json?.token), `status ${login.status}`);
      const token = login.json?.token;
      const page = await request(url, '/');
      addRaw(ctx, 'god-mode.html', page.text);
      check(ctx, 'admin-page-title', page.status === 200 && page.text.includes('<title>GOAT AI admin (local beta)</title>'), `status ${page.status}`);
      const overview = await request(url, '/api/overview', { headers: { authorization: `Bearer ${token}` } });
      addRaw(ctx, 'god-mode-overview.json', overview.text);
      check(ctx, 'overview-200', overview.status === 200, `status ${overview.status}`);
      const trinity = await request(url, '/api/trinity', { headers: { authorization: `Bearer ${token}` } });
      addRaw(ctx, 'god-mode-trinity.json', trinity.text);
      check(ctx, 'trinity-200', trinity.status === 200, `status ${trinity.status}`);
      const ops = await request(url, '/api/operations', { headers: { authorization: `Bearer ${token}` } });
      addRaw(ctx, 'god-mode-operations.json', ops.text);
      check(ctx, 'operations-200', ops.status === 200, `status ${ops.status}`);
    });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  const files = readdirSync(join(ROOT, 'app/admin-ui/test'))
    .filter((f) => f.endsWith('.test.mjs'))
    .map((f) => join(ROOT, 'app/admin-ui/test', f));
  ctx.tests = publicTests(runTests(files), outDir, 'god-mode-admin.tap');
  return finalizeSurface(ctx);
}

function publicTests(test, outDir, logName) {
  test = { ...test, output: redact(test.output), failedTests: test.failedTests.map((x) => redact(x)) };
  writeFileSync(join(outDir, logName), test.output);
  return {
    command: test.command,
    total: test.total,
    pass: test.pass,
    fail: test.fail,
    skipped: test.skipped,
    exitCode: test.exitCode,
    failedTests: test.failedTests,
    logFile: logName,
    logSha256: sha256(Buffer.from(test.output, 'utf8')),
  };
}

function addEvidenceForTests(ctx, outDir, logName) {
  const test = ctx.tests;
  if (!test) return;
  const file = logName;
  ctx.rawFiles.push({
    file,
    sha256: sha256(readFileSync(join(outDir, file))),
    bytes: Buffer.byteLength(readFileSync(join(outDir, file))),
  });
}

export function verifyArtefacts(runDir, { expectedHead, expectedDate, expectedRunId = null } = {}) {
  const reasons = [];
  const surfaces = [];
  let summary = null;
  try {
    summary = JSON.parse(readFileSync(join(runDir, 'summary.json'), 'utf8'));
  } catch {
    reasons.push('missing-summary');
  }
  if (summary) {
    if (summary.spend !== false) reasons.push('spend-not-false');
    if (summary.head !== expectedHead) reasons.push('binding-mismatch-head:summary');
    if (summary.date !== expectedDate) reasons.push('stale-date:summary');
    if (expectedRunId && summary.runId !== expectedRunId) reasons.push('binding-mismatch-run:summary');
    if (!Array.isArray(summary.surfaces)) reasons.push('missing-surface-list:summary');
  }
  const listed = Array.isArray(summary?.surfaces) ? summary.surfaces : [];
  for (const name of SURFACES) {
    if (!listed.includes(name)) {
      reasons.push(`missing-surface:${name}`);
      continue;
    }
    let s;
    try {
      s = JSON.parse(readFileSync(join(runDir, `surface-${name}.json`), 'utf8'));
    } catch {
      reasons.push(`missing-artefact:surface-${name}.json`);
      continue;
    }
    const local = [];
    if (s.surface !== name) local.push('binding-mismatch-surface');
    if (s.kind !== 'live-probe') local.push('fabricated-or-wiring-check');
    if (s.head !== expectedHead) local.push('binding-mismatch-head');
    if (s.date !== expectedDate) local.push('stale-date');
    if (expectedRunId && s.runId !== expectedRunId) local.push('binding-mismatch-run');
    if (s.runId !== summary?.runId) local.push('binding-mismatch-run');
    if (s.spend !== false) local.push('spend-not-false');
    if (!Array.isArray(s.checks) || s.checks.length === 0) local.push('missing-live-checks');
    else if (s.checks.some((c) => !c.ok)) local.push('check-failed');
    if (!Array.isArray(s.rawFiles) || s.rawFiles.length === 0) {
      local.push('missing-raw-response');
    } else {
      for (const raw of s.rawFiles) {
        try {
          if (!raw.file || basename(raw.file) !== raw.file) throw new Error('raw-file-not-basename');
          const rawPath = join(runDir, raw.file);
          if (lstatSync(rawPath).isSymbolicLink()) throw new Error('raw-file-symlink');
          const bytes = readFileSync(rawPath);
          if (sha256(bytes) !== raw.sha256) local.push(`hash-mismatch:${raw.file}`);
          if (bytes.length !== raw.bytes) local.push(`byte-count-mismatch:${raw.file}`);
        } catch {
          local.push(`missing-artefact:${raw.file}`);
        }
      }
    }
    if (name !== 'frontend' || s.tests) {
      const t = s.tests;
      if (!t || !Number.isInteger(t.total) || t.total <= 0
        || !Number.isInteger(t.pass) || !Number.isInteger(t.fail)
        || !Number.isInteger(t.skipped) || t.pass < 0 || t.fail < 0 || t.skipped < 0 || t.pass > t.total || t.pass + t.fail + t.skipped !== t.total) {
        local.push('tests-missing-or-inconsistent');
      } else if (t.fail > 0 || t.exitCode !== 0) local.push('tests-failed');
    }
    const surfaceFailed = s.verdict !== 'pass' || local.length > 0;
    if (surfaceFailed) {
      for (const r of local) reasons.push(`${r}:${name}`);
      if (s.verdict !== 'pass') reasons.push(`surface-verdict-fail:${name}`);
      surfaces.push({ surface: name, verdict: 'fail', reasons: local.length ? local : ['surface-verdict-fail'] });
    } else {
      surfaces.push({ surface: name, verdict: 'pass', reasons: [] });
    }
  }
  const computedReady = reasons.length === 0 && surfaces.length === SURFACES.length
    && surfaces.every((s) => s.verdict === 'pass');
  if (summary && summary.overallReady !== true && computedReady) reasons.push('summary-not-ready');
  if (summary && summary.overallReady === true && !computedReady) reasons.push('summary-claims-ready');
  return { ok: computedReady && reasons.length === 0, reasons, surfaces };
}

function renderReport({ base, surfaces, verification, outDirRel }) {
  const lines = [];
  lines.push(`# Local flawless surface sweep ${base.date}`);
  lines.push('');
  lines.push(`- Head: \`${base.head}\``);
  lines.push(`- Date (Africa/Lagos): ${base.date}`);
  lines.push(`- Run id: \`${base.runId}\``);
  lines.push('- Spend: false (this sweep never buys, deploys, books or sends anything)');
  lines.push(`- Overall ready: ${verification.ok ? 'true' : 'false'}`);
  lines.push(`- Command: \`node scripts/local-flawless-sweep.mjs --out-dir ${outDirRel}\``);
  lines.push('');
  lines.push('## Surface verdicts');
  lines.push('');
  lines.push('Each row records a live probe of the running app at this head. Verification checks consistency, freshness and hashes; it cannot alone prove a folder was not fabricated. The raw HTTP responses and test logs were written under the run directory and their hashes are bound in each surface file.');
  lines.push('');
  lines.push('| Surface | Verdict | Probes passed | Tests passed / total | Tests failed | Tests skipped | Reasons |');
  lines.push('|---|---|---|---|---|---|---|');
  for (const s of surfaces) {
    const probes = `${s.checks.filter((c) => c.ok).length}/${s.checks.length}`;
    const tests = s.tests ? `${s.tests.pass}/${s.tests.total}` : 'not run';
    const failed = s.tests ? String(s.tests.fail) : '0';
    const skipped = s.tests ? String(s.tests.skipped) : '0';
    const reasons = s.reasons.length ? s.reasons.join('; ') : 'none';
    lines.push(`| ${s.surface} | ${s.verdict.toUpperCase()} | ${probes} | ${tests} | ${failed} | ${skipped} | ${reasons} |`);
  }
  lines.push('');
  lines.push('## Per-surface evidence');
  for (const s of surfaces) {
    lines.push('');
    lines.push(`### ${s.surface}`);
    lines.push('');
    lines.push(`- Verdict: ${s.verdict}`);
    lines.push(`- Checks: ${s.checks.map((c) => `${c.name}=${c.ok ? 'ok' : 'FAIL'}${c.detail ? ` (${c.detail})` : ''}`).join('; ')}`);
    if (s.tests) {
      lines.push(`- Tests: ${s.tests.command}`);
      lines.push(`- Counts: total ${s.tests.total}, pass ${s.tests.pass}, fail ${s.tests.fail}, skipped ${s.tests.skipped}, exit ${s.tests.exitCode}`);
      if (s.tests.failedTests?.length) lines.push(`- Failing test names: ${s.tests.failedTests.join('; ')}`);
    } else {
      lines.push('- Tests: none for this surface; live probes only.');
    }
    lines.push(`- Raw responses and logs: ${s.rawFiles.map((r) => `\`${r.file}\` ${r.bytes} bytes sha256 ${r.sha256}`).join('; ')}`);
  }
  lines.push('');
  lines.push('## Verification');
  lines.push('');
  lines.push(`- Verification result: ${verification.ok ? 'ok' : 'not ready'}`);
  lines.push(`- Verification reasons: ${verification.reasons.length ? verification.reasons.join('; ') : 'none'}`);
  lines.push('');
  lines.push('## Limits');
  lines.push('');
  lines.push('- This proves only the local sweep at this head and date. It does not prove deployment, live providers, payment, booking or delivery.');
  lines.push('- A failing surface keeps overall ready false and exits non-zero. A missing raw response, corrupted binding, wiring-check label, stale date or wrong run id fails closed by name.');
  lines.push('');
  return lines.join('\n');
}

async function main() {
  const args = process.argv.slice(2);
  const option = (name) => {
    const i = args.indexOf(name);
    return i >= 0 ? args[i + 1] : null;
  };
  const head = headCommit();
  if (!cleanTree()) throw new Error('dirty-tree: sweep proof needs a clean checkout at the exact head');
  const date = option('--date') || lagosDate();
  if (!validDate(date) || date !== lagosDate()) throw new Error('invalid-date: sweep date must be today in Africa/Lagos');
  const runId = option('--run-id') || randomBytes(6).toString('hex');
  if (!validRunId(runId)) throw new Error('invalid-run-id');
  const outDirArg = option('--out-dir') || `artifacts/local-flawless-sweeps/${date}`;
  const outDir = resolve(ROOT, outDirArg);
  const artefactsRoot = resolve(ROOT, 'artifacts/local-flawless-sweeps');
  if (!contained(artefactsRoot, outDir) || outDir === artefactsRoot) throw new Error('out-dir-outside-artefacts');
  if (existsSync(outDir) && readdirSync(outDir).length) throw new Error('out-dir-not-empty: refusing to reuse stale artefacts');
  const reportArg = option('--report') || null;
  const reportPath = reportArg ? resolve(ROOT, reportArg) : join(outDir, 'sweep-report.md');
  if (!contained(outDir, reportPath) && !contained(resolve(ROOT, 'docs'), reportPath)) throw new Error('report-outside-allowed-tree');
  if (existsSync(reportPath)) throw new Error('report-exists: refusing to overwrite');
  mkdirSync(outDir, { recursive: true });
  const base = { head, date, runId, outDir };
  const sweepers = [
    ['frontend', sweepFrontend],
    ['backend', sweepBackend],
    ['user-chats', sweepUserChats],
    ['dashboard', sweepDashboard],
    ['god-mode', sweepGodMode],
  ];
  const surfaces = [];
  for (const [name, fn] of sweepers) {
    const result = await fn(base, outDir);
    if (result.tests) {
      const logName = result.tests.logFile;
      addEvidenceForTests(result, outDir, logName);
      delete result.tests.logFile;
      delete result.tests.logSha256;
    }
    delete result.outDir;
    surfaces.push(result);
    writeFileSync(join(outDir, `surface-${name}.json`), JSON.stringify(result, null, 2));
  }
  const summary = {
    head, date, runId, spend: false,
    surfaces: surfaces.map((s) => s.surface),
    overallReady: surfaces.every((s) => s.verdict === 'pass'),
  };
  writeFileSync(join(outDir, 'summary.json'), JSON.stringify(summary, null, 2));
  const verification = verifyArtefacts(outDir, { expectedHead: head, expectedDate: date, expectedRunId: runId });
  const report = renderReport({ base, surfaces, verification, outDirRel: relative(ROOT, outDir).replace(/\\/g, '/') });
  mkdirSync(dirname(reportPath), { recursive: true });
  writeFileSync(reportPath, redact(report), { flag: 'wx' });
  for (const s of surfaces) {
    const probes = `${s.checks.filter((c) => c.ok).length}/${s.checks.length}`;
    const tests = s.tests ? `${s.tests.pass}/${s.tests.total} tests, ${s.tests.fail} fail, ${s.tests.skipped} skip` : 'live probes only';
    console.log(`${s.surface}: ${s.verdict.toUpperCase()} (probes ${probes}; ${tests})${s.reasons.length ? ` reasons ${s.reasons.join(', ')}` : ''}`);
  }
  console.log(`overall ready: ${verification.ok}`);
  console.log(`spend: false`);
  console.log(`report: ${relative(ROOT, reportPath).replace(/\\/g, '/')}`);
  if (!verification.ok) process.exitCode = 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch((error) => {
    console.error(error && error.stack || String(error));
    process.exitCode = 1;
  });
}
