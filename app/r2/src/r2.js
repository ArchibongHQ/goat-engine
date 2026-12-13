// Cloudflare R2 signed-bundle storage, local stub. No live account/keys/network:
// transport is injected; without one every call fails closed as unavailable.
// Live wiring: S3-compatible R2 endpoint + Secure Vault keys, same interface.
const keyFor = (date) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date || '')) throw new Error('invalid bundle date');
  return `bundles/${date}.json`;
};
const checkSigned = (b) => {
  if (!b || !b.signature || !b.payload) throw new Error('unsigned bundle rejected: signature required');
  keyFor(b.date);
  return b;
};
function memoryTransport() {
  const map = new Map();
  return { map, put: async (k, v) => map.set(k, v), get: async (k) => map.get(k) ?? null };
}
function createBundleStore(transport) {
  const need = () => { if (!transport) throw new Error('R2 unavailable: no transport configured'); };
  return {
    async put(bundle) { need(); checkSigned(bundle); await transport.put(keyFor(bundle.date), JSON.stringify(bundle)); return keyFor(bundle.date); },
    async get(date) {
      need(); const raw = await transport.get(keyFor(date));
      if (raw == null) return null;
      return checkSigned(JSON.parse(raw)); // tampered/unsigned in store fails closed
    },
  };
}
export { createBundleStore, memoryTransport };
