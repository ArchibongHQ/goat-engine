import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { assertAsciiId } from '../../qqueue/ux-eng-legal/src/i18n.mjs';

// Q90: the tiers payload is formatted on the server. Prices carry the
// naira sign with grouping, display names are NFC, tier ids stay ASCII,
// and the daily quota reset is named in Lagos time.
test('tiers payload carries server formatted prices and Lagos reset', async () => {
  const app = createApp({ now: () => new Date('2026-12-19T12:00:00Z') });
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  try {
    const base = `http://127.0.0.1:${app.address().port}`;
    const body = await (await fetch(base + '/api/tiers')).json();
    const byId = Object.fromEntries(body.tiers.map((t) => [t.id, t]));
    assert.equal(byId['obong-owo'].prices[0].formatted, '₦1,899');
    assert.equal(byId.odogwu.prices[2].formatted, '₦9,999');
    assert.equal(byId['free-trial'].prices[0].formatted, '₦0');
    // Raw numbers stay for checkout maths, formatting is display only.
    assert.equal(byId['obong-owo'].prices[0].naira, 1899);
    for (const tier of body.tiers) {
      assert.equal(tier.displayName, tier.displayName.normalize('NFC'));
      assert.match(tier.id, /^[\x00-\x7F]+$/);
    }
    assert.equal(byId['obong-owo'].displayName, 'Ọbọñg Owo');
    assert.equal(byId.odogwu.displayName, 'Òdógwú');
    // 12:00 UTC is 13:00 Lagos, so quotas reset at Lagos midnight,
    // which is 23:00 UTC the same day and 00:00 on 20 Dec in Lagos.
    assert.equal(body.quotaResetAt, '2026-12-19T23:00:00.000Z');
    assert.match(body.quotaResetLagos, /20 Dec 2026/);
    assert.match(body.quotaResetLagos, /00:00/);
  } finally {
    app.close();
  }
});

test('non-ASCII tier id refuses, hyphenated ASCII id passes', () => {
  assert.equal(assertAsciiId('free-trial'), 'free-trial');
  assert.throws(() => assertAsciiId('ọdogwu'), /ASCII/);
  assert.throws(() => assertAsciiId('Òdógwú'), /ASCII/);
});
