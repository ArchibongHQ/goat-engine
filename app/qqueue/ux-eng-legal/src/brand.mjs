// Q91 brand kit placeholder. Name and logo gated on rebrand decision.
export const BRAND={name:"GOAT AI (placeholder, rebrand pending)",taglineShort:"Honest football analysis, every fixture.",
 voice:"Plain, calm, numeric. Say what is known, what is not, and what it costs.",
 neverSay:["guaranteed","sure odds","banker","fixed match","risk free","100% win","cannot lose"]};
export function scanCopy(text){const t=text.toLowerCase();return BRAND.neverSay.filter(p=>t.includes(p));}
export function assertCleanCopy(text){const hits=scanCopy(text);if(hits.length)throw new Error("never-say phrase: "+hits.join(", "));return true;}
