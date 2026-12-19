// Q90 i18n basics. ASCII IDs inside, diacritic display names outside, NFC everywhere.
export const TIERS={free_trial:"Free Trial",jjc:"JJC",obong_owo:"Ọbọñg Owo",odogwu:"Òdógwú"};
export const GLYPH_TEST="ọ ñ ò ó Ọ Ñ Ò Ó";
export function assertAsciiId(id){if(!/^[a-z0-9_-]+$/.test(id))throw new Error("tier id must be ASCII: "+id);return id;}
export function nfc(s){return String(s).normalize("NFC");}
export const fmtNGN=new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN",maximumFractionDigits:0});
export const fmtLagos=new Intl.DateTimeFormat("en-NG",{timeZone:"Africa/Lagos",dateStyle:"medium",timeStyle:"short"});
export const ROADMAP="English UI at launch. Pidgin is chat comprehension, not UI translation. Yoruba, Hausa, Igbo and French are roadmap, not promises.";
