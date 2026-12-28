// Placeholder census ratchet: every placeholder success site in app
// production code is frozen by file and count. A new site fails by name.
// A removed site fails until the frozen list shrinks in the same change,
// so honesty slices record their progress instead of drifting.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  PLACEHOLDER_CENSUS,
  comparePlaceholderCensus,
  scanPlaceholderSuccess,
} from '../placeholder-census.mjs';

const appRoot = join(dirname(fileURLToPath(import.meta.url)), '..', '..');

test('frozen census matches the app tree exactly', () => {
  const actual = scanPlaceholderSuccess(appRoot);
  const { added, removed } = comparePlaceholderCensus(actual, PLACEHOLDER_CENSUS);
  assert.deepEqual(added, [], `new placeholder success sites: ${added.join(', ')}`);
  assert.deepEqual(removed, [], `sites gone but list not shrunk: ${removed.join(', ')}`);
});

test('a planted new placeholder success site fails by name', () => {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-census-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'),
    "export const send = () => ({ ok: true, mode: 'local-placeholder', queued: true });\n");
  const actual = scanPlaceholderSuccess(root);
  const { added } = comparePlaceholderCensus(actual, {});
  assert.deepEqual(added, ['feature/send.mjs']);
});

test('honest placeholder shapes do not count', () => {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-census-'));
  writeFileSync(join(root, 'honest.mjs'), [
    "export const a = () => ({ ok: false, mode: 'local-placeholder', reason: 'vendor_not_configured' });",
    "export const b = () => ({ ok: true, sent: false, note: 'Queued, not sent. Placeholder item.' });",
    "export const c = () => ({ vendor: 'x', mode: 'placeholder', result: null });",
    'export const d = () => `<input placeholder="Your name">`;',
    '',
  ].join('\n'));
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});

test('a removed site without a list shrink fails by name', () => {
  const { removed } = comparePlaceholderCensus({}, { 'feature/send.mjs': 1 });
  assert.deepEqual(removed, ['feature/send.mjs']);
});

test('test files and the census module itself are excluded', () => {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-census-'));
  mkdirSync(join(root, 'test'), { recursive: true });
  const line = "export const x = () => placeholder('resend', { queued: true });\n";
  writeFileSync(join(root, 'test', 'send.test.mjs'), line);
  writeFileSync(join(root, 'placeholder-census.mjs'), line);
  assert.deepEqual(scanPlaceholderSuccess(root), {});
});
