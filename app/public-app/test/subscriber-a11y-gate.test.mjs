// Subscriber core accessibility gate (W0-08, UX-001/002/009, QA-020
// board and payment rows). axe-core is not vendored in this repo and no
// package install is approved for this lane, so this gate is
// deterministic: static checks on the canonical subscriber surface
// (app/public-app) plus a real Chromium pass for overflow, target size,
// focus and menu keyboard behaviour when Chromium exists. A skip means
// not measured, never passed. Screen reader and other assistive
// technology behaviour is Not verified by this gate. No WCAG compliance
// claim is made here. The reduced motion exception record stays blocked
// on an owner decision, so compliance wording must not claim it.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { homedir, tmpdir } from 'node:os';
import { join } from 'node:path';

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const css = readFileSync(new URL('../app.css', import.meta.url), 'utf8');
const js = readFileSync(new URL('../app.js', import.meta.url), 'utf8');

const fields = [...html.matchAll(/<(input|select|textarea)\b[^>]*\bid="([^"]+)"[^>]*>/g)]
  .map((m) => ({ tag: m[1], id: m[2], attrs: m[0] }));

test('every field has a visible label, plain help and a linked error slot', () => {
  assert.ok(fields.length >= 50, 'field inventory from the page itself: ' + fields.length);
  const problems = [];
  for (const f of fields) {
    const labelled = new RegExp(`<label[^>]*for="${f.id}"[^>]*>[^<]{2,}`).test(html)
      || new RegExp(`<label[^>]*>[^<]*<(?:input|select|textarea)[^>]*id="${f.id}"`).test(html);
    if (!labelled) problems.push(f.id + ': no visible label');
    if (!f.attrs.includes(`aria-describedby="${f.id}Help ${f.id}Error"`)) {
      problems.push(f.id + ': aria-describedby must link help and error');
    }
    if (!html.includes(`id="${f.id}Help"`)) problems.push(f.id + ': missing help text');
    if (!new RegExp(`id="${f.id}Error"[^>]*hidden`).test(html)) problems.push(f.id + ': missing hidden error slot');
    const lab = html.indexOf(`for="${f.id}"`);
    const help = html.indexOf(`id="${f.id}Help"`);
    const field = html.indexOf(`id="${f.id}"`);
    const err = html.indexOf(`id="${f.id}Error"`);
    if (!(lab > -1 && lab < field && field < err && Math.abs(help - field) < 700)) {
      problems.push(f.id + ': label, help, field, error out of reading order');
    }
  }
  assert.deepEqual(problems, []);
});

test('skip link, landmarks, focus, targets and overflow rules exist in style', () => {
  assert.match(html, /class="skip-link" href="#main"/);
  assert.match(html, /<main id="main" tabindex="-1">/);
  assert.match(html, /<nav aria-label="Subscriber">/);
  assert.match(css, new RegExp(':focus-visible\\{[^}]*outline:3px solid #' + '2E96' + 'FF'));
  assert.match(css, /\.skip-link:focus/);
  assert.match(css, /button,input,select,textarea,summary\{min-height:44px/);
  assert.match(css, /nav a\{[^}]*min-height:44px/);
  assert.match(css, /overflow-wrap:anywhere/);
  assert.match(css, /env\(safe-area-inset-bottom/);
  assert.match(html, /viewport-fit=cover/);
  assert.ok(!html.includes('\u2014') && !css.includes('\u2014'), 'em dash ban on this surface');
});

test('board and payment status are word live regions, not colour alone', () => {
  for (const id of ['boardStatus', 'payStatus', 'copyStatus']) {
    assert.match(html, new RegExp(`id="${id}"[^>]*role="status"[^>]*aria-live="polite"`), id);
  }
  for (const id of ['dailyBoardOut', 'payOut', 'accountOut', 'dashOut']) {
    assert.match(html, new RegExp(`id="${id}"[^>]*role="status"`), id);
  }
  assert.match(html, /Board status: not loaded yet/);
  assert.match(html, /Payment status: not started/);
  // Test-change-reason: trial wording rewritten lane3656 to the next
  // day 3 odds code once for 24 hours; the old same-day wording is
  // intentionally gone.
  assert.match(html, /next day 3 odds code is sent to your dashboard one time only if you have never received it/);
  assert.doesNotMatch(html, /trialStatus|trialOut|trialLegs|conversion preview/);
  assert.match(js, /Board status: /);
  assert.match(js, /Payment status: /);
  assert.match(js, /Code copied/);
  assert.match(js, /Copy failed/);
});

test('account menu, motion pause, help answers and error wiring are in script', () => {
  assert.match(html, /id="accountMenuBtn"[^>]*aria-expanded="false"[^>]*aria-controls="accountMenu"/);
  assert.match(html, /id="accountMenu"[^>]*hidden/);
  assert.match(js, /Escape/);
  assert.match(js, /aria-expanded/);
  // Pause starts playing: pressed false, words say Pause motion.
  assert.match(html, /id="motionPause"[^>]*aria-pressed="false"[^>]*>Pause motion</);
  assert.match(css, /body\.motion-paused[^{]*\{animation-play-state:paused/);
  assert.match(css, /\.offscreen[^{]*\{animation-play-state:paused/);
  assert.match(js, /IntersectionObserver/);
  // Help answers hidden until the reader opens them.
  assert.match(js, /<details class="card"><summary>/);
  // Field errors are set, announced and cleared on typing.
  assert.match(js, /function setFieldError/);
  assert.match(js, /aria-invalid/);
  assert.match(js, /parseField\('guestLegs'/);
  // W0-04 retired the Free Trial conversion preview: no trial legs
  // field or preview route may return to the page script.
  assert.doesNotMatch(js, /trialLegs|conversion-preview|trial-preview/);
  // Hold to confirm names the action and takes Space as well as Enter.
  assert.match(js, /Confirm: /);
  assert.match(js, /e\.key===' '/);
});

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

const STUBS = {
  '/api/tiers': { tiers: [] },
  '/api/code-hub/categories': { categories: ['3 odds'] },
  '/api/rewards': { redeem: [], streakLadder: [] },
  '/api/code-hub': { entries: [] },
  '/api/onboarding': { budgetNote: 'Steps.', tier: 'free-trial', progress: { done: 0, total: 1 }, steps: [{ id: 'a', label: 'Sign in', href: '#account', done: false }], current: 'a', billingTrust: ['Billing words.'] },
  '/api/help': { articles: [{ title: 'How do codes work?', body: 'Copy the code, then load it at the bookmaker.' }], tags: ['board'] },
  '/api/auth/clerk-config': { configured: false, missing: ['CLERK_PUBLISHABLE_KEY'] },
  '/api/board': { status: 'ready', date: '2026-12-24', access: 'free-trial', counts: { fixtures: 2, selections: 1, noBets: 1, bookedSlips: 1 }, slips: [{ name: '3 odds', code: 'ABC123', loadUrl: 'https://example.invalid/load', legs: 3, combinedOdds: 3.1 }], fixtures: [] },
};

test('chromium: phone and desktop overflow, targets, focus, menu, board state', async (t) => {
  const chromePath = findChrome();
  if (!chromePath) return t.skip('no Chromium found (set CHROME_PATH); browser behaviour not measured');
  const files = { '/': [html, 'text/html'], '/index.html': [html, 'text/html'], '/app.css': [css, 'text/css'], '/app.js': [js, 'text/javascript'] };
  const server = createServer((req, res) => {
    const path = new URL(req.url, 'http://x').pathname;
    if (files[path]) { res.writeHead(200, { 'content-type': files[path][1] }); return res.end(files[path][0]); }
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify(STUBS[path] || {}));
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const chrome = spawn(chromePath, ['--headless=new', '--no-sandbox', '--disable-gpu', '--remote-debugging-port=0',
    `--user-data-dir=${mkdtempSync(join(tmpdir(), 'a11y-chrome-'))}`, 'about:blank'], { stdio: ['ignore', 'pipe', 'pipe'] });
  try {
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
      if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails).slice(0, 600));
      return result.result.value;
    };
    const waitFor = async (expr, label) => {
      for (let i = 0; i < 200; i++) {
        if (await evaluate(expr)) return;
        await new Promise((r) => setTimeout(r, 50));
      }
      throw new Error('timeout waiting for ' + label);
    };
    const failures = [];
    const measure = (label) => evaluate(`(() => {
      const vw = document.documentElement.clientWidth;
      const wide = [...document.querySelectorAll('body *')].filter((el) => {
        const r = el.getBoundingClientRect();
        return r.width > 0 && (r.right > vw + 1 || r.left < -1);
      }).slice(0, 5).map((el) => el.tagName + '#' + el.id + ' right=' + Math.round(el.getBoundingClientRect().right));
      const small = [...document.querySelectorAll('button,a,input,select,textarea,summary')].filter((el) => {
        const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
        if (el.classList.contains('skip-link')) return false; // hidden until focus; focused size asserted below
        if (el.type === 'checkbox') { const lab = el.closest('label'); const lh = lab ? lab.getBoundingClientRect().height : 0; return lh > 0 && lh < 43.5; }
        return r.width > 0 && s.visibility !== 'hidden' && el.offsetParent !== null && r.height < 43.5;
      }).slice(0, 8).map((el) => el.tagName + '#' + el.id + ' h=' + Math.round(el.getBoundingClientRect().height) + ' ' + (el.textContent || '').trim().slice(0, 30));
      return { vw, scrollWidth: document.documentElement.scrollWidth, wide, small };
    })()`).then((m) => {
      if (m.scrollWidth > m.vw + 1) failures.push(`${label}: sideways scroll ${m.scrollWidth} over ${m.vw}`);
      for (const w of m.wide) failures.push(`${label}: past viewport ${w}`);
      for (const s of m.small) failures.push(`${label}: target under 44px ${s}`);
      return m;
    });

    for (const [width, height, mobile] of [[390, 844, true], [1280, 900, false]]) {
      await page('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile });
      await page('Page.navigate', { url: base + '/#home' });
      await waitFor(`document.readyState === 'complete' && !!document.querySelector('#onboardSteps li a')`, 'home render');
      const sections = await evaluate(`[...document.querySelectorAll('main section')].map((s) => s.id)`);
      for (const id of sections) {
        await evaluate(`location.hash = ${JSON.stringify('#' + id)}`);
        await new Promise((r) => setTimeout(r, 80));
        await measure(`${id} at ${width}px`);
      }
      if (process.env.A11Y_SHOTS) {
        await evaluate(`location.hash = '#board'`);
        await new Promise((r) => setTimeout(r, 120));
        const shot = await page('Page.captureScreenshot', { format: 'png' });
        writeFileSync(join(process.env.A11Y_SHOTS, `board-${width}x${height}.png`), Buffer.from(shot.result.data, 'base64'));
      }
    }

    // Keyboard path: skip link focus is visible, menu opens and Escape
    // closes it and returns focus, board load announces a word status.
    await page('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    await page('Page.navigate', { url: base + '/#board' });
    await waitFor(`document.readyState === 'complete' && !!document.querySelector('#boardStatus')`, 'board render');
    const focusOutline = await evaluate(`(() => { const a = document.querySelector('.skip-link'); a.focus();
      const s = getComputedStyle(a); return s.outlineWidth + ' ' + s.outlineStyle + ' h=' + Math.round(a.getBoundingClientRect().height); })()`);
    assert.match(focusOutline, /^3px solid h=(4[4-9]|[5-9]\d)/, 'skip link focus outline and target: ' + focusOutline);
    const menu = await evaluate(`(() => { const b = document.querySelector('#accountMenuBtn'); b.click();
      const open = b.getAttribute('aria-expanded') + '/' + document.querySelector('#accountMenu').hidden;
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      return open + ' -> ' + b.getAttribute('aria-expanded') + '/' + document.querySelector('#accountMenu').hidden
        + ' focusBack=' + (document.activeElement === b); })()`);
    assert.equal(menu, 'true/false -> false/true focusBack=true', 'account menu Escape path');
    await evaluate(`document.querySelector('[data-action="loadDailyBoard"]').click()`);
    await waitFor(`document.querySelector('#boardStatus').textContent.includes('ready')`, 'board ready word status');
    const copyH = await evaluate(`(() => { const b = document.querySelector('#boardSlips [data-copy]');
      return b ? Math.round(b.getBoundingClientRect().height) : -1; })()`);
    assert.ok(copyH >= 44, 'copy code target height ' + copyH);
    await evaluate(`location.hash = '#help'`);
    await waitFor(`document.querySelector('#help').classList.contains('on') && !!document.querySelector('#helpArticles details')`, 'help render');
    const faq = await evaluate(`(() => { const d = document.querySelector('#helpArticles details');
      return d ? 'details open=' + d.open + ' summaryH=' + Math.round(d.querySelector('summary').getBoundingClientRect().height) : 'missing'; })()`);
    assert.match(faq, /^details open=false summaryH=(4[4-9]|[5-9]\d)/, 'help answer hidden until click: ' + faq);
    assert.deepEqual(failures, [], 'browser gate failures:\n' + failures.join('\n'));
    ws.close();
  } finally {
    chrome.kill();
    server.close();
  }
});
