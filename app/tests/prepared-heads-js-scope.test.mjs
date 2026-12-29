// Parser slot tests: one uniform verdict on every path, the
// fallback is named and never silent, alias, write and dynamic
// facts come from AST shapes, and the caller wrappers keep the
// old collector authoritative behind the parser veto.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyzeFrontendJs } from '../public-app/prepared-heads-js-scope.mjs';
import {
  adoptedRendererBoundWithParser, featuredRendererBoundWithParser,
} from '../public-app/prepared-heads-frontend-caller.mjs';

const KEYS = ['aliases', 'dynamic', 'engine', 'ok', 'reason',
  'verdict', 'writes'];
const uniformKeys = (out) => assert.deepEqual(
  Object.keys(out).sort(), KEYS);

test('fallback verdict is used, tagged and uniform on bad js', async () => {
  const out = await analyzeFrontendJs('const = ;', {
    fallback: () => ({ bound: false }),
  });
  uniformKeys(out);
  assert.equal(out.engine, 'fallback');
  assert.equal(out.ok, false);
  assert.deepEqual(out.verdict, { bound: false });
  assert.deepEqual(out.aliases, []);
  assert.equal(out.dynamic, false);
});

test('bound fallback verdict counts ok, unbound never does', async () => {
  const bound = await analyzeFrontendJs('const = ;', {
    fallback: () => ({ bound: true }),
  });
  assert.equal(bound.ok, true);
  const bare = await analyzeFrontendJs('const = ;', {
    fallback: () => ({}),
  });
  assert.equal(bare.ok, false);
});

test('no fallback and bad js fails closed by name, uniform', async () => {
  const out = await analyzeFrontendJs('const = ;');
  uniformKeys(out);
  assert.equal(out.ok, false);
  assert.equal(out.verdict, null);
  assert.ok(out.reason);
});

test('parser path or named missing-deps fallback, uniform', async () => {
  const out = await analyzeFrontendJs(
    'const a = {}; const b = a; b.x = 1;');
  uniformKeys(out);
  if (out.engine === 'acorn-eslint-scope') {
    assert.equal(out.ok, true);
    assert.equal(out.reason, null);
    assert.equal(out.verdict, null);
    assert.ok(out.aliases.some((x) => x.name === 'b' && x.of === 'a'));
    assert.ok(out.writes.includes('b.x'));
  } else {
    assert.equal(out.reason, 'parser_deps_missing');
    assert.equal(out.ok, false);
  }
});

test('alias shapes: assignment, member path and chain', async () => {
  const out = await analyzeFrontendJs(
    'let b; b = board.featured12; const c = b; const d = c.slips;');
  if (out.engine !== 'acorn-eslint-scope') return;
  assert.ok(out.aliases.some(
    (x) => x.name === 'b' && x.of === 'board.featured12'));
  assert.ok(out.aliases.some((x) => x.name === 'c' && x.of === 'b'));
  assert.ok(out.aliases.some((x) => x.name === 'd' && x.of === 'c.slips'));
});

test('write shapes: member, computed root, delete, reflective', async () => {
  const out = await analyzeFrontendJs(
    'a.x = 1; a[k] = 2; delete a.y; Object.assign(a, {});'
    + ' Reflect.set(a, k, 3); n += 1;');
  if (out.engine !== 'acorn-eslint-scope') return;
  for (const name of ['a.x', 'a', 'a.y', 'n']) {
    assert.ok(out.writes.includes(name), `write ${name} named`);
  }
});

test('dynamic shapes refuse to fallback by name, facts kept', async () => {
  for (const js of [
    'eval(code);', 'window.eval(code);', 'new Function(code)();',
    'with (obj) { x = 1; }', 'import(name);',
  ]) {
    const out = await analyzeFrontendJs(js, {
      fallback: () => ({ bound: true }),
    });
    uniformKeys(out);
    if (out.reason === 'parser_deps_missing') continue;
    assert.equal(out.engine, 'fallback', js);
    assert.equal(out.reason, 'dynamic_scope_eval_or_with', js);
    assert.equal(out.dynamic, true, js);
  }
});

test('dynamic words in strings and comments earn nothing', async () => {
  const out = await analyzeFrontendJs(
    'const s = "eval(x) with (y) {}"; // eval(z)\nconst b = a;');
  if (out.engine !== 'acorn-eslint-scope') return;
  assert.equal(out.dynamic, false);
  assert.ok(out.aliases.some((x) => x.name === 'b' && x.of === 'a'));
});

test('caller wrappers: collector decides, parser only vetoes', async () => {
  const unbound = await featuredRendererBoundWithParser(
    'const x = 1;');
  assert.equal(unbound.bound, false);
  assert.deepEqual(Object.keys(unbound).sort(),
    ['aliases', 'bound', 'dynamic', 'engine', 'reason', 'writes']);
  const adopted = await adoptedRendererBoundWithParser(
    'const x = 1;');
  assert.equal(adopted.bound, false);
});

test('caller wrapper dynamic veto names its reason', async () => {
  const out = await featuredRendererBoundWithParser(
    'eval(code);');
  assert.equal(out.bound, false);
  if (out.reason !== 'parser_deps_missing') {
    assert.equal(out.reason, 'dynamic_scope_eval_or_with');
    assert.equal(out.dynamic, true);
  }
});
