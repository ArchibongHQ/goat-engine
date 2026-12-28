// Placeholder census security shapes from lane 4760: parentheses
// inside a template expression, plain number spellings under a
// negation, and negated null, undefined, NaN and empty array must
// not hide a site, and honest shapes stay at zero.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function counts(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-security-fix4-'));
  const path = join(root, 'a.mjs');
  mkdirSync(join(path, '..'), { recursive: true });
  writeFileSync(path, source);
  return scanPlaceholderSuccess(root);
}
const wrap = (ok, mode, extra = '') =>
  `export const r = {\n  ok: ${ok},\n${extra}  mode: ${mode},\n};\n`;

test('a parenthesised string inside a template expression counts', () => {
  assert.deepEqual(counts(wrap('true', "`place${('holder')}`")), { 'a.mjs': 1 });
  assert.deepEqual(counts(wrap('true', "`place${(('holder'))}`")), { 'a.mjs': 1 });
});

test('a parenthesised joined value inside a template expression counts', () => {
  assert.deepEqual(counts(wrap('true', "`place${('hold' + 'er')}`")), { 'a.mjs': 1 });
  assert.deepEqual(counts(wrap('true', "`${('place' + 'holder')}`")), { 'a.mjs': 1 });
});

test('ok as a double negation of plain number spellings counts', () => {
  for (const value of ['.5', '1e3', '0x1', '0b1', '0o1', '1_000', '1n', '+1', '5.', '.5e2', '0Xf', '-.5']) {
    assert.deepEqual(counts(wrap(`!!${value}`, "'placeholder'")), { 'a.mjs': 1 }, value);
  }
});

test('ok as a negated null, undefined or NaN counts', () => {
  for (const value of ['null', 'undefined', 'NaN']) {
    assert.deepEqual(counts(wrap(`!${value}`, "'placeholder'")), { 'a.mjs': 1 }, value);
    assert.deepEqual(counts(wrap(`!(${value})`, "'placeholder'")), { 'a.mjs': 1 }, value);
  }
});

test('ok as a double negation of an empty array counts', () => {
  assert.deepEqual(counts(wrap('!![]', "'placeholder'")), { 'a.mjs': 1 });
  assert.deepEqual(counts(wrap('!![ ]', "'placeholder'")), { 'a.mjs': 1 });
});

test('honest number and falsy negation shapes count nothing', () => {
  for (const ok of ['!!0', '!!.0', '!!0e3', '!!0x0', '!!0b0', '!!0_0', '!!0n', '!!+0', '!!null', '!!undefined', '!!NaN', '![]', '!1n', '!.5']) {
    assert.deepEqual(counts(wrap(ok, "'placeholder'")), {}, ok);
  }
  assert.deepEqual(counts(wrap('true', "'placeholder'", '  sent: !!0x0,\n')), {});
  assert.deepEqual(counts(wrap('true', "`place${('live')}`")), {});
});
