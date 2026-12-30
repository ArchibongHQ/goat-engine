// Composition root. The web layer in public-app imports no database
// module, so this entry creates the Neon client and subscriber storage,
// loads the stored snapshot, and injects both into the application.
// Staging and production require Neon storage and refuse local paths.
// Local development remains available only when it is labelled as
// local development. Connection strings arrive through the environment
// at deploy time, never in code or logs.
// Run: node app/main.mjs (PORT, default 8788)
import { createApp, installGracefulShutdown } from './public-app/server.mjs';
import { createNeonDatabaseClient } from './db/src/neon-client.mjs';
import {
  createSubscriberStorage,
  resolveSubscriberStorageConfig,
  snapshotCollections,
} from './db/src/subscriber-storage.mjs';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// Service context for Neon provisioning (users.clerk_id lookup).
// A config name, not a secret. Production with a database set
// refuses to boot without it, names only, never values, so the
// settings route cannot fail open at first request instead.
function assertServiceUserId(env) {
  const production = env.NODE_ENV === 'production' || env.GOAT_ENV === 'production';
  if (production && env.DATABASE_URL && !UUID.test(env.GOAT_SERVICE_USER_ID || ''))
    throw new Error('GOAT_SERVICE_USER_ID:missing_or_not_uuid');
}

export function createMainApp({ env = process.env, fetchImpl = undefined, ...rest } = {}) {
  assertServiceUserId(env);
  const config = resolveSubscriberStorageConfig(env);
  if (config.mode === 'neon' || config.mode === 'local-development-file') {
    throw new Error(
      'subscriber_storage_async_required: subscriber storage must load through createMainAppAsync',
    );
  }
  const database = env.DATABASE_URL
    ? createNeonDatabaseClient({ env, ...(fetchImpl ? { fetchImpl } : {}) })
    : undefined;
  return createApp({ env, database, serviceUserId: env.GOAT_SERVICE_USER_ID,
    ...(fetchImpl ? { fetchImpl } : {}), ...rest });
}

export async function createMainAppAsync({
  env = process.env, fetchImpl = undefined, ...rest
} = {}) {
  assertServiceUserId(env);
  const config = resolveSubscriberStorageConfig(env);
  const database = env.DATABASE_URL
    ? createNeonDatabaseClient({ env, ...(fetchImpl ? { fetchImpl } : {}) })
    : undefined;
  if (config.mode === 'local-development-memory') {
    // Legacy local files stay available in this labelled mode. The
    // repository file path selects the async local repository instead.
    return createApp({ env, database, serviceUserId: env.GOAT_SERVICE_USER_ID,
      ...(fetchImpl ? { fetchImpl } : {}), ...rest });
  }
  const storage = createSubscriberStorage({ env, client: database || null });
  const snapshot = await storage.loadSnapshot();
  const subscriberStorage = {
    mode: storage.mode,
    label: storage.label,
    version: snapshot.version,
    state: snapshot.state,
    commit: ({ localDb, paymentsState, expectedVersion }) => storage.commitSnapshot({
      collections: snapshotCollections({ localDb, paymentsState }),
      expectedVersion,
    }),
  };
  return createApp({
    env,
    database,
    serviceUserId: env.GOAT_SERVICE_USER_ID,
    subscriberStorage,
    dbPath: null,
    ...(fetchImpl ? { fetchImpl } : {}),
    ...rest,
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8788);
  const host = process.env.HOST || '127.0.0.1';
  const server = await createMainAppAsync();
  installGracefulShutdown(server);
  server.listen(port, host, () => console.log(`GOAT AI public app http://${host}:${port}`));
}
