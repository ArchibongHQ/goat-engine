// View-only serving for paid dashboard reports (Peter, 18 Dec 2026).
//
// Reports are shown inside the paid user dashboard only. There is no
// download route, no download button and no attachment response.
// These guards remove the easy print, save and right-click paths.
// Honest limit: a browser cannot stop screenshots, photos of the
// screen, or a determined user copying what they can see. Server-side
// entitlement is the real gate. This layer only raises the effort.

export const VIEW_ONLY_HEADERS = Object.freeze({
  'content-type': 'text/html; charset=utf-8',
  'content-disposition': 'inline',
  'cache-control': 'private, no-store',
  'x-content-type-options': 'nosniff',
  'referrer-policy': 'no-referrer',
  'x-frame-options': 'SAMEORIGIN',
});

export const VIEW_ONLY_GUARD = `<style data-goat-view-only>
@media print { body { display: none !important; } }
</style>
<script data-goat-view-only>
(function () {
  document.addEventListener('contextmenu', function (e) { e.preventDefault(); });
  document.addEventListener('dragstart', function (e) { e.preventDefault(); });
  document.addEventListener('keydown', function (e) {
    var k = (e.key || '').toLowerCase();
    if ((e.ctrlKey || e.metaKey) && (k === 'p' || k === 's')) e.preventDefault();
  });
  window.addEventListener('beforeprint', function () {
    document.body.style.visibility = 'hidden';
    setTimeout(function () { document.body.style.visibility = ''; }, 1000);
  });
})();
</script>`;

export function wrapViewOnly(html) {
  const text = String(html);
  const at = text.toLowerCase().lastIndexOf('</body>');
  if (at === -1) return text + VIEW_ONLY_GUARD;
  return text.slice(0, at) + VIEW_ONLY_GUARD + text.slice(at);
}
