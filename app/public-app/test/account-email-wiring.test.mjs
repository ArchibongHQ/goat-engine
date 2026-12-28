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
