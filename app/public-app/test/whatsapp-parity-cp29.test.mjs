// CP-29 WhatsApp parity with Telegram, 18 Dec 2026: one account,
// plan, quota and history across web, Telegram and WhatsApp. Board,
// convert and tracking commands run on both bot channels from the
// same injected local sources. No WhatsApp sender is wired, so a
// webhook reply is returned for a sender and never claimed sent.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createChatTelegram } from '../chat-telegram.mjs';
import { createApp } from '../server.mjs';

const WA = '2348012345678';
const LEGS = '/convert Bet9ja\nsr:match:101 | 1x2 | Home';

function harness({ tier = 'odogwu' } = {}) {
  const t = Date.parse('2026-12-18T12:00:00Z'); // 13:00 WAT
  const db = {
    data: { users: [{ id: 'u1', email: 'u1@example.com', telegramId: '42' }] },
    audit() {}, save() {},
  };
  const watches = [];
  const tracking = {
    watch(userId, body) {
      const watch = { id: 'watch-1', userId, status: 'watching',
        channels: body.channels, legs: body.legs, alerts: [] };
      watches.push(watch);
      return { ok: true, watch };
    },
    list(userId) {
      return { ok: true, watches: watches.filter((w) => w.userId === userId) };
    },
    unwatch(userId, id) {
      const watch = watches.find((w) => w.userId === userId && w.id === id);
      if (!watch) return { ok: false, reason: 'watch_not_found' };
      watch.status = 'stopped';
      return { ok: true, watch };
    },
    async poll(userId) {
      return { ok: true, status: 'ai_search', alerts: [{
        id: 'alert-1', watchId: 'watch-1', kind: 'goal',
        text: 'Goal: Arsenal 1-0 Chelsea.',
        delivery: {
          telegram: { sent: false, reason: 'no_sender_wired' },
          whatsapp: { sent: false, reason: 'no_sender_wired' },
        },
      }], watches: watches.filter((w) => w.userId === userId) };
    },
  };
  const boardFor = (userId, boardTier) => ({
    status: 'published', date: '2026-12-18', tier: boardTier,
    access: boardTier === 'free-trial' ? 'summary' : 'full',
    counts: { fixtures: 12, selections: 4, noBets: 8, bookedSlips: 1 },
    slips: boardTier === 'free-trial' ? [] : [{
      category: 'banker', name: 'Banker', code: 'ABC123',
      bookmaker: 'SportyBet',
      loadUrl: 'https://www.sportybet.com/ng/?shareCode=ABC123',
      legs: 3, combinedOdds: 2.4, status: 'booked',
    }],
    freeTrialPick: boardTier === 'free-trial'
      ? { home: 'Arsenal', away: 'Chelsea', pick: '1x2 Home', odds: 2.1 }
      : null,
    note: 'Clean slips ship short or empty, never padded.',
  });
  const svc = createChatTelegram({
    db,
    payments: { entitlementFor: () => (tier ? { tier } : null) },
    vendors: { ai: { chat: async () => ({ mode: 'x', reply: 'same answer' }) },
      errors: { capture: async () => {} } },
    now: () => t,
    boardFor,
    tracking,
  });
  return { db, svc, watches };
}

async function linkWhatsApp(svc) {
  const start = svc.whatsappLinkStart('u1');
  assert.equal(start.ok, true, JSON.stringify(start));
  const reply = await svc.handleWhatsAppText({
    whatsappId: `+${WA}`, text: `/link ${start.linkCode}`,
  });
  assert.match(reply, /Linked/);
  return start;
}

test('WhatsApp link is hashed, single use, masked in status, conflict safe', async () => {
  const { db, svc } = harness();
  const start = await linkWhatsApp(svc);
  assert.equal(db.data.whatsappLinkCodes.length, 0);
  assert.deepEqual(svc.whatsappStatus('u1'), {
    linked: true, phoneLast4: '5678',
    linkedAt: '2026-12-18T12:00:00.000Z',
  });
  assert.equal(JSON.stringify(svc.whatsappStatus('u1')).includes(WA), false);
  assert.match(await svc.handleWhatsAppText({
    whatsappId: '2348099999999', text: `/link ${start.linkCode}`,
  }), /not recognised|expired/i);
  assert.equal(svc.whatsappLinkStart('u1').reason, 'already_linked');
  assert.match(await svc.handleWhatsAppText({ whatsappId: WA, text: '/unlink' }), /Unlinked/);
  assert.equal(svc.whatsappStatus('u1').linked, false);
});

test('five wrong WhatsApp link codes lock only that number', async () => {
  const { svc } = harness();
  const start = svc.whatsappLinkStart('u1');
  const wrong = start.linkCode === '000000' ? '000001' : '000000';
  for (let i = 0; i < 5; i++) {
    assert.match(await svc.handleWhatsAppText({
      whatsappId: WA, text: `/link ${wrong}`,
    }), /not recognised|locked/i);
  }
  assert.match(await svc.handleWhatsAppText({
    whatsappId: WA, text: `/link ${start.linkCode}`,
  }), /locked/i);
  assert.match(await svc.handleWhatsAppText({
    whatsappId: '2348099999999', text: `/link ${start.linkCode}`,
  }), /Linked/);
});

test('board, convert, track, account, history and chat match Telegram', async () => {
  const { db, svc, watches } = harness();
  await linkWhatsApp(svc);

  const waBoard = await svc.handleWhatsAppText({ whatsappId: WA, text: '/board' });
  const tgBoard = await svc.handleTelegramText({ telegramUserId: 42, text: '/board' });
  assert.equal(waBoard, tgBoard);
  assert.match(waBoard, /Banker: SportyBet ABC123/);
  assert.match(waBoard, /shareCode=ABC123/);

  const waConvert = await svc.handleWhatsAppText({ whatsappId: WA, text: LEGS });
  assert.match(waConvert, /Conversion to Bet9ja/);
  assert.match(waConvert, /No code was minted/);
  assert.equal(svc.quotaView('u1', 'odogwu').conversions.used, 1);
  assert.equal(db.data.historyEvents.at(-1).detail.channel, 'whatsapp');

  const tracked = await svc.handleWhatsAppText({
    whatsappId: WA,
    text: '/track\nArsenal v Chelsea | 1x2 | Home',
  });
  assert.match(tracked, /Tracking watch watch-1/);
  assert.deepEqual(watches[0].channels, ['telegram', 'whatsapp']);
  assert.match(await svc.handleTelegramText({
    telegramUserId: 42, text: '/track list',
  }), /watch-1/);
  const polled = await svc.handleWhatsAppText({ whatsappId: WA, text: '/track poll' });
  assert.match(polled, /Goal: Arsenal 1-0 Chelsea/);
  assert.match(polled, /WhatsApp delivery: not sent \(no_sender_wired\)/);
  assert.match(await svc.handleWhatsAppText({
    whatsappId: WA, text: '/track stop watch-1',
  }), /stopped/);

  assert.match(await svc.handleWhatsAppText({ whatsappId: WA, text: '/account' }),
    /u1@example\.com/);
  assert.equal(await svc.handleWhatsAppText({
    whatsappId: WA, text: 'analyse this',
  }), 'same answer');
  assert.match(await svc.handleWhatsAppText({ whatsappId: WA, text: '/history' }),
    /\[whatsapp\] analyse this/);
  assert.match(await svc.handleWhatsAppText({ whatsappId: WA, text: '/help' }),
    /\/board.*\/convert.*\/track/s);
});

test('unlinked, paused, excluded and Free Trial fences hold on WhatsApp', async () => {
  const { db, svc } = harness();
  assert.match(await svc.handleWhatsAppText({ whatsappId: WA, text: '/board' }),
    /not linked/i);
  await linkWhatsApp(svc);
  db.data.users[0].paused = true;
  assert.match(await svc.handleWhatsAppText({ whatsappId: WA, text: '/board' }), /paused/i);
  db.data.users[0].paused = false;
  db.data.users[0].excluded = true;
  assert.match(await svc.handleWhatsAppText({ whatsappId: WA, text: LEGS }), /self-excluded/i);
  assert.equal(svc.quotaView('u1', 'odogwu').conversions.used, 0);

  const free = harness({ tier: null });
  await linkWhatsApp(free.svc);
  const board = await free.svc.handleWhatsAppText({ whatsappId: WA, text: '/board' });
  assert.match(board, /Free Trial pick: Arsenal v Chelsea/);
  assert.doesNotMatch(board, /ABC123/);
  assert.match(await free.svc.handleWhatsAppText({ whatsappId: WA, text: LEGS }),
    /does not include conversion|subscribe/i);
});

test('WhatsApp webhook dedupes and never claims delivery', async () => {
  const { svc } = harness();
  await linkWhatsApp(svc);
  const payload = { entry: [{ changes: [{ value: { messages: [{
    id: 'wamid.1', from: WA, type: 'text', text: { body: '/account' },
  }] } }] }] };
  const first = await svc.handleWhatsAppWebhook(payload);
  assert.equal(first.status, 200);
  assert.equal(first.action, 'handled');
  assert.equal(first.to, WA);
  assert.match(first.reply, /u1@example\.com/);
  assert.deepEqual(first.delivery, { sent: false, reason: 'no_sender_wired' });
  const dupe = await svc.handleWhatsAppWebhook(payload);
  assert.equal(dupe.action, 'duplicate-ignored');
  assert.equal(dupe.reply, null);
  assert.equal((await svc.handleWhatsAppWebhook({})).status, 400);
});

test('server routes start, status, webhook secret, kill switch and unlink', async () => {
  const server = createApp({
    now: () => new Date('2026-12-18T12:00:00Z'),
    env: {}, boardDir: '/nonexistent',
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, body, token, headers = {}) => {
    const res = await fetch(base + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    return { status: res.status, body: await res.json() };
  };
  try {
    const reg = await call('/api/auth/register', {
      email: 'wa@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft',
    });
    assert.ok(reg.body.token, JSON.stringify(reg.body));
    const start = await call('/api/whatsapp/link-start', {}, reg.body.token);
    assert.equal(start.status, 200, JSON.stringify(start.body));
    const badSecret = await call('/api/whatsapp/webhook', {
      messageId: 'm1', from: WA, text: `/link ${start.body.linkCode}`,
    });
    assert.equal(badSecret.status, 401);
    const linked = await call('/api/whatsapp/webhook', {
      messageId: 'm1', from: WA, text: `/link ${start.body.linkCode}`,
    }, null, { 'x-whatsapp-webhook-secret': 'local-placeholder-webhook-secret' });
    assert.equal(linked.status, 200, JSON.stringify(linked.body));
    assert.match(linked.body.reply, /Linked/);
    const status = await call('/api/whatsapp', undefined, reg.body.token);
    assert.deepEqual(status.body.whatsapp, {
      linked: true, phoneLast4: '5678',
      linkedAt: '2026-12-18T12:00:00.000Z',
    });
    const dashboard = await call('/api/dashboard', undefined, reg.body.token);
    assert.equal(dashboard.body.whatsapp.phoneLast4, '5678');
    assert.equal(JSON.stringify(dashboard.body.whatsapp).includes(WA), false);
    const unlinked = await call('/api/whatsapp/unlink', {}, reg.body.token);
    assert.equal(unlinked.body.unlinked, true);
  } finally {
    server.close();
  }

  const killed = createApp({
    now: () => new Date('2026-12-18T12:00:00Z'),
    env: { GOAT_WHATSAPP_BOT_DISABLED: '1' }, boardDir: '/nonexistent',
  });
  await new Promise((r) => killed.listen(0, '127.0.0.1', r));
  try {
    const res = await fetch(`http://127.0.0.1:${killed.address().port}/api/whatsapp/webhook`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ messageId: 'm2', from: WA, text: '/help' }),
    });
    assert.equal(res.status, 503);
  } finally {
    killed.close();
  }
});
