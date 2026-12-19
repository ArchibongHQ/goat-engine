import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { auditPages, publicPages } from '../../scripts/a11y-gate.mjs';
import { gate } from '../qqueue/ux-eng-legal/src/wcag-gate.mjs';

const root = new URL('../..', import.meta.url).pathname;
const PLANTED = '<html><body><img src="x.png"><button></button></body></html>';

test('Q89 planted serious and critical violations fail the gate', () => {
  const dir = mkdtempSync(join(tmpdir(), 'q89-'));
  try {
    writeFileSync(join(dir, 'planted.html'), PLANTED);
    const verdict = gate(auditPages(dir, ['planted.html']));
    assert.equal(verdict.pass, false);
    const rules = verdict.blocking.map((v) => `${v.severity}:${v.rule}`);
    assert.ok(rules.includes('serious:img-alt'), rules.join(','));
    assert.ok(rules.includes('serious:html-lang'), rules.join(','));
    assert.ok(rules.includes('critical:button-name'), rules.join(','));
    assert.ok(verdict.blocking.every((v) => v.page && v.detail));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('Q89 real public pages and design tokens pass', () => {
  const pages = publicPages(root);
  assert.ok(pages.includes('app/public-app/index.html'), pages.join(','));
  assert.ok(pages.includes('app/web-home/index.html'), pages.join(','));
  assert.ok(pages.length >= 9, pages.join(','));
  const verdict = gate(auditPages(root));
  assert.deepEqual(verdict, { pass: true, blocking: [] });
});

test('Q89 page paths outside the root refuse', () => {
  assert.throws(() => auditPages(root, ['../outside.html']), /outside/);
});

test('Q89 CLI exits 1 on a planted page and 0 on the real pages', () => {
  const dir = mkdtempSync(join(root, '.q89-fixture-'));
  try {
    const planted = join(dir, 'planted.html');
    writeFileSync(planted, PLANTED);
    const bad = spawnSync(process.execPath, ['scripts/a11y-gate.mjs', planted.slice(root.length)], { cwd: root, encoding: 'utf8' });
    assert.equal(bad.status, 1, bad.stdout + bad.stderr);
    assert.match(bad.stderr, /Q89 FAIL: .*img-alt/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  const good = spawnSync(process.execPath, ['scripts/a11y-gate.mjs'], { cwd: root, encoding: 'utf8' });
  assert.equal(good.status, 0, good.stdout + good.stderr);
  assert.match(good.stdout, /Q89 ok:/);
  assert.match(good.stdout, /not a full WCAG/);
});
