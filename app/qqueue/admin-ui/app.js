import * as D from "./data.mjs";
export const SCREENS=["overview","users","payments","board-runs","moderation","support","costs","kill-switches","audit","vendors","flags"];
const state={killSwitches:structuredClone(D.killSwitches),flags:structuredClone(D.flags),
 moderation:structuredClone(D.moderation),audit:structuredClone(D.auditLog),query:""};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const table=(heads,rows)=>"<table><thead><tr>"+heads.map(h=>"<th>"+esc(h)+"</th>").join("")+"</tr></thead><tbody>"+
 rows.map(r=>"<tr>"+r.map(c=>"<td>"+c+"</td>").join("")+"</tr>").join("")+"</tbody></table>";
function audit(action,reason){state.audit.unshift({at:new Date().toISOString(),actor:"local-admin",action,reason});}
export function toggleKill(key,reason){
 if(!reason)throw new Error("reason required");
 const k=state.killSwitches.find(x=>x.key===key);k.tripped=!k.tripped;
 audit("Kill switch "+key+" "+(k.tripped?"tripped":"cleared"),reason);return k;}
export function toggleFlag(key,reason){
 if(!reason)throw new Error("reason required");
 const f=state.flags.find(x=>x.key===key);f.on=!f.on;audit("Flag "+key+" "+(f.on?"on":"off"),reason);return f;}
export function resolveModeration(id,reason="reviewed locally"){
 const m=state.moderation.find(x=>x.id===id);m.state="resolved";audit("Moderation "+id+" resolved",reason);return m;}
export function render(screen){
 const o=D.overview;
 switch(screen){
 case "overview":return "<h2>Overview</h2><div class='cards'>"+
  [["Sample users",o.users],["Active passes (sample)",o.activePasses],["Pending payments",o.pendingPayments],
   ["Board runs today",o.boardRunsToday],["Open support",o.openSupport]].map(([k,v])=>
   "<div class='card'><span>"+k+"</span><b>"+v+"</b></div>").join("")+"</div><h3>Health</h3>"+
  table(["Service","State"],o.health.map(([a,b])=>[esc(a),"<span class='"+(b==="ok"?"ok":"tripped")+"'>"+esc(b)+"</span>"]))+
  "<p>DORA-lite (placeholder): change failure rate "+o.dora.changeFailureRate+", mean restore "+o.dora.meanRestoreH+"h, escaped defects "+o.dora.escaped+".</p>";
 case "users":return "<h2>Users</h2><label>Search sample users<input id='q' type='search' value='"+esc(state.query)+"'></label>"+
  table(["ID","Name","Tier","Pass ends","Status"],D.users.filter(u=>JSON.stringify(u).toLowerCase().includes(state.query.toLowerCase()))
   .map(u=>[esc(u.id),esc(u.name),esc(u.tier),esc(u.passEnds),esc(u.status)]));
 case "payments":return "<h2>Payments</h2><p>Pending means confirming with the provider. Never tell a user to pay again.</p>"+
  table(["Reference","User","Plan","Amount NGN","State"],D.payments.map(p=>[esc(p.ref),esc(p.user),esc(p.plan),p.amountNGN,esc(p.state)]));
 case "board-runs":return "<h2>Board runs</h2>"+table(["Run","Slot","Fixtures","State","Withheld"],
  D.boardRuns.map(r=>[esc(r.id),esc(r.slot),r.fixtures,esc(r.state),r.withheld]));
 case "moderation":return "<h2>Moderation</h2>"+table(["ID","Kind","Detail","State","Action"],
  state.moderation.map(m=>[esc(m.id),esc(m.kind),esc(m.detail),esc(m.state),
   m.state==="open"?"<button data-mod='"+esc(m.id)+"'>Resolve</button>":"done"]));
 case "support":return "<h2>Support</h2>"+table(["ID","Reference","Topic","State","SLA hours"],
  D.support.map(s=>[esc(s.id),esc(s.ref),esc(s.topic),esc(s.state),s.slaH]));
 case "costs":return "<h2>Costs</h2><p>Zero spend until launch gates. Placeholder rows only.</p>"+
  table(["Vendor","This month NGN","Note"],D.costs.map(c=>[esc(c.vendor),c.monthNGN,esc(c.note)]));
 case "kill-switches":return "<h2>Kill switches</h2><p>Reason required. Local state only.</p>"+
  table(["Switch","State","Action"],state.killSwitches.map(k=>[esc(k.label),
   "<span class='"+(k.tripped?"tripped":"ok")+"'>"+(k.tripped?"TRIPPED":"clear")+"</span>",
   "<button data-kill='"+esc(k.key)+"'>"+(k.tripped?"Clear":"Trip")+"</button>"]));
 case "audit":return "<h2>Audit log</h2>"+table(["When","Actor","Action","Reason"],
  state.audit.map(a=>[esc(a.at),esc(a.actor),esc(a.action),esc(a.reason)]));
 case "vendors":return "<h2>Vendors and subprocessors</h2>"+table(["Vendor","Purpose","Data","Region","State"],
  D.vendors.map(v=>[esc(v.name),esc(v.purpose),esc(v.data),esc(v.region),esc(v.state)]));
 case "flags":return "<h2>Feature flags</h2><p>Owner and expiry on every flag. Expired flags fail closed.</p>"+
  table(["Flag","Owner","Expires","Cohort %","On","Action"],state.flags.map(f=>[esc(f.key),esc(f.owner),esc(f.expiresAt),f.cohortPct,
   f.on?"yes":"no","<button data-flag='"+esc(f.key)+"'>Toggle</button>"]));
 default:return "<h2>Not found</h2><p>Pick a screen from the navigation.</p>";}}
if(typeof document!=="undefined"){
 const nav=document.getElementById("nav"),main=document.getElementById("screen");
 const label=s=>s.replace(/-/g," ").replace(/\b\w/g,c=>c.toUpperCase());
 function draw(){const screen=(location.hash.replace("#/","")||"overview");
  nav.innerHTML=SCREENS.map(s=>"<a href='#/"+s+"'"+(s===screen?" aria-current='page'":"")+">"+label(s)+"</a>").join("");
  main.innerHTML=render(screen);
  main.querySelectorAll("[data-kill]").forEach(b=>b.onclick=()=>{const r=prompt("Reason (required)");if(r){toggleKill(b.dataset.kill,r);draw();}});
  main.querySelectorAll("[data-flag]").forEach(b=>b.onclick=()=>{const r=prompt("Reason (required)");if(r){toggleFlag(b.dataset.flag,r);draw();}});
  main.querySelectorAll("[data-mod]").forEach(b=>b.onclick=()=>{resolveModeration(b.dataset.mod);draw();});
  const q=document.getElementById("q");if(q)q.oninput=()=>{state.query=q.value;draw();document.getElementById("q").focus();};}
 addEventListener("hashchange",draw);draw();}
