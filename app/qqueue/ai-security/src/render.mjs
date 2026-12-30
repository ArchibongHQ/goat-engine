// Q46: safe rendering of model and user text. Escape first, then a tiny
// allowlist of markdown. Raw HTML never passes through.
export function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// Q46 policy, one rule everywhere: model output never mints a live link
// to an arbitrary host. External links keep their label only, unless the
// host is on the caller allowlist (own domains). Relative own-site links
// stay live. This matches chat-agent renderSafe and the liveproof
// sanitizer; the three renderers no longer diverge.
export function sanitizeUrl(url, allowedHosts = []) {
  try {
    const u = new URL(String(url));
    if (u.protocol !== "https:") return null;
    return allowedHosts.includes(u.hostname) ? u.toString() : null;
  } catch { return null; }
}
export function renderSafeMarkdown(text, { allowedHosts = [] } = {}) {
  let html = escapeHtml(text);
  // Links: [label](url) live only for allowlisted https hosts or own-site
  // relative paths. Escaping already ran, so quotes cannot break out.
  html = html.replace(/\[([^\]]{1,120})\]\((https:\/\/[^\s)]+)\)/g, (m, label, url) => {
    const safe = sanitizeUrl(url.replace(/&amp;/g, "&"), allowedHosts);
    return safe ? `<a href="${escapeHtml(safe)}" rel="noopener noreferrer nofollow" target="_blank">${label}</a>` : label;
  });
  // Browsers treat a backslash like a slash in addresses, so a
  // slash-backslash target resolves protocol-relative to an
  // outside host. Refuse any relative target with a backslash.
  html = html.replace(/\[([^\]]{1,120})\]\((\/[^\s)]*)\)/g, (m, label, url) =>
    url.startsWith("//") || url.includes("\\") ? label : `<a href="${url}">${label}</a>`);
  // Any remaining markdown link is non-https: keep the label, drop the target.
  html = html.replace(/\[([^\]]{1,120})\]\([^\s)]+\)/g, "$1");
  html = html.replace(/\*\*([^*]{1,200})\*\*/g, "<strong>$1</strong>");
  html = html.replace(/(^|\n)- ([^\n]+)/g, "$1<li>$2</li>");
  html = html.replace(/\n{2,}/g, "</p><p>").replace(/\n/g, "<br>");
  return `<p>${html}</p>`;
}
export function stripControlChars(s) {
  return String(s ?? "").replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "");
}
