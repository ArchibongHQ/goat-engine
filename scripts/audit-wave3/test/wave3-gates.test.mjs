import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { scanCopy, scanHtml, visibleText } from '../copy-scan.mjs';
import { parseEnvExample, findDrift, DISCARDED } from '../env-drift.mjs';
import { uploadGate, REVIEW_HEADINGS } from '../upload-gate.mjs';
import { createDashboard } from '../../../app/public-app/dashboard.mjs';

test('PROD-040 copy scan catches each guardrail it can pattern, with injected copy', () => {
  const bad = [
    'Only $9 per month for Nigerian punters.',
    'Rated 4.9 stars by everyone.',
    'Our safe bet of the day is a guaranteed win.',
    'Now with tennis and basketball too.',
    'Earn through our affiliate programme.',
    'Free slips carry a watermark until you upgrade.',
    'Convert across 20 bookmakers today.',
  ].join(' ');
  const findings = scanCopy(bad, 'injected');
  for (const id of ['CP-41', 'CP-42', 'CP-43', 'CP-44', 'CP-45', 'CP-46', 'CP-48']) {
    assert.ok(findings.some((f) => f.id === id), `expected a ${id} finding`);
  }
  assert.ok(findings.filter((f) => f.kind === 'violation').length >= 4);
});

test('PROD-040 copy scan allows negated guarantee copy and strips code', () => {
  const html = '<p>No pick is a guaranteed win. Prices are in naira.</p>' +
    '<script>var price = "$99 per month"; var x = "safe bet";</script>' +
    '<style>.a{content:"watermark"}</style>';
  assert.equal(visibleText(html).includes('$99'), false);
  assert.deepEqual(scanHtml(html, 'injected'), []);
});

test('PROD-040 dollar prize value is a review item, not pricing', () => {
  const findings = scanCopy('The top ten win $50 merch each day.', 'injected');
  assert.equal(findings.length, 1);
  assert.equal(findings[0].kind, 'review');
});

test('ARCH-027 discarded names must not sit active in the root example', () => {
  const rows = parseEnvExample(readFileSync(new URL('../../../.env.example', import.meta.url), 'utf8'));
  const drift = findDrift(rows, '');
  assert.deepEqual(drift.discardedStillActive, []);
  for (const name of DISCARDED) {
    const row = rows.find((r) => r.name === name);
    if (row) assert.equal(row.active, false, `${name} must stay commented out`);
  }
  const injected = findDrift(parseEnvExample('OPENCLAW_TOKEN=\nUSED_NAME=\n'), 'USED_NAME in code');
  assert.deepEqual(injected.discardedStillActive, ['OPENCLAW_TOKEN']);
  assert.deepEqual(injected.unreferenced, ['OPENCLAW_TOKEN']);
});

test('SEC-012 upload gate passes today and fails on injected upload code without review', () => {
  const clean = uploadGate({
    serverTexts: [{ source: 'injected', text: "route('/slip-photo', readPastedText)" }],
    reviewText: '',
  });
  assert.equal(clean.ok, true);
  assert.equal(clean.uploadCodeFound, 0);

  const hostile = uploadGate({
    serverTexts: [{ source: 'injected', text: "app.post('/upload', multer().single('photo')) // multipart/form-data" }],
    reviewText: '',
  });
  assert.equal(hostile.ok, false);
  assert.deepEqual(hostile.missing, REVIEW_HEADINGS);

  const reviewed = uploadGate({
    serverTexts: [{ source: 'injected', text: "app.post('/upload', handler)" }],
    reviewText: REVIEW_HEADINGS.map((h) => `## ${h}`).join('\n'),
  });
  assert.equal(reviewed.ok, true);
});

test('SEC-011 deleted user leaves referral lists, audit identity is cleared, gaps are counted', () => {
  const db = {
    data: {
      users: [
        { id: 'u1', email: 'gone@example.com', excluded: true },
        { id: 'u2', email: 'stay@example.com' },
      ],
      sessions: [{ userId: 'u1' }, { userId: 'u2' }],
      entitlements: [], checkouts: [],
      referrals: [
        { userId: 'u2', claimedBy: ['u1', 'u2'] },
        { userId: 'u1', claimedBy: ['u2'] },
      ],
      audit: [
        { action: 'x', detail: { userId: 'u1', referrerId: 'u1' } },
        { action: 'y', detail: { userId: 'u2', referrerId: 'u1' } },
      ],
      codeHubEntries: [], challengeEntries: [], supportThreads: [],
      telegramLinks: [], telegramLinkCodes: [], telegramLinkAttempts: [],
    },
    audit(action, detail) { this.data.audit.push({ action, detail }); },
    save() {},
  };
  const dashboard = createDashboard({ db, payments: {}, now: () => Date.parse('2026-12-23T20:00:00Z') });
  const result = dashboard.deleteAccount('u1');
  assert.equal(result.deleted, true);
  // Referral retention is removed, not justified: the identifier is gone.
  assert.deepEqual(db.data.referrals, [{ userId: 'u2', claimedBy: ['u2'] }]);
  assert.equal(db.data.users.some((u) => u.id === 'u1'), false);
  // The deletion record itself carries no user identifier.
  assert.equal(result.dsr.userId, null);
  // Self exclusion keeps one hash, never the email address.
  assert.equal(db.data.exclusionHashes.length, 1);
  assert.equal(JSON.stringify(db.data.exclusionHashes).includes('gone@example.com'), false);
  // Own audit detail is cleared. One known gap stays counted, not hidden:
  // another user audit row can still name the deleted user as referrer.
  // Removing that needs a dashboard change outside this lane boundary,
  // so the count is pinned here and named in the Wave 3 record.
  const surviving = JSON.stringify(db.data.audit).split('u1').length - 1;
  assert.equal(surviving, 1);
});
