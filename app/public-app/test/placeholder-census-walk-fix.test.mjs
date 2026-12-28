// Placeholder census walk shapes from lane 4678: symlinked
// directories and files inside the root count once, never in a loop.
import test from 'node:test';
import assert from 'node:assert/strict';
import { linkSync, mkdtempSync, mkdirSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function makeRoot() {
  return mkdtempSync(join(tmpdir(), 'placeholder-walk-fix-'));
}
function put(root, name, source) {
  const path = join(root, name);
  mkdirSync(join(path, '..'), { recursive: true });
  writeFileSync(path, source);
}
const SITE = "exports.send = () => ({ ok: true, mode: 'local-placeholder' });\n";

test('a loop symlink to the root counts one file once', () => {
  const root = makeRoot();
  put(root, 'feature/send.cjs', SITE);
  symlinkSync(root, join(root, 'loop'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'feature/send.cjs': 1 });
});

test('an alias directory inside the root does not double count', () => {
  const root = makeRoot();
  put(root, 'feature/send.cjs', SITE);
  symlinkSync(join(root, 'feature'), join(root, 'alias'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'feature/send.cjs': 1 });
});

test('an alias file inside the root does not double count', () => {
  const root = makeRoot();
  put(root, 'feature/send.cjs', SITE);
  symlinkSync(join(root, 'feature/send.cjs'), join(root, 'feature/alias.cjs'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'feature/send.cjs': 1 });
});

test('a nested loop symlink counts one file once', () => {
  const root = makeRoot();
  put(root, 'feature/deep/send.cjs', SITE);
  symlinkSync(join(root, 'feature'), join(root, 'feature/deep/up'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'feature/deep/send.cjs': 1 });
});

test('an honest file behind an alias directory counts nothing', () => {
  const root = makeRoot();
  put(root, 'feature/send.cjs',
    "exports.send = () => ({ ok: false, sent: false, mode: 'local-placeholder' });\n");
  symlinkSync(join(root, 'feature'), join(root, 'alias'));
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a file reached only through an alias directory counts once', () => {
  const root = makeRoot();
  put(root, 'test/send.cjs', SITE);
  symlinkSync(join(root, 'test'), join(root, 'alias'));
  assert.deepEqual(scanPlaceholderSuccess(root), { 'alias/send.cjs': 1 });
});

test('a hard link does not double count', () => {
  const root = makeRoot();
  put(root, 'feature/send.cjs', SITE);
  linkSync(join(root, 'feature/send.cjs'), join(root, 'feature/copy.cjs'));
  const actual = scanPlaceholderSuccess(root);
  assert.equal(Object.keys(actual).length, 1);
  assert.equal(Object.values(actual)[0], 1);
});
