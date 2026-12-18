#!/usr/bin/env python3
"""Publish the daily punter report and all-fixtures file to Cloudflare Pages.

One Pages site, stable paths overwritten daily:
  /report.html        punter report
  /all-fixtures.html  all fixtures
  /index.html         links to both

Auth goes through the connected Cloudflare connector CLI only. No token
is read, stored or printed here. The public Pages link is Peter's private
preview. Paid users get reports through the dashboard entitlement route,
never through this public link.

Usage:
  python3 publish_reports_cloudflare.py --run-dir <run folder> --date YYYY-MM-DD
Writes <run folder>/cloudflare_publish.json on success.
Exit 0 published and verified, 1 failed (board delivery must not block).
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone

PROJECT = "goat-daily-reports"
BASE_URL = f"https://{PROJECT}.pages.dev"
CONNECTOR = "/opt/hatch/bin/cloudflare"
KV_NAMESPACE_ID = "0fc239ee15a844249fe5ef3e7a883083"
CHUNK_CHARS = 110000  # under the 128KB single-argument OS limit
MAX_ASSET_BYTES = 25 * 1024 * 1024  # Pages free per-file limit


def asset_hash(content: bytes, extension: str = "html") -> str:
    b64 = base64.b64encode(content).decode()
    return hashlib.sha256((b64 + extension).encode()).hexdigest()[:32]


def index_html(date_str: str) -> bytes:
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>GOAT Daily Reports {date_str}</title></head><body>"
        f"<h1>GOAT Daily Reports, {date_str}</h1><ul>"
        "<li><a href='/report.html'>Punter Report</a></li>"
        "<li><a href='/all-fixtures.html'>All Fixtures</a></li>"
        "</ul></body></html>"
    ).encode()


def collect_assets(run_dir: str, date_str: str):
    report = os.path.join(run_dir, "report.html")
    fixtures = os.path.join(run_dir, f"all_fixtures_{date_str}.html")
    assets = {}
    for path_key, file_path in (("/report.html", report),
                                ("/all-fixtures.html", fixtures)):
        with open(file_path, "rb") as f:
            content = f.read()
        if not content:
            raise ValueError(f"empty file: {file_path}")
        if len(content) > MAX_ASSET_BYTES:
            raise ValueError(f"file over Pages 25MB limit: {file_path}")
        assets[path_key] = content
    assets["/index.html"] = index_html(date_str)
    return assets


def connector_execute(code: str) -> dict:
    args = json.dumps({"code": code})
    proc = subprocess.run(
        [CONNECTOR, "execute", "--arguments-json", args],
        capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"connector failed: {proc.stderr[-500:]}")
    outer = json.loads(proc.stdout)
    text = outer["content"][0]["text"]
    return json.loads(text)


def _kv_put(key: str, value: str):
    code = (
        "async () => {"
        f"await cloudflare.request({{method:'PUT',"
        f"path:`/accounts/${{accountId}}/storage/kv/namespaces/"
        f"{KV_NAMESPACE_ID}/values/{key}`,"
        f"body:{json.dumps(value)}, contentType:'text/plain'}});"
        "return {ok:true};}"
    )
    connector_execute(code)


def upload_asset(content: bytes, staging_prefix: str) -> str:
    # Connector arguments cap at 128KB, so stage gzip chunks in KV,
    # then assemble, inflate and upload inside one connector call.
    # Staging keys are deleted in that same call.
    from concurrent.futures import ThreadPoolExecutor
    gz_b64 = base64.b64encode(gzip.compress(content, 9)).decode()
    chunks = [gz_b64[i:i + CHUNK_CHARS]
              for i in range(0, len(gz_b64), CHUNK_CHARS)]
    keys = [f"{staging_prefix}-{i}" for i in range(len(chunks))]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda kv: _kv_put(*kv), zip(keys, chunks)))
    key = asset_hash(content)
    keys_json = json.dumps(keys)
    code = (
        "async () => {"
        f"const keys = {keys_json};"
        "let gzB64 = '';"
        "for (const k of keys) {"
        "const v = await cloudflare.request({method:'GET',"
        f"path:`/accounts/${{accountId}}/storage/kv/namespaces/"
        f"{KV_NAMESPACE_ID}/values/${{k}}`}});"
        "gzB64 += typeof v === 'string' ? v : v.result;}"
        "const gz = Uint8Array.from(atob(gzB64), c => c.charCodeAt(0));"
        "const stream = new Blob([gz]).stream()"
        ".pipeThrough(new DecompressionStream('gzip'));"
        "const raw = new Uint8Array(await new Response(stream).arrayBuffer());"
        "let bin = '';"
        "for (let i = 0; i < raw.length; i += 32768) "
        "bin += String.fromCharCode(...raw.subarray(i, i + 32768));"
        "const b64 = btoa(bin);"
        f"const tok = await cloudflare.request({{method:'GET',"
        f"path:`/accounts/${{accountId}}/pages/projects/{PROJECT}/upload-token`}});"
        "const jwt = tok.result.jwt;"
        f"const payload = [{{key:'{key}', value:b64,"
        "metadata:{contentType:'text/html'}, base64:true}];"
        "const up = await fetch('https://api.cloudflare.com/client/v4/pages/assets/upload',"
        "{method:'POST', headers:{Authorization:`Bearer ${jwt}`,"
        "'Content-Type':'application/json'}, body: JSON.stringify(payload)});"
        "const upj = await up.json();"
        "const us = await fetch('https://api.cloudflare.com/client/v4/pages/assets/upsert-hashes',"
        "{method:'POST', headers:{Authorization:`Bearer ${jwt}`,"
        "'Content-Type':'application/json'},"
        f"body: JSON.stringify({{hashes:['{key}']}})}});"
        "const usj = await us.json();"
        "for (const k of keys) await cloudflare.request({method:'DELETE',"
        f"path:`/accounts/${{accountId}}/storage/kv/namespaces/"
        f"{KV_NAMESPACE_ID}/values/${{k}}`}});"
        "return {upload_status: up.status, upload: upj,"
        "upsert_status: us.status, upsert: usj, raw_bytes: raw.length};}"
    )
    result = connector_execute(code)
    if result["upload_status"] != 200 or not result["upload"].get("success"):
        raise RuntimeError(f"asset upload failed: {result['upload']}")
    if result["upsert_status"] != 200 or not result["upsert"].get("success"):
        raise RuntimeError(f"hash upsert failed: {result['upsert']}")
    if result["raw_bytes"] != len(content):
        raise RuntimeError("assembled size mismatch")
    return key


def create_deployment(manifest: dict) -> dict:
    manifest_json = json.dumps(manifest)
    code = (
        "async () => {"
        "const form = new FormData();"
        f"form.append('manifest', {json.dumps(manifest_json)});"
        "form.append('branch', 'main');"
        "const r = await cloudflare.request({method:'POST',"
        f"path:`/accounts/${{accountId}}/pages/projects/{PROJECT}/deployments`,"
        "body: form});"
        "return {id: r.result.id, url: r.result.url,"
        "stage: r.result.latest_stage};}"
    )
    return connector_execute(code)


def verify_live(path_key: str, expected_bytes: int) -> int:
    req = urllib.request.Request(BASE_URL + path_key,
                                 headers={"User-Agent": "goat-publish-check"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
        if resp.status != 200:
            raise RuntimeError(f"{path_key} HTTP {resp.status}")
    if len(body) < expected_bytes * 0.9:
        raise RuntimeError(
            f"{path_key} served {len(body)} bytes, expected about "
            f"{expected_bytes}. Stale or wrong content.")
    return len(body)


def publish(run_dir: str, date_str: str) -> dict:
    assets = collect_assets(run_dir, date_str)
    manifest = {}
    for path_key in ("/report.html", "/all-fixtures.html", "/index.html"):
        manifest[path_key] = upload_asset(
            assets[path_key],
            f"{date_str}-{path_key.strip(chr(47)).replace(chr(46), chr(45))}")
        print(f"uploaded {path_key} {len(assets[path_key])} bytes")
    deployment = create_deployment(manifest)
    print(f"deployment {deployment.get('id')} {deployment.get('url')}")
    # Pages serves clean URLs and 308-redirects the .html paths.
    served = {}
    for clean, asset in (("/report", "/report.html"),
                         ("/all-fixtures", "/all-fixtures.html")):
        last = None
        for _ in range(6):
            try:
                served[clean] = verify_live(clean, len(assets[asset]))
                break
            except Exception as exc:
                last = exc
                import time; time.sleep(10)
        else:
            raise last
    record = {
        "date": date_str,
        "project": PROJECT,
        "report_url": BASE_URL + "/report",
        "all_fixtures_url": BASE_URL + "/all-fixtures",
        "index_url": BASE_URL + "/",
        "deployment_id": deployment.get("id"),
        "deployment_url": deployment.get("url"),
        "served_bytes": served,
        "published_at_utc": datetime.now(timezone.utc).isoformat(),
        "access_note": ("Public link is Peter private preview only. "
                        "Paid users are served through the dashboard "
                        "entitlement route."),
    }
    out = os.path.join(run_dir, "cloudflare_publish.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2)
    return record


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--date", required=True)
    args = parser.parse_args(argv)
    try:
        record = publish(args.run_dir, args.date)
    except Exception as exc:  # never block board delivery
        print(f"cloudflare publish FAILED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
