# R2 signed-bundle storage (local stub)

`createBundleStore(transport)` — `put(bundle)` / `get(date)` for signed daily
bundles at `bundles/YYYY-MM-DD.json`. Unsigned or tampered bundles fail closed;
no transport = unavailable, zero network. Live: inject an S3-compatible
Cloudflare R2 transport with Secure Vault keys; interface unchanged.
Skipped: presigned URLs, listing, retention — add when live wiring lands.
