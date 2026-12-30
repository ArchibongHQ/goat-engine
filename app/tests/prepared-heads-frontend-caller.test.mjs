// Frontend prepared-heads caller tests. The board is built by the
// real loader from a temporary run folder dated today in Nigerian
// time. Adopted 51 identity and unavailable verbatim prove from
// that board. Featured 12 first proves from the subscriber
// renderer container order and app.js renderer. Mobile motion
// stays missing by name today: no device proof artefact producer
// exists yet, and this caller must not invent one. No merge,
// deploy, payment or real account.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard } from '../public-app/board-feed.mjs';
import { BOARD_51_DEFS } from '../board-product/src/index.js';
import {
  ADOPTED_51_CATEGORIES, preparedHeadsFromSources,
} from '../public-app/prepared-heads.mjs';
import {
  adoptedRendererBound, featuredRendererBound, frontendPreparedHeads,
  observeFrontendSource, parseRenderedSections,
} from '../public-app/prepared-heads-frontend-caller.mjs';

const lagosToday = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

function loadedBoard(date) {
  const dir = mkdtempSync(join(tmpdir(), 'prepared-heads-frontend-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date, generation_id: 'gen-frontend-test',
    generated_at_utc: new Date().toISOString(),
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', status: 'booked', legs: 2, combined_odds: 2.4 },
      { category: 'three_odds', display_name: '3 odds', code: 'TEST03', status: 'booked', legs: 3, combined_odds: 3.1 },
    ],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date,
    verdicts: [
      // No rationale: the explanation must name story as not
      // publicly available, never fill it.
      { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05 },
    ],
  }));
  return loadBoard({ dir });
}

test('unavailable proves, renderer and mobile named missing', () => {
  const nowMs = Date.now();
  const board = loadedBoard(lagosToday(nowMs));
  assert.equal(board.status, 'published');
  const result = frontendPreparedHeads({
    board,
    expectedBoard: {
      board_date: board.date, source_id: board.source,
      generation_id: board.generationId,
    },
    nowMs,
  });
  // Named limit, 30 Dec 2026: the real subscriber bundle is
  // above the hand collector analysis bound, so featured and
  // adopted renderer proof stays missing by name until the
  // parser scope replacement lifts the bound. Unavailable
  // verbatim still proves from the bound board.
  assert.equal(result.evidence.adopted51_rows, false);
  assert.equal(result.evidence.unavailable_verbatim, true);
  assert.equal(result.evidence.featured12_first, false);
  assert.equal(result.checks.featured_renderer_present, false);
  assert.deepEqual(result.sections, []);
  // Honest blocker: no mobile proof artefact supplied.
  assert.equal(result.evidence.mobile_motion, false);
  assert.equal(result.mobile_binding.reason,
    'mobile_proof_artefact_missing');
  assert.deepEqual(result.frontend.missing,
    ['featured12_first', 'adopted51_rows', 'mobile_motion']);
  assert.equal(result.frontend.ready, false);
  assert.equal(result.ready, false);
  assert.equal(result.spend_allowed, false);
});

test('bound mobile artefact proves motion, stale or wrong head refuses', () => {
  const nowMs = Date.now();
  const board = loadedBoard(lagosToday(nowMs));
  const base = {
    board,
    expectedBoard: {
      board_date: board.date, source_id: board.source,
      generation_id: board.generationId,
    },
    expectedHead: 'abc1234',
    expectedMobileProducer: 'local-device-proof-producer',
    expectedMobileSource: 'local-device-proof',
    nowMs,
  };
  const proof = {
    head: 'abc1234',
    captured_at: new Date(nowMs).toISOString(),
    viewport_width: 390,
    reduced_motion_respected: true,
    motion_pause_exercised: true,
    source_id: 'local-device-proof',
    producer_id: 'local-device-proof-producer',
    record_id: 'mobile-record-1',
    artefact_sha256: 'a'.repeat(64),
  };
  const ok = frontendPreparedHeads({ ...base, mobileProof: proof });
  assert.equal(ok.evidence.mobile_motion, true);
  // Renderer proof stays missing under the analysis bound
  // named above, so the frontend surface is not ready.
  assert.deepEqual(ok.frontend.missing,
    ['featured12_first', 'adopted51_rows']);
  assert.equal(ok.frontend.ready, false);
  // Frontend ready alone never allows spend.
  assert.equal(ok.ready, false);
  assert.equal(ok.spend_allowed, false);

  const wrongHead = observeFrontendSource({
    ...base, mobileProof: { ...proof, head: 'other999' },
  });
  assert.equal(wrongHead.mobile_binding.reason,
    'mobile_proof_head_mismatch');
  assert.equal(wrongHead.checks.mobile_motion, false);

  const desktop = observeFrontendSource({
    ...base, mobileProof: { ...proof, viewport_width: 1440 },
  });
  assert.equal(desktop.mobile_binding.reason,
    'mobile_proof_viewport_invalid');
});

test('stale, withheld and mismatched boards fail closed by name', () => {
  const nowMs = Date.now();
  const stale = loadedBoard('2026-12-15');
  const staleResult = frontendPreparedHeads({
    board: stale,
    expectedBoard: {
      board_date: stale.date, source_id: stale.source,
      generation_id: stale.generationId,
    },
    nowMs,
  });
  assert.equal(staleResult.board_binding.reason, 'board_date_stale');
  assert.deepEqual(staleResult.frontend.missing, [
    'featured12_first', 'adopted51_rows', 'mobile_motion',
    'unavailable_verbatim',
  ]);

  const board = loadedBoard(lagosToday(nowMs));
  const mismatch = observeFrontendSource({
    board,
    expectedBoard: {
      board_date: board.date, source_id: 'elsewhere',
      generation_id: board.generationId,
    },
    nowMs,
  });
  assert.equal(mismatch.board_binding.reason, 'board_binding_mismatch');
  assert.equal(mismatch.checks.adopted51_rows, false);
});

test('rendered section order rule is exact', () => {
  assert.deepEqual(
    parseRenderedSections(
      '<div id="featured12"></div><div id="boardSlips"></div>'),
    ['featured12', 'adopted51']);
  assert.deepEqual(
    parseRenderedSections(
      '<div id="boardSlips"></div><div id="featured12"></div>'),
    ['adopted51', 'featured12']);
  assert.deepEqual(
    parseRenderedSections('<div id="boardSlips"></div>'),
    ['adopted51']);
  assert.deepEqual(parseRenderedSections(''), []);
});

test('hand-made empty board and future mobile proof earn nothing', () => {
  const nowMs = Date.now();
  const date = lagosToday(nowMs);
  const handMade = frontendPreparedHeads({
    board: {
      date, status: 'published', source: 'hand-made',
      generationId: 'gen-hand-made', slips: [], fixtures: [],
    },
    expectedBoard: {
      board_date: date, source_id: 'hand-made',
      generation_id: 'gen-hand-made',
    },
    expectedHead: 'abc1234',
    expectedMobileProducer: 'producer-1',
    expectedMobileSource: 'source-1',
    mobileProof: {
      head: 'abc1234', producer_id: 'producer-1',
      source_id: 'source-1', record_id: 'record-1',
      artefact_sha256: 'b'.repeat(64),
      captured_at: new Date(nowMs + 2 * 60 * 60 * 1000).toISOString(),
      viewport_width: 390, reduced_motion_respected: true,
      motion_pause_exercised: true,
    },
    nowMs,
  });
  assert.equal(handMade.checks.adopted51_rows, false);
  assert.equal(handMade.evidence.adopted51_rows, false);
  assert.equal(handMade.mobile_binding.reason, 'mobile_proof_future');
  assert.equal(handMade.evidence.mobile_motion, false);
});

test('hidden, commented or dead-string featured proof earns nothing', () => {
  assert.deepEqual(parseRenderedSections(
    '<!-- <div id="featured12"></div> -->'
    + '<div id="boardSlips"></div>'), ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div id="featured12" hidden></div>'
    + '<div id="boardSlips"></div>'), ['adopted51']);
  assert.equal(featuredRendererBound(
    "// $('featured12').innerHTML = featuredCards(b.featured12)\n"
    + "const label = 'featured12 empty';"), false);
  // The assignment itself must render the featured section with
  // the empty state, in the expression or inside the renderer
  // it calls. Fragments elsewhere in the file earn nothing.
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';"), true);
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' const slips = featured.slips;'
    + " if (!slips.length) return 'No featured slips today.';"
    + ' return slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  true);
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = '';"
    + 'const seen = b.featured12;'
    + "const label = 'No featured empty';"), false);
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = featuredCards(b.featured12);"
    + "const empty = 'No featured picks today';"), false);
  assert.equal(adoptedRendererBound(
    "$('boardSlips').innerHTML = ready ? '' : b.board51;"), false);
  // Renderer-shaped text inside a dead string literal is not a
  // renderer, for featured or adopted, in quotes, backticks or
  // a regex literal.
  assert.equal(featuredRendererBound(
    'const dead = "$(\'featured12\').innerHTML = f(b.featured12)";'
    + "const label = 'No featured empty';"), false);
  assert.equal(featuredRendererBound(
    'const dead = `$(\'featured12\').innerHTML = f(b.featured12)`;'
    + "const label = 'No featured empty';"), false);
  assert.equal(featuredRendererBound(
    "const dead = /\\$\\('featured12'\\)\\.innerHTML = f\\(b\\.featured12\\)/;"
    + "const label = 'No featured empty';"), false);
  assert.equal(adoptedRendererBound(
    'const dead = "$(\'boardSlips\').innerHTML = slipCards(b.board51)";'),
  false);
  assert.equal(adoptedRendererBound(
    "$('boardSlips').innerHTML = slipCards(b.board51);"), true);
  // A class-hidden or stylesheet-hidden featured container earns
  // no section, inline style block or app stylesheet alike.
  assert.deepEqual(parseRenderedSections(
    '<div id="featured12" class="hidden"></div>'
    + '<div id="boardSlips"></div>'), ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div id="featured12" class="card visually-hidden"></div>'
    + '<div id="boardSlips"></div>'), ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<style>#featured12{display:none}</style>'
    + '<div id="featured12"></div><div id="boardSlips"></div>'),
  ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div id="featured12" class="featured-wrap"></div>'
    + '<div id="boardSlips"></div>',
    '.featured-wrap{visibility:hidden}'), ['adopted51']);
  // A descendant rule hides the card, not the container.
  assert.deepEqual(parseRenderedSections(
    '<div id="featured12"></div><div id="boardSlips"></div>',
    '#featured12 .card{display:none}'),
  ['featured12', 'adopted51']);
  // Compound selectors naming the container anywhere in the
  // last compound hide it, element name first or not, quoted
  // attribute or not, and so do the other hiding declarations.
  for (const css of [
    'section#featured12{display:none}',
    'section.promo{display:none}',
    '[data-section=featured12]{display:none}',
    '#featured12{opacity:0}',
    '#featured12{content-visibility:hidden}',
    '#featured12{visibility:collapse}',
  ]) {
    assert.deepEqual(parseRenderedSections(
      '<section id="featured12" class="promo"'
      + ' data-section="featured12"></section>'
      + '<div id="boardSlips"></div>', css),
    ['adopted51'], css);
  }
  // A compound rule naming something else, and a partly
  // transparent container, still earn the section.
  assert.deepEqual(parseRenderedSections(
    '<section id="featured12" class="promo"></section>'
    + '<div id="boardSlips"></div>',
    'section#other{display:none}#featured12{opacity:.5}'),
  ['featured12', 'adopted51']);
  // A container hidden by an ancestor earns no section, by
  // class, stylesheet or template alike. A visible ancestor
  // still earns it.
  assert.deepEqual(parseRenderedSections(
    '<div class="hidden"><div id="featured12"></div></div>'
    + '<div id="boardSlips"></div>'), ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div class="wrap"><div id="featured12"></div></div>'
    + '<div id="boardSlips"></div>', '.wrap{display:none}'),
  ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<template><div id="featured12"></div></template>'
    + '<div id="boardSlips"></div>'), ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div class="wrap"><div id="featured12"></div></div>'
    + '<div id="boardSlips"></div>'),
  ['featured12', 'adopted51']);
  // A container named only inside a script string is not markup.
  assert.deepEqual(parseRenderedSections(
    '<script>const x = \'<div id="featured12"></div>\';</script>'
    + '<div id="boardSlips"></div>'), ['adopted51']);
  // Element, universal and other-attribute selectors hide a
  // matching container or ancestor exactly as an id rule does,
  // and unquoted attributes count alike.
  for (const [html, css] of [
    ['<section id="featured12"></section>', 'section{display:none}'],
    ['<div id="featured12"></div>', '*{display:none}'],
    ['<div id="featured12" data-hide></div>',
      '[data-hide]{display:none}'],
    ['<div id="featured12" data-hide="yes"></div>',
      '[data-hide=yes]{visibility:hidden}'],
    ['<section><div id="featured12"></div></section>',
      'section{display:none}'],
    ['<div data-hide><div id="featured12"></div></div>',
      '[data-hide]{opacity:0}'],
    ['<div class=hidden><div id="featured12"></div></div>', ''],
    ['<div id=featured12 class=hidden></div>', ''],
    ['<div id="featured12" aria-hidden=true></div>', ''],
  ]) {
    assert.deepEqual(parseRenderedSections(
      `${html}<div id="boardSlips"></div>`, css),
    css === '*{display:none}' ? [] : ['adopted51'], css || html);
  }
  // A selector that cannot match this element, and a showing
  // rule that wins the cascade, still earn the section.
  assert.deepEqual(parseRenderedSections(
    '<div id="featured12"></div><div id="boardSlips"></div>',
    'section{display:none}'), ['featured12', 'adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<section id="featured12" class="on"></section>'
    + '<div id="boardSlips"></div>',
    'section{display:none}section.on{display:block}'),
  ['featured12', 'adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div id="featured12" style="display:block"></div>'
    + '<div id="boardSlips"></div>', '#featured12{display:none}'),
  ['featured12', 'adopted51']);
  // The empty state must sit on the empty path only, and rows
  // on the non-empty path only. A conversion beside an
  // unconditional empty label, and dead fragments after an
  // early return, earn nothing.
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = String(b.featured12)"
    + " + 'No featured picks today';"), false);
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) { return "";'
    + " const label = 'No featured slips today.';"
    + ' return featured.slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  false);
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + " return String(featured) + 'No featured slips today.'; }"
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  false);
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? 'No featured picks today'"
    + ' : featuredCards(b.featured12);'), false);
  // The real renderer shape, guarded empty return then mapped
  // rows, and the mirrored guards, still earn the proof.
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' const slips = featured.slips;'
    + " if (!slips.length) return '<p>No featured slips.</p>';"
    + ' return slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  true);
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' const slips = featured.slips;'
    + ' if (slips.length) return slips.map((s) => card(s)).join("");'
    + " return 'No featured slips today.'; }"
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  true);
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = !b.featured12.slips.length"
    + " ? 'No featured picks today'"
    + ' : featuredCards(b.featured12);'), true);
  // A tab section hidden by an element rule earns its order
  // only when the showing rule and the router toggle that
  // activates it are both present; either alone still hides.
  const tabHtml = '<main><section id="board">'
    + '<div id="featured12"></div>'
    + '<div id="boardSlips"></div></section></main>';
  const tabCss = 'section{display:none}section.on{display:block}';
  const router = "document.querySelectorAll('main section')"
    + ".forEach(s=>s.classList.toggle('on',s.id===h));";
  assert.deepEqual(parseRenderedSections(tabHtml, tabCss),
    []);
  assert.deepEqual(parseRenderedSections(tabHtml, tabCss, router),
    ['featured12', 'adopted51']);
  assert.deepEqual(parseRenderedSections(
    tabHtml, 'section{display:none}', router), []);
  assert.deepEqual(parseRenderedSections(tabHtml, tabCss,
    "s.classList.toggle('open',s.id===h);"), []);
});

test('tab allowance, showing context and final assignment refuse', () => {
  const tabCss = 'section{display:none}section.on{display:block}';
  const router = "document.querySelectorAll('main section')"
    + ".forEach(s=>s.classList.toggle('on',s.id===h));";
  const tab = (attrs) => '<main><section id="board" ' + attrs + '>'
    + '<div id="featured12"></div><div id="boardSlips"></div>'
    + '</section></main>';
  // Inline hiding or aria-hidden on the tab ancestor cannot be
  // removed by adding the on class, so the allowance refuses.
  for (const attrs of [
    'style="display:none"', 'style="opacity:0"',
    'style="visibility:hidden"', 'aria-hidden="true"',
    'aria-hidden=true',
  ]) {
    assert.deepEqual(
      parseRenderedSections(tab(attrs), tabCss, router), [], attrs);
  }
  // The router toggle must be live masked code tied to a section
  // id: comment, string, untied toggle and id-less section refuse.
  assert.deepEqual(parseRenderedSections(tab(''), tabCss,
    "// s.classList.toggle('on',s.id===h)"), []);
  assert.deepEqual(parseRenderedSections(tab(''), tabCss,
    'const dead = "s.classList.toggle(\'on\',s.id===h)";'), []);
  assert.deepEqual(parseRenderedSections(tab(''), tabCss,
    "document.body.classList.toggle('on',x.id===h);"), []);
  assert.deepEqual(parseRenderedSections(
    '<main><section><div id="featured12"></div>'
    + '<div id="boardSlips"></div></section></main>',
    tabCss, router), []);
  assert.deepEqual(parseRenderedSections(
    '<section id="board"><div id="featured12"></div>'
    + '<div id="boardSlips"></div></section>', tabCss, router), []);
  assert.deepEqual(parseRenderedSections(tab(''), tabCss, router),
    ['featured12', 'adopted51']);
  assert.deepEqual(parseRenderedSections(tab(''), tabCss,
    "document.getElementById('board').classList.add('on');"),
  ['featured12', 'adopted51']);

  // A showing rule earns the section back only when its full
  // selector context can match. A descendant or child showing
  // rule whose ancestor compound matches nothing earns nothing,
  // and neither does a conditional showing rule.
  const plain = '<div id="featured12"></div>'
    + '<div id="boardSlips"></div>';
  assert.deepEqual(parseRenderedSections(plain,
    '#featured12{display:none}.wrap #featured12{display:block}'),
  ['adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div class="wrap">' + plain + '</div>',
    '#featured12{display:none}.wrap #featured12{display:block}'),
  ['featured12', 'adopted51']);
  assert.deepEqual(parseRenderedSections(
    '<div class="wrap"><div><div id="featured12"></div></div>'
    + '<div id="boardSlips"></div></div>',
    '#featured12{display:none}.wrap>#featured12{display:block}'),
  ['adopted51']);
  assert.deepEqual(parseRenderedSections(plain,
    '#featured12{display:none}'
    + '@media (max-width:1px){#featured12{display:block}}'), // rule-map: D36 effect=gate
  ['adopted51']);
  assert.deepEqual(parseRenderedSections(plain,
    '#featured12{display:none}'
    + '@supports (display:block){#featured12{display:block}}'),
  ['adopted51']);
  assert.deepEqual(parseRenderedSections(plain,
    '#featured12{display:none}#featured12{display:block}'),
  ['featured12', 'adopted51']);

  // The renderer length guard must read the featured rows, not
  // an unrelated array, in the defined renderer and in the rows
  // branch callee alike.
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' const slips = featured.slips; const other = [1];'
    + " if (!other.length) return 'No featured slips today.';"
    + ' return slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  false);
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' const other = [1];'
    + " if (!other.length) return '';"
    + ' return featured.slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featured12Cards(b.featured12)"
    + " : 'No featured picks today';"), false);
  assert.equal(featuredRendererBound(
    'function featured12Cards({ slips }) {'
    + " if (!slips.length) return 'No featured slips today.';"
    + ' return slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  true);

  // The final assignment in the scope stands: a later overwrite
  // with an empty string withdraws featured and adopted proof,
  // and a final good assignment still earns it.
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';"
    + "$('featured12').innerHTML = '';"), false);
  assert.equal(featuredRendererBound(
    "$('featured12').innerHTML = '';"
    + "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';"), true);
  assert.equal(adoptedRendererBound(
    "$('boardSlips').innerHTML = slipCards(b.board51);"
    + "$('boardSlips').innerHTML = '';"), false);
  assert.equal(adoptedRendererBound(
    "function load() { $('boardSlips').innerHTML = '';"
    + " $('boardSlips').innerHTML = slipCards(b.board51); }"
    + ' load();'),
  true);
  assert.equal(adoptedRendererBound(
    "function load() { $('boardSlips').innerHTML"
    + ' = slipCards(b.board51);'
    + " $('boardSlips').innerHTML = ''; } load();"), false);
});

test('router tie, dead scope and tied rows refuse', () => {
  const tabCss = 'section{display:none}section.on{display:block}';
  const tab = '<main><section id="board">'
    + '<div id="featured12"></div><div id="boardSlips"></div>'
    + '</section></main>';
  // The direct toggle must sit on the looked-up section itself
  // and must not force the class off. A parent toggle and an
  // untied element beside the lookup show nothing here.
  for (const js of [
    "document.getElementById('board').classList.toggle('on', false);",
    "document.getElementById('board').parentNode.classList.add('on');",
    "document.getElementById('board') || other.classList.add('on');",
    "document.querySelectorAll('main section')"
      + ".forEach(s=>s.classList.toggle('on',s.id===h && false));",
    "document.querySelectorAll('main section')"
      + ".forEach(s=>s.classList.toggle('on',s.id===h || true));",
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js), [], js);
  }
  assert.deepEqual(parseRenderedSections(tab, tabCss,
    "document.getElementById('board').classList.toggle('on', true);"),
  ['featured12', 'adopted51']);
  assert.deepEqual(parseRenderedSections(tab, tabCss,
    "document.getElementById('board').classList.add('on');"),
  ['featured12', 'adopted51']);
  assert.deepEqual(parseRenderedSections(tab, tabCss,
    "document.querySelectorAll('main section')"
    + ".forEach(s=>s.classList.toggle('on',h===s.id));"),
  ['featured12', 'adopted51']);

  // A good assignment in a never-called scope earns nothing
  // beside a live scope whose final assignment clears the
  // container, for featured and adopted alike. The same good
  // assignment in a called scope still earns it.
  const good = "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';";
  assert.equal(featuredRendererBound(
    `function dead() { ${good} }`
    + " function load() { $('featured12').innerHTML = ''; }"
    + ' load();'), false);
  assert.equal(featuredRendererBound(
    `function load() { ${good} } load();`), true);
  // A plain reassignment after an earlier call leaves that call
  // running the original body. A let, const or var rival in the
  // nested scope shadows the whole scope, so the earlier call
  // hits the temporal dead zone or an undefined hoisted binding
  // and never runs the outer body.
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load(); load = () => {}; } boot();'), true);
  for (const decl of ['let', 'const', 'var']) {
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); ${decl} load = () => {}; } boot();`),
    false, decl);
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); ${decl} other = 1, load = () => {}; }`
      + ' boot();'),
    false, `${decl} second declarator`);
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); ${decl} load = (() => {}); } boot();`),
    false, `${decl} parenthesised`);
  }
  for (const decl of ['let', 'var']) {
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); ${decl} load; load = () => {}; }`
      + ' boot();'),
    false, `${decl} separate declaration`);
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); load = () => {}; ${decl} load; }`
      + ' boot();'),
    false, `${decl} declaration after assignment`);
  }
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load(); let other = {}, load = () => {}; }'
    + ' boot();'), false, 'brace initializer second declarator');
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load()\nlet other = 1, load = () => {}; }'
    + ' boot();'), false, 'automatic semicolon insertion');
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load(); let load = ((() => {})); } boot();'),
  false, 'nested parentheses');
  for (const decl of ['let', 'var']) {
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); load = () => {}\n${decl} load\n}`
      + ' boot();'),
    false, `${decl} ASI declaration after assignment`);
  }
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load(); load = () => {};'
    + ' for (var load of []) {} } boot();'),
  false, 'for var rival');
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load();'
    + ' let other = { m() { x(); } }, load = () => {}; } boot();'),
  false, 'brace initializer with semicolon');
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load();'
    + ' let other = (() => { return 1; })(), load = () => {}; }'
    + ' boot();'),
  false, 'iife initializer with semicolon');
  for (const decl of ['let', 'var']) {
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); ${decl} load ; load = () => {}; }`
      + ' boot();'),
    false, `${decl} space before semicolon`);
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); load = () => {}; ${decl} load }`
      + ' boot();'),
    false, `${decl} space before closing brace`);
  }
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function boot() { load(); let other = 1, load ;'
    + ' load = () => {}; } boot();'),
  false, 'second declarator space before semicolon');
  for (const decl of ['let', 'var']) {
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); ${decl} load\nfoo();`
      + ' load = () => {}; } boot();'),
    false, `${decl} newline ended declaration`);
    assert.equal(featuredRendererBound(
      `function load() { ${good} }`
      + ` function boot() { load(); ${decl} load \nfoo();`
      + ' load = () => {}; } boot();'),
    false, `${decl} space newline ended declaration`);
    for (const [label, term] of [
      ['carriage return', '\r'],
      ['line separator', '\u2028'],
      ['paragraph separator', '\u2029'],
    ]) {
      assert.equal(featuredRendererBound(
        `function load() { ${good} }`
        + ` function boot() { load(); ${decl} load${term}foo();`
        + ' load = () => {}; } boot();'),
      false, `${decl} ${label} ended declaration`);
    }
  }
  assert.equal(adoptedRendererBound(
    "function dead() { $('boardSlips').innerHTML"
    + ' = slipCards(b.board51); }'
    + " function load() { $('boardSlips').innerHTML = ''; }"
    + ' load();'), false);
  assert.equal(adoptedRendererBound(
    "function load() { $('boardSlips').innerHTML"
    + ' = slipCards(b.board51); }'
    + " document.addEventListener('click', load);"), true);
  assert.equal(featuredRendererBound(
    `document.addEventListener('click', () => { ${good} });`), true);
  assert.equal(featuredRendererBound(`(() => { ${good} })();`), true);
  assert.equal(featuredRendererBound(
    `const view = { load() { ${good} } };`), false);
  assert.equal(featuredRendererBound(
    `const view = { load() { ${good} } }; view.load();`), true);

  // An alias reassigned away from the featured rows, and an
  // unrelated destructured field, guard and map nothing tied.
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' let slips = featured.slips; slips = other;'
    + " if (!slips.length) return 'No featured slips today.';"
    + ' return slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  false);
  assert.equal(featuredRendererBound(
    'function featured12Cards({ other }) {'
    + " if (!other.length) return 'No featured slips today.';"
    + ' return other.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  false);
  assert.equal(featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' const { other } = featured;'
    + " if (!other.length) return 'No featured slips today.';"
    + ' return other.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  false);
  assert.equal(featuredRendererBound(
    'function featured12Cards({ slips: rows }) {'
    + " if (!rows.length) return 'No featured slips today.';"
    + ' return rows.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);"),
  true);
});

test('dead toggle, conditional untie and method receiver refuse', () => {
  const tabCss = 'section{display:none}section.on{display:block}';
  const tab = '<main><section id="board">'
    + '<div id="featured12"></div><div id="boardSlips"></div>'
    + '</section></main>';
  // A router toggle inside a scope nothing can reach shows
  // nothing, in direct and iteration form alike. The same
  // toggles at top level, in a called scope and in an inline
  // callback still earn the section.
  for (const js of [
    "function dead() { document.getElementById('board')"
      + ".classList.add('on'); }",
    'function dead() { document'
      + ".querySelectorAll('main section')"
      + ".forEach(s=>s.classList.toggle('on',s.id===h)); }",
    "const view = { show() { document.getElementById('board')"
      + ".classList.add('on'); } };",
    "const view = { show() { document.getElementById('board')"
      + ".classList.add('on'); } }; other.show();",
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js), [], js);
  }
  for (const js of [
    "document.getElementById('board').classList.add('on');",
    "function show() { document.getElementById('board')"
      + ".classList.add('on'); } show();",
    "document.addEventListener('click', () => {"
      + " document.getElementById('board').classList.add('on'); });",
    "const view = { show() { document.getElementById('board')"
      + ".classList.add('on'); } }; view.show();",
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js),
      ['featured12', 'adopted51'], js);
  }

  const good = "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';";
  // A method earns reachability only from a call on the object
  // it was defined on. An unrelated object with the same method
  // name, a nested object called through the outer name, and a
  // class instance method earn nothing. The defining object,
  // its nested path, a callback pass of the bound path and a
  // static class call still earn it.
  assert.equal(featuredRendererBound(
    `const view = { load() { ${good} } }; other.load();`), false);
  assert.equal(featuredRendererBound(
    `const view = { load() { ${good} } }; view.load();`), true);
  assert.equal(featuredRendererBound(
    'const view = { inner: { load() { ' + good + ' } } };'
    + ' view.load();'), false);
  assert.equal(featuredRendererBound(
    'const view = { inner: { load() { ' + good + ' } } };'
    + ' view.inner.load();'), true);
  assert.equal(featuredRendererBound(
    `const view = { load() { ${good} } };`
    + " document.addEventListener('click', view.load);"), true);
  assert.equal(featuredRendererBound(
    `class View { load() { ${good} } } View.load();`), false);
  assert.equal(featuredRendererBound(
    `class View { static load() { ${good} } } View.load();`), true);
  assert.equal(featuredRendererBound(
    `class View { static load() { ${good} } } Other.load();`), false);
  // A name declared inside another scope is invisible outside
  // it, and a reference inside a scope that redeclares the name
  // binds the inner declaration, never the outer one.
  assert.equal(featuredRendererBound(
    `function dead() { function load() { ${good} } } load();`),
  false);
  assert.equal(featuredRendererBound(
    `function outer() { function load() { ${good} } load(); }`
    + ' outer();'), true);
  assert.equal(featuredRendererBound(
    `function load() { ${good} }`
    + ' function outer() { function load() {} load(); } outer();'),
  false);
  assert.equal(featuredRendererBound(
    `const view = { load() { ${good} } };`
    + ' function outer() { const view = { load() {} };'
    + ' view.load(); } outer();'), false);

  // A reassignment of the tied rows in any nested or
  // conditional position unties them, so the guard and the map
  // afterwards earn nothing. Comparisons and property reads
  // assign nothing and leave the tie standing.
  const renderer = (middle) => featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' let slips = featured.slips; ' + middle
    + " if (!slips.length) return 'No featured slips today.';"
    + ' return slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);");
  for (const middle of [
    'if (x) slips = other;',
    '{ slips = other; }',
    'x && (slips = other);',
    'while (x) { slips = other; break; }',
    'for (slips of other) {}',
    '({ slips } = other);',
    'if (x) ({ slips } = other);',
    '[slips] = other;',
    'slips.length = 0;',
    'slips += other;',
  ]) {
    assert.equal(renderer(middle), false, middle);
  }
  assert.equal(renderer('if (slips.length === 0) other = 1;'), true);
  assert.equal(renderer('const count = slips.length;'), true);
});

test('dead scope variants, nested untie and overwritten credit refuse', () => {
  const tabCss = 'section{display:none}section.on{display:block}';
  const tab = '<main><section id="board">'
    + '<div id="featured12"></div><div id="boardSlips"></div>'
    + '</section></main>';
  const toggle = "document.getElementById('board')"
    + ".classList.add('on');";
  // A scope with no brace body is still a scope. An expression
  // arrow, a generator, an async generator and a computed,
  // private or string-named method that nothing runs show
  // nothing, and calling a generator does not run its body.
  for (const js of [
    `const dead = () => ${toggle}`,
    `const dead = async () => ${toggle}`,
    'const dead = () => document'
      + ".querySelectorAll('main section')"
      + ".forEach(s=>s.classList.toggle('on',s.id===h));",
    `const view = { *show() { ${toggle} } };`,
    `const view = { *show() { ${toggle} } }; view.show();`,
    `const view = { async *show() { ${toggle} } }; view.show();`,
    `class View { static *show() { ${toggle} } } View.show();`,
    `const view = { ['show']() { ${toggle} } }; view.show();`,
    `const view = { [key]() { ${toggle} } }; view.show();`,
    `const view = { 'show'() { ${toggle} } }; view.show();`,
    `class View { #show() { ${toggle} } }`,
    `const view = { get show() { ${toggle} } };`,
    `function* show() { ${toggle} } show();`,
    `const view = { show(x = f()) { ${toggle} } };`,
    `const view = { 1() { ${toggle} } };`,
    `const view = { delete() { ${toggle} } };`,
    `const view = { 'on'() { ${toggle} } }; view.on();`,
    `const view = { [[key]]() { ${toggle} } }; view.show();`,
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js), [], js);
  }
  // The same toggle in a called expression arrow, an inline
  // expression callback, a called plain method and a read
  // accessor still earns the section.
  for (const js of [
    `const show = () => ${toggle} show();`,
    `const show = async () => ${toggle} show();`,
    'const show = () => document'
      + ".querySelectorAll('main section')"
      + ".forEach(s=>s.classList.toggle('on',s.id===h)); show();",
    "document.addEventListener('click', () => "
      + "document.getElementById('board').classList.add('on'));",
    `const view = { show() { ${toggle} } }; view.show();`,
    `const view = { get show() { ${toggle} } }; view.show;`,
    `const view = { delete() { ${toggle} } }; view.delete();`,
    `if (x) { ${toggle} }`,
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js),
      ['featured12', 'adopted51'], js);
  }

  const good = "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';";
  const goodExpr = good.replace(/;$/, '');
  assert.equal(featuredRendererBound(
    `const load = () => (${goodExpr});`), false);
  assert.equal(featuredRendererBound(
    `const load = () => (${goodExpr}); load();`), true);
  for (const js of [
    `const view = { *load() { ${good} } }; view.load();`,
    `const view = { async *load() { ${good} } }; view.load();`,
    `const view = { ['load']() { ${good} } }; view.load();`,
    `const view = { 'load'() { ${good} } }; view.load();`,
    `class View { #load() { ${good} } }`,
    `class View { static *load() { ${good} } } View.load();`,
  ]) {
    assert.equal(featuredRendererBound(js), false, js);
  }
  // A call after the method, its owner or the name was
  // overwritten runs the replacement, and a call before the
  // definition in the same scope runs nothing here. An
  // overwrite after the call, and a plain call with no
  // overwrite, still earn it.
  for (const js of [
    `const view = { load() { ${good} } };`
      + ' view.load = () => {}; view.load();',
    `let view = { load() { ${good} } }; view = other; view.load();`,
    `const view = { load() { ${good} } };`
      + ' delete view.load; view.load();',
    `const view = { load() { ${good} } };`
      + ' Object.assign(view, { load() {} }); view.load();',
    `const view = { load() { ${good} } };`
      + " view['load'] = () => {}; view.load();",
    `view.load(); const view = { load() { ${good} } };`,
    `load(); function load() { ${good} }`,
    `function load() { ${good} } load = () => {}; load();`,
    `let load = () => { ${good} }; load = () => {}; load();`,
    `function load() { ${good} } load **= other;`,
    `function load() { ${good} } ({ load } = other); load();`,
    `const other = function load() { ${good} }; load();`,
    `class View { load = () => { ${good} } } load();`,
  ]) {
    assert.equal(featuredRendererBound(js), false, js);
  }
  for (const js of [
    `const view = { load() { ${good} } }; view.load();`,
    `const view = { load() { ${good} } };`
      + ' view.load(); view.load = () => {};',
    `function load() { ${good} } load();`,
    `function load() { ${good} } load(); load = () => {};`,
    `const load = function inner() { ${good} }; load();`,
  ]) {
    assert.equal(featuredRendererBound(js), true, js);
  }

  // Nested destructuring at any depth and every compound
  // assignment operator untie the rows, plain or conditional.
  // An object literal or a call argument naming the rows binds
  // nothing and leaves the tie standing.
  const renderer = (middle) => featuredRendererBound(
    'function featured12Cards(featured) {'
    + ' let slips = featured.slips; ' + middle
    + " if (!slips.length) return 'No featured slips today.';"
    + ' return slips.map((s) => card(s)).join(""); }'
    + "$('featured12').innerHTML = featured12Cards(b.featured12);");
  for (const middle of [
    '({ a: { slips } } = other);',
    'if (x) ({ a: { slips } } = other);',
    '[[slips]] = other;',
    'if (x) [[slips]] = other;',
    'const { a: { slips } } = other;',
    'const [[slips]] = other;',
    '({ a: { b: [{ slips }] } } = other);',
    'for (const { a: { slips } } of other) {}',
    'slips **= other;',
    'slips &= other;',
    'slips |= other;',
    'slips ^= other;',
    'slips <<= other;',
    'slips >>= other;',
    'slips >>>= other;',
    'if (x) slips >>>= other;',
    'if (x) slips **= other;',
  ]) {
    assert.equal(renderer(middle), false, middle);
  }
  assert.equal(renderer('const copy = { slips };'), true);
  assert.equal(renderer('foo({ slips });'), true);
  assert.equal(renderer('if (slips.length === 0) other = 1;'), true);
});

test('neighbouring scope and overwrite forms refuse', () => {
  const tabCss = 'section{display:none}section.on{display:block}';
  const tab = '<main><section id="board">'
    + '<div id="featured12"></div><div id="boardSlips"></div>'
    + '</section></main>';
  const toggle = "document.getElementById('board')"
    + ".classList.add('on');";
  // A class method after a field separated only by a newline,
  // an async generator written with no space, and a scope
  // whose parameter default nests at any depth are all real
  // scopes. Dead, they show nothing; calling a generator does
  // not run its body.
  for (const js of [
    `class View { field = 1\n show() { ${toggle} } }`,
    `class View { field = 1\n static show() { ${toggle} } }`,
    `class View { field\n show() { ${toggle} } } View.show();`,
    `const view = { async*show() { ${toggle} } }; view.show();`,
    `class View { static async*show() { ${toggle} } }`
      + ' View.show();',
    `function show(a = f(g(h(i(j(1)))))) { ${toggle} }`,
    `const view = { show(a = f(g(h(i(1))))) { ${toggle} } };`,
    `const show = (a = f(g(h(i(j(1)))))) => { ${toggle} };`,
    `const show = (a = f(g(h(1)))) => ${toggle}`,
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js), [], js);
  }
  // The same forms, live, still earn the section: a static
  // method after a field newline called on the class, an async
  // method called on its object, and deep-default scopes that
  // are actually called.
  for (const js of [
    `class View { field = 1\n static show() { ${toggle} } }`
      + ' View.show();',
    `const view = { async show() { ${toggle} } }; view.show();`,
    `function show(a = f(g(h(i(j(1)))))) { ${toggle} } show();`,
    'const view = { show(a = f(g(h(i(1)))))'
      + ` { ${toggle} } }; view.show();`,
    `const show = (a = f(g(h(i(j(1)))))) => { ${toggle} };`
      + ' show();',
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js),
      ['featured12', 'adopted51'], js);
  }

  const good = "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';";
  for (const js of [
    `class View { field = 1\n load() { ${good} } } View.load();`,
    `const view = { async*load() { ${good} } }; view.load();`,
    `function load(a = f(g(h(i(j(1)))))) { ${good} }`,
  ]) {
    assert.equal(featuredRendererBound(js), false, js);
  }
  assert.equal(featuredRendererBound(
    `class View { field = 1\n static load() { ${good} } }`
    + ' View.load();'), true);

  // A call after a computed intermediate, an alias or the
  // global object overwrote the owner or the method runs the
  // replacement, never the body carrying the proof.
  const inner = `const view = { inner: { load() { ${good} } } };`;
  for (const js of [
    inner + " view['inner'].load = () => {}; view.inner.load();",
    inner + " view['inner'] = other; view.inner.load();",
    inner + ' view[key[0]].load = () => {}; view.inner.load();',
    inner + ' const v = view; v.inner.load = () => {};'
      + ' view.inner.load();',
    inner + ' const v = view.inner; v.load = () => {};'
      + ' view.inner.load();',
    inner + ' const { inner: v } = view; v.load = () => {};'
      + ' view.inner.load();',
    inner + ' const v = view.inner; const w = v;'
      + ' w.load = () => {}; view.inner.load();',
    inner + " const v = view.inner; v['load'] = () => {};"
      + ' view.inner.load();',
    inner + ' globalThis.view = other; view.inner.load();',
    inner + ' window.view.inner.load = () => {};'
      + ' view.inner.load();',
    inner + " globalThis['view'].inner.load = () => {};"
      + ' view.inner.load();',
    `function load() { ${good} } globalThis.load = () => {};`
      + ' load();',
    `function load() { ${good} } window['load'] = () => {};`
      + ' load();',
  ]) {
    assert.equal(featuredRendererBound(js), false, js);
  }
  // An alias merely read, an unrelated computed write, an
  // overwrite after the call and a plain call still earn it.
  for (const js of [
    inner + ' view.inner.load();',
    inner + ' const v = view.inner; view.inner.load();',
    inner + " other['x'] = 1; view.inner.load();",
    inner + ' view.inner.load(); view.inner.load = () => {};',
    inner + ' const v = view.inner; v = other;'
      + ' view.inner.load();',
  ]) {
    assert.equal(featuredRendererBound(js), true, js);
  }
});

test('computed, alias and static neighbouring forms refuse', () => {
  const tabCss = 'section{display:none}section.on{display:block}';
  const tab = '<main><section id="board">'
    + '<div id="featured12"></div><div id="boardSlips"></div>'
    + '</section></main>';
  const toggle = "document.getElementById('board')"
    + ".classList.add('on');";
  // A field named static separated by a newline from the next
  // method is a field, and that method is an instance method:
  // a class call runs nothing here. A static method on one
  // line, and one after a static field, still earn it.
  for (const js of [
    `class View { static\n show() { ${toggle} } } View.show();`,
    `class View { static\n async show() { ${toggle} } }`
      + ' View.show();',
    `class View { static\n *show() { ${toggle} } } View.show();`,
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js), [], js);
  }
  for (const js of [
    `class View { static show() { ${toggle} } } View.show();`,
    `class View { static\n static show() { ${toggle} } }`
      + ' View.show();',
  ]) {
    assert.deepEqual(parseRenderedSections(tab, tabCss, js),
      ['featured12', 'adopted51'], js);
  }

  const good = "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';";
  assert.equal(featuredRendererBound(
    `class View { static\n load() { ${good} } } View.load();`),
  false);
  assert.equal(featuredRendererBound(
    `class View { static load() { ${good} } } View.load();`),
  true);

  const inner = `const view = { inner: { load() { ${good} } } };`;
  const call = ' view.inner.load();';
  // A computed, delete or reflective write through a bare
  // alias, and any segment path after a computed global base,
  // may replace the method and refuse.
  for (const js of [
    inner + ' const v = view.inner; v[key] = () => {};' + call,
    inner + ' const v = view.inner; delete v[key];' + call,
    inner + ' const v = view.inner;'
      + ' Object.assign(v, { load() {} });' + call,
    inner + " const v = view.inner; Reflect.set(v, 'load',"
      + ' () => {});' + call,
    inner + " globalThis[key].inner.load = () => {};" + call,
    inner + ' globalThis[key].inner = other;' + call,
    inner + ' delete globalThis[key].inner.load;' + call,
    inner + ' Object.assign(globalThis[key].inner,'
      + ' { load() {} });' + call,
    inner + " window[key].inner.load = () => {};" + call,
  ]) {
    assert.equal(featuredRendererBound(js), false, js);
  }
  // Parenthesised, computed-source, ternary, identity-call,
  // destructuring-default, array-destructured and
  // callback-parameter aliases overwritten before the call
  // run the replacement, never the proof body.
  for (const js of [
    inner + ' const v = (view.inner); v.load = () => {};' + call,
    inner + ' const v = ((view)); v.inner.load = () => {};'
      + call,
    inner + ' const v = view[key]; v.load = () => {};' + call,
    inner + " const v = view['inner']; v.load = () => {};"
      + call,
    inner + ' const v = view[key].inner; v.load = () => {};'
      + call,
    inner + ' const v = x ? view.inner : other;'
      + ' v.load = () => {};' + call,
    inner + ' const v = x ? other : view.inner;'
      + ' v.load = () => {};' + call,
    inner + ' const id = (x) => x; const v = id(view.inner);'
      + ' v.load = () => {};' + call,
    inner + ' const v = ((x) => x)(view.inner);'
      + ' v.load = () => {};' + call,
    inner + ' const v = wrap(view.inner); v.load = () => {};'
      + call,
    inner + ' const { inner: v = {} } = view;'
      + ' v.load = () => {};' + call,
    inner + ' const { inner: v = fallback } = view;'
      + ' v.load = () => {};' + call,
    inner + ' const { inner = {} } = view;'
      + ' inner.load = () => {};' + call,
    inner + ' const [v] = [view.inner]; v.load = () => {};'
      + call,
    inner + ' const [, v] = [other, view.inner];'
      + ' v.load = () => {};' + call,
    inner + ' const [v = fallback] = [view.inner];'
      + ' v.load = () => {};' + call,
    inner + ' const [{ inner: v }] = [view];'
      + ' v.load = () => {};' + call,
    inner + ' [view.inner].forEach((v) => {'
      + ' v.load = () => {}; });' + call,
    inner + ' [view].forEach(function (v) {'
      + ' v.inner.load = () => {}; });' + call,
    inner + ' function cb(v) { v.load = () => {}; }'
      + ' cb(view.inner);' + call,
    inner + ' const cb = (v) => { v.load = () => {}; };'
      + ' cb(view.inner);' + call,
    inner + ' ((v) => { v.load = () => {}; })(view.inner);'
      + call,
    inner + ' register(view.inner, (v) => {'
      + ' v.load = () => {}; });' + call,
    inner + ' Promise.resolve(view.inner).then((v) => {'
      + ' v.load = () => {}; });' + call,
    inner + ' for (const v of [view.inner]) {'
      + ' v.load = () => {}; }' + call,
  ]) {
    assert.equal(featuredRendererBound(js), false, js);
  }
  // The same aliases merely read or plainly rebound, an
  // unrelated property write, a computed global read and a
  // plain call still earn it. A declaration and a plain
  // rebind of a bare alias refuse nothing.
  for (const js of [
    inner + call,
    inner + ' const v = view.inner;' + call,
    inner + ' const v = view.inner; v = other;' + call,
    inner + ' const v = view.inner; v.other = 1;' + call,
    inner + ' const v = (view.inner);' + call,
    inner + ' const v = (view.inner); v = other;' + call,
    inner + ' const v = x ? view.inner : other;' + call,
    inner + ' const id = (x) => x; const v = id(view.inner);'
      + call,
    inner + ' const v = view[key]; v = other;' + call,
    inner + ' const { inner: v = {} } = view;' + call,
    inner + ' const [v] = [view.inner];' + call,
    inner + ' [view.inner].forEach((v) => { v.other = 1; });'
      + call,
    inner + ' globalThis[key].inner.load();' + call,
    inner + " other[key].inner.load = () => {};" + call,
  ]) {
    assert.equal(featuredRendererBound(js), true, js);
  }
});

test('logical, callback-side, property and default aliases refuse', () => {
  const good = "$('featured12').innerHTML = b.featured12.slips.length"
    + " ? featuredCards(b.featured12)"
    + " : 'No featured picks today';";
  const inner = `const view = { inner: { load() { ${good} } } };`;
  const call = ' view.inner.load();';
  // A bare logical first branch, a callback parameter on
  // either side of the target in one call, a property-stored
  // alias and a default parameter bound to the target all
  // write the replacement before the credited call.
  for (const js of [
    inner + ' const v = view.inner || fallback;'
      + ' v.load = () => {};' + call,
    inner + ' const v = view.inner && fallback;'
      + ' v.load = () => {};' + call,
    inner + ' const v = view.inner ?? fallback;'
      + ' v.load = () => {};' + call,
    inner + ' const v = view || fallback;'
      + ' v.inner.load = () => {};' + call,
    inner + ' register((v) => { v.load = () => {}; },'
      + ' view.inner);' + call,
    inner + ' register(function (v) { v.load = () => {}; },'
      + ' view.inner);' + call,
    inner + ' register(view.inner, function (v) {'
      + ' v.load = () => {}; });' + call,
    inner + ' register((v) => { v.inner.load = () => {}; },'
      + ' view);' + call,
    inner + ' const box = {}; box.v = view.inner;'
      + ' box.v.load = () => {};' + call,
    inner + ' const box = { v: view.inner };'
      + ' box.v.load = () => {};' + call,
    inner + ' const box = { holder: { v: view.inner } };'
      + ' box.holder.v.load = () => {};' + call,
    inner + ' const box = { v: view };'
      + ' box.v.inner.load = () => {};' + call,
    inner + ' const box = { v: view.inner };'
      + ' const w = box.v; w.load = () => {};' + call,
    inner + ' const box = {}; box[key] = view.inner;'
      + ' box.v.load = () => {};' + call,
    inner + ' const box = { [key]: view.inner };'
      + ' box.v.load = () => {};' + call,
    inner + ' function f(v = view.inner) {'
      + ' v.load = () => {}; } f();' + call,
    inner + ' const f = (v = view.inner) => {'
      + ' v.load = () => {}; }; f();' + call,
    inner + ' const o = { show(v = view.inner) {'
      + ' v.load = () => {}; } }; o.show();' + call,
    inner + ' function f({ inner: v } = view) {'
      + ' v.load = () => {}; } f();' + call,
    inner + ' function f(v = view.inner || fallback) {'
      + ' v.load = () => {}; } f();' + call,
  ]) {
    assert.equal(featuredRendererBound(js), false, js);
  }
  // The same aliases merely read, and unrelated logical,
  // callback, property and default writes, still earn it.
  for (const js of [
    inner + call,
    inner + ' const v = view.inner || fallback;' + call,
    inner + ' const v = other || fallback;'
      + ' v.load = () => {};' + call,
    inner + ' register((v) => { v.load = () => {}; },'
      + ' other);' + call,
    inner + ' register((v) => { v.other = 1; },'
      + ' view.inner);' + call,
    inner + ' const box = { v: view.inner };' + call,
    inner + ' const box = { v: other };'
      + ' box.v.load = () => {};' + call,
    inner + ' const box = {}; box.v = view.inner;' + call,
    inner + ' function f(v = view.inner) { v.other = 1; }'
      + ' f();' + call,
    inner + ' function f(v = other) { v.load = () => {}; }'
      + ' f();' + call,
  ]) {
    assert.equal(featuredRendererBound(js), true, js);
  }
});

test('producer exact categories match the board contract', () => {
  assert.deepEqual([...ADOPTED_51_CATEGORIES],
    BOARD_51_DEFS.map((d) => d.category));
});

test('asserted frontend source shapes earn no proof', () => {
  const verdict = preparedHeadsFromSources({
    frontend: {
      sections: ['featured12', 'adopted51'],
      adopted_rows: 51,
      adopted_categories: Array.from({ length: 51 },
        (_, i) => `adopted_${i + 1}`),
      mobile_motion: {
        mobile_proven: true, reduced_motion_respected: true,
        head: 'abc1234', captured_at: '2020-01-01T00:00:00.000Z',
        viewport_width: 390,
      },
      unavailable_text: 'Not publicly available: x.',
      unavailable_missing_fields: ['x'],
    },
  });
  assert.equal(verdict.surfaces.frontend.ready, false);
  assert.deepEqual(verdict.surfaces.frontend.missing, [
    'featured12_first', 'adopted51_rows', 'mobile_motion',
    'unavailable_verbatim',
  ]);
});

// Regression, 30 Dec 2026: observing the real subscriber app.js
// took minutes because a trailing-identifier regex rescanned the
// whole file for every parenthesis. The owner closeout route
// calls this observer in production, so it must finish promptly
// on the real file, whatever verdict it returns.
test('renderer bound checks finish promptly on the real app.js', () => {
  const js = readFileSync(
    new URL('../public-app/app.js', import.meta.url), 'utf8');
  const started = Date.now();
  assert.equal(typeof adoptedRendererBound(js), 'boolean');
  assert.equal(typeof featuredRendererBound(js), 'boolean');
  assert.ok(Date.now() - started < 20000,
    'renderer bound checks on real app.js exceeded 20 seconds');
});
