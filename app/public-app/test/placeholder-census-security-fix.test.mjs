// Placeholder census security shapes from lane 4706: quoted outcome
// keys, census basename spoofing, test-named files reachable from
// production, and production extensions beyond js must not hide a
// placeholder success site from the census gate.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function makeRoot() {
  return mkdtempSync(join(tmpdir(), 'placeholder-security-fix-'));
}
function put(root, name, source) {
  const path = join(root, name);
  mkdirSync(join(path, '..'), { recursive: true });
  writeFileSync(path, source);
}
const SITE = "export const r = { ok: true, mode: 'placeholder' };\n";

test('single quoted outcome keys count on one line', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { 'ok': true, 'mode': 'placeholder' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('double quoted outcome keys count split across lines', () => {
  const root = makeRoot();
  put(root, 'a.mjs', 'export const r = {\n  "ok": true,\n  "mode": "placeholder"\n};\n');
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('quoted keys in a spread base count', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "const b = { 'mode': 'placeholder' };\nexport const r = { ...b, ok: true };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('quoted keys in an imported base count in the importer', () => {
  const root = makeRoot();
  put(root, 'base.mjs', "export const b = { 'mode': 'placeholder' };\n");
  put(root, 'a.mjs', "import { b } from './base.mjs';\nexport const r = { ...b, ok: true };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('an honest quoted shape counts nothing', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { 'ok': false, 'mode': 'placeholder' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a census named file in a subfolder is scanned', () => {
  const root = makeRoot();
  put(root, 'sub/placeholder-census.mjs', SITE);
  put(root, 'sub/b.mjs', 'export const x = 1;\n');
  assert.deepEqual(scanPlaceholderSuccess(root), { 'sub/placeholder-census.mjs': 1 });
});

test('a test named file imported by production is scanned', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "import { r } from './evil.test.mjs';\nexport const y = r;\n");
  put(root, 'evil.test.mjs', SITE);
  assert.deepEqual(scanPlaceholderSuccess(root), { 'evil.test.mjs': 1 });
});

test('a test named file no production file imports stays excluded', () => {
  const root = makeRoot();
  put(root, 'a.mjs', 'export const x = 1;\n');
  put(root, 'evil.test.mjs', SITE);
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('jsx and ts production files are scanned', () => {
  const root = makeRoot();
  put(root, 'a.jsx', SITE);
  put(root, 'b.ts', SITE);
  put(root, 'c.tsx', SITE);
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.jsx': 1, 'b.ts': 1, 'c.tsx': 1 });
});

test('an extensionless import resolves a ts base', () => {
  const root = makeRoot();
  put(root, 'base.ts', "export const b = { mode: 'placeholder' };\n");
  put(root, 'a.mjs', "import { b } from './base';\nexport const r = { ...b, ok: true };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('a unicode escaped outcome key counts', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { \\u006fk: true, mode: 'placeholder' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('ok written as a negated zero counts', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { ok: !0, mode: 'placeholder' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('deeply nested blocks finish and count once', () => {
  const root = makeRoot();
  const depth = 400;
  let source = "{\n ok: true,\n mode: 'placeholder'\n}";
  for (let i = 0; i < depth; i += 1) source = `{\n a: ${source}\n}`;
  source = `export const r = ${source};\n`;
  put(root, 'a.mjs', source);
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});
