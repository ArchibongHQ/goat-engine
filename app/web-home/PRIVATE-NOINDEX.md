# Private surfaces: noindex guidance

Recorded 23 December 2026. This lane owns the public site only, so this
file is the instruction the private surfaces apply in their own lanes.

- Every signed-in, admin, dashboard, support-thread and board page sends
  `X-Robots-Tag: noindex, nofollow` and carries
  `<meta name="robots" content="noindex,nofollow">`.
- `robots.txt` on the public site already disallows `/admin/`, `/app/`,
  `/dashboard/`, `/support/`, `/api/`, `/login` and `/signup`.
- Board reports stay dashboard view only: no public link, no download,
  nothing for a crawler to index.
- Only the eight public pages in `sitemap.xml` are indexable. A new
  public page joins the sitemap and gets a canonical link, a description
  and social cards in the same change, or it stays noindex.
