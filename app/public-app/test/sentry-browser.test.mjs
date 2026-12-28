// Sentry browser capture: dark module, explicit enable, redacted
// events only. No page address query, user agent, cookie, storage,
// form data, or breadcrumb may ride along.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  parseBrowserDsn, buildBrowserEvent, installSentryBrowserCapture,
} from '../sentry-browser.mjs';

const DSN = 'https://0123456789abcdef0123456789abcdef@o123.ingest.de.sentry.io/456';

function fakeWindow() {
  const listeners = new Map();
  return {
    location: { pathname: '/board', search: '?code=secret', hash: '#x' },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type, fn) { if (listeners.get(type) === fn) listeners.delete(type); },
    listeners,
  };
}

test('DSN parser accepts Sentry ingest hosts and refuses lookalikes', () => {
  const parsed = parseBrowserDsn(DSN);
  assert.equal(parsed.projectId, '456');
  assert.match(parsed.envelopeUrl, /^https:\/\/o123\.ingest\.de\.sentry\.io\/api\/456\/envelope\//);
  assert.equal(parseBrowserDsn('https://0123456789abcdef0123456789abcdef@o123.ingest.sentry.io.evil.example/456'), null);
  assert.equal(parseBrowserDsn('https://0123456789abcdef0123456789abcdef:secret@o123.ingest.sentry.io/456'), null);
  assert.equal(parseBrowserDsn('http://0123456789abcdef0123456789abcdef@o123.ingest.sentry.io/456'), null);
  assert.equal(parseBrowserDsn(''), null);
});

test('event builder redacts personal data and keeps route path only', () => {
  const error = new Error('failed for person@example.com token=abc123456789 phone 08031234567');
  error.stack = 'Error: x\n at run (https://example.test/app.js?code=secret:10:5)\n at main (https://example.test/main.js:2:1)';
  const event = buildBrowserEvent({
    error, route: 'https://example.test/board?code=secret#top',
    environment: 'production', release: 'release_absent',
    now: () => new Date('2026-12-28T04:30:00Z'), eventId: 'a'.repeat(32),
  });
  const text = JSON.stringify(event);
  assert.equal(event.tags.route, '/board');
  assert.doesNotMatch(text, /person@example|abc123456789|08031234567|code=secret/);
  assert.match(text, /app\.js:10/);
  assert.equal(event.level, 'error');
  assert.equal(event.platform, 'javascript');
});

test('install refuses by name when not explicitly enabled', () => {
  const win = fakeWindow();
  const off = installSentryBrowserCapture({ window: win, dsn: DSN, enabled: false, fetchImpl: async () => { throw new Error('no'); } });
  assert.equal(off.ok, false);
  assert.equal(off.reason, 'browser_capture_not_enabled');
  assert.equal(win.listeners.size, 0);
  const bad = installSentryBrowserCapture({ window: win, dsn: 'nope', enabled: true, fetchImpl: async () => ({ ok: true }) });
  assert.equal(bad.reason, 'sentry_dsn_invalid');
  assert.equal(win.listeners.size, 0);
});

test('error listener sends one redacted envelope and returns event id', async () => {
  const win = fakeWindow();
  const calls = [];
  const handle = installSentryBrowserCapture({
    window: win, dsn: DSN, enabled: true, environment: 'production',
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return { ok: true, status: 200, json: async () => ({ id: 'b'.repeat(32) }) };
    },
  });
  assert.equal(handle.ok, true);
  const result = await win.listeners.get('error')({ error: new Error('boom person@example.com') });
  assert.equal(result.captured, true);
  assert.equal(result.eventId, 'b'.repeat(32));
  assert.equal(calls.length, 1);
  assert.match(calls[0].url, /sentry_key=0123456789abcdef/);
  assert.doesNotMatch(calls[0].init.body, /person@example|code=secret/);
  assert.equal(calls[0].init.credentials, 'omit');
  handle.uninstall();
  assert.equal(win.listeners.size, 0);
});

test('unhandled rejection is captured and storm cap refuses by name', async () => {
  const win = fakeWindow();
  let calls = 0;
  const handle = installSentryBrowserCapture({
    window: win, dsn: DSN, enabled: true, maxEvents: 1,
    fetchImpl: async () => { calls += 1; return { ok: true, status: 200, json: async () => ({}) }; },
  });
  const first = await win.listeners.get('unhandledrejection')({ reason: new Error('one') });
  const second = await handle.capture(new Error('two'));
  assert.equal(first.captured, true);
  assert.equal(second.captured, false);
  assert.equal(second.reason, 'browser_capture_storm_cap');
  assert.equal(calls, 1);
});

test('vendor failure never throws into the page', async () => {
  const win = fakeWindow();
  const handle = installSentryBrowserCapture({
    window: win, dsn: DSN, enabled: true,
    fetchImpl: async () => { throw new Error('down'); },
  });
  const result = await handle.capture(new Error('boom'));
  assert.deepEqual(
    { captured: result.captured, reason: result.reason },
    { captured: false, reason: 'vendor_unavailable' },
  );
});

test('double install on one window refuses instead of doubling sends', () => {
  const win = fakeWindow();
  const fetchImpl = async () => ({ ok: true, status: 200, json: async () => ({}) });
  const first = installSentryBrowserCapture({ window: win, dsn: DSN, enabled: true, fetchImpl });
  const second = installSentryBrowserCapture({ window: win, dsn: DSN, enabled: true, fetchImpl });
  assert.equal(first.ok, true);
  assert.equal(second.ok, false);
  assert.equal(second.reason, 'browser_capture_already_installed');
  first.uninstall();
});
