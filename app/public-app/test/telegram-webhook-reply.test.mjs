// Lane 4566 slice A, from lane 4563: a handled webhook reply must be
// sent to the update chat through the bot send path, with a positive
// message_id receipt, or the failure named and never read as sent.
// Offline only: fetch is injected, the token below is a synthetic
// fixture, no Telegram call leaves this test.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const SECRET = 'local-test-secret';
// Synthetic fixture token, not a credential.
const TOKEN = 'synthetic-fixture-token';

function harness({ env = {}, fetchImpl } = {}) {
  const server = createApp({
    now: () => new Date('2026-12-28T03:00:00Z'),
    env: { GOAT_TELEGRAM_WEBHOOK_SECRET: SECRET, ...env },
    fetchImpl, boardDir: '/nonexistent',
  });
  return {
    server,
    async start() {
      await new Promise((r) => server.listen(0, '127.0.0.1', r));
      this.base = `http://127.0.0.1:${server.address().port}`;
      return this.base;
    },
  };
}
const hook = (base, update) => fetch(`${base}/api/telegram/webhook`, {
  method: 'POST',
  headers: { 'content-type': 'application/json', 'x-telegram-bot-api-secret-token': SECRET },
  body: JSON.stringify(update),
});
const update = (id) => ({
  update_id: id,
  message: { from: { id: 333, username: 'hookuser' }, chat: { id: 333, type: 'private' }, text: '/account' },
});
const okFetch = (calls) => async (url, opts) => {
  calls.push({ url: String(url), body: JSON.parse(opts.body) });
  return { ok: true, status: 200, json: async () => ({ ok: true, result: { message_id: 4242 } }) };
};

test('handled webhook reply is sent to the update chat with a message_id receipt', async () => {
  const calls = [];
  const h = harness({ env: { TELEGRAM_BOT_TOKEN: TOKEN }, fetchImpl: okFetch(calls) });
  const base = await h.start();
  try {
    const r = await (await hook(base, update(9101))).json();
    assert.equal(r.action, 'handled');
    assert.equal(calls.length, 1);
    assert.match(calls[0].url, /api\.telegram\.org\/bot.+\/sendMessage$/);
    assert.equal(calls[0].body.chat_id, 333);
    assert.equal(calls[0].body.text, r.reply);
    assert.deepEqual(r.replyDelivery, { sent: true, messageId: 4242, chatId: 333 });
    assert.doesNotMatch(JSON.stringify(r), new RegExp(TOKEN));
    // Duplicate update sends nothing twice.
    const dup = await (await hook(base, update(9101))).json();
    assert.equal(dup.action, 'duplicate-ignored');
    assert.equal(calls.length, 1);
  } finally { h.server.close(); }
});

test('no token configured sends nothing and names the reason', async () => {
  const calls = [];
  const h = harness({ fetchImpl: okFetch(calls) });
  const base = await h.start();
  try {
    const r = await (await hook(base, update(9102))).json();
    assert.equal(r.action, 'handled');
    assert.equal(calls.length, 0);
    assert.equal(r.replyDelivery.sent, false);
    assert.equal(r.replyDelivery.reason, 'telegram_sender_not_configured');
  } finally { h.server.close(); }
});

test('api refusal and network error name the failure, never read as sent', async () => {
  const refused = harness({
    env: { TELEGRAM_BOT_TOKEN: TOKEN },
    fetchImpl: async () => ({ ok: false, status: 403, json: async () => ({ ok: false, description: 'bot was blocked' }) }),
  });
  const base = await refused.start();
  try {
    const r = await (await hook(base, update(9103))).json();
    assert.equal(r.replyDelivery.sent, false);
    assert.match(r.replyDelivery.reason, /telegram_send_refused/);
    assert.doesNotMatch(JSON.stringify(r), new RegExp(TOKEN));
  } finally { refused.server.close(); }

  const down = harness({
    env: { TELEGRAM_BOT_TOKEN: TOKEN },
    fetchImpl: async () => { throw new Error('socket hang up'); },
  });
  const base2 = await down.start();
  try {
    const r = await (await hook(base2, update(9104))).json();
    assert.equal(r.replyDelivery.sent, false);
    assert.equal(r.replyDelivery.reason, 'telegram_send_network_error');
  } finally { down.server.close(); }
});
