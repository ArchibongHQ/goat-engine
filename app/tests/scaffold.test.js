import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const appRoot = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => readFileSync(join(appRoot, p), 'utf8');

test('workspace layout: apps and packages exist with manifests', () => {
  for (const a of ['web', 'bot', 'worker', 'admin']) {
    assert.ok(existsSync(join(appRoot, 'apps', a, 'package.json')), `apps/${a}`);
    assert.ok(existsSync(join(appRoot, 'apps', a, 'src/index.js')), `apps/${a} src`);
  }
  for (const p of ['core-types','policy','tools','ai-router','db','bundle','conversion','payments','email','observability','ui']) {
    assert.ok(existsSync(join(appRoot, 'packages', p, 'package.json')), `packages/${p}`);
  }
});

test('root manifest: private workspaces, no dependencies yet, engines pinned', () => {
  const pkg = JSON.parse(read('package.json'));
  assert.equal(pkg.private, true);
  assert.deepEqual(pkg.workspaces, ['apps/*', 'packages/*']);
  assert.deepEqual(pkg.dependencies ?? {}, {});
  assert.equal(read('.nvmrc').trim(), '26');
  for (const s of ['test', 'lint', 'typecheck']) assert.ok(pkg.scripts[s], s);
});

test('.env.example is names-only: no values, no secret-looking assignments', () => {
  const lines = read('.env.example').split('\n').filter((l) => l && !l.startsWith('#'));
  assert.ok(lines.length >= 20);
  for (const l of lines) assert.match(l, /^[A-Z][A-Z0-9_]*=$/, l);
  for (const name of ['DATABASE_URL','CLERK_SECRET_KEY','TELEGRAM_BOT_TOKEN','PAYSTACK_SECRET_KEY','BUNDLE_SIGNING_PUBLIC_KEY'])
    assert.ok(lines.includes(`${name}=`), name);
});

test('core-types: tiers and 18+ gate requirement recorded (P1-02/P1-03)', async () => {
  const core = await import('../packages/core-types/src/index.js');
  assert.deepEqual(core.TIERS, ['free-trial', 'jjc', 'obong-owo', 'odogwu']);
  assert.equal(core.AGE_GATE.minimumAge, 18);
  assert.match(core.AGE_GATE.declaration, /one tick box/);
  assert.equal(core.AGE_GATE.launchScope, 'worldwide_except_blocked_list');
  assert.ok(core.DRAFT_LEGAL_SLOTS.length >= 3);
  for (const s of core.DRAFT_LEGAL_SLOTS) assert.match(s, /lawyer later/);
});

test('no forbidden terms, no deploy workflow, CI manual-only local gate', () => {
  const ci = readFileSync(join(appRoot, '..', '.github/workflows/app-ci.yml'), 'utf8');
  assert.match(ci, /workflow_dispatch/);
  assert.doesNotMatch(ci, /push:|pull_request:/);
  assert.doesNotMatch(ci, /deploy|pages/i);
  assert.doesNotMatch(read('README.md'), new RegExp('jar'+'vis','i'));
});
