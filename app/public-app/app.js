// Extracted from index.html so script-src needs no unsafe-inline (Q56).
const $=id=>document.getElementById(id);
// Field error association: the error words sit under the field, the field
// points at them with aria-describedby, and typing clears the error.
function setFieldError(id,msg){const f=$(id),e=$(id+'Error');if(!f||!e)return;e.textContent=msg;e.hidden=false;f.setAttribute('aria-invalid','true');f.focus()}
function clearFieldError(id){const f=$(id),e=$(id+'Error');if(e){e.textContent='';e.hidden=true}if(f)f.removeAttribute('aria-invalid')}
document.addEventListener('input',e=>{if(e.target.id)clearFieldError(e.target.id)});
function parseField(id,outId,what){try{const v=JSON.parse($(id).value);clearFieldError(id);return v}catch(err){const msg=what+' could not be read. Check the brackets and commas against the example in the box, then try again. Nothing was sent.';setFieldError(id,msg);if(outId)$(outId).textContent=msg;return undefined}}
const announceCopy=ok=>{const el=$('copyStatus');if(el)el.textContent=ok?'Code copied. Paste it at the bookmaker to load the slip.':'Copy failed. Select the code and copy it by hand.'};
if('serviceWorker' in navigator)navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
document.addEventListener('click',e=>{const c=e.target.closest('[data-copy]');if(c&&!c.onclick)navigator.clipboard.writeText(c.dataset.copy).then(()=>announceCopy(true),()=>announceCopy(false));const r=e.target.closest('[data-report]');if(r)reportCode(r.dataset.report);const d=e.target.closest('[data-redeem]');if(d)redeemPoints(d.dataset.redeem)});
const api=async(p,o)=>{const r=await fetch(p,o);return{status:r.status,body:await r.json()}};
function route(focus){const h=(location.hash||'#home').slice(1);document.querySelectorAll('main section').forEach(s=>s.classList.toggle('on',s.id===h));
document.querySelectorAll('nav a[href^="#"]').forEach(a=>{if(a.getAttribute('href')==='#'+h)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')});
if(focus){const head=document.querySelector('#'+CSS.escape(h)+' h2');if(head)head.focus()}}
addEventListener('hashchange',()=>route(true));route(false);
// Account menu: expanded state in words for assistive tools, Escape closes
// and returns focus to the button, choosing a link closes it too.
const menuBtn=$('accountMenuBtn'),menuPanel=$('accountMenu');
function setMenu(open){menuBtn.setAttribute('aria-expanded',String(open));menuPanel.hidden=!open}
menuBtn.addEventListener('click',()=>setMenu(menuPanel.hidden));
menuPanel.addEventListener('click',e=>{if(e.target.closest('a'))setMenu(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!menuPanel.hidden){setMenu(false);menuBtn.focus()}});
document.addEventListener('click',e=>{if(!menuPanel.hidden&&!e.target.closest('.account-menu-wrap'))setMenu(false)});
// Motion pause starts playing. The button itself never moves. Animation
// pauses when its element leaves the screen, and content stays visible.
const motionBtn=$('motionPause');
motionBtn.addEventListener('click',()=>{const paused=document.body.classList.toggle('motion-paused');
motionBtn.setAttribute('aria-pressed',String(paused));motionBtn.textContent=paused?'Play motion':'Pause motion'});
const offscreenWatch=new IntersectionObserver(es=>es.forEach(en=>en.target.classList.toggle('offscreen',!en.isIntersecting)),{threshold:0});
const watchMotion=root=>(root.querySelectorAll?root.querySelectorAll('.skeleton,button.busy'):[]).forEach(el=>offscreenWatch.observe(el));
watchMotion(document);new MutationObserver(()=>watchMotion(document)).observe(document.body,{childList:true,subtree:true});
(async()=>{const{body}=await api('/api/tiers');$('tiers').innerHTML=body.tiers.map(t=>`<div class="card"><h3>${esc(t.displayName)}</h3><p>${t.prices.map(p=>p.naira?'₦'+p.naira.toLocaleString()+' / '+p.days+' day'+(p.days>1?'s':''):'Free').join('<br>')}</p><p><small>Chat: ${t.chat.enabled?(t.chat.delayMs?t.chat.delayMs/1000+'s delay':'instant'):'none'} · ${t.quotas.queriesPerDay} queries/day · ${t.quotas.conversionsPerDay} conversions/day</small></p><button data-action="go-account">Subscribe</button></div>`).join('');
const c=await api('/api/code-hub/categories');$('chCategory').innerHTML=c.body.categories.map(x=>`<option>${esc(x)}</option>`).join('');
const r=await api('/api/rewards');$('redeem').innerHTML=r.body.redeem.map(x=>`<div class="card"><h3>${esc(x.name)}</h3><p>${esc(x.points)} points</p><button data-redeem="${esc(x.id)}">Redeem</button></div>`).join('');
$('ladder').textContent=r.body.streakLadder.map(x=>x.days+' days: x'+x.multiplier).join('\n');loadCodes();})();
async function submitChallenge(){let legs=parseField('legs','challengeOut','Legs');if(legs===undefined)return
const r=await api('/api/challenge/submit',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({userId:$('user').value,tier:$('tier').value,legs})});
$('challengeOut').textContent=JSON.stringify(r.body,null,2);loadBoard()}
async function loadBoard(){const r=await api('/api/challenge/leaderboard?period='+$('period').value);
$('boardOut').textContent=r.body.rows.length?JSON.stringify(r.body.rows,null,2):'No settled entries yet. Empty is honest: no invented winners.'}
async function submitCode(){const r=await api('/api/code-hub',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({submitterId:$('user').value,bookmaker:$('chBookmaker').value,category:$('chCategory').value,code:$('chCode').value,legs:Number($('chLegs').value)||null,totalOdds:Number($('chOdds').value)||null})});
$('codeOut').textContent=JSON.stringify(r.body,null,2);loadCodes()}
async function loadCodes(){const r=await api('/api/code-hub?search='+encodeURIComponent($('chSearch').value));
$('codes').innerHTML=r.body.entries.length?r.body.entries.map(e=>`<div class="card"><span class="badge">${esc(e.bookmaker)}</span> <b>${esc(e.code)}</b> <small>${esc(e.category)}${e.legs?' · '+esc(e.legs)+' legs':''}${e.totalOdds?' · '+esc(e.totalOdds)+' odds':''}</small> <button data-copy="${esc(e.code)}">Copy code</button> <button data-report="${esc(e.id)}">Report</button></div>`).join(''):'<p><small>No codes shared today yet.</small></p>'}
async function reportCode(id){await api('/api/code-hub/report',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({id,reporterId:$('user').value})});loadCodes()}
async function earn(){const r=await api('/api/rewards/earn',{method:'POST',headers:authHeaders(),body:JSON.stringify({action:'daily_checkin',idempotencyKey:'checkin-'+new Date().toISOString().slice(0,10)})});
$('earnOut').textContent=JSON.stringify(r.body,null,2);if(r.status===201)loadRewards()}
async function loadRewards(){const r=await api('/api/rewards/account',{headers:authHeaders()});
$('earnOut').textContent=r.status===200?('Balance: '+r.body.availableBalance+' points. Streak: '+r.body.streak.days+' days. '+r.body.label):JSON.stringify(r.body,null,2)}
async function redeemPoints(itemId){const r=await api('/api/rewards/redeem',{method:'POST',headers:authHeaders(),body:JSON.stringify({itemId,idempotencyKey:'redeem-'+itemId+'-'+Date.now()})});
$('earnOut').textContent=r.body.ok?('Redeemed '+r.body.item.name+'. Balance: '+r.body.balanceAfter+' points. Fulfilment code: '+r.body.fulfilmentCode):JSON.stringify(r.body,null,2)}
const explainerLink=s=>(s&&(s.combinedOdds>=10||s.lottery))?' <a href="/explainer/accumulator-variance">Why long accumulators rarely land</a>':'';
let token=localStorage.getItem('goatToken')||'';
const authHeaders=()=>({'content-type':'application/json',authorization:'Bearer '+token});
// Hiding is manners, the server refusal is the gate. Nav entries
// and buy buttons hide when their flag is off for this caller, and
// a direct visit shows a plain off note instead of a dead form.
async function applyFlags(){try{const{body}=await api('/api/flags',{headers:authHeaders()});const f=body.flags||{};
for(const[name,hash,label]of[['challenge','#challenge','Weekly Challenge'],['code-hub','#code-hub','Code Hub'],['loyalty','#rewards','Rewards']]){
if(f[name]===false){document.querySelectorAll('nav a[href="'+hash+'"]').forEach(x=>x.hidden=true);
const sec=$(hash.slice(1));if(sec)sec.innerHTML='<h2>'+label+'</h2><p>This is off right now. Check back soon.</p>'}}
if(f.payments===false)document.querySelectorAll('[data-action="checkout"],[data-action="go-account"]').forEach(x=>x.hidden=true);
}catch{}}
applyFlags();
async function register(){if(!$('email').value.includes('@')){setFieldError('email','Enter your email address, for example you@example.com.');return}if($('password').value.length<8){setFieldError('password','Password needs at least 8 characters.');return}if(!$('legalAccept').checked){setFieldError('legalAccept','Tick the 18 or older box first. Nothing was sent.');return}const r=await api('/api/auth/register',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({email:$('email').value,password:$('password').value,ageDeclared18:$('legalAccept').checked,legalVersion:$('legalAccept').checked?'2026-12-draft':undefined})});
if(r.body.token){token=r.body.token;localStorage.setItem('goatToken',token)}$('accountOut').textContent=JSON.stringify({status:r.status,user:r.body.user,reason:r.body.reason},null,2)}
async function login(){if(!$('email').value.includes('@')){setFieldError('email','Enter your email address, for example you@example.com.');return}if(!$('password').value){setFieldError('password','Enter your password.');return}const r=await api('/api/auth/login',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({email:$('email').value,password:$('password').value})});
if(r.body.token){token=r.body.token;localStorage.setItem('goatToken',token)}$('accountOut').textContent=JSON.stringify({status:r.status,user:r.body.user,reason:r.body.reason},null,2)}
async function me(){const r=await api('/api/auth/me',{headers:authHeaders()});$('accountOut').textContent=JSON.stringify(r.body,null,2)}
async function checkout(){if($('payCountry').value.trim().length!==2){setFieldError('payCountry','Country must be a two letter code, for example NG. Nothing was charged.');return}$('payStatus').textContent='Payment status: starting checkout. Your plan turns on only after the provider confirms.';const r=await api('/api/payments/checkout',{method:'POST',headers:authHeaders(),body:JSON.stringify({tier:$('payTier').value,days:Number($('payDays').value),provider:$('payProvider').value,country:$('payCountry').value})});
$('payOut').textContent=JSON.stringify(r.body,null,2);
$('payStatus').textContent=r.body.ok?'Payment status: checkout started. Finish at the provider. Your plan turns on only after the provider confirms, never on this tap alone.':'Payment status: not started. '+(r.body.reason||'The provider refused the start.')+' Nothing was charged here.';
if(r.body.ok){const s=await api('/api/payments/simulate-success',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({reference:r.body.checkout.reference})});
$('payOut').textContent+='\nProvider webhook (local placeholder): '+JSON.stringify(s.body,null,2);me()}}
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// SportyBet link is rebuilt from the code shape here, never
// trusted from a supplied loadUrl. A forged, off domain, or
// script shaped link cannot render; a codeless row gets no link.
// One strict six uppercase grammar everywhere (lane 4927 server,
// lane 4962 client): the client is the last fence, so a served
// row carrying a wide shape renders no code, copy button,
// lottery reveal or link here either.
const sportyLink=s=>{const code=typeof s?.code==='string'&&/^[A-Z0-9]{6}$/.test(s.code)?s.code:null;return code?' <a href="https://www.sportybet.com/ng/?shareCode='+esc(code)+'" target="_blank" rel="noopener noreferrer">Open on SportyBet</a>':''};

// Oracle slips_meta derives counts from actual legs and an empty
// slip gets no code. The basket is not Oracle code, so this shared
// rendered-unit context applies that discipline to plain rows and
// basket subentries across Featured and the adopted board.
let boardRenderCtx=null;
const codeOk=c=>typeof c==='string'&&/^[A-Z0-9]{6}$/.test(c)?c:null;
const subLiveCode=(s,sub)=>!s?.codeExpired&&!sub?.codeExpired&&['bookable','alias'].includes(sub?.state)?codeOk(sub.code):null;
const actualLegs=s=>{const legs=s&&(s.legs??s.leg_detail);if(Array.isArray(legs))return legs.length>=1&&legs.length<=50&&legs.every(l=>l&&typeof l==='object'&&!Array.isArray(l)&&['event_id','eventId','fixture','game','market','market_name','marketName','outcome','selection'].some(f=>typeof l[f]==='string'&&l[f].trim()))?legs.length:0;const n=Number.isInteger(legs)?legs:(s&&(s.leg_count??s.booked_legs));return Number.isInteger(n)&&n>=1&&n<=50?n:0};
const plainLiveCode=s=>s&&typeof s==='object'&&actualLegs(s)>=1&&!s.codeExpired&&(s.status==null||['booked','short','alias','BOOKED','SHORT_SHIPPED'].includes(s.status))&&s.state!=='whatsapp_only'&&s.state!=='expired'&&!(Array.isArray(s.subentries)&&s.subentries.length)&&![s.category,s.key,s.name,s.state,s.display_name,s.displayName,s.slip_key,s.slipKey,s.row_id,s.rowId,s.id,s.slip_id,s.slipId].join(' ').toLowerCase().replace(/[^a-z0-9]/g,'').includes('feelinglucky')&&![s.category,s.key,s.name,s.display_name,s.displayName,s.slip_key,s.slipKey,s.row_id,s.rowId,s.subentry_id,s.subentryId,s.id,s.slip_id,s.slipId].join(' ').toLowerCase().replace(/[^a-z0-9]/g,'').includes('singlesbasket')?codeOk(s.code):null;


// Canonical leg identity, mirroring the server fold: field aliases
// collapse, strings trim and lowercase, key order never matters.
function legKey(v){
 const canon=x=>String(x??'').trim().toLowerCase().replace(/\s+/g,' ');
 const spec=x=>{const raw=canon(x).split('=').pop().trim();const num=Number(raw);return /^[+-]?\d+(\.\d+)?$/.test(raw)&&Number.isFinite(num)?String(num):raw};
 if(v==null)return null;
 if(Array.isArray(v))return v.length?[canon(v[0]),canon(v[1]),spec(v[2]),canon(v[3])].join('\u0000'):null;
 if(typeof v==='string'){const parts=v.split('\u0000');return parts.length===4?[canon(parts[0]),canon(parts[1]),spec(parts[2]),canon(parts[3])].join('\u0000'):canon(v)||null}
 if(typeof v!=='object')return canon(v)||null;
 const part=(...fields)=>{const vals=fields.filter(f=>v[f]!=null&&v[f]!=='').map(f=>canon(v[f])).filter(Boolean);return vals.length&&vals.every(x=>x===vals[0])?vals[0]:vals.length?null:''};
 const event=('event_id' in v||'eventId' in v)?part('event_id','eventId'):part('fixture','game');
 const market=part('market','market_name','marketName');
 const outcome=part('outcome','selection');
 const specifier=part('specifier');
 if(event||market||outcome||specifier)return [event,market,specifier==null?null:spec(specifier),outcome].join('\u0000');
 return JSON.stringify(Object.keys(v).sort().map(k=>[k,typeof v[k]==='string'?canon(v[k]):v[k]]));
}
// One basket identity gate for context, daily text and cards:
// duplicate ids, indexes, codes or leg identities, label or index
// parity breaks, and alias field disagreement all fail closed.
function basketRowSubs(s,cap,prefix){
 const subs=Array.isArray(s?.subentries)&&s.subentries.length<=cap&&['booked','short','BOOKED','SHORT_SHIPPED'].includes(s.status)&&(s.state==null||s.state==='bookable')?s.subentries:[];
 if(!subs.length)return [];
 const parentNums=[s.category,s.key,s.slip_key,s.slipKey,s.row_id,s.rowId,s.name,s.display_name,s.displayName,s.id,s.slip_id,s.slipId,s.subentry_id,s.subentryId].map(v=>typeof v==='string'?(/^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))||[])[1]:null).filter(Boolean).map(Number);
 const legKeys=subs.map(x=>x&&x.code&&x.legIdentity?legKey(x.legIdentity):null).filter(Boolean);
 const dup=(parentNums.length&&(new Set(parentNums).size!==1||subs.length!==1||subs[0].subentryIndex!==parentNums[0]))
  ||new Set(subs.map(x=>x&&x.subentryId)).size!==subs.length
  ||new Set(subs.map(x=>x&&x.code).filter(Boolean)).size!==subs.filter(x=>x&&x.code).length
  ||new Set(subs.map(x=>x&&x.subentryIndex)).size!==subs.length
  ||new Set(legKeys).size!==legKeys.length
  ||subs.some(x=>!x||!Number.isInteger(x.subentryIndex)||x.subentryIndex<1||x.subentryIndex>cap||x.subentryId!==prefix+String(x.subentryIndex).padStart(2,'0')
   ||[x.category,x.key,x.slip_key,x.slipKey,x.row_id,x.rowId,x.name,x.display_name,x.displayName,x.id,x.slip_id,x.slipId].some(v=>typeof v==='string'&&/^_?(?:featured12_?)?singles_?basket_?\d+_?$/.test(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))&&(Number((/^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))||[])[1])!==x.subentryIndex||!['booked','short','BOOKED','SHORT_SHIPPED'].includes(x.status)))
   ||(x.status!=null&&!['booked','short','BOOKED','SHORT_SHIPPED'].includes(x.status))
   ||(x.subentry_id!=null&&x.subentry_id!==x.subentryId)
   ||(x.subentry_index!=null&&x.subentry_index!==x.subentryIndex)
   ||[x.aliasTarget,x.alias_target,x.alias_of,x.aliasOf].filter(v=>v!=null).some(v=>v!==x.aliasTarget)
   ||((x.state==='alias')!==(/^(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])$/.test(x.aliasTarget||'')&&x.aliasTarget!==x.subentryId))
   ||(x.state!=='alias'&&(x.aliasTarget!=null||x.alias_target!=null||x.alias_of!=null||x.aliasOf!=null)));
 return dup?[]:subs;
}
function basketSubsFor(s){
 const featured=Array.isArray(s?.subentries)&&s.subentries.some(x=>String(x?.subentryId||'').startsWith('featured12_'));
 return featured?basketRowSubs(s,8,'featured12_singles_basket:'):basketRowSubs(s,10,'singles_basket:');
}
function boardRenderContext(groups){
 const ctx={seen:new Set(),targets:new Map(),earliest:new Map()};
 for(const rows of groups||[]){for(const s of rows||[]){if(!s||typeof s!=='object')continue;
  const plain=plainLiveCode(s);
  if(plain&&!ctx.earliest.has(plain))ctx.earliest.set(plain,s.subentryId||s.category||s.key||s.name||'plain');
  const subs=basketSubsFor(s);
  for(const sub of subs){const c=subLiveCode(s,sub);if(!c||!/^(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])$/.test(sub.subentryId||''))continue;
   if(!ctx.targets.has(sub.subentryId))ctx.targets.set(sub.subentryId,{id:sub.subentryId,code:c});
   if(!ctx.earliest.has(c))ctx.earliest.set(c,sub.subentryId);}}}
 return ctx;
}
function aliasOk(ctx,s,sub){
 if(sub?.state!=='alias')return true;
 const target=ctx?.targets.get(sub.aliasTarget);
 return Boolean(target&&target.id!==sub.subentryId&&target.code===sub.code&&ctx.earliest.get(sub.code)===target.id&&subLiveCode(s,sub));
}
function dailyBoardSummary(b){
 const rows=(b?.slips||[]).filter(s=>s&&typeof s==='object');
 const ctx=boardRenderContext([rows]);const seen=new Set();let ready=0,empty=0;const lines=[];
 for(const s of rows){
  const subs=basketSubsFor(s);
  const units=subs.length?subs.map(sub=>({id:sub.subentryId||'Singles Basket',code:subLiveCode(s,sub)&&aliasOk(ctx,s,sub)?subLiveCode(s,sub):null,alias:sub.state==='alias'?sub.aliasTarget:null})).filter(u=>u.code):(plainLiveCode(s)&&Number.isInteger(s.legs)&&s.legs>=1&&s.legs<=50?[{id:s.name,code:plainLiveCode(s)}]:[]);
  if(!units.length)empty++;
  const rendered=units.map(u=>{
   if(seen.has(u.code))return u.id+': alias of an earlier slip, same code shown once';
   seen.add(u.code);ready++;
   return u.id+': SportyBet code '+u.code+', Load: https://www.sportybet.com/ng/?shareCode='+u.code+(u.alias?' (alias of '+u.alias+')':'');
  });
  lines.push(s.name+': '+(rendered.length?rendered.join('; '):'no code, empty or gated')+' ('+s.legs+' legs'+(s.combinedOdds?', '+s.combinedOdds+' odds':'')+')'+(s.lottery?' [Lottery, labelled]':'')+(s.trimmer&&s.trimmer.suggested&&s.trimmer.warning?'\n'+s.trimmer.warning:''));
 }
 return {lines,ready,empty,total:rows.length};
}
function slipCards(slips,ctx){if(!slips||!slips.length)return '<p><small>No slip categories for your tier yet. Empty slips stay empty, never padded.</small></p>';
ctx=ctx||boardRenderCtx||boardRenderContext([slips]);const seenP=ctx.seen;return slips.map(s=>{if(!s||typeof s!=='object')return '';const meta=(s.code&&s.codeExpired?'<small>This code has expired. Refresh to get current odds. Old odds are never shown as current.</small> ':'')+'<small>'+esc(s.legs||0)+' legs'+(s.combinedOdds?', '+esc(s.combinedOdds)+' odds':'')+'</small>';const validCode=(s.status==null||['booked','short','alias','BOOKED','SHORT_SHIPPED'].includes(s.status))&&(Array.isArray(s.legs)?s.legs.length>=1:Number.isInteger(s.legs)&&s.legs>=1&&s.legs<=50)&&!s.codeExpired&&![s.category,s.key,s.name,s.state,s.display_name,s.displayName,s.slip_key,s.slipKey,s.row_id,s.rowId,s.id,s.slip_id,s.slipId].join(' ').toLowerCase().replace(/[^a-z0-9]/g,'').includes('feelinglucky')&&s.state!=='whatsapp_only'&&s.state!=='expired'&&(s.subentries==null||(Array.isArray(s.subentries)&&!s.subentries.length))&&![s.category,s.key,s.name,s.display_name,s.displayName,s.slip_key,s.slipKey,s.row_id,s.rowId,s.subentry_id,s.subentryId,s.id,s.slip_id,s.slipId,s.subentry_id,s.subentryId].join(' ').toLowerCase().replace(/[^a-z0-9]/g,'').includes('singlesbasket')&&typeof s.code==='string'&&/^[A-Z0-9]{6}$/.test(s.code)?s.code:null;const subs=Array.isArray(s.subentries)&&s.subentries.length<=10&&['booked','short','BOOKED','SHORT_SHIPPED'].includes(s.status)&&(s.state==null||s.state==='bookable')?s.subentries:[];const parentNums=[s.category,s.key,s.slip_key,s.slipKey,s.row_id,s.rowId,s.name,s.display_name,s.displayName,s.id,s.slip_id,s.slipId,s.subentry_id,s.subentryId].map(v=>typeof v==='string'?(/^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))||[])[1]:null).filter(Boolean).map(Number);const legKeysP=subs.map(x=>x&&x.code&&x.legIdentity?legKey(x.legIdentity):null).filter(Boolean);const dupSubs=new Set(legKeysP).size!==legKeysP.length||(parentNums.length&&(new Set(parentNums).size!==1||subs.length!==1||subs[0].subentryIndex!==parentNums[0]))||new Set(subs.map(x=>x&&x.subentryId)).size!==subs.length||new Set(subs.map(x=>x&&x.code).filter(Boolean)).size!==subs.filter(x=>x&&x.code).length||new Set(subs.map(x=>x&&x.subentryIndex)).size!==subs.length||subs.some(x=>!x||!Number.isInteger(x.subentryIndex)||x.subentryIndex<1||x.subentryIndex>10||x.subentryId!=='singles_basket:'+String(x.subentryIndex).padStart(2,'0')||[x.category,x.key,x.slip_key,x.slipKey,x.row_id,x.rowId,x.name,x.display_name,x.displayName,x.id,x.slip_id,x.slipId].some(v=>typeof v==='string'&&/^_?(?:featured12_?)?singles_?basket_?\d+_?$/.test(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))&&(Number((/^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))||[])[1])!==x.subentryIndex||!['booked','short','BOOKED','SHORT_SHIPPED'].includes(x.status)))||(x.status!=null&&!['booked','short','BOOKED','SHORT_SHIPPED'].includes(x.status))||(x.subentry_id!=null&&x.subentry_id!==x.subentryId)||(x.subentry_index!=null&&x.subentry_index!==x.subentryIndex)||[x.aliasTarget,x.alias_target,x.alias_of,x.aliasOf].filter(v=>v!=null).some(v=>v!==x.aliasTarget)||((x.state==='alias')!==(/^(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])$/.test(x.aliasTarget||'')&&x.aliasTarget!==x.subentryId))||(x.state!=='alias'&&(x.aliasTarget!=null||x.alias_target!=null||x.alias_of!=null||x.aliasOf!=null)));const subHtml=subs.length&&!dupSubs?subs.map(sub=>{const rawC=subLiveCode(s,sub);const c=rawC&&aliasOk(ctx,s,sub)?rawC:null;const dup=c&&seenP.has(c);if(c&&!dup)seenP.add(c);return '<div><small>'+esc(sub.subentryId||'Singles Basket')+(sub.state==='alias'&&sub.aliasTarget?' alias of '+esc(sub.aliasTarget):'')+'</small> '+(dup?'<small>Alias of an earlier slip. Same code, shown once.</small>':c?'<span class="badge">'+esc(c)+'</span> <button data-copy="'+esc(c)+'">Copy code</button>'+sportyLink({code:c}):'<small>'+esc(rawC&&sub.state==='alias'?'Alias target is not the earliest live holder. No code shown.':sub.reason?String(sub.reason).replace(/\b[A-Za-z0-9]{6}\b/g,'[code withheld]'):'No code. Empty today, never padded.')+'</small>')+'</div>'}).join(''):null;const coded=subHtml||(validCode&&seenP.has(validCode)?'<small>Alias of an earlier slip. Same code, shown once.</small>':(seenP.add(validCode),s.lottery&&validCode?'<button data-lottery-ack="'+esc(validCode)+'">I understand this is a lottery ticket. Show the code</button> <span data-lottery-code hidden></span> '+meta:validCode?'<span class="badge">'+esc(validCode)+'</span> <button data-copy="'+esc(validCode)+'">Copy code</button>'+sportyLink(s)+' '+meta:'<small>'+esc(s.label?String(s.label).replace(/\b[A-Za-z0-9]{6}\b/g,'[code withheld]'):'No code. Empty today, never padded.')+'</small>'));const dupP=validCode&&seenP.has(validCode);if(validCode)seenP.add(validCode);const savedKey='savedSlip:'+(s.name||s.category||'Slip')+':'+(validCode||'');const isSaved=localStorage.getItem(savedKey)==='1';return '<div class="card"><b>'+esc(s.name||s.category||'Slip')+'</b>'+(s.layer?' <small>'+esc(s.layer)+'</small>':'')+' <button type="button" class="save-slip" data-save-slip="'+esc(savedKey)+'" aria-pressed="'+isSaved+'">'+(isSaved?'Saved':'Save slip')+'</button> '+coded+(s.lottery?' <small>[Lottery, labelled. Long slip, honest hit rate is low.]</small>':'')+(s.trimmer&&s.trimmer.suggested&&s.trimmer.warning?'<p><small>'+esc(s.trimmer.warning)+'</small></p>':'')+explainerLink(s)+'</div>'}).join('')}

// Featured 12 renderer: strict featured view first, adopted 51
// below it. Every dynamic value is escaped, codes render only in
// the strict six-character grammar, and the SportyBet link is
// rebuilt from the code, never trusted from the served row.
// Empty featured slips stay empty and named, never padded.
// Feeling Lucky is WhatsApp only and renders no code or legs.
function featured12Cards(featured,ctx){
 const slips=(featured&&Array.isArray(featured.slips))?featured.slips:[];
 const head='<h3>Featured 12</h3><p><small>Strict positive-value view first. Empty stays empty, never padded. Chance is judgement until calibration proof.</small></p>';
 if(!slips.length)return head+'<p><small>No featured slips served today. Nothing is padded.</small></p>';
 ctx=ctx||boardRenderCtx||boardRenderContext([slips]);const seenF=ctx.seen;return head+slips.map(s=>{if(!s||typeof s!=='object')return '';
  if(s.key==='feeling_lucky_whatsapp'||[s.category,s.name,s.state,s.display_name,s.displayName,s.slip_key,s.slipKey,s.row_id,s.rowId,s.id,s.slip_id,s.slipId].join(' ').toLowerCase().replace(/[^a-z0-9]/g,'').includes('feelinglucky')||s.state==='whatsapp_only')return '<div class="card featured-slip"><b>'+esc(s.name||'Feeling Lucky (WhatsApp)')+'</b> <small>WhatsApp only, sent once daily. Never served in the app.</small></div>';
  const validCode0=['BOOKED','SHORT_SHIPPED'].includes(s.status)&&actualLegs(s)>=1&&!s.codeExpired&&(s.state==null||s.state==='bookable')&&s.subentries==null&&![s.category,s.key,s.name,s.display_name,s.displayName,s.slip_key,s.slipKey,s.row_id,s.rowId,s.subentry_id,s.subentryId,s.id,s.slip_id,s.slipId,s.subentry_id,s.subentryId].join(' ').toLowerCase().replace(/[^a-z0-9]/g,'').includes('singlesbasket')&&typeof s.code==='string'&&/^[A-Z0-9]{6}$/.test(s.code)?s.code:null;
  const legs=(validCode0&&Array.isArray(s.legs)?s.legs:[]).filter(l=>l&&typeof l==='object').map(l=>'<li>'+esc(l.fixture)+' - '+esc(l.market)+(l.outcome?' '+esc(l.outcome):'')+(l.specifier?' '+esc(l.specifier):'')+' @ '+esc(l.odds)+'</li>').join('');
  const rawSubs=['BOOKED','SHORT_SHIPPED'].includes(s.status)&&(s.state==null||s.state==='bookable')&&Array.isArray(s.subentries)&&s.subentries.length<=8?s.subentries:[];
  const parentNumsF=[s.category,s.key,s.slip_key,s.slipKey,s.row_id,s.rowId,s.name,s.display_name,s.displayName,s.id,s.slip_id,s.slipId,s.subentry_id,s.subentryId].map(v=>typeof v==='string'?(/^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))||[])[1]:null).filter(Boolean).map(Number);const dupFeatured=(parentNumsF.length&&(new Set(parentNumsF).size!==1||rawSubs.length!==1||rawSubs[0].subentryIndex!==parentNumsF[0]))||new Set(rawSubs.map(x=>x&&x.subentryId)).size!==rawSubs.length||new Set(rawSubs.map(x=>x&&x.code).filter(Boolean)).size!==rawSubs.filter(x=>x&&x.code).length||new Set(rawSubs.map(x=>x&&x.subentryIndex)).size!==rawSubs.length||rawSubs.some(x=>!x||!Number.isInteger(x.subentryIndex)||x.subentryIndex<1||x.subentryIndex>8||x.subentryId!=='featured12_singles_basket:'+String(x.subentryIndex).padStart(2,'0')||[x.category,x.key,x.slip_key,x.slipKey,x.row_id,x.rowId,x.name,x.display_name,x.displayName,x.id,x.slip_id,x.slipId].some(v=>typeof v==='string'&&/^_?(?:featured12_?)?singles_?basket_?\d+_?$/.test(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))&&(Number((/^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(v.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_'))||[])[1])!==x.subentryIndex||!['booked','short','BOOKED','SHORT_SHIPPED'].includes(x.status)))||(x.status!=null&&!['booked','short','BOOKED','SHORT_SHIPPED'].includes(x.status))||(x.subentry_id!=null&&x.subentry_id!==x.subentryId)||(x.subentry_index!=null&&x.subentry_index!==x.subentryIndex)||[x.aliasTarget,x.alias_target,x.alias_of,x.aliasOf].filter(v=>v!=null).some(v=>v!==x.aliasTarget)||((x.state==='alias')!==(/^(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])$/.test(x.aliasTarget||'')&&x.aliasTarget!==x.subentryId))||(x.state!=='alias'&&(x.aliasTarget!=null||x.alias_target!=null||x.alias_of!=null||x.aliasOf!=null)));
  const legKeysF=rawSubs.map(x=>x&&x.legIdentity?legKey(x.legIdentity):null).filter(Boolean);const dupLegF=new Set(legKeysF).size!==legKeysF.length;const validCode=validCode0;const subs=(dupFeatured||dupLegF)?[]:rawSubs;
  const coded=subs.length?subs.map(sub=>{const rawC=subLiveCode(s,sub);const c=rawC&&aliasOk(ctx,s,sub)?rawC:null;const dup=c&&seenF.has(c);if(c&&!dup)seenF.add(c);return '<div><small>'+esc(sub.subentryId||'Singles Basket')+(sub.state==='alias'&&sub.aliasTarget?' alias of '+esc(sub.aliasTarget):'')+'</small> '+(dup?'<small>Alias of an earlier slip. Same code, shown once.</small>':c?'<span class="badge">'+esc(c)+'</span> <button data-copy="'+esc(c)+'">Copy code</button>'+sportyLink({code:c}):'<small>'+esc(rawC&&sub.state==='alias'?'Alias target is not the earliest live holder. No code shown.':sub.reason?String(sub.reason).replace(/\b[A-Za-z0-9]{6}\b/g,'[code withheld]'):'No code. Empty today, never padded.')+'</small>')+'</div>'}).join(''):validCode?(seenF.has(validCode)?'<small>Alias of an earlier slip. Same code, shown once.</small>':(seenF.add(validCode),'<span class="badge">'+esc(validCode)+'</span> <button data-copy="'+esc(validCode)+'">Copy code</button>'+sportyLink({code:validCode}))):'<small>'+esc(String(s.shortfallReason||'No code. Empty today, never padded.').replace(/\b[A-Za-z0-9]{6}\b/g,'[code withheld]'))+'</small>';
  const liveSubCount=subs.filter(sub=>subLiveCode(s,sub)&&aliasOk(ctx,s,sub)).length;const subCoded=liveSubCount>0;
  const shownCode=validCode||subCoded;
  return '<div class="card featured-slip"><b>'+esc(s.name||s.displayName||s.display_name||s.key||'Featured slip')+'</b> <small>'+esc(shownCode?(s.status||'EMPTY'):'EMPTY')+' - '+esc(shownCode?(subs.length?liveSubCount:(Array.isArray(s.legs)?s.legs.length:0)):0)+' legs'+(validCode&&s.combinedOdds?', '+esc(s.combinedOdds)+' odds':'')+'</small> '+coded+(legs?'<ul>'+legs+'</ul>':'')+'</div>';
 }).join('');
}
function bindCopy(root){const scope=root||document;scope.querySelectorAll('[data-copy]').forEach(b=>b.onclick=async()=>{try{await navigator.clipboard.writeText(b.dataset.copy);b.textContent='Copied';announceCopy(true)}catch{b.textContent='Copy failed';announceCopy(false)}setTimeout(()=>b.textContent='Copy code',1600)});scope.querySelectorAll('[data-save-slip]').forEach(b=>b.onclick=()=>{const on=b.getAttribute('aria-pressed')!=='true';b.setAttribute('aria-pressed',on);b.textContent=on?'Saved':'Save slip';on?localStorage.setItem(b.dataset.saveSlip,'1'):localStorage.removeItem(b.dataset.saveSlip)});scope.querySelectorAll('[data-lottery-ack]').forEach(b=>b.onclick=()=>{const slot=b.parentElement.querySelector('[data-lottery-code]');slot.innerHTML='<span class="badge">'+esc(b.dataset.lotteryAck)+'</span> <button data-copy="'+esc(b.dataset.lotteryAck)+'">Copy code</button>'+sportyLink({code:b.dataset.lotteryAck});slot.hidden=false;b.remove();bindCopy(scope)})}
function pickCard(f,label){if(!f)return '';const e=f.explanation||{};
return '<div class="card"><b>'+esc(label)+'</b><p>'+esc(f.home)+' v '+esc(f.away)+' - '+esc(f.pick||'No bet')+(f.odds?' @ '+esc(f.odds):'')+'</p><small>'
+(e.probabilityPct!=null?'Chance '+esc(e.probabilityPct)+'% (bundle confidence). ':'Chance: not publicly available. ')
+(e.lowerBoundEv!=null?'Value (lower-bound EV) '+esc(e.lowerBoundEv)+'. ':'Value: not publicly available. ')
+(e.story?'Story: '+esc(e.story):'Story: not publicly available.')
+(e.alternative?' Alternative: '+esc(e.alternative):'')
+(e.coverageLabel?' '+esc(e.coverageLabel):'')+(f.xgLabel?' '+esc(f.xgLabel):'')+'</small></div>'}
function historyLines(label,rows){if(!rows||!rows.length)return [label+' history: none yet.'];
return rows.slice(0,10).map(r=>label+' '+(r.at||'time not recorded')+': '+JSON.stringify(r.detail||{}))}
async function loadDashboard(){const r=await api('/api/dashboard',{headers:authHeaders()});
if(r.status!==200){$('dashOut').textContent='Sign in under Account first.';return}
const d=r.body,m=d.subscription.meters;
$('dashOut').textContent=[d.profile.displayName||d.profile.email,'Plan: '+d.subscription.displayName,
'Queries today: '+m.queries.used+' of '+m.queries.limit+' (resets '+m.queries.resetsAt+')',
'Conversions today: '+m.conversions.used+' of '+m.conversions.limit,
'Research balance: '+d.subscription.researchBalance.units+' of '+d.subscription.researchBalance.allowance+' units (resets '+d.subscription.researchBalance.resetsAt+'), leg cap '+d.subscription.researchBalance.maxLegs+', strategies: '+(d.subscription.researchBalance.strategies.join(', ')||'none on this tier'),
'Board: '+(d.reports.date||'none')+' '+d.reports.status+' ('+d.reports.counts.fixtures+' fixtures, '+d.reports.counts.selections+' selections)',
'Feeling Lucky: WhatsApp only, sent once daily',
'Telegram: '+(d.telegram&&d.telegram.linked?('linked'+(d.telegram.handle?' as '+d.telegram.handle:'')):'not linked'),
'History detail (newest first, yours only):',
...historyLines('Query',d.history.queries),...historyLines('Conversion',d.history.conversions),...historyLines('Import',d.history.imports)].join('\n');
$('dashName').value=d.profile.displayName;$('dashNotify').checked=d.settings.notifications;
$('dashBookmaker').value=d.settings.defaultBookmaker||'';$('dashCountry').value=d.settings.country||'';$('dashLanguage').value=d.settings.language||'en';
$('dashLimit').value=d.settings.dailySpendLimitNaira??'';
$('dashBankroll').value=d.settings.bankrollNaira??'';$('dashGuardUnitPct').value=d.settings.guardrailUnitPct??'';$('dashGuardLimitPct').value=d.settings.guardrailDailyLossLimitPct??'';
if(d.settings.defaultBookmaker)$('chBookmaker').value=d.settings.defaultBookmaker;
boardRenderCtx=boardRenderContext([d.featured12?.slips||[],d.board51&&d.board51.length?d.board51:d.slips]);$('dashFeatured').innerHTML=featured12Cards(d.featured12);bindCopy($('dashFeatured'));$('dashSlips').innerHTML=slipCards(d.board51&&d.board51.length?d.board51:d.slips);bindCopy($('dashSlips'))}
let lastSlip=null;
async function buildStrategy(){const target=$('sbTarget').value;
const r=await api('/api/dashboard/strategy-builder',{method:'POST',headers:authHeaders(),body:JSON.stringify({strategy:$('sbStrategy').value,risk:$('sbRisk').value,legs:Number($('sbLegs').value),targetOdds:target===''?null:Number(target),idempotencyKey:'ui-'+Date.now()})});
const b=r.body;
if(!b.ok){$('sbOut').textContent=(b.reason==='insufficient_research_balance'?'Not enough research balance. Nothing was built and nothing was charged.':'Refused: '+b.reason+'. Nothing was charged.')+' Balance: '+(b.researchBalance?b.researchBalance.units:'unknown')+' units.';return}
$('sbOut').textContent=['Built '+b.slip.legs.length+' of '+b.slip.requestedLegs+' legs at '+b.slip.combinedOdds+' total odds'+(b.slip.lottery?' [Lottery, labelled]':''),
'Charged '+b.chargedUnits+' research unit(s). Balance left: '+b.researchBalance.units+' of '+b.researchBalance.allowance+'.',
b.slip.targetOdds?('Target '+b.slip.targetOdds+' odds: '+(b.slip.targetMet?'met':'not met, slip ships as built')):'',
...b.slip.legs.map((l,i)=>(i+1)+'. '+l.home+' v '+l.away+' - '+l.pick+' @ '+l.odds+(l.confidencePct?' ('+l.confidencePct+'% confidence)':'')),
(b.slip.trimmer&&b.slip.trimmer.suggested?b.slip.trimmer.warning:''),b.slip.note].filter(Boolean).join('\n');$('sbExplainer').innerHTML=explainerLink(b.slip);lastSlip=b.slip;if(!$('bestSourceBook').value.trim())$('bestSourceBook').value='SportyBet';$('bestPriceOut').textContent='Your slip on screen is loaded in the best price card below. Press Show best price. Source and capture time come from the bundle, and stale prices stay labelled stale.';loadDashboard()}
async function saveSettings(){const limit=$('dashLimit').value;
const country=$('dashCountry').value.trim().toUpperCase();const bookmaker=$('dashBookmaker').value.trim();
const r=await api('/api/dashboard/settings',{method:'POST',headers:authHeaders(),body:JSON.stringify({displayName:$('dashName').value,notifications:$('dashNotify').checked,dailySpendLimitNaira:limit===''?null:Number(limit),defaultBookmaker:bookmaker||null,country:country||null,language:$('dashLanguage').value,bankrollNaira:$('dashBankroll').value===''?null:Number($('dashBankroll').value),guardrailUnitPct:$('dashGuardUnitPct').value===''?null:Number($('dashGuardUnitPct').value),guardrailDailyLossLimitPct:$('dashGuardLimitPct').value===''?null:Number($('dashGuardLimitPct').value)})});
if(!r.body.ok&&country.length!==2)setFieldError('dashCountry','Country must be a two letter code, for example NG. Settings were not saved.');$('settingsOut').textContent=r.body.ok?'Saved. Your default bookmaker now fills the Code Hub form.':'Not saved: '+(r.body.reason||r.status)+'. Country must be a 2 letter code like NG.';
if(r.body.ok&&bookmaker)$('chBookmaker').value=bookmaker}
async function dashAction(p){const r=await api(p,{method:'POST',headers:authHeaders()});
$('dashActionOut').textContent=JSON.stringify(r.body,null,2);token='';localStorage.removeItem('goatToken')}
async function exportData(){const r=await api('/api/dashboard/export',{headers:authHeaders()});
$('dashActionOut').textContent=JSON.stringify(r.body,null,2)}
async function exportConversations(){const r=await api('/api/dashboard/conversations/export',{headers:authHeaders()});
$('dashActionOut').textContent=JSON.stringify(r.body,null,2)}
async function deleteConversations(){if(!confirm('Delete your stored conversations? Your account stays.'))return;
const r=await api('/api/dashboard/conversations',{method:'DELETE',headers:authHeaders()});
$('dashActionOut').textContent=JSON.stringify(r.body,null,2)}
async function deleteAccount(){if(!confirm('Delete your account for good?'))return;
const r=await api('/api/dashboard/account',{method:'DELETE',headers:authHeaders()});
$('dashActionOut').textContent=JSON.stringify(r.body,null,2);token='';localStorage.removeItem('goatToken')}
async function tgStart(){const r=await api('/api/telegram/link-start',{method:'POST',headers:authHeaders(),body:'{}'});
$('tgOut').textContent=r.body.ok?('Send this to the GOAT AI bot within 10 minutes:\n/link '+r.body.linkCode+'\nThe bot will confirm your account, plan and quotas.'):JSON.stringify(r.body,null,2)}
async function tgUnlink(){const r=await api('/api/telegram/unlink',{method:'POST',headers:authHeaders(),body:'{}'});
$('tgOut').textContent=r.body.ok?'Telegram unlinked. You can relink any time.':JSON.stringify(r.body,null,2)}
async function sendChat(){if(!$('msg').value.trim()){setFieldError('msg','Type your question first, then tap Send.');return}const r=await api('/api/chat',{method:'POST',headers:authHeaders(),body:JSON.stringify({message:$('msg').value})});
const b=r.body;
if(!b.ok){$('chatOut').textContent=b.reason==='tier_no_chat'?'Free Trial has no chat. Subscribe under Account to chat.':b.reason==='quota_exceeded'?'Daily quota reached. It resets at Lagos midnight.':JSON.stringify(b,null,2);return}
if(b.status==='answered'){$('chatOut').textContent=b.reply;return}
$('chatOut').textContent='Queued in the '+(b.queue?b.queue.lane:'standard')+' lane, position '+(b.queue?b.queue.position:'?')+'. Your plan delay is '+Math.ceil(b.waitMs/1000)+' seconds. Waiting for your answer...';
const poll=async()=>{const s=await api('/api/chat/status?id='+b.jobId,{headers:authHeaders()});
if(s.body.status==='answered'){$('chatOut').textContent=s.body.reply}else{setTimeout(poll,2000)}};
setTimeout(poll,Math.min(b.waitMs+500,65000))}
async function ticketRun(tool,args){const prev=await api('/api/ticket/preview',{method:'POST',headers:authHeaders(),body:JSON.stringify({tool,args})});
if(prev.body.status!=='confirm-required'){$('ticketOut').textContent=prev.body.label||JSON.stringify(prev.body,null,2);return}
if(!confirm('Run '+tool+'? One quota attempt is charged, including if it fails.')){$('ticketOut').textContent='Cancelled. Nothing was charged.';return}
const r=await api('/api/ticket/execute',{method:'POST',headers:authHeaders(),body:JSON.stringify({tool,args:prev.body.groundedArgs,card:prev.body.card,idempotencyKey:'ui-'+Date.now()})});
$('ticketOut').textContent=JSON.stringify(r.body.result||r.body,null,2)}
async function buildTicket(){ticketRun('buildTicket',{request:$('ticketReq').value})}
async function importPaste(){ticketRun('importSlip',{text:$('ticketPaste').value,source:'x-paste'})}
async function findFixture(){const r=await api('/api/ticket/fixtures?q='+encodeURIComponent($('ticketFixture').value),{headers:authHeaders()});
$('ticketOut').textContent=r.body.results&&r.body.results.length?r.body.results.map(f=>f.home+' v '+f.away+' ('+(f.league||'league not listed')+')').join('\n'):(r.body.label||'No match in today board.')}
async function loadDailyBoard(){$('boardStatus').textContent='Board status: loading today board.';const t=localStorage.getItem('goatToken');const r=await api('/api/board',{headers:t?{authorization:'Bearer '+t}:{}});const b=r.body;let txt='Status: '+b.status+'  Date: '+(b.date||'none')+'  Access: '+b.access+'\n';if(b.counts)txt+='Fixtures '+b.counts.fixtures+', selections '+b.counts.selections+', no-bets '+b.counts.noBets+', booked slips '+b.counts.bookedSlips+'\n\n';const daily=dailyBoardSummary(b);txt+=daily.lines.join('\n')+(daily.lines.length?'\n':'');if(b.freeTrialNote)txt+='\n'+b.freeTrialNote;if(b.note)txt+='\n\n'+b.note;document.getElementById('dailyBoardOut').textContent=txt;
$('boardStatus').textContent='Board status: '+(b.status||'unknown')+'. Date '+(b.date||'not named')+'. Access: '+b.access+'. '+(daily.total?(daily.ready+' slip code(s) ready to copy below. '+(daily.empty?daily.empty+' slip(s) empty or gated, named below, never padded.':'No empty slips.')):'No slips for your tier yet. Empty stays empty, never padded.');boardRenderCtx=boardRenderContext([b.featured12?.slips||[],b.board51&&b.board51.length?b.board51:b.slips]);$('featured12').innerHTML=featured12Cards(b.featured12);bindCopy($('featured12'));$('boardSlips').innerHTML=slipCards(b.board51&&b.board51.length?b.board51:b.slips);bindCopy($('boardSlips'));$('boardPick').innerHTML=((b.fixtures||[]).filter(f=>f.decision==='selection').slice(0,5).map(f=>pickCard(f,'Pick explanation')).join(''));document.getElementById('boardExplainer').innerHTML=(b.slips||[]).some(s=>s.combinedOdds>=10||s.lottery)?explainerLink({lottery:true}):''} // rule-map: D36 effect=filter
async function loadOnboarding(){const t=localStorage.getItem('goatToken');const r=await api('/api/onboarding',{headers:t?{authorization:'Bearer '+t}:{}});const b=r.body;
$('onboardNote').textContent=b.budgetNote+' You are on '+(b.tier==='free-trial'?'Free Trial':b.tier)+'. '+b.progress.done+' of '+b.progress.total+' steps done.';
$('onboardSteps').innerHTML=b.steps.map(s=>`<li>${s.done?'Done: ':''}<a href="${s.href}">${s.label}</a>${s.id===b.current&&!s.done?' (you are here)':''}</li>`).join('');
$('onboardTrust').textContent=b.billingTrust.join('\n')}
async function loadHelp(){const r=await api('/api/help');const b=r.body;
$('helpArticles').innerHTML=b.articles.map(a=>`<details class="card"><summary>${esc(a.title)}</summary><p>${esc(a.body)}</p></details>`).join('');
$('helpTag').innerHTML=b.tags.map(t=>`<option>${t}</option>`).join('')}
async function reportProblem(){if(!$('helpSummary').value.trim()){setFieldError('helpSummary','Say what happened first. For payment issues, quote your payment reference.');return}const r=await api('/api/support/report-problem',{method:'POST',headers:authHeaders(),body:JSON.stringify({tag:$('helpTag').value,summary:$('helpSummary').value})});
$('helpOut').textContent=r.status===201?('Sent. Reference '+r.body.item.reference+'. Keep it. Support replies in this thread.'):JSON.stringify(r.body,null,2);if(r.status===201)loadSupportThreads()}

async function loadBankroll(){const r=await api('/api/dashboard/bankroll',{headers:authHeaders()});
if(r.status!==200){$('bankOut').textContent='Sign in under Account first.';return}
const b=r.body,m=b.summary;
$('bankOut').textContent=['Settled '+m.settled+' (won '+m.won+', lost '+m.lost+', void '+m.void+'), open '+m.open,
'Staked NGN '+m.stakedNaira+', returned NGN '+m.returnedNaira+', profit NGN '+m.profitNaira,
'ROI '+(m.roiPct==null?'not yet':m.roiPct+'%')+', win rate '+(m.winRatePct==null?'not yet':m.winRatePct+'%'),
...b.entries.map(e=>e.code+' at '+e.bookmaker+': NGN '+e.stakeNaira+' @ '+e.combinedOdds+', '+e.status+(e.profitNaira==null?'':' (profit NGN '+e.profitNaira+')')),
b.note].join('\n')}
async function addBankroll(){const r=await api('/api/dashboard/bankroll',{method:'POST',headers:authHeaders(),body:JSON.stringify({code:$('bankCode').value,bookmaker:$('bankBookmaker').value,stakeNaira:Number($('bankStake').value),combinedOdds:Number($('bankOdds').value),idempotencyKey:'ui-'+Date.now()})});
$('bankOut').textContent=r.status===201?('Logged '+r.body.entry.code+'. Potential return NGN '+r.body.entry.potentialReturnNaira+'. Record the result here after the games settle.'):('Refused: '+(r.body.reason||r.status)+'. Check the code, stake and odds.');if(r.status===201)loadBankroll()}
async function loadSupportThreads(){const r=await api('/api/support/threads',{headers:authHeaders()});
if(r.status!==200){$('supportOut').textContent='Sign in under Account first.';return}
$('supportOut').textContent=r.body.threads.length?r.body.threads.map(t=>t.reference+' ['+t.tag+', '+t.status+'] '+t.summary+' ('+t.messages.length+' message(s))').join('\n'):'No support threads yet. Send a report above and it will stay here under its reference.'}
async function guestConvert(){let legs=parseField('guestLegs','guestOut','Legs');if(legs===undefined)return
const r=await api('/api/convert/guest',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({legs,targetBookmaker:$('guestTarget').value,idempotencyKey:'ui-guest-'+Date.now()})});
const b=r.body;
if(b.cap)$('guestCap').textContent=b.cap.used+' of '+b.cap.dailyCap+' free guest conversions used today, '+b.cap.remaining+' left. No sign up needed.';
$('guestOut').textContent=b.ok?b.direction.legs.map((l,i)=>(i+1)+'. '+l.selection+' ('+l.market+'): '+(l.ok?'carries over as '+l.targetMarket:'does not carry over')+' ['+l.flags.join(', ')+']').join('\n')+'\n'+b.label:(b.label||b.reason||JSON.stringify(b,null,2))}
async function makeShareCard(){let legs=parseField('shareLegs','shareOut','Legs');if(legs===undefined)return
const r=await fetch('/api/share-card',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({title:$('shareTitle').value,bookmaker:$('shareBookmaker').value,code:$('shareCode').value,legs})});
if(!r.ok){const b=await r.json().catch(()=>({}));$('shareOut').textContent='Refused: '+(b.reason||b.error||r.status)+'. Check the code, games and odds.';return}
const blob=await r.blob();const file=new File([blob],'defter-share-card.png',{type:'image/png'});
const img=$('shareImg');img.src=URL.createObjectURL(blob);img.style.display='block';
if(navigator.canShare&&navigator.canShare({files:[file]})){try{await navigator.share({files:[file],title:'Shared slip'});$('shareOut').textContent='Share card sent. Code and odds as supplied, not verified here.';return}catch(e){if(e.name==='AbortError'){$('shareOut').textContent='Sharing cancelled. Your card is below.';return}}}
const a=document.createElement('a');a.href=img.src;a.download='defter-share-card.png';a.click();
$('shareOut').textContent='Share card downloaded. Send it on WhatsApp. Code and odds as supplied, not verified here.'}
async function mergeSlipTool(){let slips=parseField('mergeSlips','slipToolOut','Slips');if(slips===undefined)return
const r=await api('/api/slip/merge',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({slips})});
const b=r.body;
$('slipToolOut').textContent=b.ok?['Merged '+b.legCount+' legs at '+b.totalOdds+' total odds. Duplicates removed: '+b.duplicatesRemoved+'.',
...b.legs.map((l,i)=>(i+1)+'. '+l.game+' - '+l.market+': '+l.selection+' @ '+l.odds),
...b.skipped.map(s=>'Skipped from slip '+(s.fromSlip+1)+': '+s.leg.game+' '+s.leg.selection+' ('+s.reason+'). '+s.note),
b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the slips, games and odds.')}
async function splitSlipTool(){let legs=parseField('splitLegs','slipToolOut','Legs');if(legs===undefined)return
const mode=$('splitMode').value;
const payload=mode==='count'?{legs,mode,parts:Number($('splitParts').value)}:{legs,mode,targetOdds:Number($('splitTarget').value)};
const r=await api('/api/slip/split',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(payload)});
const b=r.body;
$('slipToolOut').textContent=b.ok?[...b.parts.flatMap((p,i)=>['Part '+(i+1)+': '+p.legCount+' legs at '+p.totalOdds+' total odds'+(p.targetOdds?' (target '+p.targetOdds+': '+(p.targetMet?'met':'not met')+')':''),
...p.legs.map((l,j)=>(j+1)+'. '+l.game+' - '+l.market+': '+l.selection+' @ '+l.odds)]),b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the legs, parts and target odds.')}
async function viewSlipTool(){let legs=parseField('viewLegs','viewCompareOut','Legs');if(legs===undefined)return
const r=await api('/api/slip/view',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({code:$('viewCode').value,bookmaker:$('viewBookmaker').value,legs})});
const b=r.body;
$('viewCompareOut').textContent=b.ok?[...b.lines,b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the legs, kick off times and status words.')}
async function compareOddsTool(){let sourceLegs=parseField('viewLegs','viewCompareOut','Source slip legs');if(sourceLegs===undefined)return;let targetLegs=parseField('compareTargetLegs','viewCompareOut','Target slip legs');if(targetLegs===undefined)return
const r=await api('/api/slip/compare-odds',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({source:{code:$('viewCode').value,bookmaker:$('viewBookmaker').value,legs:sourceLegs},target:{legs:targetLegs}})});
const b=r.body;
$('viewCompareOut').textContent=b.ok?[...b.lines,'Return on 1,000 naira at these prices: source '+b.returnPer1000.source+', target '+b.returnPer1000.target+'.',b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. The two slips need at least one game, market and selection in common.')}
async function photoTextTool(){const r=await api('/api/slip/photo-text',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({text:$('photoText').value,bookmaker:$('photoBookmaker').value})});
const b=r.body;
$('photoOut').textContent=b.ok?[...b.lines,b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Paste one leg per line with the price after @, for example Arsenal v Chelsea - 1x2: Home @ 2.10.')}
async function fanOutTool(){let legs=parseField('fanLegs','fanOut','Legs');if(legs===undefined)return
const r=await api('/api/slip/fan-out',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({title:$('fanTitle').value,bookmaker:$('fanBookmaker').value,code:$('fanCode').value,legs})});
const b=r.body;
$('fanOut').textContent=b.ok?['Pack for '+b.entryCount+' bookmakers, '+b.legCount+' legs at '+b.totalOdds+' total odds.',...b.entries.map(e=>e.bookmaker+': '+e.status+(e.code?' '+e.code:'')),'','Telegram text:',b.texts.telegram,'','WhatsApp text:',b.texts.whatsapp,'','X text:',b.texts.x,'',b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the legs and the source bookmaker name.')}
async function marginTool(){let quotes=parseField('marginQuotes','marginOut','Quotes');if(quotes===undefined)return
const r=await api('/api/research/margin',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({game:$('marginGame').value,market:$('marginMarket').value,quotes})});
const b=r.body;
$('marginOut').textContent=b.ok?[...b.lines,b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Every bookmaker must price the same selections, at a listed bookmaker name.')}
async function bonusTool(){const payload={bonusNaira:Number($('bonusAmount').value),wageringMultiple:Number($('bonusMultiple').value),wageringBase:$('bonusBase').value.trim(),minOdds:Number($('bonusMinOdds').value)};if($('bonusDeposit').value)payload.depositNaira=Number($('bonusDeposit').value);if($('bonusMaxStake').value)payload.maxStakeNaira=Number($('bonusMaxStake').value);if($('bonusExpiry').value)payload.expiryDays=Number($('bonusExpiry').value);if($('bonusMargin').value)payload.marginPct=Number($('bonusMargin').value);const r=await api('/api/bonus/real-value',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(payload)});const b=r.body;$('bonusOut').textContent=b.ok?[...b.lines,b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the bonus, wagering multiple and base, and minimum odds.')}
async function tiltTool(){let recent=$('tiltRecent').value?parseField('tiltRecent','tiltOut','Recent bets'):[];if(recent===undefined)return
const payload={plannedStakeNaira:Number($('tiltPlanned').value),recent};if($('tiltUnit').value)payload.usualUnitNaira=Number($('tiltUnit').value);
const r=await api('/api/guardrail/tilt-check',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(payload)});const b=r.body;$('tiltOut').textContent=b.ok?[...b.lines,b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the planned stake, usual unit and recent bets.')}
async function guardrailTool(){const payload={bankrollNaira:Number($('guardBankroll').value)};if($('guardUnitPct').value)payload.unitPct=Number($('guardUnitPct').value);if($('guardLimitPct').value)payload.dailyLossLimitPct=Number($('guardLimitPct').value);if($('guardTodayLoss').value)payload.todayLossNaira=Number($('guardTodayLoss').value);if($('guardLosingRun').value)payload.losingRun=Number($('guardLosingRun').value);if($('guardPlanned').value)payload.plannedStakeNaira=Number($('guardPlanned').value);
const r=await api('/api/guardrail/bankroll',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(payload)});const b=r.body;$('guardOut').textContent=b.ok?[...b.lines,b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the bankroll and percents.')}
async function ledgerGuardrailTool(){const payload={};if($('ledgerGuardPlanned').value)payload.plannedStakeNaira=Number($('ledgerGuardPlanned').value);
const r=await api('/api/dashboard/guardrails',{method:'POST',headers:authHeaders(),body:JSON.stringify(payload)});const b=r.body;$('ledgerGuardOut').textContent=(b.lines?[...b.lines,b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Sign in, save your limits in dashboard settings, and settle ledger entries first.'))+(b.ok?'\nSuggested stake now: '+b.suggestedStakeNaira+' naira'+(b.stakePaused?'. Stake paused.':'.'):'')}
async function bestPriceTool(){let payload;const pasted=$('bestLegs').value.trim();if(pasted){const legs=parseField('bestLegs','bestPriceOut','Legs, with a source and capturedAt time on every price.');if(legs===undefined)return;payload={legs}}else if(lastSlip&&lastSlip.legs&&lastSlip.legs.length){payload={slip:lastSlip}}else{$('bestPriceOut').textContent='Build a slip above first and it loads here on its own. Pasting legs as JSON stays only as a fallback.';return}if($('bestSourceBook').value.trim())payload.sourceBookmaker=$('bestSourceBook').value.trim();
const r=await api('/api/slip/best-price',{method:'POST',headers:authHeaders(),body:JSON.stringify(payload)});
if(r.status===401){$('bestPriceOut').textContent='Sign in under Account first.';return}
const b=r.body;
if(!b.ok){$('bestPriceOut').textContent='Refused: '+(b.reason||b.error||r.status)+'. Every price needs a bookmaker, odds, source (bundle or conversion) and capturedAt time.';return}
const detail=b.rows.flatMap(row=>row.prices.length?row.prices.map(p=>row.game+' - '+row.selection+': '+p.bookmaker+' '+p.odds+(p.best?' (best price)':'')+', source '+p.source+', captured '+p.capturedAt+(p.stale?', stale':', fresh')):[row.game+' - '+row.selection+': no price in bundle or conversion data, so no best price is shown.']);
$('bestPriceOut').textContent=[...b.lines,'',...detail,'',b.label].join('\n')}
async function personalRecordsTool(){const q=new URLSearchParams();if($('recordsFrom').value)q.set('from',$('recordsFrom').value);if($('recordsTo').value)q.set('to',$('recordsTo').value);
const r=await api('/api/dashboard/personal-records'+(q.toString()?'?'+q.toString():''),{headers:authHeaders()});
if(r.status===401){$('recordsOut').textContent='Sign in under Account first.';return}
const b=r.body;
$('recordsOut').textContent=b.ok?['Self-reported records, from your own ledger entries only. Not verified results.',...b.lines,b.note].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Check the dates.')}
async function popularTool(){let slips=parseField('popularSlips','popularOut','Slips');if(slips===undefined)return
const payload={slips};if($('popularDate').value)payload.date=$('popularDate').value;
const r=await api('/api/slip/popular',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(payload)});
const b=r.body;
$('popularOut').textContent=b.ok?[...b.lines,'',...b.slips.flatMap(s=>[s.rank+'. '+s.sourceBookmaker+' '+s.sourceCode+' conversions:',...s.conversions.map(e=>'  '+e.bookmaker+': '+e.status+(e.code?' '+e.code:''))]),'',b.label].join('\n'):('Refused: '+(b.reason||b.error||r.status)+'. Each slip needs a listed bookmaker, a code, a load count and legs.')}
async function enablePush(){const cfg=await api('/api/push/config');
if(!cfg.body.configured){$('pushOut').textContent=cfg.body.gated;return}
if(!('serviceWorker' in navigator)||!('PushManager' in window)){$('pushOut').textContent='Notifications are not supported in this browser.';return}
const perm=await Notification.requestPermission();
if(perm!=='granted'){$('pushOut').textContent='Notification permission was not granted. You can turn it on later in browser settings.';return}
const reg=await navigator.serviceWorker.ready;
const sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:cfg.body.vapidPublicKey});
const r=await api('/api/push/subscribe',{method:'POST',headers:authHeaders(),body:JSON.stringify({subscription:sub.toJSON()})});
$('pushOut').textContent=r.body.ok?'Board notifications are on for this device.':'Sign in under Account first, then turn notifications on.'}
if('serviceWorker' in navigator){navigator.serviceWorker.register('/service-worker.js').catch(()=>{})}
loadOnboarding();loadHelp();
// CSP: no inline handlers. Buttons carry data-action and this one
// delegated listener dispatches to the same functions by name.
// Clerk sign-in, headless: our own buttons, ClerkJS loaded only when
// the server says Clerk is configured. Strategies are Google, Apple,
// Facebook, X, phone code and username only. Password and email code
// factors are refused here even if a dashboard switch is wrong. The
// Clerk session token is posted to /api/auth/clerk-session with the
// 18 or older declaration; the app token it returns is stored as
// goatToken, the same slot every other route already reads.
let clerkCfg=null,clerkReady=false,clerkFlow=null;
const clerkOut=m=>{$('clerkOut').textContent=m};
const clerkButtons=on=>document.querySelectorAll('[data-action^="clerk"]').forEach(b=>{b.disabled=!on});
function clerkDeclared(){return $('clerkLegal').checked||sessionStorage.getItem('goatClerkAge18')===(clerkCfg&&clerkCfg.legalVersion)}
function clerkRequireDeclaration(){if(clerkDeclared()){sessionStorage.setItem('goatClerkAge18',clerkCfg.legalVersion);return true}
setFieldError('clerkLegal','Tick the 18 or older box first. Nothing was sent.');clerkOut('Tick the 18 or older box first. Nothing was sent.');return false}
const clerkErr=e=>{const m=e&&e.errors&&e.errors[0]&&(e.errors[0].longMessage||e.errors[0].message);clerkOut(m||'Clerk sign-in did not complete. Nothing was charged and no account was changed. Try again.')};
async function clerkExchange(){if(!window.Clerk||!Clerk.session)return false;
const sessionToken=await Clerk.session.getToken();
if(!sessionToken){clerkOut('Clerk session had no token. Sign in again.');return false}
const body=clerkDeclared()?{ageDeclared18:true,legalVersion:clerkCfg.legalVersion}:{};
const r=await api('/api/auth/clerk-session',{method:'POST',headers:{'content-type':'application/json',authorization:'Bearer '+sessionToken},body:JSON.stringify(body)});
if(r.body.token){token=r.body.token;localStorage.setItem('goatToken',token);sessionStorage.removeItem('goatClerkAge18');
clerkOut('Signed in with Clerk.'+(r.body.provisioned?' Your Free Trial has started. Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears. No chat.':'')+' Plan: '+(r.body.entitlement?r.body.entitlement.tier:'Free Trial')+'.');me();return true}
if(r.body.reason==='age_declaration_required'||r.body.reason==='legal_version_outdated'){
clerkOut('One step left: tick the 18 or older box, then tap Complete sign-in.');return false}
clerkOut('Sign-in was refused: '+(r.body.reason||r.status)+'. No app session was stored.');return false}
async function initClerk(){try{const r=await api('/api/auth/clerk-config');clerkCfg=r.body}catch(e){clerkOut('Clerk sign-in setup could not be checked. Buttons stay off.');return}
if(!clerkCfg.configured){clerkButtons(false);
clerkOut('Clerk sign-in is not configured on this server yet. Missing env names: '+clerkCfg.missing.join(', ')+'. The local beta test account below still works on localhost.');return}
const script=document.createElement('script');
script.src='https://'+clerkCfg.frontendApi+'/npm/@clerk/clerk-js@5/dist/clerk.browser.js';
script.dataset.clerkPublishableKey=clerkCfg.publishableKey;
script.onload=async()=>{try{await Clerk.load({});
if(location.search.includes('__clerk'))await Clerk.handleRedirectCallback({afterSignInUrl:'/#account',afterSignUpUrl:'/#account'});
clerkReady=true;clerkButtons(true);
if(Clerk.session){if(clerkDeclared()||localStorage.getItem('goatToken'))await clerkExchange();
else clerkOut('Clerk session found. Tick the 18 or older box, then tap Complete sign-in.')}
else clerkOut('Choose Google, Apple, Facebook, X, phone or username. Password and email codes are off.')}
catch(e){clerkButtons(false);clerkErr(e)}};
script.onerror=()=>{clerkButtons(false);clerkOut('Clerk sign-in script did not load. Buttons stay off. Check the connection and reload.')};
document.head.appendChild(script)}
async function clerkOAuth(strategy){if(!clerkReady||!clerkRequireDeclaration())return;
if(!clerkCfg.strategies.includes(strategy)){clerkOut('That sign-in way is off here.');return}
try{await Clerk.client.signIn.authenticateWithRedirect({strategy,redirectUrl:location.origin+'/',redirectUrlComplete:location.origin+'/#account'})}
catch(e){clerkErr(e)}}
async function clerkPhoneStart(){if(!clerkReady||!clerkRequireDeclaration())return;
const phone=$('clerkPhone').value.trim(),username=$('clerkUsername').value.trim();
const identifier=phone||username;
if(!identifier){setFieldError('clerkPhone','Enter your phone number with country code, or your username in the box below.');clerkOut('Enter your phone number, or your username.');return}
try{const signIn=await Clerk.client.signIn.create({identifier});
const factor=(signIn.supportedFirstFactors||[]).find(f=>f.strategy==='phone_code');
if(!factor){clerkOut('That account has no phone code sign-in. Password and email codes are off here. Use Google, Apple, Facebook, X, or the phone number on the account.');return}
await signIn.prepareFirstFactor({strategy:'phone_code',phoneNumberId:factor.phoneNumberId});
clerkFlow='sign-in';clerkOut('Code texted. Enter it and tap Verify code.')}
catch(e){const code=e&&e.errors&&e.errors[0]&&e.errors[0].code;
if(code!=='form_identifier_not_found'||!phone){clerkErr(e);return}
try{const signUp=await Clerk.client.signUp.create(username?{phoneNumber:phone,username}:{phoneNumber:phone});
await signUp.preparePhoneNumberVerification({strategy:'phone_code'});
clerkFlow='sign-up';clerkOut('New account. Code texted to your phone. Enter it and tap Verify code.')}
catch(e2){clerkErr(e2)}}}
async function clerkCodeVerify(){if(!clerkReady||!clerkFlow){clerkOut('Tap Text me a code first.');return}
const code=$('clerkCode').value.trim();if(!code){setFieldError('clerkCode','Enter the code from the text message.');clerkOut('Enter the code from the text message.');return}
try{let attempt;
if(clerkFlow==='sign-in')attempt=await Clerk.client.signIn.attemptFirstFactor({strategy:'phone_code',code});
else attempt=await Clerk.client.signUp.attemptPhoneNumberVerification({code});
if(attempt.status!=='complete'||!attempt.createdSessionId){clerkOut('Sign-in is not complete yet: '+attempt.status+'. No app session was stored.');return}
await Clerk.setActive({session:attempt.createdSessionId});clerkFlow=null;await clerkExchange()}
catch(e){clerkErr(e)}}
async function clerkComplete(){if(!clerkReady)return;if(!clerkRequireDeclaration())return;await clerkExchange()}
async function clerkSignOut(){lastSlip=null;if(clerkReady&&window.Clerk)await Clerk.signOut();
token='';localStorage.removeItem('goatToken');sessionStorage.removeItem('goatClerkAge18');
clerkOut('Signed out. The app session on this device was cleared.')}
const ACTIONS={clerkOAuth,clerkPhoneStart,clerkCodeVerify,clerkComplete,clerkSignOut,addBankroll,buildStrategy,buildTicket,checkout,compareOddsTool,dashAction,deleteAccount,deleteConversations,earn,enablePush,exportConversations,exportData,fanOutTool,findFixture,guestConvert,importPaste,loadBankroll,loadBoard,loadCodes,loadDailyBoard,loadDashboard,loadOnboarding,loadRewards,loadSupportThreads,login,makeShareCard,marginTool,bonusTool,tiltTool,guardrailTool,ledgerGuardrailTool,bestPriceTool,personalRecordsTool,me,mergeSlipTool,photoTextTool,popularTool,register,reportProblem,saveSettings,sendChat,splitSlipTool,submitChallenge,submitCode,tgStart,tgUnlink,viewSlipTool};
document.addEventListener('click',async e=>{const b=e.target.closest('[data-action]');if(!b)return;const a=b.dataset.action;if(a==='go-account'){location.hash='#account';return}
if(b.dataset.hold&&!b.dataset.holdDone){e.preventDefault();return}
const f=ACTIONS[a];if(!f)return;
if(['guestConvert','sendChat','loadDailyBoard'].includes(a)){if(b.disabled)return;const old=b.textContent;b.disabled=true;b.classList.add('busy');b.setAttribute('aria-busy','true');
if(a==='loadDailyBoard'){$('featured12').innerHTML='<p role="status">Loading featured 12.</p>';$('boardSlips').setAttribute('aria-busy','true');$('boardSlips').innerHTML='<div class="skeleton" aria-hidden="true"><i></i><i></i></div><p role="status">Loading today board.</p>'}
if(a==='sendChat'){$('chatOut').setAttribute('aria-busy','true');$('chatOut').textContent='Working on your answer...'}
try{await f(b.dataset.arg)}catch(err){const out=a==='sendChat'?$('chatOut'):a==='guestConvert'?$('guestOut'):$('dailyBoardOut');if(out)out.textContent='Something failed. Nothing was charged. Try again.'}
finally{b.disabled=false;b.classList.remove('busy');b.removeAttribute('aria-busy');b.textContent=old;$('boardSlips')?.removeAttribute('aria-busy');$('chatOut')?.removeAttribute('aria-busy')}return}
f(b.dataset.arg)});
// Hold to confirm: pointer hold fills, release cancels, keyboard Enter arms then confirm dialog in handler or here.
document.querySelectorAll('[data-hold]').forEach(b=>{let t0=0,raf=0;const reset=()=>{cancelAnimationFrame(raf);b.style.setProperty('--hold',0);delete b.dataset.holdDone};
b.addEventListener('pointerdown',e=>{t0=performance.now();const step=t=>{const k=Math.min(1,(t-t0)/Number(b.dataset.hold));b.style.setProperty('--hold',k);if(k<1)raf=requestAnimationFrame(step);else{b.dataset.holdDone='1';b.click();setTimeout(reset,300)}};raf=requestAnimationFrame(step)});
['pointerup','pointerleave','pointercancel'].forEach(ev=>b.addEventListener(ev,()=>{if(!b.dataset.holdDone)reset()}));
b.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();if(confirm('Confirm: '+b.textContent.trim()+'? This cannot be undone from this screen. Cancel keeps your account as it is.')){b.dataset.holdDone='1';b.click();setTimeout(reset,300)}}})});
initClerk();
// Microsoft Clarity injection point. Consent is checked first, masking
// is stamped second, and the tag loads last, only when configured.
(async()=>{try{
if(localStorage.getItem('goatAnalyticsConsent')!=='granted')return;
const r=await fetch('/api/analytics/clarity-config');const c=await r.json();
if(!c.enabled||!/^[A-Za-z0-9]{6,20}$/.test(c.projectId||''))return;
const selectors=["[data-clarity-mask]","input[type=\"password\"]","[data-personal-data]","[data-slip-code]","[data-copy]","[data-account-field]","input[type=\"email\"]","input[type=\"tel\"]","[data-payment-field]","input[autocomplete^=\"cc-\"]"];
const mask=()=>selectors.forEach((s)=>document.querySelectorAll(s).forEach((el)=>el.setAttribute('data-clarity-mask','true')));
mask();new MutationObserver(mask).observe(document.body,{childList:true,subtree:true});
window.clarity=window.clarity||function(){(window.clarity.q=window.clarity.q||[]).push(arguments)};
window.clarity('consentv2',{ad_Storage:'denied',analytics_Storage:'granted'});
const t=document.createElement('script');t.async=1;
t.src='https://www.clarity.ms/tag/'+c.projectId;
document.head.appendChild(t);
}catch{}})();
