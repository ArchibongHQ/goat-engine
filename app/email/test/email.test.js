import {test} from 'node:test'; import assert from 'node:assert';
import {ackTemplate,createEmailer,renderTemplate,TEMPLATES} from '../src/email.js';
// Test-change-reason: 23 Dec 2026 public truth. The old test expected a
// send from an invented old-brand sender. Sender domain proof is blocked
// until the domain is bought and verified, so a send now needs an
// explicit verified `from` from the caller.
test('tier ack windows',()=>{assert.match(ackTemplate('odogwu').text,/instant/i);assert.match(ackTemplate('obong_owo').text,/4 hours/);assert.match(ackTemplate('jjc').text,/24 hours/);assert.match(ackTemplate('free_trial').text,/24 hours/)});
test('no transport or no verified sender is unavailable, zero network',async()=>{
 assert.equal((await createEmailer().sendAck({to:'a@b.c',tier:'jjc'})).status,'unavailable');
 assert.equal((await createEmailer({transport:async()=>{throw new Error('must not send')}}).sendAck({to:'a@b.c',tier:'jjc'})).status,'unavailable')});
test('send via injected transport and verified sender, legal owner-only blocked',async()=>{let sent;const e=createEmailer({transport:async m=>sent=m,from:'support@verified.example'});assert.equal((await e.sendAck({to:'a@b.c',tier:'odogwu',threadRef:'SUP-20261223-0001'})).status,'queued');assert.match(sent.subject,/Defter support: message received/);assert.match(sent.text,/SUP-20261223-0001/);assert.equal(sent.from,'support@verified.example');assert.equal((await e.sendAck({to:'legal@x',tier:'jjc',mailbox:'legal'})).status,'owner-only')});
test('bad email/tier/template rejected',async()=>{const e=createEmailer({transport:async()=>{},from:'support@verified.example'});assert.equal((await e.sendAck({to:'nope',tier:'jjc'})).status,'invalid');assert.throws(()=>ackTemplate('x'));assert.throws(()=>renderTemplate('nope'))});
test('template set is Defter, no picks, no booking codes, no old brand',()=>{
 const names=Object.keys(TEMPLATES);
 for(const n of ['support_ack','support_reply','welcome','trial_started','pass_activated','pass_expiring','pass_expired','payment_receipt','referral_credit','self_exclusion_confirmed','export_ready','account_deleted','legal_notice'])assert(names.includes(n),n);
 for(const n of names){const {subject,text}=renderTemplate(n,{tier:'jjc'});assert.match(subject,/Defter/,n);assert(!/\bGOAT\b|usegoatai|booking code is|your code is/i.test(subject+text),n);assert(!text.includes('\u2014'),n)}
 assert.match(renderTemplate('referral_credit').text,/up to 10 friends/);assert.match(renderTemplate('referral_credit').text,/never cash/)});
import {TEMPLATE_REGISTRY,templateInfo} from '../src/email.js';
test('registry covers every template exactly once, entries complete',()=>{
 assert.deepEqual(Object.keys(TEMPLATE_REGISTRY).sort(),Object.keys(TEMPLATES).sort());
 for(const [name,info] of Object.entries(TEMPLATE_REGISTRY)){
  assert.equal(info.name,name);
  for(const k of ['purpose','event','idempotencyBasis'])assert(typeof info[k]==='string'&&info[k].length>0,`${name}.${k}`);
  assert(Array.isArray(info.requiredVars)&&Array.isArray(info.optionalVars),name);
  assert.equal(info.carriesCode,false,name);
  assert(!/booking code|your code/i.test(info.purpose+info.event+info.idempotencyBasis),name)}
 assert(Object.isFrozen(TEMPLATE_REGISTRY))});
test('registry names required vars and stable retry basis',()=>{
 assert.deepEqual(templateInfo('support_ack').requiredVars,['tier']);
 assert.match(templateInfo('payment_receipt').idempotencyBasis,/receipt/);
 assert.match(templateInfo('trial_started').purpose,/dashboard/);
 assert.throws(()=>templateInfo('nope'),/unknown template/)});
