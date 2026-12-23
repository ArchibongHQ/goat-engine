// goat-backup-upload worker: scoped backup transfer to R2.
//
// PUT /upload?key=goat-backup/... writes one object.
// GET /download?key=goat-backup/... reads one object back, so a
// restore drill can download, join parts, verify hashes, and
// extract without the Cloudflare connector, whose JSON reply
// cannot carry binary object bytes.
//
// Both routes need the same short-lived scoped token in the
// x-upload-token header: "<expiry>.<hmac-sha256 hex of
// expiry:key>" under the UPLOAD_SECRET secret. The secret is
// rotated inside the connector mint call and is never stored
// locally. Keys outside the goat-backup/ prefix are refused.
// Deploy: PUT the script with metadata main_module worker.js,
// bindings r2_bucket BUCKET=goat-ai-bundles, and keep_bindings
// ["secret_text"] so the live secret survives a code-only upload.
async function hmac(secret, msg) {
  const k = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(secret),
    {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  const s = await crypto.subtle.sign(
    "HMAC", k, new TextEncoder().encode(msg));
  return [...new Uint8Array(s)]
    .map(b => b.toString(16).padStart(2, "0")).join("");
}

export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    if (req.method !== "PUT" && req.method !== "GET") {
      return new Response("method", {status: 405});
    }
    const key = u.searchParams.get("key") || "";
    if (!key.startsWith("goat-backup/") || key.includes("..")) {
      return new Response("key", {status: 400});
    }
    const tok = req.headers.get("x-upload-token") || "";
    const [exp, sig] = tok.split(".");
    if (!exp || Number(exp) < Date.now() / 1000) {
      return new Response("expired", {status: 401});
    }
    const want = await hmac(env.UPLOAD_SECRET, exp + ":" + key);
    if (sig !== want) {
      return new Response("sig", {status: 401});
    }
    if (req.method === "GET") {
      const obj = await env.BUCKET.get(key);
      if (!obj) {
        return new Response("missing", {status: 404});
      }
      return new Response(obj.body, {
        headers: {"content-type": "application/octet-stream",
                  "content-length": String(obj.size)}});
    }
    const obj = await env.BUCKET.put(key, req.body, {
      httpMetadata: {contentType:
        req.headers.get("content-type") || "application/octet-stream"}});
    return Response.json({key: obj.key, size: obj.size, etag: obj.etag});
  }
};
