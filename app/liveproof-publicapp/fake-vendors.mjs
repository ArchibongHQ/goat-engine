// Local fake-vendor HTTP stubs: Clerk, Paystack, Bachs, Neon, Gemini,
// DeepSeek and Telegram shapes on one loopback server. Records every
// request so tests can prove a call happened, or did not. Fake secrets
// only; the stub refuses any credential that does not look fake, so a
// real key pasted into a test fails here instead of reaching a vendor.
import { createServer } from 'node:http';
import { hmacHex } from './liveproof.mjs';

export const FAKE = Object.freeze({
  clerkSecret: 'sk_test_fake_clerk',
  clerkWebhookSecret: `whsec_${Buffer.from('fake-clerk-webhook-key').toString('base64')}`,
  paystackSecret: 'sk_test_fake_paystack',
  bachsKey: 'fake_bachs_key',
  bachsWebhookSecret: 'fake_bachs_webhook_secret',
  databaseUrl: 'postgresql://fake:fake@127.0.0.1/fake?sslmode=require',
  geminiKey: 'fake_gemini_key',
  deepseekKey: 'fake_deepseek_key',
  telegramToken: '000000:fake-telegram-token',
  telegramWebhookSecret: 'fake_telegram_webhook_secret',
});

export function fakeEnv(base) {
  return {
    NODE_ENV: 'test',
    CLERK_SECRET_KEY: FAKE.clerkSecret, CLERK_API_URL: base, CLERK_WEBHOOK_SECRET: FAKE.clerkWebhookSecret,
    DATABASE_URL: FAKE.databaseUrl, NEON_SQL_URL: `${base}/sql`,
    PAYSTACK_SECRET_KEY: FAKE.paystackSecret, PAYSTACK_API_URL: base,
    BACHS_API_KEY: FAKE.bachsKey, BACHS_API_URL: base, BACHS_WEBHOOK_SECRET: FAKE.bachsWebhookSecret,
    GEMINI_API_KEY: FAKE.geminiKey, GEMINI_API_URL: base,
    DEEPSEEK_API_KEY: FAKE.deepseekKey, DEEPSEEK_API_URL: base,
    TELEGRAM_BOT_TOKEN: FAKE.telegramToken, TELEGRAM_API_URL: base, TELEGRAM_WEBHOOK_SECRET: FAKE.telegramWebhookSecret,
  };
}

export async function startFakeVendors({ geminiFails = false } = {}) {
  const requests = [];
  const transactions = new Map();
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    const path = url.pathname;
    let raw = '';
    for await (const chunk of req) raw += chunk;
    let body = {};
    try { body = JSON.parse(raw || '{}'); } catch { /* recorded below */ }
    requests.push({ method: req.method, path, headers: req.headers, body });
    const json = (code, obj) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(obj)); };
    const auth = req.headers.authorization || '';
    const fakeOnly = (value) => /fake/.test(String(value || ''));

    // Clerk
    if (path.startsWith('/v1/sessions/')) {
      if (!fakeOnly(auth)) return json(401, { errors: [{ code: 'authentication_invalid' }] });
      const id = decodeURIComponent(path.split('/')[3]);
      if (path.endsWith('/revoke')) return json(200, { id, status: 'revoked' });
      return json(200, { id, status: 'active', user_id: 'user_fake_1', expire_at: Date.now() + 3600e3 });
    }
    // Neon SQL over HTTP
    if (path === '/sql') {
      if (!fakeOnly(req.headers['neon-connection-string'])) return json(401, { message: 'bad connection string' });
      if (/^select 1/i.test(body.query || '')) return json(200, { rows: [{ ok: 1 }], fields: [] });
      if (/^insert into audit_log/i.test(body.query || '')) return json(200, { rows: [{ id: 1 }], fields: [] });
      if (/^select .* from entitlements/i.test(body.query || '')) return json(200, { rows: [], fields: [] });
      return json(400, { message: 'unsupported fake query' });
    }
    // Paystack
    if (path === '/transaction/initialize') {
      if (!fakeOnly(auth)) return json(401, { status: false, message: 'Invalid key' });
      transactions.set(body.reference, { reference: body.reference, amount: body.amount, currency: body.currency || 'NGN', status: 'success', id: 900001 });
      return json(200, { status: true, message: 'Authorization URL created', data: { authorization_url: `http://127.0.0.1/pay/${body.reference}`, access_code: 'fake_access', reference: body.reference } });
    }
    if (path.startsWith('/transaction/verify/')) {
      const tx = transactions.get(decodeURIComponent(path.split('/').at(-1)));
      if (!tx) return json(404, { status: false, message: 'Transaction not found' });
      return json(200, { status: true, data: tx });
    }
    // Bachs (assumed hosted checkout shape, gated until docs confirm)
    if (path === '/checkouts') {
      if (!fakeOnly(auth)) return json(401, { error: 'invalid_key' });
      transactions.set(body.reference, { reference: body.reference, amount_minor: body.amount_minor, currency: 'NGN', status: 'success', id: 'bachs_fake_1' });
      return json(201, { checkout_url: `http://127.0.0.1/pay/${body.reference}`, reference: body.reference, status: 'pending' });
    }
    // Gemini
    if (/^\/v1beta\/models\/.+:generateContent$/.test(path)) {
      if (!fakeOnly(req.headers['x-goog-api-key'])) return json(403, { error: { message: 'API key not valid' } });
      if (geminiFails) return json(500, { error: { message: 'fake gemini outage' } });
      return json(200, { candidates: [{ content: { parts: [{ text: 'Fake Gemini reply.' }] } }] });
    }
    // DeepSeek fallback
    if (path === '/chat/completions') {
      if (!fakeOnly(auth)) return json(401, { error: { message: 'invalid key' } });
      return json(200, { choices: [{ message: { content: 'Fake DeepSeek reply.' } }] });
    }
    // Telegram
    if (path.endsWith('/sendMessage')) return json(200, { ok: true, result: { message_id: 1, chat: { id: body.chat_id }, text: body.text } });
    if (path.endsWith('/getMe')) return json(200, { ok: true, result: { id: 0, is_bot: true, username: 'GOAT_AI_bot' } });
    return json(404, { error: 'fake_vendor_route_not_found', path });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  return {
    server, base, requests, transactions,
    count: (needle) => requests.filter((r) => r.path.includes(needle)).length,
    // Signed webhook payloads exactly as each provider would POST them.
    paystackWebhook(reference, overrides = {}) {
      const tx = transactions.get(reference) || {};
      const raw = JSON.stringify({ event: 'charge.success', data: { id: tx.id || 900001, reference, amount: tx.amount, currency: tx.currency || 'NGN', status: 'success', ...overrides } });
      return { raw, headers: { 'x-paystack-signature': hmacHex('sha512', FAKE.paystackSecret, raw) } };
    },
    bachsWebhook(reference, overrides = {}) {
      const tx = transactions.get(reference) || {};
      const raw = JSON.stringify({ type: 'charge.success', id: tx.id || 'bachs_fake_1', reference, amount_minor: tx.amount_minor, currency: tx.currency || 'NGN', status: 'success', ...overrides });
      return { raw, headers: { 'x-bachs-signature': hmacHex('sha256', FAKE.bachsWebhookSecret, raw) } };
    },
    close: () => new Promise((r) => server.close(r)),
  };
}
