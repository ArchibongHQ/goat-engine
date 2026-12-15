// Q98 odds-movement alerts: roadmap Premium, not promised, no date.
export const ODDS_ALERTS={status:"roadmap",promised:false,date:null,tier:"premium-later",
 gate:"Only after conversion is stable and alert accuracy is measured in shadow."};
export function movementAlert({from,to,thresholdPct=8}){
  if(!from||!to)return null;const pct=Math.abs(to-from)/from*100;
  return pct>=thresholdPct?{pct:Math.round(pct*10)/10,message:"Odds moved "+pct.toFixed(1)+"%. Check live odds before use."}:null;
}
