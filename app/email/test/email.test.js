import {test} from 'node:test'; import assert from 'node:assert';
import {ackTemplate,createEmailer} from '../src/email.js';
test('tier ack windows',()=>{assert.match(ackTemplate('odogwu').text,/instant/i);assert.match(ackTemplate('obong_owo').text,/4 hours/);assert.match(ackTemplate('jjc').text,/24 hours/);assert.match(ackTemplate('free_trial').text,/24 hours/)});
test('no transport unavailable zero network',async()=>{assert.equal((await createEmailer().sendAck({to:'a@b.c',tier:'jjc'})).status,'unavailable')});
test('send via injected transport, legal owner-only blocked',async()=>{let sent;const e=createEmailer({transport:async m=>sent=m});assert.equal((await e.sendAck({to:'a@b.c',tier:'odogwu'})).status,'queued');assert.match(sent.subject,/received/i);assert.equal((await e.sendAck({to:'legal@x',tier:'jjc',mailbox:'legal'})).status,'owner-only')});
test('bad email/tier rejected',async()=>{const e=createEmailer({transport:async()=>{}});assert.equal((await e.sendAck({to:'nope',tier:'jjc'})).status,'invalid');assert.throws(()=>ackTemplate('x'))});
