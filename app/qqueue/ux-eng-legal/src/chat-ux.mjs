// Q87 chat UX rules. No optimistic UI on quota or money actions.
export const TOOL_STATES=["queued","running","needs-confirmation","done","failed","cancelled"];
const NEXT={queued:["running","cancelled"],running:["needs-confirmation","done","failed","cancelled"],
 "needs-confirmation":["running","cancelled"],done:[],failed:["queued"],cancelled:[]};
export function toolTransition(from,to){if(!NEXT[from]?.includes(to)) throw new Error("bad tool transition "+from+" to "+to);return to;}
export function actionPolicy(kind){
  if(["quota-spend","payment","conversion"].includes(kind)) return {optimistic:false,confirm:true,costPreview:true};
  return {optimistic:true,confirm:false,costPreview:false};
}
export function banner({chatDegraded,quotaExhausted,boardCurrent}){
  if(quotaExhausted) return {kind:"quota",message:"Chat quota used for today. Your codes below still work."};
  if(chatDegraded) return {kind:"degraded",message:(boardCurrent?"Analysis is current. ":"")+"Chat is degraded. Codes below still work."};
  return null;
}
export const QUICK_CHIPS=["Explain today top pick","Why this market?","What does confidence mean?","Show my pass status"];
export function costPreview(estimatedUnits,threshold=5){return {show:estimatedUnits>=threshold,message:"This uses about "+estimatedUnits+" research units. Continue?"};}
