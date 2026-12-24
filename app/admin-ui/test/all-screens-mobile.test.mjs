// Every admin screen at phone width: no clipped column, no sideways
// scroll. Real Chromium, overflow measured WITHOUT excluding .tablewrap,
// seeded with long values so each table actually renders rows to measure.
// Failures are collected across all screens and widths, then asserted
// empty, so one red run names every screen that overflows.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readdirSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const SCREENS = [
  'overview', 'operations', 'agents', 'evaluations', 'notifications', 'access', 'users', 'entitlements', 'payments', 'board', 'challenge', 'analytics',
  'codehub', 'support', 'costs', 'trinity', 'kill', 'audit', 'vendors', 'flags',
  'abuse', 'harm', 'announcements', 'stepup',
];
const NOW = new Date('2026-12-16T12:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();
const LONG = 'seeded-record-with-a-deliberately-long-unbroken-identifier-0001';
// A marker that only appears when the screen rendered its seeded or
// default rows, so an error or empty state cannot pass as proof.
const MARKERS = {
  overview: 'Free Trial', operations: 'Pipeline stages', agents: 'Vercel Token Pass allowance', evaluations: 'Workflow evaluation tiles', notifications: 'Notification channels', access: 'permissions across', users: LONG, entitlements: LONG, payments: LONG,
  board: LONG, challenge: 'Seeded challenge entry', codehub: 'Seeded Code Hub post', trinity: 'Token Pass tier, owner option for wiring time',
  support: 'draft_prepared', costs: 'Paystack', kill: 'bundle:publish',
  audit: LONG, vendors: 'placeholder_not_configured', flags: 'conversion',
  abuse: 'Trial farming', harm: LONG, announcements: 'Seeded announcement',
  stepup: 'local-owner', analytics: 'Umami counting',
};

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

test('all 24 admin screens plus login fit 390px and 360px with no horizontal scroll', async (t) => {
  const chromePath = findChrome();
  if (!chromePath) return t.skip('no Chromium found (set CHROME_PATH); overflow not measured');

  const server = createApp({
    now: () => new Date(NOW),
    env: { ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder' },
    seed: {
      users: [{ id: LONG, tier: 'jjc', status: 'active', betaCohort: 'founding', foundingBadge: true }],
      entitlements: [{ id: LONG, userId: LONG, tier: 'obong-owo', status: 'active', expiresAt: relative(30 * DAY) }],
      payments: [{ id: LONG, userId: LONG, amount: 1899, status: 'paid', reconciled: false }],
      boardRuns: [{ id: LONG, date: '2026-12-16', status: 'withheld_incident_open', fixtures: 125 }],
      incidents: [{ id: 'seed-inc', title: 'Seeded withheld incident with a deliberately long title about the morning board', status: 'open' }],
      challengeQueue: [{ id: 'seed-ch', title: 'Seeded challenge entry with a deliberately long title for moderation', status: 'pending' }],
      prizes: [{ id: 'seed-prize', title: 'Seeded prize with a deliberately long fulfilment title', status: 'pending' }],
      codeHubQueue: [{ id: 'seed-code', title: 'Seeded Code Hub post with a deliberately long shared code title', bookmaker: 'seeded-bookmaker-with-long-name', status: 'pending' }],
      supportQueue: [
        { id: 'seed-support-1', title: 'Seeded support thread with a deliberately long title about payment confirming', tag: 'payments', status: 'draft_prepared', draft: 'Seeded draft reply that is long enough to need wrapping on a phone screen instead of pushing the table sideways.', approvedByRole: null },
      ],
      announcements: [{ id: 'seed-ann', title: 'Seeded announcement with a deliberately long title for the community', text: 'Seeded announcement text that is long enough to need wrapping on a phone screen instead of pushing sideways.', publishedAt: '2026-12-16T09:00:00.000Z', repliesEnabled: false }],
      selfExclusions: [{ id: LONG, userId: LONG, status: 'active', endsAt: relative(180 * DAY) }],
      costFeed: [{ vendor: 'Paystack', spent: 900, cap: 1000, currency: 'NGN' }],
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
      body: JSON.stringify({ username: 'owner',
        password: 'local-admin-placeholder' }),
    }).then((r) => r.json());
    assert.ok(login.token, 'admin login for mobile proof');
    // One audited action with a long unbroken reason, so the audit table
    // renders a row with the hardest value shape it can hold.
    const seeded = await fetch(base + '/api/local-placeholder/queue-item', {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: 'Bearer ' + login.token },
      body: JSON.stringify({ kind: 'incident', reason: LONG }),
    });
    assert.ok(seeded.ok, 'seed an audit entry for the audit screen: HTTP ' + seeded.status);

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
      for (let i = 0; i < 200; i++) {
        if (await evaluate(expr)) return;
        await new Promise((r) => setTimeout(r, 50));
      }
      throw new Error('timeout waiting for ' + label);
    };
    const measure = () => evaluate(`(() => {
      const vw = document.documentElement.clientWidth;
      // Content box of the visible screen (or login shell): an element can
      // stay inside the viewport yet still spill past its card padding.
      const host = document.querySelector('section.screen.active') || document.querySelector('#login');
      const hostRect = host.getBoundingClientRect();
      const hostStyle = getComputedStyle(host);
      const contentLeft = hostRect.left + parseFloat(hostStyle.paddingLeft);
      const contentRight = hostRect.right - parseFloat(hostStyle.paddingRight);
      const wide = [...document.querySelectorAll('body *')]
        .filter((el) => {
          const r = el.getBoundingClientRect();
          if (!(r.width > 0) || r.right > vw + 1 || r.left < -1) return r.width > 0 && (r.right > vw + 1 || r.left < -1);
          return host.contains(el) && el !== host && (r.right > contentRight + 1 || r.left < contentLeft - 1);
        })
        .slice(0, 5).map((el) => el.tagName + '.' + el.className + ' left=' + Math.round(el.getBoundingClientRect().left) + ' right=' + Math.round(el.getBoundingClientRect().right) + ' contentRight=' + Math.round(contentRight));
      const wraps = [...document.querySelectorAll('section.screen.active .tablewrap')]
        .filter((w) => w.scrollWidth > w.clientWidth + 1)
        .map((w) => 'tablewrap scrollWidth ' + w.scrollWidth + ' > clientWidth ' + w.clientWidth);
      return { vw, docScrollWidth: document.documentElement.scrollWidth, wide, wraps };
    })()`);

    const failures = [];
    const check = async (width, name) => {
      const m = await measure();
      if (m.docScrollWidth !== m.vw) failures.push(`${name} at ${width}px: page scrolls sideways, docScrollWidth ${m.docScrollWidth} vs viewport ${m.vw}`);
      for (const w of m.wide) failures.push(`${name} at ${width}px: element past viewport (tablewrap included): ${w}`);
      for (const w of m.wraps) failures.push(`${name} at ${width}px: ${w}`);
    };

    for (const width of [390, 360]) {
      await page('Emulation.setDeviceMetricsOverride', { width, height: 844, deviceScaleFactor: 2, mobile: true });
      await page('Page.navigate', { url: base + '/' });
      await waitFor(`document.readyState === 'complete' && !!document.querySelector('#login:not(.hidden)')`, 'login render');
      await new Promise((r) => setTimeout(r, 100));
      await check(width, 'login');

      await evaluate(`sessionStorage.setItem('adminToken', ${JSON.stringify(login.token)}); location.reload();`);
      await waitFor(`!!document.querySelector('section.screen.active')`, 'app render');
      for (const id of SCREENS) {
        await evaluate(`document.querySelector('nav button[data-screen="${id}"]').click()`);
        await waitFor(
          `document.querySelector('section.screen.active')?.id === 'screen-${id}'`
          + ` && !!document.querySelector('section.screen.active h2')`
          + ` && document.querySelector('section.screen.active').textContent.includes(${JSON.stringify(MARKERS[id])})`,
          id + ' render');
        await new Promise((r) => setTimeout(r, 100));
        await check(width, id);
      }
      await evaluate(`sessionStorage.removeItem('adminToken')`);
    }
    assert.deepEqual(failures, [], 'mobile overflow failures:\n' + failures.join('\n'));
    ws.close();
  } finally {
    chrome.kill();
    server.close();
  }
});
