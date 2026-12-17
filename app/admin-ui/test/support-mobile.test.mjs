// Support table at phone width: no clipped status, no sideways scroll.
// Real Chromium, overflow measured WITHOUT excluding .tablewrap, so a
// table that scrolls inside its wrapper fails here instead of passing.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readdirSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

function findChrome() {
  const candidates = [process.env.CHROME_PATH, '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser'];
  const cache = join(homedir(), '.cache', 'ms-playwright');
  if (existsSync(cache)) {
    for (const dir of readdirSync(cache).filter((d) => d.startsWith('chromium-')).sort().reverse()) {
      candidates.push(join(cache, dir, 'chrome-linux64', 'chrome'), join(cache, dir, 'chrome-linux', 'chrome'));
    }
  }
  return candidates.find((p) => p && existsSync(p)) || null;
}

test('support queue fits 390px and 360px with no horizontal scroll or clipped status', async (t) => {
  const chromePath = findChrome();
  if (!chromePath) return t.skip('no Chromium found (set CHROME_PATH); overflow not measured');

  const server = createApp({
    env: { ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder' },
    seed: {
      supportQueue: [
        { id: 'seed-support-1', title: 'Seeded support thread with a deliberately long title about payment confirming', tag: 'payments', status: 'draft_prepared', draft: 'Seeded draft reply that is long enough to need wrapping on a phone screen instead of pushing the table sideways.', approvedByRole: null },
        { id: 'seed-support-2', title: 'Seeded support thread: code conversion', tag: 'codes', status: 'open', draft: null, approvedByRole: null },
      ],
    },
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const chrome = spawn(chromePath, [
    '--headless=new', '--no-sandbox', '--disable-gpu', '--remote-debugging-port=0',
    `--user-data-dir=${mkdtempSync(join(tmpdir(), 'goat-chrome-'))}`, 'about:blank',
  ], { stdio: ['ignore', 'pipe', 'pipe'] });
  try {
    const login = await fetch(base + '/api/auth/login', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ username: 'admin', password: 'local-admin-placeholder' }),
    }).then((r) => r.json());
    assert.ok(login.token, 'admin login for mobile proof');

    const wsUrl = await new Promise((resolve, reject) => {
      let buf = '';
      const timer = setTimeout(() => reject(new Error('chrome start timeout: ' + buf)), 20000);
      chrome.stderr.on('data', (d) => {
        buf += d;
        const m = /DevTools listening on (ws:\/\/\S+)/.exec(buf);
        if (m) { clearTimeout(timer); resolve(m[1]); }
      });
    });
    const ws = new WebSocket(wsUrl);
    await new Promise((r) => ws.addEventListener('open', r, { once: true }));
    let seq = 0; const pending = new Map();
    ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
    });
    const send = (method, params = {}, sessionId) => new Promise((resolve) => {
      const id = ++seq; pending.set(id, resolve);
      ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    });
    const { result: { targetId } } = await send('Target.createTarget', { url: 'about:blank' });
    const { result: { sessionId } } = await send('Target.attachToTarget', { targetId, flatten: true });
    const page = (method, params) => send(method, params, sessionId);
    await page('Page.enable'); await page('Runtime.enable');
    const evaluate = async (expression) => {
      const { result } = await page('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
      if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
      return result.result.value;
    };
    const waitFor = async (expr, label) => {
      for (let i = 0; i < 60; i++) {
        if (await evaluate(expr)) return;
        await new Promise((r) => setTimeout(r, 250));
      }
      throw new Error('timeout waiting for ' + label);
    };

    for (const width of [390, 360]) {
      await page('Emulation.setDeviceMetricsOverride', { width, height: 844, deviceScaleFactor: 2, mobile: true });
      await page('Page.navigate', { url: base + '/' });
      await waitFor(`document.readyState === 'complete'`, 'load');
      await evaluate(`sessionStorage.setItem('adminToken', ${JSON.stringify(login.token)}); location.reload();`);
      await waitFor(`!!document.querySelector('section.screen.active')`, 'overview render');
      await evaluate(`[...document.querySelectorAll('nav button')].find((b) => b.textContent.includes('Support')).click()`);
      await waitFor(`document.querySelector('section.screen.active h2')?.textContent.includes('Support') && document.body.textContent.includes('draft_prepared')`, 'support render');
      await new Promise((r) => setTimeout(r, 400));

      const m = await evaluate(`(() => {
        const vw = document.documentElement.clientWidth;
        const wide = [...document.querySelectorAll('body *')]
          .filter((el) => el.getBoundingClientRect().right > vw + 1)
          .slice(0, 5).map((el) => el.tagName + '.' + el.className + ' right=' + Math.round(el.getBoundingClientRect().right));
        const wraps = [...document.querySelectorAll('section.screen.active .tablewrap')]
          .map((w) => ({ scrollWidth: w.scrollWidth, clientWidth: w.clientWidth }));
        const statusCell = [...document.querySelectorAll('section.screen.active td')]
          .find((td) => td.textContent.trim() === 'draft_prepared');
        const approve = document.querySelector('button[data-decision="draft-approve"]');
        const rect = (el) => el ? { left: Math.round(el.getBoundingClientRect().left), right: Math.round(el.getBoundingClientRect().right) } : null;
        return { vw, docScrollWidth: document.documentElement.scrollWidth, wide, wraps,
          status: rect(statusCell), approve: rect(approve) };
      })()`);

      assert.equal(m.docScrollWidth, m.vw, `page scrolls sideways at ${width}px`);
      assert.deepEqual(m.wide, [], `elements past the ${width}px viewport (tablewrap included): ${m.wide.join(', ')}`);
      for (const w of m.wraps) {
        assert.ok(w.scrollWidth <= w.clientWidth + 1,
          `table wrapper scrolls sideways at ${width}px: scrollWidth ${w.scrollWidth} > clientWidth ${w.clientWidth}`);
      }
      assert.ok(m.status && m.status.right <= m.vw + 1, `status draft_prepared clipped at ${width}px: ${JSON.stringify(m.status)} vs viewport ${m.vw}`);
      assert.ok(m.approve && m.approve.right <= m.vw + 1, `approve button off screen at ${width}px: ${JSON.stringify(m.approve)} vs viewport ${m.vw}`);
    }
    ws.close();
  } finally {
    chrome.kill();
    server.close();
  }
});
