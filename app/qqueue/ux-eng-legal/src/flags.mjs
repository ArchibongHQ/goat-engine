// Q94 feature flags and kill switches: owner and expiry mandatory, cohort rollout.
export function makeFlag({key,owner,expiresAt,cohortPct=0,killSwitch=false}){
  if(!key||!owner||!expiresAt)throw new Error("flag needs key, owner, expiresAt");
  if(cohortPct<0||cohortPct>100)throw new Error("cohortPct 0..100");
  return {key,owner,expiresAt,cohortPct,killSwitch,stages:["dark","founding","all"]};
}
function bucket(userId,key){let h=0;const s=userId+":"+key;for(const c of s)h=(h*31+c.charCodeAt(0))>>>0;return h%100;}
export function flagOn(flag,userId,now=Date.now()){
  if(flag.killSwitch)return false;
  if(now>new Date(flag.expiresAt).getTime())return false; // expired flags fail closed, audit must remove them
  return bucket(userId,flag.key)<flag.cohortPct;
}
export function auditFlags(flags,now=Date.now()){return flags.map(f=>({key:f.key,owner:f.owner,
  expired:now>new Date(f.expiresAt).getTime(),action:now>new Date(f.expiresAt).getTime()?"remove or renew with owner sign-off":"ok"}));}
