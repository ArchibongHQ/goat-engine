// Placeholder census deletion shapes: a placeholder success completed
// by deleting the sent false honesty blocker must count the same as
// the plain shape. Before this, a base with ok true, a placeholder
// mode and sent false counted nothing, and deleting sent removed the
// blocker unseen, so one delete hid a reintroduced placeholder
// success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-deletion-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('deleting sent from a placeholder success base counts once', () => {
  const actual = scanOne([
    "const result = { ok: true, mode: 'local-placeholder', sent: false };",
    'delete result.sent;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('deleting sent through an alias and bracket spelling counts once', () => {
  const actual = scanOne([
    "const result = { ok: true, source: 'local_placeholder', sent: false };",
    'const alias = result;',
    "delete alias['sent'];",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('Reflect.deleteProperty removing sent counts once', () => {
  const actual = scanOne([
    "const result = { status: 'success', mode: 'mock', sent: false };",
    "Reflect.deleteProperty(result, 'sent');",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('mutation then deletion completing the shape counts once', () => {
  const actual = scanOne([
    "const result = { mode: 'local-placeholder', sent: false };",
    'result.ok = true;',
    'delete result.sent;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('helper deleting sent from its parameter counts at the call', () => {
  const actual = scanOne([
    'function clearSent(target) { delete target.sent; }',
    "const result = { ok: true, mode: 'local-placeholder', sent: false };",
    'clearSent(result);',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('sent false assigned again after deletion stays honest', () => {
  const actual = scanOne([
    "const result = { ok: true, mode: 'local-placeholder', sent: false };",
    'delete result.sent;',
    'result.sent = false;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('deleting sent from an honest ok false base counts nothing', () => {
  const actual = scanOne([
    "const result = { ok: false, mode: 'local-placeholder', sent: false, reason: 'not_configured' };",
    'delete result.sent;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('deletion named in a comment and an uncalled helper count nothing', () => {
  const actual = scanOne([
    'function clearSent(target) { delete target.sent; }',
    "const result = { ok: true, mode: 'local-placeholder', sent: false };",
    '// delete result.sent;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});
