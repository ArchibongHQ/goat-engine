// Q46: safe rendering of model and user text. Escape first, then a tiny
// allowlist of markdown. Raw HTML never passes through.
export function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
export function sanitizeUrl(url) {
  try {
    const u = new URL(String(url));
    return u.protocol === "https:" ? u.toString() : null;
  } catch { return null; }
}
export function renderSafeMarkdown(text) {
  let html = escapeHtml(text);
  // Links: [label](url) only when the url is https. Escaping already ran,
  // so quotes in the url cannot break out of the attribute.
  html = html.replace(/\[([^\]]{1,120})\]\((https:\/\/[^\s)]+)\)/g, (m, label, url) => {
    const safe = sanitizeUrl(url.replace(/&amp;/g, "&"));
    return safe ? `<a href="${escapeHtml(safe)}" rel="noopener noreferrer nofollow" target="_blank">${label}</a>` : label;
  });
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
