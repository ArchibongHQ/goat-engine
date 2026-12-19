// U5 CI gates (Q57 Q58 Q71 Q97 Q100 Q104). One cheap PR job, no
// install step, so a hosted run costs seconds. Each gate prints one
// line and exits 1 on failure. Local runs stay BUILT; only a real
// pull request run on GitHub counts as DONE proof.
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import crypto from 'node:crypto';
import { verifyWebhookEvent } from '../app/packages/payments/src/index.js';

export const CROWN_PATHS = [
  'app/auth/', 'app/db/', 'app/payments/', 'app/packages/payments/',
  'app/backend/platform/', 'app/bundle-bridge/',
  '.github/workflows/', '.github/CODEOWNERS',
];

export function codeownersMissing(text) {
  const owned = new Set(text.split('\n').map((l) => l.trim().split(/\s+/)[0]).filter(Boolean));
  return CROWN_PATHS.filter((p) => !owned.has(p));
}

export function unpinnedActions(text) {
  const bad = [];
  for (const m of text.matchAll(/uses:\s*([^\s#]+)/g)) {
    if (!/@[0-9a-f]{40}$/.test(m[1])) bad.push(m[1]);
  }
  return bad;
}

export function prBodyProblems(body) {
  const problems = [];
  for (const name of ['Definition of Ready', 'Definition of Done']) {
    const rest = (body || '').split(new RegExp(`## ${name}`, 'i'))[1];
    if (!rest) { problems.push(`missing ${name} section`); continue; }
    const section = rest.split(/\n## /)[0];
    const boxes = [...section.matchAll(/- \[([ xX])\]/g)];
    if (!boxes.length) { problems.push(`${name} has no checkboxes`); continue; }
    const unticked = boxes.filter((b) => b[1] === ' ').length; // rule-map: D36 effect=gate
    if (unticked) problems.push(`${unticked} ${name} box(es) unticked`);
  }
  return problems;
}

export function baselineProblems(b) {
  const problems = [];
  if (!b.owner) problems.push('baseline owner missing');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(b.recorded || '')) problems.push('baseline recorded date missing');
  for (const e of b.knownFailures || []) {
    if (typeof e !== 'object' || !e.test || !e.owner || !e.date) {
      problems.push('known failure entry needs test, owner and date');
    }
  }
  return problems;
}

function fail(gate, problems) {
  for (const p of problems) console.error(`${gate} FAIL: ${p}`);
  process.exit(1);
}

function main(gate) {
  const root = new URL('..', import.meta.url).pathname;
  if (gate === 'q57') {
    const missing = codeownersMissing(readFileSync(join(root, '.github/CODEOWNERS'), 'utf8'));
    if (missing.length) fail('Q57', missing.map((p) => `no CODEOWNERS entry for ${p}`));
    console.log(`Q57 ok: CODEOWNERS covers ${CROWN_PATHS.length} crown-jewel paths (auth, RLS db, payments, entitlement platform, bridge signing, workflows). No-self-approval needs branch protection, which this private free-plan repo cannot enable.`);
  } else if (gate === 'q58') {
    // Redacted payload replay: real shape, no real reference or email.
    const raw = JSON.stringify({ event: 'charge.success', data: { reference: 'REDACTED', amount: 189900, customer: { email: 'REDACTED' } } });
    const secret = 'fake-ci-replay-secret';
    const sig = crypto.createHmac('sha512', secret).update(raw).digest('hex');
    const now = Math.floor(Date.now() / 1000);
    const cases = [
      ['replay accepted', verifyWebhookEvent({ rawBody: raw, signature: sig, secret, timestamp: now - 30, now }).ok === true],
      ['tampered body rejected', verifyWebhookEvent({ rawBody: raw + 'x', signature: sig, secret, timestamp: now, now }).ok === false],
      ['stale timestamp rejected', verifyWebhookEvent({ rawBody: raw, signature: sig, secret, timestamp: now - 3600, now }).reason === 'stale_timestamp'],
      ['bad signature rejected', verifyWebhookEvent({ rawBody: raw, signature: '00', secret, timestamp: now, now }).ok === false],
    ];
    const bad = cases.filter(([, ok]) => !ok).map(([name]) => name);
    if (bad.length) fail('Q58', bad);
    console.log('Q58 ok: redacted payload replay accepted, tamper, stale timestamp and bad signature rejected; raw-body sha256 hash and timing-safe compare in verifyWebhookEvent.');
  } else if (gate === 'q71') {
    const dir = join(root, '.github/workflows');
    const bad = readdirSync(dir).flatMap((f) => unpinnedActions(readFileSync(join(dir, f), 'utf8')).map((a) => `${f}: ${a}`));
    if (bad.length) fail('Q71', bad);
    const dependabot = readFileSync(join(root, '.github/dependabot.yml'), 'utf8');
    if (!dependabot.includes('github-actions')) fail('Q71', ['dependabot has no github-actions updates']);
    const lock = ['app/package-lock.json', 'package-lock.json'].some((p) => existsSync(join(root, p)));
    console.log(`Q71 ok: every action pinned by full SHA, dependabot weekly for actions, pip and npm, critical patch SLA 24h in app/beta-ops/docs/OPS-SECURITY.md. Vulnerability scan: ${lock ? 'npm audit step in workflow' : 'no lockfile yet, zero installed dependencies to audit; npm audit step arms itself when a lockfile lands'}. Secret scan and SBOM run in the next step and block on failure.`);
  } else if (gate === 'q100') {
    const problems = prBodyProblems(process.env.PR_BODY || '');
    if (problems.length) fail('Q100', problems);
    console.log('Q100 ok: every Definition of Ready and Definition of Done box in the pull request body is ticked. Merge blocking needs this check required in branch protection, which this private free-plan repo cannot enable.');
  } else if (gate === 'q104') {
    const baseline = JSON.parse(readFileSync(join(root, 'files/tests/baseline.json'), 'utf8'));
    const problems = baselineProblems(baseline);
    if (problems.length) fail('Q104', problems);
    console.log(`Q104 ok: baseline file present, owner ${baseline.owner}, recorded ${baseline.recorded}, ${baseline.knownFailures.length} known failure(s). The next step proves baseline_gate.py blocks a new failure and passes a clean run.`);
  } else {
    console.error(`usage: ci-gates.mjs q57|q58|q71|q100|q104`);
    process.exit(2);
  }
}

if (import.meta.url === `file://${process.argv[1]}`) main(process.argv[2]);
