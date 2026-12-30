// OddxG website benefits with built quotas, Peter decision 30 Dec 2026.
// Expected numbers come from the governing tier table, never copied here.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const home = readFileSync(join(here, '..', 'index.html'), 'utf8');
const terms = readFileSync(join(here, '..', 'terms.html'), 'utf8');
const draft = readFileSync(join(here, '..', '..', 'legal', 'TERMS-DRAFT.md'), 'utf8');
const { TIERS } = await import('../../backend/chat-tiers/index.js');

const cards = home.slice(home.indexOf('var PLANS=['), home.indexOf('var cur='));
const sheet = home.slice(home.indexOf('document.getElementById(\'sheetSub\')'), home.indexOf('var sheetRows='));

test('pricing cards print both built quotas per day for every tier', () => { // rule-map: D35 effect=quota
  const ids = { free: 'free-trial', jjc: 'jjc', pro: 'obong-owo', max: 'odogwu' };
  for (const [cardId, tierId] of Object.entries(ids)) {
    const start = cards.indexOf(`id:'${cardId}'`);
    assert.ok(start >= 0, `${cardId} card missing`);
    const card = cards.slice(start, cards.indexOf('\n{id:', start + 1) > 0 ? cards.indexOf('\n{id:', start + 1) : undefined); // rule-map: D35 effect=quota
    const q = TIERS[tierId].quotas.queriesPerDay; // rule-map: D35 effect=quota
    const c = TIERS[tierId].quotas.conversionsPerDay; // rule-map: D35 effect=quota
    assert.match(card, new RegExp(`\\b${q} queries per day\\b`), `${cardId} queries`);
    assert.match(card, new RegExp(`\\b${c} conversions? per day\\b`), `${cardId} conversions`);
  }
  assert.doesNotMatch(cards, /25 queries|generous daily|All .*Pro.*[Bb]enefits/i);
});

test('website benefits stand with JJC quota and support fences', () => { // rule-map: D35 effect=quota
  assert.match(cards, /Punter Report and All Fixtures Report for one day/);
  assert.match(cards, /JJC pass once per identity per 7 days/);
  assert.match(cards, /Same-day email support, within 4 hours/);
  assert.match(cards, /OddxG Team Special Daily Picks/);
  assert.match(cards, /2-day grace period after expiration/);
  assert.match(cards, /Freeze subscription, pause up to 1 month/);
  assert.match(cards, /No ads/);
  assert.doesNotMatch(home, /JJC within 24 hours|Support within 24 hours/);
});

test('sheet, FAQ and terms state Lagos midnight reset and no unlimited tier', () => {
  for (const surface of [sheet, home, terms, draft]) {
    assert.match(surface, /Lagos midnight/);
    assert.match(surface, /no tier is unlimited/i);
  }
  assert.doesNotMatch(sheet, /generous|25 queries/i);
});
