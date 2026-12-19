// Q61 dedupe regression proof. Fake signals only, no user data.
// One source: admin table and signal ladder live in app/abuse/rules.mjs.
// Thresholds and actions are pinned verbatim from before the dedupe, so
// this refactor cannot quietly change enforcement. Unifying the two
// tables into one threshold set is a separate decision, not done here.
import test from 'node:test';
import assert from 'node:assert/strict';
import { ABUSE_RULES, ABUSE_ACTIONS, SIGNAL_ABUSE_RULES, evaluateAbuse } from '../rules.mjs';
import { ABUSE_RULES as ADMIN_RULES } from '../../admin-ui/server.mjs';
import { ABUSE_RULES as QQUEUE_RULES, evaluateAbuse as qqueueEvaluate } from '../../qqueue/ai-security/src/abuse.mjs';

test('Q61 admin and qqueue read the one canonical source', () => {
  assert.equal(ADMIN_RULES, ABUSE_RULES);
  assert.equal(QQUEUE_RULES, SIGNAL_ABUSE_RULES);
  assert.equal(qqueueEvaluate, evaluateAbuse);
});

test('Q61 admin rules unchanged: ids, thresholds, actions, owner', () => {
  assert.deepEqual(ABUSE_RULES.map((r) => [r.id, r.threshold, r.action]), [
    ['trial-farming', 3, 'throttle'],
    ['jjc-repeat', 2, 'warn'],
    ['card-testing', 5, 'suspend'],
    ['scrapers', 100, 'throttle'],
    ['hammering', 300, 'throttle'],
  ]);
  for (const rule of ABUSE_RULES) {
    assert.equal(rule.owner, 'Peter Archibong (ArchibongHQ)', rule.id);
    assert.ok(ABUSE_ACTIONS.includes(rule.action), rule.id);
    assert.ok(Object.isFrozen(rule), rule.id);
  }
  assert.deepEqual([...ABUSE_ACTIONS], ['warn', 'throttle', 'suspend']);
});

test('Q61 signal ladder unchanged on fake abuse signals', () => {
  assert.deepEqual(SIGNAL_ABUSE_RULES.map((r) => [r.id, r.signal, r.threshold, r.action]), [
    ['scrape-burst', 'requestsPerMinute', 120, 'throttle'],
    ['scrape-sustained', 'requestsPerMinute', 600, 'suspend'],
    ['credential-stuffing', 'failedLoginsPerHour', 20, 'challenge'],
    ['multi-account', 'accountsPerDevice', 4, 'challenge'],
    ['chat-flood', 'chatMessagesPerMinute', 30, 'throttle'],
    ['prompt-attack-repeat', 'injectionAttemptsPerDay', 10, 'suspend'],
    ['chargeback-abuse', 'chargebacks', 2, 'ban'],
  ]);
  assert.deepEqual(evaluateAbuse({}), { action: 'allow', hits: [] });
  assert.deepEqual(evaluateAbuse({ requestsPerMinute: 119 }), { action: 'allow', hits: [] });
  assert.deepEqual(evaluateAbuse({ requestsPerMinute: 200 }),
    { action: 'throttle', hits: ['scrape-burst'] });
  assert.deepEqual(evaluateAbuse({ requestsPerMinute: 700, failedLoginsPerHour: 50 }),
    { action: 'suspend', hits: ['scrape-burst', 'scrape-sustained', 'credential-stuffing'] });
  // Gated money-phase rule stays excluded, as before.
  assert.deepEqual(evaluateAbuse({ chargebacks: 5 }), { action: 'allow', hits: [] });
});
