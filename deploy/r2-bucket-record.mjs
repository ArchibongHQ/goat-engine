// Purpose: hold the intended R2 bucket settings in the repo and check a
// dated readback against them, so dashboard drift is visible and a public
// backup bucket can never read as ready. Backups are plaintext today, so
// public access is a red stop, not a warning. No secrets live here. Filling
// the record needs a real dated readback; changing a setting is an owner
// gate. Until then every setting is unknown and readiness fails closed.

export const BUCKET_RECORD = Object.freeze({
  bucket: 'goat-ai-bundles',
  publicAccess: null,
  developmentUrl: null,
  customDomains: null,
  corsRules: null,
  lifecycleRules: null,
  versioning: null,
  objectLock: null,
  jurisdiction: null,
  storageClass: null,
});

const FIELDS = [
  'bucket', 'publicAccess', 'developmentUrl', 'customDomains', 'corsRules',
  'lifecycleRules', 'versioning', 'objectLock', 'jurisdiction', 'storageClass',
];

const SECRET_SHAPE = /(secret|token|password|api[_-]?key|authorization)/i;

function sameValue(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

// checkBucketRecord(record, readback) returns { ok, reason, problems }.
// readback is { date, source, settings } from a real dated read. It never
// throws on caller input; every weak shape names its problem.
export function checkBucketRecord(record, readback) {
  const problems = [];
  if (!record || typeof record !== 'object') {
    return { ok: false, reason: 'record_missing', problems: ['record_missing'] };
  }
  for (const field of FIELDS) {
    if (record[field] === null || record[field] === undefined) {
      problems.push(`${field}:settings_not_read_back`);
    }
    if (typeof record[field] === 'string' && SECRET_SHAPE.test(record[field])) {
      problems.push(`${field}:secret_shaped_value_refused`);
    }
  }
  if (!readback || typeof readback !== 'object' || !readback.settings) {
    return { ok: false, reason: 'settings_not_read_back', problems: [...problems, 'readback_missing'] };
  }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(readback.date || '')) problems.push('readback_date_missing');
  if (!readback.source || typeof readback.source !== 'string') problems.push('readback_source_missing');
  const actual = readback.settings;
  // Red stops first: these expose plaintext backups whatever the record says.
  if (actual.publicAccess === true) problems.push('public_access_on');
  if (actual.developmentUrl === true) problems.push('development_url_on');
  if (Array.isArray(actual.customDomains) && actual.customDomains.length > 0) {
    problems.push('custom_domain_on_backup_bucket');
  }
  for (const field of FIELDS) {
    if (record[field] === null || record[field] === undefined) continue;
    if (!sameValue(record[field], actual[field])) problems.push(`${field}:drift`);
  }
  return problems.length
    ? { ok: false, reason: problems[0], problems }
    : { ok: true, reason: 'settings_match_readback', problems: [] };
}
