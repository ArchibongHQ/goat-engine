// Composition root. The web layer in public-app imports no db
// module, so this entry outside public-app creates the Neon client
// and injects it into the app. Without DATABASE_URL nothing is
// injected and the database stays the honest not-injected
// placeholder with zero network calls. The connection string
// arrives through env at deploy, never in code or logs.
// Run: node app/main.mjs (PORT, default 8788)
import { createApp, installGracefulShutdown } from './public-app/server.mjs';
import { createNeonDatabaseClient } from './db/src/neon-client.mjs';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function createMainApp({ env = process.env, fetchImpl = undefined, ...rest } = {}) {
  // Service context for Neon provisioning (users.clerk_id lookup).
  // A config name, not a secret. Production with a database set
  // refuses to boot without it, names only, never values, so the
  // settings route cannot fail open at first request instead.
  const production = env.NODE_ENV === 'production' || env.GOAT_ENV === 'production';
  if (production && env.DATABASE_URL && !UUID.test(env.GOAT_SERVICE_USER_ID || ''))
    throw new Error('GOAT_SERVICE_USER_ID:missing_or_not_uuid');
  const database = env.DATABASE_URL
    ? createNeonDatabaseClient({ env, ...(fetchImpl ? { fetchImpl } : {}) })
    : undefined;
  return createApp({ env, database, serviceUserId: env.GOAT_SERVICE_USER_ID,
    ...(fetchImpl ? { fetchImpl } : {}), ...rest });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8788);
  const host = process.env.HOST || '127.0.0.1';
  const server = createMainApp();
  installGracefulShutdown(server);
  server.listen(port, host, () => console.log(`GOAT AI public app http://${host}:${port}`));
}
