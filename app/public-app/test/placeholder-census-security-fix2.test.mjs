// Placeholder census security shapes from lane 4728: escape spellings
// in keys and values, and placeholder files under a test folder or
// node_modules that production imports, must not hide a site.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function makeRoot() {
  return mkdtempSync(join(tmpdir(), 'placeholder-security-fix2-'));
}
function put(root, name, source) {
  const path = join(root, name);
  mkdirSync(join(path, '..'), { recursive: true });
  writeFileSync(path, source);
}
const SITE = "export const r = { ok: true, mode: 'placeholder' };\n";

test('a hex escape in the placeholder value counts', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { ok: true, mode: 'place\\x68older' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('a unicode brace escape in the placeholder value counts split across lines', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = {\n  ok: true,\n  mode: 'place\\u{68}older',\n};\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('a hex escape in a quoted outcome key counts', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { '\\x6fk': true, mode: 'placeholder' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('a unicode brace escape in a quoted outcome key counts', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { '\\u{6f}k': true, mode: 'placeholder' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('an honest escaped shape counts nothing', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = { ok: false, mode: 'place\\x68older' };\n");
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a test folder file imported by production is scanned', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "import { r } from './test/evil.mjs';\nexport const y = r;\n");
  put(root, 'test/evil.mjs', SITE);
  assert.deepEqual(scanPlaceholderSuccess(root), { 'test/evil.mjs': 1 });
});

test('a node_modules file imported by production is scanned', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "import { r } from './node_modules/evil.mjs';\nexport const y = r;\n");
  put(root, 'node_modules/evil.mjs', SITE);
  assert.deepEqual(scanPlaceholderSuccess(root), { 'node_modules/evil.mjs': 1 });
});

test('a test folder file nothing imports stays excluded', () => {
  const root = makeRoot();
  put(root, 'a.mjs', 'export const x = 1;\n');
  put(root, 'test/evil.mjs', SITE);
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a joined placeholder value counts', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = {\n  ok: true,\n  mode: 'place' + 'holder',\n};\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('ok written as a double negation counts', () => {
  const root = makeRoot();
  put(root, 'a.mjs', "export const r = {\n  ok: !!1,\n  mode: 'placeholder',\n};\n");
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.mjs': 1 });
});

test('an uppercase production extension is scanned', () => {
  const root = makeRoot();
  put(root, 'a.MJS', SITE);
  assert.deepEqual(scanPlaceholderSuccess(root), { 'a.MJS': 1 });
});
