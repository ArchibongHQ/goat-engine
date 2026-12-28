import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SUPPORT_ARTICLES, SUPPORT_MACROS, SUPPORT_TAGS, SATISFACTION_QUESTION, REPORT_PROBLEM } from '../src/articles.mjs';

test('Q31 eleven articles, each tagged and slugged', () => {
  assert.equal(SUPPORT_ARTICLES.length, 11);
  for (const a of SUPPORT_ARTICLES) {
    assert.ok(SUPPORT_TAGS.includes(a.tag), a.title);
    assert.match(a.slug, /^[a-z0-9-]+$/);
    assert.ok(a.body.length > 40);
  }
  assert.equal(new Set(SUPPORT_ARTICLES.map((a) => a.slug)).size, 11);
});
test('Q31 macros tagged, satisfaction and report shape', () => {
  assert.ok(SUPPORT_MACROS.length >= 6);
  for (const m of SUPPORT_MACROS) assert.ok(SUPPORT_TAGS.includes(m.tag), m.id);
  assert.deepEqual([...SATISFACTION_QUESTION.answers], ['yes', 'partly', 'no']);
  assert.equal(REPORT_PROBLEM.paymentReferenceRequiredFor, 'payment');
});
test('Q31 no never-say or credential asks in support copy', () => {
  const all = JSON.stringify([SUPPORT_ARTICLES, SUPPORT_MACROS]).toLowerCase();
  for (const bad of ['guaranteed win', 'sure odds', 'banker', 'send your password', 'send card details,']) {
    assert.ok(!all.includes(bad), bad);
  }
});
