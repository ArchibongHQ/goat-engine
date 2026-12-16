import test from "node:test";import assert from "node:assert/strict";
import {readFileSync,readdirSync} from "node:fs";
import {entitlementInvariant,seededRandom,baselineVerdict,dora} from "../src/engineering.mjs";
test("Q103 property: entitlement never granted unpaid or unverified",()=>{
 const rnd=seededRandom(42);
 for(let i=0;i<2000;i++){const price=100+Math.floor(rnd()*5000);const paid=Math.floor(rnd()*6000);
  const verified=rnd()>0.5;const granted=verified&&paid>=price;
  assert.equal(entitlementInvariant({paidKobo:paid,priceKobo:price,webhookVerified:verified,granted}),null);}
 assert.ok(entitlementInvariant({paidKobo:0,priceKobo:100,webhookVerified:false,granted:true}));});
test("Q104 baseline fails only on new failures",()=>{
 assert.equal(baselineVerdict(["a"],["a"]).pass,true);
 assert.deepEqual(baselineVerdict(["a"],["a","b"]).newFailures,["b"]);
 assert.deepEqual(baselineVerdict(["a"],[""]).fixed,["a"]);});
test("Q106 DORA-lite maths",()=>{const d=dora({deploys:14,days:7,leadTimesH:[2,4,6],changes:20,failedChanges:2,restoreH:[1,3],escaped:1});
 assert.equal(d.deployFrequencyPerDay,2);assert.equal(d.changeFailureRate,0.1);assert.equal(d.meanRestoreH,2);});
test("Q99-Q118 docs present, no em dash, openapi valid",()=>{
 const docs=readdirSync(new URL("../docs/",import.meta.url));
 assert.ok(docs.length>=30,docs.join(","));
 const api=JSON.parse(readFileSync(new URL("../openapi.json",import.meta.url)));
 assert.equal(api.openapi,"3.1.0");assert.ok(api.paths["/api/admin/flags"]);
 for(const f of docs.filter(x=>x.endsWith(".md"))){
  const s=readFileSync(new URL("../docs/"+f,import.meta.url),"utf8");
  assert.equal(s.includes("\u2014"),false,"em dash in "+f);}});
