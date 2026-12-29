import test from 'node:test';
import assert from 'node:assert/strict';
import { preparedHeads, ADMIN_STEP_UP_MINUTES } from '../prepared-heads.mjs';

test('missing evidence fails closed, spend blocked', () => {
  const r = preparedHeads({});
  assert.equal(r.ready, false); assert.equal(r.spend_allowed, false);
  assert.ok(r.surfaces.admin_god_mode.missing.includes('step_up_5min'));
  assert.equal(ADMIN_STEP_UP_MINUTES, 5);
});
test('full evidence ready local, spend still owner gated in note', () => {
  const full = Object.fromEntries(['admin_god_mode','frontend','user_dashboard','user_chats']
    .map((n) => [n, Object.fromEntries(
      {admin_god_mode:['owner_audit','step_up_5min','board_runs','incident_ack'],
       frontend:['featured12_first','adopted51_rows','mobile_motion','unavailable_verbatim'],
       user_dashboard:['tier_fence','feeling_lucky_whatsapp_only','history_rows','settings'],
       user_chats:['billing_before_model','grounded_numbers','personal_data_stripped_fallback','quota']}[n]
      .map((k) => [k, true]))]));
  const r = preparedHeads(full);
  assert.equal(r.ready, true); assert.match(r.note, /owner approval/);
});
test('truthy non-boolean does not pass', () => {
  assert.equal(preparedHeads({ frontend: { featured12_first: 'yes' } })
    .surfaces.frontend.ready, false);
});
