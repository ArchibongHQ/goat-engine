// Placeholder census security shapes from lane 4744: parentheses
// around a value, a double negation of any truthy plain literal, a
// negated false and a template expression of plain pieces must not
// hide a site, and honest shapes stay at zero.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function makeRoot() {
  return mkdtempSync(join(tmpdir(), 'placeholder-security-fix3-'));
}
function put(root, name, source) {
  const path = join(root, name);
  mkdirSync(join(path, '..'), { recursive: true });
  writeFileSync(path, source);
}
function counts(source) {
  const root = makeRoot();
  put(root, 'a.mjs', source);
  return scanPlaceholderSuccess(root);
}

test('a parenthesised placeholder value counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: ('placeholder'),\n};\n"), { 'a.mjs': 1 });
});

test('a doubly parenthesised placeholder value counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: (('placeholder')),\n};\n"), { 'a.mjs': 1 });
});

test('a parenthesised joined placeholder value counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: ('place' + 'holder'),\n};\n"), { 'a.mjs': 1 });
});

test('a joined placeholder value with a parenthesised piece counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: ('place') + 'holder',\n};\n"), { 'a.mjs': 1 });
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: 'place' + ('holder'),\n};\n"), { 'a.mjs': 1 });
});

test('a parenthesised ok true counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: (true),\n  mode: 'placeholder',\n};\n"), { 'a.mjs': 1 });
});

test('a parenthesised mock mode counts beside ok true', () => {
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: ('mock'),\n};\n"), { 'a.mjs': 1 });
});

test('ok as a double negation of true counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: !!true,\n  mode: 'placeholder',\n};\n"), { 'a.mjs': 1 });
});

test('ok as a double negation of a string counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: !!'x',\n  mode: 'placeholder',\n};\n"), { 'a.mjs': 1 });
});

test('ok as a double negation of a parenthesised one counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: !!(1),\n  mode: 'placeholder',\n};\n"), { 'a.mjs': 1 });
});

test('ok as a negated false counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: !false,\n  mode: 'placeholder',\n};\n"), { 'a.mjs': 1 });
  assert.deepEqual(counts("export const r = {\n  ok: !(false),\n  mode: 'placeholder',\n};\n"), { 'a.mjs': 1 });
});

test('queued as a double negation of true counts', () => {
  assert.deepEqual(counts("export const r = {\n  queued: !!true,\n  mode: 'placeholder',\n};\n"), { 'a.mjs': 1 });
});

test('a placeholder value built with a template expression counts', () => {
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: `place${'holder'}`,\n};\n"), { 'a.mjs': 1 });
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  mode: `${'place'}holder`,\n};\n"), { 'a.mjs': 1 });
});

test('honest negation and parenthesis shapes count nothing', () => {
  assert.deepEqual(counts("export const r = {\n  ok: !!'',\n  mode: 'placeholder',\n};\n"), {});
  assert.deepEqual(counts("export const r = {\n  ok: !true,\n  mode: 'placeholder',\n};\n"), {});
  assert.deepEqual(counts("export const r = {\n  ok: (false),\n  mode: 'placeholder',\n};\n"), {});
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  sent: !true,\n  mode: 'placeholder',\n};\n"), {});
  assert.deepEqual(counts("export const r = {\n  ok: true,\n  sent: (false),\n  mode: 'placeholder',\n};\n"), {});
});
