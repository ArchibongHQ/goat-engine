// Placeholder census review fix shapes from lane 4665: index file
// resolution, symlink escape refusal and static template require.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function makeRoot() {
  return mkdtempSync(join(tmpdir(), 'placeholder-review-fix-'));
}
function put(root, name, source) {
  const path = join(root, name);
  mkdirSync(join(path, '..'), { recursive: true });
  writeFileSync(path, source);
}
const BASE = "exports.base = { mode: 'local-placeholder' };\n";

test('require of a folder resolves its index.cjs', () => {
  const root = makeRoot();
  put(root, 'feature/base/index.cjs', BASE);
  put(root, 'feature/send.cjs', [
    "const { base } = require('./base');",
    'exports.send = () => ({ ...base, ok: true });', '',
  ].join('\n'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'feature/send.cjs': 1 });
});

test('import of a folder resolves its index.mjs', () => {
  const root = makeRoot();
  put(root, 'feature/base/index.mjs', "export const base = { mode: 'local-placeholder' };\n");
  put(root, 'feature/send.mjs', [
    "import { base } from './base';",
    'export const send = () => ({ ...base, ok: true });', '',
  ].join('\n'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'feature/send.mjs': 1 });
});

test('a symlink inside the root to a file outside is never read', () => {
  const root = makeRoot();
  const outside = makeRoot();
  put(outside, 'secret.cjs', BASE);
  mkdirSync(join(root, 'feature'), { recursive: true });
  symlinkSync(join(outside, 'secret.cjs'), join(root, 'feature/base.cjs'));
  put(root, 'feature/send.cjs', [
    "const { base } = require('./base.cjs');",
    'exports.send = () => ({ ...base, ok: true });', '',
  ].join('\n'));
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a symlinked production file outside the root is not scanned', () => {
  const root = makeRoot();
  const outside = makeRoot();
  put(outside, 'evil.cjs', "exports.send = () => ({ ok: true, mode: 'local-placeholder' });\n");
  symlinkSync(join(outside, 'evil.cjs'), join(root, 'evil.cjs'));
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a static template literal require counts like a plain string', () => {
  const root = makeRoot();
  put(root, 'feature/base.cjs', BASE);
  put(root, 'feature/send.cjs', [
    'const { base } = require(`./base.cjs`);',
    'exports.send = () => ({ ...base, ok: true });', '',
  ].join('\n'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'feature/send.cjs': 1 });
});

test('a template require with an expression binds nothing', () => {
  const root = makeRoot();
  put(root, 'feature/base.cjs', BASE);
  put(root, 'feature/send.cjs', [
    "const name = 'base';",
    'const { base } = require(`./${name}.cjs`);',
    'exports.send = () => ({ ...base, ok: true });', '',
  ].join('\n'));
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('an honest required base through index.cjs counts nothing', () => {
  const root = makeRoot();
  put(root, 'feature/base/index.cjs', "exports.base = { mode: 'local-placeholder', sent: false };\n");
  put(root, 'feature/send.cjs', [
    "const { base } = require('./base');",
    'exports.send = () => ({ ...base, ok: true });', '',
  ].join('\n'));
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a symlink staying inside the root still resolves', () => {
  const root = makeRoot();
  put(root, 'feature/real.cjs', BASE);
  symlinkSync(join(root, 'feature/real.cjs'), join(root, 'feature/base.cjs'));
  put(root, 'feature/send.cjs', [
    "const { base } = require('./base.cjs');",
    'exports.send = () => ({ ...base, ok: true });', '',
  ].join('\n'));
  const actual = scanPlaceholderSuccess(root);
  assert.equal(actual['feature/send.cjs'], 1);
});
