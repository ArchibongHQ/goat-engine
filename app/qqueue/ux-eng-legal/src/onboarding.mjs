// Q84 first ten minutes. Pure state machine, no network, no money.
export const STEPS=["sign-in","age-consent","trial-pick","upgrade","how-billing-works","payment","your-codes"];
export const BUDGET_MS={subscribe:180000,firstValue:600000};
export function nextStep(step,ctx={}){
  const i=STEPS.indexOf(step); if(i<0) throw new Error("unknown step "+step);
  if(step==="age-consent"&&!ctx.age18) return {step,blocked:"Confirm you are 18 or older to continue."};
  if(step==="trial-pick"&&!ctx.trialEligible) return {step:"upgrade",note:"Trial not available on this account. Plans are shown with exact prices."};
  if(step==="payment"&&!ctx.billingUnderstood) return {step:"how-billing-works",blocked:"Read how billing works first. It takes under a minute."};
  return {step:STEPS[Math.min(i+1,STEPS.length-1)]};
}
export const BILLING_TRUST=[
 "You pay for a pass for a set number of days. It is not a bet and it does not place bets for you.",
 "Access starts only after the payment provider confirms payment to our server, not when you return to this page.",
 "No result is promised. Long accumulators lose most of the time, even when each pick looks strong.",
 "If a board is missed, the pass extends by one day automatically.",
 "Support reference IDs let you quote any payment or code issue exactly."];
export function onboardingProgress(done){const d=STEPS.filter(s=>done.includes(s));return{done:d.length,total:STEPS.length,pct:Math.round(d.length/STEPS.length*100)};}
