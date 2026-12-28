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
// PUT bodies are capped at MAX_PUT_BYTES, the backup part size,
// and stored as application/octet-stream whatever the caller
// claims, so a leaked token cannot write an unbounded object
// or plant a browser-renderable content type under a backup key.
// Matches PART in backup_to_r2.py: unsplit files are at most
// this many bytes and split parts are exactly this many, so no
// legitimate upload is larger.
export const MAX_PUT_BYTES = 50_000_000;

// Deploy: PUT the script with metadata main_module worker.js,
// bindings r2_bucket BUCKET=goat-ai-bundles, and keep_bindings
// ["secret_text"] so the live secret survives a code-only upload.

// Constant time compare for the hex signature. Length is public
// (a sha256 hex digest), so a length mismatch may return early;
// same-length input is always scanned in full.
function sigEqual(a, b) {
  if (typeof a !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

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
    if (!sigEqual(sig, want)) {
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
    const declared = Number(req.headers.get("content-length"));
    if (Number.isFinite(declared) && declared > MAX_PUT_BYTES) {
      return new Response("too large", {status: 413});
    }
    // Backstop for a missing or lying length: count the stream
    // and fail the write the moment it passes the cap, so R2
    // never stores an oversize object under this key.
    let seen = 0;
    const capped = !req.body ? new Uint8Array(0)
      : req.body.pipeThrough(new TransformStream({
      transform(chunk, controller) {
        seen += chunk.byteLength;
        if (seen > MAX_PUT_BYTES) {
          controller.error(new Error("too large"));
          return;
        }
        controller.enqueue(chunk);
      }
    }));
    let obj;
    try {
      obj = await env.BUCKET.put(key, capped, {
        httpMetadata: {contentType: "application/octet-stream"}});
    } catch (err) {
      if (seen > MAX_PUT_BYTES) {
        return new Response("too large", {status: 413});
      }
      throw err;
    }
    return Response.json({key: obj.key, size: obj.size, etag: obj.etag});
  }
};
