// Lane1183 Free Trial truthful terms surfaces, rewritten lane3656
// to Peter four steps, 26 Dec 2026: sign up for the trial, the
// next day 3 odds code is sent one time only to a trial user who
// has never received it, it appears on the signed-in dashboard,
// and it disappears after 24 hours. Every user-facing Free Trial
// wording surface must state that simple rule. The old coded
// opportunity, first coded day, Lagos board date expiry, and
// identity-unbound wording is banned on these surfaces.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join, relative } from 'node:path';

const APP = join(import.meta.dirname, '..', '..');
const read = (rel) => readFileSync(join(APP, rel), 'utf8')
  .replace(/\s+/g, ' ');

const SURFACES = [
  'web-home/index.html',
  'web-home/terms.html',
  'legal/TERMS-DRAFT.md',
  'public-app/index.html',
  'public-app/server.mjs',
  'public-app/board-feed.mjs',
  'board-product/src/index.js',
  'beta-ux/index.html',
  'beta-ux/ux-core.mjs',
  'user-dashboard/dashboard-core.mjs',
  'email/src/email.js',
  'public-app/openapi.mjs',
  'admin-ui/server.mjs',
  'public-app/app.js',
  'public-app/first-run.mjs',
  'liveproof-promises/promises.mjs',
  'beta-ops/src/routes.mjs',
  'beta-ops/openapi.json',
  'qqueue/infra-obs/src/read-models.mjs',
  'public-app/README.md',
  'payments/README.md',
];

// Old-rule wording. Next day and 24 hours are the rule now, so
// they are required above and never banned here.
const BANNED = [
  /one coded (?:3 odds )?opportunity/i,
  /first coded day/i,
  /only chance to reveal/i,
  /expires at the end of that Lagos board date/i,
  /identity-unbound days/i,
  /same coded day/i,
  /queued daily pick/i,
  /carry ?over to (?:another|the next)/i,
];

// Tree-wide scan exclusions, named only. This test file carries
// the banned patterns themselves, and the rewritten B8 and kill
// suites name the old rule in their mapping comments. The
// allowed phrases are not trial claims: internal carryover
// mechanism names, the next-day score card label, and the
// payments missed-board credit wording.
const SCAN_EXCLUDED_FILES = new Set([
  'public-app/test/free-trial-terms-lane1183.test.mjs',
  'public-app/test/free-trial-b8.test.mjs',
  'public-app/test/free-trial-kill-cases-lane1166.test.mjs',
  'public-app/test/free-trial-simple-lane3620.test.mjs',
]);
const SCAN_ALLOWED_PHRASES = [
  /carryoverPending/g,
  /carryoverUsed/g,
  /next-day record of picks and results/gi,
  /\+1 day once per board date/gi,
  /credits every active pass one day/gi,
  /One day added to your pass/gi,
];
const TEXT_EXTENSIONS = /\.(?:mjs|js|md|html|json|txt|css)$/;

function* textFiles(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules') continue;
    const full = join(dir, entry.name);
    if (entry.isDirectory()) yield* textFiles(full);
    else if (TEXT_EXTENSIONS.test(entry.name)) yield full;
  }
}

test('Trial every surface states next day code once for 24 hours', () => {
  for (const rel of SURFACES) {
    const text = read(rel);
    assert.match(text, /next day 3 odds code/i, rel);
    assert.match(text, /one time only/i, rel);
    assert.match(text, /never received it/i, rel);
    assert.match(text, /24 hours/i, rel);
  }
});

test('Trial no surface carries old coded day wording', () => {
  for (const rel of SURFACES) {
    const text = read(rel);
    for (const pattern of BANNED) {
      assert.doesNotMatch(text, pattern, `${rel} ${pattern}`);
    }
  }
});

test('Trial no app text file carries old coded day wording', () => {
  const offenders = [];
  for (const full of textFiles(APP)) {
    // Exclusion keys use forward slashes; Windows relative() uses
    // backslashes, so normalise before the lookup.
    const rel = relative(APP, full).replace(/\\/g, '/');
    if (SCAN_EXCLUDED_FILES.has(rel)) continue;
    let text = readFileSync(full, 'utf8').replace(/\s+/g, ' ');
    for (const phrase of SCAN_ALLOWED_PHRASES) {
      text = text.replace(phrase, ' ');
    }
    for (const pattern of BANNED) {
      if (pattern.test(text)) offenders.push(`${rel} ${pattern}`);
    }
  }
  assert.deepEqual(offenders, []);
});

test('Trial terms surfaces state Peter four steps in full', () => {
  for (const rel of ['web-home/terms.html', 'legal/TERMS-DRAFT.md',
    'web-home/index.html']) {
    const text = read(rel);
    assert.match(text, /sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it/i, rel);
    assert.match(text, /stays visible for 24 hours, then disappears/i, rel);
  }
});
