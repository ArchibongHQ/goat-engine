// Featured 12 renderer tests. The served featured surface is
// rebuilt from an allowlist: forged codes and links are stripped,
// Feeling Lucky is never a row, slot 12 is a named exception, free
// trial gets no featured codes or legs, and the subscriber files
// render featured before adopted 51. No merge, deploy or payment.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  boardForTier, cleanFeatured12,
} from '../public-app/board-feed.mjs';
import { parseFeaturedRenderer } from
  '../public-app/prepared-heads-featured-caller.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const raw = {
  slips: [
    { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123',
      sportybet_link: 'https://evil.example/ABC123',
      combined_odds: 1.9, presentation_html: '<script>x</script>',
      legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes',
        specifier: '1.5', bookie_odds: 1.9 }] },
    { key: 'double_pick', status: 'BOOKED', booking_code: 'bad!',
      legs: [{ fixture: 'C v D', market: 'BTTS', outcome: 'Yes',
        bookie_odds: 1.8 }] },
    { key: 'feeling_lucky_whatsapp', status: 'BOOKED',
      booking_code: 'TEST01',
      legs: [{ fixture: 'E v F', market: 'Over', bookie_odds: 2 }] },
    { key: 'not_a_featured_key', status: 'BOOKED',
      booking_code: 'TEST06', legs: [] },
  ],
  rejected_audit_log: [{ detail: 'must not serve' }], // rule-map: D36 effect=gate
};

test('featured surface is allowlisted and link rebuilt', () => {
  const featured = cleanFeatured12(raw);
  assert.equal(featured.slips.length, 12);
  const single = featured.slips[0];
  assert.equal(single.code, 'ABC123');
  assert.match(single.loadUrl, /sportybet\.com\/ng\/\?shareCode=ABC123/);
  assert.equal(single.legs.length, 1);
  assert.equal(JSON.stringify(featured).includes('evil.example'), false);
  assert.equal(JSON.stringify(featured).includes('script'), false);
  assert.equal(JSON.stringify(featured).includes('must not serve'), false);
  assert.equal(JSON.stringify(featured).includes('TEST06'), false);
  const double = featured.slips.find((x) => x.key === 'double_pick');
  assert.equal(double.code, null);
  assert.equal(double.loadUrl, null);
  assert.equal(double.status, 'EMPTY');
  assert.deepEqual(double.legs, []);
  assert.match(double.shortfallReason, /code was invalid/);
  assert.equal(JSON.stringify(featured).includes('TEST01'), false);
  assert.ok(featured.slips.every(
    (x) => x.rowId === `featured12_${x.key}`
      && x.section === 'featured12' && x.sourceKey === x.key));
  const slot12 = featured.slips.at(-1);
  assert.equal(slot12.key, 'slot12_pending_category');
  assert.equal(slot12.rowId, 'featured12_slot12_pending_category');
  assert.equal(slot12.slot, 12);
  assert.equal(slot12.status, 'NAMED_EXCEPTION');
  assert.equal(slot12.code, null);
  assert.equal(slot12.loadUrl, null);
  assert.deepEqual(slot12.legs, []);
});

test('paid tier serves featured, free trial serves none', () => {
  const board = { status: 'published', date: '2026-12-29',
    source: 'test', slips: [], fixtures: [], featured12: raw,
    counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
  const paid = boardForTier(board, 'jjc');
  assert.equal(paid.featured12.slips[0].code, 'ABC123');
  const free = boardForTier(board, 'free-trial');
  assert.equal(free.featured12.reason, 'free_trial_summary');
  assert.ok(free.featured12.slips.every(
    (x) => x.code === null && x.legs.length === 0));
});

test('subscriber files render featured before adopted 51', () => {
  const html = readFileSync(
    join(HERE, '../public-app/index.html'), 'utf8');
  const js = readFileSync(join(HERE, '../public-app/app.js'), 'utf8');
  assert.ok(html.indexOf('id="featured12"') >= 0); // rule-map: D36 effect=cap
  assert.ok(html.indexOf('id="featured12"')
    < html.indexOf('id="boardSlips"'));
  assert.match(js, /function featured12Cards/);
  assert.match(js, /featured12Cards\(b\.featured12\)/);
  assert.match(js, /feeling_lucky_whatsapp/);
});

test('empty, unavailable and invalid-code rows serve no legs', () => {
  const leg = { fixture: 'A v B', market: 'Over', outcome: 'Yes',
    bookie_odds: 1.9 };
  const featured = cleanFeatured12({ slips: [
    { key: 'single_pick', status: 'EMPTY', combined_odds: 1.9,
      shortfall_reason: 'No strict value today', legs: [leg] },
    { key: 'double_pick', status: 'BOOKED', booking_code: 'bad!',
      combined_odds: 1.8, legs: [leg] },
    { key: 'steady_5', status: 'UNAVAILABLE', combined_odds: 2.1,
      shortfall_reason: 'Not publicly available', legs: [leg] },
    { key: 'consensus_8', status: 'SHORT_SHIPPED',
      booking_code: 'ABC123', combined_odds: 2.4,
      shortfall_reason: 'Only 3 strict legs', legs: [leg] },
  ] });
  const byKey = Object.fromEntries(
    featured.slips.map((x) => [x.key, x]));
  for (const key of ['single_pick', 'double_pick', 'steady_5']) {
    assert.deepEqual(byKey[key].legs, [], key);
    assert.equal(byKey[key].legsCount, 0, key);
    assert.equal(byKey[key].combinedOdds, null, key);
    assert.equal(byKey[key].code, null, key);
  }
  assert.equal(byKey.single_pick.status, 'EMPTY');
  assert.equal(byKey.single_pick.shortfallReason,
    'No strict value today');
  assert.equal(byKey.double_pick.status, 'EMPTY');
  assert.match(byKey.double_pick.shortfallReason, /code was invalid/);
  assert.equal(byKey.steady_5.status, 'UNAVAILABLE');
  assert.equal(byKey.consensus_8.status, 'SHORT_SHIPPED');
  assert.equal(byKey.consensus_8.legs.length, 1);
  assert.equal(byKey.consensus_8.combinedOdds, 2.4);
});

test('shortfall reason survives the paid boardForTier re-clean', () => {
  const board = { status: 'published', date: '2026-12-29',
    source: 'test', slips: [], fixtures: [],
    counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 },
    featured12: cleanFeatured12({ slips: [
      { key: 'single_pick', status: 'EMPTY',
        shortfall_reason: 'No strict value today', legs: [] },
      { key: 'consensus_8', status: 'SHORT_SHIPPED',
        booking_code: 'ABC123', combined_odds: 2.4,
        shortfall_reason: 'Only 3 strict legs',
        legs: [{ fixture: 'A v B', market: 'Over',
          outcome: 'Yes', bookie_odds: 1.9 }] },
    ] }) };
  const paid = boardForTier(board, 'jjc');
  const byKey = Object.fromEntries(
    paid.featured12.slips.map((x) => [x.key, x]));
  assert.equal(byKey.single_pick.shortfallReason,
    'No strict value today');
  assert.equal(byKey.consensus_8.shortfallReason,
    'Only 3 strict legs');
  assert.equal(byKey.consensus_8.code, 'ABC123');
  assert.equal(byKey.consensus_8.legs.length, 1);
});

test('featured proof needs the renderer call shape, not a string', () => {
  assert.equal(parseFeaturedRenderer(
    "const x = 'featured12 featuredSlips';"), false);
  assert.equal(parseFeaturedRenderer(
    'function featured12Cards(f) { return ""; }'), false);
  const js = readFileSync(join(HERE, '../public-app/app.js'), 'utf8');
  assert.equal(parseFeaturedRenderer(js), true);
});

// The exact call shape as dead text earns nothing, wherever the
// dead text sits: string, template or regex literal, or a line
// or block comment. Only the same shape as live code counts.
test('dead call shape earns no featured renderer proof', () => {
  const shape = "function featured12Cards(f){} "
    + "$('featured12').innerHTML=featured12Cards(b.featured12); "
    + "$('boardSlips').innerHTML='';";
  assert.equal(parseFeaturedRenderer(
    `const dead = "${shape}";`), false, 'string literal');
  assert.equal(parseFeaturedRenderer(
    'const dead = `' + shape + '`;'), false, 'template literal');
  assert.equal(parseFeaturedRenderer(
    `const dead = /${shape}/;`), false, 'regex literal');
  assert.equal(parseFeaturedRenderer(
    shape.split('; ').map((line) => `// ${line}`).join('\n')),
  false, 'line comments');
  assert.equal(parseFeaturedRenderer(
    `/* ${shape} */`), false, 'block comment');
  // A live definition beside a dead assignment, and a dead
  // definition beside live assignments, both still fail.
  assert.equal(parseFeaturedRenderer(
    'function featured12Cards(f){return "";}\n'
    + `const dead = "${shape}";`), false, 'dead assignment');
  assert.equal(parseFeaturedRenderer(
    `const dead = "function featured12Cards(f){}";\n`
    + "$('featured12').innerHTML=featured12Cards(b.featured12);\n"
    + "$('boardSlips').innerHTML='';"),
  false, 'dead definition');
  // The same shape as live code is the positive control.
  assert.equal(parseFeaturedRenderer(
    'function featured12Cards(f){return "";}\n'
    + "$('featured12').innerHTML=featured12Cards(b.featured12);\n"
    + "$('boardSlips').innerHTML='';"), true, 'live code');
});

// A regex literal in statement position after a block close or a
// control head close is still dead text: the slash opens a regex,
// not division, so its contents earn nothing. Division after a
// value parenthesis, bracket or object brace stays division and
// must not mask the live shape beside it.
test('statement-position regex earns no featured renderer proof', () => {
  const shape = "function featured12Cards(f){} "
    + "$('featured12').innerHTML=featured12Cards(b.featured12); "
    + "$('boardSlips').innerHTML='';";
  assert.equal(parseFeaturedRenderer(
    `function f(){} /${shape}/.test(x);`),
  false, 'regex after function block close');
  assert.equal(parseFeaturedRenderer(
    `if (x) /${shape}/.test(x);`),
  false, 'regex as if statement body');
  assert.equal(parseFeaturedRenderer(
    `while (x) /${shape}/.test(x);`),
  false, 'regex as while statement body');
  assert.equal(parseFeaturedRenderer(
    `{ } /${shape}/.test(x);`),
  false, 'regex after bare block close');
  const live = 'function featured12Cards(f){return "";}\n'
    + "$('featured12').innerHTML=featured12Cards(b.featured12);\n"
    + "$('boardSlips').innerHTML='';";
  assert.equal(parseFeaturedRenderer(
    `const y = (a + b) / 2;\n${live}`), true, 'paren division');
  assert.equal(parseFeaturedRenderer(
    `const y = arr[0] / 2;\n${live}`), true, 'bracket division');
  assert.equal(parseFeaturedRenderer(
    `const y = ({ a: 4 }).a / 2;\n${live}`), true, 'object division');
});

// A regex after an expression keyword is still dead text. The
// slash after throw, instanceof or extends opens a regex, never
// division, so the exact call shape inside it earns nothing.
// Export default is module syntax; the served app.js is a classic
// script, so the real parser gate refuses it closed. // rule-map: D36 effect=gate
test('keyword-position regex earns no featured renderer proof', () => {
  const shape = "function featured12Cards(f){} "
    + "$('featured12').innerHTML=featured12Cards(b.featured12); "
    + "$('boardSlips').innerHTML='';";
  assert.equal(parseFeaturedRenderer(
    `throw /${shape}/;`), false, 'regex after throw');
  assert.equal(parseFeaturedRenderer(
    `export default /${shape}/;`), false, 'regex after export default');
  assert.equal(parseFeaturedRenderer(
    `const y = x instanceof /${shape}/;`),
  false, 'regex after instanceof');
  assert.equal(parseFeaturedRenderer(
    `class A extends /${shape}/ {}`), false, 'regex after extends');
  assert.equal(parseFeaturedRenderer(
    `async function f() { await /${shape}/.test(x); }`),
  false, 'regex after await');
  assert.equal(parseFeaturedRenderer(
    `for (const x of /${shape}/.source) {}`),
  false, 'regex after for-of');
});

// A division slash must not pair with a later real regex opener
// and leak that regex body as live code. Each shape below divides
// by two, then carries the exact call shape inside a spaced regex
// literal. Every one earns nothing.
test('division pairing leaks no featured renderer proof', () => {
  const shape = "function featured12Cards(f){} "
    + "$('featured12').innerHTML=featured12Cards(b.featured12); "
    + "$('boardSlips').innerHTML='';";
  const dead = `/ ${shape}/.test(x);`;
  const cases = [
    [`x++ / 2; ${dead}`, 'postfix increment division'],
    [`x-- / 2; ${dead}`, 'postfix decrement division'],
    [`const y = a ? 1 : { a: 4 } / 2; ${dead}`,
      'object after ternary colon division'],
    [`const y = { a: { b: 4 } } / 2; ${dead}`,
      'nested object colon division'],
    [`const y = a > { a: 4 } / 2; ${dead}`,
      'object after greater-than division'],
    [`const y = [...{ a: 4 } / 2]; ${dead}`,
      'object after spread division'],
    [`const y = function () {} / 2; ${dead}`,
      'function expression division'],
    [`const y = (() => {}) / 2; ${dead}`,
      'arrow block division'],
    [`const y = class {} / 2; ${dead}`,
      'class expression division'],
    [`try { throw { a: 4 } / 2; } catch { ${dead} }`,
      'throw object division'],
    [`export default { a: 4 } / 2; ${dead}`,
      'export default object division'],
    [`var await = 4; await / 2; ${dead}`,
      'await identifier division'],
    [`var of = 4; of / 2; ${dead}`, 'of identifier division'],
  ];
  for (const [code, label] of cases) {
    assert.equal(parseFeaturedRenderer(code), false, label);
  }
  // Division beside the live shape still proves true, so the
  // tokenizer is not simply refusing every slash.
  const live = 'function featured12Cards(f){return "";}\n'
    + "$('featured12').innerHTML=featured12Cards(b.featured12);\n"
    + "$('boardSlips').innerHTML='';";
  assert.equal(parseFeaturedRenderer(
    `x++ / 2;\n${live}`), true, 'live after postfix division');
  assert.equal(parseFeaturedRenderer(
    `const y = { a: { b: 4 } } / 2;\n${live}`),
  true, 'live after object division');
  assert.equal(parseFeaturedRenderer(
    `const y = class {} / 2;\n${live}`),
  true, 'live after class expression division');
});

// Class bodies carry declaration and expression brace kinds. The
// member context must read both, or an async or generator method
// and a static block lose their keyword context: await and yield
// read as plain identifiers, the slash reads as division, and the
// regex body leaks as live code. Each shape below carries the
// exact call shape inside such a regex and earns nothing.
test('class-context regex earns no featured renderer proof', () => {
  const shape = "function featured12Cards(f){} "
    + "$('featured12').innerHTML=featured12Cards(b.featured12); "
    + "$('boardSlips').innerHTML='';";
  const cases = [
    [`class A { async m() { await /${shape}/.test(x); } }`,
      'regex after await in async class method'],
    [`class A { *m() { yield /${shape}/.test(x); } }`,
      'regex after yield in generator class method'],
    [`class A { static { await /${shape}/.test(x); } }`,
      'regex after await in static block'],
    [`class A { static async m() { await /${shape}/.test(x); } }`,
      'regex after await in static async class method'],
    [`class A { async *m() { yield /${shape}/.test(x); } }`,
      'regex after yield in async generator class method'],
    [`const A = class { async m() { await /${shape}/.test(x); } };`,
      'regex after await in class expression method'],
    [`class A { n() {} async m() { await /${shape}/.test(x); } }`,
      'regex after await in second class method'],
    [`class A { x = 1; async m() { await /${shape}/.test(x); } }`,
      'regex after await in method after field'],
    [`switch (x) { case 1: /${shape}/.test(x); }`,
      'regex in switch case body'],
  ];
  for (const [code, label] of cases) {
    assert.equal(parseFeaturedRenderer(code), false, label);
  }
  // Division inside a class beside the live shape still proves
  // true, so class context is not simply refusing every slash.
  const live = 'function featured12Cards(f){return "";}\n'
    + "$('featured12').innerHTML=featured12Cards(b.featured12);\n"
    + "$('boardSlips').innerHTML='';";
  assert.equal(parseFeaturedRenderer(
    `class A { async m() { const y = x / 2; } }\n${live}`),
  true, 'live after class method division');
  assert.equal(parseFeaturedRenderer(
    `class A { static { const y = x / 2; } }\n${live}`),
  true, 'live after static block division');
});

// A class field needs no semicolon before the next member when
// a line terminator separates them. Member-key expectation must
// be restored at that boundary, or the next async or generator
// method reads as a plain call and block, await or yield reads
// as a plain identifier, and the regex after it leaks. Each
// shape below carries the exact call shape inside such a regex
// after a no-semicolon field and earns nothing.
test('no-semicolon class field leaks no featured proof', () => {
  const shape = "function featured12Cards(f){} "
    + "$('featured12').innerHTML=featured12Cards(b.featured12); "
    + "$('boardSlips').innerHTML='';";
  const asyncMethod = `async m() { await /${shape}/.test(x); }`;
  const cases = [
    [`class A { x = 1\n ${asyncMethod} }`,
      'async method after field initializer'],
    [`class A { x\n ${asyncMethod} }`,
      'async method after bare field'],
    [`class A { x\n *m() { yield /${shape}/.test(x); } }`,
      'generator method after bare field'],
    [`class A { x = 1\n static ${asyncMethod} }`,
      'static async method after field initializer'],
    [`class A { x = 1\n async *m() { yield /${shape}/.test(x); } }`,
      'async generator after field initializer'],
    [`class A { 'x' = 1\n ${asyncMethod} }`,
      'async method after string field'],
    [`class A { ['x'] = 1\n ${asyncMethod} }`,
      'async method after computed field'],
    [`class A { #x = 1\n ${asyncMethod} }`,
      'async method after private field'],
    [`class A { x = f(1)\n ${asyncMethod} }`,
      'async method after call initializer'],
    [`class A { x = {}\n ${asyncMethod} }`,
      'async method after object initializer'],
    [`class A { x = () => 1\n ${asyncMethod} }`, // rule-map: D36 effect=cap
      'async method after arrow initializer'],
    [`class A { x = async () => await y\n ${asyncMethod} }`,
      'async method after async arrow initializer'],
    ['class A { x = `t`\n ' + asyncMethod + ' }',
      'async method after template initializer'],
    [`class A { x = 1\n y = 2\n ${asyncMethod} }`,
      'async method after chained fields'],
    [`class A { x\n async ['m']() { await /${shape}/.test(x); } }`,
      'computed async method after bare field'],
    [`class A { x = 1\n async #m() { await /${shape}/.test(x); } }`,
      'private async method after field initializer'],
    [`class A { x = 1\n async 'm'() { await /${shape}/.test(x); } }`,
      'string async method after field initializer'],
    [`class A { accessor x = 1\n ${asyncMethod} }`,
      'async method after accessor field'],
    [`class A { static x = 1\n ${asyncMethod} }`,
      'async method after static field'],
  ];
  for (const [code, label] of cases) {
    assert.equal(parseFeaturedRenderer(code), false, label);
  }
  // Multi-line initializer continuations beside the live shape
  // still prove true: restoration must not refuse lawful code
  // or mask the division inside the following method.
  const live = 'function featured12Cards(f){return "";}\n'
    + "$('featured12').innerHTML=featured12Cards(b.featured12);\n"
    + "$('boardSlips').innerHTML='';";
  const continuations = [
    'class A { x = a\n .b\n async m() { const y = x / 2; } }',
    'class A { x = a\n instanceof B\n async m() { const y = x / 2; } }',
    'class A { x = a +\n b\n async m() { const y = x / 2; } }',
    'class A { x = a\n [b]\n async m() { const y = x / 2; } }',
    'class A { x = a\n (b)\n async m() { const y = x / 2; } }',
    'class A { x = a\n * b\n async m() { const y = x / 2; } }',
    'class A { x = a\n / b\n async m() { const y = x / 2; } }',
    'class A { x = () => a\n instanceof B\n'
      + ' async m() { const y = x / 2; } }',
    'class A { x = 1\n async m() { const y = x / 2; } }',
  ];
  for (const code of continuations) {
    assert.equal(parseFeaturedRenderer(`${code}\n${live}`), true, code);
  }
});

// Fresh-review neighbours of the no-semicolon field boundary: a
// field initializer ending in a value parenthesis (call,
// grouping, optional call, arrow-body call) still ends the
// field, a U+2028 or U+2029 inside a block comment still
// separates field from member, and in or instanceof after a
// bare field is the next member name, not a continuation.
test('paren field, comment terminator, keyword name leak nothing',
  () => {
    const shape = "function featured12Cards(f){} "
      + "$('featured12').innerHTML=featured12Cards(b.featured12); "
      + "$('boardSlips').innerHTML='';";
    const asyncMethod = `async m() { await /${shape}/.test(x); }`;
    const asyncGen = `async *m() { yield /${shape}/.test(x); }`;
    const staticBlock = `static { await /${shape}/.test(x); }`;
    const cases = [
      [`class A { x = f(1)\n ${asyncGen} }`,
        'async generator after call initializer'],
      [`class A { x = f(1)\n ${staticBlock} }`,
        'static block after call initializer'],
      [`class A { x = (1 + 2)\n ${asyncMethod} }`,
        'async method after grouping initializer'],
      [`class A { x = f?.(1)\n ${asyncMethod} }`,
        'async method after optional call initializer'],
      [`class A { x = a.b(1)\n ${asyncMethod} }`,
        'async method after member call initializer'],
      [`class A { x = new F(1)\n ${asyncMethod} }`,
        'async method after new initializer'],
      [`class A { x = (() => 1)()\n ${asyncMethod} }`, // rule-map: D36 effect=cap
        'async method after IIFE initializer'],
      [`class A { x = () => f(1)\n ${asyncMethod} }`,
        'async method after arrow-body call initializer'],
      [`class A { x = async () => f(1)\n ${asyncGen} }`,
        'async generator after async arrow call initializer'],
      [`class A { x = 1 /*\u2028*/ ${asyncMethod} }`,
        'async method after U+2028 in block comment'],
      [`class A { x = 1 /*\u2029*/ ${asyncMethod} }`,
        'async method after U+2029 in block comment'],
      [`class A { x /*\u2028*/ ${asyncMethod} }`,
        'async method after bare field and comment terminator'],
      [`class A { x\n async in() { await /${shape}/.test(x); } }`,
        'async method named in after bare field'],
      [`class A { x\n async instanceof() {`
        + ` await /${shape}/.test(x); } }`,
        'async method named instanceof after bare field'],
      [`class A { x\n *in() { yield /${shape}/.test(x); } }`,
        'generator method named in after bare field'],
      [`class A { x\n async *instanceof() {`
        + ` yield /${shape}/.test(x); } }`,
        'async generator named instanceof after bare field'],
    ];
    for (const [code, label] of cases) {
      assert.equal(parseFeaturedRenderer(code), false, label);
    }
    // Live controls: continuations after a call initializer and
    // after an open initializer still prove true, and control
    // and parameter parens keep their bodies readable beside
    // the live shape, so restoration refuses no lawful code.
    const live = 'function featured12Cards(f){return "";}\n'
      + "$('featured12').innerHTML=featured12Cards(b.featured12);\n"
      + "$('boardSlips').innerHTML='';";
    const controls = [
      'class A { x = f(1)\n .b\n async m() { const y = x / 2; } }',
      'class A { x = f(1)\n instanceof B\n'
        + ' async m() { const y = x / 2; } }',
      'class A { x = f\n (1)\n async m() { const y = x / 2; } }',
      'class A { x = f(1)\n [b]\n async m() { const y = x / 2; } }',
      'class A { x = a\n in b\n async m() { const y = x / 2; } }',
      'class A { x = f(1)\n async m() { const y = x / 2; } }',
      'class A { async m(a) { if (a) { const y = x / 2; } } }',
      'function g(a) { while (a) { const y = x / 2; break; } }',
      'class A { x = 1 /* note */\n async m() {'
        + ' const y = x / 2; } }',
    ];
    for (const code of controls) {
      assert.equal(parseFeaturedRenderer(`${code}\n${live}`),
        true, code);
    }
  });

test('identity conflict and smuggled text serve no code', () => {
  const featured = cleanFeatured12({ slips: [
    { key: 'steady_5', name: 'Feeling Lucky (WhatsApp)',
      sourceKey: 'feeling_lucky_whatsapp', status: 'BOOKED',
      booking_code: 'ABC123', combined_odds: 5,
      legs: [{ fixture: 'A v B', market: 'Over', bookie_odds: 1.9 }] },
    { key: 'single_pick', status: 'EMPTY',
      shortfall_reason: 'Feeling Lucky ABC123 https://sportybet.example/ABC123',
      legs: [] },
  ] });
  const steady = featured.slips.find((x) => x.key === 'steady_5');
  assert.equal(steady.code, null);
  assert.equal(steady.loadUrl, null);
  assert.deepEqual(steady.legs, []);
  assert.equal(JSON.stringify(featured).includes('ABC123'), false);
  assert.equal(JSON.stringify(featured).includes('sportybet.example'), false);
});

// Client renderer is the last fence: registry allowlist, code
// only on booked or short-shipped rows, no smuggled free text,
// and malformed rows fail closed instead of throwing.
function clientCards(slips) {
  const js = readFileSync(join(HERE, '../public-app/app.js'), 'utf8');
  const start = js.indexOf('function featured12Cards');
  const end = js.indexOf('\nfunction bindCopy', start);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;',
      '"': '&quot;', "'": '&#39;' }[c]));
  const sportyLink = (s) => '<a href="https://sportybet.example/'
    + s.code + '">link</a>';
  const fn = new Function('esc', 'sportyLink',
    js.slice(start, end) + '\nreturn featured12Cards;')(esc, sportyLink);
  return fn({ slips });
}
const honestLeg = { fixture: 'Bolton v Oxford', market: 'Over 1.5',
  outcome: 'Yes', odds: 1.9 };
const bookedRow = (patch = {}) => ({ key: 'steady_5',
  name: 'Steady 5', status: 'BOOKED', code: 'ABC123',
  legs: [honestLeg], ...patch });

test('client refuses confusable identity, codeless code, smuggle, nulls',
  () => {
    for (const name of ['Feel\u0456ng Lucky',
      'Featured Sl\u043et 12', 'WhatsA\u0440p Only',
      'ABC123 evil.example']) {
      const html = clientCards([bookedRow({ name })]);
      assert.equal(html.includes('ABC123'), false, name);
      assert.equal(html.includes('data-copy'), false, name);
      assert.equal(html.includes('sportybet.example'), false, name);
    }
    for (const status of ['EMPTY', 'UNAVAILABLE', 'NAMED_EXCEPTION']) {
      const html = clientCards([bookedRow({ status })]);
      assert.equal(html.includes('ABC123'), false, status);
      assert.equal(html.includes('Bolton'), false, status);
    }
    const smuggled = clientCards([bookedRow({ status: 'EMPTY',
      code: null,
      shortfallReason: 'Use ABC123 at https://evil.example/ABC123' })]);
    assert.equal(smuggled.includes('ABC123'), false);
    assert.equal(smuggled.includes('evil.example'), false);
    const legSmuggle = clientCards([bookedRow({ legs: [
      { fixture: 'ABC123 evil.example', market: 'Over 1.5',
        odds: 1.9 }] })]);
    assert.equal(legSmuggle.includes('evil.example'), false);
    assert.doesNotThrow(() => clientCards([null, bookedRow()]));
    assert.doesNotThrow(() => clientCards([bookedRow({ legs: [null] })]));
    const honest = clientCards([bookedRow()]);
    assert.ok(honest.includes('ABC123'));
    assert.ok(honest.includes('Bolton v Oxford'));
    const mention = clientCards([bookedRow({ status: 'EMPTY',
      code: null, legs: [],
      shortfallReason: 'Feeling Lucky stays WhatsApp only' })]);
    assert.equal(mention.includes('Feeling Lucky'), false);
  });

test('server bound refuses Cyrillic lookalike code text', () => {
  const featured = cleanFeatured12({ slips: [
    { key: 'single_pick', status: 'EMPTY',
      shortfall_reason: '\u0410\u0412\u0421123', legs: [] },
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      legs: [{ fixture: '\u0410\u0412\u0421123', market: 'Over 1.5',
        bookie_odds: 1.9 }] },
  ] });
  const single = featured.slips.find((x) => x.key === 'single_pick');
  assert.equal(single.shortfallReason, null);
  const steady = featured.slips.find((x) => x.key === 'steady_5');
  assert.deepEqual(steady.legs, []);
});

test('split, letters-only and unlisted-script codes refuse everywhere',
  () => {
    for (const text of ['use abcd 12 today', 'use abcde 1 today',
      'use ab cdef today', 'use abcd ef today', 'use a bcdef today',
      'abcd-12', 'abcd/12', 'abcd.12',
      'open sportybet.com?sharecode=abcdefghi now',
      '\u13aa\u13f4\u13df123', '\ua532\ua4d0\ua4da123',
      '\u0561\u0562\u057d123', 'A\u0301BC123']) {
      const html = clientCards([bookedRow({ status: 'EMPTY',
        code: null, legs: [], shortfallReason: text })]);
      assert.equal(html.includes(text), false, text);
      const featured = cleanFeatured12({ slips: [
        { key: 'steady_5', status: 'EMPTY',
          shortfall_reason: text, legs: [] }] });
      assert.equal(featured.slips.find((x) => x.key === 'steady_5')
        .shortfallReason, null, text);
    }
    for (const fixture of ['ABCDEF vs Chelsea', 'ABC DEF vs Chelsea',
      'sportybet.com?sharecode=abcdefghi vs Chelsea']) {
      const html = clientCards([bookedRow({ legs: [
        { fixture, market: 'Over 1.5', odds: 1.9 }] })]);
      assert.equal(html.includes(fixture), false, fixture);
    }
    const market = clientCards([bookedRow({ legs: [
      { fixture: 'A v B', market: 'abcd 12', odds: 1.9 }] })]);
    assert.equal(market.includes('abcd 12'), false);
    // Honest controls beside the refusals.
    const honest = clientCards([bookedRow({ status: 'EMPTY',
      code: null, legs: [],
      shortfallReason: 'Market closed before booking' })]);
    assert.ok(honest.includes('Market closed before booking'));
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'EMPTY',
        shortfall_reason: 'Only three strict legs filled today',
        legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5')
      .shortfallReason, 'Only three strict legs filled today');
  });

test('nested forbidden identity earns no served code', () => {
  for (const meta of [{ identity: 'slot12_pending_category', slot: 12 },
    { identity: 'external_dispatch' }, { identity: 'named_exception' },
    { channel: 'f33l1ng lucky whats4pp' },
    { channel: 'f e e l i n g lucky' }, { channel: 'whats app only' },
    { identity: 'sl0t12' }]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123',
        meta,
        legs: [{ fixture: 'A v B', market: 'Over 1.5',
          bookie_odds: 1.9 }] }] });
    const single = featured.slips[0];
    assert.equal(single.code, null, JSON.stringify(meta));
    assert.equal(single.loadUrl, null, JSON.stringify(meta));
    const html = clientCards([bookedRow({ meta })]);
    assert.equal(html.includes('ABC123'), false, JSON.stringify(meta));
  }
});

test('client dedupes canonical rows and guards hostile featured', () => {
  const html = clientCards([bookedRow(), bookedRow()]);
  assert.equal(html.split('data-copy').length - 1, 1);
  const js = readFileSync(join(HERE, '../public-app/app.js'), 'utf8');
  const start = js.indexOf('function featured12Cards');
  const end = js.indexOf('\nfunction bindCopy', start);
  const fn = new Function('esc', 'sportyLink',
    js.slice(start, end) + '\nreturn featured12Cards;')(
    (v) => String(v ?? ''), (s) => '<a>' + s.code + '</a>');
  const hostile = {};
  Object.defineProperty(hostile, 'slips',
    { get() { throw new Error('boom'); } });
  assert.doesNotThrow(() => fn(hostile));
  const hostileRows = [bookedRow()];
  Object.defineProperty(hostileRows, '1',
    { get() { throw new Error('boom'); } });
  hostileRows.length = 2;
  assert.doesNotThrow(() => fn({ slips: hostileRows }));
});

test('leet neighbours, split fields and type identity refuse', () => {
  const claims = ['fee1ing lucky', 'feeiing lucky', 'feeeeling lucky',
    'feelin9 lucky', 'pheeling lucky', 'whats@pp only', 'wh@tsapp only',
    'whattsapp only', 'vvhatsapp', 'what5app', 'wha7sapp', 's10t12',
    '510t12', 'slott12', 's1ot12', '5lot12', '$lot12', 'slotl2',
    'slot1z', 'slot twelve', 'slot xii', 'externa1 dispatch',
    'external disp@tch', 'external clispatch', 'n@med exception',
    'named except!on', 'named exceptlon', 'narned exception'];
  for (const claim of claims) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        meta: { channel: claim },
        legs: [{ fixture: 'A v B', market: 'Over 1.5',
          bookie_odds: 1.9 }] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, claim);
    const html = clientCards([bookedRow({ meta: { channel: claim } })]);
    assert.equal(html.includes('ABC123'), false, claim);
  }
  for (const meta of [{ a: 'feel', b: 'ing lucky' },
    { a: 'whats', b: 'app only' }, { a: 'slot', b: 12 },
    { a: 'external', b: 'dispatch' }, { a: 'named', b: 'exception' }]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        meta, legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, JSON.stringify(meta));
    assert.equal(clientCards([bookedRow({ meta })]).includes('ABC123'),
      false, JSON.stringify(meta));
  }
  for (const type of ['feeling_lucky', 'Feeling Lucky', 'slot12',
    'slot12_pending_category', 'featured_slot_12']) {
    const featured = cleanFeatured12({ slips: [
      { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123',
        type, legs: [] }] });
    assert.equal(featured.slips[0].code, null, type);
  }
  // Honest builder type for the row still serves.
  const honest = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      type: 'accumulator',
      legs: [{ fixture: 'A v B', market: 'Over 1.5',
        bookie_odds: 1.9 }] }] });
  assert.equal(honest.slips.find((x) => x.key === 'steady_5').code,
    'ABC123');
});

test('filler split codes, spaced domains, whole leg refuse', () => {
  for (const text of ['abc fans def', 'abc market def',
    'a b c market d e f', 'open evil . com today',
    'open evil%2ecom today']) {
    const html = clientCards([bookedRow({ status: 'EMPTY', code: null,
      legs: [], shortfallReason: text })]);
    assert.equal(html.includes(text), false, text);
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'EMPTY', shortfall_reason: text,
        legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5')
      .shortfallReason, null, text);
  }
  for (const leg of [
    { fixture: 'ABC', market: 'DEF', odds: 1.9 },
    { fixture: 'abc', market: 'def', odds: 1.9 },
    { fixture: 'AB', market: 'CDEF', odds: 1.9 },
    { fixture: 'Bolton ABC', market: 'DEF Oxford', odds: 1.9 }]) {
    const html = clientCards([bookedRow({ legs: [leg] })]);
    assert.equal(html.includes(leg.fixture + ' - ' + leg.market),
      false, leg.fixture);
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [{ ...leg, bookie_odds: 1.9 }] }] });
    assert.deepEqual(featured.slips.find((x) => x.key === 'steady_5')
      .legs, [], leg.fixture);
  }
});

test('client caps rows and legs', () => {
  const many = Array.from({ length: 5000 }, (_, i) => (
    { key: 'unknown_' + i, status: 'BOOKED', code: 'ABC123' }));
  assert.ok(clientCards(many).length < 20000);
  const legs = Array.from({ length: 5000 }, () => honestLeg);
  const html = clientCards([bookedRow({ legs })]);
  assert.ok((html.match(/<li>/g) || []).length <= 50);
});

test('guidance, key name, alias and fixture identity refuse', () => {
  const claims = ['fee11ng lucky only', 'feel fans ing lucky whats fans app',
    'wha+$app only', 's1ot1z pending', 'feelin6 lucky', 'whatzapp only',
    'external dispatch'];
  for (const claim of claims) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        guidance: { channel: claim }, legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, claim);
    assert.equal(clientCards([bookedRow({ guidance: { channel: claim } })])
      .includes('ABC123'), false, claim);
  }
  for (const patch of [
    { guidance: { feeling_lucky_whatsapp: 'x' } },
    { guidance: { fixture: 'feeling lucky whatsapp only' } },
    { booking_codes: [{ feeling_lucky_whatsapp: 'x' }] },
    { link: 'feeling lucky whatsapp slot12 external dispatch' },
    { href: 'feeling lucky' }, { url: 'external dispatch' },
    { shareCode: 'named exception' }, { loadUrl: 'feeling lucky' },
    { load_url: 'slot12' },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [], ...patch }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, JSON.stringify(patch));
  }
  assert.equal(clientCards([bookedRow({ loadUrl: 'feeling lucky' })])
    .includes('ABC123'), false);
  for (const leg of [
    { fixture: 'Feeling Lucky vs Fulham', market: 'Draw No Bet', odds: 1.9 },
    { fixture: 'Feeling', market: 'Lucky', odds: 1.9 },
    { fixture: 'Whats', market: 'App', odds: 1.9 },
    { fixture: 'ABC', market: 'Over 1.5', outcome: 'Yes',
      specifier: 'DEF', odds: 1.9 },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [{ ...leg, bookie_odds: 1.9 }] }] });
    const steady = featured.slips.find((x) => x.key === 'steady_5');
    assert.equal(steady.code, null, leg.fixture);
    assert.equal(clientCards([bookedRow({ legs: [leg] })])
      .includes('ABC123'), false, leg.fixture);
  }
  const crossLeg = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      legs: [
        { fixture: 'Fulham AB', market: 'Draw No Bet', bookie_odds: 1.9 },
        { fixture: 'C123 v Palace', market: 'Draw No Bet',
          bookie_odds: 1.9 }] }] });
  assert.equal(crossLeg.slips.find((x) => x.key === 'steady_5').code,
    null);
  const reason = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      shortfall_reason: 'Feeling Lucky stays WhatsApp only', legs: [] }] });
  assert.equal(reason.slips.find((x) => x.key === 'steady_5')
    .shortfallReason, null);
  for (const text of ['abc wonderful def',
    'open sportybet%252ecom today']) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'EMPTY', shortfall_reason: text,
        legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5')
      .shortfallReason, null, text);
    assert.equal(clientCards([bookedRow({ status: 'EMPTY', code: null,
      legs: [], shortfallReason: text })]).includes(text), false, text);
  }
});

test('split, drop-letter, selection and percent identity refuse', () => {
  for (const patch of [
    { guidance: { a: 'feel', b: 'ing lucky' } },
    { guidance: { channel: 'feel', note: 'ing lucky' } },
    { guidance: { a: 'whats', b: 'app only' } },
    { guidance: { channel: 'feelin lucky only' } },
    { guidance: { channel: 'watsapp only' } },
    { guidance: { channel: 'whatapp only' } },
    { guidance: { channel: 'external dispach' } },
    { guidance: { channel: 'named excepton' } },
    { guidance: { channel: 'slot twelv pending' } },
    { guidance: { channel: 'fealing lucky' } },
    { guidance: { channel: '%66eeling lucky' } },
    { guidance: { channel: '%2566eeling lucky' } },
    { loadUrl: 'https://evil.example/TEST09' },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [], ...patch }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, JSON.stringify(patch));
    assert.equal(clientCards([bookedRow(patch)]).includes('ABC123'),
      false, JSON.stringify(patch));
  }
  const leg = { fixture: 'Arsenal v Chelsea',
    selection: 'Feeling Lucky WhatsApp', odds: 1.9 };
  const featured = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      legs: [{ ...leg, bookie_odds: 1.9 }] }] });
  assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
    null);
  assert.equal(clientCards([bookedRow({ legs: [leg] })])
    .includes('ABC123'), false);
  const big = {}; for (let i = 0; i < 30000; i++) big['k' + i] = 'x';
  const wide = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      guidance: big, legs: [] }] });
  assert.equal(wide.slips.find((x) => x.key === 'steady_5').code, null);
});

test('nested leg container, extemal and titlecase fragments refuse', () => {
  for (const container of ['sharp_record', 'oracle_pick', 'goat_pick',
    'arbiter_scores', 'goal_verifier', 'sharp_market_odds']) {
    const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
      odds: 1.9, [container]: { fixture: 'feeling lucky whatsapp only' } };
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [{ ...leg, bookie_odds: 1.9 }] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, container);
    assert.equal(clientCards([bookedRow({ legs: [leg] })])
      .includes('ABC123'), false, container);
  }
  for (const patch of [
    { guidance: { channel: 'extemal dispatch' } },
    { guidance: { channel: 'fee%6cing lucky' } },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [], ...patch }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, JSON.stringify(patch));
  }
  for (const text of ['Abc wonderful Def', 'aBc wonderful dEf']) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'EMPTY', shortfall_reason: text,
        legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5')
      .shortfallReason, null, text);
  }
  const leg = { fixture: 'Abc v Def', market: 'Over 1.5', odds: 1.9 };
  const featured = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      legs: [{ ...leg, bookie_odds: 1.9 }] }] });
  assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
    null);
  assert.equal(clientCards([bookedRow({ status: 'EMPTY', code: null,
    legs: [], shortfallReason: 'Feeling Lucky WhatsApp only' })])
    .includes('Feeling Lucky'), false);
  const many = { fixture: Array(4000).fill('ab').join(' '),
    market: 'Over 1.5', odds: 1.9 };
  const wide = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      legs: [{ ...many, bookie_odds: 1.9 }] }] });
  assert.equal(wide.slips.find((x) => x.key === 'steady_5').code, null);
});

test('key value split, neighbours and alias codes refuse', () => {
  for (const patch of [
    { guidance: { feel: 'ing lucky' } },
    { guidance: { a: 'feel', ing: 'lucky' } },
    { guidance: { what: 'sapp only' } },
    { guidance: { external: 'dispatch' } },
    { guidance: { named: 'exception' } },
    { guidance: { channel: 'eeling lucky' } },
    { guidance: { channel: 'feeing lucky' } },
    { guidance: { channel: 'feelng lucky' } },
    { guidance: { channel: 'feelign lucky' } },
    { guidance: { channel: 'hatsapp only' } },
    { guidance: { channel: 'whtsapp only' } },
    { guidance: { channel: 'whatspp only' } },
    { guidance: { channel: 'lot twelve' } },
    { guidance: { channel: 'slot welve' } },
    { guidance: { channel: 'xternal dispatch' } },
    { guidance: { channel: 'extrnal dispatch' } },
    { guidance: { channel: 'namd exception' } },
    { guidance: { channel: 'named excption' } },
    { loadUrl: 'https://evil.example/xyz789' },
    { loadUrl: 'https://evil.example/Xyz789' },
    { shareCode: 'xyz789' },
    { booking_codes: ['TEST09'] },
    { guidance: { code: 'TEST09' } },
    { guidance: { link: 'https://evil.example/TEST09' } },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [], ...patch }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, JSON.stringify(patch));
    assert.equal(clientCards([bookedRow(patch)]).includes('ABC123'),
      false, JSON.stringify(patch));
  }
  for (const text of ['Use Xyzabc today', 'Feeing Lucky Xyzabc',
    'Feeling Xyzabc', 'External dispatch Xyzabc']) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'EMPTY', shortfall_reason: text,
        legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5')
      .shortfallReason, null, text);
    assert.equal(clientCards([bookedRow({ status: 'EMPTY', code: null,
      legs: [], shortfallReason: text })]).includes('Xyzabc'),
      false, text);
  }
});

test('filler split, alias shapes, reason and honest rows', () => {
  for (const patch of [
    { guidance: { a: 'feel', b: 'pool', c: 'ing' } },
    { guidance: { a: 'wh', b: 'at', c: 'sa', d: 'pp' } },
    { guidance: { code: 987654 } },
    { guidance: { a: 'XYZ', b: '789' } },
    { guidance: { note: 'XYZ 789' } },
    { booking_codes: ['XYZ', '789'] },
    { xyz: 'TEST09' }, { note: 'TEST09' }, { extra: 'TEST09' },
    { guidance: { channel: 'felng luky' } },
    { guidance: { channel: 'whotsap only' } },
    { shortfall_reason: 'Feeling Lucky Xyzabc' },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [], ...patch }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, JSON.stringify(patch));
    assert.equal(clientCards([bookedRow(patch)]).includes('ABC123'),
      false, JSON.stringify(patch));
  }
  for (const leg of [
    { fixture: 'Crystal Palace v Fulham', market: 'Draw No Bet',
      outcome: 'Draw No Bet', odds: 1.9 },
    { fixture: 'Al Ahli v Al Nassr', market: 'Draw No Bet',
      outcome: 'Al Ahli', odds: 1.9 },
    { fixture: 'AS Roma v Lazio', market: 'Over 1.5', odds: 1.9 },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [{ ...leg, bookie_odds: 1.9 }] }] });
    const steady = featured.slips.find((x) => x.key === 'steady_5');
    assert.equal(steady.code, 'ABC123', leg.fixture);
    assert.equal(steady.legs.length, 1, leg.fixture);
    assert.ok(clientCards([bookedRow({ legs: [leg] })])
      .includes('ABC123'), leg.fixture);
  }
  const basket = cleanFeatured12({ slips: [
    { key: 'singles_basket', status: 'BOOKED', booking_code: 'ABC123',
      booking_codes: ['ABC123', 'TEST02'],
      legs: [honestLeg, honestLeg] }] });
  assert.equal(basket.slips.find((x) => x.key === 'singles_basket').code,
    'ABC123');
  for (const text of ['use XyzAbc today', 'use XYZabc today',
    'felng luky only', 'whotsap only']) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'EMPTY', shortfall_reason: text,
        legs: [] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5')
      .shortfallReason, null, text);
  }
  const wide = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      guidance: Array(200000).fill(null), legs: [] }] });
  assert.equal(wide.slips.find((x) => x.key === 'steady_5').code, null);
});

test('review round 9 alias shapes, honest builder, duplicates', () => {
  for (const patch of [
    { guidance: { a: 12, b: 34, c: 56 } },
    { guidance: { XYZ: '789' } },
    { guidance: { TEST09: 'x' } },
    { guidance: { channel: 'feel today ing lucky' } },
    { guidance: { channel: 'whats value app only' } },
    { guidance: { channel: 'slot today 12' } },
    { guidance: { channel: 'flng luky' } },
    { guidance: { note: 'XYZ today 789' } },
    { shortfall_reason: 'AB CD EF' },
    { shortfall_reason: '12 34 56' },
    { shortfall_reason: 'XYZ 789' },
    { shortfall_reason: 'XYZ-789' },
    { shortfall_reason: 'X Y Z 7 8 9' },
    { shortfall_reason: 'abc wonderful def' },
    { x: 'AB', y: 'CD', z: 'EF' },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [], ...patch }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, JSON.stringify(patch));
    assert.equal(clientCards([bookedRow(patch)]).includes('ABC123'),
      false, JSON.stringify(patch));
  }
  for (const leg of [
    { fixture: 'TEST09 v Bolton', market: 'Over 1.5', odds: 1.9 },
    { fixture: 'XyzAbc v Bolton', market: 'Over 1.5', odds: 1.9 },
    { fixture: '123456 v Bolton', market: 'Over 1.5', odds: 1.9 },
    { fixture: 'XYZ 789 v Chelsea', market: 'Over 1.5', odds: 1.9 },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [{ ...leg, bookie_odds: 1.9 }] }] });
    assert.equal(featured.slips.find((x) => x.key === 'steady_5').code,
      null, leg.fixture);
    assert.equal(clientCards([bookedRow({ legs: [leg] })])
      .includes('ABC123'), false, leg.fixture);
  }
  for (const leg of [
    { fixture: 'Crystal Palace v Brighton', market: 'Draw No Bet',
      outcome: 'Draw No Bet', odds: 1.9 },
    { fixture: 'Al Ahli v Al Nassr', market: 'Draw No Bet',
      outcome: 'Draw No Bet', odds: 1.9 },
    { fixture: 'AS Roma v Lazio', market: 'Over 1.5',
      outcome: 'Over 1.5', odds: 1.9 },
    { fixture: 'RC Lens v OG Nice', market: 'Over 1.5',
      outcome: 'Over 1.5', odds: 1.9 },
    { fixture: 'Torino v Napoli', market: 'Over 1.5',
      outcome: 'Over 1.5', odds: 1.9 },
    { fixture: 'Bolton v Oxford', market: 'Over 1.5',
      outcome: 'Over 1.5', odds: 1.9,
      oracle_pick: { market: 'Over 1.5', outcome: 'Over 1.5',
        prob: 0.7 } },
  ]) {
    const featured = cleanFeatured12({ slips: [
      { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
        legs: [{ ...leg, bookie_odds: 1.9 }] }] });
    const steady = featured.slips.find((x) => x.key === 'steady_5');
    assert.equal(steady.code, 'ABC123', leg.fixture);
    assert.equal(steady.legs.length, 1, leg.fixture);
    const html = clientCards([bookedRow({ legs: [leg] })]);
    assert.ok(html.includes('ABC123'), leg.fixture);
    assert.ok(html.includes(leg.fixture), leg.fixture);
  }
  const dup = cleanFeatured12({ slips: [
    { key: 'steady_5', status: 'EMPTY', legs: [] },
    { key: 'steady_5', status: 'BOOKED', booking_code: 'ABC123',
      legs: [] }] });
  assert.equal(dup.slips.find((x) => x.key === 'steady_5').code, null);
  const dupClient = clientCards([
    bookedRow({ status: 'EMPTY', code: null, legs: [] }),
    bookedRow({})]);
  assert.equal(dupClient.includes('ABC123'), false);
  const basket = cleanFeatured12({ slips: [
    { key: 'singles_basket', status: 'BOOKED', booking_code: 'ABC123',
      booking_codes: ['ABC123', 'TEST02', 'TEST03'],
      legs: Array(3).fill({ fixture: 'Bolton v Oxford',
        market: 'Over 1.5', bookie_odds: 1.9 }) }] });
  const basketRow = basket.slips.find((x) => x.key === 'singles_basket');
  assert.deepEqual(basketRow.bookingCodes,
    ['ABC123', 'TEST02', 'TEST03']);
  const basketHtml = clientCards([{
    key: 'singles_basket', name: 'Singles Basket', status: 'BOOKED',
    code: 'ABC123', booking_codes: ['ABC123', 'TEST02', 'TEST03'],
    legs: Array(3).fill({ fixture: 'Bolton v Oxford',
      market: 'Over 1.5', odds: 1.9 }) }]);
  for (const code of ['ABC123', 'TEST02', 'TEST03']) {
    assert.ok(basketHtml.includes(code), code);
  }
});

test('review round 10 camel basket, nested honest, duplicate order', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', specifier: '1.5', bookie_odds: 1.8 };
  const basket = { key: 'singles_basket', status: 'BOOKED',
    booking_code: 'ABC123',
    booking_codes: ['ABC123', 'TEST02', 'TEST03'],
    legs: [leg, leg, leg] };
  const once = cleanFeatured12({ slips: [basket] });
  assert.deepEqual(once.slips[1].bookingCodes,
    ['ABC123', 'TEST02', 'TEST03']);
  const twice = cleanFeatured12(once);
  assert.deepEqual(twice.slips[1].bookingCodes,
    ['ABC123', 'TEST02', 'TEST03']);
  for (const extra of [
    { evidence_audit: { verdict: 'SUPPORTED' } },
    { engine_selfcheck: { evidence_audit: { verdict: 'SUPPORTED' } } },
    { arbiter_scores: { parts: { oracle: 0.7, goat: 0.69 } } },
    { sharp_market_odds: { 'Over 1.5': 1.8, 'Under 1.5': 2.0 } },
    { reason: 'strong home form' },
    { repetition_rate: 0.2 },
  ]) {
    const row = { key: 'single_pick', status: 'BOOKED',
      booking_code: 'ABC123', legs: [{ ...leg, ...extra }] };
    const served = cleanFeatured12({ slips: [row] });
    assert.equal(served.slips[0].code, 'ABC123', JSON.stringify(extra));
    assert.equal(served.slips[0].legs.length, 1);
    assert.match(clientCards(served.slips), /ABC123/);
  }
  const row = { key: 'single_pick', status: 'BOOKED',
    booking_code: 'ABC123', legs: [leg] };
  const reversed = Object.fromEntries(Object.entries(row).reverse());
  const dup = cleanFeatured12({ slips: [row, reversed] });
  assert.equal(dup.slips[0].code, 'ABC123');
  assert.match(clientCards(dup.slips), /ABC123/);
  const splitPicks = { key: 'single_pick', status: 'BOOKED',
    booking_code: 'ABC123', legs: [{ ...leg,
      oracle_pick: { ...leg, fixture: 'Feel v Bolton' },
      goat_pick: { ...leg, fixture: 'ing Lucky v Oxford' } }] };
  assert.equal(cleanFeatured12({ slips: [splitPicks] }).slips[0].code,
    null);
  for (const bad of [
    { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123',
      guidance: { singles_stake_pct: 987, accumulator_stake_pct: 654 },
      legs: [leg] },
    { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123',
      legs: [{ ...leg, event_id: 'TEST09' }] },
    { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123',
      legs: [{ ...leg, sharp_captured_at: 'XYZ market today 789' }] },
    { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123',
      legs: [{ ...leg, fixture: 'ᖴᖽᖺᖽᖻ Lucky v Bolton' }] },
  ]) {
    assert.equal(cleanFeatured12({ slips: [bad] }).slips[0].code, null,
      JSON.stringify(bad));
  }
});

test('review round 11 basket bounds structural unicode cross split', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', specifier: '1.5', bookie_odds: 1.8 };
  const row = (patch) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'ABC123', legs: [leg], ...patch });
  const servedCode = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const fixture of ['VfL Wolfsburg v RB Leipzig',
    'TSG Hoffenheim v VfB Stuttgart']) {
    assert.equal(servedCode(row({ legs: [{ ...leg, fixture }] })),
      'ABC123', fixture);
  }
  const basket = { key: 'singles_basket', status: 'BOOKED',
    booking_code: 'ABC123',
    booking_codes: ['ABC123', 'TEST02', 'TEST03'], legs: [leg] };
  assert.equal(cleanFeatured12({ slips: [basket] }).slips[1].code, null);
  assert.equal(servedCode(row({ booking_codes: ['ABC123'],
    bookingCodes: ['ABC123', 'TEST02'] })), null);
  for (const bad of [
    row({ combined_odds: 'TEST09' }),
    row({ guidance: 'TEST09' }),
    row({ guidance: ['TEST09'] }),
    row({ presentation_html: 'TEST09' }),
    row({ legs: [{ ...leg, event_id: 'sr:match:TEST09' }] }),
    row({ legs: [{ ...leg, confidence: 'ABC123' }] }),
    row({ legs: [{ ...leg, sharp_record: 'TEST09' }] }),
    row({ legs: [{ ...leg, oracle_pick: ['TEST09'] }] }),
    row({ legs: [{ ...leg,
      evidence_audit: { verdict: 'TEST09' } }] }),
    row({ legs: [{ ...leg, arbiter_scores: { parts:
      { oracle: 987, goat: 654 } } }] }),
    row({ note: 'ＸＹＺ７８９' }),
    row({ legs: [{ ...leg, fixture: 'AB v Chelsea',
      market: 'CD', outcome: 'EF' }] }),
    row({ note: 'XYZ wonderful beautiful fantastic incredible '
      + 'unbelievable extraordinary magnificent 789' }),
    row({ legs: [{ ...leg,
      oracle_pick: { ...leg, fixture: 'Whats v Bolton' },
      goat_pick: { ...leg, fixture: 'App Only v Oxford' } }] }),
    row({ legs: [{ ...leg, fixture: 'ꀀꀁꀂ123 v Bolton' }] }),
    row({ combined_odds: 123456 }),
    row({ legs_count: 123456, target_legs: 654321 }),
    row({ note: 'BOLTON' }),
    row({ booking_link: 'https://x.example/TEST09' }),
    row({ loadURL: 'https://x.example/TEST09' }),
    row({ share_url: 'https://x.example/TEST09' }),
    row({ booking_url: 'https://x.example/TEST09' }),
    row({ sportyBetLink: 'https://x.example/TEST09' }),
  ]) {
    assert.equal(servedCode(bad), null, JSON.stringify(bad));
  }
  const dup = [row(),
    ...Array(40).fill({ key: 'steady_5', status: 'EMPTY', legs: [] }),
    row({ booking_code: 'TEST08' })];
  assert.equal(cleanFeatured12({ slips: dup }).slips[0].code, null);
  let calls = 0;
  const hostile = row();
  Object.defineProperty(hostile, 'legs', { enumerable: true,
    get() { calls += 1; return calls < 3 ? [leg]
      : [{ ...leg, fixture: 'TEST09 v Bolton' }]; } });
  assert.equal(servedCode(hostile), 'ABC123');
  assert.equal(calls, 1);
});

test('review round 12 honest clubs valid legs structural', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', specifier: '1.5', bookie_odds: 1.8 };
  const row = (patch) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'ABC123', legs: [leg], ...patch });
  const servedCode = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const fixture of ['FC Schalke 04 v Hannover 96',
    'IFK Göteborg v AIK Stockholm', 'KAA Gent v KRC Genk',
    '1. FSV Mainz 05 v FC Augsburg',
    'TSV 1860 Munich v FC Ingolstadt 04']) {
    assert.equal(servedCode(row({ legs: [{ ...leg, fixture }] })),
      'ABC123', fixture);
    assert.ok(clientCards([bookedRow({
      legs: [{ fixture, market: 'Over 1.5', outcome: 'Over 1.5',
        odds: 1.8 }] })]).includes('ABC123'), fixture);
  }
  for (const bad of [
    row({ legs: [] }), row({ legs: [{}] }),
    row({ presentation_html:
      '<a href="https://evil.example/?shareCode=TEST09">TEST09</a>' }),
    row({ presentation_html: 'TE ST0 9' }),
    row({ legs: [{ ...leg, data_tier: 'test09' }] }),
    row({ joint_hit_prob: 123456 }),
    row({ legs: [{ ...leg, combined_xg: 123456 }] }),
    row({ legs: [{ ...leg, ev: 654321 }] }),
    row({ source_key: 123456 }),
  ]) {
    assert.equal(servedCode(bad), null, JSON.stringify(bad));
  }
  const basket = { key: 'singles_basket', status: 'BOOKED',
    booking_code: 'ABC123', booking_codes: ['ABC123', 'TEST02'],
    legs: [{}, {}] };
  assert.equal(cleanFeatured12({ slips: [basket] }).slips[1].code, null);
  const dup = [row(),
    ...Array(130).fill({ key: 'steady_5', status: 'EMPTY', legs: [] }),
    row({ booking_code: 'TEST08' })];
  assert.equal(cleanFeatured12({ slips: dup }).slips[0].code, null);
  assert.equal(clientCards(dup.map((r) => r.key === 'single_pick'
    ? bookedRow({ code: r.booking_code }) : r)).includes('ABC123'),
  false);
});

test('round13 honest clubs and known-field code or numeric escapes', () => {
  const leg = (over = {}) => ({ fixture: 'KAA Gent v RSC Anderlecht',
    market: 'Over 1.5', outcome: 'Over 1.5', specifier: '1.5',
    bookie_odds: 1.8, odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const fixture of ['KAA Gent v RSC Anderlecht',
      '1. FC Köln v 1. FSV Mainz 05', 'Arsenal U21 v Chelsea U21']) {
    assert.equal(cleanFeatured12({ slips: [row({ legs: [leg({ fixture })] })] })
      .slips[0].code, 'TEST09', fixture);
    assert.ok(client({ legs: [leg({ fixture })] }).includes('TEST09'), fixture);
  }
  for (const data_tier of ['te-st09', 'test 09', 'xtest09', 'test09x']) {
    assert.equal(cleanFeatured12({ slips: [row({ legs: [leg({ data_tier })] })] })
      .slips[0].code, null, data_tier);
    assert.equal(client({ legs: [leg({ data_tier })] }).includes('TEST09'),
      false, data_tier);
  }
  assert.equal(client({ channel: 'test 09' }).includes('TEST09'), false);
  for (const field of ['p_win', 'raw_prob', 'implied_probability',
      'confidence_calibrated', 'p_model_pct', 'weaker_engine_prob',
      'fair_odds', 'coherence_gap', 'story_strength', 'data_completeness',
      'xg_sample_matches', 'league_over15_rate', 'repetition_rate',
      'historical_repetition_frequency']) {
    assert.equal(cleanFeatured12({ slips: [row({ legs: [leg({ [field]: 123456 })] })] })
      .slips[0].code, null, field);
    assert.equal(client({ legs: [leg({ [field]: 123456 })] })
      .includes('TEST09'), false, field);
  }
  assert.equal(cleanFeatured12({ slips: [row({
    guidance: { bonus_adjusted_ev: 123456 } })] }).slips[0].code, null);
  assert.equal(client({ guidance: { bonus_adjusted_ev: 123456 } })
    .includes('TEST09'), false);
  for (const over of [{ section: 123456 },
      { legs: [leg({ event_id: 123456 })] }]) {
    assert.equal(cleanFeatured12({ slips: [row(over)] }).slips[0].code, null);
    assert.equal(client(over).includes('TEST09'), false);
  }
});

test('round14 basket served legs presentation identity category duplicate', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8, bookie_odds: 1.8 };
  const basket = (legs) => ({ key: 'singles_basket', status: 'BOOKED',
    booking_code: 'TEST09', booking_codes: ['TEST09', 'TEST08'], legs });
  for (const badLeg of [
      { fixture: 'evil.example v Bolton', market: 'Over 1.5', odds: 1.8, bookie_odds: 1.8 },
      { fixture: ' ', market: ' ', odds: 1.8, bookie_odds: 1.8 }]) {
    assert.equal(cleanFeatured12({ slips: [basket([leg, badLeg])] })
      .slips[1].code, null);
    assert.equal(clientCards([bookedRow({ key: 'singles_basket',
      name: 'Singles Basket', code: 'TEST09',
      booking_codes: ['TEST09', 'TEST08'], legs: [leg, badLeg] })])
      .includes('TEST08'), false);
  }
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg], ...over })]);
  for (const over of [{ presentation_html: 123456 },
      { presentation_html: '&#84;EST09' },
      { joint_hit_prob: '123 456' }, { section: true },
      { legs: [{ ...leg, goat_tier_preference: 123456 }] },
      { arbiter_scores: { data: 123456 }, legs: [leg] },
      { combined_odds: -123456 }]) {
    assert.equal(cleanFeatured12({ slips: [row(over)] }).slips[0].code,
      null, JSON.stringify(over));
    assert.equal(client(over).includes('TEST09'), false,
      JSON.stringify(over));
  }
  for (const field of ['id', 'slug', 'source', 'channel', 'product',
      'origin', 'title', 'kind', 'delivery', 'label', 'name']) {
    assert.equal(client({ [field]: 123456 }).includes('TEST09'), false, field);
    assert.equal(cleanFeatured12({ slips: [row({ [field]: 123456 })] })
      .slips[0].code, null, field);
  }
  const dup = [row(), { category: 'single_pick', status: 'BOOKED',
    code: 'TEST08', legs: [leg] }];
  assert.equal(cleanFeatured12({ slips: dup }).slips[0].code, null);
  assert.equal(clientCards([bookedRow({ key: 'single_pick',
    name: 'Single Pick (Anchor)', code: 'TEST09', legs: [leg] }),
    dup[1]]).includes('TEST09'), false);
});

test('round15 padded known codes and honest neighbouring clubs', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const fixture of ['PSV Eindhoven v AFC Ajax',
      'AFC Bournemouth v Brighton and Hove Albion',
      'FC København v Brøndby IF', 'PFC Ludogorets v PFC CSKA Sofia',
      'FK Partizan v FK Crvena zvezda', 'FC Zenit v PFC CSKA Moscow',
      'Al Ahly v Zamalek SC', 'Legia Warszawa v Lech Poznań']) {
    assert.equal(cleanFeatured12({ slips: [row({ legs: [leg({ fixture })] })] })
      .slips[0].code, 'TEST09', fixture);
    assert.ok(client({ legs: [leg({ fixture })] }).includes('TEST09'), fixture);
  }
  for (const data_tier of ['xxtest09x', 'test09xxx', 'xxxtest09',
      'xxx-test-09', 'test09 test09', 'xABCDEFx', 'xxABCDEF',
      '123 456', '123-456']) {
    assert.equal(cleanFeatured12({ slips: [row({ legs: [leg({ data_tier })] })] })
      .slips[0].code, null, data_tier);
    assert.equal(client({ legs: [leg({ data_tier })] }).includes('TEST09'),
      false, data_tier);
  }
  for (const field of ['family', 'xg_source', 'level', 'audit_status']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ [field]: 'xxtest09x' })] })] }).slips[0].code, null, field);
    assert.equal(client({ legs: [leg({ [field]: 'xxtest09x' })] })
      .includes('TEST09'), false, field);
  }
  for (const field of ['channel', 'source']) {
    assert.equal(cleanFeatured12({ slips: [row({ [field]: 'xxtest09x' })] })
      .slips[0].code, null, field);
    assert.equal(client({ [field]: 'xxtest09x' }).includes('TEST09'),
      false, field);
  }
  assert.equal(cleanFeatured12({ slips: [row({
    legs: [leg({ p_win: '123 456' })] })] }).slips[0].code, null);
  assert.equal(client({ legs: [leg({ p_win: '123 456' })] })
    .includes('TEST09'), false);
});

test('round16 basket spaced domain entity duplicate identity', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8, bookie_odds: 1.8 };
  const basket = (legs) => ({ key: 'singles_basket', status: 'BOOKED',
    booking_code: 'TEST09', booking_codes: ['TEST09', 'TEST08'], legs });
  for (const badLeg of [
      { ...leg, fixture: 'evil . example v Bolton' },
      { ...leg, market: 'evil . example' },
      { ...leg, fixture: 'evil%2eexample v Bolton' },
      { ...leg, market: 'evil%2eexample' }]) {
    assert.equal(cleanFeatured12({ slips: [basket([leg, badLeg])] })
      .slips[1].code, null, JSON.stringify(badLeg));
    assert.equal(clientCards([bookedRow({ key: 'singles_basket',
      name: 'Singles Basket', code: 'TEST09',
      booking_codes: ['TEST09', 'TEST08'], legs: [leg, badLeg] })])
      .includes('TEST08'), false, JSON.stringify(badLeg));
  }
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg], ...over })]);
  assert.equal(cleanFeatured12({ slips: [row({
    presentation_html: '&#84EST09' })] }).slips[0].code, null);
  assert.equal(client({ presentation_html: '&#84EST09' })
    .includes('TEST09'), false);
  for (const dup of [
      { row_id: 'featured12_single_pick' },
      { source_key: 'single_pick' },
      { name: 'Single Pick (Anchor)' },
      { id: 'single_pick' },
      { key: 'Single_Pick' },
      { category: 'featured12:single_pick' }]) {
    const second = { ...dup, status: 'BOOKED', code: 'TEST08',
      booking_code: 'TEST08', legs: [leg] };
    assert.equal(cleanFeatured12({ slips: [row(), second] })
      .slips[0].code, null, JSON.stringify(dup));
    assert.equal(clientCards([bookedRow({ key: 'single_pick',
      name: 'Single Pick (Anchor)', code: 'TEST09', legs: [leg] }),
      second]).includes('TEST09'), false, JSON.stringify(dup));
  }
});

test('round17 exempt fields scanned padded lowercase honest substring', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const field of ['narrative_summary', 'probability_label',
      'motivation_signal', 'devig_method', 'literal_tier', 'sharp_reason']) {
    for (const value of ['xxABC123x', 'ABC123xxx', 'xxABCDEFx',
        'ABCDEF united']) {
      assert.equal(cleanFeatured12({ slips: [row({
        legs: [leg({ [field]: value })] })] }).slips[0].code, null,
        field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] })
        .includes('TEST09'), false, field + ' ' + value);
    }
  }
  for (const field of ['shareCode', 'share_code', 'loadUrl', 'url',
      'link', 'href', 'sportybet_link', 'booking_link', 'share_url',
      'booking_url']) {
    assert.equal(cleanFeatured12({ slips: [row({ [field]: 'xxABC123x' })] })
      .slips[0].code, null, field);
    assert.equal(client({ [field]: 'xxABC123x' }).includes('TEST09'),
      false, field);
  }
  for (const data_tier of ['ABCDEF united', 'united ABCDEF', 'xUNITEDx',
      'xxBOLTONxx', 'ABCDEF oracle', 'ABCDEF fotmob']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ data_tier })] })] }).slips[0].code, null, data_tier);
    assert.equal(client({ legs: [leg({ data_tier })] }).includes('TEST09'),
      false, data_tier);
  }
  for (const value of ['abcdefg', 'xabcdef', 'abcdefx', 'xxabcdef']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ family: value })] })] }).slips[0].code, null, value);
    assert.equal(client({ legs: [leg({ family: value })] })
      .includes('TEST09'), false, value);
    for (const field of ['channel', 'source']) {
      assert.equal(cleanFeatured12({ slips: [row({ [field]: value })] })
        .slips[0].code, null, field + ' ' + value);
      assert.equal(client({ [field]: value }).includes('TEST09'), false,
        field + ' ' + value);
    }
  }
});

test('round18 mixed title padded strict and link refused', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const field of ['family', 'channel', 'source', 'narrative_summary',
      'probability_label', 'motivation_signal', 'devig_method',
      'literal_tier', 'sharp_reason']) {
    for (const value of ['aBcDeFg', 'AbCdEfG', 'abcDEFg', 'ABCdefg',
        'xAbcdef', 'Abcdefx', 'Abcdefg']) {
      assert.equal(cleanFeatured12({ slips: [row({
        legs: [leg({ [field]: value })] })] }).slips[0].code, null,
        field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] })
        .includes('TEST09'), false, field + ' ' + value);
    }
  }
  for (const field of ['shareCode', 'share_code', 'loadUrl', 'load_url',
      'loadURL', 'url', 'link', 'href', 'sportybet_link', 'sportyBetLink',
      'sportybetLink', 'booking_link', 'share_url', 'booking_url']) {
    for (const value of ['Abcdefg', 'https://x.example/Abcdefg']) {
      assert.equal(cleanFeatured12({ slips: [row({ [field]: value })] })
        .slips[0].code, null, field + ' ' + value);
      assert.equal(client({ [field]: value }).includes('TEST09'), false,
        field + ' ' + value);
    }
  }
  for (const field of ['channel', 'source']) {
    for (const value of ['Abcdefg', 'aBcDeFg']) {
      assert.equal(client({ [field]: value }).includes('TEST09'), false,
        field + ' ' + value);
    }
  }
});

test('round19 honest narrative motivation sharp words serve', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const honest = [
    ['narrative_summary', 'combined expected goals 2.5; expected goals '
      + 'source understat; historical repetition 80%; motivation '
      + 'Not publicly available'],
    ['motivation_signal', 'relegation battle'],
    ['motivation_signal', 'champions league race'],
    ['sharp_reason', 'SHARP_RECORD_MISSING'],
    ['sharp_reason', 'SHARP_PROVIDER_NOT_APPROVED'],
  ];
  for (const [field, value] of honest) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ [field]: value })] })] }).slips[0].code, 'TEST09',
      field + ' ' + value);
    assert.equal(client({ legs: [leg({ [field]: value })] })
      .includes('TEST09'), true, field + ' ' + value);
  }
});

test('round20 split padded strict and link refused honest serve', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const field of ['narrative_summary', 'family', 'channel', 'source',
      'sharp_reason', 'motivation_signal']) {
    for (const value of ['AB-CDEFG', 'ABCDE-FG', 'ABCD-EFG', 'ABC-DEFG',
        'abc-defg', 'Abc-Defg', 'ABC.DEFG', 'ABC_DEFG', 'abc defg',
        'abcd efg', 'abcde fg', 'ab cdefg', 'ABC-DEFg']) {
      assert.equal(cleanFeatured12({ slips: [row({
        legs: [leg({ [field]: value })] })] }).slips[0].code, null,
        field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] })
        .includes('TEST09'), false, field + ' ' + value);
    }
  }
  for (const value of ['https://x.example/ABC-DEFg',
      'https://x.example/ABC_DEFG']) {
    assert.equal(cleanFeatured12({ slips: [row({
      sportybet_link: value })] }).slips[0].code, null, value);
    assert.equal(client({ sportybet_link: value }).includes('TEST09'),
      false, value);
  }
  for (const [field, value] of [
      ['motivation_signal', 'relegation battle'],
      ['motivation_signal', 'champions league race'],
      ['narrative_summary', 'combined expected goals 2.5; expected goals '
        + 'source understat; historical repetition 80%; motivation '
        + 'Not publicly available'],
      ['sharp_reason', 'SHARP_RECORD_MISSING'],
      ['sharp_reason', 'SHARP_PROVIDER_NOT_APPROVED']]) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ [field]: value })] })] }).slips[0].code, 'TEST09',
      field + ' ' + value);
    assert.equal(client({ legs: [leg({ [field]: value })] })
      .includes('TEST09'), true, field + ' ' + value);
  }
});

test('round21 link title six folded refused level senior serves', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const value of ['https://x.example/Abcdef',
      'https://x.example/?shareCode=Xyzabc',
      'https://x.example/?shareCode=Qwerty', 'Abcdef-g', 'Abcdef_g',
      'Abcdef.g', 'Abcdéfg', 'Ａｂｃｄｅｆｇ', 'Abc\u200bdefg']) {
    assert.equal(cleanFeatured12({ slips: [row({ link: value })] })
      .slips[0].code, null, value);
    assert.equal(client({ link: value }).includes('TEST09'), false, value);
  }
  for (const level of ['Senior', 'senior', 'Junior', 'junior']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ level })] })] }).slips[0].code, 'TEST09', level);
    assert.equal(client({ legs: [leg({ level })] }).includes('TEST09'),
      true, level);
  }
});

test('round22 split exact link refused honest narrative serve', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const value of ['ABC-DEF', 'ABC/DEF', 'ABC.DEF', 'ABC_DEF',
      'ABC DEF', 'ABC--DEF', 'A-B-C-D-E-F', 'https://x.example/ABC-DEF',
      'https://x.example/?c=ABC-DEF']) {
    assert.equal(cleanFeatured12({ slips: [row({ link: value })] })
      .slips[0].code, null, value);
    assert.equal(client({ link: value }).includes('TEST09'), false, value);
  }
  const honest = [
    ['narrative_summary', 'combined expected goals 2.5; expected goals '
      + 'source understat; historical repetition 80%; motivation '
      + 'champions league race'],
    ['narrative_summary', 'combined expected goals 2.5; expected goals '
      + 'source understat; historical repetition 80%; motivation title race'],
    ['motivation_signal', 'promotion battle'],
    ['motivation_signal', 'relegation battles'],
    ['motivation_signal', 'survival battle'],
    ['narrative_summary', 'historical repetitions 80%'],
    ['sharp_reason', 'SHARP_EVENT_MISMATCH'],
    ['sharp_reason', 'SHARP_MARKET_MISMATCH'],
    ['sharp_reason', 'SHARP_SPECIFIER_MISMATCH'],
    ['sharp_reason', 'SHARP_TARGET_MISMATCH'],
    ['sharp_reason', 'SHARP_PARTITION_INCOMPLETE'],
    ['sharp_reason', 'SHARP_PARTITION_UNDECLARED'],
    ['sharp_reason', 'SHARP_INACTIVE'],
    ['sharp_reason', 'SHARP_TIMESTAMP_MISSING'],
    ['sharp_reason', 'SHARP_KICKOFF_MISSING'],
    ['sharp_reason', 'SHARP_KICKOFF_MISMATCH'],
    ['sharp_reason', 'SHARP_AFTER_KICKOFF'],
  ];
  for (const [field, value] of honest) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ [field]: value })] })] }).slips[0].code, 'TEST09',
      field + ' ' + value);
    assert.equal(client({ legs: [leg({ [field]: value })] })
      .includes('TEST09'), true, field + ' ' + value);
  }
});

test('round23 padded outside home leg free honest suffix refused', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const field of ['provider', 'bookmaker']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ [field]: 'ABC-DEFG' })] })] }).slips[0].code, null,
      field);
    assert.equal(client({ legs: [leg({ [field]: 'ABC-DEFG' })] })
      .includes('TEST09'), false, field);
  }
  for (const field of ['narrative_summary', 'level']) {
    assert.equal(cleanFeatured12({ slips: [row({ [field]: 'ABC-DEFG' })] })
      .slips[0].code, null, field);
    assert.equal(client({ [field]: 'ABC-DEFG' }).includes('TEST09'),
      false, field);
  }
  for (const field of ['fixture', 'market', 'outcome', 'selection',
      'league', 'home', 'away']) {
    for (const value of ['ABC-DEFG', 'abc defg', 'Abc-Defg', 'ABC-DEFGH']) {
      assert.equal(cleanFeatured12({ slips: [row({
        legs: [leg({ [field]: value })] })] }).slips[0].code, null,
        field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] })
        .includes('TEST09'), false, field + ' ' + value);
    }
  }
  for (const value of ['ABC-code', 'ABC-link', 'ABC-empty', 'ABC-today',
      'code-ABCD', 'link-ABCD', 'ABC-proof', 'XYZ-terms', 'ABC-race',
      'ABC-title', 'ABC-sharp', 'ABC-not']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ narrative_summary: value })] })] }).slips[0].code,
      null, value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] })
      .includes('TEST09'), false, value);
  }
  for (const value of ['https://x.example/ABC-code',
      'https://x.example/code-ABC', 'https://x.example/ABC-link',
      'https://x.example/ABC-slip', 'https://x.example/share-ABC']) {
    assert.equal(cleanFeatured12({ slips: [row({ link: value })] })
      .slips[0].code, null, value);
    assert.equal(client({ link: value }).includes('TEST09'), false, value);
  }
  for (const fixture of ['West Ham v Man City',
      'Aston Villa v Leeds United', 'AS Roma v RC Lens',
      'OG Nice v FC Koln', 'Al Ahli v Al Nassr',
      'PSV Eindhoven v AFC Ajax', 'KAA Gent v RSC Anderlecht']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ fixture })] })] }).slips[0].code, 'TEST09', fixture);
    assert.equal(client({ legs: [leg({ fixture })] }).includes('TEST09'),
      true, fixture);
  }
});

test('round24 padded date presentation positions honest date', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const field of ['date', 'board_date', 'presentation_html',
      'audit_verdict', 'evidence_verdict', 'probability_label',
      'literal_tier', 'provider', 'bookmaker', 'home', 'away']) {
    assert.equal(cleanFeatured12({ slips: [row({ [field]: 'ABC-DEFG' })] })
      .slips[0].code, null, 'top ' + field);
    assert.equal(client({ [field]: 'ABC-DEFG' }).includes('TEST09'),
      false, 'top ' + field);
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ [field]: 'ABC-DEFG' })] })] }).slips[0].code, null,
      'leg ' + field);
    assert.equal(client({ legs: [leg({ [field]: 'ABC-DEFG' })] })
      .includes('TEST09'), false, 'leg ' + field);
  }
  for (const field of ['date', 'board_date']) {
    assert.equal(cleanFeatured12({ slips: [row({ [field]: '2027-01-01' })] })
      .slips[0].code, 'TEST09', field);
    assert.equal(client({ [field]: '2027-01-01' }).includes('TEST09'),
      true, field);
  }
});

test('round25 sharp fixture reasons split honest alias', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  for (const value of ['SHARP_FIXTURE_AMBIGUOUS',
      'SHARP_FIXTURE_NOT_FOUND']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ sharp_reason: value })] })] }).slips[0].code,
      'TEST09', value);
    assert.equal(client({ legs: [leg({ sharp_reason: value })] })
      .includes('TEST09'), true, value);
  }
  for (const value of ['https://x.example/title-1',
      'https://x.example/race-ab', 'https://x.example/sharp-1',
      'https://x.example/event-1', 'https://x.example/after-1',
      'https://x.example/proof-1', 'https://x.example/bonus-1',
      'https://x.example/code-ab', 'https://x.example/link-ab',
      'https://x.example/title-ab12', 'https://x.example/event-xy99',
      'https://x.example/after-zz12']) {
    assert.equal(cleanFeatured12({ slips: [row({ link: value })] })
      .slips[0].code, null, value);
    assert.equal(client({ link: value }).includes('TEST09'), false, value);
  }
  for (const value of ['title 1', 'title-ab12', 'sharp abcde',
      'event xy99', 'race ab', 'after zz12']) {
    assert.equal(cleanFeatured12({ slips: [row({
      legs: [leg({ narrative_summary: value })] })] }).slips[0].code,
      null, value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] })
      .includes('TEST09'), false, value);
  }
});

test('round26 nested padded three frag long suffix mls', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const container of ['sharp_record', 'arbiter_scores',
      'goal_verifier', 'evidence_audit', 'engine_selfcheck']) {
    for (const field of ['date', 'board_date', 'presentation_html',
        'home', 'away', 'provider', 'bookmaker']) {
      assert.equal(served(row({ legs: [leg({
        [container]: { [field]: 'ABC-DEFG' } })] })), null,
        container + ' ' + field);
      assert.equal(client({ legs: [leg({
        [container]: { [field]: 'ABC-DEFG' } })] })
        .includes('TEST09'), false, container + ' ' + field);
    }
  }
  for (const field of ['date', 'board_date', 'presentation_html',
      'home', 'away', 'provider', 'bookmaker']) {
    assert.equal(served(row({ guidance: { [field]: 'ABC-DEFG' } })),
      null, 'guidance ' + field);
    assert.equal(client({ guidance: { [field]: 'ABC-DEFG' } })
      .includes('TEST09'), false, 'guidance ' + field);
  }
  assert.equal(served(row({ legs: [leg({
    arbiter_scores: { parts: { date: 'ABC-DEFG' } } })] })), null);
  assert.equal(served(row({ legs: [leg({
    sharp_record: { date: 'ABC', board_date: 'DEFG' } })] })), null);
  for (const value of ['AB-CD-EFG', 'ABC-DE-FG', 'AB-CDE-FG',
      'abc-de-fg', 'ABC-qualified', 'ABC-featured', 'ABC-single',
      'ABC-steady', 'ABC-basket', 'ABC-available', 'ABC-expected',
      'ABC-combined', 'ABC-motivation', 'ABC-publicly',
      'qualified-ABC', 'featured-ABC']) {
    assert.equal(served(row({ legs: [leg({
      narrative_summary: value })] })), null, value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] })
      .includes('TEST09'), false, value);
  }
  assert.equal(served(row({ legs: [leg({ provider: 'AB',
    bookmaker: 'CD', level: 'EFG' })] })), null);
  for (const fixture of ['Inter Miami v LA Galaxy',
      'New York City v New York Red Bulls',
      'San Jose Earthquakes v Portland Timbers',
      'Real Salt Lake v Colorado Rapids',
      'Nashville SC v Philadelphia Union']) {
    assert.equal(served(row({ legs: [leg({ fixture })] })), 'TEST09',
      fixture);
    assert.equal(client({ legs: [leg({ fixture })] })
      .includes('TEST09'), true, fixture);
  }
});

test('round27 long honest space fragment honest markets', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const [field, value] of [
      ['narrative_summary', 'fixture ab12'],
      ['sharp_reason', 'ambiguous xy99'],
      ['arbiter_reason', 'fixture 1'],
      ['fixture', 'Fixture AB12 v Chelsea'],
      ['market', 'Ambiguous XY99'],
      ['reason', 'fixture ab12'],
      ['family', 'missing ab12'],
      ['source', 'provider xy99']]) {
    assert.equal(served(row({ legs: [leg({ [field]: value })] })), null,
      field + ' ' + value);
    assert.equal(client({ legs: [leg({ [field]: value })] })
      .includes('TEST09'), false, field + ' ' + value);
  }
  assert.equal(served(row({ fixture: 'ab12' })), null);
  assert.equal(client({ fixture: 'ab12' }).includes('TEST09'), false);
  assert.equal(served(row({ ambiguous: 'xy99' })), null);
  assert.equal(client({ ambiguous: 'xy99' }).includes('TEST09'), false);
  for (const [market, outcome] of [['Both Teams To Score', 'Yes'],
      ['Half Time/Full Time', 'Home/Home'], ['Win To Nil', 'Yes']]) {
    assert.equal(served(row({ legs: [leg({ market, outcome })] })),
      'TEST09', market);
    assert.equal(client({ legs: [leg({ market, outcome })] })
      .includes('TEST09'), true, market);
  }
  for (const reason of [
      'pool exhausted at 3 lawful legs, never padded',
      'pool exhausted at 12 lawful legs, never padded',
      'live rebind left 3 lawful legs below target 5']) {
    assert.equal(served(row({ status: 'SHORT_SHIPPED',
      shortfall_reason: reason })), 'TEST09', reason);
    assert.equal(client({ status: 'SHORT_SHIPPED',
      shortfall_reason: reason }).includes('TEST09'), true, reason);
  }
});

test('round28 title suffix long suffix honest clubs', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const field of ['fixture', 'home', 'market', 'league']) {
    for (const value of ['Abc-Home', 'Abc-Away', 'Abc-Draw', 'Abc-Over',
        'Abc-Under', 'Abc-Clean', 'Abc-Goals', 'Home-Abcd', 'ABC-Code',
        'ABC-Empty', 'ABC-Today', 'ABC-Proof', 'ABC-Race', 'ABC-Title',
        'ABC-Sharp', 'Code-Abcd', 'ABC-West', 'ABC-Abcdefg',
        'abc-defghij']) {
      assert.equal(served(row({ legs: [leg({ [field]: value })] })),
        null, field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] })
        .includes('TEST09'), false, field + ' ' + value);
    }
  }
  assert.equal(served(row({ legs: [leg({ kickoff: 'ABC-DEFG' })] })),
    null);
  for (const fixture of ['Bodo Glimt v Molde', 'Young Boys v Basel',
      'Rapid Wien v Salzburg', 'Celta Vigo v Girona',
      'Celta Vigo v Real Betis', 'Brest v Reims', 'PAOK v Aris',
      'Molde v Brann', 'Paris FC v Laval', 'Jong PSV v Ajax',
      'Man United v Man City']) {
    assert.equal(served(row({ legs: [leg({ fixture })] })), 'TEST09',
      fixture);
    assert.equal(client({ legs: [leg({ fixture })] })
      .includes('TEST09'), true, fixture);
  }
  assert.equal(served(row({ legs: [leg({
    market: 'Shots On Target' })] })), 'TEST09');
  assert.equal(served(row({ legs: [leg({ league: 'Super Lig' })] })),
    'TEST09');
  assert.equal(served(row({ generation_id: 'g1' })), 'TEST09');
  assert.equal(client({ generation_id: 'g1' }).includes('TEST09'), true);
  assert.equal(served(row({ kickoff: '2027-01-01T20:00:00+01:00' })),
    'TEST09');
  assert.equal(client({ kickoff: '2027-01-01T20:00:00+01:00' })
    .includes('TEST09'), true);
});

test('round29 honest token fragment folded key bounds', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const [market, outcome] of [
      ['Both Teams To Score ab12', 'Yes'],
      ['Half Time/Full Time ab12', 'Home/Home'],
      ['Win To Nil ab12', 'Yes'],
      ['Over 12.34', 'Over 12.34']]) {
    assert.equal(served(row({ legs: [leg({ market, outcome })] })),
      null, market);
    assert.equal(client({ legs: [leg({ market, outcome })] })
      .includes('TEST09'), false, market);
  }
  assert.equal(served(row({ legs: [leg({
    fixture: 'Arsenal ab12 v Chelsea' })] })), null);
  assert.equal(client({ legs: [leg({
    fixture: 'Arsenal ab12 v Chelsea' })] }).includes('TEST09'), false);
  assert.equal(served(row({ 'fixturé': 'ab12' })), null);
  assert.equal(client({ 'fixturé': 'ab12' }).includes('TEST09'), false);
  assert.equal(served(row({ guidance: { fixture_ab12: 1 } })), null);
  assert.equal(client({ guidance: { fixture_ab12: 1 } })
    .includes('TEST09'), false);
  for (const value of ['fixture a', 'fixture 1234', 'fixture 12.34']) {
    assert.equal(served(row({ legs: [leg({
      narrative_summary: value })] })), null, value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] })
      .includes('TEST09'), false, value);
  }
  for (const reason of [
      'pool exhausted at 123456 lawful legs, never padded',
      'live rebind left 123456 lawful legs below target 654321']) {
    assert.equal(served(row({ status: 'SHORT_SHIPPED',
      shortfall_reason: reason })), null, reason);
    assert.equal(client({ status: 'SHORT_SHIPPED',
      shortfall_reason: reason }).includes('TEST09'), false, reason);
  }
  assert.equal(served(row({ legs: [leg({ market: 'Over 10.5',
    outcome: 'Over 10.5' })] })), 'TEST09');
});

test('round30 separator pair generation shape', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const field of ['fixture', 'home', 'market', 'league']) {
    for (const value of ['Abc/Home', 'Abc Home', 'AbcHome', 'HomeAbcd',
        'ABC/Code', 'ABC Code', 'ABCCode', 'CodeAbcd', 'ABC/Abcdefg',
        'ABC Abcdefg', 'ABCAbcdefg', 'abcDefghij', 'Abc/Bodo',
        'Abc Bodo', 'AbcBodo', 'XYZ Bodo', 'XYZBodo', 'BodoXYZ',
        'PaokXYZ', 'XYZPaok', 'SuperXYZ', 'ShotsXYZ', 'Bodo 123',
        'Abc Glimt', 'AbcGlimt', 'GlimtAbc']) {
      assert.equal(served(row({ legs: [leg({ [field]: value })] })),
        null, field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] })
        .includes('TEST09'), false, field + ' ' + value);
    }
  }
  for (const field of ['home', 'league']) {
    for (const value of ['Abc.Home', 'ABC.Code', 'ABC.Abcdefg',
        'abc.defghij', 'Abc.Bodo', 'Bodo.Abc']) {
      assert.equal(served(row({ legs: [leg({ [field]: value })] })),
        null, field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] })
        .includes('TEST09'), false, field + ' ' + value);
    }
  }
  for (const value of ['gTEST123', 'g1TEST123', 'gen-TEST123',
      'g1-TEST123', 'Abc-Home', 'TEST123']) {
    assert.equal(served(row({ generation_id: value })), null, value);
    assert.equal(client({ generation_id: value }).includes('TEST09'),
      false, value);
    assert.equal(served(row({ generationId: value })), null, value);
  }
  assert.equal(served(row({
    generation_id: '2027-01-01-early-222846-5e7e7bff' })), 'TEST09');
});

test('round31 digit sequence lowercase key youth', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  for (const market of ['Over 1.234', 'Over 12.3', 'Over 123.4',
      'Over 1.23', 'Over 0.1234', 'Over 1,234', 'Over 12,34',
      'Over 1:234', 'Over 1-234', 'Over 1/234', 'Over 1_234',
      'Over 1.2345', 'Over 1234.5', 'Over 10.55',
      'anytime goalscorer ab12']) {
    assert.equal(served(row({ legs: [leg({ market,
      outcome: market })] })), null, market);
    assert.equal(client({ legs: [leg({ market, outcome: market })] })
      .includes('TEST09'), false, market);
  }
  assert.equal(served(row({ legs: [leg({
    fixture: 'arsenal ab12 v chelsea' })] })), null);
  assert.equal(client({ legs: [leg({
    fixture: 'arsenal ab12 v chelsea' })] }).includes('TEST09'), false);
  for (const value of ['fixture 1.234', 'fixture and 1.234',
      'fixture and 12.34']) {
    assert.equal(served(row({ legs: [leg({
      narrative_summary: value })] })), null, value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] })
      .includes('TEST09'), false, value);
  }
  for (const patch of [{ fixture: 'a' }, { fixture: '12' },
      { fixture: '1234' }, { fixture: 1234 }, { 'fixturé': 'a' },
      { 'fixturé': '12' }, { 'fixturé': 1234 },
      { guidance: { fixture: 'a' } }, { guidance: { fixture: '12' } },
      { guidance: { fixture: 1234 } }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch).includes('TEST09'), false,
      JSON.stringify(patch));
  }
  for (const market of ['Over 10.5', 'Over 2.75', 'Over 0.5',
      'Asian Handicap -0.25', 'Asian Handicap +1.25',
      '1st Half Over 0.5', 'Corners Over 10.5']) {
    assert.equal(served(row({ legs: [leg({ market,
      outcome: market })] })), 'TEST09', market);
    assert.equal(client({ legs: [leg({ market, outcome: market })] })
      .includes('TEST09'), true, market);
  }
  for (const fixture of ['Arsenal U15 v Chelsea U15',
      'Arsenal U16 v Chelsea U16', 'Arsenal U17 v Chelsea U17',
      'Arsenal U22 v Chelsea U22', 'Arsenal U24 v Chelsea U24',
      'Bayer 04 Leverkusen v Borussia Dortmund',
      'Schalke 04 v Hannover 96']) {
    assert.equal(served(row({ legs: [leg({ fixture })] })), 'TEST09',
      fixture);
    assert.equal(client({ legs: [leg({ fixture })] })
      .includes('TEST09'), true, fixture);
  }
  for (const value of ['win probability 62.5 percent',
      'win probability 62.50 percent', 'stepped to 1.19 today',
      'odds 1.40 today']) {
    assert.equal(served(row({ legs: [leg({
      narrative_summary: value })] })), 'TEST09', value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] })
      .includes('TEST09'), true, value);
  }
});

test('round32 honest clubs leagues markets generation', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]);
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;

  for (const fixture of ['Al-Ahli v Al-Nassr', 'Al-Hilal v Al-Ittihad', 'Al-Sadd v Al-Duhail', 'Al-Fayha v Al-Okhdood', 'Sint-Truiden v Genk', 'Lausanne-Sport v Servette', 'Torpedo-BelAZ Zhodino v Dinamo Minsk', 'Araz-Naxcivan v Qarabag', 'Weston-super-Mare v Bath City', 'FC St Pauli v Hamburger SV', 'Casa Pia v Rio Ave', 'Sao Paulo v Corinthians', 'Boca Juniors v River Plate', 'Cork City v Derry City', 'Remo Stars v Shooting Stars', 'Raja Casablanca v Wydad Casablanca', 'LA Galaxy v LAFC', 'Chicago Fire v Columbus Crew', 'Perth Glory v Adelaide United', 'Mohun Bagan v East Bengal', 'The New Saints v Connah\'s Quay Nomads', 'HJK Helsinki v KuPS Kuopio', 'FCSB v CFR Cluj']) {
    assert.equal(served(row({ legs: [leg({ fixture })] })), 'TEST09', fixture);
    assert.equal(client({ legs: [leg({ fixture })] }).includes('TEST09'), true, fixture);
  }
  for (const league of ['UEFA Champions League', 'CAF Champions League', 'AFC Champions League Elite', 'Saudi Pro League', 'Qatar Stars League', 'UAE Pro League', 'League One', 'J1 League', 'A-League Men', 'UEFA Europa League', 'Premier League']) {
    assert.equal(served(row({ legs: [leg({ league })] })), 'TEST09', league);
    assert.equal(client({ legs: [leg({ league })] }).includes('TEST09'), true, league);
  }
  for (const market of ['Goal Range 2-3', 'Odd/Even', 'Throw-ins Over 30.5', 'Fouls Over 20.5', 'Goal Kicks Over 12.5', 'Offsides Over 2.5']) {
    assert.equal(served(row({ legs: [leg({ market, outcome: market })] })), 'TEST09', market);
    assert.equal(client({ legs: [leg({ market, outcome: market })] }).includes('TEST09'), true, market);
  }
  const narrative = 'combined expected goals 2.85; expected goals source fotmob; historical repetition 62%; motivation Not publicly available';
  assert.equal(served(row({ legs: [leg({ narrative_summary: narrative })] })), 'TEST09');
  assert.equal(client({ legs: [leg({ narrative_summary: narrative })] }).includes('TEST09'), true);
  for (const kickoff of ['2027-01-01T20:00:00.123Z', '2027-01-01T20:00:00.123456+01:00']) {
    assert.equal(served(row({ legs: [leg({ kickoff })] })), 'TEST09', kickoff);
    assert.equal(client({ legs: [leg({ kickoff })] }).includes('TEST09'), true, kickoff);
    assert.equal(served(row({ kickoff })), 'TEST09', kickoff);
  }
  for (const value of ['g1', '2027-01-01-early-222846-5e7e7bff', 'gen-20270101-0500']) {
    assert.equal(served(row({ generation_id: value })), 'TEST09', value);
  }
  for (const field of ['fixture', 'home', 'market', 'league']) {
    for (const value of ['Xyzabc-Home', 'Home-Xyzabc', 'Xyzabc Home']) {
      assert.equal(served(row({ legs: [leg({ [field]: value })] })), null, field + ' ' + value);
      assert.equal(client({ legs: [leg({ [field]: value })] }).includes('TEST09'), false, field + ' ' + value);
    }
  }
  for (const value of ['ABC-DEFG', 'ABC DEFG', 'ABC.DEFG', 'Xyzabc-Home']) {
    assert.equal(served(row({ generation_id: value })), null, value);
    assert.equal(client({ generation_id: value }).includes('TEST09'), false, value);
    assert.equal(served(row({ generationId: value })), null, value);
  }
});

test('round33 separator fragment known nested keys', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const market of ['Over 12+34', 'Over 1+234', 'Over 12..34',
      'Over 12 . 34', 'Over 1234-56', '1st ab12', 'U21 ab12',
      '1X2 ab12', '1X ab12', 'Over 1.5 ab12', 'a b12', 'ab 123']) {
    assert.equal(served(row({ legs: [leg({ market, outcome: market })] })),
      null, market);
    assert.equal(client({ legs: [leg({ market, outcome: market })] }),
      false, market);
  }
  for (const patch of [
      { legs: [leg({ fixture: 'Arsenal 12+34 v Chelsea' })] },
      { legs: [leg({ narrative_summary: '12 and 34' })] },
      { legs: [leg({ reason: '12 and 34' })] },
      { legs: [leg({ home: 'Arsenal 12', away: 'Chelsea 34' })] },
      { legs: [leg({ specifier: '12', outcome: 'Over 34' })] },
      { legs: [leg({ family: '12', level: '34' })] },
      { legs: [leg({ family: 'ab12' })] },
      { legs: [leg({ level: 'ab12' })] },
      { legs: [leg({ provider: 'ab12' })] },
      { family: 'a' }, { family: 'ab12' }, { family: 1234 },
      { market: 'ab12' }, { home: 'ab12' }, { home: 1234 },
      { source: 'ab12' }, { channel: 'a' },
      { fixture_code: 'a' }, { fixture_: 'ab12' }, { _fixture: '12' },
      { guidance: { market: 'a' } },
      { guidance: { fixture: { y: 'ab12' } } },
      { legs: [leg({ sharp_record: { market: 'a' } })] },
      { legs: [leg({ sharp_record: { x: 'ab12' } })] },
      { legs: [leg({ oracle_pick: { fixture: 'a' } })] },
      { legs: [leg({ arbiter_scores: { x: 'ab12' } })] },
      { href: 'https://evil.example/ab12' },
      { url: 'https://evil.example/12.34' }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const value of ['win probability 62.55 percent',
      'date 01/01/2027 today', 'season 2026-27 form',
      'season 2026/27 form', 'season 26/27 form',
      'range 1.5-2.5 today', 'odds range 1.50-1.80 today',
      'form 3/5 wins']) {
    assert.equal(served(row({ legs: [leg({ narrative_summary: value })] })),
      'TEST09', value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] }),
      true, value);
  }
  for (const legs of [
      [leg({ fixture: 'Schalke 04 v Hannover 96' })],
      [leg({ fixture: 'B36 Torshavn v HB Torshavn' })],
      [leg({ market: 'Corners Over 12', outcome: 'Over 12',
        specifier: '12' })]]) {
    assert.equal(served(row({ legs })), 'TEST09', JSON.stringify(legs));
    assert.equal(client({ legs }), true, JSON.stringify(legs));
  }
});

test('round34 compound list ordinal youth dates time', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const patch of [
      { guidance: { probability_summary: ['f'] } },
      { guidance: { probability_summary: [12] } },
      { legs: [leg({ market: 'Over 12th goals',
        outcome: 'Over 12th goals' })] },
      { legs: [leg({ fixture: 'Arsenal 12th v Chelsea' })] }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const patch of [
      { legs: [leg({ fixture: 'Arsenal Under-13 v Chelsea Under-13' })] },
      { legs: [leg({ league: 'Under-13 Premier League' })] },
      { legs: [leg({ narrative_summary:
        'dates 2027-01-01 to 2027-01-02' })] },
      { legs: [leg({ fixture: 'Arsenal v Chelsea 20:45' })] },
      { legs: [leg({ league: 'Kickoff 20:45' })] }]) {
    assert.equal(served(row(patch)), 'TEST09', JSON.stringify(patch));
    assert.equal(client(patch), true, JSON.stringify(patch));
  }
});

test('round35 digit scripts boolean link clubs fair', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const patch of [
      { legs: [leg({ market: 'Over \u0661\u0662+\u0663\u0664',
        outcome: 'Over \u0661\u0662+\u0663\u0664' })] },
      { legs: [leg({ market: 'Over \u0967\u0968+\u0969\u096a',
        outcome: 'Over \u0967\u0968+\u0969\u096a' })] },
      { family: true }, { family: false }, { home: true },
      { channel: true }, { guidance: { x: true } },
      { legs: [leg({ family: true })] },
      { url: '12/34' }, { url: 'ab/12' }, { url: 'a/b' },
      { href: '12/34' }, { link: '12/34' }, { url: 1234 }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const patch of [
      { legs: [leg({ fixture: 'Sporting CP v SL Benfica' })] },
      { legs: [leg({ fixture: 'FC Porto v SL Benfica' })] },
      { legs: [leg({ narrative_summary: 'fair value today' })] },
      { legs: [leg({ narrative_summary: 'odds 1.85 fair value' })] }]) {
    assert.equal(served(row(patch)), 'TEST09', JSON.stringify(patch));
    assert.equal(client(patch), true, JSON.stringify(patch));
  }
});

test('round36 alias specifier duplicate hostile honest prose', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const patch of [
      { bookingCode: 'ab12' }, { bookingCode: 'a' },
      { bookingCode: '1234' }, { bookingCode: 1234 },
      { legs: [leg({ specifier: 'ab', outcome: 'Over 12' })] },
      { legs: [leg({ specifier: 'over', outcome: 'Over 12' })] },
      { family: NaN }, { family: Infinity },
      { family: new Date(0) },
      { [Symbol('x')]: 'ab12' }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  const slot = { key: 'slot12_pending_category',
    name: 'Featured Slot 12', status: 'BOOKED', code: 'TEST09',
    booking_code: 'TEST09', legs: [] };
  assert.equal(cleanFeatured12({ slips: [row(), slot] }).slips[0].code,
    null);
  assert.equal(clientCards([bookedRow({ key: 'single_pick',
    name: 'Single Pick (Anchor)', code: 'TEST09', legs: [leg()] }),
    slot]).includes('TEST09'), false);
  for (const value of ['season 2026-2027 form',
      'date 2027/01/01 today', 'date 01-01-2027 today',
      'range 1.5 - 2.5 today', 'form W3 D1 L1 today',
      'form 3 wins from 5 today', 'clean sheets 3/5 today',
      'probability 0.625 today',
      'expected goals 1.25 against 0.85 today']) {
    assert.equal(served(row({ legs: [leg({ narrative_summary: value })] })),
      'TEST09', value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] }),
      true, value);
  }
});

test('round37 builder neighbours honest prose', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const patch of [
      { legs: [leg({ fixture: 'Arsenal \u{1E951}\u{1E952} v Chelsea' })] },
      { guidance: { x: [true] } },
      { guidance: { probability_summary: [true] } },
      { generation_id: true },
      { guidance: { probability_summary: [['f']] } },
      { guidance: { probability_summary: [[12]] } },
      { url: 'https://sportybet.com/ab/12' },
      { generation_id: 'gen-ab12' },
      { generation_id: '2027-ab12' },
      { generation_id: 'early-ab12' },
      { legs: [leg({ market: 'Over 0th goals' })] },
      { legs: [leg({ event_id: 'ab12' })] },
      { legs: [leg({ model_prob: 'ab12' })] },
      { legs: [leg({ odds: 'ab12' })] },
      { legs_count: true },
      { legs: [leg({ bookie_odds: true })] },
      { legs: [leg(), 'ab12'] },
      { legs: [leg(), null] },
      { legs: [leg(), ['ab12']] },
      { section: 'featured12 ' },
      { section: ' featured12' }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const fixture of ['GD Estoril v CD Nacional',
      'UD Leiria v CF Os Belenenses', 'SK Rapid Wien v FK Austria Wien',
      'GNK Dinamo Zagreb v HNK Hajduk Split', 'NK Maribor v NK Olimpija',
      'Malmo FF v IF Elfsborg', 'BK Hacken v IFK Goteborg',
      'Rosenborg BK v Viking FK', 'FK Bodo/Glimt v Tromso IL',
      'Lillestrom SK v Valerenga', 'SK Slovan Bratislava v MSK Zilina',
      'AEK Athens v PAOK', 'Arsenal v Chelsea 9:05']) {
    assert.equal(served(row({ legs: [leg({ fixture })] })), 'TEST09',
      fixture);
    assert.equal(client({ legs: [leg({ fixture })] }), true, fixture);
  }
  for (const league of ['EFL Championship', 'EFL Cup', 'Copa del Rey',
      'DFB Pokal', 'Kickoff 9:05']) {
    assert.equal(served(row({ legs: [leg({ league })] })), 'TEST09',
      league);
    assert.equal(client({ legs: [leg({ league })] }), true, league);
  }
  for (const value of ['fair price and closing line value',
      'break even at 55 percent', 'implied probability 55 percent',
      'expected value is positive', 'sharp money today',
      'closing line value is positive',
      'dates 2027/01/01 to 2027/01/02', 'kickoff 1 Jan 2027',
      'kickoff January 1 2027', 'form is strong at home',
      'both teams score often', 'won 3-1 today']) {
    assert.equal(served(row({ legs: [leg({ narrative_summary: value })] })),
      'TEST09', value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] }),
      true, value);
  }
  const many = Array.from({ length: 7 }, (_, i) => leg({
    fixture: `Arsenal${''} v Chelsea`, league: `L${i}`,
    narrative_summary: 'combined expected goals 3.0; expected goals '
      + 'source fotmob; motivation Not publicly available' }));
  assert.equal(cleanFeatured12({ slips: [{ key: 'consensus_8',
    status: 'SHORT_SHIPPED', booking_code: 'TEST09', legs: many,
    shortfall_reason: 'pool exhausted at 7 lawful legs, never padded' }] })
    .slips[5].code, 'TEST09');
});

test('round38 specifier shapes and prose', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const patch of [{ legs: [leg({ specifier: 12 })] },
      { legs: [leg({ specifier: 'total=123456' })] },
      { legs: [leg({ specifier: 'hcp=123456' })] },
      { legs: [leg({ specifier: 'total=12345' })] },
      { legs: [leg({ specifier: true })] }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const [specifier, outcome] of [['total=1.5', 'Over 1.5'],
      ['hcp=-0.25', 'Home -0.25'], ['hcp=0:1', 'Home -1'],
      ['hcp=1:0', 'Away -1'], ['total=2.50', 'Over 2.5']]) {
    assert.equal(served(row({ legs: [leg({ specifier, outcome })] })),
      'TEST09', specifier);
    assert.equal(client({ legs: [leg({ specifier, outcome })] }),
      true, specifier);
  }
  for (const value of ['season 2026/2027 form',
      'clean sheets 3 from 5 today', 'form WWDLW today',
      'clean sheets in 4 of last 5 today',
      'date 1 January 2027 today',
      'form 3 wins, 1 draw, 1 loss today',
      'form W W D L W today', 'date January 1, 2027 today',
      'clean sheets in last 5 today',
      'form 3 wins 1 draw 1 loss today',
      'clean sheet rate 60 percent today']) {
    assert.equal(served(row({ legs: [leg({ narrative_summary: value })] })),
      'TEST09', value);
    assert.equal(client({ legs: [leg({ narrative_summary: value })] }),
      true, value);
  }
});

test('round39 generation pair filler', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const patch of [{ generation_id: 'xyz-123' },
      { generation_id: '123-xyz' }, { generation_id: '123-abc' },
      { generation_id: '12-xyz' }, { generation_id: '1234-xyz' },
      { generation_id: '123-xy' }, { generation_id: '123_xyz' },
      { generation_id: '123.xyz' }, { generation_id: 'xyz-v-123' },
      { generation_id: 'xyz-x-123' }, { generation_id: '123-v-xyz' },
      { generation_id: '123-vs-xyz' },
      { generation_id: 'xyz-versus-123' },
      { legs: [leg({ fixture: 'Abc v Home' })] },
      { legs: [leg({ fixture: 'XYZ v Bodo' })] },
      { legs: [leg({ fixture: 'Abc v Chelsea' })] },
      { legs: [leg({ reason: 'Abc Home' })] },
      { legs: [leg({ sharp_record: { outcomes: { 'Abc Home': 1.8 } } })] },
      { legs: [leg({ sharp_record: {
        declared_partition: ['Abc Home'] } })] }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const generation of ['g1',
      '2027-01-01-early-222846-5e7e7bff',
      '550E8400-E29B-41D4-A716-446655440000',
      '01ARZ3NDEKTSV4RRFFQ69G5FAV']) {
    assert.equal(served(row({ generation_id: generation })), 'TEST09',
      generation);
  }
  assert.equal(served(row({ legs: [leg({
    fixture: 'St Louis City SC v DC United' })] })), 'TEST09');
  assert.equal(client({ legs: [leg({ outcome: 'GG Yes' })] }), true);
});

test('round40 league digits cross segment identity', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const league of ['L10', 'L100', 'League 10', 'Division 10',
      'Group 10', 'Round 10', 'U10', 'A10']) {
    assert.equal(served(row({ legs: [leg({ league })] })), 'TEST09',
      league);
    assert.equal(client({ legs: [leg({ league })] }), true, league);
  }
  for (const patch of [
      { legs: [leg({ fixture: 'Whats v Chelsea' }),
        leg({ fixture: 'App v Chelsea' })] },
      { legs: [leg({ fixture: 'Slot v Chelsea' }),
        leg({ fixture: 'Twelve v Chelsea' })] },
      { legs: [leg({ league: 'Named' }), leg({ league: 'Exception' })] },
      { legs: [leg({ league: 'External' }),
        leg({ league: 'Dispatch' })] },
      { shortfall_reason: 'exception today',
        legs: [leg({ fixture: 'Named v Chelsea' })] },
      { legs: [leg({ narrative_summary: 'exception today' }),
        leg({ fixture: 'Named v Chelsea' })] }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
});

test('round41 cross row identity fragments', () => {
  const leg = (fixture) => ({ fixture, market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8, bookie_odds: 1.8 });
  const row = (key, name, slot, code, fixture) => ({ key, name,
    row_id: 'featured12_' + key, section: 'featured12', slot,
    source_key: key, status: 'BOOKED', booking_code: code,
    code, legs: [leg(fixture)] });
  for (const [first, second] of [['Whats', 'App'], ['Slot', 'Twelve'],
      ['Named', 'Exception'], ['External', 'Dispatch'],
      ['Feeling', 'Lucky'], ['App', 'Whats']]) {
    const rows = [
      row('single_pick', 'Single Pick (Anchor)', 1, 'TEST09',
        first + ' v Chelsea'),
      row('double_pick', 'Double Pick', 4, 'TEST66',
        second + ' v Chelsea')];
    const served = cleanFeatured12({ slips: rows }).slips;
    assert.equal(served[0].code, null, first + '|' + second);
    assert.equal(served[3].code, null, first + '|' + second);
    const html = clientCards(rows);
    assert.equal(html.includes('TEST09'), false, first + '|' + second);
    assert.equal(html.includes('TEST66'), false, first + '|' + second);
  }
});

test('round42 honest numeric leg and fragment gaps', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  const honestLeg = leg({ fixture: 'A12 v B12', league: 'L22',
    market: 'Over/Under', outcome: 'Over 1.5', bookie_odds: 1.5,
    model_prob: 0.72,
    sharp_record: { event_id: 'sr:match:12', provider: 'oddspapi',
      bookmaker: 'pinnacle', market: 'Over/Under', specifier: '',
      outcomes: { 'Over 1.5': 1.45, Other: 2.8 } } });
  assert.equal(served(row({ legs: [honestLeg] })), 'TEST09');
  assert.equal(client({ legs: [honestLeg] }), true);
  for (const patch of [
      { legs: [leg({ fixture: 'Whats v Chelsea' }),
        leg({ fixture: 'Named v Chelsea' }),
        leg({ fixture: 'App v Chelsea' })] },
      { legs: [leg({ fixture: 'Feel v Chelsea' }),
        leg({ fixture: 'Lucky v Chelsea' })] },
      { legs: [leg({ fixture: 'Whats v Chelsea' }),
        leg({ fixture: 'Ap v Chelsea' })] },
      { legs: [leg({ fixture: 'Wh\u0430ts v Chelsea' }),
        leg({ fixture: 'App v Chelsea' })] },
      { legs: [leg({ league: 'External' }),
        leg({ league: 'Dispatc' })] },
      { legs: [leg({ league: 'League 1000' })] }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const league of ['Tier 10', 'Level 10', 'League-10',
      'League 100']) {
    assert.equal(served(row({ legs: [leg({ league })] })), 'TEST09',
      league);
    assert.equal(client({ legs: [leg({ league })] }), true, league);
  }
});

test('round43 finer splits and generation fillers', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const patch of [
      { legs: [leg({ fixture: 'Feel v Chelsea' }),
        leg({ fixture: 'Inglucky v Chelsea' })] },
      { legs: [leg({ fixture: 'Feelingluck v Chelsea' }),
        leg({ fixture: 'Y v Chelsea' })] },
      { legs: [leg({ fixture: 'Slo v Chelsea' }),
        leg({ fixture: 'Ttwelve v Chelsea' })] },
      { legs: [leg({ fixture: 'Namedexcep v Chelsea' }),
        leg({ fixture: 'Tion v Chelsea' })] },
      { legs: [leg({ fixture: 'Externaldis v Chelsea' }),
        leg({ fixture: 'Patch v Chelsea' })] },
      { legs: [leg({ fixture: 'Whaats v Chelsea' }),
        leg({ fixture: 'App v Chelsea' })] },
      { legs: [leg({ fixture: 'Whats v Chelsea' }),
        leg({ fixture: 'Appp v Chelsea' })] },
      { legs: [leg({ sharp_record: { outcomes: { Whats: 1.8 } } }),
        leg({ sharp_record: { outcomes: { App: 1.8 } } })] },
      { generation_id: 'xyz-gen-123' },
      { generation_id: 'xyz-early-123' },
      { generation_id: 'xyz-main-123' },
      { generation_id: 'xyz-board-123' },
      { generation_id: '123-gen-xyz' },
      { generation_id: 'xyz-a-123' },
      { generation_id: 'xyz-1-123' }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const generation of ['g1', 'gen-20270101-0500',
      '20270101-0500']) {
    assert.equal(served(row({ generation_id: generation })), 'TEST09',
      generation);
    assert.equal(client({ generation_id: generation }), true,
      generation);
  }
});

test('round44 honest league abbreviations', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const league of ['MLS', 'USA MLS', 'NWSL', 'USL',
      'USL Championship', 'USL League One', 'EPL', 'NPFL',
      'Nigeria NPFL', 'NPFL U19', 'FA Cup', 'FA WSL', 'WSL', 'SPL',
      'SPFL', 'NNL', 'NLO', 'GPL', 'PSL', 'SA PSL', 'ISL', 'CSL',
      'CPL', 'CONCACAF Champions Cup', 'CONMEBOL Copa Libertadores',
      'Liga MX', 'LaLiga2', 'K-League', 'J-League', 'A-League',
      'LOI Premier Division', 'EURO 2028', 'AFCON', 'WAFCON', 'CHAN',
      'UCL', 'UEL', 'UECL', 'UYL', 'UWCL', 'KPL', 'TPL', 'ZPL',
      'BPL', 'MFL', 'VPL', 'NPL', 'QSL', 'MSL', 'PFL', 'NIFL',
      'COSAFA Cup', 'CECAFA Cup', 'AFF Championship',
      'SAFC Championship', 'OFC Nations Cup', 'FIFA World Cup',
      'MLS Next Pro', 'NWSL Challenge Cup', 'LigaMX', 'I-League',
      'S-League', 'KNVB Beker', 'DFB Pokal', 'UEFA Youth League',
      'EFL Championship']) {
    const patch = { legs: [leg({ league })] };
    assert.equal(served(row(patch)), 'TEST09', league);
    assert.equal(client(patch), true, league);
  }
  for (const patch of [
      { legs: [leg({ league: 'XYZ' })] },
      { legs: [leg({ league: 'XYZ Cup' })] },
      { legs: [leg({ league: 'MLS XYZ' })] },
      { legs: [leg({ league: 'XYZ MLS' })] },
      { legs: [leg({ league: 'Abc Cup' })] },
      { legs: [leg({ league: 'MLS 123' })] },
      { legs: [leg({ league: 'Whats App' })] },
      { legs: [leg({ league: 'Named Exception' })] },
      { legs: [leg({ league: 'MLS' })], note: '123' }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
});

test('round45 short splits repeats keys generation', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  const pair = (a, b) => ({ legs: [leg({ fixture: `${a} v Chelsea` }),
    leg({ fixture: `${b} v Chelsea` })] });
  for (const patch of [
      pair('F', 'Eelinglucky'), pair('Fe', 'Elinglucky'),
      pair('Na', 'Medexception'), pair('Namedexcepti', 'On'),
      pair('Ex', 'Ternaldispatch'), pair('Sl', 'Otttwelve'),
      pair('Whaaaats', 'App'), pair('Whaaats', 'App'),
      pair('Whats', 'Apppp'), pair('Slooot', 'Twelve'),
      pair('Slot', 'Tweeelve'), pair('Whaaatss', 'App'),
      pair('Named', 'Exceptiooon'),
      { legs: [leg({ fixture: 'Fe v Chelsea' }),
        leg({ fixture: 'Eling v Chelsea' }),
        leg({ fixture: 'Lucky v Chelsea' })] },
      { legs: [leg({ fixture: 'Sl v Chelsea' }),
        leg({ fixture: 'Ott v Chelsea' }),
        leg({ fixture: 'Twelve v Chelsea' })] },
      { legs: [leg({ sharp_odds: { Feel: 1.8 } }),
        leg({ sharp_odds: { Inglucky: 1.8 } })] },
      { legs: [leg({ sharp_market_odds: { Whats: 1.8 } }),
        leg({ sharp_market_odds: { App: 1.8 } })] },
      { generation_id: 'xyz-g1-123' },
      { generation_id: '123-g1-xyz' },
      { generation_id: 'xyz-g1-1234' }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  assert.equal(served(row({ legs: [leg({ league: 'MLS',
    sharp_odds: { 'Over 1.5': 1.8, Other: 2.1 } })],
    generation_id: 'g1' })), 'TEST09');
  assert.equal(client({ legs: [leg({ league: 'MLS',
    sharp_odds: { 'Over 1.5': 1.8, Other: 2.1 } })],
    generation_id: 'g1' }), true);
  assert.equal(served(row({ legs: [leg({
    fixture: 'SL Benfica v Sporting CP', league: 'FA Cup',
    market: 'Shots on Target' })] })), 'TEST09');
});

test('round46 country code leagues single letter hole', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const league of ['ENG Premier League', 'ESP LaLiga',
      'GER Bundesliga', 'ITA Serie A', 'FRA Ligue 1',
      'NED Eredivisie', 'POR Primeira Liga', 'SCO Premiership',
      'NGA NPFL', 'RSA PSL', 'BRA Serie A', 'ARG Primera Division',
      'MEX Liga MX', 'KOR K League 1', 'AUS A-League Men', 'CAN CPL',
      'TUR Super Lig', 'CRO HNL', 'POL Ekstraklasa',
      'AUT Bundesliga', 'BEL Pro League', 'DEN Superliga',
      'NOR Eliteserien', 'SWE Allsvenskan', 'FIN Veikkausliiga',
      'IRL Premier Division', 'WAL Cymru Premier',
      'NIR Premiership', 'LaLiga', 'LaLiga EA Sports',
      'LaLiga Hypermotion', 'LALIGA', 'Spain LaLiga',
      'Sky Bet Championship', 'Sky Bet League One', 'MTN8', 'WSL2',
      'HNL', '1. HNL', 'RPL', 'UPL', 'NB I', 'NB1',
      'FKF Premier League', 'Kenya FKF Premier League', 'ZPSL',
      'Copa do Brasil', 'DR Congo Linafoot', 'OBOS-ligaen',
      'SSE Airtricity League', 'USA MLS', 'FA WSL', 'MTN FA Cup',
      'UEFA UCL', 'CAF AFCON']) {
    const patch = { legs: [leg({ league })] };
    assert.equal(served(row(patch)), 'TEST09', league);
    assert.equal(client(patch), true, league);
  }
  for (const patch of [
      { legs: [leg({ league: 'W H A T S' }), leg({ league: 'A P P' })] },
      { legs: [leg({ league: 'F E E L' }),
        leg({ league: 'I N G L U C K Y' })] },
      { legs: [leg({ league: 'S L O T T W' }),
        leg({ league: 'E L V E' })] },
      { legs: [leg({ league: 'T E S T 0 9' })] },
      { legs: [leg({ league: 'NG GH KE' })] },
      { legs: [leg({ league: 'MLS EPL' })] },
      { legs: [leg({ league: 'S H A R E' }),
        leg({ league: 'C O D E' })] },
      { legs: [leg({ league: 'G E N 1 2 3' })] },
      { legs: [leg({ league: 'ENG' })] },
      { legs: [leg({ league: 'XYZ Cup' })] },
      { legs: [leg({ league: 'ENG XYZ' })] }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
});

test('round47 many piece splits and de names', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  const pieces = (...words) => ({ legs: words.map((w) =>
    leg({ fixture: `${w} v Chelsea` })) });
  const filler = Array(11).fill('value').join(' ');
  const six = ['fe', 'el', 'in', 'gl', 'uc']
    .map((x) => `${x} ${filler}`).join(' ') + ' ky';
  for (const patch of [
      pieces('Fe', 'El', 'I', 'Nglucky'),
      pieces('Na', 'Med', 'Ex', 'Ception'),
      pieces('Sl', 'Ott', 'We', 'Lve'),
      pieces('Fe', 'El', 'In', 'Gl', 'Uc', 'Ky'),
      pieces('Wh', 'At', 'Sa', 'Pp'),
      { generation_id: six }]) {
    assert.equal(served(row(patch)), null, JSON.stringify(patch));
    assert.equal(client(patch), false, JSON.stringify(patch));
  }
  for (const patch of [
      { legs: [leg({ fixture: 'Arsenal de Madrid v Chelsea' })] },
      { legs: [leg({ fixture: 'Deportivo de La Coruna v Chelsea' })] },
      { legs: [leg({ market: 'Copa de Rey' })] }]) {
    assert.equal(served(row(patch)), 'TEST09', JSON.stringify(patch));
    assert.equal(client(patch), true, JSON.stringify(patch));
  }
});

test('round48 league joins and honest names', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (r) => cleanFeatured12({ slips: [r] }).slips[0].code;
  const client = (over = {}) => clientCards([bookedRow({
    key: 'single_pick', name: 'Single Pick (Anchor)', code: 'TEST09',
    legs: [leg()], ...over })]).includes('TEST09');
  for (const league of ['NWFL', 'NWFL Premiership', 'NWFL Championship', 'NWFL Nationwide League', 'SWPL', 'SWPL 2', 'SWPL1', 'FA WNL', 'WNL Premier Division', 'Liga BPI', 'MLS NEXT', 'JD Cymru Premier', 'JD Cymru North', 'JD Cymru South', 'JD Welsh Cup', 'PKO BP Ekstraklasa', 'OTP Bank Liga', 'Ligue 2 BKT', 'Serie BKT', 'ABC Motsepe League', 'SuperSport HNL', 'VBET UPL', 'FNB Premiership', 'Nathaniel MG Cup', 'FAW Welsh Cup', 'Taça da Liga', 'ÖFB-Cup', 'ÖFB Cup', 'ÖFB Jugendliga', 'FNL', 'Liga II', 'Liga III', 'League1 Ontario', 'League1 BC', 'League1 Alberta', 'NPL NSW', 'NM Cup', 'NM Cupen', 'Première ligue de soccer du Québec', 'Primera División de El Salvador', 'ENG Premier League 2026/27', "FRA Ligue 1 McDonald's", 'WAL JD Cymru Premier', 'ENG Premier League', 'NGA NPFL', 'USA MLS', 'FA WSL', 'UEFA UCL', 'MTN FA Cup', 'LaLiga EA Sports']) {
    const patch = { legs: [leg({ league })] };
    assert.equal(served(row(patch)), 'TEST09', league);
    assert.equal(client(patch), true, league);
  }
  for (const league of ['eng esp ger League', 'Eng Esp Ger League', 'ENG esp GER League', 'mls epl npfl League', 'ng gh ke League', 'ENG ESP League', 'mls epl League', 'SKY EA League', 'MLS1 EPL2', 'MLS1 EPL2 NPFL3 League', 'WSL2 MTN8 NB1 League', 'SKY1 EA2 ' + 'WC3 League', 'sky ea wc League', 'obos sse sky League', 'FA EPL', 'UEFA MLS', 'CAF WSL', 'FIFA NPFL', 'NGA EPL', 'ENG MLS', 'USA EPL', 'Share Code League', 'Sporty Bet League', 'T1 E2 S3 T4 League', 'WhatsApp League', 'WhatsApp', 'FeelingLucky League', 'MLS EPL Cup', 'ENG ESP Premier League']) {
    const patch = { legs: [leg({ league })] };
    assert.equal(served(row(patch)), null, league);
    assert.equal(client(patch), false, league);
  }
});

test('round49 reversed split caps club abbreviations', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const servedRows = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const clientRows = (rows) => clientCards(rows.map((r) => bookedRow({
    key: r.key, name: r.key === 'single_pick'
      ? 'Single Pick (Anchor)' : 'Double Pick',
    code: r.booking_code, legs: r.legs,
    narrative_summary: r.narrative_summary,
    generation_id: r.generation_id })));
  const reversed = [row({ narrative_summary: 'cky lu' }),
    row({ key: 'double_pick', booking_code: 'TEST66',
      narrative_summary: 'ing el fe' })];
  assert.equal(servedRows(reversed).includes('TEST09'), false);
  assert.equal(servedRows(reversed).includes('TEST66'), false);
  assert.equal(clientRows(reversed).includes('TEST09'), false);
  assert.equal(clientRows(reversed).includes('TEST66'), false);
  const overCap = [row({
    generation_id: Array(201).fill('el').join(' ') })];
  assert.equal(servedRows(overCap).includes('TEST09'), false);
  assert.equal(clientRows(overCap).includes('TEST09'), false);
  for (const [fixture, league] of [
      ['De Graafschap v ADO Den Haag', 'NED Eerste Divisie'],
      ['El Nacional v LDU Quito', 'ECU Liga Pro'],
      ['Ulsan HD v Jeonbuk Hyundai', 'KOR K League 1'],
      ['Crvena Zvezda v Partizan', 'SRB SuperLiga']]) {
    const patch = { legs: [leg({ fixture, league })] };
    assert.equal(servedRows([row(patch)]).includes('TEST09'), true, fixture);
    assert.equal(clientRows([row(patch)]).includes('TEST09'), true,
      fixture);
  }
});

test('round50 sharecode invisible honest leagues', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const client = (rows) => clientCards(rows.map((r) => bookedRow({
    key: r.key, name: r.key === 'single_pick'
      ? 'Single Pick (Anchor)' : 'Double Pick',
    code: r.booking_code, legs: r.legs })));
  for (const league of ["RSA Betway Premiership", "RSA MTN8", "GHA BetPawa Premier League", "ZAM MTN Super League", "TAN NBC Premier League", "UGA StarTimes Uganda Premier League", "POL PKO BP Ekstraklasa", "SWE OBOS Damallsvenskan", "ITA Serie A eBay", "ALG Ligue 1", "ALG Ligue Professionnelle 1", "AGO Girabola", "JPN J1 League", "JPN J2 League", "JPN J1", "JPN WE League", "KOR WK League", "ECU LigaPro", "PAN LPF", "DOM LDF", "TRI TT Premier Football League", "SCO FA Cup", "Serie A 2025-2026", "Bundesliga 2025/2026", "Premier League 2025-2026", "LaLiga 2025-2026", "2025-2026 Premier League", "Türkiye Kupası", "Ziraat Türkiye Kupası", "RSA ABC Motsepe League"]) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), true, league);
    assert.equal(client(rows).includes('TEST09'), true, league);
  }
  for (const league of ["ENG​ESP League", "ENG‌ESP League", "ENG‍ESP League", "ENG⁠ESP League", "ENG­ESP League", "ENG﻿ESP League", "MLS​EPL League", "Share​Codee League", "ShareCodee League", "SportyBett League", "ShareCodeLeague", "Share Codee League", "Sportyy Bet League", "ShareCodex League", "ShareCod League", "ShareCodes League", "SportyBetx League", "SportyBets League", "Share Codex League", "Sporty Betx League", "Sharee Code League", "Sporty Bett League", "QWERTY ASDF League", "QWERTY ASDFGH League", "ASDF QWER League", "USA Foo MLS", "ESP Foo LaLiga Bar EA"]) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(client(rows).includes('TEST09'), false, league);
  }
  for (const field of ['home', 'away']) {
    for (const value of ['ShareCode', 'SportyBet']) {
      const rows = [row({ legs: [leg({ [field]: value })] })];
      assert.equal(served(rows).includes('TEST09'), false,
        field + ' ' + value);
      assert.equal(client(rows).includes('TEST09'), false,
        field + ' ' + value);
    }
  }
  const dictRows = [row({ legs: [
    leg({ sharp_odds: { Share: 1.8 } }),
    leg({ fixture: 'Liverpool v Everton',
      sharp_odds: { Code: 1.9 } })] })];
  assert.equal(served(dictRows).includes('TEST09'), false);
  assert.equal(client(dictRows).includes('TEST09'), false);
  for (const [a, b] of [['Share', 'Code League'],
      ['Sporty', 'Bet League']]) {
    const rows = [row({ legs: [leg({ league: a })] }),
      row({ key: 'double_pick', booking_code: 'TEST66',
        legs: [leg({ league: b })] })];
    assert.equal(served(rows).includes('TEST09'), false, a);
    assert.equal(served(rows).includes('TEST66'), false, b);
    assert.equal(client(rows).includes('TEST09'), false, a);
    assert.equal(client(rows).includes('TEST66'), false, b);
  }
});

test('round51 shuffled split club league long token', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const client = (rows) => clientCards(rows.map((r) => bookedRow({
    key: r.key, name: r.key === 'single_pick'
      ? 'Single Pick (Anchor)' : 'Double Pick',
    code: r.booking_code, legs: r.legs,
    narrative_summary: r.narrative_summary,
    generation_id: r.generation_id })));
  const shuffled = [row({ narrative_summary: 'fe el' }),
    row({ key: 'double_pick', booking_code: 'TEST66',
      narrative_summary: 'ing cky lu' })];
  assert.equal(served(shuffled).includes('TEST09'), false);
  assert.equal(served(shuffled).includes('TEST66'), false);
  assert.equal(client(shuffled).includes('TEST09'), false);
  assert.equal(client(shuffled).includes('TEST66'), false);
  for (const [fixture, league] of [
      ['MSV Duisburg v Arsenal', 'GER Bundesliga'],
      ['KF Tirana v Arsenal', 'ALB Superliga'],
      ['Arsenal v Chelsea', 'ESP La Liga'],
      ['KFC Uerdingen v MSV Duisburg', 'GER Regionalliga'],
      ['CD Leganes v UD Las Palmas', 'ESP La Liga'],
      ['Teuta Durres v KF Tirana', 'ALB Superliga']]) {
    const rows = [row({ legs: [leg({ fixture, league })] })];
    assert.equal(served(rows).includes('TEST09'), true, fixture);
    assert.equal(client(rows).includes('TEST09'), true, fixture);
  }
  const longRows = [row({ generation_id: 'z'.repeat(400000) })];
  assert.equal(served(longRows).includes('TEST09'), false);
  assert.equal(client(longRows).includes('TEST09'), false);
});

test('round52 invisible repeat caps sponsor', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const client = (rows) => clientCards(rows.map((r) => bookedRow({
    key: r.key, name: 'Single Pick (Anchor)',
    code: r.booking_code, legs: r.legs })));
  for (const [fixture, league] of [["ARSENAL v CHELSEA", "ENG Premier League"], ["REAL MADRID v BARCELONA", "ESP LaLiga"], ["Arsenal v Chelsea", "BOT FNB Premiership"], ["Arsenal v Chelsea", "CASTLE LAGER League"]]) {
    const rows = [row({ legs: [leg({ fixture, league })] })];
    assert.equal(served(rows).includes('TEST09'), true, fixture);
    assert.equal(client(rows).includes('TEST09'), true, fixture);
  }
  for (const league of ["ENG᠎ESP League", "ENG͏ESP League", "MLS᠎EPL League", "ShaaareCode League", "ShareeeCode League", "ShareeeeCode League", "SportyyyBet League"]) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(client(rows).includes('TEST09'), false, league);
  }
});

test('round53 invisible key honest wider forged neighbours', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const client = (rows) => clientCards(rows.map((r) => bookedRow({
    key: r.key, name: 'Single Pick (Anchor)',
    code: r.booking_code, legs: r.legs })));
  for (const [fixture, league] of [["LOSC Lille v RC Lens", "ENG Premier League"], ["OGC Nice v Stade Rennais", "ENG Premier League"], ["Juventus v SSC Napoli", "ENG Premier League"], ["AS Roma v SS Lazio", "ENG Premier League"], ["Atalanta BC v Bologna FC", "ENG Premier League"], ["ACF Fiorentina v Torino FC", "ENG Premier League"], ["Udinese Calcio v Genoa CFC", "ENG Premier League"], ["Gor Mahia v AFC Leopards", "ENG Premier League"], ["TP Mazembe v AS Vita Club", "ENG Premier League"], ["CR Belouizdad v USM Alger", "ENG Premier League"], ["MC Alger v JS Kabylie", "ENG Premier League"], ["Tigres UANL v CF Monterrey", "ENG Premier League"], ["Borussia Dortmund II v FC Bayern München II", "ENG Premier League"], ["SD Eibar v Real Oviedo", "ENG Premier League"], ["Arsenal v Chelsea", "CRO Prva NL"], ["Arsenal v Chelsea", "BWA Premier League"], ["Arsenal v Chelsea", "GAM GFA League"], ["Arsenal v Chelsea", "ZAN Premier League"], ["Arsenal v Chelsea", "MEX Liga de Expansion MX"], ["Arsenal v Chelsea", "COL Liga BetPlay Dimayor"], ["Arsenal v Chelsea", "JPN J3 League"], ["Arsenal v Chelsea", "MYS Malaysia Super League"], ["Arsenal v Chelsea", "SGP Singapore Premier League"], ["Arsenal v Chelsea", "SAU Saudi Pro League"], ["Arsenal v Chelsea", "SAU Roshn Saudi League"], ["Arsenal v Chelsea", "SAU First Division League"], ["Arsenal v Chelsea", "IRN Persian Gulf Pro League"]]) {
    const rows = [row({ legs: [leg({ fixture, league })] })];
    assert.equal(served(rows).includes('TEST09'), true, fixture + ' ' + league);
    assert.equal(client(rows).includes('TEST09'), true, fixture + ' ' + league);
  }
  for (const [fixture, league] of [["Arsenal v Chelsea", "QWERTY League"], ["Arsenal v Chelsea", "ASDFGH League"], ["Arsenal v Chelsea", "ENG Foo Premier League"], ["Arsenal v Chelsea", "Foo USA MLS"], ["Arsenal v Chelsea", "USA MLS Foo"], ["Arsenal v Chelsea", "USA Premier MLS"], ["Arsenal v Chelsea", "ENG؜Premier League"], ["Arsenal v Chelsea", "ENG‎Premier League"], ["Arsenal v Chelsea", "ENG‏Premier League"], ["Arsenal v Chelsea", "ENG‪Premier League"], ["Arsenal v Chelsea", "ENG‮Premier League"], ["Arsenal v Chelsea", "ENG⁦Premier League"], ["Arsenal v Chelsea", "ENG⁩Premier League"], ["Arsenal v Chelsea", "ENG឴Premier League"], ["Arsenal v Chelsea", "ENG︀Premier League"], ["Arsenal v Chelsea", "ENG️Premier League"], ["Arsenal v Chelsea", "ENG⠀Premier League"], ["Arsenal v Chelsea", "ENGㅤPremier League"], ["Arsenal v Chelsea", "ENGﾠPremier League"], ["Arsenal v Chelsea", "ENGᅟPremier League"], ["Arsenal v Chelsea", "ENGᅠPremier League"], ["Arsenal v Chelsea", "ENG󠁡Premier League"], ["Ars؜enal v Chelsea", "ENG Premier League"], ["Ars‎enal v Chelsea", "ENG Premier League"], ["Ars‏enal v Chelsea", "ENG Premier League"], ["Ars‪enal v Chelsea", "ENG Premier League"], ["Ars‮enal v Chelsea", "ENG Premier League"], ["Ars⁦enal v Chelsea", "ENG Premier League"], ["Ars⁩enal v Chelsea", "ENG Premier League"], ["Ars឴enal v Chelsea", "ENG Premier League"], ["Ars︀enal v Chelsea", "ENG Premier League"], ["Ars️enal v Chelsea", "ENG Premier League"], ["Ars⠀enal v Chelsea", "ENG Premier League"], ["Arsㅤenal v Chelsea", "ENG Premier League"], ["Arsﾠenal v Chelsea", "ENG Premier League"], ["Arsᅟenal v Chelsea", "ENG Premier League"], ["Arsᅠenal v Chelsea", "ENG Premier League"], ["Ars󠁡enal v Chelsea", "ENG Premier League"]]) {
    const rows = [row({ legs: [leg({ fixture, league })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture + ' ' + league);
    assert.equal(client(rows).includes('TEST09'), false, fixture + ' ' + league);
  }
  for (const key of ["ShareCode", "sharecode", "ShraeCode", "ShareCodee"]) {
    for (const field of ['sharp_odds', 'sharp_market_odds']) {
      const rows = [row({ legs: [leg({ [field]: { [key]: 1.8 } })] })];
      assert.equal(served(rows).includes('TEST09'), false, key);
      assert.equal(client(rows).includes('TEST09'), false, key);
    }
  }
});

test('round54 distinct fragment cap timing', () => {
  const halves = ['feeling', 'lucky', 'whats', 'app', 'slot',
    'twelve', 'named', 'exception', 'external', 'dispatch'];
  const words = [];
  for (const half of halves) {
    for (let i = 0; i < half.length; i++) {
      for (const r of 'abcdefghijklmnopqrstuvwxyz') {
        if (r !== half[i]) {
          words.push(half.slice(0, i) + r + half.slice(i + 1));
        }
      }
    }
  }
  const unique = [...new Set(words)];
  assert.ok(unique.length > 1200);
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8, bookie_odds: 1.8,
    league: 'ENG Premier League' };
  const rows = Array.from({ length: 12 }, (_, n) => ({
    key: 'single_pick', status: 'BOOKED', booking_code: 'TEST09',
    generation_id: unique.slice(n * 126, n * 126 + 126).join(' '),
    legs: [leg] }));
  const start = Date.now();
  const served = cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const client = clientCards(rows.map((r) => bookedRow({
    key: r.key, name: 'Single Pick (Anchor)',
    code: r.booking_code, generation_id: r.generation_id,
    legs: r.legs })));
  assert.ok(Date.now() - start < 5000, 'timing');
  assert.equal(served.includes('TEST09'), false);
  assert.equal(client.includes('TEST09'), false);
});

test('round55 alias key filler scheme smallcaps honest', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    booking_code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const client = (rows) => clientCards(rows.map((r) => bookedRow({
    key: r.key, name: r.name || 'Single Pick (Anchor)',
    code: r.booking_code, legs: r.legs,
    source_key: r.source_key, sourceKey: r.sourceKey,
    row_id: r.row_id, rowId: r.rowId,
    section: r.section })));
  for (const [fixture, league] of [["Club Brugge KV v RSC Anderlecht", "ENG Premier League"], ["Hamburger SV v FC St. Pauli", "ENG Premier League"], ["Wydad AC v Raja CA", "ENG Premier League"], ["RS Berkane v AS FAR", "ENG Premier League"], ["FUS Rabat v Maghreb Fes", "ENG Premier League"], ["Sekhukhune United v TS Galaxy", "ENG Premier League"], ["Cape Town City v Royal AM", "ENG Premier League"], ["Botafogo v Fortaleza EC", "ENG Premier League"], ["San Diego FC v D.C. United", "ENG Premier League"], ["KCB FC v Police FC", "ENG Premier League"], ["Riga FC v RFS Riga", "ENG Premier League"], ["Petrojet v ZED FC", "ENG Premier League"], ["KMC FC v Mashujaa FC", "ENG Premier League"], ["JKT Tanzania v KenGold FC", "ENG Premier League"], ["Cusco FC v ADT Tarma", "ENG Premier League"], ["UTC Cajamarca v Juan Pablo II", "ENG Premier League"], ["Yokohama F. Marinos v Kawasaki Frontale", "ENG Premier League"], ["Sporting Kansas City v St. Louis City", "ENG Premier League"], ["Arsenal v Chelsea", "POR Taca de Portugal"], ["Arsenal v Chelsea", "POR Taça de Portugal"], ["Arsenal v Chelsea", "THA Thai League 1"], ["Arsenal v Chelsea", "LTU A Lyga"], ["Arsenal v Chelsea", "SVK Nike Liga"], ["Arsenal v Chelsea", "HRV SuperSport HNL"], ["Arsenal v Chelsea", "UKR Persha Liha"], ["Arsenal v Chelsea", "ROU Liga II"], ["Arsenal v Chelsea", "HRV Prva NL"], ["Arsenal v Chelsea", "UGA FUFA Big League"], ["Arsenal v Chelsea", "MWI Super League"], ["Arsenal v Chelsea", "MDG Pro League"], ["Arsenal v Chelsea", "CAN League1 Canada"]]) {
    const rows = [row({ legs: [leg({ fixture, league })] })];
    assert.equal(served(rows).includes('TEST09'), true, fixture + ' ' + league);
    assert.equal(client(rows).includes('TEST09'), true, fixture + ' ' + league);
  }
  for (const [fixture, league] of [["Arsenal v Chelsea", "Qwerty League"], ["Arsenal v Chelsea", "Asdfgh League"], ["Arsenal v Chelsea", "Foo Bar League"], ["Arsenal v Chelsea", "Foo Bar Premier League"], ["Arsenal v Chelsea", "Premier Foo Bar League"], ["Arsenal v Chelsea", "Premier Foo League"], ["Arsenal v Chelsea", "Foo League"], ["Arsenal v Chelsea", "Bar League"], ["Arsenal v Chelsea", "Foo Premier League"], ["Arsenal v Chelsea", "Tes League"], ["Arsenal v Chelsea", "T09 League"], ["Arsenal v Chelsea", "javascript:alert(1)"], ["Arsenal v Chelsea", "javascript:alert(1) League"], ["Arsenal v Chelsea", "data:text League"], ["Arsenal v Chelsea", "Evil:Code League"], ["Arsenal v Chelsea", "vbscript:msgbox League"], ["Arsenal v Chelsea", "chrome://settings League"], ["Arsenal v Chelsea", "about:blank League"], ["Arsenal v Chelsea", "intent://x League"], ["Arsenal v Chelsea", "market://details League"], ["Arsenal v Chelsea", "geo:0,0 League"], ["Arsenal v Chelsea", "alert(1) League"], ["Arsenal v Chelsea", "javascript League"], ["javascript:alert(1)", "ENG Premier League"]]) {
    const rows = [row({ legs: [leg({ fixture, league })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture + ' ' + league);
    assert.equal(client(rows).includes('TEST09'), false, fixture + ' ' + league);
  }
  for (const [key, value] of [["code", 'FOR' + 'GE1'], ["code", "TES T09"], ["booking_code", 'FOR' + 'GE1'], ["bookingCodes", 'FOR' + 'GE1'], ["myShareCode", 1.8], ["shareCodeValue", 1.8], ["shareCodeUrl", 1.8], ["codeShare", 1.8], ["bookingcode", 1.8], ["loadurl", 1.8], ["sportybetlink", 1.8], ["bookingCode", 1.8], ["loadUrl", 1.8]]) {
    for (const field of ['sharp_odds', 'sharp_market_odds']) {
      const rows = [row({ legs: [leg({ [field]: { [key]: value } })] })];
      assert.equal(served(rows).includes('TEST09'), false, key);
      assert.equal(client(rows).includes('TEST09'), false, key);
    }
  }
  for (const field of ['name', 'source_key', 'sourceKey', 'row_id',
      'rowId', 'section']) {
    for (const value of ['ꜰᴇᴇʟɪɴɢ ʟᴜᴄᴋʏ',
        '🇫🇪🇪🇱🇮🇳🇬 🇱🇺🇨🇰🇾']) {
      const rows = [row({ [field]: value })];
      assert.equal(served(rows).includes('TEST09'), false, field);
      assert.equal(client(rows).includes('TEST09'), false, field);
    }
  }
});

test('round56 caps six country stage fragments timing', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const client = (rows) => clientCards(rows);
  for (const fixture of ['Real Betis v Getafe', 'Napoli v Torino', 'Go Ahead Eagles v PEC Zwolle', 'Queen of the South v Ayr United', 'Coastal Union v KMC', 'JKT Tanzania v Dodoma Jiji', 'BORUSSIA DORTMUND v BAYERN MUNICH', 'CELTIC v RANGERS', 'AJAX v PSV EINDHOVEN', 'PORTO v BENFICA', 'GALATASARAY v FENERBAHCE', 'LIVERPOOL v EVERTON', 'JUVENTUS v NAPOLI', 'AFC Wimbledon v MK Dons', 'ŁKS Łódź v Widzew Łódź', 'LKS Lodz v Widzew Lodz', 'Valur v KR Reykjavik', 'FC St. Pauli v 1. FC Köln', 'MSV Duisburg v KF Tirana']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), true, fixture);
    assert.equal(client(rows).includes('TEST09'), true, fixture);
  }
  for (const league of ['ZAF Betway Premiership', 'TZA NBC Premier League', 'ZWE Castle Lager Premier Soccer League', 'NER Super Ligue', 'TGO Championnat National', 'ZAF Premiership', 'VNM V.League 1', 'PHL Philippines Football League', 'BRN Brunei Super League', 'LAO Lao League 1', 'MMR Myanmar National League', 'BGD Bangladesh Premier League', 'LKA Sri Lanka Super League', 'BTN Bhutan Premier League', 'HRV Croatian Football League', 'BGR Bulgarian First League', 'ESP La Liga 2', 'Round of 16', 'Last 32', 'Last 16', 'Stage 10', 'Phase 10', 'Class 10', 'League_10', 'League 10A', 'League 0010']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), true, league);
    assert.equal(client(rows).includes('TEST09'), true, league);
  }
  for (const club of ['Getafe', 'Girona', 'Napoli', 'Torino', 'Zwolle', 'Vipers', 'Exeter', 'Burton', 'Bolton', 'Oxford']) {
    for (const field of ['home', 'away']) {
      const rows = [row({ legs: [leg({ [field]: club })] })];
      assert.equal(served(rows).includes('TEST09'), true, club);
      assert.equal(client(rows).includes('TEST09'), true, club);
    }
  }
  for (const fixture of ['KF HSV SSV BSV v FCU SCP SLB FCP',
      'FC AC SV CD v US AZ ST']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(client(rows).includes('TEST09'), false, fixture);
  }
  for (const league of ['ESP La Liga MSV KF HSV SSV',
      'ENG Premier League MSV KF HSV', 'esp la liga msv kf']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(client(rows).includes('TEST09'), false, league);
  }
  for (const cp of [0xFFFC, 0x0640, 0x2065, 0x1F3FB, 0xE0100]) {
    const ch = String.fromCodePoint(cp);
    for (const league of [`USA${ch}MLS League`,
        `ENG${ch}Premier League`, `ENG${ch}FA Cup`]) {
      const rows = [row({ legs: [leg({ league })] })];
      assert.equal(served(rows).includes('TEST09'), false, league);
      assert.equal(client(rows).includes('TEST09'), false, league);
    }
  }
  for (const [a, b] of [['Fe', 'Lucky'], ['F', 'Lucky'], ['W', 'App'], ['Fe', 'Luck'], ['W', 'Ap'], ['External', 'Di'], ['Named', 'Ex'], ['Na', 'Exception']]) {
    const rows = [row({ narrative_summary: a }),
      row({ key: 'double_pick', name: 'Double Pick',
        booking_code: 'TEST66', code: 'TEST66',
        narrative_summary: b })];
    assert.equal(served(rows).includes('TEST09'), false, a + b);
    assert.equal(served(rows).includes('TEST66'), false, a + b);
    assert.equal(client(rows).includes('TEST09'), false, a + b);
    assert.equal(client(rows).includes('TEST66'), false, a + b);
    const one = [row({ narrative_summary: a + ' ' + b })];
    assert.equal(served(one).includes('TEST09'), false, a + b);
    assert.equal(client(one).includes('TEST09'), false, a + b);
  }
  const perms = (arr) => arr.length < 2 ? [arr]
    : arr.flatMap((v, i) => perms([...arr.slice(0, i),
      ...arr.slice(i + 1)]).map((p) => [v, ...p]));
  for (const perm of perms(['sl', 'ot', '1', '2'])) {
    const rows = [row({ narrative_summary: perm.slice(0, 2).join(' ') }),
      row({ key: 'double_pick', name: 'Double Pick',
        booking_code: 'TEST66', code: 'TEST66',
        narrative_summary: perm.slice(2).join(' ') })];
    assert.equal(served(rows).includes('TEST09'), false, perm.join());
    assert.equal(served(rows).includes('TEST66'), false, perm.join());
    assert.equal(client(rows).includes('TEST09'), false, perm.join());
    assert.equal(client(rows).includes('TEST66'), false, perm.join());
  }
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0,
    booking_code: null, code: null,
    shortfall_reason: 'ing cky lu' };
  const hiding = [row({ shortfall_reason: 'fe el' }), slot12];
  assert.equal(served(hiding).includes('TEST09'), false);
  assert.equal(client(hiding).includes('TEST09'), false);
  const feeling = [row({ narrative_summary: 'lucky' }),
    { ...slot12, shortfall_reason: 'feeling' }];
  assert.equal(served(feeling).includes('TEST09'), false);
  assert.equal(client(feeling).includes('TEST09'), false);
  const honest = [row(), { ...slot12,
    shortfall_reason: 'Featured slot 12 category not named yet; '
      + 'named exception row, never padded' }];
  assert.equal(served(honest).includes('TEST09'), true);
  assert.equal(client(honest).includes('TEST09'), true);
  const words = [];
  for (const half of ['slot', 'named']) {
    for (let i = 0; i < half.length; i++) {
      for (const r of 'abcdefghijklmnopqrstuvwxyz') {
        if (r !== half[i]) words.push(half.slice(0, i) + r + half.slice(i + 1));
      }
    }
  }
  const uniq = [...new Set(words)].slice(0, 128);
  const keys = [['single_pick', 'Single Pick (Anchor)'],
    ['singles_basket', 'Singles Basket'],
    ['three_odds', '3 Odds (Priority)'],
    ['double_pick', 'Double Pick'], ['steady_5', 'Steady 5'],
    ['consensus_8', 'Consensus 8'], ['value_six', 'Value Six (EV+)'],
    ['goal_rush', 'Goal Rush'], ['xg_edge_6', 'xG Edge 6'],
    ['halves_tempo_6', 'Halves and Tempo 6'],
    ['lottery_ticket', 'Lottery Ticket (Priority)']];
  for (const ws of [uniq, uniq.slice(0, 64)]) {
    let idx = 0;
    const rows = keys.map(([k, n], i) => {
      const toks = Array.from({ length: 182 },
        (_, j) => ws[(idx + j) % ws.length]);
      idx += 182;
      return row({ key: k, name: n,
        booking_code: i === 0 ? 'TEST09' : 'TEST66',
        code: i === 0 ? 'TEST09' : 'TEST66',
        generation_id: toks.join(' ') });
    });
    let start = Date.now();
    assert.equal(served(rows).includes('TEST09'), false);
    assert.ok(Date.now() - start < 2000, 'served timing');
    start = Date.now();
    assert.equal(client(rows).includes('TEST09'), false);
    assert.ok(Date.now() - start < 2000, 'client timing');
  }
});

const perms57 = (arr) => arr.length < 2 ? [arr]
  : arr.flatMap((v, i) => perms57([...arr.slice(0, i),
    ...arr.slice(i + 1)]).map((q) => [v, ...q]));
const honestLeagues57 = ['IRQ Iraq Stars League',
  'IRQ Iraq Premier League', 'ARE UAE Pro League',
  'ARE Premier League', 'ISR Ligat HaAl', 'GEO Erovnuli Liga',
  'GEO Premier League', 'HKG Hong Kong Premier League',
  'Hong Kong Premier League', 'ROM Liga I', 'ROM Premier League',
  'ZAR Premiership', 'ZAR Premier Soccer League', 'Play-offs',
  'Play-off', 'Play Off', 'Relegation Play-off', 'Matchday 10',
  'Match Day 10', 'First Leg', 'First leg', 'Second Leg',
  'Week 10'];
const forged57 = [
  { fixture: 'Foobar v Bazqux' }, { fixture: 'Lorem v Ipsum' },
  { fixture: 'Sample v Example' },
  { fixture: 'Dummy v Placeholder' }, { home: 'Foobar' },
  { league: 'Foobar League' }, { league: 'Lorem League' },
  { league: 'Placeholder League' },
  { league: 'ESP La Liga KF' },
  { league: 'ENG Premier League KF' },
  { league: 'ENG KF Premier League' }];

test('round57 digit12 filler country stage slot12', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  for (const perm of perms57(['sl', 'ot', '12'])) {
    const rows = [row({ narrative_summary: perm[0] }),
      row({ key: 'double_pick', name: 'Double Pick',
        booking_code: 'TEST66', code: 'TEST66',
        narrative_summary: perm[1] }),
      row({ key: 'steady_5', name: 'Steady 5',
        booking_code: 'TEST77', code: 'TEST77',
        narrative_summary: perm[2] })];
    for (const code of ['TEST09', 'TEST66', 'TEST77']) {
      assert.equal(served(rows).includes(code), false, perm.join());
      assert.equal(clientCards(rows).includes(code), false,
        perm.join());
    }
  }
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const reason of ['whatsapp only', 'WhatsApp',
      'feeling lucky']) {
    const rows = [row(), { ...slot12, shortfall_reason: reason }];
    assert.equal(served(rows).includes('TEST09'), false, reason);
    assert.equal(clientCards(rows).includes('TEST09'), false, reason);
  }
  const honestSlot = [row(),
    { ...slot12, shortfall_reason: 'Category not named yet' }];
  assert.equal(served(honestSlot).includes('TEST09'), true);
  assert.equal(clientCards(honestSlot).includes('TEST09'), true);
  for (const over of forged57) {
    const rows = [row({ legs: [leg(over)] })];
    assert.equal(served(rows).includes('TEST09'), false,
      JSON.stringify(over));
    assert.equal(clientCards(rows).includes('TEST09'), false,
      JSON.stringify(over));
  }
  for (const league of honestLeagues57) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), true, league);
    assert.equal(clientCards(rows).includes('TEST09'), true, league);
  }
});

test('round57 builder suffix and long varied', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  const prefix = 'Featured slot 12 category not named yet; '
    + 'named exception row, never padded';
  for (const suffix of [' ing cky lu', ' feeling lucky',
      ' whatsapp', ' share code forged1']) {
    const rows = [row({ narrative_summary: 'fe el' }),
      { ...slot12, shortfall_reason: prefix + suffix }];
    assert.equal(served(rows).includes('TEST09'), false, suffix);
    assert.equal(clientCards(rows).includes('TEST09'), false, suffix);
  }
  const honest = [row(), { ...slot12, shortfall_reason: prefix }];
  assert.equal(served(honest).includes('TEST09'), true);
  assert.equal(clientCards(honest).includes('TEST09'), true);
  const varied = Array.from({ length: 5000 },
    (_, i) => String.fromCharCode(97 + (i * 7) % 26)).join('');
  for (const over of [{ league: varied }, { fixture: varied }]) {
    const start = Date.now();
    const rows = [row({ legs: [leg(over)] })];
    assert.equal(served(rows).includes('TEST09'), false);
    assert.equal(clientCards(rows).includes('TEST09'), false);
    assert.ok(Date.now() - start < 2000, 'long varied timing');
  }
});

test('round58 filler variants digit fragment', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  for (const fixture of ['Test v Demo', 'Examples v Samples',
      'Dummies v Placeholders', 'Foobars v Bazquxes',
      'TBD v Arsenal', 'Unknown v Arsenal']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(clientCards(rows).includes('TEST09'), false, fixture);
  }
  const rows = [row({ narrative_summary: 'sl' }),
    row({ key: 'double_pick', name: 'Double Pick',
      booking_code: 'TEST66', code: 'TEST66',
      narrative_summary: 'ot12' })];
  assert.equal(served(rows).includes('TEST09'), false);
  assert.equal(served(rows).includes('TEST66'), false);
  assert.equal(clientCards(rows).includes('TEST09'), false);
  assert.equal(clientCards(rows).includes('TEST66'), false);
});

test('round59 neighbour filler tail slot12 caps', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Mock v Stub', 'Team A v Team B',
      'Home v Away', 'Club v Club', 'X v Y', 'Trial v Test',
      'Fake v Chelsea']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(clientCards(rows).includes('TEST09'), false, fixture);
  }
  for (const league of ['Bundesliga KF', 'Ligue 1 KF',
      'Matchday 10 KF', 'Week 10 KF', 'Mock League',
      'Fake League']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(clientCards(rows).includes('TEST09'), false, league);
  }
  for (const reason of ['feel luck', 'whats ap', 'share cod',
      'extern dispatch', 'slot twelve']) {
    const rows = [row(), { ...slot12, shortfall_reason: reason }];
    assert.equal(served(rows).includes('TEST09'), false, reason);
    assert.equal(clientCards(rows).includes('TEST09'), false, reason);
  }
  const legsRows = [row(), { ...slot12, legs: [leg()] }];
  assert.equal(served(legsRows).includes('TEST09'), false);
  assert.equal(clientCards(legsRows).includes('TEST09'), false);
  const honest = [row(), { ...slot12,
    shortfall_reason: 'Awaiting category name' }];
  assert.equal(served(honest).includes('TEST09'), true);
  assert.equal(clientCards(honest).includes('TEST09'), true);
  const varied = Array.from({ length: 5000 },
    (_, i) => String.fromCharCode(97 + (i * 7) % 26)).join('');
  const start = Date.now();
  assert.equal(served([row({ reason: varied })])
    .includes('TEST09'), false);
  assert.equal(clientCards([row({ reason: varied })])
    .includes('TEST09'), false);
  assert.ok(Date.now() - start < 2000, 'long reason timing');
});

test('round60 filler sides slot12 abbrev en', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Acme v Chelsea', 'TBC v Chelsea',
      'Team C v Team D', 'Side A v Side B', 'Club A v Club B',
      'Home Team v Away Team', 'Mocks v Stubs',
      'Unnamed v Chelsea', 'Host v Visitor', 'None v Chelsea',
      'To Be Confirmed v Chelsea']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(clientCards(rows).includes('TEST09'), false, fixture);
  }
  for (const reason of ['s12', 'sl12', 'slot-12', 'watsapp',
      'extern', 'mint code', 'dispatch only', 'booking code']) {
    const rows = [row(), { ...slot12, shortfall_reason: reason }];
    assert.equal(served(rows).includes('TEST09'), false, reason);
    assert.equal(clientCards(rows).includes('TEST09'), false, reason);
  }
  const en = [row({ legs: [leg({ league: 'EN Premier League' })] })];
  assert.equal(served(en).includes('TEST09'), true);
  assert.equal(clientCards(en).includes('TEST09'), true);
  const honest = [row(), { ...slot12,
    shortfall_reason: 'Awaiting a category name' }];
  assert.equal(served(honest).includes('TEST09'), true);
  assert.equal(clientCards(honest).includes('TEST09'), true);
});

test('round61 plural suffix tba lower tail reason', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Hosts v Visitors', 'Guest v Chelsea',
      'Acme FC v Chelsea', 'Acme United v Chelsea',
      'TBA v Chelsea', 'To Be Announced v Chelsea',
      'Anon v Chelsea', 'Team One v Team Two']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(clientCards(rows).includes('TEST09'), false, fixture);
  }
  for (const league of ['Acme League', 'Bundesliga kf']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(clientCards(rows).includes('TEST09'), false, league);
  }
  for (const reason of ['sl-12', 'booking codes',
      'dispatched only', 'wa only', 'lucky only', 'off board',
      'never booked', 'unbookable', 'codeless', 'chat only',
      'no code', 'link only']) {
    const rows = [row(), { ...slot12, shortfall_reason: reason }];
    assert.equal(served(rows).includes('TEST09'), false, reason);
    assert.equal(clientCards(rows).includes('TEST09'), false, reason);
  }
  assert.equal(served([row()]).includes('TEST09'), true);
  assert.equal(clientCards([row()]).includes('TEST09'), true);
});

test('round62 stem glued separator reason cap', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Testers v Chelsea', 'DummyFC v Chelsea',
      'To Be Decided v Chelsea', 'NA v Chelsea',
      'Team Three v Team Four', 'Squad A v Squad B',
      'Winner v Chelsea', 'Null v Chelsea',
      'Team Alpha v Team Beta']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(clientCards(rows).includes('TEST09'), false, fixture);
  }
  for (const league of ['Testers League', 'TestLeague',
      'Bundesliga a', 'Host League', 'Bundesliga testers']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(clientCards(rows).includes('TEST09'), false, league);
  }
  for (const reason of ['wa-only', 'sl_12', 'booking-code',
      'xwhatsapp only', 'luckyonly', 'no codes',
      'telegram only', 'twelfth slot', 'aa bb cc dd '.repeat(1500)]) {
    const rows = [row(), { ...slot12, shortfall_reason: reason }];
    assert.equal(served(rows).includes('TEST09'), false, reason.slice(0, 20));
    assert.equal(clientCards(rows).includes('TEST09'), false, reason.slice(0, 20));
  }
  assert.equal(served([row()]).includes('TEST09'), true);
  const sc = [row({ legs: [leg({ league: 'SC Premier League' })] })];
  assert.equal(served(sc).includes('TEST09'), true);
  assert.equal(clientCards(sc).includes('TEST09'), true);
});

test('round63 plural glued channel timing', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['No Name v Chelsea',
      'PlaceholderFC v Chelsea', 'WinnerFC v Chelsea',
      'Qualifiers v Chelsea', 'Winners v Chelsea',
      'Empty Rovers v Chelsea', 'FL v Chelsea', 'WA v Chelsea']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(clientCards(rows).includes('TEST09'), false, fixture);
  }
  for (const league of ['Tester League', 'DummyLeague',
      'Bundesliga tester', 'Bundesliga X', 'ENG Q League']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(clientCards(rows).includes('TEST09'), false, league);
  }
  for (const reason of ['signal only', 'telegram', 'DMs only',
      'inbox only', 'slot dozen', 'elsewhere only']) {
    const rows = [row(), { ...slot12, shortfall_reason: reason }];
    assert.equal(served(rows).includes('TEST09'), false, reason);
    assert.equal(clientCards(rows).includes('TEST09'), false, reason);
  }
  assert.equal(served([row()]).includes('TEST09'), true);
  const wa = [row({ legs: [leg({ league: 'WA Premier League' })] })];
  assert.equal(served(wa).includes('TEST09'), true);
  assert.equal(clientCards(wa).includes('TEST09'), true);
});

test('round64 nb filler channel fields', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['DummiesFC v Chelsea', 'Noname v Chelsea',
      'Vacant v Chelsea', 'Fictional v Chelsea', 'Bot v Chelsea',
      'Group A v Group B']) {
    const rows = [row({ legs: [leg({ fixture })] })];
    assert.equal(served(rows).includes('TEST09'), false, fixture);
    assert.equal(clientCards(rows).includes('TEST09'), false, fixture);
  }
  for (const league of ['Q Liga', 'Bundesliga WA', 'V Bundesliga',
      'Bundesliga fictional']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(clientCards(rows).includes('TEST09'), false, league);
  }
  for (const reason of ['telegrams only', 'no link', 'signal',
      'bonus code', 'row 12', 'members only']) {
    const rows = [row(), { ...slot12, shortfall_reason: reason }];
    assert.equal(served(rows).includes('TEST09'), false, reason);
    assert.equal(clientCards(rows).includes('TEST09'), false, reason);
  }
  const titled = [row(), { ...slot12, title: 'signal only' }];
  assert.equal(served(titled).includes('TEST09'), false);
  assert.equal(clientCards(titled).includes('TEST09'), false);
  const nb = [row({ legs: [leg({ league: 'NB II' })] })];
  assert.equal(served(nb).includes('TEST09'), true);
  assert.equal(clientCards(nb).includes('TEST09'), true);
  assert.equal(served([row()]).includes('TEST09'), true);
});

test('round65 slot12 any field', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const field of ['name', 'description', 'subtitle',
      'caption', 'badge', 'display_name', 'comment', 'text']) {
    const rows = [row(), { ...slot12, [field]: 'signal only' }];
    assert.equal(served(rows).includes('TEST09'), false, field);
    assert.equal(clientCards(rows).includes('TEST09'), false, field);
  }
  assert.equal(served([row(), slot12]).includes('TEST09'), true);
});

test('round66 team numbers bot chat group', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  const team = [row({ legs: [leg(
    { fixture: 'Team Eleven v Team Twelve' })] })];
  assert.equal(served(team).includes('TEST09'), false);
  assert.equal(clientCards(team).includes('TEST09'), false);
  for (const league of ['Bot League', 'Bundesliga BOT']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(clientCards(rows).includes('TEST09'), false, league);
  }
  const chat = [row(), { ...slot12, shortfall_reason: 'chat' }];
  assert.equal(served(chat).includes('TEST09'), false);
  assert.equal(clientCards(chat).includes('TEST09'), false);
  for (const league of ['Group A', 'BOT Premier League']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), true, league);
    assert.equal(clientCards(rows).includes('TEST09'), true, league);
  }
});

test('round67 canonical exempt keys filler', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    bookie_odds: 1.8, league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'TEST09', code: 'TEST09', legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12({ slips: rows }).slips
    .map((r) => r.code);
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const extra of [{ generation_id: 'signal only' },
      { meta: { 'signal only': 1 } },
      { shortfall_reason: 'viber only', shortfallReason: 'viber only' }]) {
    const rows = [row(), { ...slot12, ...extra }];
    assert.equal(served(rows).includes('TEST09'), false);
    assert.equal(clientCards(rows).includes('TEST09'), false);
  }
  const team = [row({ legs: [leg(
    { fixture: 'Team 01 v Team 02' })] })];
  assert.equal(served(team).includes('TEST09'), false);
  assert.equal(clientCards(team).includes('TEST09'), false);
  for (const league of ['Bundesliga United', 'Group League',
      'Chat League']) {
    const rows = [row({ legs: [leg({ league })] })];
    assert.equal(served(rows).includes('TEST09'), false, league);
    assert.equal(clientCards(rows).includes('TEST09'), false, league);
  }
  assert.equal(served([row(), slot12]).includes('TEST09'), true);
});
