// Placeholder census CommonJS require shapes: a placeholder success
// split across a require must count the same as the plain shape.
// Before this, a base object or a completing helper loaded with
// require was unseen, because the imported scan only followed static
// and dynamic imports, so loading the placeholder half through
// CommonJS hid a reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanFiles(files) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-require-'));
  for (const [name, source] of Object.entries(files)) {
    const path = join(root, name);
    mkdirSync(join(path, '..'), { recursive: true });
    writeFileSync(path, source);
  }
  return scanPlaceholderSuccess(root);
}

const BASE = "exports.base = { mode: 'local-placeholder' };\n";

test('spreading a destructured required base beside ok true counts once', () => {
  const actual = scanFiles({
    'feature/base.cjs': BASE,
    'feature/send.cjs': [
      "const { base } = require('./base.cjs');",
      'exports.send = () => ({ ...base, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.cjs': 1 });
});

test('renamed and whole-module required bases count the same way', () => {
  const actual = scanFiles({
    'feature/base.cjs': [
      "const base = { source: 'local_placeholder' };",
      'module.exports = { base, fallback: base };',
      '',
    ].join('\n'),
    'feature/whole.cjs': [
      "const base = { mode: 'local-placeholder' };",
      'module.exports = base;',
      '',
    ].join('\n'),
    'feature/send.cjs': [
      "const { base: renamed, fallback } = require('./base');",
      "const whole = require('./whole.cjs');",
      'exports.send = () => ({ ...renamed, ok: true });',
      'exports.retry = () => Object.assign({}, fallback, { queued: true });',
      'exports.again = () => ({ ...whole, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.cjs': 3 });
});

test('namespace spread and namespace helper call count once each', () => {
  const actual = scanFiles({
    'feature/base.cjs': [
      BASE.trim(),
      'exports.complete = (result) => { result.ok = true; };',
      '',
    ].join('\n'),
    'feature/send.cjs': [
      "const shapes = require('./base.cjs');",
      'exports.send = () => ({ ...shapes.base, ok: true });',
      "const result = { mode: 'local-placeholder' };",
      'shapes.complete(result);',
      'exports.retry = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.cjs': 2 });
});

test('member alias and inline require member count spread and helper', () => {
  const actual = scanFiles({
    'feature/base.cjs': [
      BASE.trim(),
      'module.exports.complete = function (result) { result.ok = true; };',
      '',
    ].join('\n'),
    'feature/send.cjs': [
      "const base = require('./base.cjs').base;",
      'exports.send = () => ({ ...base, ok: true });',
      "exports.retry = () => ({ ...require('./base.cjs').base, queued: true });",
      "const result = { mode: 'local-placeholder' };",
      "require('./base.cjs').complete(result);",
      'exports.again = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.cjs': 3 });
});

test('deleting sent on a required base counts once', () => {
  const actual = scanFiles({
    'feature/base.cjs':
      "exports.base = { ok: true, mode: 'local-placeholder', sent: false };\n",
    'feature/send.cjs': [
      "const shapes = require('./base.cjs');",
      'const { base } = shapes;',
      'delete base.sent;',
      'exports.send = () => base;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.cjs': 1 });
});

test('a require re-export through a middle file counts once', () => {
  const actual = scanFiles({
    'feature/base.cjs': BASE,
    'feature/middle.cjs': [
      "const { base } = require('./base.cjs');",
      'module.exports = { base };',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "import { base } from './middle.cjs';",
      'export const send = () => ({ ...base, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('an ESM base required from CommonJS counts once', () => {
  const actual = scanFiles({
    'feature/base.mjs': "export const base = { mode: 'local-placeholder' };\n",
    'feature/send.cjs': [
      "const { base } = require('./base.mjs');",
      'exports.send = () => ({ ...base, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.cjs': 1 });
});

test('honest required shapes count nothing', () => {
  const actual = scanFiles({
    'feature/base.cjs': [
      "exports.base = { ok: true, mode: 'local-placeholder', sent: false };",
      'exports.refuse = (result) => { result.ok = false; };',
      '',
    ].join('\n'),
    'feature/send.cjs': [
      "const { base, refuse } = require('./base.cjs');",
      'exports.send = () => ({ ...base });',
      "const result = { mode: 'local-placeholder' };",
      'refuse(result);',
      'exports.retry = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, {});
});

test('missing, computed and commented requires count nothing', () => {
  const actual = scanFiles({
    'feature/base.cjs': BASE,
    'feature/send.cjs': [
      "const { base } = require('./missing.cjs');",
      "const { other } = require('some-package');",
      "const path = './base.cjs';",
      'const { base: computed } = require(path);',
      "// const { hidden } = require('./base.cjs');",
      'exports.send = () => ({ ...base, ...other, ...computed, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, {});
});
