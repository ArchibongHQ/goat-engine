// Q93 consent without dark patterns.
export const CONSENT_FIELDS={age18:{required:true,preTicked:false,label:"I am 18 or older and will use this responsibly."},
 analytics:{required:false,preTicked:false,label:"Share anonymous usage analytics."},
 marketing:{required:false,preTicked:false,label:"Send me product news by email."},
 betaLogging:{required:false,preTicked:false,label:"Beta: log my chats to evaluate quality, kept 90 days."}};
export function validateConsent(c,{paying}={}){
  const errors=[];
  if(paying&&!c.age18)errors.push("18+ declaration required before payment.");
  for(const[k,f]of Object.entries(CONSENT_FIELDS)) if(f.preTicked)errors.push(k+" must not be pre-ticked.");
  return {ok:errors.length===0,errors,record:{...c,at:new Date().toISOString(),separate:true}};
}
export function validateTestimonial(t){
  const need=["permission","date","tier","exactText"];const missing=need.filter(k=>!t[k]);
  return {ok:missing.length===0,missing,rule:"Written permission, date, tier, no edits. Log every consent."};
}
export const UNSUBSCRIBE="Every marketing email carries one-tap unsubscribe. Transactional payment mail is separate and labelled.";
