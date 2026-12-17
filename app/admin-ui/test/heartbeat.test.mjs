import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { readFileSync } from 'node:fs';

test('heartbeat SSE requires auth and ticks with status', async () => {
  const app = createApp({ env: { ADMIN_UI_LOCAL_PASSWORD: 'test-pass' } });
  await new Promise((r) => app.listen(0, r));
  const base = `http://127.0.0.1:${app.address().port}`;
  try {
    const anon = await fetch(`${base}/api/heartbeat`);
    assert.equal(anon.status, 401);
    const login = await fetch(`${base}/api/auth/login`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ username: 'viewer', password: 'test-pass' }) });
    const { token } = await login.json();
    const ctrl = new AbortController();
    const res = await fetch(`${base}/api/heartbeat`, { headers: { authorization: `Bearer ${token}` }, signal: ctrl.signal });
    assert.equal(res.status, 200);
    assert.match(res.headers.get('content-type'), /text\/event-stream/);
    const reader = res.body.getReader();
    const first = new TextDecoder().decode((await reader.read()).value);
    assert.match(first, /event: heartbeat/);
    const data = JSON.parse(first.split('data: ')[1].split('\n')[0]);
    assert.equal(data.ok, true);
    assert.ok(data.at && data.counts && data.checks);
    ctrl.abort();
  } finally { app.close(); }
});

test('admin UI consumes the heartbeat and turns red after 5s without a tick', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(html, /id="heartbeat"/);
  assert.match(html, /fetch\('\/api\/heartbeat'/);
  assert.match(html, /Date\.now\(\) - lastTick > 5000/);
  assert.match(html, /Heartbeat lost/);
  assert.match(html, /startHeartbeat\(\);/);
  assert.doesNotMatch(html, /ADMIN_UI_LOCAL_PASSWORD<\/code> environment/);
});
