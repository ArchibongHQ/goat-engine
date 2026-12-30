// Offline row security identity mapping proof. No live database and no
// credential is used. The migration shape is checked as text, and the
// pure mapping rules are checked with synthetic identities only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  buildIdentityRlsContext,
  identityCutoverCounts,
  validateIdentityMapping,
} from '../src/identity-mapping.mjs';

const user = {
  externalSubject: 'clerk_user_synthetic_1',
  appOwnerId: 'usr_synthetic_1',
  neonUserId: '11111111-1111-4111-8111-111111111111',
  role: 'user',
};
const admin = {
  externalSubject: 'admin_synthetic_1',
  appOwnerId: 'admin_synthetic_1',
  neonUserId: '22222222-2222-4222-8222-222222222222',
  role: 'admin',
};

test('identity mapping keeps external subject, application owner and Neon identifier separate', () => {
  assert.deepEqual(validateIdentityMapping(user), user);
  assert.deepEqual(buildIdentityRlsContext(user, { expectedRole: 'user' }), {
    userId: user.neonUserId,
    role: 'user',
    appOwnerId: user.appOwnerId,
    externalSubject: user.externalSubject,
  });
  assert.throws(
    () => buildIdentityRlsContext(user, { expectedRole: 'admin' }),
    /identity_mapping_invalid/,
  );
  assert.throws(
    () => validateIdentityMapping({ ...user, neonUserId: user.appOwnerId }),
    /universally unique identifier/,
  );
  assert.throws(
    () => validateIdentityMapping({ ...user, externalSubject: 'two words' }),
    /one bounded token/,
  );
});

test('cutover counts fail closed until every owner maps exactly once', () => {
  assert.deepEqual(identityCutoverCounts([user, admin], [user.appOwnerId, admin.appOwnerId]), {
    mappings: 2,
    appOwners: 2,
    mappedOwners: 2,
    unmappedOwners: 0,
    unknownMappedOwners: 0,
    duplicateExternalSubjects: 0,
    duplicateAppOwners: 0,
    duplicateNeonUserIds: 0,
    duplicateOwnerInputs: 0,
    readyForDirectUserRole: true,
  });
  const incomplete = identityCutoverCounts(
    [user, { ...user, externalSubject: 'clerk_user_synthetic_2' }],
    [user.appOwnerId, 'usr_missing'],
  );
  assert.equal(incomplete.unmappedOwners, 1);
  assert.equal(incomplete.duplicateAppOwners, 1);
  assert.equal(incomplete.duplicateNeonUserIds, 1);
  assert.equal(incomplete.readyForDirectUserRole, false);
});

test('identity map migration forces row security and binds all three identities once', () => {
  const sql = readFileSync(new URL('../migrations/0006_identity_map.sql', import.meta.url), 'utf8');
  const down = readFileSync(
    new URL('../migrations/compensating/0006_identity_map.down.sql', import.meta.url),
    'utf8',
  );
  assert.match(sql, /CREATE TABLE identity_map/);
  assert.match(sql, /external_subject text PRIMARY KEY/);
  assert.match(sql, /app_owner_id text NOT NULL UNIQUE/);
  assert.match(sql, /neon_user_id uuid NOT NULL UNIQUE/);
  assert.match(sql, /role text NOT NULL CHECK \(role IN \('user', 'admin', 'service'\)\)/);
  assert.match(sql, /ALTER TABLE identity_map ENABLE ROW LEVEL SECURITY/);
  assert.match(sql, /ALTER TABLE identity_map FORCE ROW LEVEL SECURITY/);
  assert.match(sql, /REVOKE ALL ON identity_map FROM PUBLIC/);
  assert.match(sql, /current_setting\('app\.role', true\) IN \('admin', 'service'\)/);
  assert.match(sql, /neon_user_id = NULLIF\(current_setting\('app\.user_id', true\), ''\)::uuid/);
  assert.match(down, /DROP TABLE IF EXISTS identity_map/);
});

test('empty or duplicated owner lists never read as ready for direct user role', () => {
  assert.equal(identityCutoverCounts([], []).readyForDirectUserRole, false);
  const mapping = {
    externalSubject: 'ext-1', appOwnerId: 'owner-1',
    neonUserId: '22222222-2222-4222-8222-222222222222', role: 'user',
  };
  const counts = identityCutoverCounts([mapping], ['owner-1', 'owner-1']);
  assert.equal(counts.duplicateOwnerInputs, 1);
  assert.equal(counts.readyForDirectUserRole, false);
});
