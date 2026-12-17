import test from "node:test";import assert from "node:assert/strict";
import {nextStep,BILLING_TRUST,onboardingProgress} from "../src/onboarding.mjs";
import {pendingState,onLateWebhook} from "../src/pending-payment.mjs";
import {cacheDecision,offlineReport} from "../src/pwa.mjs";
import {toolTransition,actionPolicy,banner} from "../src/chat-ux.mjs";
import {TOKENS,cssVariables,contrast} from "../src/tokens.mjs";
import {auditHtml,auditTokens,gate} from "../src/wcag-gate.mjs";
import {TIERS,assertAsciiId,nfc,fmtNGN} from "../src/i18n.mjs";
import {scanCopy,assertCleanCopy} from "../src/brand.mjs";
import {stateCopy,codeFreshness,detectSlipIssues,STATES} from "../src/states.mjs";
import {validateConsent,validateTestimonial} from "../src/consent.mjs";
import {makeFlag,flagOn,auditFlags} from "../src/flags.mjs";
import {shareCard,assertNoAccountData} from "../src/sharing.mjs";
import {telegramCopy,deliveryPlan,COMMANDS} from "../src/telegram-parity.mjs";
import {checkSource} from "../src/boundary.mjs";
import {movementAlert,ODDS_ALERTS} from "../src/odds-alerts.mjs";

test("Q84 onboarding gates age and billing, trial skip",()=>{
 assert.equal(nextStep("age-consent",{}).blocked.includes("18"),true);
 assert.equal(nextStep("trial-pick",{trialEligible:false}).step,"upgrade");
 assert.equal(nextStep("payment",{}).step,"how-billing-works");
 assert.equal(nextStep("payment",{billingUnderstood:true}).step,"your-codes");
 assert.ok(BILLING_TRUST.join(" ").includes("not a bet"));
 assert.equal(onboardingProgress(["sign-in"]).total,7);});
test("Q85 pending payment, late webhook never error",()=>{
 const a=pendingState({startedAt:0,now:30000,reference:"REF-1"});assert.equal(a.state,"confirming");
 const b=pendingState({startedAt:0,now:180000,reference:"REF-1"});assert.equal(b.state,"waiting");assert.ok(b.support.includes("REF-1"));
 assert.equal(onLateWebhook(b).state,"confirmed");});
test("Q86 PWA cache rules and offline label",()=>{
 assert.equal(cacheDecision("/api/payments/status",{online:true}),"network-only");
 assert.equal(cacheDecision("/api/board/last",{online:false}),"cache-last-report");
 assert.ok(offlineReport({savedAt:0},7200000).label.includes("120 minutes"));});
test("Q87 chat state machine and no optimistic money",()=>{
 assert.equal(toolTransition("queued","running"),"running");
 assert.throws(()=>toolTransition("done","running"));
 assert.equal(actionPolicy("payment").optimistic,false);
 assert.equal(banner({chatDegraded:true,boardCurrent:true}).kind,"degraded");
 assert.equal(banner({quotaExhausted:true}).kind,"quota");});
test("Q88 tokens css and contrast",()=>{
 assert.ok(cssVariables().includes("--touch-min:44px"));
 assert.ok(contrast(TOKENS.color.text,TOKENS.color.bg)>4.5);});
test("Q89 WCAG gate blocks serious, passes clean",()=>{
 assert.equal(gate(auditHtml('<html><body><img src="x.png"></body></html>')).pass,false);
 assert.equal(gate(auditTokens()).pass,true);
 assert.equal(gate(auditHtml('<html lang="en"><body><a href="#m">Skip to content</a><nav></nav><button>Go</button></body></html>')).pass,true);});
test("Q90 i18n ascii ids, NFC, NGN",()=>{
 for(const id of Object.keys(TIERS))assertAsciiId(id);
 assert.equal(nfc("O\u0323"),"Ọ");assert.ok(fmtNGN.format(1899).includes("1,899"));});
test("Q91 never-say scan",()=>{assert.deepEqual(scanCopy("a banker pick"),["banker"]);
 assert.throws(()=>assertCleanCopy("sure odds here"));assert.equal(assertCleanCopy("honest analysis"),true);});
test("Q92 states, expiry, void detection",()=>{
 assert.ok(Object.keys(STATES).length>=14);
 assert.ok(stateCopy("payment_pending","REF-9").footer.includes("REF-9"));
 assert.equal(codeFreshness(0,7*3600e3).expired,true);
 assert.equal(detectSlipIssues([{fixture:"A v B",status:"void"}])[0].notify,true);});
test("Q93 one tick box consent, 18+ before pay, testimonial log",()=>{
 assert.equal(validateConsent({},{paying:true}).ok,false);
 assert.equal(validateConsent({age18:true,analytics:false},{paying:true}).ok,false);
 assert.equal(validateConsent({legalAccept:true},{paying:true}).ok,true);
 assert.equal(validateTestimonial({permission:true}).ok,false);});
test("Q94 flags owner expiry cohort kill",()=>{
 assert.throws(()=>makeFlag({key:"x"}));
 const f=makeFlag({key:"conv",owner:"ops",expiresAt:"2999-01-01",cohortPct:100});
 assert.equal(flagOn(f,"u1"),true);assert.equal(flagOn({...f,killSwitch:true},"u1"),false);
 assert.equal(auditFlags([{...f,expiresAt:"2000-01-01"}])[0].expired,true);});
test("Q95 share card strips account data",()=>{
 const c=shareCard({slipTitle:"Today",email:"a@b.c",userId:"u1",legs:[{fixture:"A v B",market:"Over 1.5",odds:1.4,note:"x"}]});
 assert.equal(assertNoAccountData(c),true);assert.equal(c.legs[0].note,undefined);});
test("Q96 telegram parity and blocked fallback",()=>{
 assert.ok(COMMANDS.includes("/today"));assert.ok(telegramCopy("no_board").includes("No board"));
 assert.equal(deliveryPlan({telegramBlocked:true}).channel,"email");});
test("Q97 boundary forbids direct DB in web",()=>{
 assert.equal(checkSource("web/app.mjs",'import x from "../db/client"').length,1);
 assert.equal(checkSource("shared/policy.mjs",'import x from "../db/client"').length,0);});
test("Q98 odds alerts roadmap only",()=>{
 assert.equal(ODDS_ALERTS.promised,false);assert.ok(movementAlert({from:2,to:2.3}));assert.equal(movementAlert({from:2,to:2.05}),null);});
