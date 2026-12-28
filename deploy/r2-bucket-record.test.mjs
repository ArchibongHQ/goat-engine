// Purpose: pin the R2 bucket settings record so unrecorded settings fail
// closed and a public backup bucket can never read as ready.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BUCKET_RECORD, checkBucketRecord } from './r2-bucket-record.mjs';

const filled = {
  bucket: 'goat-ai-bundles',
  publicAccess: false,
  developmentUrl: false,
  customDomains: [],
  corsRules: [],
  lifecycleRules: [],
  versioning: false,
  objectLock: false,
  jurisdiction: 'default',
  storageClass: 'standard',
};
const readback = (settings) => ({ date: '2026-12-28', source: 'cloudflare connector readback', settings });

test('record as shipped fails closed, settings not read back', () => {
  const r = checkBucketRecord(BUCKET_RECORD, null);
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'settings_not_read_back');
});

test('dated readback matching a filled private record passes', () => {
  const r = checkBucketRecord(filled, readback({ ...filled }));
  assert.equal(r.ok, true);
});

test('public access on refuses by name', () => {
  const r = checkBucketRecord(filled, readback({ ...filled, publicAccess: true }));
  assert.equal(r.ok, false);
  assert.match(r.problems.join(' '), /public_access_on/);
});

test('development url on refuses by name', () => {
  const r = checkBucketRecord(filled, readback({ ...filled, developmentUrl: true }));
  assert.equal(r.ok, false);
  assert.match(r.problems.join(' '), /development_url_on/);
});

test('custom domain on the backup bucket refuses by name', () => {
  const r = checkBucketRecord(filled, readback({ ...filled, customDomains: ['files.example.com'] }));
  assert.equal(r.ok, false);
  assert.match(r.problems.join(' '), /custom_domain_on_backup_bucket/);
});

test('drift in one field names that field', () => {
  const r = checkBucketRecord(filled, readback({ ...filled, versioning: true }));
  assert.equal(r.ok, false);
  assert.match(r.problems.join(' '), /versioning/);
});

test('undated or unsourced readback refuses', () => {
  assert.equal(checkBucketRecord(filled, { settings: { ...filled } }).ok, false);
  assert.equal(checkBucketRecord(filled, { date: '2026-12-28', settings: { ...filled } }).ok, false);
});

test('unknown intended value never reads as ok', () => {
  const r = checkBucketRecord({ ...filled, versioning: null }, readback({ ...filled }));
  assert.equal(r.ok, false);
  assert.match(r.problems.join(' '), /versioning/);
});
