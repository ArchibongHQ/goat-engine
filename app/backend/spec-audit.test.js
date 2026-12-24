import test from 'node:test';
import assert from 'node:assert/strict';
import { canPerform, getTierPolicy } from './chat-tiers/index.js';
import { EARN_RULES, REDEEM_CATALOGUE } from './loyalty/src/loyalty.js';
import { validateSubmission } from './challenge/index.js';
import { createCodeHub } from './code-hub/src/index.js';
import { createAuthStub, createBillingStub } from './platform/src/index.js';

test('PRD: JJC gets 1 conversion taste, quotas published', () => {
  assert.equal(canPerform('jjc', 'convert'), true);
  assert.equal(getTierPolicy('jjc').quotas.conversionsPerDay, 1);
  assert.equal(getTierPolicy('jjc').quotas.queriesPerDay, 10);
  assert.equal(getTierPolicy('free-trial').quotas.queriesPerDay, 0);
});
test('Loyalty plan: earn actions and redeem catalogue match spec', () => {
  for (const a of ['daily_checkin','read_board','read_rationale','challenge_submission','code_hub_share','chat_analyse','chat_convert','chat_book','on_time_renewal','set_responsible_limits'])
    assert.ok(EARN_RULES[a], a);
  assert.equal(EARN_RULES.referral, undefined,
    'referral reward is access days after a first paid pass, never self-reported points');
  assert.equal(EARN_RULES.complete_lesson, undefined);
  const ids = REDEEM_CATALOGUE.map(x=>x.id);
  for (const id of ['jjc_day','obong_owo_day','odogwu_day','renewal_discount','chat_priority_pass','extra_challenge_entry','merch','founder_meeting_draw'])
    assert.ok(ids.includes(id), id);
});
test('Challenge: paid tiers only, Free Trial practice flagged', () => {
  const legs=[{eventId:'e1',selection:'Home',odds:6,kickoffAt:'2026-12-16T12:00:00Z'}];
  const at='2026-12-16T10:00:00Z';
  assert.equal(validateSubmission({userId:'u',tier:'jjc',legs},{submittedAt:at}).ok,true);
  const free=validateSubmission({userId:'u',tier:'free-trial',legs},{submittedAt:at});
  assert.equal(free.practice,true);
  assert.equal(validateSubmission({userId:'u',legs},{submittedAt:at}).ok,false);
});
test('Code Hub: search and sort', () => {
  const hub=createCodeHub({now:()=>Date.parse('2026-12-15T10:00:00Z')});
  hub.submit({bookmaker:'SportyBet',category:'3-odds',code:'AAA111',submitterId:'u1',legs:3,totalOdds:3.2});
  hub.submit({bookmaker:'BetKing',category:'5-odds',code:'BBB222',submitterId:'u2',legs:5,totalOdds:5.5});
  assert.equal(hub.list({search:'sporty'}).length,1);
  assert.equal(hub.list({sort:'highest-odds'})[0].code,'BBB222');
});
test('Platform: 18+ gate, pause/self-exclusion, exact plan price, JJC fence', () => {
  const auth=createAuthStub();
  assert.equal(auth.issueSession({userId:'u',tier:'jjc',now:0}).ok,false);
  const s=auth.issueSession({userId:'u',tier:'jjc',now:0,ageDeclared18:true});
  assert.equal(s.ok,true);
  auth.pauseAccount('u'); assert.equal(auth.verifySession(s.session.token,1),null);
  const b=createBillingStub({verifyWebhookSignature:()=>true});
  assert.equal(b.startCheckout({userId:'u',tier:'jjc',reference:'r1',amountMinor:99900,currency:'NGN',rail:'local',now:0}).ok,false);
  assert.equal(b.startCheckout({userId:'u',tier:'jjc',reference:'r2',amountMinor:20000,currency:'NGN',rail:'crypto',now:0}).ok,false);
  assert.equal(b.startCheckout({userId:'u',tier:'jjc',reference:'r3',amountMinor:20000,currency:'NGN',rail:'local',now:0}).ok,true);
});
