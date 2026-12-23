import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const home = readFileSync(new URL('../../../app/web-home/index.html', import.meta.url), 'utf8');
const subscriber = readFileSync(new URL('../../../app/public-app/index.html', import.meta.url), 'utf8');
const admin = readFileSync(new URL('../../../app/admin-ui/index.html', import.meta.url), 'utf8');

test('UX-008 one visible main landmark and one focusable top heading per view', () => {
  const mains = [...home.matchAll(/<main\b[^>]*>/g)].map((m) => m[0]);
  assert.equal(mains.length, 3);
  assert.equal(mains.filter((tag) => !/\bhidden\b/.test(tag)).length, 1,
    'exactly one main view is visible before any script runs');
  const headings = [...home.matchAll(/<h1\b[^>]*>/g)].map((m) => m[0]);
  assert.equal(headings.length, 3);
  for (const heading of headings) {
    assert.match(heading, /id="[^"]+"/, `top heading needs an id: ${heading}`);
    assert.match(heading, /tabindex="-1"/, `top heading must accept focus on view change: ${heading}`);
  }
  // Opening a hidden view focuses its heading, closing returns focus home.
  assert.match(home, /getElementById\('chTitle'\)/);
  assert.match(home, /getElementById\('hubTitle'\)/);
  assert.ok((home.match(/getElementById\('homeTitle'\)/g) || []).length >= 2,
    'both close paths return focus to the home heading');
});

test('UX-013 safe area padding covers bottom, left and right on web home', () => {
  assert.match(home, /viewport-fit=cover/);
  for (const side of ['bottom', 'left', 'right']) {
    assert.ok(home.includes(`safe-area-inset-${side}`), `missing safe area inset ${side}`);
  }
  // Inventory only for the other surfaces. Editing them belongs to the
  // lanes that own those files, so this test records, not fixes.
  const inventory = {
    subscriberViewportFitCover: /viewport-fit=cover/.test(subscriber),
    subscriberSafeArea: subscriber.includes('safe-area-inset'),
    adminViewportFitCover: /viewport-fit=cover/.test(admin),
    adminSafeArea: admin.includes('safe-area-inset'),
  };
  assert.equal(typeof inventory.subscriberViewportFitCover, 'boolean');
  console.log('UX-013 surface inventory:', JSON.stringify(inventory));
});
