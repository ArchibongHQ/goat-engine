import test from 'node:test'; import assert from 'node:assert'; import fs from 'node:fs';
const read=p=>fs.readFileSync(new URL(p,import.meta.url),'utf8');
test('counsel decisions in drafts, approved text, lawyer review before live money',()=>{
 const all=['TERMS','PRIVACY','REFUND','RESPONSIBLE-USE'].map(n=>read(`../../legal/${n}-DRAFT.md`)).join('\n');
 // Owner closed the lawyer subject 18 Dec 2026: the draft text
 // is approved, placeholders stay bracketed, and lawyer review
 // still comes before live money scale. Assert that exact
 // status, never a stronger one.
 for(const s of ['worldwide except blocked list','no refunds, credit only','No KYC','2 years','public data','one tick box','service chats are logged','DRAFT','Approved legal text, 18 December 2026','Lawyer review comes before live money','completed from verified records before live money']) assert.match(all,new RegExp(s,'i'),s);
 assert.ok(!all.includes('\u2014'));
});
test('one tick box consent, Clerk sign-in stated, checkout legal gate wired',()=>{
 const html=read('../index.html'), srv=read('../server.mjs');
 assert.match(html,/id="legalAccept" type="checkbox"/); assert.ok(!html.includes('privacyAccept')); assert.match(html,/phone or username/i); assert.match(html,/password and email codes are off/i); assert.match(srv,/social_login_required/);
 assert.ok(!/legalAccept"[^>]*checked/.test(html));
 assert.match(srv,/legal_acceptance_required/);
});
test('B29 one entity placeholder in every legal draft, no old provider name',()=>{
 const names=['TERMS','PRIVACY','REFUND','RESPONSIBLE-USE','ROPA','DPIA','DPA-REGISTER','SUBPROCESSORS'];
 const placeholder='[OPERATING ENTITY LEGAL NAME - to be completed from the verified CAC record before live money; no entity name is claimed in this draft]';
 for(const n of names){
  const text=read(`../../legal/${n}-DRAFT.md`);
  assert.ok(text.includes(placeholder),n+' placeholder');
  assert.ok(!text.includes('Games Outcome'),n+' old provider');
  assert.ok(!/\[COMPANY LEGAL NAME|\[ENTITY NAME\]|\[CONTROLLER LEGAL NAME/.test(text),n+' stale placeholder');
  assert.match(text,/draft/i,n+' draft');
  // Every draft names its legal status plainly: approved text
  // with lawyer review before live money, or no lawyer opinion
  // yet with counsel verifying before live money. No draft may
  // claim a settled legal position it does not hold.
  assert.match(text,/approved legal text|approved 18 December 2026|no lawyer opinion/i,n+' legal status');
  assert.match(text,/before live money/i,n+' lawyer gate');
 }
 const q111=read('../../qqueue/ux-eng-legal/docs/privacy-package.md');
 assert.match(q111,/BUILT/); assert.ok(!/partial/i.test(q111));
});
