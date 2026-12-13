// Resend local stub: injected transport only, no key = unavailable, zero network.
const WINDOWS={odogwu:'instant response',obong_owo:'response within 4 hours',jjc:'response within 24 hours',free_trial:'response within 24 hours'};
export function ackTemplate(tier){const w=WINDOWS[tier];if(!w)throw new Error('unknown tier');
 return {subject:'GOAT AI support — message received',text:`Thanks, we received your message. Your tier: ${w}. This confirms receipt only.`};}
export function createEmailer({transport}={}){return{async sendAck({to,tier,mailbox}){
 if(mailbox==='legal')return{status:'owner-only'};
 if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(to??''))return{status:'invalid'};
 if(!transport)return{status:'unavailable'};
 await transport({to,from:'support@usegoatai.com',...ackTemplate(tier)});return{status:'queued'};}};}
