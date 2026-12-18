// CP-33 saved pair fixture pack (offline only).
//
// The pack on disk is the fixture of record: one saved slip shape
// per direction, replayed through the real conversion service in
// the test suite, with converted count, status and every skipped
// reason asserted exactly. Validation fails closed on a malformed
// pack, so a bad edit breaks the suite instead of quietly
// weakening the proof.
//
// Provenance is synthetic only. Saved real codes stay refused
// until live route proof is ungated on counsel and bookmaker
// terms; accepting one here would let a local stub pose as a
// proven route. Proven wording: SportyBet is the source, 6 local
// shape targets, Betway refused with no link, 0 live routes proven,
// until real codes replay against a live adapter.
import { readFileSync } from 'node:fs';

const SKIP_FLAGS = new Set(['not-equivalent', 'no-equivalent-market',
  'market-unavailable', 'adapter-not-available', 'adapter-killed']);
const FORBIDDEN_KEYS = new Set(['credentials', 'password', 'session', 'code']);

function fail(message) { throw new Error(`pair fixture pack: ${message}`); }
const isText = (v) => typeof v === 'string' && v.trim().length > 0;

function scanKeys(value) {
  if (Array.isArray(value)) { value.forEach(scanKeys); return; }
  if (value && typeof value === 'object') {
    for (const [key, inner] of Object.entries(value)) {
      if (FORBIDDEN_KEYS.has(key)) {
        fail(`fixtures must never carry ${key}`);
      }
      scanKeys(inner);
    }
  }
}

export function validatePairFixturePack(pack) {
  if (!pack || typeof pack !== 'object' || Array.isArray(pack)) fail('pack must be an object');
  scanKeys(pack);
  if (pack.schemaVersion !== 1) fail('schemaVersion must be 1');
  if (pack.provenance !== 'synthetic') {
    fail('provenance must be synthetic until live route proof is ungated');
  }
  if (!isText(pack.label)) fail('label is required');
  if (!Array.isArray(pack.pairs) || pack.pairs.length === 0) fail('pairs must be a non-empty array');
  const ids = new Set();
  const directions = new Set();
  for (const pair of pack.pairs) {
    if (!isText(pair?.id)) fail('every pair needs an id');
    if (ids.has(pair.id)) fail(`duplicate pair id: ${pair.id}`);
    ids.add(pair.id);
    if (!isText(pair.sourceBookmaker) || !isText(pair.targetBookmaker)) {
      fail(`pair ${pair.id} needs source and target bookmakers`);
    }
    if (pair.sourceBookmaker === pair.targetBookmaker) {
      fail(`pair ${pair.id} source and target must differ`);
    }
    const direction = `${pair.sourceBookmaker}->${pair.targetBookmaker}`;
    if (directions.has(direction)) fail(`duplicate direction: ${direction}`);
    directions.add(direction);
    if (!Array.isArray(pair.legs) || pair.legs.length < 1 || pair.legs.length > 50) {
      fail(`pair ${pair.id} legs must hold 1 to 50 legs`);
    }
    const legIds = new Set();
    for (const leg of pair.legs) {
      if (!isText(leg?.fixtureId) || !isText(leg.market) || !isText(leg.selection)) {
        fail(`pair ${pair.id} every leg needs fixtureId, market and selection`);
      }
      if (legIds.has(leg.fixtureId)) fail(`pair ${pair.id} duplicate leg: ${leg.fixtureId}`);
      legIds.add(leg.fixtureId);
    }
    const expect = pair.expect ?? {};
    if (!Number.isInteger(expect.converted)
      || expect.converted < 0 || expect.converted > pair.legs.length) {
      fail(`pair ${pair.id} expect.converted must count its legs`);
    }
    const wantStatus = expect.converted === pair.legs.length ? 'complete'
      : expect.converted > 0 ? 'partial' : 'failed';
    if (expect.status !== wantStatus) {
      fail(`pair ${pair.id} expect.status must be ${wantStatus} for its converted count`);
    }
    if (!Array.isArray(expect.skipped)
      || expect.skipped.length !== pair.legs.length - expect.converted) {
      fail(`pair ${pair.id} expect.skipped must name every unconverted leg`);
    }
    const skippedIds = new Set();
    for (const skipped of expect.skipped) {
      if (!legIds.has(skipped?.fixtureId) || skippedIds.has(skipped.fixtureId)) {
        fail(`pair ${pair.id} expect.skipped names an unknown or repeated leg`);
      }
      skippedIds.add(skipped.fixtureId);
      if (!SKIP_FLAGS.has(skipped.flag)) {
        fail(`pair ${pair.id} unknown skipped flag: ${skipped.flag}`);
      }
    }
  }
  return pack;
}

export function loadPairFixturePack(
  path = new URL('../fixtures/pair-fixtures.json', import.meta.url)) {
  return validatePairFixturePack(JSON.parse(readFileSync(path, 'utf8')));
}

// Exact replay: converted count, status, code and the full skipped
// set must match the fixture. A mismatch lands on that pair only.
export async function replayPairFixturePack(pack, service,
  { userId = 'spike-replay' } = {}) {
  validatePairFixturePack(pack);
  if (!service || typeof service.convert !== 'function') fail('a conversion service is required');
  const pairs = [];
  for (const pair of pack.pairs) {
    const r = await service.convert({
      userId, idempotencyKey: `cp33-${pair.id}`,
      sourceBookmaker: pair.sourceBookmaker,
      targetBookmaker: pair.targetBookmaker,
      authMode: 'logged-out', legs: pair.legs,
    });
    const converted = r.legs.filter((l) => l.ok).length;
    const skipped = r.legs.filter((l) => !l.ok)
      .map((l) => ({ fixtureId: l.fixtureId, flags: l.flags }));
    const ok = r.status === pair.expect.status
      && converted === pair.expect.converted
      && skipped.length === pair.expect.skipped.length
      && pair.expect.skipped.every((s) => skipped.some(
        (x) => x.fixtureId === s.fixtureId && x.flags.includes(s.flag)))
      && r.code === null;
    pairs.push({ id: pair.id,
      direction: `${pair.sourceBookmaker}->${pair.targetBookmaker}`,
      status: r.status, converted, skipped, code: r.code, ok });
  }
  return { ok: pairs.every((p) => p.ok), pairs, provenance: pack.provenance,
    liveCalls: false, label: pack.label };
}
