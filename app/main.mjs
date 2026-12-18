// Composition root. The web layer in public-app imports no db
// module, so this entry outside public-app creates the Neon client
// and injects it into the app. Without DATABASE_URL nothing is
// injected and the database stays the honest not-injected
// placeholder with zero network calls. The connection string
// arrives through env at deploy, never in code or logs.
// Run: node app/main.mjs (PORT, default 8788)
import { createApp, installGracefulShutdown } from './public-app/server.mjs';
import { createNeonDatabaseClient } from './db/src/neon-client.mjs';

export function createMainApp({ env = process.env, fetchImpl = undefined, ...rest } = {}) {
  const database = env.DATABASE_URL
    ? createNeonDatabaseClient({ env, ...(fetchImpl ? { fetchImpl } : {}) })
    : undefined;
  return createApp({ env, database, ...(fetchImpl ? { fetchImpl } : {}), ...rest });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8788);
  const host = process.env.HOST || '127.0.0.1';
  const server = createMainApp();
  installGracefulShutdown(server);
  server.listen(port, host, () => console.log(`GOAT AI public app http://${host}:${port}`));
}
