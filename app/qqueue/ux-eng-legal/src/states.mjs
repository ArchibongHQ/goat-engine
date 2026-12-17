// Q92 state catalogue. Every state: plain copy, reference ID slot, best free next action.
const S={
 quota_used:["Chat quota used for today.","Your codes still work. Quota resets at midnight Lagos time."],
 stale_bundle:["Analysis is older than usual.","Check the saved time. We refresh when the new board lands."],
 no_board:["No board yet today.","We will message you when it is ready. Your pass extends if we miss a day."],
 bookmaker_down:["That bookmaker is not responding.","Try the code again shortly, or view the picks without booking."],
 provider_outage:["A provider we rely on is down.","Nothing is charged twice. Quote your reference ID for help."],
 payment_pending:["Confirming your payment.","Do not pay again. We will message you when it lands."],
 payment_failed:["Payment did not complete.","No pass was charged. You can retry or pick a shorter pass."],
 paused:["Your pass is paused.","Resume when ready. Paused days do not count down."],
 void_leg:["A leg in your slip was voided.","The slip settles without that leg at most bookmakers. Check your bookmaker slip."],
 postponed:["A fixture was postponed.","Do not reuse the old code as if odds are current. Wait for the refreshed board."],
 code_expired:["This code has expired.","Refresh to get current odds. Old odds are never shown as current."],
 off_season:["Off season. Few or no fixtures are scheduled.","We ship only what is real. Thin days ship short slips, never padded, and your pass extends if we miss a day."],
 thin_fixtures:["Few fixtures today.","Thin days ship short slips. We do not pad slips to fill a quota."],
 empty:["Nothing here yet.","New items appear here as soon as they exist."],
 loading:["Loading.","This should take a few seconds on a slow connection."]};
export const STATES=Object.fromEntries(Object.entries(S).map(([k,[title,next]])=>[k,{title,next,needsReference:true}]));
export function stateCopy(key,reference){const s=STATES[key];if(!s)throw new Error("unknown state "+key);
  return {...s,reference:reference??null,footer:reference?"Reference: "+reference:""};}
export function codeFreshness(issuedAt,now,ttlMs=6*3600e3){const age=now-issuedAt;
  return {expired:age>ttlMs,ageMin:Math.round(age/60000),label:age>ttlMs?"Expired. Refresh for current odds.":"Issued "+Math.round(age/60000)+" minutes ago."};}
export function detectSlipIssues(legs){return legs.filter(l=>["void","postponed"].includes(l.status))
  .map(l=>({fixture:l.fixture,issue:l.status,notify:true,copy:STATES[l.status==="void"?"void_leg":"postponed"].title}));}
