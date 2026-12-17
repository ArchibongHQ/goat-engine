// Linked bot parity proof against the real public-app store, local
// only. Same account, plan, quota and history as web; wrong Telegram
// user rejected; unlink and relink work.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createLocalDb, createLocalAuth, createLocalPayments } from '../../public-app/local-services.mjs';
import { createVendorClients } from '../../public-app/vendors.mjs';
import { createChatTelegram } from '../../public-app/chat-telegram.mjs';
import { PRICES } from '../../public-app/server.mjs';
import { createLinkedBot } from '../src/linked.js';

test('linked bot shares web account, plan, quota, history; wrong user rejected', async () => {
  let t = Date.parse('2026-12-16T12:00:00Z');
  const now = () => t;
  const db = createLocalDb();
  const auth = createLocalAuth({ db, now });
  const payments = createLocalPayments({ db, prices: PRICES, now });
  const vendors = createVendorClients({ env: {} });
  const chatTelegram = createChatTelegram({ db, payments, vendors, now });
  const bot = createLinkedBot({ chatTelegram });

  const reg = auth.register({ email: 'bot@example.com', password: 'password123', ageDeclared18: true });
  const co = payments.startCheckout({ userId: reg.user.id, tier: 'jjc', days: 1, provider: 'paystack' });
  assert.equal(payments.simulateProviderSuccess(co.checkout.reference).entitlementGranted, true);

  assert.match(await bot.handle({ telegramUserId: 42, handle: '@botuser', text: 'hi' }), /not linked/i);
  const start = chatTelegram.linkStart(reg.user.id);
  const linked = await bot.handle({ telegramUserId: 42, handle: '@botuser', text: `/link ${start.linkCode}` });
  assert.match(linked, /Linked/); assert.match(linked, /JJC/); assert.match(linked, /10 of 10 queries/);
  // Wrong Telegram user cannot reuse the code or read the account.
  assert.match(await bot.handle({ telegramUserId: 99, handle: '@stranger', text: `/link ${start.linkCode}` }), /not recognised/i);
  assert.match(await bot.handle({ telegramUserId: 99, handle: '@stranger', text: '/account' }), /not linked/i);
  // JJC delay queues, then answers after 60 seconds.
  const queued = await bot.handle({ telegramUserId: 42, handle: '@botuser', text: 'best market?' });
  assert.match(queued, /60 seconds/);
  const jobId = queued.match(/job_[a-f0-9]+/)[0];
  assert.match(await bot.handle({ telegramUserId: 42, handle: '@botuser', text: `/status ${jobId}` }), /Still queued/);
  t += 60000;
  assert.match(await bot.handle({ telegramUserId: 42, handle: '@botuser', text: `/status ${jobId}` }), /Local placeholder/);
  // Quota and history are the web ones.
  assert.match(await bot.handle({ telegramUserId: 42, handle: '@botuser', text: '/account' }), /9 of 10 queries left/);
  assert.equal(chatTelegram.history(reg.user.id).length, 1);
  assert.equal(chatTelegram.quotaView(reg.user.id, 'jjc').queries.used, 1);
  // Unlink via bot, relink from web code.
  assert.match(await bot.handle({ telegramUserId: 42, handle: '@botuser', text: '/unlink' }), /Unlinked/);
  assert.match(await bot.handle({ telegramUserId: 42, handle: '@botuser', text: '/account' }), /not linked/i);
  const again = chatTelegram.linkStart(reg.user.id);
  assert.match(await bot.handle({ telegramUserId: 42, handle: '@botuser', text: `/link ${again.linkCode}` }), /Linked/);
});
