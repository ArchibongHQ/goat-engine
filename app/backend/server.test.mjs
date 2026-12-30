import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, utimesSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { gunzipSync } from 'node:zlib';
import { get } from 'node:http';
import { createApp } from './server.mjs';

test('all-fixtures dashboard route streams gzip, view only, no download', async () => {
  const runDir = mkdtempSync(join(tmpdir(), 'goat-report-'));
  const body = '<html><body>' + '<div class="ff-line">Field: value</div>'.repeat(20000) + '</body></html>';
  writeFileSync(join(runDir, 'report.html'), '<html><body>report</body></html>');
  writeFileSync(join(runDir, 'all_fixtures_2026-12-23.html'), body);
  const old = new Date(Date.now() - 3600_000);
  utimesSync(join(runDir, 'report.html'), old, old);
  const app = createApp({ env: {
    GOAT_REPORT_RUN_DIR: runDir,
    GOAT_REPORT_DATE: '2026-12-23',
    GOAT_TEST_USERS: JSON.stringify({ u1: { tier: 'odogwu', active: true } }),
  } });
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${app.address().port}`;
  try {
    const denied = await fetch(`${base}/api/reports/today/all-fixtures`);
    assert.equal(denied.status, 401);
    const download = await fetch(`${base}/api/reports/today/all-fixtures?download=1`, {
      headers: { 'x-goat-user-id': 'u1' },
    });
    assert.equal(download.status, 403);
    // Raw http, not fetch: fetch silently decompresses gzip.
    const res = await new Promise((resolve, reject) => {
      get(`${base}/api/reports/today/all-fixtures`, {
        headers: { 'x-goat-user-id': 'u1', 'accept-encoding': 'gzip' },
      }, (r) => {
        const chunks = [];
        r.on('data', (c) => chunks.push(c));
        r.on('end', () => resolve({ status: r.statusCode, headers: r.headers, raw: Buffer.concat(chunks) }));
      }).on('error', reject);
    });
    assert.equal(res.status, 200);
    assert.equal(res.headers['content-encoding'], 'gzip');
    assert.match(res.headers['content-disposition'], /^inline/);
    const raw = res.raw;
    assert.ok(raw.length < body.length / 5, `gzip ${raw.length} vs raw ${body.length}`);
    const html = gunzipSync(raw).toString('utf8');
    assert.match(html, /Field: value/);
    assert.match(html, /contextmenu/);
  } finally {
    app.close();
  }
});

test('unknown tier on chat-delay is a named 400, never a server crash', async () => {
  const app = createApp({ env: {} });
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${app.address().port}`;
  try {
    for (const name of ['premium', '%20%20', 'constructor']) {
      const bad = await fetch(`${base}/api/chat-delay?tier=${name}`);
      assert.equal(bad.status, 400, name);
      const body = await bad.json();
      assert.equal(body.error, 'unknown_tier', name);
      assert.ok(body.referenceId, name);
    }
    // The process must still answer after the bad request.
    const health = await fetch(`${base}/health`);
    assert.equal(health.status, 200);
    const good = await fetch(`${base}/api/chat-delay?tier=odogwu`);
    assert.equal(good.status, 200);
  } finally {
    app.close();
  }
});
