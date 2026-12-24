// Administrator composition root. The administrator application imports
// no database module. This entry resolves the same subscriber storage
// seam as the public application, loads one snapshot before boot, and
// injects administrator audit, controls, records, access, agent
// repair, incident queue, autonomous operations, Paperclip mappings
// and the named support, Challenge, Code Hub and account joins
// through that snapshot. Administrator sessions stay memory only,
// because restart ending a session is a safe failure.
//
// Staging and production require Neon. Local development remains
// available only with an explicit local development label. No credential
// value is read here beyond the environment names the Neon client and
// storage config already require at deploy time. This lane proof uses
// offline fakes and local development storage only.
import { createApp } from './admin-ui/server.mjs';
import { createNeonDatabaseClient } from './db/src/neon-client.mjs';
import {
  createSubscriberStorage,
  resolveSubscriberStorageConfig,
  snapshotCollections,
} from './db/src/subscriber-storage.mjs';

export function createAdminApp({ env = process.env, ...rest } = {}) {
  if (String(env.GOAT_STORAGE_MODE || '').trim().toLowerCase() === 'neon'
    || env.GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH) {
    throw new Error(
      'admin_storage_async_required: administrator storage must load through createAdminAppAsync',
    );
  }
  const config = resolveSubscriberStorageConfig(env);
  if (config.mode === 'neon' || config.mode === 'local-development-file') {
    throw new Error(
      'admin_storage_async_required: administrator storage must load through createAdminAppAsync',
    );
  }
  const storage = createSubscriberStorage({ env, client: null });
  return createApp({
    env,
    adminStorage: adminStorageFromSnapshot(storage, {
      version: 0,
      state: {
        localDb: {},
        paymentsState: null,
        adminState: {
          adminAudit: [], adminRecords: null, adminControls: null,
          adminAccess: null, adminAgentRepair: null,
          adminIncidentQueue: null, adminAutonomousOps: null,
          adminPaperclipMappings: null,
        },
      },
    }),
    ...rest,
  });
}

async function createAdminAppWithLocalMemory({ env, config, ...rest }) {
  const storage = createSubscriberStorage({ env, client: null });
  const snapshot = await storage.loadSnapshot();
  return createApp({
    env,
    adminStorage: adminStorageFromSnapshot(storage, snapshot),
    ...rest,
  });
}

function adminStorageFromSnapshot(storage, snapshot) {
  return {
    mode: storage.mode,
    label: storage.label,
    version: snapshot.version,
    state: snapshot.state,
    commit: ({ localDb, paymentsState, adminState, expectedVersion }) => storage.commitSnapshot({
      collections: snapshotCollections({ localDb, paymentsState, adminState }),
      expectedVersion,
    }),
  };
}

export async function createAdminAppAsync({
  env = process.env, fetchImpl = undefined, databaseClient = undefined, ...rest
} = {}) {
  const config = resolveSubscriberStorageConfig(env);
  if (config.mode === 'local-development-memory') {
    return createAdminAppWithLocalMemory({ env, config, ...rest });
  }
  const database = databaseClient
    || (env.DATABASE_URL
      ? createNeonDatabaseClient({ env, ...(fetchImpl ? { fetchImpl } : {}) })
      : null);
  const storage = createSubscriberStorage({ env, client: database });
  const snapshot = await storage.loadSnapshot();
  return createApp({
    env,
    adminStorage: adminStorageFromSnapshot(storage, snapshot),
    ...rest,
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8789);
  const host = process.env.HOST || '127.0.0.1';
  const server = await createAdminAppAsync();
  server.listen(port, host, () => {
    console.log(`GOAT AI administrator http://${host}:${port}`);
  });
}
