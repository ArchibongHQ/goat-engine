// SEC-012: future image upload trigger gate.
// Today slip photo input is pasted text and no file upload route or
// multipart parser exists. The day an upload ships, file handling and
// privacy review must land first. This gate makes that mechanical: if
// upload code appears in a server surface and the review record is
// missing or incomplete, the gate fails and names what is missing.
// Usage: node scripts/audit-wave3/upload-gate.mjs
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const UPLOAD_PATTERNS = [
  /multipart\/form-data/i,
  /\bformData\s*\(/,
  /\b(?:multer|busboy|formidable|express-fileupload)\b/,
  /['"`]\/[^'"`]*upload[^'"`]*['"`]/i,
  /\bcreateWriteStream\([^)]*(?:upload|file\.name)/i,
];

export const REVIEW_HEADINGS = [
  'file type allowlist', 'size limit', 'metadata stripping',
  'private storage', 'signed address expiry', 'deletion with the account',
  'privacy review', 'hostile file tests',
];

export function findUploadCode(text) {
  return UPLOAD_PATTERNS.filter((pattern) => pattern.test(text)).map(String);
}

export function uploadGate({ serverTexts, reviewText }) {
  const hits = serverTexts.flatMap(({ source, text }) =>
    findUploadCode(text).map((pattern) => ({ source, pattern })));
  if (!hits.length) {
    return { ok: true, uploadCodeFound: 0, missing: [],
      reason: 'No upload route or multipart parser found. The trigger has not fired.' };
  }
  const review = String(reviewText || '').toLowerCase();
  const missing = REVIEW_HEADINGS.filter((heading) => !review.includes(heading));
  return { ok: missing.length === 0, uploadCodeFound: hits.length, hits, missing,
    reason: missing.length
      ? 'Upload code exists and the file handling and privacy review record is incomplete.'
      : 'Upload code exists and the review record covers every required heading.' };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const surfaces = ['app/public-app/server.mjs', 'app/admin-ui/server.mjs', 'app/main.mjs']
    .filter((path) => existsSync(path))
    .map((path) => ({ source: path, text: readFileSync(path, 'utf8') }));
  const reviewPath = 'docs/upload-privacy-review.md';
  const result = uploadGate({ serverTexts: surfaces,
    reviewText: existsSync(reviewPath) ? readFileSync(reviewPath, 'utf8') : '' });
  console.log(`SEC-012 upload gate: ${result.ok ? 'pass' : 'FAIL'}. ${result.reason}`);
  console.log(`Surfaces scanned: ${surfaces.map((s) => s.source).join(', ')}. Upload patterns found: ${result.uploadCodeFound}.`);
  if (result.missing.length) console.log(`Missing review headings: ${result.missing.join(', ')}.`);
  process.exitCode = result.ok ? 0 : 1;
}
