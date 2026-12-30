// Lane 3740 quota conflict slice, position 19, restacked on landed main
// after the coordinator ruling of 28 December 2026:
// - The homepage pricing block removed in PR 1135 stands. This file
//   therefore scopes the copy checks to the remaining quota surfaces,
//   terms and FAQ, and names every adaptation per test.
// - The governing quota table is app/backend/chat-tiers/index.js. No
//   number here is copied into a test; every expected number is read
//   from that table.
// Option A is in force: printed numbers stand, copy gains periods and
// missing numbers, no cap changes.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join, dirname } from 'node:path';
import { createPayments } from '../../payments/payments.mjs';
import { createBillingStub } from '../../backend/platform/src/billing.js';
import { createLocalDb, createLocalPayments } from '../../public-app/local-services.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const appDir = join(here, '..', '..');
const homeHtml = readFileSync(join(here, '..', 'index.html'), 'utf8');
const { TIERS: GOV } = await import('../../backend/chat-tiers/index.js');
const { TIERS: DASH } = await import('../../user-dashboard/dashboard-core.mjs');

const TIER_IDS = ['free-trial', 'jjc', 'obong-owo', 'odogwu'];
const TIER_LABELS = {
  'free-trial': 'free trial',
  jjc: 'jjc',
  'obong-owo': 'obong owo',
  odogwu: 'odogwu',
};

const deaccent = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

function sliceBetween(text, start, end) {
  const i = text.indexOf(start);
  assert.ok(i >= 0, `missing start ${start}`);
  const j = text.indexOf(end, i + start.length);
  assert.ok(j > i, `missing end ${end}`);
  return text.slice(i, j);
}

// Terms block and each FAQ answer that still prints quota numbers. // rule-map: D35 effect=quota
const termsBlock = sliceBetween(homeHtml, 'id="legal-terms"', '</div>');
const faqAnswers = [];
{
  let at = 0;
  while (true) {
    const i = homeHtml.indexOf('What are the plans, quotas and response times?', at); // rule-map: D35 effect=quota
    if (i < 0) break;
    faqAnswers.push(homeHtml.slice(i, i + 1200));
    at = i + 10;
  }
}
assert.ok(faqAnswers.length >= 3, 'expected the quota FAQ answer on ld+json, noscript and script array surfaces'); // rule-map: D35 effect=quota

// Extract the quota clause that starts with "Daily quotas" from a surface. // rule-map: D35 effect=quota
function quotaClause(surface) {
  const i = surface.indexOf('Daily quotas'); // rule-map: D35 effect=quota
  if (i < 0) return '';
  const rest = surface.slice(i);
  const end = rest.search(/Instant acknowledgement|<\/p>|<"|"\]|" \}\}/);
  return end > 0 ? rest.slice(0, end) : rest;
}
const termsClause = quotaClause(termsBlock);
const faqClauses = faqAnswers.map(quotaClause);
const allClauses = [termsClause, ...faqClauses];

function tierSegments(clause, label) {
  // Split on semicolons, then locate the tier segment by its label.
  return clause.split(/[;.]/).map((s) => deaccent(s).trim())
    .filter((s) => s.includes(label)); // rule-map: D35 effect=quota
}

test('1. every printed quota number in terms and FAQ carries per day beside it (adapted: pricing block removed by PR 1135)', () => { // rule-map: D35 effect=quota
  for (const [name, clause] of [['terms', termsClause], ...faqClauses.map((c, i) => [`faq${i}`, c])]) {
    assert.ok(clause, `${name} has no Daily quotas sentence`); // rule-map: D35 effect=quota
    const bare = clause.match(/\b\d+\s+(queries|conversions)\b(?!\s+per\s+day)/gi) || [];
    assert.deepEqual(bare, [], `${name} prints a quota number without per day beside it: ${bare.join(', ')}`); // rule-map: D35 effect=quota
  }
  for (const clause of allClauses) {
    const perDay = clause.match(/\b\d+\s+(queries|conversions?)\s+per\s+day\b/gi) || [];
    assert.ok(perDay.length >= TIER_IDS.length * 2, `expected both numbers per tier with per day, saw ${perDay.length}`);
  }
});

test('2. Obong Owo conversion number and Odogwu both numbers print in terms and FAQ matching governing table (adapted: card and sheet belong to the removed pricing block, so terms and FAQ carry the promise)', () => {
  for (const clause of allClauses) {
    assert.ok(clause, 'a quota surface has no Daily quotas sentence'); // rule-map: D35 effect=quota
    const low = deaccent(clause);
    const obong = tierSegments(clause, TIER_LABELS['obong-owo']);
    assert.ok(obong.length >= 1, 'Obong Owo quota line missing'); // rule-map: D35 effect=quota
    assert.match(obong[0], new RegExp(`\\b${GOV['obong-owo'].quotas.conversionsPerDay}\\s+conversions?\\s+per\\s+day\\b`)); // rule-map: D35 effect=quota
    const odo = tierSegments(clause, TIER_LABELS.odogwu);
    assert.ok(odo.length >= 1, 'Odogwu quota line missing'); // rule-map: D35 effect=quota
    assert.match(odo[0], new RegExp(`\\b${GOV.odogwu.quotas.queriesPerDay}\\s+queries\\s+per\\s+day\\b`)); // rule-map: D35 effect=quota
    assert.match(odo[0], new RegExp(`\\b${GOV.odogwu.quotas.conversionsPerDay}\\s+conversions?\\s+per\\s+day\\b`)); // rule-map: D35 effect=quota
    assert.ok(!low.includes('generous'), 'Odogwu quota wording still says generous'); // rule-map: D35 effect=quota
  }
});

test('3. printed numbers equal governing table for every tier, read from table never copied', () => {
  for (const clause of allClauses) {
    assert.ok(clause, 'a quota surface has no Daily quotas sentence'); // rule-map: D35 effect=quota
    for (const id of TIER_IDS) {
      const segs = tierSegments(clause, TIER_LABELS[id]);
      assert.ok(segs.length >= 1, `no quota line for ${id}`); // rule-map: D35 effect=quota
      const q = segs[0].match(/\b(\d+)\s+queries\s+per\s+day\b/);
      const c = segs[0].match(/\b(\d+)\s+conversions?\s+per\s+day\b/);
      assert.ok(q, `${id} queries per day missing`);
      assert.ok(c, `${id} conversions per day missing`);
      assert.equal(Number(q[1]), GOV[id].quotas.queriesPerDay, `${id} queries`); // rule-map: D35 effect=quota
      assert.equal(Number(c[1]), GOV[id].quotas.conversionsPerDay, `${id} conversions`); // rule-map: D35 effect=quota
    }
  }
});

test('4. dashboard duplicate table equals governing table tier for tier', () => {
  for (const id of TIER_IDS) {
    assert.ok(DASH[id], `dashboard missing tier ${id}`);
    assert.equal(DASH[id].quotas.queriesPerDay, GOV[id].quotas.queriesPerDay, `${id} queries`); // rule-map: D35 effect=quota
    assert.equal(DASH[id].quotas.conversionsPerDay, GOV[id].quotas.conversionsPerDay, `${id} conversions`); // rule-map: D35 effect=quota
  }
});

test('5. guardrails quota table is fenced in writing and no user path imports the package', () => { // rule-map: D35 effect=quota
  const readme = readFileSync(join(appDir, 'assistant-guardrails', 'README.md'), 'utf8');
  const quotaSrc = readFileSync(join(appDir, 'assistant-guardrails', 'src', 'quota.js'), 'utf8'); // rule-map: D35 effect=quota
  const fence = 'not wired to any user path'; // rule-map: D35 effect=quota
  assert.ok(readme.toLowerCase().includes(fence), 'README fence sentence missing'); // rule-map: D35 effect=quota
  assert.ok(quotaSrc.toLowerCase().includes(fence), 'quota.js fence sentence missing'); // rule-map: D35 effect=quota
  assert.ok(!/placeholders to be confirmed/i.test(readme), 'placeholder sentence still stands in README');

  const offenders = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const full = join(dir, name);
      const st = statSync(full);
      if (st.isDirectory()) {
        if (name === 'node_modules' || name === '.git') continue;
        walk(full);
        continue;
      }
      if (!/\.(mjs|js|cjs)$/.test(name)) continue;
      const rel = full.slice(appDir.length + 1).replaceAll('\\', '/');
      const text = readFileSync(full, 'utf8');
      const importsQuota = /from\s+['"][^'"]*assistant-guardrails\/src\/quota\.js['"]/.test(text) // rule-map: D35 effect=quota
        || (rel.startsWith('assistant-guardrails/') && /from\s+['"][^'"]*\/quota\.js['"]/.test(text)); // rule-map: D35 effect=quota
      if (!importsQuota) continue;
      const ownPackage = rel.startsWith('assistant-guardrails/');
      if (!ownPackage) offenders.push(rel);
    }
  };
  walk(appDir);
  assert.deepEqual(offenders, [], `user path imports assistant-guardrails quota: ${offenders.join(', ')}`); // rule-map: D35 effect=quota
});

test('6. stablecoin prices print only with named proof in slot record, else absent from terms and FAQ (adapted: stablecoin lines lived in the removed pricing block)', () => {
  const namedProof = process.env.GOAT_STABLECOIN_CHECKOUT_PROOF_HEAD;
  assert.ok(!namedProof, 'no proof may be invented in a test run');
  for (const [name, clause] of [['terms', termsClause], ...faqClauses.map((c, i) => [`faq${i}`, c])]) {
    assert.ok(clause, `${name} has no Daily quotas sentence`); // rule-map: D35 effect=quota
    assert.ok(!/stablecoin|\bUSDT\b|\bUSDC\b|\bbachs\b/i.test(clause), `${name} prints stablecoin price copy`);
  }
});

const DAY = 24 * 60 * 60 * 1000;
test('7. JJC agreement: second JJC checkout inside 7 days refuses by same reason in all three copies, at 7 days or later none refuses for that reason', async () => {
  const T0 = Date.UTC(2026, 11, 16, 7, 0, 0);
  const reason = 'jjc_once_per_7_days';

  // Copy 1: backend/platform/src/billing.js (governing copy named in slot record)
  {
    let t = T0;
    const b = createBillingStub();
    const first = b.startCheckout({ userId: 'u1', tier: 'jjc', reference: 'r1', amountMinor: 20000, currency: 'NGN', rail: 'local', now: t });
    assert.equal(first.ok, true, JSON.stringify(first));
    t += 2 * DAY;
    const second = b.startCheckout({ userId: 'u1', tier: 'jjc', reference: 'r2', amountMinor: 20000, currency: 'NGN', rail: 'local', now: t });
    assert.equal(second.ok, false); assert.equal(second.reason, reason);
    t += 5 * DAY; // exactly 7 days after the first
    const later = b.startCheckout({ userId: 'u1', tier: 'jjc', reference: 'r3', amountMinor: 20000, currency: 'NGN', rail: 'local', now: t });
    assert.notEqual(later.reason, reason); assert.equal(later.ok, true, JSON.stringify(later));
  }

  // Copy 2: app/payments/payments.mjs
  {
    let t = T0;
    const pay = createPayments({ now: () => t, webhookSecret: 'fake_not_a_real_test_secret', confirmSecret: 'test-confirm-secret' });
    const first = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
    assert.equal(first.ok, true, JSON.stringify(first));
    t += 2 * DAY;
    const second = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
    assert.equal(second.ok, false); assert.equal(second.reason, reason);
    t += 5 * DAY; // exactly 7 days after the first
    const later = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
    assert.notEqual(later.reason, reason); assert.equal(later.ok, true, JSON.stringify(later));
  }

  // Copy 3: app/public-app/local-services.mjs
  {
    let t = T0;
    const db = createLocalDb({ path: null });
    const prices = { jjc: [{ days: 1, naira: 200 }], 'obong-owo': [{ days: 7, naira: 1899 }], odogwu: [{ days: 1, naira: 599 }], 'free-trial': [{ days: 1, naira: 0 }] };
    const pay = createLocalPayments({ db, prices, now: () => t });
    const first = pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack' });
    assert.equal(first.ok, true, JSON.stringify(first));
    t += 2 * DAY;
    const second = pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack' });
    assert.equal(second.ok, false); assert.equal(second.reason, reason);
    t += 5 * DAY; // exactly 7 days after the first
    const later = pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack' });
    assert.notEqual(later.reason, reason); assert.equal(later.ok, true, JSON.stringify(later));
  }
});

test('8. quota exhausted at printed number and not before, reset at Lagos midnight, conversion charged on any attempt', async () => { // rule-map: D35 effect=quota
  const { createApp } = await import('../../public-app/server.mjs');
  let t = Date.parse('2026-12-16T12:00:00Z'); // 13:00 WAT, Lagos day 2026-12-16
  const server = createApp({ now: () => new Date(t), env: {}, boardDir: '/nonexistent' });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const post = (p, body, token) => fetch(base + p, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body || {}),
  }).then((r) => r.json());
  const get = (p, token) => fetch(base + p, { headers: { authorization: `Bearer ${token}` } }).then((r) => r.json());
  const chat = (token, message, action) => post('/api/chat', { message, ...(action ? { action } : {}) }, token);
  try {
    for (const [tier, days] of [['jjc', 1], ['obong-owo', 7], ['odogwu', 1]]) {
      const qLimit = GOV[tier].quotas.queriesPerDay; // rule-map: D35 effect=quota
      const cLimit = GOV[tier].quotas.conversionsPerDay; // rule-map: D35 effect=quota
      const email = `quota-${tier}@example.com`; // rule-map: D35 effect=quota
      const reg = await post('/api/auth/register', { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
      assert.ok(reg.token, JSON.stringify(reg));
      const co = await post('/api/payments/checkout', { tier, days, provider: 'paystack' }, reg.token);
      assert.equal(co.ok, true, JSON.stringify(co));
      const sim = await post('/api/payments/simulate-success', { reference: co.checkout.reference });
      assert.equal(sim.entitlementGranted, true, JSON.stringify(sim));

      for (let i = 0; i < qLimit; i += 1) {
        const r = await chat(reg.token, `q${i}`);
        assert.equal(r.ok, true, `${tier} query ${i + 1} of ${qLimit} refused: ${JSON.stringify(r)}`);
      }
      const over = await chat(reg.token, 'one too many');
      assert.equal(over.ok, false); assert.equal(over.reason, 'quota_exceeded'); // rule-map: D35 effect=quota

      // Conversion is charged on any attempt: even an unparseable convert message charges one.
      for (let i = 0; i < cLimit; i += 1) {
        const r = await chat(reg.token, `not a slip ${i}`, 'convert');
        assert.equal(r.ok, true, `${tier} conversion ${i + 1} of ${cLimit} refused: ${JSON.stringify(r)}`);
      }
      const overC = await chat(reg.token, 'not a slip over', 'convert');
      assert.equal(overC.ok, false); assert.equal(overC.reason, 'quota_exceeded'); // rule-map: D35 effect=quota
      const d = await get('/api/dashboard', reg.token);
      assert.equal(d.subscription.meters.queries.used, qLimit);
      assert.equal(d.subscription.meters.conversions.used, cLimit);

      // Cross Lagos midnight (UTC+1): next day resets the metered counts.
      // The session idle window is shorter than the 11 hour gap, so sign in again.
      t = Date.parse('2026-12-16T23:00:05Z'); // 00:00:05 WAT on 17 December 2026
      const signin = await post('/api/auth/login', { email, password: 'password123' });
      assert.ok(signin.token, JSON.stringify(signin));
      const fresh = await chat(signin.token, 'new day');
      assert.equal(fresh.ok, true, `${tier} after Lagos midnight refused: ${JSON.stringify(fresh)}`);
      const d2 = await get('/api/dashboard', signin.token);
      assert.equal(d2.subscription.meters.queries.used, 1);
      // Move the clock back for the next tier's run starting 13:00 WAT.
      t = Date.parse('2026-12-16T12:00:00Z');
    }
  } finally {
    server.close();
  }
});

test('9. checkout sheet prints no limit absent from governing table and JJC rule (adapted: sheet is removed with the pricing block, so terms and FAQ are checked)', () => { // rule-map: D35 effect=quota
  for (const [name, clause] of [['terms', termsClause], ...faqClauses.map((c, i) => [`faq${i}`, c])]) {
    assert.ok(clause, `${name} has no Daily quotas sentence`); // rule-map: D35 effect=quota
    const low = deaccent(clause);
    assert.ok(!/unlimited|generous/.test(low.replace(/no tier is unlimited/g, '')), `${name} prints an unproven or vague limit`); // rule-map: D35 effect=quota
    assert.match(low, /once per identity per 7 days/, `${name} omits the JJC once per identity per 7 days rule`);
    const nums = [...clause.matchAll(/\b(\d+)\s+(queries|conversions?)\s+per\s+day\b/gi)].map((m) => Number(m[1]));
    assert.ok(nums.length > 0, `${name} prints no quota numbers`); // rule-map: D35 effect=quota
    const allowed = new Set(TIER_IDS.flatMap((id) => [GOV[id].quotas.queriesPerDay, GOV[id].quotas.conversionsPerDay])); // rule-map: D35 effect=quota
    for (const n of nums) assert.ok(allowed.has(n), `${name} prints ${n}, absent from governing table`);
  }
});

test('10. standalone terms page and its source print governing quota numbers per day, no Bachs crypto line (lane 4412 fix)', () => { // rule-map: D35 effect=quota
  const surfaces = [
    ['terms.html', readFileSync(join(here, '..', 'terms.html'), 'utf8')],
    ['TERMS-DRAFT.md', readFileSync(join(appDir, 'legal', 'TERMS-DRAFT.md'), 'utf8')],
  ];
  for (const [name, text] of surfaces) {
    const low = deaccent(text);
    assert.ok(!low.includes('bachs'), `${name} still names Bachs`);
    assert.ok(!/supported crypto/.test(low), `${name} still offers supported crypto payment`);
    assert.ok(!low.includes('quotas are stated per tier'), `${name} states quotas with no numbers`); // rule-map: D35 effect=quota
    for (const id of TIER_IDS) {
      const seg = tierSegments(low, TIER_LABELS[id]).join(' ');
      assert.ok(seg, `${name} omits ${id}`);
      assert.ok(seg.includes(`${GOV[id].quotas.queriesPerDay} queries per day`), `${name} ${id} queries number wrong or missing`); // rule-map: D35 effect=quota
      assert.ok(seg.includes(`${GOV[id].quotas.conversionsPerDay} conversion`), `${name} ${id} conversions number wrong or missing`); // rule-map: D35 effect=quota
      assert.ok(/conversions? per day/.test(seg), `${name} ${id} conversions lack per day`);
    }
  }
});

test('11. JJC seven day rule prints as its own pass sentence, never as a conversion limit (lane 4412 fix)', () => { // rule-map: D35 effect=quota
  for (const [name, clause] of [['terms', termsClause], ...faqClauses.map((c, i) => [`faq${i}`, c])]) {
    const low = deaccent(clause);
    assert.ok(!/conversion per day, once per identity/.test(low), `${name} reads the seven day rule as a conversion limit`); // rule-map: D35 effect=quota
    assert.match(low, /jjc pass can be bought once per identity per 7 days/, `${name} omits the JJC pass sentence`);
  }
});
