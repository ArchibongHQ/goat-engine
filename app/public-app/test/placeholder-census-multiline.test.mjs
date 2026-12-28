// Placeholder census multiline shapes: a placeholder success object
// split across lines must count the same as the one-line shape. Before
// this, formatting alone hid a reintroduced placeholder success from
// the ratchet, because ok true and the placeholder mode sat on
// different lines and the line scan never saw them together.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-multiline-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('ok true and placeholder mode on different lines count once', () => {
  const actual = scanOne([
    'export const send = () => ({',
    '  ok: true,',
    "  mode: 'local-placeholder',",
    '  queued: true,',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('placeholder mode before ok true counts, either field order', () => {
  const actual = scanOne([
    'export const send = () => ({',
    "  mode: 'placeholder',",
    '  ok: true,',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('queued true and mock success split across lines count', () => {
  const actual = scanOne([
    'export const queue = () => ({',
    '  queued: true,',
    "  source: 'local_placeholder',",
    '});',
    'export const verify = () => ({',
    "  status: 'success',",
    "  mode: 'mock',",
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('a nested multiline placeholder success counts once, outer does not', () => {
  const actual = scanOne([
    'export const send = () => ({',
    '  result: {',
    '    ok: true,',
    "    mode: 'local-placeholder',",
    '  },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('honest multiline shapes do not count', () => {
  const actual = scanOne([
    'export const a = () => ({',
    '  ok: false,',
    "  mode: 'local-placeholder',",
    "  reason: 'vendor_not_configured',",
    '});',
    'export const b = () => ({',
    '  ok: true,',
    '  sent: false,',
    "  mode: 'local-placeholder',",
    '});',
    'export const c = () => ({',
    '  ok: true,',
    '  joined: true,',
    "  note: 'Real records, plus any local placeholder items.',",
    '});',
    'export const d = () => ({',
    '  ok: true,',
    '  item: { placeholder: true, readOnly: false },',
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('guarded local mock split across lines does not count', () => {
  const actual = scanOne([
    'export function verify(localMock) {',
    '  if (localMock()) return {',
    "    status: 'success',",
    "    mode: 'mock',",
    '  };',
    "  return { status: 'unknown', reason: 'payments_not_configured' };",
    '}',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('braces inside strings and comments do not split a block', () => {
  const actual = scanOne([
    'export const send = () => ({',
    '  ok: true,',
    "  note: 'closing brace } and opening brace { in prose',",
    '  // a comment with a brace } naming placeholder',
    "  mode: 'local-placeholder',",
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('placeholder helper split across lines still marks call sites', () => {
  const actual = scanOne([
    'const placeholder = (kind, detail) => ({',
    '  ok: true,',
    "  mode: 'local-placeholder',",
    '  kind,',
    '  ...detail,',
    '});',
    "export const send = () => placeholder('resend', { queued: true });",
    '',
  ].join('\n'));
  // The helper object counts once and the call site counts once.
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('a local mock guard in an earlier statement does not exempt a site', () => {
  const actual = scanOne([
    'export function verify(localMock) {',
    '  localMock();',
    '  return {',
    "    status: 'success',",
    "    mode: 'mock',",
    '  };',
    '}',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});
