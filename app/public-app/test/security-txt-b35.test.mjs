// B35: security.txt at the well-known path. The contact is an honest
// placeholder on the reserved example.invalid domain until the real
// domain is bought and the mailbox exists. Localhost only.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';
import { PUBLIC_ROUTES, buildOpenApi, openApiDrift } from '../openapi.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('B35 security.txt served plain text with placeholder contact', async () => {
  const r = await fetch(base + '/.well-known/security.txt');
  assert.equal(r.status, 200);
  assert.match(r.headers.get('content-type') || '', /text\/plain/);
  const body = await r.text();
  assert.match(body, /^Contact: mailto:security@example\.invalid$/m);
  assert.match(body, /^Expires: \d{4}-\d{2}-\d{2}T/m);
  assert.match(body, /^Preferred-Languages: en$/m);
  // Honest gate: the placeholder state is stated in the file itself.
  assert.match(body, /placeholder/i);
  assert.match(body, /before public deploy/i);
  // Served body is the repo file, byte for byte, so they cannot drift.
  const file = readFileSync(new URL('../.well-known/security.txt', import.meta.url), 'utf8');
  assert.equal(body, file);
});

test('B35 security.txt is read only and expires within a year', async () => {
  const post = await fetch(base + '/.well-known/security.txt', { method: 'POST' });
  assert.notEqual(post.status, 200);
  const body = await (await fetch(base + '/.well-known/security.txt')).text();
  const expires = new Date(body.match(/^Expires: (.+)$/m)[1]);
  const days = (expires - Date.now()) / 86400000;
  assert.ok(days > 0 && days < 366, `expires in ${days} days`);
});

test('B57 security.txt is in the OpenAPI route table, public and drift free', () => {
  const route = PUBLIC_ROUTES.find((r) => r.path === '/.well-known/security.txt');
  assert.deepEqual(
    { method: route?.method, auth: route?.auth },
    { method: 'GET', auth: 'public' },
  );
  const doc = buildOpenApi();
  assert.equal(doc.paths['/.well-known/security.txt'].get['x-auth'], 'public');
  const source = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  assert.deepEqual(openApiDrift(source), []);
});
