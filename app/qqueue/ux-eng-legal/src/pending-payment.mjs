// Q85 pending payment. Late webhook is never an error state.
export function pendingState({startedAt,now,entitled,reference}){
  if(entitled) return {state:"confirmed",message:"Payment confirmed. Your pass is active.",pollMs:0};
  const waited=now-startedAt;
  if(waited<120000) return {state:"confirming",message:"Confirming your payment. Do not pay again.",pollMs:Math.min(15000,3000+waited/10),reference};
  return {state:"waiting",message:"Still confirming. We will message you when it lands. Do not pay again.",pollMs:30000,reference,
    support:"Quote reference "+reference+" if you contact support."};
}
export function onLateWebhook(current){return current.state==="confirmed"?current:{...current,state:"confirmed",message:"Payment confirmed. Your pass is active.",pollMs:0};}
