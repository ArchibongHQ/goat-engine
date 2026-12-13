import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createBundleStore, memoryTransport } from '../src/r2.js';
const bundle = { date: '2026-12-13', signature: 'sig', payload: { fixtures: [] } };
test('put/get roundtrip signed bundle', async () => { const s = createBundleStore(memoryTransport()); await s.put(bundle); assert.deepEqual(await s.get('2026-12-13'), bundle); });
test('unsigned bundle rejected', async () => { const s = createBundleStore(memoryTransport()); await assert.rejects(() => s.put({ date: '2026-12-13', payload: {} }), /signature/); });
test('missing returns null, tampered fails closed', async () => { const t = memoryTransport(); const s = createBundleStore(t); assert.equal(await s.get('2026-12-14'), null); t.map.set('bundles/2026-12-13.json', '{"date":"2026-12-13","payload":{}}'); await assert.rejects(() => s.get('2026-12-13'), /signature/); });
test('no transport = unavailable, no network', async () => { const s = createBundleStore(); await assert.rejects(() => s.put(bundle), /unavailable/); await assert.rejects(() => s.get('2026-12-13'), /unavailable/); });
test('bad date key rejected', async () => { const s = createBundleStore(memoryTransport()); await assert.rejects(() => s.get('../etc'), /date/); });
