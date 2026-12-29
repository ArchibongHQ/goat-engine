// Deploy restore contract, offline slice after the staging slice.
// A backup copy that is torn, truncated or the wrong shape must
// refuse at boot, never boot as an empty healthy database. Booting
// empty would drop users, entitlements and webhook dedupe memory
// while health stays green, and a replayed webhook could grant
// twice. The payments store already fails closed this way. The
// local database file must hold the same rule, because until Neon
// is live it is the app state on the volume.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { copyFileSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createLocalAuth, createLocalDb, createLocalPayments, LEGAL_VERSION } from '../local-services.mjs';
import { createApp } from '../server.mjs';

const PRICES = { jjc: [{ days: 1, naira: 200 }] };

function tempDir(t) {
  const dir = mkdtempSync(join(tmpdir(), 'defter-restore-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

test('corrupt local db refuses and leaves the file untouched', (t) => {
  const dir = tempDir(t);
  const cases = [
    '{"users":[{"id":"usr_1"', // torn write, truncated JSON
    '', // empty file from a torn restore
    '[]', // valid JSON, wrong shape
    '{"users":{}}', // collection is not an array
    '{"webhookEvents":"evt_1"}', // dedupe memory is not an array
    '{"entitlements":null}',
  ];
  for (const [i, raw] of cases.entries()) {
    const path = join(dir, `db-${i}.json`);
    writeFileSync(path, raw);
    assert.throws(() => createLocalDb({ path }), /local_db_corrupt/, `case ${i}`);
    assert.equal(readFileSync(path, 'utf8'), raw, `case ${i} file must not be overwritten`);
  }
});

test('missing local db still starts empty, unknown keys survive', (t) => {
  const dir = tempDir(t);
  const missing = createLocalDb({ path: join(dir, 'new.json') });
  assert.equal(missing.counts().users, 0);
  // A backup from a newer build may carry keys this build does not
  // know. Restore keeps them instead of refusing or dropping them.
  const path = join(dir, 'newer.json');
  writeFileSync(path, JSON.stringify({ users: [], futureTable: [{ id: 1 }] }));
  const db = createLocalDb({ path });
  assert.deepEqual(db.data.futureTable, [{ id: 1 }]);
  db.save();
  assert.deepEqual(JSON.parse(readFileSync(path, 'utf8')).futureTable, [{ id: 1 }]);
});

test('restored backup keeps entitlement and webhook dedupe', (t) => {
  const dir = tempDir(t);
  const live = join(dir, 'local-db.json');
  const db = createLocalDb({ path: live });
  const auth = createLocalAuth({ db });
  const payments = createLocalPayments({ db, prices: PRICES, webhookSecret: 'restore-test-secret' });
  const reg = auth.register({
    email: 'restore@example.com', password: 'restore-password-1',
    ageDeclared18: true, legalVersion: LEGAL_VERSION,
  });
  assert.equal(reg.ok, true);
  const co = payments.startCheckout({ userId: reg.user.id, tier: 'jjc', days: 1 });
  assert.equal(co.ok, true);
  const raw = JSON.stringify({
    id: 'evt_restore_1', type: 'charge.success', status: 'success',
    reference: co.checkout.reference, amountMinor: co.checkout.amountMinor, currency: 'NGN',
  });
  assert.equal(payments.handleWebhook(raw, payments.sign(raw)).entitlementGranted, true);

  // Backup copy, then restore into a fresh path, as the volume
  // restore drill does. The original file is not the restore target.
  const backup = join(dir, 'backup.json');
  copyFileSync(live, backup);
  const restoredPath = join(dir, 'restored.json');
  copyFileSync(backup, restoredPath);
  const restoredDb = createLocalDb({ path: restoredPath });
  const restoredAuth = createLocalAuth({ db: restoredDb });
  const restoredPayments = createLocalPayments({ db: restoredDb, prices: PRICES, webhookSecret: 'restore-test-secret' });
  assert.equal(restoredAuth.login({ email: 'restore@example.com', password: 'restore-password-1' }).ok, true);
  assert.equal(restoredPayments.entitlementFor(reg.user.id)?.tier, 'jjc');
  const replay = restoredPayments.handleWebhook(raw, restoredPayments.sign(raw));
  assert.equal(replay.deduped, true, 'webhook replay after restore must not grant twice');
  assert.equal(replay.entitlementGranted, false);

  // State file holds password hashes and session hashes: owner only,
  // and no temp file is left beside it after a save. Windows reports
  // synthetic mode bits (0o666) for every file, so mode is POSIX only.
  if (process.platform !== "win32") {
    assert.equal(statSync(restoredPath).mode & 0o777, 0o600);
  }
  assert.deepEqual(readdirSync(dir).filter((f) => f.includes('.tmp')), []);
});

test('app boot refuses a corrupt restored db instead of serving empty', (t) => {
  const dir = tempDir(t);
  const path = join(dir, 'local-db.json');
  writeFileSync(path, '{"users":[');
  assert.throws(
    () => createApp({ env: { GOAT_ENV: 'staging' }, dbPath: path }),
    /local_db_corrupt/,
  );
  assert.equal(readFileSync(path, 'utf8'), '{"users":[', 'refused boot must not wipe the evidence');
});
