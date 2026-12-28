// Failing-first tests for lane 4481 worker hardening (lane 4475
// slice 1): constant time signature compare, PUT size cap, fixed
// stored content type. Run: node --test files/tests/backup_worker.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import worker, {MAX_PUT_BYTES} from "../backup_worker.js";

const SECRET = "test-secret-not-a-real-credential";
const KEY = "goat-backup/runs/2026-12-28/archive.tar.xz";

async function token(key = KEY) {
  const exp = String(Math.floor(Date.now() / 1000) + 600);
  const k = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(SECRET),
    {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  const s = await crypto.subtle.sign(
    "HMAC", k, new TextEncoder().encode(exp + ":" + key));
  const sig = [...new Uint8Array(s)]
    .map(b => b.toString(16).padStart(2, "0")).join("");
  return exp + "." + sig;
}

function fakeEnv() {
  const puts = [];
  return {
    puts,
    env: {
      UPLOAD_SECRET: SECRET,
      BUCKET: {
        async put(key, body, opts) {
          let size = 0;
          if (body instanceof Uint8Array) {
            size = body.byteLength;
          } else if (body) {
            for await (const chunk of body) size += chunk.byteLength;
          }
          const rec = {key, size, opts};
          puts.push(rec);
          return {key, size, etag: "etag-" + size};
        },
        async get() { return null; }
      }
    }
  };
}

async function put(env, tok, body, headers = {}) {
  return worker.fetch(new Request(
    "https://worker.invalid/upload?key=" + encodeURIComponent(KEY),
    {method: "PUT", body, headers: {"x-upload-token": tok, ...headers},
     duplex: "half"}), env);
}

test("cap matches the backup part size", () => {
  assert.equal(MAX_PUT_BYTES, 50_000_000);
});

test("wrong signature same length refused, nothing written", async () => {
  const {env, puts} = fakeEnv();
  const good = await token();
  const [exp, sig] = good.split(".");
  const bad = exp + "." + (sig[0] === "0" ? "1" : "0") + sig.slice(1);
  const res = await put(env, bad, "payload");
  assert.equal(res.status, 401);
  assert.equal(puts.length, 0);
});

test("oversize declared length refused before write", async () => {
  const {env, puts} = fakeEnv();
  const res = await put(env, await token(), "small body", {
    "content-length": String(MAX_PUT_BYTES + 1)});
  assert.equal(res.status, 413);
  assert.equal(puts.length, 0);
});

test("oversize streamed body without truthful length refused", async () => {
  const {env, puts} = fakeEnv();
  // Streamed in two chunks with no declared length; the
  // counting stream must fail the write once the cumulative
  // size passes the cap, and no completed put may be recorded.
  const half = new Uint8Array(Math.floor(MAX_PUT_BYTES / 2) + 1);
  const big = new ReadableStream({
    start(controller) {
      controller.enqueue(half);
      controller.enqueue(half);
      controller.close();
    }
  });
  const res = await put(env, await token(), big);
  assert.equal(res.status, 413);
  assert.equal(puts.length, 0);
});

test("caller content type ignored, stored as octet stream", async () => {
  const {env, puts} = fakeEnv();
  const res = await put(env, await token(), "<html>not a page</html>", {
    "content-type": "text/html"});
  assert.equal(res.status, 200);
  assert.equal(puts.length, 1);
  assert.equal(puts[0].opts.httpMetadata.contentType,
               "application/octet-stream");
});

test("valid put still stored and reported", async () => {
  const {env, puts} = fakeEnv();
  const res = await put(env, await token(), "archive bytes");
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.key, KEY);
  assert.equal(body.size, "archive bytes".length);
  assert.equal(puts.length, 1);
});

// Lane 4523 deploy record tests (lane 4487 slice 5): the record
// names the deploy facts so dashboard drift is detectable, and
// it must stay in step with the code it describes.
import {readFileSync} from "node:fs";
import {DEPLOY_RECORD} from "../backup_worker.js";

const SOURCE = readFileSync(
  new URL("../backup_worker.js", import.meta.url), "utf8");

test("deploy record names script, module, route and bindings", () => {
  assert.equal(DEPLOY_RECORD.script, "goat-backup-upload");
  assert.equal(DEPLOY_RECORD.main_module, "worker.js");
  assert.equal(DEPLOY_RECORD.source_file, "files/backup_worker.js");
  assert.deepEqual(DEPLOY_RECORD.keep_bindings, ["secret_text"]);
  assert.deepEqual(
    DEPLOY_RECORD.bindings.map(b => [b.type, b.name]),
    [["r2_bucket", "BUCKET"], ["secret_text", "UPLOAD_SECRET"]]);
  assert.equal(DEPLOY_RECORD.bindings[0].bucket, "goat-ai-bundles");
});

test("no binding in the record carries a value", () => {
  for (const b of DEPLOY_RECORD.bindings) {
    assert.equal("value" in b, false);
    assert.equal("text" in b, false);
  }
});

test("every env name the handler reads is a named binding", () => {
  const read = [...SOURCE.matchAll(/env\.([A-Z_]+)/g)]
    .map(m => m[1]);
  assert.ok(read.length > 0);
  const named = new Set(DEPLOY_RECORD.bindings.map(b => b.name));
  for (const name of new Set(read)) assert.ok(named.has(name), name);
});

test("record prefix, cap and routes match the enforced code", () => {
  assert.equal(DEPLOY_RECORD.key_prefix, "goat-backup/");
  assert.ok(SOURCE.includes(
    'key.startsWith("' + DEPLOY_RECORD.key_prefix + '")'));
  assert.equal(DEPLOY_RECORD.max_put_bytes, MAX_PUT_BYTES);
  assert.deepEqual(DEPLOY_RECORD.routes,
                   ["PUT /upload", "GET /download"]);
  assert.equal(DEPLOY_RECORD.token_header, "x-upload-token");
  assert.ok(SOURCE.includes(
    'req.headers.get("' + DEPLOY_RECORD.token_header + '")'));
});

test("deploy record is frozen against quiet edits", () => {
  assert.ok(Object.isFrozen(DEPLOY_RECORD));
  assert.ok(Object.isFrozen(DEPLOY_RECORD.bindings));
  assert.ok(DEPLOY_RECORD.bindings.every(b => Object.isFrozen(b)));
  assert.match(DEPLOY_RECORD.drift_check, /sha256/);
});
