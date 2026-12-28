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

test('register route wires the welcome template with account id key', () => {
  assert.match(server, /renderTemplate\('welcome'\)/);
  assert.match(server, /idempotencyKey: `welcome:\$\{r\.user\.id\}`/);
  assert.match(server, /from '\.\.\/email\/src\/email\.js'/);
});

test('hardcoded old welcome copy is gone, no code in rendered mail', () => {
  assert(!server.includes('Welcome to GOAT AI'));
  assert(!server.includes('Your local beta account is ready'));
  const { subject, text } = renderTemplate('welcome');
  assert(!/booking code is|your code is/i.test(subject + text));
});

test('send failure never blocks registration, result not read as receipt', () => {
  const route = server.slice(server.indexOf("'/api/auth/register'"));
  const send = route.slice(0, route.indexOf("'/api/auth/login'"));
  assert.match(send, /catch \(e\) \{ await vendors\.errors\.capture/);
  assert(!/queued|delivered/.test(send));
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
