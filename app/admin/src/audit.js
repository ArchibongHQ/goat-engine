// Append-only audit log (in-memory stub; durable store Slice D). Never log tokens/secrets.
export function createAuditLog({ now = () => new Date() } = {}) {
  const log = [];
  return {
    record(entry) {
      const { token, csrf, authorization, ...safe } = entry ?? {};
      log.push(Object.freeze({ at: now().toISOString(), ...safe }));
    },
    entries() { return [...log]; },
  };
}
