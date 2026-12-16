// Q89 WCAG 2.2 AA merge gate (static checks; axe in browser CI plugs into same verdict shape).
import {TOKENS,contrast} from "./tokens.mjs";
export function auditHtml(html){
  const v=[];
  for(const m of html.matchAll(/<img\b(?![^>]*\balt=)[^>]*>/gi)) v.push({severity:"serious",rule:"img-alt",detail:m[0].slice(0,60)});
  for(const m of html.matchAll(/<button\b[^>]*>\s*<\/button>/gi)) v.push({severity:"critical",rule:"button-name",detail:"empty button"});
  if(/<html(?![^>]*\blang=)/i.test(html)) v.push({severity:"serious",rule:"html-lang",detail:"missing lang"});
  if(!/skip/i.test(html)&&/<nav/i.test(html)) v.push({severity:"serious",rule:"skip-link",detail:"nav without skip link"});
  if(/outline\s*:\s*none/i.test(html)&&!/focus-visible/i.test(html)) v.push({severity:"serious",rule:"focus-visible",detail:"outline removed, no focus style"});
  return v;
}
export function auditTokens(t=TOKENS){
  const v=[];const pairs=[["text","bg"],["muted","bg"],["onAccent","accent"],["text","surface"]];
  for(const[f,b]of pairs){const r=contrast(t.color[f],t.color[b]);if(r<4.5)v.push({severity:"serious",rule:"contrast",detail:f+" on "+b+" "+r.toFixed(2)});}
  if(t.touch.min<44)v.push({severity:"serious",rule:"target-size",detail:"touch min under 44px"});
  return v;
}
export function gate(violations){const bad=violations.filter(x=>["critical","serious"].includes(x.severity));
  return {pass:bad.length===0,blocking:bad};}
