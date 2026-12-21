import assert from 'node:assert/strict';
import test from 'node:test';
import { createTrinityDashboard } from '../trinity-dashboard.mjs';

const owner = { role: 'owner', id: 'owner-1' };
const admin = { role: 'admin', id: 'admin-1', permissions: ['trinity.allowance.read', 'trinity.chat-route.write'] };

test('the dashboard view shows the resolved model version for every route', () => {
  const dashboard = createTrinityDashboard({
    modelVersions: [
      { route: 'arbiter_judgement', resolvedModel: 'kimi-k3.2-pro', resolvedVersion: '3.2', source: 'gate_approved' },
      { route: 'coding', resolvedModel: 'glm-5.4', resolvedVersion: '5.4', source: 'latest' },
    ],
  });
  const view = dashboard.view(owner);
  assert.equal(view.ok, true);
  assert.equal(view.modelVersions.length, 2);
  assert.equal(view.modelVersions[0].resolvedModel, 'kimi-k3.2-pro');
  assert.equal(view.modelVersions[0].resolvedVersion, '3.2');
});

test('only the owner may pin a model, the pin is audited, and expiry returns to latest', () => {
  let clock = new Date('2026-12-21T12:00:00Z');
  const auditEntries = [];
  const dashboard = createTrinityDashboard({
    now: () => clock,
    audit: (entry) => { auditEntries.push(entry); return { id: `audit-${auditEntries.length}` }; },
    modelVersions: [
      { route: 'coding', resolvedModel: 'glm-5.4', resolvedVersion: '5.4', source: 'latest' },
    ],
  });
  const refused = dashboard.pinModel(admin, {
    route: 'coding', model: 'glm-5.3',
    expiresAt: '2026-12-21T14:00:00Z', reason: 'incident control',
  });
  assert.equal(refused.ok, false);
  const pinned = dashboard.pinModel(owner, {
    route: 'coding', model: 'glm-5.3',
    expiresAt: '2026-12-21T14:00:00Z', reason: 'incident control',
  });
  assert.equal(pinned.ok, true);
  assert.ok(auditEntries.some((entry) => entry.action === 'trinity.model_pin_set'));
  let row = dashboard.view(owner).modelVersions[0];
  assert.equal(row.pin.model, 'glm-5.3');
  assert.equal(row.pin.active, true);
  clock = new Date('2026-12-21T15:00:00Z');
  row = dashboard.view(owner).modelVersions[0];
  assert.equal(row.pin.active, false);
  assert.equal(row.effectiveSource, 'latest');
});
