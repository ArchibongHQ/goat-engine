import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { scanApp } from '../scripts/scan-fixture-codes.mjs';

// Split so this guard never commits a real-looking code itself.
const realLooking = 'Q7X' + '2KP';
const root = () => mkdtempSync(join(tmpdir(), 'fixture-scan-a29-'));
const plant = (base, rel, text = `code ${realLooking}\n`) => {
  const p = join(base, rel);
  mkdirSync(join(p, '..'), { recursive: true });
  writeFileSync(p, text);
};

test('A29: an empty or out-of-scope tree cannot report clean', () => {
  assert.throws(() => scanApp(root()), /no in-scope files/);
  const only = root();
  plant(only, 'src/index.mjs', 'export const x = 1;\n');
  assert.throws(() => scanApp(only), /no in-scope files/);
});

test('A29: extensionless, uppercase and source-extension fixtures are scanned', () => {
  for (const rel of [
    'README',
    'board-product/README.JSON',
    'board-product/fixtures/board.cjs',
    'board-product/fixtures/board.mts',
    'tests/board.css',
    'tests/board.svg',
    'tests/board.sh',
  ]) {
    const base = root();
    plant(base, rel);
    assert.equal(scanApp(base).length, 1, rel);
  }
});

test('A29: a symlink in the tree refuses instead of being followed or skipped', () => {
  const base = root();
  plant(base, 'tests/clean.mjs', 'export const x = 1;\n');
  const outside = root();
  plant(outside, 'board.json');
  symlinkSync(join(outside, 'board.json'), join(base, 'tests', 'linked.json'));
  assert.throws(() => scanApp(base), /symlink/);
});

test('A29: clean synthetic fixture still passes and extra CLI args refuse', () => {
  const base = root();
  plant(base, 'board-product/fixtures/board.json', '{"code":"TEST40"}\n');
  assert.deepEqual(scanApp(base), []);
  const script = new URL('../scripts/scan-fixture-codes.mjs', import.meta.url).pathname;
  const bad = spawnSync(process.execPath, [script, '--bogus'], { encoding: 'utf8' });
  assert.equal(bad.status, 2, bad.stderr);
  assert.match(bad.stderr, /usage/);
});
