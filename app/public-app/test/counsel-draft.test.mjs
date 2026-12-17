import test from 'node:test'; import assert from 'node:assert'; import fs from 'node:fs';
const read=p=>fs.readFileSync(new URL(p,import.meta.url),'utf8');
test('counsel decisions in drafts, marked draft, no lawyer opinion claimed',()=>{
 const all=['TERMS','PRIVACY','REFUND','RESPONSIBLE-USE'].map(n=>read(`../../legal/${n}-DRAFT.md`)).join('\n');
 for(const s of ['worldwide except blocked list','no refunds, credit only','No KYC','2 years','public data','unticked','beta chats are logged','DRAFT','No lawyer opinion']) assert.match(all,new RegExp(s,'i'),s);
 assert.ok(!all.includes('\u2014'));
});
test('unticked consent boxes and checkout legal gate wired',()=>{
 const html=read('../index.html'), srv=read('../server.mjs');
 assert.match(html,/id="termsAccept" type="checkbox"/); assert.match(html,/id="privacyAccept" type="checkbox"/);
 assert.ok(!/termsAccept"[^>]*checked/.test(html));
 assert.match(srv,/legal_acceptance_required/);
});
