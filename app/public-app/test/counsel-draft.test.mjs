import test from 'node:test'; import assert from 'node:assert'; import fs from 'node:fs';
const read=p=>fs.readFileSync(new URL(p,import.meta.url),'utf8');
test('counsel decisions in drafts, marked draft, no lawyer opinion claimed',()=>{
 const all=['TERMS','PRIVACY','REFUND','RESPONSIBLE-USE'].map(n=>read(`../../legal/${n}-DRAFT.md`)).join('\n');
 for(const s of ['worldwide except blocked list','no refunds, credit only','No KYC','2 years','public data','one tick box','beta chats are logged','DRAFT','No lawyer opinion']) assert.match(all,new RegExp(s,'i'),s);
 assert.ok(!all.includes('\u2014'));
});
test('one tick box consent, social login enforced, checkout legal gate wired',()=>{
 const html=read('../index.html'), srv=read('../server.mjs');
 assert.match(html,/id="legalAccept" type="checkbox"/); assert.ok(!html.includes('privacyAccept')); assert.match(html,/social login/i); assert.match(srv,/social_login_required/);
 assert.ok(!/legalAccept"[^>]*checked/.test(html));
 assert.match(srv,/legal_acceptance_required/);
});
