import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { checkOpenApi } from '../scripts/check-openapi.mjs';

const script = new URL('../scripts/check-openapi.mjs', import.meta.url).pathname;
const serverSource = readFileSync(new URL('../public-app/server.mjs', import.meta.url), 'utf8');

test('A30: missing or non-string server source cannot report ok', () => {
  for (const bad of [undefined, null, '', '   \n', 42, {}, []]) {
    const r = checkOpenApi(bad);
    assert.equal(r.ok, false, String(bad));
    assert.match(r.problems.join(' '), /server source/, String(bad));
  }
});

test('A30: a route literal the drift scan cannot see fails the gate', () => {
  for (const extra of [
    '\nif (path === "/api/undocumented-double") {}',
    '\nif (path === `/api/undocumented-template`) {}',
    '\nif (path.startsWith("/api/undocumented-prefix")) {}',
  ]) {
    const r = checkOpenApi(serverSource + extra);
    assert.equal(r.ok, false, extra);
    assert.match(r.problems.join(' '), /cannot see/, extra);
  }
});

test('A30: extra CLI arguments refuse instead of printing ok', () => {
  const bad = spawnSync(process.execPath, [script, '--bogus'], { encoding: 'utf8' });
  assert.equal(bad.status, 2, bad.stderr);
  assert.match(bad.stderr, /usage/);
  assert.doesNotMatch(bad.stdout, /openapi: ok/);
});

test('A30: invoking through a symlink still runs the check', () => {
  const dir = mkdtempSync(join(tmpdir(), 'openapi-check-a30-'));
  const link = join(dir, 'check-openapi.mjs');
  symlinkSync(script, link);
  const r = spawnSync(process.execPath, [link], { encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /openapi: ok paths=\d+ routes=\d+ drift=0/);
});

test('A30: the real server source still passes clean', () => {
  const r = checkOpenApi(serverSource);
  assert.deepEqual(r.problems, []);
  assert.equal(r.ok, true);
  assert.ok(r.routeCount >= 90);
});
