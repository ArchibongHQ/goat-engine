// Q91 brand kit. Name is Defter (rebrand decided 16 Dec 2026).
// Logo pack v1.2: black, sky blue #2E96FF, white. See docs/brand/BRAND-KIT.md.
export const BRAND = Object.freeze({
  name: "Defter",
  wordmark: "defter.",
  taglineShort: "Honest football analysis, every fixture.",
  taglineLong: "Analyze. Convert. Book. Minus the stress.",
  voice: "Plain, calm, numeric. Say what is known, what is not, and what it costs.",
  colours: Object.freeze({ black: "#000000", skyBlue: "#2E96FF", white: "#FFFFFF", descriptorGrey: "#5B6B7A" }),
  assets: Object.freeze({
    faviconSvg: "app/web-home/favicon.svg",
    ogImageSvg: "app/web-home/og.svg",
    logoPack: "your_files/defter-logo/final (v1.2, outside repo)",
  }),
  bot: Object.freeze({
    displayName: "Defter",
    description: "Daily football analysis and slip code conversion. No pick is a guaranteed win. 18+.",
    commands: Object.freeze(["/today", "/convert", "/help", "/support"]),
    avatar: "decisive D app icon, black ground, sky blue dot",
  }),
  neverSay: Object.freeze([
    "guaranteed", "sure odds", "banker", "fixed match", "risk free",
    "100% win", "cannot lose", "guaranteed win", "sure win", "free money",
    "profit guaranteed", "no risk", "insider tip", "vip tip",
  ]),
});
export function scanCopy(text) {
  const t = String(text).toLowerCase();
  return BRAND.neverSay.filter((p) => t.includes(p));
}
export function assertCleanCopy(text) {
  const hits = scanCopy(text);
  if (hits.length) throw new Error("never-say phrase: " + hits.join(", "));
  return true;
}
