// Q103 money-path invariants, Q104 baseline CI, Q106 DORA-lite.
export function entitlementInvariant({paidKobo,priceKobo,webhookVerified,granted}){
  if(granted&&!webhookVerified)return "granted without verified webhook";
  if(granted&&paidKobo<priceKobo)return "granted underpaid";
  return null;
}
export function seededRandom(seed){let s=seed>>>0;return()=>{s=(s*1664525+1013904223)>>>0;return s/2**32;};}
export function baselineVerdict(baseline,current){
  const base=new Set(baseline);const fresh=current.filter(f=>!base.has(f));
  const fixed=baseline.filter(f=>!current.includes(f));
  return {pass:fresh.length===0,newFailures:fresh,fixed,baselineSize:baseline.length};
}
export function dora({deploys,days,leadTimesH,changes,failedChanges,restoreH,escaped}){
  return {deployFrequencyPerDay:deploys/days,
    leadTimeMedianH:[...leadTimesH].sort((a,b)=>a-b)[Math.floor(leadTimesH.length/2)]??null,
    changeFailureRate:changes?failedChanges/changes:null,
    meanRestoreH:restoreH.length?restoreH.reduce((a,b)=>a+b,0)/restoreH.length:null,
    escapedDefects:escaped,review:"Monthly. Agent speed is not quality."};
}
export const MONEY_TEST_PLAN=["property: pricing and entitlement invariants over seeded random cases",
 "mutation: policy and quota modules, surviving mutants reviewed",
 "contract: recorded provider payloads replayed, signatures verified",
 "visual regression on board, payment pending, and admin screens",
 "CI flag when a test is deleted or weakened, human acknowledgement required",
 "scenario: billing dispute end to end; Pidgin support routing with legal escalation on dispute words"];
