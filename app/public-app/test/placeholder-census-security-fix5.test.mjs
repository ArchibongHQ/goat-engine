// Placeholder census security shapes from lane 4774: a comment
// inside a template expression must not hide the joined
// placeholder value, and honest shapes stay at zero.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function counts(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-security-fix5-'));
  writeFileSync(join(root, 'a.mjs'), source);
  return scanPlaceholderSuccess(root);
}
const wrap = (ok, mode, extra = '') =>
  `export const r = {\n  ok: ${ok},\n${extra}  mode: ${mode},\n};\n`;

test('a block comment inside a template expression counts', () => {
  assert.deepEqual(counts(wrap('true', "`place${/*x*/'holder'}`")), { 'a.mjs': 1 });
  assert.deepEqual(counts(wrap('true', "`place${'holder'/*x*/}`")), { 'a.mjs': 1 });
  assert.deepEqual(counts(wrap('true', "`${/*x*/'place'/*y*/+/*z*/'holder'}`")), { 'a.mjs': 1 });
});

test('a line comment inside a template expression counts', () => {
  assert.deepEqual(counts(wrap('true', "`place${//x\n'holder'}`")), { 'a.mjs': 1 });
});

test('a comment inside a nested template expression counts', () => {
  assert.deepEqual(counts(wrap('true', "`place${`hold${/*x*/'er'}`}`")), { 'a.mjs': 1 });
  assert.deepEqual(counts(wrap('true', "`place${(/*x*/'holder')}`")), { 'a.mjs': 1 });
});

test('honest comment and template shapes count nothing', () => {
  // Comment text in the string part of a template is data, and a
  // live value beside a comment stays live.
  assert.deepEqual(counts(wrap('true', "`place${/*x*/'live'}`")), {});
  assert.deepEqual(counts(wrap('true', "'live'", '  note: `/* placeholder */`,\n')), {});
  assert.deepEqual(counts(wrap('true', "`place${/*x*/'holder'}`", '  sent: false,\n')), {});
  assert.deepEqual(counts('export const r = { ok: true, mode: `live${/* placeholder */\'x\'}` };\n'), {});
});
