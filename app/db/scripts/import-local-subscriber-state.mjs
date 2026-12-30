// Cutover import command. Dry run by default and counts only in the
// output. Apply requires both flags, an empty Neon subscriber state,
// DATABASE_URL and GOAT_DB_SERVICE_USER_ID in the environment, and
// owner approval for the live write before it is run.
// Usage:
//   node app/db/scripts/import-local-subscriber-state.mjs \
//     --local-db /path/local-db.json --payments /path/payments.json
//   node app/db/scripts/import-local-subscriber-state.mjs \
//     --local-db /path/local-db.json --payments /path/payments.json \
//     --admin-access /path/access.json \
//     --admin-agent-repair /path/agent-repair.json \
//     --admin-incident-queue /path/incident-queue.json \
//     --admin-autonomous-ops /path/autonomous-operations.json \
//     --admin-paperclip-mappings /path/paperclip-mappings.json \
//     --admin-records /path/records.json \
//     --admin-controls /path/controls.json \
//     --apply --confirm-empty-neon
// Administrator flags are optional. Name every administrator store
// file that holds real state, because an unnamed store starts empty
// in the snapshot. The dry run counts prove each named store landed.
import { readFileSync } from 'node:fs';
import { createNeonDatabaseClient } from '../src/neon-client.mjs';
import { createNeonSubscriberStorage } from '../src/subscriber-storage.mjs';
import { importLocalSubscriberState } from '../src/subscriber-import.mjs';

const args = process.argv.slice(2);
const valueOf = (name) => {
  const index = args.indexOf(name);
  return index >= 0 ? args[index + 1] : null;
};
const localDbPath = valueOf('--local-db');
const paymentsPath = valueOf('--payments');
const apply = args.includes('--apply');
if (!paymentsPath && !args.includes('--no-payments')) {
  console.error('subscriber_import_payments_required: pass --payments, or --no-payments to state payments are absent');
  process.exit(2);
}
if (!localDbPath) {
  console.error('subscriber_import_local_db_path_required');
  process.exit(2);
}
if (apply && !args.includes('--confirm-empty-neon')) {
  console.error('subscriber_import_confirmation_required: add --confirm-empty-neon after owner approval');
  process.exit(2);
}
if (!process.env.DATABASE_URL || !process.env.GOAT_DB_SERVICE_USER_ID) {
  console.error('subscriber_import_neon_not_configured: DATABASE_URL and GOAT_DB_SERVICE_USER_ID are required');
  process.exit(2);
}
const readJson = (path) => JSON.parse(readFileSync(path, 'utf8'));
const ADMIN_FILES = {
  adminAccess: '--admin-access',
  adminAgentRepair: '--admin-agent-repair',
  adminIncidentQueue: '--admin-incident-queue',
  adminAutonomousOps: '--admin-autonomous-ops',
  adminPaperclipMappings: '--admin-paperclip-mappings',
  adminRecords: '--admin-records',
  adminControls: '--admin-controls',
};
let adminState = null;
for (const [field, flag] of Object.entries(ADMIN_FILES)) {
  const path = valueOf(flag);
  if (!path) continue;
  const document = readJson(path);
  if (!document || typeof document !== 'object'
    || Array.isArray(document)) {
    console.error(`subscriber_import_admin_document_invalid: ${flag} must hold one JSON object`);
    process.exit(2);
  }
  adminState ||= {
    adminAudit: [], adminRecords: null, adminControls: null,
    adminAccess: null, adminAgentRepair: null,
    adminIncidentQueue: null, adminAutonomousOps: null,
    adminPaperclipMappings: null,
  };
  adminState[field] = document;
}
const storage = createNeonSubscriberStorage({
  client: createNeonDatabaseClient({ env: process.env }),
  serviceUserId: process.env.GOAT_DB_SERVICE_USER_ID,
});
const result = await importLocalSubscriberState({
  storage,
  localDb: readJson(localDbPath),
  paymentsState: paymentsPath ? readJson(paymentsPath) : null,
  adminState,
  apply,
});
console.log(JSON.stringify({
  applied: result.applied,
  version: result.version,
  counts: result.counts,
  note: result.applied
    ? 'Imported and verified by reload counts.'
    : 'Dry run only. Nothing was written.',
}));
