import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createLlmRouter, geminiAdapter, deepseekAdapter } from '../src/index.js';

const okBilling = { check: async () => ({ ok: true }) };
const quota = () => { let n=0; return { consume:()=>({ok:true,used:++n}), get n(){return n} }; };
const mock = (reply) => { const calls=[]; const fn=async(req)=>{calls.push(req); if(reply instanceof Error) throw reply; return reply;}; fn.calls=calls; return fn; };

test('billing before LLM: unpaid burns no quota, no call', async () => {
  const q=quota(), g=mock({text:'hi'});
  const r=createLlmRouter({billing:{check:async()=>({ok:false,reason:'unpaid'})},quota:q,gemini:g,deepseek:mock({text:'x'})});
  assert.equal((await r.complete({userId:'u',tier:'jjc',countryCode:'NG',message:'hi'})).reason,'unpaid');
  assert.equal(q.n,0); assert.equal(g.calls.length,0);
});
test('quota before LLM: exceeded, no call', async () => {
  const g=mock({text:'hi'});
  const r=createLlmRouter({billing:okBilling,quota:{consume:()=>({ok:false})},gemini:g,deepseek:mock({text:'x'})});
  assert.equal((await r.complete({userId:'u',tier:'jjc',countryCode:'NG',message:'hi'})).reason,'quota_exceeded');
  assert.equal(g.calls.length,0);
});
test('NG routes Gemini; EEA/UK/CH and unknown route DeepSeek, never Gemini', async () => {
  for (const [cc,exp] of [['NG','gemini_free'],['DE','deepseek_fallback'],['GB','deepseek_fallback'],['CH','deepseek_fallback'],[null,'deepseek_fallback'],['XX','deepseek_fallback']]) {
    const g=mock({text:'g'}), d=mock({text:'d'});
    const r=createLlmRouter({billing:okBilling,quota:quota(),gemini:g,deepseek:d});
    const out=await r.complete({userId:'u',tier:'jjc',countryCode:cc,message:'hello'});
    assert.equal(out.provider,exp,cc); assert.equal(g.calls.length,exp==='gemini_free'?1:0,cc);
  }
});
test('personal data blocked to fallback, no quota burn', async () => {
  const q=quota(), d=mock({text:'d'});
  const r=createLlmRouter({billing:okBilling,quota:q,gemini:mock({text:'g'}),deepseek:d});
  const out=await r.complete({userId:'u',tier:'jjc',countryCode:'DE',message:'mail me a@b.com'});
  assert.equal(out.reason,'personal_data_to_fallback_blocked'); assert.equal(q.n,0); assert.equal(d.calls.length,0);
});
test('Gemini failure falls back once, quota charged once', async () => {
  const q=quota();
  const r=createLlmRouter({billing:okBilling,quota:q,gemini:mock(new Error('boom')),deepseek:mock({text:'d'})});
  const out=await r.complete({userId:'u',tier:'jjc',countryCode:'NG',message:'hello'});
  assert.equal(out.provider,'deepseek_fallback'); assert.equal(out.fellBack,true); assert.equal(q.n,1);
});
test('no fallback with personal data after Gemini failure', async () => {
  const d=mock({text:'d'});
  const r=createLlmRouter({billing:okBilling,quota:quota(),gemini:mock(new Error('boom')),deepseek:d});
  const out=await r.complete({userId:'u',tier:'jjc',countryCode:'NG',message:'call 08012345678'});
  assert.equal(out.ok,false); assert.equal(d.calls.length,0);
});
test('adapter without key/transport is unavailable, never calls network', async () => {
  assert.equal((await geminiAdapter({})({message:'x'})).ok,false);
  assert.equal((await deepseekAdapter({})({message:'x'})).ok,false);
});
test('adapters shape requests and parse text via injected transport', async () => {
  const gt=mock({candidates:[{content:{parts:[{text:'g-text'}]}}]});
  assert.equal((await geminiAdapter({apiKey:'k',transport:gt})({message:'hi'})).text,'g-text');
  assert.match(gt.calls[0].url,/generativelanguage/); assert.equal(gt.calls[0].headers['x-goog-api-key'],'k');
  const dt=mock({choices:[{message:{content:'d-text'}}]});
  assert.equal((await deepseekAdapter({apiKey:'k',transport:dt})({message:'hi'})).text,'d-text');
  assert.match(dt.calls[0].url,/api\.deepseek\.com/); assert.equal(dt.calls[0].headers.authorization,'Bearer k');
});
test('invalid input fails closed', async () => {
  const r=createLlmRouter({billing:okBilling,quota:quota(),gemini:mock({text:'g'}),deepseek:mock({text:'d'})});
  assert.equal((await r.complete({})).reason,'invalid_input');
});
