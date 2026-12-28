// Placeholder census spread shapes: a placeholder success built by
// spreading a same-file base object must count the same as the flat
// shape. Before this, a base holding the placeholder mode spread
// beside ok true escaped both the line scan and the block scan,
// because neither half alone held the whole shape, so spreading
// alone hid a reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-spread-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('placeholder base spread beside ok true counts once, multiline', () => {
  const actual = scanOne([
    "const base = { mode: 'local-placeholder', reason: 'not_configured' };",
    'export const send = () => ({',
    '  ...base,',
    '  ok: true,',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('success base spread beside placeholder mode counts once, single line', () => {
  const actual = scanOne([
    'const okShape = { ok: true, queued: true };',
    "export const send = () => ({ ...okShape, mode: 'local-placeholder' });",
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('queued and mock splits built by spread count', () => {
  const actual = scanOne([
    "const queuedBase = { queued: true };",
    "export const queue = () => ({ ...queuedBase, source: 'local_placeholder' });",
    "const mockBase = { mode: 'mock' };",
    "export const verify = () => ({ ...mockBase, status: 'success' });",
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('a base built by spreading another base carries its evidence', () => {
  const actual = scanOne([
    "const inner = { mode: 'local-placeholder' };",
    'const outer = { ...inner, reason: \'not_configured\' };',
    'export const send = () => ({ ...outer, ok: true });',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('Object.assign joining a base and the other half counts', () => {
  const actual = scanOne([
    "const base = { mode: 'local-placeholder' };",
    'export const send = () => Object.assign({}, base, { ok: true });',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('a spread site already counted flat does not count twice', () => {
  const actual = scanOne([
    "const base = { mode: 'local-placeholder' };",
    'export const send = () => ({',
    '  ...base,',
    '  ok: true,',
    "  mode: 'local-placeholder',",
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('honest spread shapes do not count', () => {
  const actual = scanOne([
    "const base = { mode: 'local-placeholder', reason: 'not_configured' };",
    'export const a = () => ({ ...base, ok: false });',
    'export const b = () => ({ ...base, ok: true, sent: false });',
    'const record = { id: 7, joined: true };',
    'export const c = () => ({ ...record, ok: true });',
    'export const d = (input) => ({ ...input, ok: true });',
    "export const e = () => ({ ...base, note: 'queued for review' });",
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('guarded local mock built by spread does not count', () => {
  const actual = scanOne([
    "const mockBase = { mode: 'mock' };",
    'export function verify(localMock) {',
    "  if (localMock()) return { ...mockBase, status: 'success' };",
    "  return { status: 'unknown', reason: 'payments_not_configured' };",
    '}',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});
