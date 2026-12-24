// One-time cutover import from the labelled local development files
// into an empty Neon subscriber state. Dry run is the default. Apply
// refuses a non-empty target, commits the whole snapshot once, then
// reloads and verifies collection counts before it reports success.
import { snapshotCollections } from './subscriber-storage.mjs';

const countsOf = (collections) => Object.fromEntries(
  Object.entries(collections)
    .filter(([, records]) => records.length)
    .map(([name, records]) => [name, records.length]),
);

export async function importLocalSubscriberState({
  storage, localDb, paymentsState = null, adminState = null, apply = false,
} = {}) {
  if (!storage || typeof storage.loadSnapshot !== 'function'
    || typeof storage.commitSnapshot !== 'function') {
    throw new Error('subscriber_import_storage_required');
  }
  const collections = snapshotCollections({ localDb, paymentsState, adminState });
  const counts = countsOf(collections);
  const before = await storage.loadSnapshot();
  const existing = Object.values(before.collections)
    .reduce((sum, records) => sum + records.length, 0);
  if (before.version !== 0 || existing !== 0) {
    throw new Error(
      'subscriber_import_target_not_empty: refusing to overwrite stored subscriber records',
    );
  }
  if (!apply) return { applied: false, version: before.version, counts };
  const committed = await storage.commitSnapshot({
    collections, expectedVersion: before.version,
  });
  const after = await storage.loadSnapshot();
  const afterCounts = countsOf(after.collections);
  for (const [name, count] of Object.entries(counts)) {
    if (afterCounts[name] !== count) {
      throw new Error(`subscriber_import_verify_failed: ${name} count changed after import`);
    }
  }
  return { applied: true, version: committed.version, counts };
}
