// PROD-029 access proof matrix, executable locally.
//
// Runs the real permission check across anonymous, non-owner roles,
// grants in every state, and the owner. Each row states what must
// happen before it runs, so a silent widening of access fails here
// instead of reaching a deployed surface. This proves the local
// permission logic only. Deployed proof, with real sign-in on the
// deployed God Mode surface, stays blocked on deployment.
import { checkPermission, PERMISSION_CATALOGUE, SECTIONS, ACTIONS }
  from '../admin-ui/notification-rbac.mjs';

const NOW = Date.parse('2026-12-23T12:00:00+01:00'); // Nigerian time.
const iso = (ms) => new Date(ms).toISOString();

export function runAccessMatrix() {
  const rows = [];
  const row = (name, input, expectOk, expectError = null) => {
    const result = checkPermission({ now: NOW, ...input });
    rows.push({ name, role: input.role ?? 'anonymous',
      permission: `${input.section}:${input.action}`,
      ok: result.ok, error: result.error ?? null, via: result.via ?? null,
      expectOk, expectError,
      pass: result.ok === expectOk
        && (expectError === null || result.error === expectError) });
  };
  // Anonymous and unknown roles get nothing, in any section.
  for (const section of ['overview', 'payments', 'access', 'kill']) {
    row(`anonymous denied ${section}:view`,
      { role: null, section, action: 'view' }, false, 'permission_denied');
    row(`unknown role denied ${section}:view`,
      { role: 'not-a-role', section, action: 'view' },
      false, 'permission_denied');
  }
  // Non-owner role defaults stay inside their lane.
  row('viewer sees overview', { role: 'viewer', section: 'overview', action: 'view' }, true);
  row('viewer cannot see payments', { role: 'viewer', section: 'payments', action: 'view' }, false, 'permission_denied');
  row('viewer cannot operate kill switch', { role: 'viewer', section: 'kill', action: 'operate' }, false, 'permission_denied');
  row('support operates support', { role: 'support', section: 'support', action: 'operate' }, true);
  row('support cannot see payments', { role: 'support', section: 'payments', action: 'view' }, false, 'permission_denied');
  row('operator operates board', { role: 'operator', section: 'board', action: 'operate' }, true);
  row('operator cannot administer access', { role: 'operator', section: 'access', action: 'administer', steppedUpAt: NOW }, false, 'permission_denied');
  row('admin default has no payments view', { role: 'admin', section: 'payments', action: 'view' }, false, 'permission_denied');
  row('admin default has no export', { role: 'admin', section: 'users', action: 'export', purpose: 'fake case', caseReference: 'FAKE-1' }, false, 'permission_denied');
  // Administer needs a fresh step up, even with the permission.
  row('admin administer without step up denied',
    { role: 'admin', section: 'operations', action: 'administer' },
    false, 'step_up_required');
  row('admin administer with stale step up denied',
    { role: 'admin', section: 'operations', action: 'administer',
      steppedUpAt: NOW - 6 * 60000 }, false, 'step_up_required');
  row('admin administer with fresh step up allowed',
    { role: 'admin', section: 'operations', action: 'administer',
      steppedUpAt: NOW - 60000 }, true);
  // Grants: live allows, expired and revoked deny, overdue
  // recertification denies with its own reason.
  const grant = (extra) => [{ permission: 'payments:view', ...extra }];
  row('live grant allows payments view',
    { role: 'viewer', section: 'payments', action: 'view',
      grants: grant({ expiresAt: iso(NOW + 3600000) }) }, true);
  row('expired grant denies',
    { role: 'viewer', section: 'payments', action: 'view',
      grants: grant({ expiresAt: iso(NOW - 1000) }) },
    false, 'permission_denied');
  row('revoked grant denies',
    { role: 'viewer', section: 'payments', action: 'view',
      grants: grant({ revokedAt: iso(NOW - 1000) }) },
    false, 'permission_denied');
  row('recertification overdue denies',
    { role: 'viewer', section: 'payments', action: 'view',
      grants: grant({ recertifyBy: iso(NOW - 1000) }) },
    false, 'recertification_overdue');
  // Export needs purpose and case reference even with a grant.
  const exportGrant = [{ permission: 'users:export',
    expiresAt: iso(NOW + 3600000) }];
  row('export grant without purpose denied',
    { role: 'admin', section: 'users', action: 'export',
      grants: exportGrant }, false, 'purpose_and_case_required');
  row('export grant with purpose and case allowed',
    { role: 'admin', section: 'users', action: 'export',
      grants: exportGrant, purpose: 'fake support case',
      caseReference: 'FAKE-1' }, true);
  // Unknown permissions deny for non-owners.
  row('unknown section denied for admin',
    { role: 'admin', section: 'not-a-section', action: 'view' },
    false, 'unknown_permission');
  // Owner is unfettered once signed in, with audit written by the
  // caller. That includes every catalogue permission.
  let ownerAllowed = 0;
  for (const permission of PERMISSION_CATALOGUE) {
    const [section, action] = permission.split(':');
    if (checkPermission({ role: 'owner', section, action, now: NOW }).ok) {
      ownerAllowed += 1;
    }
  }
  row('owner payments export without purpose allowed',
    { role: 'owner', section: 'payments', action: 'export' }, true);
  const observations = [];
  const ownerUnknown = checkPermission({ role: 'owner',
    section: 'not-a-section', action: 'view', now: NOW });
  if (ownerUnknown.ok) {
    observations.push('Owner check returns allowed for a permission '
      + 'outside the catalogue, because the owner branch runs before '
      + 'the catalogue check. Harmless for the owner, named here so '
      + 'the owning lane can decide whether to tighten it.');
  }
  return { fake: true, catalogueSize: PERMISSION_CATALOGUE.length,
    sections: SECTIONS.length, actions: ACTIONS.length,
    ownerAllowed, rows, observations,
    harnessOk: rows.every((r) => r.pass)
      && ownerAllowed === PERMISSION_CATALOGUE.length,
    deployedProof: 'blocked: no deployed surface or real sign-in in this lane' };
}
