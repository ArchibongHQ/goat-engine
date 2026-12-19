import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createMappingTable } from '../src/mapping.js';
import { createAdapterRegistry } from '../src/adapter.js';
import {
  createConversionService, createQuotaLedger,
  CONVERSION_PRICE_STALE_AFTER_MS,
} from '../src/service.js';

// EU prep: conversion results carry no prices today, so the best
// price table cannot read them. The capture shape is per book:
// each converted leg may carry one price with source conversion
// and the time the adapter captured it. No capture time means no
// price, and the time is never filled with now. Old captures are
// labelled stale, the same 15 minute window the best price table
// uses, so a stale board time can never read as a fresh price.

const NOW = Date.parse('2026-12-19T12:00:00.000Z');
const iso = (ms) => new Date(ms).toISOString();

function service(convertLeg, { now = () => NOW } = {}) {
  const table = createMappingTable({ version: 1, entries: [
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja',
      sourceMarket: '1x2', targetMarket: '1x2',
      equivalence: 'exact', flags: [] },
  ] });
  const reg = createAdapterRegistry();
  reg.register({ bookmaker: 'bet9ja', kind: 'local-stub',
    authMode: 'logged-out', convertLeg });
  return createConversionService({ mappingTable: table, registry: reg,
    quotaLedger: createQuotaLedger({ 'user-1': 5 }),
    sleeper: async () => {}, minDelayMs: 0, now });
}

const req = (key = 'attempt-1') => ({ userId: 'user-1',
  idempotencyKey: key, authMode: 'logged-out',
  sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja',
  legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] });

test('fresh capture: leg carries per book price, source and capturedAt', async () => {
  const svc = service(async () => ({ ok: true, flags: [],
    price: { odds: 2.1, capturedAt: iso(NOW - 60_000) } }));
  const out = await svc.convert(req());
  assert.equal(out.status, 'complete');
  const leg = out.legs[0];
  assert.deepEqual(leg.prices, [{ bookmaker: 'bet9ja', odds: 2.1,
    source: 'conversion', capturedAt: iso(NOW - 60_000) }]);
  assert.equal(leg.priceCapture.source, 'conversion');
  assert.equal(leg.priceCapture.bookmaker, 'bet9ja');
  assert.equal(leg.priceCapture.capturedAt, iso(NOW - 60_000));
  assert.equal(leg.priceCapture.stale, false);
  assert.match(leg.priceCapture.label, /captured/i);
  assert.doesNotMatch(leg.priceCapture.label, /stale/i);
  assert.equal(out.priceCapture.bookmaker, 'bet9ja');
  assert.equal(out.priceCapture.source, 'conversion');
  assert.equal(out.priceCapture.capturedAt, iso(NOW - 60_000));
  assert.equal(out.priceCapture.stale, false);
  assert.equal(out.priceCapture.pricedLegs, 1);
});

test('old capture: price kept but labelled stale, never as current', async () => {
  const svc = service(async () => ({ ok: true, flags: [],
    price: { odds: 1.9,
      capturedAt: iso(NOW - CONVERSION_PRICE_STALE_AFTER_MS - 60_000) } }));
  const out = await svc.convert(req());
  const leg = out.legs[0];
  assert.equal(leg.prices.length, 1);
  assert.equal(leg.priceCapture.stale, true);
  assert.match(leg.priceCapture.label, /stale/i);
  assert.ok(leg.flags.includes('price-stale'));
  assert.equal(out.priceCapture.stale, true);
  assert.match(out.priceCapture.label, /stale/i);
});

test('no capture: no price invented, capture time never filled with now', async () => {
  const svc = service(async () => ({ ok: true, flags: [] }));
  const out = await svc.convert(req());
  const leg = out.legs[0];
  assert.deepEqual(leg.prices, []);
  assert.equal(leg.priceCapture.capturedAt, null);
  assert.match(leg.priceCapture.label, /no price captured/i);
  assert.equal(out.priceCapture.capturedAt, null);
  assert.equal(out.priceCapture.pricedLegs, 0);
});

test('incomplete or bad capture: price dropped whole, leg still converts', async () => {
  for (const price of [
    { odds: 2.1 },
    { capturedAt: iso(NOW) },
    { odds: 1, capturedAt: iso(NOW) },
    { odds: 2.1, capturedAt: 'not-a-time' },
    { odds: 2.1, capturedAt: iso(NOW + 60 * 60_000) },
    { odds: 2.1, capturedAt: iso(NOW), source: 'bundle' },
  ]) {
    const svc = service(async () => ({ ok: true, flags: [], price }));
    const out = await svc.convert(req());
    assert.equal(out.status, 'complete');
    assert.deepEqual(out.legs[0].prices, []);
    assert.ok(out.legs[0].flags.includes('price-capture-incomplete'));
  }
});

test('cached result: stale label is worked out again at read time', async () => {
  let nowMs = NOW;
  const svc = service(async () => ({ ok: true, flags: [],
    price: { odds: 2.1, capturedAt: iso(NOW - 60_000) } }),
  { now: () => nowMs });
  const first = await svc.convert(req('attempt-1'));
  assert.equal(first.legs[0].priceCapture.stale, false);
  nowMs = NOW + 20 * 60_000;
  const hit = await svc.convert(req('attempt-2'));
  assert.equal(hit.cached, true);
  assert.equal(hit.legs[0].priceCapture.stale, true);
  assert.match(hit.legs[0].priceCapture.label, /stale/i);
  assert.equal(hit.priceCapture.stale, true);
});
