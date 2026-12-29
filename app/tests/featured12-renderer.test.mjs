// Featured 12 renderer tests. The served featured surface is
// rebuilt from an allowlist: forged codes and links are stripped,
// Feeling Lucky stays WhatsApp only with no code or legs, free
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
  '../public-app/prepared-heads-frontend-caller.mjs';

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
      booking_code: 'LUCKY1',
      legs: [{ fixture: 'E v F', market: 'Over', bookie_odds: 2 }] },
    { key: 'not_a_featured_key', status: 'BOOKED',
      booking_code: 'ZZZ999', legs: [] },
  ],
  rejected_audit_log: [{ detail: 'must not serve' }],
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
  assert.equal(JSON.stringify(featured).includes('ZZZ999'), false);
  const double = featured.slips.find((x) => x.key === 'double_pick');
  assert.equal(double.code, null);
  assert.equal(double.loadUrl, null);
  assert.equal(double.status, 'EMPTY');
  assert.deepEqual(double.legs, []);
  assert.match(double.shortfallReason, /code was invalid/);
  const lucky = featured.slips.at(-1);
  assert.equal(lucky.status, 'whatsapp_only');
  assert.equal(lucky.code, null);
  assert.deepEqual(lucky.legs, []);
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
  assert.ok(html.indexOf('id="featured12"') >= 0);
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
