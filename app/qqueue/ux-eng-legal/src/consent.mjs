// Q93 consent without dark patterns. One tick box for all consent:
// 18 plus, draft Terms and Privacy, beta chat logging, 2 year
// retention, no refunds credit only. Nothing is pre-ticked.
export const CONSENT_FIELDS={legalAccept:{required:true,preTicked:false,
 label:"I am 18 or older and I accept the draft Terms and Privacy Notice, including beta chat logging, no refunds credit only, worldwide except blocked list, and 2 year retention."}};
export function validateConsent(c,{paying}={}){
  const errors=[];
  if(paying&&c?.legalAccept!==true)errors.push("One tick box consent required before payment.");
  for(const[k,f]of Object.entries(CONSENT_FIELDS)) if(f.preTicked)errors.push(k+" must not be pre-ticked.");
  return {ok:errors.length===0,errors,record:{legalAccept:c?.legalAccept===true,at:new Date().toISOString(),oneTickBox:true}};
}
export function validateTestimonial(t){
  const need=["permission","date","tier","exactText"];const missing=need.filter(k=>!t[k]);
  return {ok:missing.length===0,missing,rule:"Written permission, date, tier, no edits. Log every consent."};
}
export const UNSUBSCRIBE="Every marketing email carries one-tap unsubscribe. Transactional payment mail is separate and labelled.";
