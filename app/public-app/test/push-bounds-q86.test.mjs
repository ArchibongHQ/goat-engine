// Q86 push subscription bounds (B18, 18 Dec 2026): the store is
// in memory until deploy, so one account must not grow it without
// limit, and a stored endpoint must be safe for the future sender
// to call. Localhost proof only, stays BUILT.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createPushStore } from '../first-run.mjs';

const keys = { p256dh: 'public-key-shape', auth: 'auth-shape' };
const sub = (endpoint, k = keys) => ({ endpoint, keys: k });

test('Q86 bounds: credential, local and oversized endpoints refused, nothing stored', () => {
  const store = createPushStore({ env: {} });
  for (const endpoint of [
    'https://user:pass@push.example.com/sub/1',
    'https://localhost/sub/1',
    'https://127.0.0.1/sub/1',
    'https://10.0.0.5/sub/1',
    'https://192.168.1.5/sub/1',
    'https://[::1]/sub/1',
    `https://push.example.com/${'x'.repeat(2100)}`,
  ]) {
    const r = store.subscribe('u1', sub(endpoint));
    assert.equal(r.ok, false, endpoint.slice(0, 60));
  }
  assert.equal(store.count('u1'), 0);
});

test('Q86 bounds: malformed or oversized keys refused, nothing stored', () => {
  const store = createPushStore({ env: {} });
  for (const k of [
    { p256dh: 'has spaces in it', auth: 'auth-shape' },
    { p256dh: 'public-key-shape', auth: 'x'.repeat(300) },
    { p256dh: 42, auth: 'auth-shape' },
    { p256dh: 'public-key-shape' },
  ]) {
    const r = store.subscribe('u1', sub('https://push.example.com/sub/1', k));
    assert.equal(r.ok, false, JSON.stringify(k).slice(0, 60));
  }
  assert.equal(store.count('u1'), 0);
});

test('Q86 bounds: per user cap, replay of a stored endpoint still works at cap', () => {
  const store = createPushStore({ env: {} });
  for (let i = 0; i < 10; i += 1) {
    assert.equal(store.subscribe('u1', sub(`https://push.example.com/sub/${i}`)).ok, true);
  }
  const over = store.subscribe('u1', sub('https://push.example.com/sub/extra'));
  assert.equal(over.ok, false);
  assert.equal(over.reason, 'too_many_subscriptions');
  assert.equal(store.count('u1'), 10);
  // Re-subscribing a known endpoint refreshes keys, it is not a new slot.
  assert.equal(store.subscribe('u1', sub('https://push.example.com/sub/0')).ok, true);
  assert.equal(store.count('u1'), 10);
  // The cap is per user, another account is unaffected.
  assert.equal(store.subscribe('u2', sub('https://push.example.com/sub/extra')).ok, true);
});

test('Q86 bounds: unsubscribe needs a string endpoint and only removes own', () => {
  const store = createPushStore({ env: {} });
  store.subscribe('u1', sub('https://push.example.com/sub/1'));
  assert.equal(store.unsubscribe('u1', { endpoint: 'x' }).removed, false);
  assert.equal(store.unsubscribe('u2', 'https://push.example.com/sub/1').removed, false);
  assert.equal(store.count('u1'), 1);
  assert.equal(store.unsubscribe('u1', 'https://push.example.com/sub/1').removed, true);
});
