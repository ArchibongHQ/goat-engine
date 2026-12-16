// Q86 PWA and offline last report.
export function cacheDecision(url,{online}={}){
  if(/\/api\/(payments|auth|chat)/.test(url)) return "network-only"; // money and quota never cached
  if(/\/api\/board\/last/.test(url)) return online?"network-first":"cache-last-report";
  if(/\.(css|js|woff2|svg|png)$/.test(url)) return "cache-first";
  return online?"network-first":"cache-shell";
}
export function offlineReport(report,now){
  if(!report) return {available:false,message:"No saved report yet. Connect once to save today board for offline reading."};
  const ageMin=Math.round((now-report.savedAt)/60000);
  return {available:true,stale:ageMin>60,label:"Saved report from "+ageMin+" minutes ago. Odds may have moved. Check live before use."};
}
export const WHATSAPP_AUTO_REPLY="Thanks for messaging. Support and boards live on Telegram and the web app. This inbox is not monitored for picks. For payment help, quote your reference ID.";
export const NATIVE_APP_GATE="Native apps stay out until PWA retention metrics justify them and store gambling rules are checked by counsel.";
