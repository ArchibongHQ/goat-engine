// Q96 Telegram parity including failure behaviour.
import {STATES} from "./states.mjs";
export const COMMANDS=["/today","/codes","/pass","/convert","/help","/support"];
export function telegramCopy(stateKey){const s=STATES[stateKey];if(!s)throw new Error("unknown state "+stateKey);
  return s.title+"\n"+s.next+"\nOpen web app for full detail.";}
export function deliveryPlan(user){
  if(user.telegramBlocked)return {channel:"email",reason:"Bot blocked by user. Marked unreachable on Telegram.",markUnreachable:true};
  if(user.telegramLinked)return {channel:"telegram",reason:"Linked account."};
  return {channel:"web-push",reason:"Telegram not linked yet. Prompt after first value, not before."};
}
export const RULES_CHECK="Check Telegram gambling-related bot rules with counsel before public launch. Deep links carry no account secrets.";
