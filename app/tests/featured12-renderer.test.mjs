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
