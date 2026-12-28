// Account email wiring: the register route must send the registry
// welcome template with the stable retry key lane 4533 named, never
// hardcoded copy and never a code. Queued is not receipt, so the
// route must not read the send result as delivery proof.
import { test } from 'node:test';
import assert from 'node:assert';
import { readFileSync } from 'node:fs';
import { renderTemplate, templateInfo } from '../../email/src/email.js';

const server = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');

test('registry names the welcome caller event and retry basis', () => {
  const info = templateInfo('welcome');
  assert.equal(info.event, 'account created');
  assert.equal(info.idempotencyBasis, 'account id');
  assert.equal(info.carriesCode, false);
});

test('one sender wires the welcome template with account id key', () => {
  assert.equal(server.match(/renderTemplate\('welcome'\)/g).length, 1);
  assert.match(server, /idempotencyKey: `welcome:\$\{user\.id\}`/);
  assert.match(server, /from '\.\.\/email\/src\/email\.js'/);
});

test('hardcoded old welcome copy is gone, no code in rendered mail', () => {
  assert(!server.includes('Welcome to GOAT AI'));
  assert(!server.includes('Your local beta account is ready'));
  const { subject, text } = renderTemplate('welcome');
  assert(!/booking code is|your code is/i.test(subject + text));
});

test('send failure never blocks registration, result not read as receipt', () => {
  const sender = server.slice(server.indexOf('sendWelcomeEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'welcome-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
  const route = server.slice(server.indexOf("'/api/auth/register'"));
  const send = route.slice(0, route.indexOf("'/api/auth/login'"));
  assert.match(send, /if \(r\.ok\) await sendWelcomeEmail\(r\.user\);/);
});

// Trial sender, lane 4557: trial_started fires only on a real trial
// start, from both start routes, through one sender. The code stays
// on the dashboard, never in email, per Peter four steps.
test('registry names the trial caller event and retry basis', () => {
  const info = templateInfo('trial_started');
  assert.equal(info.event, 'trial started');
  assert.equal(info.idempotencyBasis, 'account id plus trial start date');
  assert.equal(info.carriesCode, false);
});

test('one sender wires trial_started with account and start date key', () => {
  assert.match(server, /renderTemplate\('trial_started'\)/);
  assert.match(server, /idempotencyKey: `trial_started:\$\{user\.id\}:\$\{started\.row\.boardDate\}`/);
  assert.equal(server.match(/renderTemplate\('trial_started'\)/g).length, 1);
});

test('both trial start routes send only on a real start', () => {
  const clerk = server.slice(server.indexOf("'/api/auth/clerk-session'"));
  assert.match(clerk.slice(0, clerk.indexOf("'/api/auth/logout'")),
    /const started = product\.startTrial\(r\.user\.id\);[\s\S]*?await sendTrialStartedEmail\(r\.user, started\)/);
  const start = server.slice(server.indexOf("'/api/trial/start'"));
  assert.match(start.slice(0, start.indexOf("'/api/referral/claim'")),
    /const r = product\.startTrial\(user\.id\);[\s\S]*?await sendTrialStartedEmail\(user, r\)/);
  assert.match(server, /if \(!started\?\.ok \|\| !user\?\.email\) return;/);
});

test('trial mail names the dashboard, carries no code, failure captured', () => {
  const { subject, text } = renderTemplate('trial_started');
  assert.match(text, /dashboard/);
  assert.match(text, /not sent by email/);
  assert(!/booking code is|your code is/i.test(subject + text));
  const sender = server.slice(server.indexOf('sendTrialStartedEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'trial-started-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

// Payment sender, lane 4573: payment_receipt and pass_activated fire
// only on a real entitlement grant, from every grant route, through
// one sender. Deduped replays grant nothing and send nothing.
test('registry names the payment caller events and retry bases', () => {
  const receipt = templateInfo('payment_receipt');
  assert.equal(receipt.event, 'payment settled');
  assert.equal(receipt.idempotencyBasis, 'receipt number');
  assert.equal(receipt.carriesCode, false);
  const activated = templateInfo('pass_activated');
  assert.equal(activated.event, 'pass activated');
  assert.equal(activated.idempotencyBasis, 'pass id');
  assert.equal(activated.carriesCode, false);
});

test('one sender wires both payment templates with reference keys', () => {
  assert.equal(server.match(/renderTemplate\('payment_receipt'/g).length, 1);
  assert.equal(server.match(/renderTemplate\('pass_activated'/g).length, 1);
  assert.match(server, /idempotencyKey: `payment_receipt:\$\{entitlement\.reference\}`/);
  assert.match(server, /idempotencyKey: `pass_activated:\$\{entitlement\.reference\}`/);
});

test('sender fires only on a real grant to a known account email', () => {
  const sender = server.slice(server.indexOf('sendPaymentEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /if \(!result\?\.entitlementGranted \|\| !result\.entitlement\?\.reference\) return;/);
  assert.match(body, /db\.data\.users\.find\(\(u\) => u\.id === entitlement\.userId\)/);
  assert.match(body, /if \(!user\?\.email\) return;/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'payment-receipt-email' \}\); \}/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'pass-activated-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

test('every grant route sends through the one payment sender', () => {
  const hook = server.slice(server.indexOf("'/api/payments/webhook'"));
  assert.match(hook.slice(0, hook.indexOf("'/api/payments/simulate-success'")),
    /grantVerifiedPaystack[\s\S]*?await sendPaymentEmail\(r\)[\s\S]*?handleWebhook[\s\S]*?await sendPaymentEmail\(r\)/);
  const sim = server.slice(server.indexOf("'/api/payments/simulate-success'"));
  assert.match(sim.slice(0, sim.indexOf("'/api/payments/verify-reference'")),
    /simulateProviderSuccess[\s\S]*?await sendPaymentEmail\(r\)/);
  const verify = server.slice(server.indexOf("'/api/payments/verify-reference'"));
  assert.match(verify.slice(0, verify.indexOf("'/api/payments/entitlement'")),
    /grantVerifiedPaystack[\s\S]*?await sendPaymentEmail\(r\)/);
  const billing = server.slice(server.indexOf("'/api/billing/webhook/'"));
  assert.match(billing.slice(0, billing.indexOf("'/api/billing/'")),
    /billing\.handleWebhook[\s\S]*?await sendPaymentEmail\(r\)/);
});

test('payment mail carries no code and names the plan', () => {
  const receipt = renderTemplate('payment_receipt', { plan: 'odogwu', amountLabel: 'NGN 9,999' });
  assert.match(receipt.text, /odogwu/);
  assert.match(receipt.text, /NGN 9,999/);
  const activated = renderTemplate('pass_activated', { plan: 'odogwu', endsOn: '2027-01-27' });
  assert.match(activated.text, /2027-01-27/);
  assert(!/booking code is|your code is/i.test(receipt.subject + receipt.text + activated.subject + activated.text));
});

// Referral sender, lane 4586: referral_credit fires only on a
// successful claim, to both the friend and the referrer, through one
// sender. Failed claims grant nothing and send nothing.
test('registry names the referral caller event and retry basis', () => {
  const info = templateInfo('referral_credit');
  assert.equal(info.event, 'referral credit granted');
  assert.equal(info.idempotencyBasis, 'referral grant id');
  assert.equal(info.carriesCode, false);
});

test('one sender wires referral_credit with grant identity keys', () => {
  assert.equal(server.match(/renderTemplate\('referral_credit'/g).length, 2);
  assert.match(server, /idempotencyKey: `referral_credit:\$\{user\.id\}:\$\{code\}`/);
  assert.match(server, /idempotencyKey: `referral_credit:\$\{referrer\.id\}:\$\{user\.id\}`/);
});

test('sender fires only on a successful claim to stored account emails', () => {
  const sender = server.slice(server.indexOf('sendReferralCreditEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /if \(!result\?\.ok \|\| !user\?\.id\) return;/);
  assert.match(body, /db\.data\.referrals\.find\(\(x\) => x\.code === code\)/);
  assert.match(body, /db\.data\.users\.find\(\(u\) => u\.id === owner\.userId\)/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'referral-credit-friend-email' \}\); \}/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'referral-credit-referrer-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

test('claim route sends through the one referral sender', () => {
  const claim = server.slice(server.indexOf("'/api/referral/claim'"));
  assert.match(claim.slice(0, claim.indexOf("'/api/billing/cancel'")),
    /const r = product\.claimReferral\(user\.id, body\.code\);[\s\S]*?await sendReferralCreditEmail\(user, body\.code, r\)/);
});

test('referral mail carries days, no code, never cash', () => {
  const mail = renderTemplate('referral_credit', { days: 3 });
  assert.match(mail.text, /3 referral days/);
  assert.match(mail.text, /never cash/);
  assert(!/booking code is|your code is/i.test(mail.subject + mail.text));
});

// Welcome sender, lane 4600: deployed account creation is Clerk
// first sign-in provisioning, not the local register route deployed
// mode refuses. Welcome fires once on provisioned true through the
// one sender, never for a returning user, never without an email.
test('clerk route sends welcome only on first provisioning', () => {
  const clerk = server.slice(server.indexOf("'/api/auth/clerk-session'"));
  const route = clerk.slice(0, clerk.indexOf("'/api/auth/logout'"));
  assert.match(route, /if \(r\.provisioned\) await sendWelcomeEmail\(r\.user\);/);
  assert.equal(route.match(/sendWelcomeEmail/g).length, 1);
});

test('welcome sender guards no email and never throws', () => {
  const sender = server.slice(server.indexOf('sendWelcomeEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /if \(!user\?\.id \|\| !user\.email\) return;/);
  assert.match(body, /to: user\.email/);
  assert(!/queued|delivered/.test(body));
});

// Expiry sender, lane 4604: pass_expiring fires only for a consented
// email channel account whose active pass ends within 24 hours,
// through one sender. Server entitlement state only, never a client
// expiry, and nothing renews on its own.
test('registry names the expiry caller event and retry basis', () => {
  const info = templateInfo('pass_expiring');
  assert.equal(info.event, 'pass expiry warning due');
  assert.equal(info.idempotencyBasis, 'pass id plus expiry date');
  assert.equal(info.carriesCode, false);
});

test('one sender wires pass_expiring with reference and endsOn key', () => {
  assert.equal(server.match(/renderTemplate\('pass_expiring'/g).length, 1);
  assert.match(server, /idempotencyKey: `pass_expiring:\$\{entitlement\.reference\}:\$\{endsOn\}`/);
});

test('expiry sender guards window, reference and stored email', () => {
  const sender = server.slice(server.indexOf('sendPassExpiringEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /db\.data\.users\.find/);
  assert.match(body, /!entitlement\?\.reference/);
  assert.match(body, /24 \* 3600e3/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'pass-expiring-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

test('lifecycle read sends expiry mail only on email consent', () => {
  const route = server.slice(server.indexOf("'/api/lifecycle-alerts' && req.method === 'GET'"));
  const body = route.slice(0, route.indexOf("'/api/lifecycle-alerts/consent'"));
  assert.match(body, /consent\?\.channel === 'email'/);
  assert.match(body, /await sendPassExpiringEmail\(user\.id, payments\.entitlementFor\(user\.id\)\)/);
});

test('expiry mail says nothing renews, carries no code', () => {
  const mail = renderTemplate('pass_expiring', { plan: 'odogwu', endsOn: '2026-12-29' });
  assert.match(mail.text, /Nothing renews on its own/);
  assert.match(mail.text, /2026-12-29/);
  assert(!/booking code is|your code is/i.test(mail.subject + mail.text));
});

// Expired scheduler, lane 4607: pass_expired fires from an hourly
// sweep of stored entitlement rows, only inside the 7 day grace
// window, only on email consent, never when a newer pass is active.
test('registry names the expired caller event and retry basis', () => {
  const info = templateInfo('pass_expired');
  assert.equal(info.event, 'pass expired');
  assert.equal(info.idempotencyBasis, 'pass id plus expiry date');
  assert.equal(info.carriesCode, false);
});

test('one sender wires pass_expired with reference and endsOn key', () => {
  assert.equal(server.match(/renderTemplate\('pass_expired'/g).length, 1);
  assert.match(server, /idempotencyKey: `pass_expired:\$\{entitlement\.reference\}:\$\{endsOn\}`/);
});

test('expired sweep guards grace window, consent and newer pass', () => {
  const sweep = server.slice(server.indexOf('runPassExpiredSweep'));
  const body = sweep.slice(0, sweep.indexOf('\n  };'));
  assert.match(body, /db\.data\.entitlements/);
  assert.match(body, /7 \* 24 \* 3600e3/);
  assert.match(body, /consent\?\.channel !== 'email'/);
  assert.match(body, /payments\.entitlementFor\(entitlement\.userId\)/);
  assert(!/queued|delivered/.test(body));
});

test('scheduler timer starts on listening, hourly and unref', () => {
  assert.match(server, /server\.once\('listening'/);
  assert.match(server, /setInterval\(\(\) => \{ void runPassExpiredSweep\(\); \}, 3600e3\)/);
  assert.match(server, /passExpiredTimer\.unref\?\.\(\)/);
  assert.match(server, /server\.once\('close', \(\) => clearInterval\(passExpiredTimer\)\)/);
  assert.match(server, /runPassExpiredSweep/);
});

test('expired mail says access stopped, carries no code', () => {
  const mail = renderTemplate('pass_expired', { plan: 'odogwu' });
  assert.match(mail.text, /access has stopped/);
  assert(!/booking code is|your code is/i.test(mail.subject + mail.text));
});

// Billing expired, lane 4612: billing store rows join the lane 4607
// sweep. The payments seam lists head and queued rows as copies, the
// sweep dedupes by reference, skips revoked rows, and mails only the
// latest expiry per user.
test('billing seam lists expired rows as copies, queued chain included', async () => {
  const { createPayments } = await import('../../payments/payments.mjs');
  const { createHmac } = await import('node:crypto');
  let t = Date.UTC(2026, 11, 16, 7, 0, 0);
  const pay = createPayments({ now: () => t, webhookSecret: 'fake_test_secret', confirmSecret: 'test-confirm' });
  const grant = async (tier, days) => {
    const co = await pay.startCheckout({ userId: 'u1', tier, days, provider: 'paystack', email: 'a@example.invalid' });
    assert.equal(co.ok, true, JSON.stringify(co));
    const raw = JSON.stringify({ id: `evt_${co.checkout.reference}`, event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success' } });
    const sig = createHmac('sha512', 'fake_test_secret').update(raw).digest('hex');
    assert.equal(pay.handleWebhook(raw, sig, { provider: 'paystack' }).entitlementGranted, true);
    return co.checkout.reference;
  };
  const headRef = await grant('odogwu', 1);
  const queuedRef = await grant('jjc', 1);
  t += 3 * 24 * 3600e3;
  const rows = pay.listEntitlements();
  assert.equal(rows.length, 2);
  assert.deepEqual(rows.map((r) => r.reference), [headRef, queuedRef]);
  assert.equal(rows[0].userId, 'u1');
  assert.equal(rows[0].tier, 'odogwu');
  assert.equal(Number.isFinite(rows[0].expiresAt), true);
  assert.equal(rows[0].revoked, false);
  rows[0].tier = 'mutated';
  assert.equal(pay.listEntitlements()[0].tier, 'odogwu');
});

test('expired sweep merges billing rows, dedupes, skips revoked, latest only', () => {
  const sweep = server.slice(server.indexOf('runPassExpiredSweep'));
  const body = sweep.slice(0, sweep.indexOf('\n  };'));
  assert.match(body, /billing\.listEntitlements\(\)/);
  assert.match(body, /seenReferences/);
  assert.match(body, /entitlement\.revoked/);
  assert.match(body, /latestByUser/);
  assert(!/queued|delivered/.test(body.replace(/queued chain/g, '')));
});

// Support sender, lane 4622: support_ack fires only when a support
// thread really opens, through one sender. support_reply stays
// unwired: its event is a staff reply in the admin queue, and the
// user reply route must never mail the user about their own message.
test('registry names the support ack caller event and retry basis', () => {
  const info = templateInfo('support_ack');
  assert.equal(info.event, 'support message created');
  assert.equal(info.idempotencyBasis, 'support thread reference');
  assert.equal(info.carriesCode, false);
  assert.equal(templateInfo('support_reply').event, 'support reply posted');
});

test('one sender wires support_ack with thread reference key', () => {
  assert.equal(server.match(/renderTemplate\('support_ack'/g).length, 1);
  assert.match(server, /idempotencyKey: `support_ack:\$\{item\.reference\}`/);
  assert(!server.includes("renderTemplate('support_reply'"));
});

test('sender fires only on an opened thread to the stored account email', () => {
  const sender = server.slice(server.indexOf('sendSupportAckEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /if \(!item\?\.reference \|\| !user\?\.id\) return;/);
  assert.match(body, /db\.data\.users\.find\(\(u\) => u\.id === user\.id\)/);
  assert.match(body, /if \(!row\?\.email\) return;/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'support-ack-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

test('tier comes from entitlement truth, unknown falls to slowest window', () => {
  const sender = server.slice(server.indexOf('sendSupportAckEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /payments\.entitlementFor\(user\.id\)\?\.tier/);
  assert.match(body, /'obong-owo': 'obong_owo'/);
  assert.match(body, /\|\| 'free_trial'/);
  // The template throws on an unknown tier, so the map must never
  // pass a raw entitlement tier name through.
  assert.throws(() => renderTemplate('support_ack', { tier: 'obong-owo' }), /unknown tier/);
  assert.match(renderTemplate('support_ack', { tier: 'obong_owo' }).text, /within 4 hours/);
  assert.match(renderTemplate('support_ack', { tier: 'free_trial' }).text, /within 24 hours/);
});

test('report route sends after a real open, refusal and user reply send nothing', () => {
  const route = server.slice(server.indexOf("'/api/support/report-problem'"));
  const body = route.slice(0, route.indexOf("'/api/support/threads'"));
  assert.match(body, /if \(item\.ok === false\) return json\(res, 429, item\);[\s\S]*?await sendSupportAckEmail\(user, item\);[\s\S]*?return json\(res, 201, \{ ok: true, item \}\);/);
  const reply = server.slice(server.indexOf("'/api/support/threads/reply'"));
  assert(!reply.slice(0, reply.indexOf("'/api/support/threads/satisfaction'")).includes('sendSupportAckEmail'));
});

test('support ack mail confirms receipt only, carries no code', () => {
  const { subject, text } = renderTemplate('support_ack', { tier: 'jjc', threadRef: 'SUP-20261228-0001' });
  assert.match(text, /confirms receipt only/);
  assert.match(text, /SUP-20261228-0001/);
  assert(!/booking code is|your code is/i.test(subject + text));
});

// Export sender, lane 4653: export_ready fires only after a real
// export is built, through one sender. The export never rides the
// mail. No export record or export id exists yet, so the stable key
// is account id plus Lagos export date and same day repeats dedupe.
test('registry names the export caller event and retry basis', () => {
  const info = templateInfo('export_ready');
  assert.equal(info.event, 'data export ready');
  assert.equal(info.idempotencyBasis, 'export id');
  assert.equal(info.carriesCode, false);
});

test('one sender wires export_ready with account and date key', () => {
  assert.equal(server.match(/renderTemplate\('export_ready'\)/g).length, 1);
  assert.match(server, /idempotencyKey: `export_ready:\$\{user\.id\}:\$\{exportDate\}`/);
});

test('export route sends only after a real export is built', () => {
  const route = server.slice(server.indexOf("'/api/dashboard/export' && req.method === 'GET'"));
  const body = route.slice(0, route.indexOf("'/api/dashboard/account'"));
  assert.match(body, /const exported = dashboard\.exportData\(user\.id\);/);
  assert.match(body, /if \(exported\?\.exportedAt\) await sendExportReadyEmail\(user, exported\);/);
  assert.match(body, /return json\(res, 200, exported\);/);
});

test('export mail carries no export and no code, failure captured', () => {
  const { subject, text } = renderTemplate('export_ready');
  assert.match(text, /not attached/);
  assert(!/booking code is|your code is/i.test(subject + text));
  const sender = server.slice(server.indexOf('sendExportReadyEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /if \(!exported\?\.exportedAt \|\| !user\?\.id\) return;/);
  assert.match(body, /db\.data\.users\.find\(\(u\) => u\.id === user\.id\)/);
  assert.match(body, /if \(!row\?\.email\) return;/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'export-ready-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

// Deleted sender, lane 4661: account_deleted fires only after a real
// account deletion returns ok with a receipt. The stored row email is
// captured before deletion erases the row, never from the request.
test('registry names the deleted caller event and retry basis', () => {
  const info = templateInfo('account_deleted');
  assert.equal(info.event, 'account deleted');
  assert.equal(info.idempotencyBasis, 'account id plus deletion date');
  assert.equal(info.carriesCode, false);
});

test('one sender wires account_deleted with account and date key', () => {
  assert.equal(server.match(/renderTemplate\('account_deleted'\)/g).length, 1);
  assert.match(server, /idempotencyKey: `account_deleted:\$\{user\.id\}:\$\{deletionDate\}`/);
});

test('delete route captures email first, sends only after ok deletion', () => {
  const route = server.slice(server.indexOf("'/api/dashboard/account' && req.method === 'DELETE'"));
  const body = route.slice(0, route.indexOf("'/api/dashboard/conversations/export'"));
  assert.match(body, /const row = db\.data\.users\.find\(\(u\) => u\.id === user\.id\);/);
  assert.match(body, /const deleted = dashboard\.deleteAccount\(user\.id\);/);
  assert.match(body, /if \(deleted\?\.ok && deleted\?\.deleted && deleted\?\.receipt\?\.deletedAt\) await sendAccountDeletedEmail\(user, row\?\.email, deleted\);/);
  assert.match(body, /return json\(res, 200, deleted\);/);
  const conv = server.slice(server.indexOf("'/api/dashboard/conversations' && req.method === 'DELETE'"));
  assert(!conv.slice(0, 200).includes('sendAccountDeletedEmail'));
});

test('deleted mail confirms deletion only, no code, failure captured', () => {
  const { subject, text } = renderTemplate('account_deleted');
  assert.match(text, /confirms the deletion only/);
  assert(!/booking code is|your code is/i.test(subject + text));
  const sender = server.slice(server.indexOf('sendAccountDeletedEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /if \(!deleted\?\.receipt\?\.deletedAt \|\| !user\?\.id \|\| !email\) return;/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'account-deleted-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

// Legal sender, lane 4666: legal_notice fires on successful sign-in
// when the stored accepted version is older than the published
// LEGAL_VERSION. Never accepted and current version send nothing.
test('registry names the legal caller event and retry basis', () => {
  const info = templateInfo('legal_notice');
  assert.equal(info.event, 'legal document version published');
  assert.equal(info.idempotencyBasis, 'document name plus version plus account id');
  assert.equal(info.carriesCode, false);
});

test('one sender wires legal_notice with document version account key', () => {
  assert.equal(server.match(/renderTemplate\('legal_notice'/g).length, 1);
  assert.match(server, /idempotencyKey: `legal_notice:legal-pages:\$\{LEGAL_VERSION\}:\$\{user\.id\}`/);
});

test('legal sender only for an older accepted version, stored email', () => {
  const sender = server.slice(server.indexOf('sendLegalNoticeEmail'));
  const body = sender.slice(0, sender.indexOf('\n  };'));
  assert.match(body, /if \(!user\?\.id \|\| !user\.legalVersion \|\| user\.legalVersion === LEGAL_VERSION\) return;/);
  assert.match(body, /const row = db\.data\.users\.find\(\(u\) => u\.id === user\.id\);/);
  assert.match(body, /if \(!row\?\.email\) return;/);
  assert.match(body, /catch \(e\) \{ await vendors\.errors\.capture\(e, \{ route: 'legal-notice-email' \}\); \}/);
  assert(!/queued|delivered/.test(body));
});

test('legal mail fires after successful sign-in only, no code', () => {
  const login = server.slice(server.indexOf("'/api/auth/login'"));
  const loginBody = login.slice(0, login.indexOf("'/api/auth/clerk-config'"));
  assert.match(loginBody, /if \(r\.ok\) await sendLegalNoticeEmail\(r\.user\);/);
  const clerk = server.slice(server.indexOf("'/api/auth/clerk-session'"));
  const clerkBody = clerk.slice(0, clerk.indexOf("'/api/auth/logout'"));
  assert.match(clerkBody, /if \(!r\.provisioned\) await sendLegalNoticeEmail\(r\.user\);/);
  const { subject, text } = renderTemplate('legal_notice', { documentName: 'legal pages', version: '2026-12-draft' });
  assert.match(text, /legal pages changed \(version 2026-12-draft\)/);
  assert(!/booking code is|your code is/i.test(subject + text));
});
