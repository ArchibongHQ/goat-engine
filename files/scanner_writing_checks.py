"""Scanner and writing scan mechanical checks (M).

Purpose: run after the board without touching it. Scanner findings must
be zero active, baseline entries are reconciled by rule, path,
fingerprint, reason, expiry and reviewer, and a new finding is never
baselined away. No matched secret value is ever printed. Writing scan
counts em dash and en dash separately on exact bytes with size and hash
per named surface, and Humanizer must be applied before counting.

Public API:
  EM_DASH, EN_DASH, BASELINE_FIELDS.
  reconcile_scanner(findings, baselines, now=None) -> result.
  writing_scan(surfaces, humanizer_applied=True) -> result.
  scan_text(text) -> {"em_dash", "en_dash"}.

Failures: never raises on malformed input; malformed baseline entries
are named invalid and never suppress a finding.
"""
import hashlib
import os

EM_DASH = "\u2014"
EN_DASH = "\u2013"
BASELINE_FIELDS = ("rule", "path", "fingerprint", "reason", "expiry",
                   "reviewer")
WRITING_SCOPES = ("repository_prose", "board", "delivery", "plan")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def scan_text(text):
    """Count em dash and en dash characters in exact text bytes."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    text = text if isinstance(text, str) else ""
    return {"em_dash": text.count(EM_DASH),
            "en_dash": text.count(EN_DASH)}


def _clean_finding(finding, index):
    finding = finding if isinstance(finding, dict) else {}
    fingerprint = finding.get("fingerprint")
    if not isinstance(fingerprint, str) or not fingerprint.strip():
        fingerprint = hashlib.sha256(
            repr(finding.get("value") or index).encode("utf-8")
        ).hexdigest()
    return {
        "rule": str(finding.get("rule") or ""),
        "path": str(finding.get("path") or ""),
        "fingerprint": fingerprint,
        "redacted": True,
    }


def _valid_baseline(entry, now):
    entry = entry if isinstance(entry, dict) else {}
    missing = [field for field in BASELINE_FIELDS
               if entry.get(field) in (None, "")]
    if missing:
        return False, ["missing:%s" % field for field in missing]
    expiry = entry.get("expiry")
    if isinstance(expiry, str):
        expiry_num = None
    elif _is_int(expiry) or isinstance(expiry, float):
        expiry_num = expiry
    else:
        expiry_num = None
    if expiry_num is None:
        return False, ["expiry_not_numeric"]
    if now is not None and expiry_num < now:
        return False, ["expired"]
    return True, []


def reconcile_scanner(findings, baselines, now=None):
    """Reconcile scanner findings against the baseline.

    Inputs: findings list of mappings with rule, path, fingerprint (or
    raw value which is never returned), baseline list with rule, path,
    fingerprint, reason, expiry and reviewer, current epoch seconds.
    Outputs: {"ok", "active_findings", "baselined", "stale_baselines",
    "invalid_baselines", "counts"}. ok only when active findings are
    zero and every baseline entry is valid and reconciled. Failures:
    never raises; malformed input fails closed.
    """
    faults = []
    if not isinstance(findings, list):
        faults.append("findings_not_a_list")
        findings = []
    if not isinstance(baselines, list):
        faults.append("baselines_not_a_list")
        baselines = []
    cleaned = [_clean_finding(f, i) for i, f in enumerate(findings)]
    by_key = {(f["rule"], f["path"], f["fingerprint"]): f
              for f in cleaned}
    active, matched = [], []
    valid_keys = set()
    invalid, stale = [], []
    for index, entry in enumerate(baselines):
        ok, reasons = _valid_baseline(entry, now)
        if not ok:
            invalid.append({"index": index,
                            "rule": (entry or {}).get("rule")
                            if isinstance(entry, dict) else None,
                            "reasons": reasons})
            continue
        key = (str(entry.get("rule")), str(entry.get("path")),
               str(entry.get("fingerprint")))
        if key not in by_key:
            stale.append({"index": index, "rule": key[0],
                          "path": key[1], "fingerprint": key[2]})
            continue
        valid_keys.add(key)
    for finding in cleaned:
        key = (finding["rule"], finding["path"], finding["fingerprint"])
        if key in valid_keys:
            matched.append(finding)
        else:
            active.append(finding)
    reconciled = []
    for entry in baselines:
        ok, _ = _valid_baseline(entry, now)
        if ok:
            reconciled.append({
                "rule": entry.get("rule"), "path": entry.get("path"),
                "fingerprint": entry.get("fingerprint"),
                "reason": entry.get("reason"),
                "expiry": entry.get("expiry"),
                "reviewer": entry.get("reviewer"),
            })
    return {
        "ok": not active and not invalid and not faults,
        "faults": faults,
        "active_findings": active,
        "baselined": matched,
        "stale_baselines": stale,
        "invalid_baselines": invalid,
        "counts": {
            "findings": len(cleaned),
            "active": len(active),
            "baselined": len(matched),
            "invalid_baselines": len(invalid),
            "stale_baselines": len(stale),
        },
        "baseline_reconciled": reconciled,
        "secret_value_printed": False,
    }


def _read_surface(value):
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        if os.path.exists(value):
            with open(value, "rb") as fh:
                return fh.read()
        return value.encode("utf-8")
    return repr(value).encode("utf-8")


def writing_scan(surfaces, humanizer_applied=True, scope="repository_prose"):
    """Count banned dashes on exact bytes for each named surface.

    Inputs: mapping surface name to text or file path, whether Humanizer
    was applied before counting, scope name. Outputs: per-surface size,
    sha256 and dash counts, totals and ok flag (zero em dash and zero en
    dash with Humanizer applied and scope named). Failures: never
    raises; malformed input hashes repr and counts its text.
    """
    surfaces = surfaces if isinstance(surfaces, dict) else {}
    rows = []
    em_total = en_total = 0
    for name in sorted(surfaces):
        raw = _read_surface(surfaces[name])
        text = raw.decode("utf-8", errors="replace")
        counts = scan_text(text)
        em_total += counts["em_dash"]
        en_total += counts["en_dash"]
        rows.append({
            "surface": str(name),
            "size_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "em_dash": counts["em_dash"],
            "en_dash": counts["en_dash"],
        })
    scope_named = bool(str(scope or "").strip())
    return {
        "surfaces": rows,
        "scope": scope if scope_named else None,
        "scope_named": scope_named,
        "humanizer_applied": bool(humanizer_applied),
        "em_dash_total": em_total,
        "en_dash_total": en_total,
        "ok": bool(scope_named and humanizer_applied and em_total == 0
                   and en_total == 0),
    }
