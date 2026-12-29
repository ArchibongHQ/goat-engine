// Parser slot prep tests: fallback is named, never silent; when
// deps are installed the parser path reports aliases and writes.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyzeFrontendJs } from '../public-app/prepared-heads-js-scope.mjs';

test('fallback verdict is used and tagged when forced by bad js', async () => {
  const out = await analyzeFrontendJs('const = ;', {
    fallback: () => ({ bound: false }),
  });
  assert.equal(out.engine, 'fallback');
  assert.deepEqual(out.verdict, { bound: false });
});

test('no fallback and bad js fails closed by name', async () => {
  const out = await analyzeFrontendJs('const = ;');
  assert.equal(out.ok, false);
  assert.ok(out.reason);
});

test('parser path or named missing-deps fallback', async () => {
  const out = await analyzeFrontendJs(
    'const a = {}; const b = a; b.x = 1;');
  if (out.engine === 'acorn-eslint-scope') {
    assert.equal(out.ok, true);
    assert.ok(out.aliases.some((x) => x.name === 'b' && x.of === 'a'));
  } else {
    assert.equal(out.reason, 'parser_deps_missing');
  }
});
