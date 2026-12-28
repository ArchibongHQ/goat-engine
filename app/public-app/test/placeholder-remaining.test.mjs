// Lane 4588: the last five placeholder success sites read honest.
// Nothing queued, no model answer, auth not wired, no checkout
// address and no community must never read as success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { umamiEvent } from '../../beta-gaps/gaps.mjs';
import { createChatAgent } from '../../infra-orchestration/core.mjs';
import { createLocalPayments } from '../local-services.mjs';
import { PLACEHOLDER_CENSUS, scanPlaceholderSuccess, comparePlaceholderCensus } from '../placeholder-census.mjs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

test('umami consent event queues nothing and says so', () => {
  const r = umamiEvent({ consent: true, name: 'board_view' });
  assert.equal(r.sent, false);
  assert.equal(r.queued, false);
  assert.equal(r.reason, 'analytics_not_configured');
});

test('chat with no provider answer is not ok', async () => {
  const chat = createChatAgent({
    checkBilling: () => ({ ok: true }),
    providers: {},
    logger: { info() {} },
  });
  const r = await chat.turn({ userId: 'u1', tier: 'odogwu', countryCode: 'NG', message: 'hello' });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'model_not_configured');
  assert.equal(r.provider, null);
});

test('local checkout returns no placeholder address and not ok', () => {
  const db = { data: { checkouts: [] }, audit() {} };
  const payments = createLocalPayments({ db, prices: { jjc: [{ days: 1, naira: 200 }] } });
  const r = payments.startCheckout({ userId: 'u1', tier: 'jjc', days: 1 });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'payments_not_configured');
  assert.equal(r.hostedCheckoutUrl, null);
  assert.equal(r.entitlementGranted, false);
});

test('census frozen list is empty and scan finds no site', () => {
  assert.deepEqual(PLACEHOLDER_CENSUS, {});
  const appRoot = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
  const actual = scanPlaceholderSuccess(appRoot);
  assert.deepEqual(actual, {});
  assert.deepEqual(comparePlaceholderCensus(actual, PLACEHOLDER_CENSUS), { added: [], removed: [] });
});
