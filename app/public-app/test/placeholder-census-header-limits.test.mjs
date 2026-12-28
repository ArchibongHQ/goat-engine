// Placeholder census named limits from lane 4791: shapes the
// census does not read must be named in the module header, so a
// clean census never claims wider coverage than the code has.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function counts(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-header-limits-'));
  writeFileSync(join(root, 'a.mjs'), source);
  return scanPlaceholderSuccess(root);
}

const header = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), '..', 'placeholder-census.mjs'),
  'utf8',
).split('\nimport ')[0].replace(/^\/\/ ?/gm, '').replace(/\s+/g, ' ').toLowerCase();

test('header names every unread shape from lane 4791', () => {
  for (const phrase of [
    'a negated void zero outcome',
    'a double negation of an empty object',
    'an outcome written as a boolean call',
    'a mode written with string.raw',
    'a tracked field written as a double negation of a hex number',
  ]) {
    assert.ok(header.includes(phrase), `header must name: ${phrase}`);
  }
});

test('named limit shapes count zero as documented', () => {
  const wrap = (ok, mode) => `export const r = {\n  ok: ${ok},\n  mode: ${mode},\n};\n`;
  assert.deepEqual(counts(wrap('!void 0', "'placeholder'")), {});
  assert.deepEqual(counts(wrap('!!{}', "'placeholder'")), {});
  assert.deepEqual(counts(wrap('Boolean(true)', "'placeholder'")), {});
  assert.deepEqual(counts(wrap('true', 'String.raw`placeholder`')), {});
  assert.deepEqual(counts("export const r = { tracked: !!0x1, mode: 'placeholder' };\n"), {});
});
