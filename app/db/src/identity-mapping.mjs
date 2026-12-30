// Row security identity mapping design, offline and pure.
//
// Three identities must never be confused:
// - externalSubject is the sign-in provider subject or administrator
//   account name. It is evidence from authentication, never a database
//   row security value by itself.
// - appOwnerId is the application owner stored on subscriber records,
//   for example usr_123. Existing documents keep this value.
// - neonUserId is the universally unique identifier placed in the
//   app.user_id row security setting. The current row security builder
//   requires this shape.
//
// The mapping table binds all three exactly once. Service and
// administrator snapshot writes keep using the service context until
// every application owner has one mapping and the cutover counts prove
// no duplicate external subject, application owner or Neon identifier.
// Direct user-role reads stay closed before that proof.

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ROLES = new Set(['user', 'admin', 'service']);

const fail = (detail) => {
  const error = new Error(`identity_mapping_invalid: ${detail}`);
  error.code = 'identity_mapping_invalid';
  return error;
};

const boundedText = (value, field, max = 200) => {
  if (typeof value !== 'string') throw fail(`${field} must be text`);
  const text = value.trim();
  if (!text || text.length > max || /\s/.test(text)) {
    throw fail(`${field} must be one bounded token`);
  }
  return text;
};

export function validateIdentityMapping(mapping) {
  if (!mapping || typeof mapping !== 'object' || Array.isArray(mapping)) {
    throw fail('mapping must be an object');
  }
  const externalSubject = boundedText(mapping.externalSubject, 'externalSubject');
  const appOwnerId = boundedText(mapping.appOwnerId, 'appOwnerId');
  const neonUserId = boundedText(mapping.neonUserId, 'neonUserId', 36).toLowerCase();
  if (!UUID.test(neonUserId)) throw fail('neonUserId must be a universally unique identifier');
  const role = boundedText(mapping.role, 'role', 20).toLowerCase();
  if (!ROLES.has(role)) throw fail('role must be user, admin or service');
  return Object.freeze({ externalSubject, appOwnerId, neonUserId, role });
}

export function buildIdentityRlsContext(mapping, { expectedRole = null } = {}) {
  const valid = validateIdentityMapping(mapping);
  if (expectedRole !== null && valid.role !== expectedRole) {
    throw fail(`expected role ${expectedRole} but mapping role is ${valid.role}`);
  }
  return Object.freeze({
    userId: valid.neonUserId,
    role: valid.role,
    appOwnerId: valid.appOwnerId,
    externalSubject: valid.externalSubject,
  });
}

export function identityCutoverCounts(mappings, appOwnerIds) {
  if (!Array.isArray(mappings)) throw fail('mappings must be a list');
  if (!Array.isArray(appOwnerIds)) throw fail('appOwnerIds must be a list');
  const valid = mappings.map(validateIdentityMapping);
  const owners = appOwnerIds.map((owner) => boundedText(owner, 'appOwnerId'));
  const countDuplicates = (values) => values.length - new Set(values).size;
  const mappedOwners = new Set(valid.map((mapping) => mapping.appOwnerId));
  const ownerSet = new Set(owners);
  const unmappedOwners = [...ownerSet].filter((owner) => !mappedOwners.has(owner));
  const unknownMappedOwners = [...mappedOwners].filter((owner) => !ownerSet.has(owner));
  const duplicateExternalSubjects = countDuplicates(
    valid.map((mapping) => mapping.externalSubject),
  );
  const duplicateAppOwners = countDuplicates(valid.map((mapping) => mapping.appOwnerId));
  const duplicateNeonUserIds = countDuplicates(valid.map((mapping) => mapping.neonUserId));
  return Object.freeze({
    mappings: valid.length,
    appOwners: ownerSet.size,
    mappedOwners: [...ownerSet].filter((owner) => mappedOwners.has(owner)).length,
    unmappedOwners: unmappedOwners.length,
    unknownMappedOwners: unknownMappedOwners.length,
    duplicateExternalSubjects,
    duplicateAppOwners,
    duplicateNeonUserIds,
    duplicateOwnerInputs: countDuplicates(owners),
    readyForDirectUserRole: ownerSet.size > 0
      && countDuplicates(owners) === 0
      && unmappedOwners.length === 0
      && unknownMappedOwners.length === 0
      && duplicateExternalSubjects === 0
      && duplicateAppOwners === 0
      && duplicateNeonUserIds === 0,
  });
}
