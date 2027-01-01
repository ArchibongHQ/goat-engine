// Featured 12 renderer tests. The served featured surface is
// rebuilt from an allowlist: forged codes and links are stripped,
// Feeling Lucky is WhatsApp only, never a board row, slot 12 is
// Signed Final 4 whose actual code serves when booked, with
// namespace identity on every row. Honest club and league names
// serve; refusal binds to identity, code and link claims, free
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
  generation_id: 'g1', reload_records: [{ category: 'featured12_single_pick', code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1' }] }],
  slips: [
    { key: 'single_pick', row_id: 'featured12_single_pick', section: 'featured12', slot: 1, source_key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123', booking_reload_exact: true,
      sportybet_link: 'https://evil.example/ABC123',
      combined_odds: 1.9, presentation_html: '<script>x</script>',
      legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes',
        specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:1' }] },
    { key: 'double_pick', row_id: 'featured12_double_pick', section: 'featured12', slot: 4, source_key: 'double_pick', status: 'BOOKED', booking_code: 'bad!',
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
  // One registry identity per row, derived downstream: row_id,
  // section, slot and source_key all name the same registry row.
  // Camel case aliases are not a second identity opinion, so
  // this test binds to the snake case registry fields only.
  assert.ok(featured.slips.every((x, i) =>
    x.row_id === `featured12_${x.key}`
      && x.section === 'featured12' && x.source_key === x.key
      && x.slot === i + 1));
  // Slot 12 is Signed Final 4. This raw board carries no Signed
  // Final 4 row, only a hostile Feeling Lucky row, so slot 12
  // is a named exception with no code and no link. The
  // placeholder identity does not survive as a served row.
  const slot12 = featured.slips.at(-1);
  assert.equal(slot12.key, 'signed_final_4');
  assert.equal(slot12.row_id, 'featured12_signed_final_4');
  assert.equal(slot12.section, 'featured12');
  assert.equal(slot12.slot, 12);
  assert.equal(slot12.source_key, 'signed_final_4');
  assert.equal(slot12.status, 'NAMED_EXCEPTION');
  assert.equal(slot12.code, null);
  assert.equal(slot12.loadUrl, null);
  assert.deepEqual(slot12.legs, []);
  assert.equal(JSON.stringify(featured).includes('TEST01'), false);
  assert.equal(JSON.stringify(featured).includes('feeling_lucky'),
    false);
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
  assert.match(js, /feeling lucky whatsapp/);
});

test('empty, unavailable and invalid-code rows serve no legs', () => {
  const leg = { fixture: 'A v B', market: 'Over', outcome: 'Yes',
    bookie_odds: 1.9 };
  const featured = cleanFeatured12({ generation_id: 'g1', reload_records: [{ category: 'featured12_consensus_8', code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: [0,1,2,3,4].map((i) => ({ fixture: 'A' + i + ' v B' + i, market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:' + i })) }], slips: [
    { key: 'single_pick', row_id: 'featured12_single_pick', section: 'featured12', slot: 1, source_key: 'single_pick', status: 'EMPTY', combined_odds: 1.9,
      shortfall_reason: 'No strict value today', legs: [leg] },
    { key: 'double_pick', row_id: 'featured12_double_pick', section: 'featured12', slot: 4, source_key: 'double_pick', status: 'BOOKED', booking_code: 'bad!',
      combined_odds: 1.8, legs: [leg] },
    { key: 'steady_5', row_id: 'featured12_steady_5', section: 'featured12', slot: 5, source_key: 'steady_5', status: 'UNAVAILABLE', combined_odds: 2.1,
      shortfall_reason: 'Not publicly available', legs: [leg] },
    { key: 'consensus_8', row_id: 'featured12_consensus_8', section: 'featured12', slot: 6, source_key: 'consensus_8', name: 'Consensus 8', status: 'SHORT_SHIPPED',
      booking_code: 'ABC123', booking_reload_exact: true, combined_odds: 2.4,
      shortfall_reason: 'Only 5 strict legs', legs: [0,1,2,3,4].map((i) => ({ fixture: 'A' + i + ' v B' + i,
        market: 'Over', outcome: 'Yes', specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:' + i })) },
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
  assert.equal(byKey.consensus_8.legs.length, 5);
  assert.equal(byKey.consensus_8.combinedOdds, 2.4);
});

test('shortfall reason survives the paid boardForTier re-clean', () => {
  const board = { status: 'published', date: '2026-12-29',
    source: 'test', slips: [], fixtures: [],
    counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 },
    featured12: cleanFeatured12({ generation_id: 'g1', reload_records: [{ category: 'featured12_consensus_8', code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: [0,1,2,3,4].map((i) => ({ fixture: 'A' + i + ' v B' + i, market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:' + i })) }], slips: [
      { key: 'single_pick', row_id: 'featured12_single_pick', section: 'featured12', slot: 1, source_key: 'single_pick', status: 'EMPTY',
        shortfall_reason: 'No strict value today', legs: [] },
      { key: 'consensus_8', row_id: 'featured12_consensus_8', section: 'featured12', slot: 6, source_key: 'consensus_8', name: 'Consensus 8', status: 'SHORT_SHIPPED',
        booking_code: 'ABC123', booking_reload_exact: true, combined_odds: 2.4,
        shortfall_reason: 'Only 5 strict legs',
        legs: [0,1,2,3,4].map((i) => ({ fixture: 'A' + i + ' v B' + i,
        market: 'Over', outcome: 'Yes', specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:' + i })) },
    ] }) };
  const paid = boardForTier(board, 'jjc');
  const byKey = Object.fromEntries(
    paid.featured12.slips.map((x) => [x.key, x]));
  assert.equal(byKey.single_pick.shortfallReason,
    'No strict value today');
  assert.equal(byKey.consensus_8.shortfallReason,
    'Only 5 strict legs');
  assert.equal(byKey.consensus_8.code, 'ABC123');
  assert.equal(byKey.consensus_8.legs.length, 5);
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

test('primary state and alias survive the served allowlist', () => {
  const legs = [0, 1, 2, 3].map((i) => ({
    fixture: 'A' + i + ' v B' + i, market: 'Over', outcome: 'Yes', specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:' + i }));
  const featured = cleanFeatured12({ generation_id: 'g1', reload_records: ['featured12_steady_5','featured12_goal_rush','featured12_single_pick'].map((category) => ({ category, code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: [0,1,2,3].map((i) => ({ fixture: 'A' + i + ' v B' + i, market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:' + i })) })), slips: [
    { key: 'steady_5', row_id: 'featured12_steady_5',
      section: 'featured12', slot: 5, source_key: 'steady_5',
      name: 'Steady 5', status: 'BOOKED', booking_code: 'ABC123', booking_reload_exact: true,
      legs },
    { key: 'goal_rush', row_id: 'featured12_goal_rush',
      section: 'featured12', slot: 8, source_key: 'goal_rush',
      name: 'Goal Rush', status: 'BOOKED', booking_code: 'ABC123', booking_reload_exact: true,
      primary_state: 'alias', alias_of: 'featured12_steady_5',
      legs },
  ] });
  const row = featured.slips[7];
  assert.equal(row.primary_state, 'alias');
  assert.equal(row.alias_of, 'featured12_steady_5');
  assert.equal(featured.slips[0].primary_state, 'lawful_empty');
});

test('duplicate, wrong slot and mismatched identity refuse by name', () => {
  const claim = { key: 'single_pick', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    booking_code: 'ABC123', booking_reload_exact: true,
    legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:1' }] };
  const dup = cleanFeatured12({ slips: [claim,
    { ...claim, status: 'EMPTY', booking_code: null, legs: [] }] });
  assert.equal(dup.slips[0].status, 'NAMED_EXCEPTION');
  assert.equal(dup.slips[0].primary_state, 'named_exception');
  assert.equal(dup.slips[0].shortfallReason,
    'DUPLICATE_ROW_ID_REFUSED');
  assert.equal(dup.slips[0].code, null);
  const wrongSlot = cleanFeatured12({ slips: [{ ...claim, slot: 99 }] });
  assert.equal(wrongSlot.slips[0].shortfallReason,
    'ROW_IDENTITY_MISMATCH_REFUSED');
  const wrongName = cleanFeatured12({ slips: [
    { ...claim, name: 'Lottery Ticket (Priority)' }] });
  assert.equal(wrongName.slips[0].code, null);
  const bare = cleanFeatured12({ slips: [
    { key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123', booking_reload_exact: true,
      legs: claim.legs }] });
  assert.equal(bare.slips[0].code, null);
  assert.equal(bare.slips[0].primary_state, 'named_exception');
});

test('alias pointer must name earlier row with same code', () => {
  const legsFor = (n) => [0, 1, 2, 3].slice(0, n).map((i) => ({
    fixture: 'A' + i + ' v B' + i, market: 'Over', outcome: 'Yes', specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:' + i }));
  const claim = (key, slot, name, n, extra = {}) => ({
    key, row_id: 'featured12_' + key, section: 'featured12', slot,
    source_key: key, name, status: 'BOOKED', booking_code: 'ABC123', booking_reload_exact: true,
    legs: legsFor(n), ...extra });
  const mutual = cleanFeatured12({ generation_id: 'g1', reload_records: ['featured12_steady_5','featured12_goal_rush','featured12_single_pick'].map((category) => ({ category, code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: [0,1,2,3].map((i) => ({ fixture: 'A' + i + ' v B' + i, market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:' + i })) })), slips: [
    claim('steady_5', 5, 'Steady 5', 4,
      { alias_of: 'featured12_goal_rush' }),
    claim('goal_rush', 8, 'Goal Rush', 4,
      { alias_of: 'featured12_steady_5' }),
  ] });
  assert.equal(mutual.slips[4].primary_state, 'named_exception');
  assert.equal(mutual.slips[4].shortfallReason,
    'ALIAS_TARGET_REFUSED');
  assert.equal(mutual.slips[7].primary_state, 'named_exception');
  const lawful = cleanFeatured12({ generation_id: 'g1', reload_records: ['featured12_steady_5','featured12_goal_rush','featured12_single_pick'].map((category) => ({ category, code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: [0,1,2,3].map((i) => ({ fixture: 'A' + i + ' v B' + i, market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:' + i })) })), slips: [
    claim('steady_5', 5, 'Steady 5', 4),
    claim('goal_rush', 8, 'Goal Rush', 4,
      { alias_of: 'featured12_steady_5' }),
  ] });
  assert.equal(lawful.slips[7].primary_state, 'alias');
  const diffLegs = cleanFeatured12({ generation_id: 'g1', reload_records: [{ category: 'featured12_steady_5', code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: legsFor(4) }, { category: 'featured12_goal_rush', code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: legsFor(4).map((leg) => ({ ...leg, fixture: leg.fixture + 'x' })) }], slips: [
    claim('steady_5', 5, 'Steady 5', 4),
    claim('goal_rush', 8, 'Goal Rush', 4,
      { alias_of: 'featured12_steady_5',
        legs: legsFor(4).map((leg) => ({
          ...leg, fixture: leg.fixture + 'x' })) }),
  ] });
  assert.equal(diffLegs.slips[7].primary_state, 'named_exception');
  assert.equal(diffLegs.slips[7].code, null);
  const circular = claim('single_pick', 1, 'Single Pick (Anchor)', 1);
  circular.self = circular;
  const dup = cleanFeatured12({ slips: [circular,
    claim('single_pick', 1, 'Single Pick (Anchor)', 1)] });
  assert.equal(dup.slips[0].primary_state, 'named_exception');
});

test('round 14 cleaner serves honest fixture name, refuses incomplete leg', () => {
  const claim = (fixture, eventId) => cleanFeatured12({
    generation_id: 'g1',
    reload_records: [{
      category: 'featured12_single_pick', code: 'ABC123',
      generationId: 'g1', reload_exact: true,
      legs: [{ fixture, market: 'Over', outcome: 'Yes',
        specifier: '1.5', event_id: eventId }],
    }],
    slips: [{
      key: 'single_pick', row_id: 'featured12_single_pick',
      section: 'featured12', slot: 1, source_key: 'single_pick',
      name: 'Single Pick (Anchor)', status: 'BOOKED',
      booking_code: 'ABC123', booking_reload_exact: true,
      legs: [{ fixture, market: 'Over', outcome: 'Yes',
        specifier: '1.5', bookie_odds: 1.9, event_id: eventId }],
    }],
  });
  // Reason for the changed assertion: refusal binds to a
  // Feeling Lucky identity claim, never to fixture spelling.
  // An honest fixture name whose reload record proves the same
  // leg serves, exactly as honest league names serve below.
  // Feeling Lucky identity refusal is kept in the round 16
  // category test and the structural identity tests below.
  assert.equal(claim('Feeling Lucky v B', 'sr:match:1').slips[0].code,
    'ABC123');
  assert.equal(claim('A v B', '').slips[0].code, null);
  const lawful = claim('A v B', 'sr:match:1');
  assert.equal(lawful.slips[0].code, 'ABC123');
  assert.equal(lawful.reload_records[0].generation_id, 'g1');
  assert.equal(lawful.reload_records[0].booking_reload_exact, true);
});

test('round 16 served records and specifier fence', () => {
  const featured = cleanFeatured12({
    generation_id: 'g1',
    reload_records: [{
      category: 'feeling_lucky', code: 'TEST09',
      generation_id: 'other', booking_reload_exact: true,
      legs: [{ fixture: 'Feeling Lucky v B', market: 'Over',
        outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:9' }],
    }],
    slips: [],
  });
  assert.deepEqual(featured.reload_records, []);
  assert.equal(featured.slips.at(-1).key, 'signed_final_4');
  assert.equal(featured.slips.at(-1).code, null);
  assert.equal(featured.slips.at(-1).loadUrl, null);
  const noSpecifier = cleanFeatured12({
    generation_id: 'g1',
    reload_records: [{
      category: 'featured12_single_pick', code: 'ABC123',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes',
        event_id: 'sr:match:1' }],
    }],
    slips: [{
      key: 'single_pick', row_id: 'featured12_single_pick',
      section: 'featured12', slot: 1, source_key: 'single_pick',
      name: 'Single Pick (Anchor)', status: 'BOOKED',
      booking_code: 'ABC123', booking_reload_exact: true,
      legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes',
        bookie_odds: 1.9, event_id: 'sr:match:1' }],
    }],
  });
  assert.equal(noSpecifier.slips[0].code, null);
  assert.deepEqual(noSpecifier.reload_records, []);
});

test('round 36 served leg text binds to reload identity, not shape', () => {
  const claim = (fixture, recordFixture = fixture) => cleanFeatured12({
    generation_id: 'g1',
    reload_records: [{
      category: 'featured12_single_pick', code: 'ABC123',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [{ fixture: recordFixture, market: 'Over', outcome: 'Yes',
        specifier: '1.5', event_id: 'sr:match:1' }],
    }],
    slips: [{
      key: 'single_pick', row_id: 'featured12_single_pick',
      section: 'featured12', slot: 1, source_key: 'single_pick',
      name: 'Single Pick (Anchor)', status: 'BOOKED',
      booking_code: 'ABC123', booking_reload_exact: true,
      legs: [{ fixture, market: 'Over', outcome: 'Yes',
        specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:1' }],
    }],
  }).slips[0].code;
  assert.equal(claim('BAYERN v DORTMUND'), 'ABC123');
  assert.equal(claim('GOLDEN Arrows v CASTLE'), 'ABC123');
  assert.equal(claim('MONACO v LYON'), 'ABC123');
  // Fixture text the reload record does not prove serves no code,
  // and a single-token fixture is not a fixture identity.
  assert.equal(claim('BAN v ANA', 'A v B'), null);
  assert.equal(claim('TEST09'), null);
});

// Test-change-reason: coordinator structural convergence
// decision 1 Jan 2027, reversible by Peter exact words, never
// Peter approval. Lexical round tests that refused honest free
// text by spelling are removed because that is no longer the
// contract. Identity, code, link, duplicate, basket, hostile
// shape and allowlist tests remain. Slot 12 in these tests is
// Signed Final 4; a placeholder or bare slot 12 claim carrying
// a code or link is a forged claim and still refuses, because
// it carries no Signed Final 4 identity.

// Reload proof for otherwise lawful rows, so a refusal below
// can only be caused by the claim under test, never by missing
// proof. Records are derived from the row identity and legs.
const reloadRecordsFor = (slips) => {
  const seen = new Set();
  const records = [];
  for (const slip of slips) {
    const code = slip?.booking_code ?? slip?.code;
    if (!slip?.row_id || !code || !Array.isArray(slip.legs)
      || !slip.legs.length) continue;
    const record = { category: slip.row_id, code,
      generation_id: 'g1', booking_reload_exact: true,
      legs: slip.legs.map((leg) => ({ fixture: leg.fixture,
        market: leg.market, outcome: leg.outcome,
        specifier: leg.specifier, event_id: leg.event_id })) };
    const key = JSON.stringify(record);
    if (!seen.has(key)) { seen.add(key); records.push(record); }
  }
  return records;
};
const withReloadProof = (slips) => ({ generation_id: 'g1',
  reload_records: reloadRecordsFor(slips), slips });

test('identity conflict and smuggled text serve no code', () => {
  const featured = cleanFeatured12(withReloadProof([
    // Otherwise lawful Steady 5 row: only the Feeling Lucky
    // identity claim can refuse it.
    { key: 'steady_5', row_id: 'featured12_steady_5',
      section: 'featured12', slot: 5, source_key: 'steady_5',
      name: 'Feeling Lucky (WhatsApp)',
      sourceKey: 'feeling_lucky_whatsapp', status: 'BOOKED',
      booking_code: 'ABC123', booking_reload_exact: true,
      combined_odds: 5,
      legs: [0, 1, 2, 3].map((i) => ({ fixture: 'A' + i + ' v B' + i,
        market: 'Over', outcome: 'Yes', specifier: '1.5',
        bookie_odds: 1.9, event_id: 'sr:match:' + i })) },
    { key: 'single_pick', row_id: 'featured12_single_pick',
      section: 'featured12', slot: 1, source_key: 'single_pick',
      name: 'Single Pick (Anchor)', status: 'EMPTY',
      shortfall_reason: 'Feeling Lucky ABC123 https://sportybet.example/ABC123',
      legs: [] },
  ]));
  const steady = featured.slips.find((x) => x.key === 'steady_5');
  assert.equal(steady.code, null);
  assert.equal(steady.loadUrl, null);
  assert.deepEqual(steady.legs, []);
  assert.equal(JSON.stringify(featured.slips).includes('ABC123'),
    false);
  assert.equal(JSON.stringify(featured.slips)
    .includes('sportybet.example'), false);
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
  return fn(withReloadProof(slips));
}
const honestLeg = { fixture: 'Bolton v Oxford', market: 'Over',
  outcome: 'Yes', specifier: '1.5', odds: 1.9, bookie_odds: 1.9,
  event_id: 'sr:match:1' };
const honestLegs = [0, 1, 2, 3].map((i) => ({ ...honestLeg,
  fixture: 'Bolton' + i + ' v Oxford' + i,
  event_id: 'sr:match:' + (i + 1) }));
// Otherwise lawful Steady 5 row, so client dedupe and caps are
// proved on a row that really renders its code.
const bookedRow = (patch = {}) => ({ key: 'steady_5',
  row_id: 'featured12_steady_5', section: 'featured12', slot: 5,
  source_key: 'steady_5', name: 'Steady 5', status: 'BOOKED',
  code: 'ABC123', booking_reload_exact: true,
  primary_state: 'bookable', legs: honestLegs, ...patch });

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

test('client caps rows and legs', () => {
  const many = Array.from({ length: 5000 }, (_, i) => (
    { key: 'unknown_' + i, status: 'BOOKED', code: 'ABC123' }));
  assert.ok(clientCards(many).length < 20000);
  const legs = Array.from({ length: 5000 }, () => honestLeg);
  const html = clientCards([bookedRow({ legs })]);
  assert.ok((html.match(/<li>/g) || []).length <= 50);
});

test('structural convergence free text serves identity code link refuse', () => {
  // Coordinator decision 1 Jan 2027, reversible by Peter exact
  // words, never Peter approval: refusal binds to row identity,
  // actual code or link presence, allowlisted construction.
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over', outcome: 'Yes', specifier: '1.5',
    bookie_odds: 1.8, event_id: 'sr:match:1',
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', booking_code: 'TEST09',
    booking_reload_exact: true, legs: [leg()], ...over });
  const served = (r) => cleanFeatured12(withReloadProof([r]))
    .slips[0];
  for (const league of ['GroupLeague', 'ChatLeague',
    'BundesligaUnited', 'League Group', 'Kickoff 9:05pm League',
    'Feeling Lucky League', 'WhatsApp League']) {
    assert.equal(served(row({ legs: [leg({ league })] })).code,
      'TEST09', league);
  }
  for (const generation_id of ['signalonly', 'signal_only',
    'telegramchannel', 'feeling lucky', 'whatsapp only']) {
    assert.equal(served(row({ generation_id })).code, 'TEST09',
      generation_id);
  }
  const reason = served(row({ status: 'EMPTY', booking_code: null,
    legs: [], shortfall_reason: 't.me only slot no 12 whatsapp only' }));
  assert.match(reason.shortfallReason, /t\.me only/);
  assert.equal(served(row({ legs: [leg({
    fixture: 'BAN v ANA', market: 'Feeling Lucky Market' })] })).code,
    'TEST09');
  for (const over of [{ key: 'feeling_lucky' },
    { source_key: 'feeling_lucky' },
    { row_id: 'featured12_feeling_lucky' },
    { name: 'Feeling Lucky' }, { slot: 12 },
    { section: 'whatsapp' },
    { shareCode: 'TEST99' }]) {
    const out = served(row(over));
    assert.equal(out.code, null, JSON.stringify(over));
    assert.equal(JSON.stringify(out).includes('TEST99'), false);
  }
  const forgedLink = served(row({ sportybet_link:
    'https://www.sportybet.com/ng/?shareCode=TEST99' }));
  assert.equal(forgedLink.code, 'TEST09');
  assert.match(forgedLink.loadUrl, /shareCode=TEST09/);
  assert.equal(JSON.stringify(forgedLink).includes('TEST99'), false);
  const nested = served(row({ nested: { booking_code: 'TEST99' } }));
  assert.equal(nested.code, 'TEST09');
  assert.equal(JSON.stringify(nested).includes('TEST99'), false);
  // Client surface, same structural contract.
  const clientRow = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', code: 'TEST09',
    booking_reload_exact: true, primary_state: 'bookable',
    generation_id: 'signalonly',
    legs: [{ fixture: 'BAN v ANA', market: 'Feeling Lucky Market',
      outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1',
      league: 'GroupLeague', odds: 1.8, bookie_odds: 1.8 }],
    ...over });
  assert.match(clientCards([clientRow()]), /TEST09/);
  assert.doesNotMatch(clientCards([clientRow({
    name: 'Feeling Lucky' })]), /TEST09/);
  assert.doesNotMatch(clientCards([clientRow({
    shareCode: 'TEST99' })]), /TEST09|TEST99/);
  const clientLink = clientCards([clientRow({ sportybet_link:
    'https://www.sportybet.com/ng/?shareCode=TEST99' })]);
  assert.match(clientLink, /TEST09/);
  assert.doesNotMatch(clientLink, /TEST99/);
});

test('structural rereview identity code link parity', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over', outcome: 'Yes', specifier: '1.5',
    bookie_odds: 1.8, event_id: 'sr:match:1', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', booking_code: 'TEST09',
    booking_reload_exact: true, legs: [leg()], ...over });
  const served = (rows) => cleanFeatured12(withReloadProof(rows));
  assert.equal(served([row()]).slips[0].code, 'TEST09');
  for (const over of [{ key: 'SINGLE_PICK' },
    { key: 'featured12_single_pick' },
    { bookingCode: 'TEST99' }]) {
    const out = served([row(over)]).slips[0];
    assert.equal(out.code, null, JSON.stringify(over));
    assert.equal(JSON.stringify(out).includes('TEST99'), false);
  }
  const basket = served([row({ key: 'singles_basket',
    name: 'Singles Basket', slot: 2,
    source_key: 'singles_basket',
    row_id: 'featured12_singles_basket',
    type: 'individual_codes',
    booking_codes: ['TEST09', 'TEST99'],
    legs: [leg(), leg({ fixture: 'TEST99 v Chelsea' })] })])
    .slips.find((x) => x.key === 'singles_basket');
  // A refused basket serves no bookingCodes field at all, so
  // the invariant reads the actual served fields: TEST99 is
  // absent, no code serves, and served basket codes (absent
  // when refused) never exceed the cleaned legs served.
  assert.equal(JSON.stringify(basket).includes('TEST99'), false);
  assert.equal(basket.code, null);
  assert.ok((basket.bookingCodes ?? []).length
    <= basket.legs.length);
  assert.equal(basket.legsCount, basket.legs.length);
  // Forged placeholder claim, never a served identity: a code
  // or link under it refuses the whole board, because slot 12
  // serves only under Signed Final 4 identity.
  const slot12 = (over) => row({
    key: 'slot12_pending_category', name: 'Featured Slot 12',
    slot: 12, source_key: 'slot12_pending_category',
    row_id: 'featured12_slot12_pending_category',
    type: 'named_exception', status: 'EMPTY',
    booking_code: null, legs: [], ...over });
  for (const over of [{ shareCode: 'TEST99' },
    { sportybet_link:
      'https://www.sportybet.com/ng/?shareCode=TEST99' },
    { bookingCode: 'TEST99' },
    { booking_codes: ['TEST99'] }]) {
    const out = served([row(), slot12(over)]);
    assert.equal(out.slips[0].code, null, JSON.stringify(over));
    assert.equal(JSON.stringify(out).includes('TEST99'), false);
  }
  const clientRow = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', code: 'TEST09',
    booking_reload_exact: true, primary_state: 'bookable',
    legs: [{ fixture: 'Arsenal v Chelsea', market: 'Over',
      outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1',
      odds: 1.8, bookie_odds: 1.8 }], ...over });
  assert.doesNotMatch(clientCards([clientRow({
    bookingCode: 'TEST99' })]), /TEST09|TEST99/);
  const clientSlot12 = clientRow({
    key: 'slot12_pending_category', name: 'Featured Slot 12',
    slot: 12, source_key: 'slot12_pending_category',
    row_id: 'featured12_slot12_pending_category',
    type: 'named_exception', status: 'EMPTY', code: null,
    legs: [], shareCode: 'TEST99' });
  assert.doesNotMatch(
    clientCards([clientRow(), clientSlot12]), /TEST09|TEST99/);
});

test('structural rereview2 confusable and alias parity', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over', outcome: 'Yes', specifier: '1.5',
    bookie_odds: 1.8, event_id: 'sr:match:1', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', booking_code: 'TEST09',
    code: 'TEST09', booking_reload_exact: true,
    primary_state: 'bookable', legs: [leg()], ...over });
  for (const fixture of ['\u0422\u0415ST99 v Chelsea',
    '\uff34\uff25\uff33\uff34\uff19\uff19 v Chelsea']) {
    const out = cleanFeatured12(withReloadProof([row({
      legs: [leg({ fixture })] })])).slips[0];
    assert.equal(out.code, null, fixture);
    assert.equal(JSON.stringify(out).includes(fixture), false);
    const client = clientCards([row({
      legs: [{ fixture, market: 'Over', outcome: 'Yes',
        specifier: '1.5', event_id: 'sr:match:1', odds: 1.8,
        bookie_odds: 1.8 }] })]);
    assert.doesNotMatch(client, /TEST09/);
    assert.equal(client.includes(fixture), false);
  }
  // Forged placeholder claim with a code, never served.
  const slot12 = { category: 'slot12_pending_category',
    status: 'NAMED_EXCEPTION', shareCode: 'TEST99' };
  assert.equal(cleanFeatured12(withReloadProof([row(), slot12])).slips[0].code, null);
  assert.doesNotMatch(clientCards([row(), slot12]),
  /TEST09|TEST99/);
  assert.equal(cleanFeatured12(withReloadProof([row()]))
    .slips[0].code, 'TEST09');
});

test('structural rereview3 invisible fold and slot claim', () => {
  const leg = (fixture) => ({ fixture, market: 'Over',
    outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1',
    bookie_odds: 1.8, odds: 1.8 });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', booking_code: 'TEST09',
    code: 'TEST09', booking_reload_exact: true,
    primary_state: 'bookable',
    legs: [leg('Arsenal v Chelsea')], ...over });
  for (const fixture of ['TEST\u200b99 v Chelsea',
    'TEST\u00ad99 v Chelsea', 'TE\u0301ST99 v Chelsea',
    '\u1d1b\u1d07\ua731\u1d1b99 v Chelsea',
    'TEST\u0669\u0669 v Chelsea']) {
    const out = cleanFeatured12(withReloadProof([row({
      legs: [leg(fixture)] })])).slips[0];
    assert.equal(out.code, null, fixture);
    const client = clientCards([row({ legs: [leg(fixture)] })]);
    assert.doesNotMatch(client, /TEST09/, fixture);
    assert.equal(client.includes(fixture), false, fixture);
  }
  // Bare slot 12 claim with a code and no Signed Final 4
  // identity: forged, refuses.
  const slot12 = { slot: 12, status: 'NAMED_EXCEPTION',
    shareCode: 'TEST99' };
  assert.equal(cleanFeatured12(withReloadProof([row(), slot12])).slips[0].code, null);
  assert.doesNotMatch(clientCards([row(), slot12]),
    /TEST09|TEST99/);
  assert.equal(cleanFeatured12(withReloadProof([row()]))
    .slips[0].code, 'TEST09');
  assert.match(clientCards([row()]), /TEST09/);
});

test('structural rereview4 fold and slot claim parity', () => {
  const leg = (fixture) => ({ fixture, market: 'Over',
    outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1',
    bookie_odds: 1.8, odds: 1.8 });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', booking_code: 'TEST09',
    code: 'TEST09', booking_reload_exact: true,
    primary_state: 'bookable',
    legs: [leg('Arsenal v Chelsea')], ...over });
  for (const fixture of ['TEST\ufe0f99 v Chelsea',
    'TEST\u202e99 v Chelsea', 'TEST\u{e0061}99 v Chelsea',
    'TEST\u316499 v Chelsea',
    '\u{1f1f9}\u{1f1ea}\u{1f1f8}\u{1f1f9}99 v Chelsea',
    'A\u0299C123 v Chelsea']) {
    const out = cleanFeatured12(withReloadProof([row({
      legs: [leg(fixture)] })])).slips[0];
    assert.equal(out.code, null, fixture);
    const client = clientCards([row({ legs: [leg(fixture)] })]);
    assert.doesNotMatch(client, /TEST09/, fixture);
    assert.equal(client.includes(fixture), false, fixture);
  }
  for (const claim of [{ category: 'Featured Slot 12' },
    { source_key: 'featured_slot_12' },
    { slug: 'Featured-Slot-12' },
    { name: 'featured slot 12' }, { slot: '12' }]) {
    // Slot 12 claim by name or slot alone, with a code and no
    // Signed Final 4 identity: forged, refuses.
    const slot12 = { ...claim, status: 'NAMED_EXCEPTION',
      shareCode: 'TEST99' };
    assert.equal(cleanFeatured12(withReloadProof([row(), slot12]))
      .slips[0].code, null, JSON.stringify(claim));
    assert.doesNotMatch(clientCards([row(), slot12]),
      /TEST09|TEST99/, JSON.stringify(claim));
  }
  assert.equal(cleanFeatured12(withReloadProof([row()]))
    .slips[0].code, 'TEST09');
  assert.match(clientCards([row()]), /TEST09/);
});

test('signed final 4 actual code serves, feeling claim refused', () => {
  const legs = [0, 1, 2].map((i) => ({ fixture: 'A' + i + ' v B' + i,
    market: 'Over', outcome: 'Yes', specifier: '1.5',
    bookie_odds: 1.9, odds: 1.9, event_id: 'sr:match:' + (i + 1) }));
  const signed = { key: 'signed_final_4',
    row_id: 'featured12_signed_final_4', section: 'featured12',
    slot: 12, source_key: 'signed_final_4', name: 'Signed Final 4',
    type: 'accumulator', status: 'BOOKED', booking_code: 'TEST12',
    code: 'TEST12', booking_reload_exact: true,
    primary_state: 'bookable', legs };
  const feeling = { key: 'feeling_lucky_whatsapp', slot: 12,
    name: 'Feeling Lucky', status: 'BOOKED',
    booking_code: 'TEST99', shareCode: 'TEST99',
    sportybet_link: 'https://www.sportybet.com/ng/?shareCode=TEST99',
    legs };
  // Half one: Signed Final 4 alone, with its actual code and
  // reload proof, serves that code and the rebuilt link.
  const featured = cleanFeatured12(withReloadProof([signed]));
  const slot12 = featured.slips.at(-1);
  assert.equal(slot12.key, 'signed_final_4');
  assert.equal(slot12.name, 'Signed Final 4');
  assert.equal(slot12.code, 'TEST12');
  assert.match(slot12.loadUrl, /shareCode=TEST12/);
  assert.equal(JSON.stringify(featured.slips).includes('TEST99'),
    false);
  assert.equal(JSON.stringify(featured.slips)
    .includes('feeling_lucky'), false);
  assert.match(clientCards([signed]), /TEST12/);
  assert.doesNotMatch(clientCards([signed]), /TEST99/);
  // Half two: a Feeling Lucky identity claim at slot 12 beside
  // it refuses the whole board on the JS surfaces, the Signed
  // Final 4 code included. This refusal is never weakened to
  // let the lawful row serve beside a forged claim.
  const refused = cleanFeatured12(
    withReloadProof([signed, feeling]));
  assert.equal(refused.slips.at(-1).key, 'signed_final_4');
  assert.equal(refused.slips.at(-1).code, null);
  assert.ok(refused.slips.every((x) => x.code === null));
  assert.equal(JSON.stringify(refused.slips).includes('TEST12'),
    false);
  assert.equal(JSON.stringify(refused.slips).includes('TEST99'),
    false);
  assert.equal(JSON.stringify(refused.slips)
    .includes('feeling_lucky'), false);
  assert.doesNotMatch(clientCards([signed, feeling]),
    /TEST12|TEST99/);
});
