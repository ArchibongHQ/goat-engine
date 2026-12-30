// Q46 safe rendering wired into the announcements page: operator
// text goes through renderSafeMarkdown on the page subscribers
// read, not only in the ai-security unit tests.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { communityPage } from '../refill2.mjs';

const page = (body) => communityPage([
  { id: 'a1', date: '2026-12-19', title: 'Update', body },
]);

test('Q46 external image stripped, external link keeps label only', () => {
  const html = page('Look ![chart](https://evil.example/x.png) and [claim](https://evil.example/win) now');
  assert.doesNotMatch(html, /<img/);
  assert.doesNotMatch(html, /evil\.example/);
  assert.match(html, /claim/);
});

test('Q46 own domain and own site links stay live', () => {
  const html = page('See [board](https://usedefter.app/board) and [help](/help)');
  assert.match(html, /<a href="https:\/\/usedefter\.app\/board" rel="noopener noreferrer nofollow" target="_blank">board<\/a>/);
  assert.match(html, /<a href="\/help">help<\/a>/);
});

test('Q46 script text escaped, javascript link keeps label only', () => {
  const html = page('<script>alert(1)</script> [tap](javascript:alert(1))');
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /javascript:/);
  assert.match(html, /tap/);
});

test('Q46 markdown bold renders, default page still lists announcements', () => {
  assert.match(page('Board is **ready**'), /<strong>ready<\/strong>/);
  assert.match(communityPage(), /Announcements/);
  assert.match(communityPage(), /Local beta build/);
});

test('Q46 backslash and protocol-relative links keep label only', () => {
  // Browsers resolve a slash-backslash target as protocol-relative,
  // so it must never mint a live external link.
  const html = page('Tap [x](/\\evil.example/phish) and [y](//evil.example/phish) now');
  assert.doesNotMatch(html, /evil\.example/);
  assert.match(html, /Tap x and y now/);
});
