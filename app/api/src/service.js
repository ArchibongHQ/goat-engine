// API service: single read path for web + Telegram over the signed bundle.
// Verify-before-read via bundle-bridge consumer; fail closed, never invent.
import { verifyEnvelope, queryFixture } from '../../bundle-bridge/src/consumer.js';
import { bundleFreshness } from '../../bundle-bridge/src/freshness.js';

export function createApi({ getEnvelope, publicKeyPem, now = () => new Date() }) {
  function load(auth) {
    if (!auth?.userId) return { error: 'unauthorised' };
    const envelope = getEnvelope();
    if (!envelope) return { error: 'unavailable' };
    try {
      const bundle = verifyEnvelope(envelope, publicKeyPem);
      return { bundle, envelope, freshness: bundleFreshness(bundle, now()) };
    } catch { return { error: 'unavailable' }; }
  }
  return {
    today(auth) {
      const r = load(auth); if (r.error) return r;
      const { fixtures, selections, validForDate } = r.bundle;
      return { status: 'ok', validForDate, freshness: r.freshness,
        fixtures: structuredClone(fixtures), selections: structuredClone(selections) };
    },
    fixture(auth, fixtureId) {
      const r = load(auth); if (r.error) return r;
      return { ...queryFixture(r.envelope, publicKeyPem, fixtureId, auth), freshness: r.freshness };
    },
    slips(auth) {
      const r = load(auth); if (r.error) return r;
      return { status: 'ok', freshness: r.freshness, slips: structuredClone(r.bundle.slips) };
    },
  };
}
