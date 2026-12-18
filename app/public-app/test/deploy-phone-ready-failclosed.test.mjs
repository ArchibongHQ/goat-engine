// Deploy phone-ready fail-closed (D10 refill, 18 Dec 2026 WAT).
// The phone-ready check is buy-day proof that the public page
// serves. A sick health answer, an error page, a redirect or a
// hung server must not read as phone ready.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const page = '<!doctype html><html><head><meta charset="utf-8">'
  + '<meta name="viewport" content="width=device-width, initial-scale=1">'
  + '</head><body>ok</body></html>';

async function runCheck(handler, env = {}) {
  const server = createServer((req,res)=>{res.setHeader('connection','close');handler(req,res);});
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    return await new Promise((resolve) => {
      const child = spawn('node', ['deploy/phone-ready-check.mjs'], {
        cwd: root,
        env: { ...process.env, ...env, BASE_URL: env.BASE_URL || (env.TRAILING ? `${base}/` : base) },
      });
      let out = '';
      let err = '';
      child.stdout.on('data', (d) => { out += d; });
      child.stderr.on('data', (d) => { err += d; });
      const kill = setTimeout(() => child.kill('SIGKILL'), 8000);
      child.on('exit', (code) => { clearTimeout(kill); resolve({ code, out, err }); });
    });
  } finally {
    server.closeAllConnections?.();
    await new Promise((r) => server.close(r));
  }
}

const good = (req, res) => {
  if (req.url === '/health') {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ ok: true }));
  } else {
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    res.end(page);
  }
};

test('a healthy page passes, trailing slash included', async () => {
  const r = await runCheck(good);
  assert.equal(r.code, 0, r.err);
  const slash = await runCheck(good, { TRAILING: '1' });
  assert.equal(slash.code, 0, slash.err);
});

test('a sick health answer cannot pass', async () => {
  for (const [status, type, body] of [
    [500, 'application/json', JSON.stringify({ ok: true })],
    [200, 'application/json', JSON.stringify({ ok: 'yes' })],
    [200, 'text/html', JSON.stringify({ ok: true })],
    [302, 'application/json', JSON.stringify({ ok: true })],
  ]) {
    const r = await runCheck((req, res) => {
      if (req.url === '/health') {
        res.writeHead(status, { 'content-type': type, location: '/health' });
        res.end(body);
      } else good(req, res);
    });
    assert.notEqual(r.code, 0, `${status} ${type} ${body}`);
  }
});

test('an error or redirect home page cannot pass', async () => {
  for (const status of [404, 500, 302]) {
    const r = await runCheck((req, res) => {
      if (req.url === '/health') return good(req, res);
      res.writeHead(status, { 'content-type': 'text/html', location: '/' });
      res.end(page);
    });
    assert.notEqual(r.code, 0, `home ${status}`);
  }
  const commented = await runCheck((req, res) => {
    if (req.url === '/health') return good(req, res);
    res.writeHead(200, { 'content-type': 'text/html' });
    res.end('<!doctype html><!-- name="viewport" width=device-width charset="utf-8" --><p>x</p>');
  });
  assert.notEqual(commented.code, 0, 'viewport only in a comment');
});

test('a bad base url and a hung server fail closed', async () => {
  for (const BASE_URL of [
    'ftp://127.0.0.1:8788',
    'http://user:pass@127.0.0.1:8788',
    'http://127.0.0.1:8788/?next=/elsewhere',
    'not a url',
  ]) {
    const r = await runCheck(good, { BASE_URL });
    assert.notEqual(r.code, 0, BASE_URL);
    assert.ok(!r.err.includes('pass@'), 'credential never echoed');
  }
  const hung = await runCheck(() => {}, { PHONE_READY_TIMEOUT_MS: '300' });
  assert.notEqual(hung.code, 0, 'hung health must time out');
});
