import { test } from 'node:test';
import assert from 'node:assert/strict';
import { VIEW_ONLY_HEADERS, wrapViewOnly } from './view-only.js';

test('headers serve inline, never as an attachment', () => {
  assert.match(VIEW_ONLY_HEADERS['content-disposition'], /^inline/);
  assert.equal(VIEW_ONLY_HEADERS['cache-control'], 'private, no-store');
  assert.equal(VIEW_ONLY_HEADERS['x-content-type-options'], 'nosniff');
});

test('guard blocks print, save and context menu affordances', () => {
  const out = wrapViewOnly('<html><body><h1>Board</h1></body></html>');
  assert.match(out, /@media print/);
  assert.match(out, /contextmenu/);
  assert.match(out, /preventDefault/);
  assert.ok(out.indexOf('Board') < out.indexOf('contextmenu'));
});

test('guard is added when the document has no body close tag', () => {
  const out = wrapViewOnly('<h1>Board</h1>');
  assert.match(out, /contextmenu/);
});
