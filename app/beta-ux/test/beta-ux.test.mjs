import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { TIERS, COUNTRIES, STATES, EVENTS, CONSENT, billingTrustCopy, pendingCopy, trialPick, shareCard, isCountryAllowed, claimsPolicy, neverList } from '../ux-core.mjs';

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const css = readFileSync(new URL('../tokens.css', import.meta.url), 'utf8');

// Test-change-reason: Peter's correction of 20 Dec 2026 makes the
// 3 odds slip code, shown one time only, the only Free Trial value.
test('onboarding trial code is one time only, no card first', () => {
  const p = trialPick({ signedUpAt: '2026-12-16T08:00:00+01:00' });
  assert.equal(p.shownImmediately, true);
  assert.equal(p.cardRequired, false);
  assert.match(html, /Your Free Trial 3 odds code/);
});

test('billing trust states no auto-renew plainly', () => {
  assert.match(billingTrustCopy(), /does not auto-renew/i);
  assert.match(billingTrustCopy(), /You pay again only if you choose/i);
  assert.match(html, /does not auto-renew/i);
});

test('pending UX: confirming, reference after 2 min, never error on late webhook', () => {
  assert.match(pendingCopy(30), /Confirming your payment/);
  assert.match(pendingCopy(150), /reference/i);
  assert.match(pendingCopy(9999), /not an error|still confirming/i);
});

test('PWA manifest and service worker cache last report with stale label', () => {
  const man = JSON.parse(readFileSync(new URL('../manifest.webmanifest', import.meta.url), 'utf8'));
  assert.equal(man.display, 'standalone');
  assert.ok(man.icons.length >= 1);
  const sw = readFileSync(new URL('../service-worker.js', import.meta.url), 'utf8');
  assert.match(sw, /last-report/);
  assert.match(html, /Offline: showing your last report/);
  assert.match(html, /stale/i);
});

test('44px targets and contrast tokens', () => {
  assert.match(css, /--target-min:\s*44px/);
  assert.match(css, /min-height:\s*var\(--target-min\)/);
  // contrast pairs declared with ratios at least 4.5
  for (const m of css.matchAll(/contrast\s+([\d.]+):1/g)) assert.ok(Number(m[1]) >= 4.5, m[0]);
});

test('diacritic tier names render, ASCII ids', () => {
  const names = TIERS.map(t => t.name.normalize('NFC'));
  assert.ok(names.includes('Ọbọñg Owo'.normalize('NFC')));
  assert.ok(names.includes('Òdógwú'.normalize('NFC')));
  for (const t of TIERS) assert.match(t.id, /^[a-z0-9-]+$/);
  assert.match(html, /Ọbọñg Owo/);
  assert.match(html, /Òdógwú/);
});

test('one consent box unticked, no dark patterns', () => {
  assert.equal(CONSENT.length, 1);
  for (const c of CONSENT) assert.equal(c.defaultChecked, false);
  assert.ok(!/type="checkbox"[^>]*\bchecked\b/.test(html), 'no pre-ticked checkbox in html');
  assert.match(html, /18 or older/);
});

test('state catalogue copy complete with next action', () => {
  for (const key of ['void', 'postponed', 'code-expired', 'withheld', 'offline', 'pending-payment', 'quota-empty', 'season-break']) {
    assert.ok(STATES[key], key);
    assert.ok(STATES[key].title && STATES[key].nextAction, key);
  }
});

test('motion pause control default playing, offscreen pause, content not gated', () => {
  assert.match(html, /id="motion-pause"/);
  assert.match(html, /aria-pressed="false"/);
  assert.match(html, /IntersectionObserver/);
  assert.match(html, /data-motion="playing"/);
});

test('country gate: worldwide except blocked list', () => {
  assert.equal(isCountryAllowed('NG'), true);
  assert.equal(isCountryAllowed('GH'), true);
  assert.equal(isCountryAllowed('NGA'), false);
  assert.ok(COUNTRIES.every(c => c.status === 'open'));
  assert.match(html, /worldwide except blocked list/i);
});

test('claims policy and never list, no invented proof', () => {
  assert.match(claimsPolicy(), /minimum sample/i);
  assert.ok(neverList().some(s => /affiliate/i.test(s)));
  assert.ok(!/testimonial/i.test(html) || /no testimonials|permission/i.test(html));
  assert.ok(!/\b\d{2,}% (win|hit) rate guaranteed/i.test(html));
});

test('north-star events defined', () => {
  for (const e of ['signup_completed', 'trial_pick_viewed', 'payment_confirmed', 'first_code_copied', 'weekly_engaged_paying']) assert.ok(EVENTS.includes(e), e);
});

test('sharing card carries zero account data', () => {
  const card = shareCard({ pick: 'Example pick', email: 'a@b.c', userId: 'u1', balance: 5 });
  assert.ok(!JSON.stringify(card).includes('a@b.c'));
  assert.ok(!('userId' in card) && !('balance' in card));
});

test('live scores day one by AI search, odds alerts on roadmap', () => {
  assert.match(html, /Live scores are in this beta from day one, by AI search/i);
  assert.match(html, /not a licensed live feed/i);
  assert.match(html, /source and seen time/i);
  assert.doesNotMatch(html, /Live scores are not in this beta/i);
  assert.match(html, /Odds alerts are on the roadmap/i);
});

test('accessibility basics: lang, labels, alt, heading order, focus', () => {
  assert.match(html, /<html lang="en">/);
  assert.match(css, /:focus-visible/);
  for (const m of html.matchAll(/<img[^>]*>/g)) assert.match(m[0], /alt=/);
  for (const m of html.matchAll(/<input[^>]*id="([^"]+)"/g)) assert.ok(html.includes(`for="${m[1]}"`), 'label for ' + m[1]);
  assert.equal((html.match(/<h1/g) || []).length, 1);
});

test('legal shell drafts labelled draft, lawyer later', () => {
  for (const s of ['Privacy draft', 'Terms draft', 'Refund draft', 'Responsible betting draft']) assert.match(html, new RegExp(s));
  assert.match(html, /lawyer later/i);
  assert.doesNotMatch(html, /counsel/i);
});

test('docs exist for Q11 Q18 Q114 Q21', () => {
  for (const f of ['BETA-CUT-Q11.md', 'BASKETBALL-TRIGGER-Q18.md', 'ACQUISITION-Q114.md', 'MOAT-BILLING-Q21.md', 'SEO-UTILITY-Q113.md']) {
    assert.ok(existsSync(new URL('../docs/' + f, import.meta.url)), f);
  }
});

test('no em dash in shipping surface', () => {
  assert.ok(!html.includes('\u2014'));
  assert.ok(!css.includes('\u2014'));
});

test('reviewer: share card strips nested account data inside pick', () => {
  const card = shareCard({ pick: { label: 'Example pick', email: 'a@b.c', userId: 'u1', balance: 5 } });
  const s = JSON.stringify(card);
  assert.ok(!s.includes('a@b.c') && !s.includes('u1') && !s.includes('balance'), s);
});

test('reviewer: pending copy handles invalid wait times safely', () => {
  assert.match(pendingCopy(-5), /reference|not an error/i);
  assert.match(pendingCopy(Number.NaN), /reference|not an error/i);
  assert.match(pendingCopy(120), /reference/i);
});

test('reviewer: country allowlist normalises case and space, still fails closed', () => {
  assert.equal(isCountryAllowed(' ng '), true);
  assert.equal(isCountryAllowed('gh'), true);
  assert.equal(isCountryAllowed(null), false);
  assert.equal(isCountryAllowed('NGA'), false);
});

test('reviewer: service worker never caches a failed last report and offline miss is handled', () => {
  const sw = readFileSync(new URL('../service-worker.js', import.meta.url), 'utf8');
  assert.match(sw, /res\.ok/);
  assert.match(sw, /Offline: no saved report|status:\s*503/);
  assert.match(sw, /caches\.delete/);
});

test('reviewer: checkbox is not stretched full width, label keeps 44px target', () => {
  assert.match(css, /input\[type="checkbox"\]\{[^}]*width:\s*1\.5rem/);
  assert.match(css, /label:has\(>input\[type="checkbox"\]\)\{[^}]*min-height:\s*var\(--target-min\)/);
});

test('reviewer: beta-ux tests are wired into app CI test command', () => {
  const pkg = JSON.parse(readFileSync(new URL('../../package.json', import.meta.url), 'utf8'));
  assert.match(pkg.scripts['test:liveproof'], /beta-ux\/test\/\*\.mjs/);
});
