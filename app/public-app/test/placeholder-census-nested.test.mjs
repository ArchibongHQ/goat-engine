// Placeholder census nested shapes: a placeholder success split across
// nested objects must count the same as the flat shape. Before this,
// ok true on the outer object with the placeholder mode inside a
// result envelope escaped both the line scan and the innermost block
// scan, so nesting alone hid a reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-nested-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('ok true outside, placeholder mode inside result envelope counts once', () => {
  const actual = scanOne([
    'export const send = () => ({',
    '  ok: true,',
    '  result: {',
    "    mode: 'local-placeholder',",
    '  },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('placeholder mode outside, ok true inside detail envelope counts once', () => {
  const actual = scanOne([
    'export const send = () => ({',
    "  mode: 'local-placeholder',",
    '  detail: {',
    '    ok: true,',
    '  },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('queued and mock success split across the envelope count', () => {
  const actual = scanOne([
    'export const queue = () => ({',
    '  queued: true,',
    '  data: {',
    "    source: 'local_placeholder',",
    '  },',
    '});',
    'export const verify = () => ({',
    "  status: 'success',",
    '  meta: {',
    "    mode: 'mock',",
    '  },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('parent own fields holding the whole shape count beside a nested object', () => {
  const actual = scanOne([
    'export const send = () => ({',
    '  ok: true,',
    "  mode: 'local-placeholder',",
    '  item: { id: 7 },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('a counted inner site suppresses its ancestors, no double count', () => {
  const actual = scanOne([
    'export const send = () => ({',
    '  ok: true,',
    '  result: {',
    '    ok: true,',
    "    mode: 'local-placeholder',",
    '  },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('honest nested shapes do not count', () => {
  const actual = scanOne([
    'export const a = () => ({',
    '  ok: true,',
    '  item: { placeholder: true, readOnly: false },',
    '});',
    'export const b = () => ({',
    '  ok: false,',
    '  result: {',
    "    mode: 'local-placeholder',",
    "    reason: 'vendor_not_configured',",
    '  },',
    '});',
    'export const c = () => ({',
    '  ok: true,',
    '  sent: false,',
    '  result: {',
    "    mode: 'local-placeholder',",
    '  },',
    '});',
    'export const d = () => ({',
    '  ok: true,',
    '  result: { id: 7, joined: true },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('guarded local mock split across the envelope does not count', () => {
  const actual = scanOne([
    'export function verify(localMock) {',
    '  if (localMock()) return {',
    "    status: 'success',",
    '    meta: {',
    "      mode: 'mock',",
    '    },',
    '  };',
    "  return { status: 'unknown', reason: 'payments_not_configured' };",
    '}',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});
