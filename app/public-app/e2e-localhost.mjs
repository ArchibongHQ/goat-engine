// Peter e2e path for the local beta. Run the app first, then:
//   node e2e-localhost.mjs
//   BASE_URL=http://127.0.0.1:8788 node e2e-localhost.mjs
// Each step prints PASS, FAIL or NOT-DONE. NOT-DONE means a vendor key
// is missing, so no vendor call is claimed. Key values are never read
// or printed, only whether the env name is set.
const BASE = process.env.BASE_URL || 'http://127.0.0.1:8788';
const email = `e2e-${Date.now()}@example.com`;
const password = 'password123';
let failures = 0;
const step = (name, ok, detail = '') => {
  console.log(`${ok === null ? 'NOT-DONE' : ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  ' + detail : ''}`);
  if (ok === false) failures += 1;
};
async function call(path, { method = 'GET', body, token } = {}) {
  const r = await fetch(BASE + path, {
    method,
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}

const health = await call('/health').catch(() => null);
step('health', health?.body.ok === true, health ? JSON.stringify(health.body.counts) : `no server at ${BASE}, start: node server.mjs`);
if (!health) process.exit(1);

const vendors = await call('/api/vendors');
const configured = Object.entries(vendors.body.vendors || {}).filter(([, v]) => v.configured).map(([k]) => k);
step('vendor status (names only)', vendors.status === 200, configured.length ? `configured: ${configured.join(', ')}` : 'none configured, local placeholders only');

const reg = await call('/api/auth/register', { method: 'POST', body: { email, password, ageDeclared18: true, legalVersion: '2026-12-draft' } });
step('register test account', reg.status === 201, email);
const login = await call('/api/auth/login', { method: 'POST', body: { email, password } });
step('sign in', login.status === 200 && Boolean(login.body.token));
const token = login.body.token;

const board = await call('/api/board', { token });
step('dashboard board feed (free trial summary)', board.status === 200,
  `status=${board.body.status} date=${board.body.date} access=${board.body.access} counts=${JSON.stringify(board.body.counts)}`);
const dash = await call('/api/dashboard', { token });
step('dashboard real slips, codes gated on free trial', dash.status === 200 && dash.body.slips.every((s) => !s.code),
  `reports=${dash.body.reports?.status} slips=${dash.body.slips?.length} feelingLucky=${dash.body.feelingLucky?.status}`);

const co = await call('/api/payments/checkout', { method: 'POST', token, body: { tier: 'odogwu', days: 1, provider: 'paystack' } });
step('checkout created, no entitlement before webhook', co.status === 201
  && (await call('/api/payments/entitlement', { token })).body.entitlement === null);
if (process.env.PAYSTACK_SECRET_KEY) {
  step('Paystack test webhook entitlement', null, 'key name set: pay on the hosted test checkout, entitlement must arrive by signed webhook only');
} else {
  const sim = await call('/api/payments/simulate-success', { method: 'POST', body: { reference: co.body.checkout.reference } });
  step('Paystack test webhook entitlement', null, 'PAYSTACK_SECRET_KEY not set, simulate-success used instead, NOT vendor proof');
  step('local simulated entitlement granted', sim.body.entitlementGranted === true);
}
const ent = await call('/api/payments/entitlement', { token });
step('entitlement visible', ent.body.entitlement?.tier === 'odogwu');
const paidDash = await call('/api/dashboard', { token });
step('paid dashboard slip codes', paidDash.body.slips.some((s) => s.code) || board.body.status !== 'published',
  `codes=${paidDash.body.slips.filter((s) => s.code).length} board=${board.body.status}`);

const chat = await call('/api/chat', { method: 'POST', token, body: { message: 'Analyse today strongest fixture' } });
if (process.env.GEMINI_API_KEY) {
  step('chat real Gemini reply', chat.body.aiMode === 'vendor' && Boolean(chat.body.reply), `aiMode=${chat.body.aiMode} provider=${chat.body.aiProvider}`);
} else {
  step('chat real Gemini reply', null, `GEMINI_API_KEY not set, aiMode=${chat.body.aiMode}, reply=${chat.body.reply}, exact step: enter the key via Secure Vault, restart with it injected as env`);
}

// SEC-014: linking proves Telegram control through the bot code
// flow. Locally the webhook call stands in for the bot update; the
// secret header is the local placeholder only.
const link = await call('/api/telegram/link-start', { method: 'POST', token, body: {} });
let redeem = { status: 0 };
if (link.body.linkCode) {
  const tgId = 900000 + (Date.now() % 99999);
  const r = await fetch(BASE + '/api/telegram/webhook', { method: 'POST',
    headers: { 'content-type': 'application/json',
      'x-telegram-bot-api-secret-token': process.env.TELEGRAM_WEBHOOK_SECRET || 'local-placeholder-webhook-secret' },
    body: JSON.stringify({ update_id: Date.now() % 2000000000,
      message: { message_id: 1, text: `/link ${link.body.linkCode}`,
        from: { id: tgId, username: 'e2e' }, chat: { id: tgId, type: 'private' } } }) });
  redeem = { status: r.status };
}
step('Telegram bot code link (local)', link.status === 200 && redeem.status === 200,
  'real bot delivery still needs TELEGRAM_BOT_TOKEN via Secure Vault');

const admin = await call('/api/admin');
step('admin route locked unauthenticated', [401, 403, 404].includes(admin.status), `status=${admin.status}, admin UI is a separate app, not wired here yet`);

console.log(failures ? `\n${failures} FAIL step(s)` : '\nNo FAIL steps. NOT-DONE steps are vendor-key gates, listed above.');
process.exit(failures ? 1 : 0);
