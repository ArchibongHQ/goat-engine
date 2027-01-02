"""Plumbing only around verbatim Oracle full tree.

Authoritative engine evidence: Oracle report 2026-12-30 stamps engine
2026-10-29.hfpts1, so Python hfpts_* (oracle_imported/tools) is
authoritative for picks. TypeScript packages/engine+runtime and
tools/oracle_engine are copied verbatim for completeness/agreement,
never silently substituted. This module never edits Oracle files; it
verifies hashes, resolves import roots anti-shadow, fences missing
modules by name, smokes imports, and wires hfpts inputs from the
xG funnel and football-data plumbing with sources preserved.
"""
from __future__ import annotations

import ast
import collections
import hashlib
import importlib
import importlib.util
import math
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
FULL = ROOT / "oracle_full"

# Anti-shadow root order, winner first. oracle_imported/tools carries
# the authoritative hfpts_* engine and the football-data/stats
# sidecar modules hfpts consumes; oracle_xg carries the xG funnel
# copies of some same-stem modules and must never shadow them.
# oracle_imported before oracle_full makes the tools namespace
# package resolve hfpts_* from the authoritative tree first;
# oracle_full/tools is the 409 verbatim tree; ROOT (files/) is last so GOAT
# modules (for example dns_bootstrap.py) never shadow Oracle ones.
_ROOTS = (
    ROOT / "oracle_imported" / "tools",
    ROOT / "oracle_xg",
    ROOT / "oracle_imported",
    FULL / "tools",
    FULL,
    ROOT,
)

# Modules referenced by verbatim Oracle code that no copied tree
# supplies. Fenced by name: the affected path fails closed with this
# name and no substitute may take the Oracle name. Supplying the
# verbatim HP file is the only way out of the fence.
FENCED_MISSING = {
    "xg_source": "oracle_engine xG source module absent from every copied tree",
    "oracle_settlement": "oracle_engine settlement module absent from every copied tree",
    "test_render_ste": "ste_report_debt test helper absent from every copied tree",
    "pytest": "test-only dependency, conftest files only, never production import",
    "evidence_engine": "relative import target absent from oracle_full oracle_engine package",
    "doctrine": "relative import target absent from oracle_full oracle_engine package",
    "devig": "relative import target absent from oracle_full oracle_verify package",
    "grid": "relative import target absent from oracle_full oracle_verify package",
    "sources": "relative import target absent from oracle_full fixture_intel package",
    "search_llm": "relative import target absent from oracle_full fixture_intel package",
    "VERIFIER_METHOD_VERSION": "oracle_verify package init absent, export unsupplied",
}

# Third-party imports supplied by requirements.txt, by import name.
_REQUIREMENT_IMPORTS = {
    "numpy", "pandas", "scipy", "docx", "psutil", "defusedxml", "bs4",
    "xgboost", "markdown", "jsonschema", "anthropic", "playwright",
    "requests", "pyarrow",
}


def verify_hashes() -> dict:
    """Recompute every 409 manifest hash; report bad entries by path."""
    manifest = json.loads((FULL / "HASH_MANIFEST.json").read_text())
    bad = []
    for entry in manifest["files"]:
        path = FULL / entry["path"]
        if not path.exists():
            bad.append({"path": entry["path"], "error": "missing"})
            continue
        data = path.read_bytes()
        if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            bad.append({"path": entry["path"], "error": "hash_or_size"})
    return {"count": manifest["count"], "bad": bad, "ok": not bad}


def import_roots() -> list[str]:
    """Import roots in anti-shadow winner-first order."""
    return [str(root) for root in _ROOTS]


def install_import_roots() -> list[str]:
    """Put roots at the front of sys.path preserving winner order."""
    roots = import_roots()
    for root in reversed(roots):
        if root in sys.path:
            sys.path.remove(root)
        sys.path.insert(0, root)
    return roots


def shadow_report() -> dict:
    """Name every same-stem module across roots and its winner.

    Winner is the earliest root in anti-shadow order holding the
    stem; later copies are shadowed and named, never silent.
    """
    holders: dict[str, list[str]] = collections.defaultdict(list)
    for root in _ROOTS:
        label = root.relative_to(ROOT).as_posix() if root != ROOT else "files"
        for path in sorted(root.glob("*.py")):
            holders[path.stem].append(label)
    return {
        stem: {"winner": labels[0], "shadowed": labels[1:]}
        for stem, labels in sorted(holders.items())
        if len(labels) > 1
    }


def _available_stems() -> set[str]:
    stems = set(sys.stdlib_module_names) | _REQUIREMENT_IMPORTS
    for root in _ROOTS:
        stems |= {path.stem for path in root.glob("*.py")}
        stems |= {path.name for path in root.iterdir() if path.is_dir()}
    return stems


def missing_modules() -> dict:
    """Classify every top-level import in the 409 tree.

    Supplied by roots/stdlib/requirements, supplied only under the
    explicit oracle_engine root (never installed globally, its
    generic stems such as core must not shadow), fenced by name, or
    unfenced. Unfenced must stay empty; a new import reopens review.
    """
    available = _available_stems()
    explicit = {
        path.stem
        for path in (FULL / "tools" / "oracle_engine").glob("*.py")
    }
    imported: set[str] = set()
    relative_missing: set[str] = set()
    syntax_errors = []
    for path in FULL.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig", errors="ignore"))
        except SyntaxError:
            syntax_errors.append(path.relative_to(FULL).as_posix())
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level >= 1:
                base = path.parent
                for _ in range(node.level - 1):
                    base = base.parent
                names = ([node.module.split(".")[0]] if node.module
                         else [alias.name.split(".")[0] for alias in node.names])
                for name in names:
                    if (base / (name + ".py")).exists() or (base / name).is_dir():
                        continue
                    init = base / "__init__.py"
                    if init.exists() and name in init.read_text(encoding="utf-8-sig", errors="ignore"):
                        continue
                    relative_missing.add(name)
    missing = (imported - available) | relative_missing
    return {
        "fenced": {name: FENCED_MISSING[name] for name in sorted(missing & FENCED_MISSING.keys())},
        "supplied_explicit_root": sorted(missing & explicit),
        "syntax_errors": sorted(syntax_errors),
        "unfenced": sorted(missing - FENCED_MISSING.keys() - explicit),
    }


def load_explicit(name: str):
    """Supply an oracle_engine module by explicit path, never global.

    Generic stems such as core stay off sys.path; the module loads
    under a namespaced name so it cannot shadow anything.
    """
    path = FULL / "tools" / "oracle_engine" / (name + ".py")
    if not path.exists():
        raise ImportError(f"explicit Oracle module absent: {name}")
    spec = importlib.util.spec_from_file_location(
        "oracle_engine_explicit." + name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def import_smoke(names=("hfpts_engine_v6", "xg_funnel",
                        "football_data_features", "stats_sidecar_features")) -> dict:
    """Import the wired hfpts/xG/football-data modules for real.

    Failing-first proof that anti-shadow roots resolve the
    authoritative copies; failures are named, never swallowed.

    The roots are scoped to this call and the caller's sys.path
    is restored exactly, the same rule the pack producer and
    the private xG staging already follow. Leaving the roots
    installed kept the writable oracle_xg tree importable for
    every later caller in the process and polluted the suite.
    Callers that need the roots afterwards install them
    themselves with install_import_roots.
    """
    before_path = list(sys.path)
    try:
        return _import_smoke_scoped(names)
    finally:
        sys.path[:] = before_path


def _import_smoke_scoped(names) -> dict:
    install_import_roots()
    ok, failed = [], {}
    for name in names:
        try:
            module = importlib.import_module(name)
            ok.append(name)
            origin = getattr(module, "__file__", "") or ""
            if "oracle_xg" in origin and name in (
                    "football_data_features", "stats_sidecar_features"):
                failed[name] = "shadowed by oracle_xg copy: " + origin
            if name == "hfpts_engine_v6" and "oracle_imported" not in origin:
                failed[name] = "hfpts not authoritative copy: " + origin
            if name == "xg_funnel" and "oracle_imported" not in origin:
                failed[name] = "xg_funnel not authoritative copy: " + origin
        except Exception as exc:  # named failure, smoke must report it
            failed[name] = f"{type(exc).__name__}: {exc}"
    return {"ok": ok, "failed": failed}


def wire_hfpts_inputs(events) -> tuple[list, dict]:
    """Wire xG funnel and football-data blocks into hfpts inputs.

    Plumbing only: copies each event, exposes the both-sides xG pair
    as oracle_xg with src preserved (google_ai stays tagged), keeps
    the football-data block untouched, and returns a source census.
    No selection, pricing or slip behaviour lives here.
    """
    wired, census = [], {"fixtures": 0, "xg_both_sides": 0,
                         "football_data": 0, "by_src": {}}
    def _valid(side):
        if not isinstance(side, dict):
            return False
        xgf, xga = side.get("xgf"), side.get("xga")
        return all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and math.isfinite(v) and 0.05 <= v <= 3.75
                   for v in (xgf, xga))
    for event in events or []:
        row = dict(event) if isinstance(event, dict) else {"malformed_event": repr(event)[:200]}
        census["fixtures"] += 1
        pair = row.get("xg") if isinstance(row.get("xg"), dict) else {}
        if _valid(pair.get("home")) and _valid(pair.get("away")):
            row["oracle_xg"] = pair
            census["xg_both_sides"] += 1
            for side in ("home", "away"):
                src = pair[side].get("src")
                src = src if isinstance(src, str) and src else "unknown"
                census["by_src"][src] = census["by_src"].get(src, 0) + 1
        if isinstance(row.get("oracle_football_data"), dict):
            census["football_data"] += 1
        wired.append(row)
    return wired, census


if __name__ == "__main__":
    print(json.dumps(verify_hashes(), indent=1))
    raise SystemExit(0 if verify_hashes()["ok"] else 2)
