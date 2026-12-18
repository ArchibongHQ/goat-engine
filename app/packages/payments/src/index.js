// Local stub only: no live keys, no network, no money. Live wiring gated on counsel + company registration + merchant approval.
import crypto from 'node:crypto';
export const PLANS={
 jjc_1d:{tier:'jjc',days:1,amountNGN:200},
 obong_owo_7d:{tier:'obong_owo',days:7,amountNGN:1899},
 obong_owo_30d:{tier:'obong_owo',days:30,amountNGN:5999},
 odogwu_1d:{tier:'odogwu',days:1,amountNGN:599},
 odogwu_7d:{tier:'odogwu',days:7,amountNGN:3499},
 odogwu_30d:{tier:'odogwu',days:30,amountNGN:9999}};
const plan=id=>{const p=PLANS[id];if(!p)throw new Error('unknown plan');return p};
export function paystackCheckout({email,planId,reference,callbackUrl}){const p=plan(planId);
 return{email,amount:p.amountNGN*100,currency:'NGN',reference,callback_url:callbackUrl,metadata:{planId,tier:p.tier}}}
// Paystack signs raw body HMAC-SHA512 with secret key; compare timing-safe.
const verify=(algo,body,sig,secret)=>{const exp=crypto.createHmac(algo,secret).update(body).digest('hex');
 return sig?.length===exp.length&&crypto.timingSafeEqual(Buffer.from(sig),Buffer.from(exp))};
export const verifyPaystackWebhook=(b,s,k)=>verify('sha512',b,s,k);
// shortcut: Bachs webhook scheme unconfirmed (no merchant docs/account yet); HMAC-SHA256 mock, replace with provider spec before live use.
export function bachsCheckout({planId,reference}){const p=plan(planId);return{reference,planId,tier:p.tier,amountNGN:p.amountNGN,currency:'NGN'}}
export const verifyBachsWebhook=(b,s,k)=>verify('sha256',b,s,k);
// Call only after webhook signature verified. Exact-amount + success gate; idempotent by reference.
export function activate(store,ev,now=new Date()){if(store.has(ev.reference))return store.get(ev.reference);
 if(ev.status!=='success')throw new Error('status not success');
 const p=plan(ev.planId);if(ev.amountNGN!==p.amountNGN)throw new Error('amount mismatch');
 const a={userId:ev.userId,tier:p.tier,planId:ev.planId,provider:ev.provider,reference:ev.reference,
  activatedAt:now.toISOString(),expiresAt:new Date(now.getTime()+p.days*864e5).toISOString()};
 store.set(ev.reference,a);return a}
// Q58: full webhook gate. Raw body is hashed, the signature is
// compared in constant time, and the event timestamp must sit inside
// the window, so a captured payload cannot be replayed later.
export function verifyWebhookEvent({rawBody,signature,secret,timestamp,now=Math.floor(Date.now()/1000),windowSec=300,algo='sha512'}={}){
 const bodyHash=crypto.createHash('sha256').update(rawBody??'').digest('hex');
 if(!Number.isFinite(timestamp)||Math.abs(now-timestamp)>windowSec)return{ok:false,reason:'stale_timestamp',bodyHash};
 if(!verify(algo,rawBody,signature,secret))return{ok:false,reason:'bad_signature',bodyHash};
 return{ok:true,reason:'verified',bodyHash}}
