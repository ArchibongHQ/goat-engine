// Lane1183 Free Trial truthful terms surfaces.
// Every user-facing Free Trial wording surface in this tree must
// state the B8 rule: one coded opportunity total, days with no
// code before the first coded day do not consume it, the first
// coded day is the only reveal chance expiring at the end of
// that Lagos board date, a missed coded day has no second
// chance, and a same-date replacement is the same coded day.
// Misleading one-day, next-day, and daily-pick wording is banned
// on these surfaces.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const APP = join(import.meta.dirname, '..', '..');
const read = (rel) => readFileSync(join(APP, rel), 'utf8')
  .replace(/\s+/g, ' ');

const SURFACES = [
  'web-home/index.html',
  'web-home/terms.html',
  'legal/TERMS-DRAFT.md',
  'public-app/index.html',
  'public-app/server.mjs',
  'public-app/board-feed.mjs',
  'board-product/src/index.js',
  'beta-ux/index.html',
  'beta-ux/ux-core.mjs',
  'user-dashboard/dashboard-core.mjs',
  'email/src/email.js',
  'public-app/openapi.mjs',
  'admin-ui/server.mjs',
  'public-app/app.js',
  'public-app/first-run.mjs',
  'liveproof-promises/promises.mjs',
  'beta-ops/src/routes.mjs',
  'beta-ops/openapi.json',
];

const BANNED = [
  /one day only/i,
  /valid (for )?only one day/i,
  /next-day 3/i,
  /next day(?:'|&#x27;)s strongest/i,
  /1 day Free Trial/i,
  /one-day Free Trial/i,
  /queued daily pick/i,
  /revealed in the app on the next board day/i,
  /carry ?over to (?:another|the next)/i,
];

test('every Free Trial surface states one coded opportunity total', () => {
  for (const rel of SURFACES) {
    const text = read(rel);
    assert.match(text, /one coded (?:3 odds )?Free Trial opportunity in total|one coded 3 odds opportunity in total/i, rel);
    assert.match(text, /first coded day is your only chance to reveal it/i, rel);
    assert.match(text, /expires at the end of that Lagos board date/i, rel);
  }
});

test('no Free Trial surface carries misleading duration wording', () => {
  for (const rel of SURFACES) {
    const text = read(rel);
    for (const pattern of BANNED) {
      assert.doesNotMatch(text, pattern, `${rel} ${pattern}`);
    }
  }
});

test('terms surfaces state the full B8 rule', () => {
  for (const rel of ['web-home/terms.html', 'legal/TERMS-DRAFT.md',
    'web-home/index.html']) {
    const text = read(rel);
    assert.match(text, /withheld, empty, unknown, or identity-unbound days before your first coded day do not use it up/i, rel);
    assert.match(text, /if you miss that day, there is no second chance/i, rel);
    assert.match(text, /replacement board on the same date is the same coded day/i, rel);
  }
});
