// Placeholder fixtures only. Labelled sample data, not real users, money or results.
export const PLACEHOLDER=true;
export const overview={users:128,activePasses:74,pendingPayments:3,boardRunsToday:2,openSupport:5,
 health:[["Board feed","ok"],["Payments webhook","ok"],["Chat","degraded"],["Telegram","ok"]],
 dora:{deploys:14,days:7,changeFailureRate:0.1,meanRestoreH:2,escaped:1}};
export const users=[
 {id:"u-sample-1",name:"Sample User A",tier:"odogwu",passEnds:"2026-12-22",status:"active"},
 {id:"u-sample-2",name:"Sample User B",tier:"jjc",passEnds:"2026-12-16",status:"active"},
 {id:"u-sample-3",name:"Sample User C",tier:"free_trial",passEnds:"2026-12-16",status:"trial"}];
export const payments=[
 {ref:"PAY-SAMPLE-1",user:"u-sample-1",plan:"odogwu 7d",amountNGN:3499,state:"confirmed"},
 {ref:"PAY-SAMPLE-2",user:"u-sample-2",plan:"jjc 1d",amountNGN:200,state:"pending"},
 {ref:"PAY-SAMPLE-3",user:"u-sample-3",plan:"obong_owo 7d",amountNGN:1899,state:"failed"}];
export const boardRuns=[
 {id:"run-sample-1",slot:"morning",fixtures:412,state:"delivered",withheld:0},
 {id:"run-sample-2",slot:"final",fixtures:388,state:"running",withheld:0}];
export const moderation=[
 {id:"mod-1",kind:"code-hub report",detail:"Sample reported code, check bookmaker label",state:"open"},
 {id:"mod-2",kind:"chat flag",detail:"Sample off-topic refusal reviewed",state:"open"}];
export const support=[
 {id:"sup-1",ref:"REF-SAMPLE-1",topic:"Payment pending",state:"open",slaH:4},
 {id:"sup-2",ref:"REF-SAMPLE-2",topic:"Code expired",state:"waiting-user",slaH:24}];
export const costs=[
 {vendor:"AI models (placeholder)",monthNGN:0,note:"Free tier until launch gates"},
 {vendor:"Hosting (placeholder)",monthNGN:0,note:"Local only, nothing hosted"},
 {vendor:"Email (placeholder)",monthNGN:0,note:"No sends from local beta"}];
export const killSwitches=[
 {key:"payments",label:"Payments",tripped:false},{key:"chat",label:"Chat",tripped:false},
 {key:"conversion",label:"Conversion",tripped:false},{key:"board-delivery",label:"Board delivery",tripped:false}];
export const vendors=[
 {name:"Clerk (placeholder)",purpose:"Auth",data:"Account",region:"TBC at contract",state:"local-placeholder"},
 {name:"Neon (placeholder)",purpose:"Database",data:"Passes and quotas",region:"TBC at contract",state:"local-placeholder"},
 {name:"Paystack and Bachs (placeholder)",purpose:"Hosted checkout",data:"Payment refs",region:"Nigeria",state:"local-placeholder"},
 {name:"Gemini (placeholder)",purpose:"Chat answers",data:"Chat text, no payment data",region:"TBC at contract",state:"local-placeholder"}];
export const flags=[
 {key:"conversion-v2",owner:"ops",expiresAt:"2027-01-31",cohortPct:10,on:true},
 {key:"odds-alerts-shadow",owner:"ops",expiresAt:"2027-02-28",cohortPct:0,on:false}];
export const auditLog=[{at:"local",actor:"system",action:"Admin UI opened with placeholder data",reason:"beta review"}];
