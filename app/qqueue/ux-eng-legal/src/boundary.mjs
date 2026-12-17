// Q97 one implementation enforced by tooling: web and bot never touch DB or provider SDKs.
const FORBIDDEN=[/from\s+["'][^"']*(db|database|postgres|neon)/i,/from\s+["'][^"']*(paystack|bachs|stripe)/i,/import\s*\(\s*["'][^"']*(db|database|postgres|neon|paystack|bachs|stripe)/i,/require\(["'][^"']*(db|paystack)/i];
export function checkSource(path,source){
  if(!/(web|bot|public-app|admin-ui)/.test(path))return [];
  return FORBIDDEN.filter(r=>r.test(source)).map(r=>({path,rule:"boundary",detail:"direct DB or provider import: "+r}));
}
export const RULE="Shared package owns entitlement, quota and policy. CI fails on boundary violations.";
