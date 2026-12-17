// CP-05 Telegram converter bot, 18 Dec 2026: /convert on the linked
// dispatch. Same account quota as web, charged on any attempt, bad
// input and link-only targets burn nothing, group replies keep the
// chat id, paused and excluded owners never reach conversion.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createChatTelegram } from '../chat-telegram.mjs';

function harness({ tier = 'jjc', converter = null } = {}) {
  const t = Date.parse('2026-12-18T12:00:00Z'); // 13:00 WAT
  const db = {
    data: { users: [{ id: 'u1', email: 'u1@example.com', telegramId: '42' }] },
    audit() {}, save() {},
  };
  const svc = createChatTelegram({
    db,
    payments: { entitlementFor: () => (tier ? { tier } : null) },
    vendors: { ai: { chat: async () => ({ mode: 'x', reply: 'y' }) },
      errors: { capture: async () => {} } },
    now: () => t,
    ...(converter ? { telegramConverter: converter } : {}),
  });
  return { db, svc };
}

const LEGS = '/convert Bet9ja\nsr:match:101 | 1x2 | Home';

test('linked /convert runs, charges quota once, reply is honest', async () => {
  const { db, svc } = harness();
  const reply = await svc.handleTelegramText({ telegramUserId: 42, text: LEGS });
  assert.match(reply, /Bet9ja/);
  assert.match(reply, /No code was minted/);
  assert.match(reply, /0 of 1 conversions left/);
  assert.equal(svc.quotaView('u1', 'jjc').conversions.used, 1);
  assert.equal(db.data.historyEvents.filter((e) => e.kind === 'conversion').length, 1);
  // JJC has one conversion a day: the second attempt is refused free.
  const again = await svc.handleTelegramText({ telegramUserId: 42, text: LEGS });
  assert.match(again, /quota|left/i);
  assert.equal(svc.quotaView('u1', 'jjc').conversions.used, 1);
});

test('bad input, Betway and a bare code burn no quota', async () => {
  const { svc } = harness();
  for (const text of ['/convert', '/convert Betway\nsr:match:1 | 1x2 | Home',
    '/convert Bet9ja ABC123', '/convert Nope\nsr:match:1 | 1x2 | Home']) {
    const reply = await svc.handleTelegramText({ telegramUserId: 42, text });
    assert.match(reply, /No conversion quota was used/);
  }
  assert.equal(svc.quotaView('u1', 'jjc').conversions.used, 0);
});

test('unlinked, paused, excluded and Free Trial never convert', async () => {
  const { db, svc } = harness();
  assert.match(await svc.handleTelegramText({ telegramUserId: 99, text: LEGS }), /not linked/i);
  db.data.users[0].paused = true;
  assert.match(await svc.handleTelegramText({ telegramUserId: 42, text: LEGS }), /paused/i);
  db.data.users[0].paused = false;
  db.data.users[0].excluded = true;
  assert.match(await svc.handleTelegramText({ telegramUserId: 42, text: LEGS }), /self-excluded/i);
  assert.equal(svc.quotaView('u1', 'jjc').conversions.used, 0);

  const free = harness({ tier: null });
  const reply = await free.svc.handleTelegramText({ telegramUserId: 42, text: LEGS });
  assert.match(reply, /does not include conversion|subscribe/i);
  assert.equal(free.svc.quotaView('u1', 'free-trial').conversions.used, 0);
});

test('a converter failure still charges the attempt and says so', async () => {
  const { svc } = harness({ converter: async () => { throw new Error('boom'); } });
  const reply = await svc.handleTelegramText({ telegramUserId: 42, text: LEGS });
  assert.match(reply, /could not be completed/);
  assert.match(reply, /quota was charged/);
  assert.equal(svc.quotaView('u1', 'jjc').conversions.used, 1);
});

test('group webhook keeps the chat id so the reply lands in the group', async () => {
  const { svc } = harness({ tier: 'odogwu' });
  const r = await svc.handleWebhookUpdate({
    update_id: 7001,
    message: { from: { id: 42, username: 'botuser' }, chat: { id: -100123, type: 'supergroup' },
      text: '/convert@DefterBot BetKing\nsr:match:101 | 1x2 | Home' },
  });
  assert.equal(r.status, 200);
  assert.equal(r.chatId, -100123);
  assert.match(r.reply, /BetKing/);
  const dupe = await svc.handleWebhookUpdate({
    update_id: 7001,
    message: { from: { id: 42 }, chat: { id: -100123 }, text: LEGS },
  });
  assert.equal(dupe.action, 'duplicate-ignored');
  assert.equal(svc.quotaView('u1', 'odogwu').conversions.used, 1);
});

test('/help names /convert', async () => {
  const { svc } = harness();
  assert.match(await svc.handleTelegramText({ telegramUserId: 42, text: '/help' }), /\/convert/);
});
