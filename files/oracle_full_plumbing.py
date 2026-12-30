"""Plumbing only around verbatim Oracle full tree.

Authoritative engine evidence: Oracle report 2026-12-30 stamps engine
2026-10-29.hfpts1, so Python hfpts_* is authoritative for picks.
TypeScript packages/engine+runtime and tools/oracle_engine are copied
verbatim for completeness/agreement, never silently substituted.
This module never edits Oracle files; it verifies hashes and resolves
import roots (oracle_full/tools, oracle_full, oracle_xg, oracle_imported/tools).
"""
from __future__ import annotations
import hashlib, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent
FULL = ROOT / "oracle_full"

def verify_hashes() -> dict:
    manifest = json.loads((FULL / "HASH_MANIFEST.json").read_text())
    bad = []
    for entry in manifest["files"]:
        path = FULL / entry["path"]
        if not path.exists():
            bad.append({"path": entry["path"], "error": "missing"}); continue
        data = path.read_bytes()
        if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            bad.append({"path": entry["path"], "error": "hash_or_size"})
    return {"count": manifest["count"], "bad": bad, "ok": not bad}

def import_roots() -> list[str]:
    return [str(FULL), str(FULL / "tools"), str(ROOT / "oracle_xg"),
            str(ROOT / "oracle_imported" / "tools"), str(ROOT)]

def install_import_roots() -> list[str]:
    roots = import_roots()
    for root in reversed(roots):
        if root not in sys.path:
            sys.path.insert(0, root)
    return roots

if __name__ == "__main__":
    print(json.dumps(verify_hashes(), indent=1))
    raise SystemExit(0 if verify_hashes()["ok"] else 2)
