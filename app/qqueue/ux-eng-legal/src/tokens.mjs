// Q88 design tokens. CSS variables now, DTCG JSON kept canonical for later pipeline.
export const TOKENS={
 color:{bg:"#0b1220",surface:"#131c2e",text:"#f4f7fb",muted:"#b9c4d6",accent:"#f5c542",onAccent:"#1a1400",danger:"#ff8a80",ok:"#7ee2a8"},
 space:{xs:4,sm:8,md:16,lg:24,xl:40},radius:{sm:8,md:14,lg:20},
 touch:{min:44},font:{body:"system-ui, sans-serif",mono:"ui-monospace, monospace"}};
export function cssVariables(t=TOKENS){
  const lines=[":root{--touch-min:"+t.touch.min+"px;"];
  for(const[k,v]of Object.entries(t.color)) lines.push("--color-"+k+":"+v+";");
  for(const[k,v]of Object.entries(t.space)) lines.push("--space-"+k+":"+v+"px;");
  for(const[k,v]of Object.entries(t.radius)) lines.push("--radius-"+k+":"+v+"px;");
  lines.push("}");return lines.join("\n");
}
function lum(hex){const c=hex.slice(1).match(/../g).map(h=>parseInt(h,16)/255).map(v=>v<=0.03928?v/12.92:((v+0.055)/1.055)**2.4);
  return 0.2126*c[0]+0.7152*c[1]+0.0722*c[2];}
export function contrast(a,b){const[x,y]=[lum(a),lum(b)].sort((m,n)=>n-m);return (x+0.05)/(y+0.05);}
