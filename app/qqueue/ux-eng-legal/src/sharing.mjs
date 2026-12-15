// Q95 privacy-safe sharing. Allowlist only, account data can never leak into a card.
const ALLOW=["slipTitle","legs","combinedOdds","issuedAt","disclaimer"];
export function shareCard(input){
  const card={};for(const k of ALLOW)if(input[k]!==undefined)card[k]=input[k];
  card.disclaimer=card.disclaimer??"Analysis only. No result is promised. 18+.";
  card.legs=(card.legs??[]).map(l=>({fixture:l.fixture,market:l.market,odds:l.odds}));
  return card;
}
export function assertNoAccountData(card){const s=JSON.stringify(card).toLowerCase();
  for(const bad of["email","userid","phone","balance","password","token"])if(s.includes(bad))throw new Error("account data in share card: "+bad);
  return true;}
