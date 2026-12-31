"""Shared expected goals label builder and renderer (E2 and L).

Purpose: one builder and one renderer produce the identical expected
goals label sentence for report, Telegram, WhatsApp and dashboard. The
source split is printed in funnel order: Understat, FotMob, Sofascore,
FBref, football-data, then Google AI Mode gapfill only, never first.
Google AI Mode low confidence is never measured, proxy is never
measured, weights are real 1.0, proxy 0.5, mirrored 0.25, unavailable
zero, and residual teams are shown with provenance per side.

Public API:
  FUNNEL_ORDER, WEIGHTS, SURFACES constants.
  label_data(coverage_by_source, residuals=None, weights=None) -> dict.
  render_label(data) -> one canonical sentence string.
  surface_label(surface, data) -> {"surface", "sentence", "data"}.
  runtime_dependency_check() -> dict naming browser tier dependency.

Failures: never raises on malformed input; unknown sources render as
unavailable with weight zero and are never counted as measured.
"""
import copy
import re

FUNNEL_ORDER = ("understat", "fotmob", "sofascore", "fbref",
                "football-data", "google_ai")
GAPFILL_SOURCE = "google_ai"
WEIGHTS = {"real": 1.0, "proxy": 0.5, "mirrored": 0.25,
           "unavailable": 0.0}
SURFACES = ("report", "telegram", "whatsapp", "dashboard")
SURFACE_NAMES = {
    "understat": "Understat",
    "fotmob": "FotMob",
    "sofascore": "Sofascore",
    "fbref": "FBref",
    "football-data": "football-data",
    "google_ai": "Google AI Mode gapfill",
}


def _source_key(name):
    """Normalise one source name to a funnel key or None."""
    key = str(name or "").strip().lower().replace("_", "-")
    aliases = {"football-data": "football-data",
               "footballdata": "football-data",
               "google-ai-mode": "google_ai",
               "google-ai": "google_ai",
               "aimode": "google_ai",
               "ai-mode-gapfill": "google_ai"}
    key = aliases.get(key, key.replace("-", "")) \
        if key not in ("football-data",) else key
    if key in ("understat", "fotmob", "sofascore", "fbref",
               "football-data", "googleai", "google-ai", "google_ai"):
        return {"googleai": "google_ai", "google-ai": "google_ai",
                "google_ai": "google_ai"}.get(key, key)
    return None


def _classify_source(source_key, entry):
    """Return (state, weight, measured) for one source row."""
    entry = entry if isinstance(entry, dict) else {}
    kind = str(entry.get("kind") or "").strip().lower()
    low_confidence = bool(entry.get("low_confidence")) or \
        source_key == GAPFILL_SOURCE
    if kind == "mirrored":
        weight = WEIGHTS["mirrored"]
        state = "mirrored"
    elif kind == "proxy" or low_confidence:
        weight = WEIGHTS["proxy"]
        state = "proxy"
    elif kind == "real" and not low_confidence:
        weight = WEIGHTS["real"]
        state = "real"
    elif entry.get("available") is False or not entry:
        weight = WEIGHTS["unavailable"]
        state = "unavailable"
    else:
        weight = WEIGHTS["unavailable"]
        state = "unavailable"
    measured = state == "real" and not low_confidence
    if low_confidence:
        state = "low_confidence_gapfill"
        measured = False
        weight = min(weight, WEIGHTS["proxy"])
    return {"state": state, "weight": weight, "measured": measured}


def label_data(coverage_by_source, residuals=None, weights=None):
    """Build canonical label data from per-source coverage.

    Inputs: coverage_by_source mapping source -> {"count", "kind",
    "low_confidence"}; residuals list of {"team", "side", "source",
    "kind"}; optional weights override (validated against fixed values).
    Outputs: dict with ordered sources, split sentence parts, residuals
    with provenance per side, measured totals and weight map.
    Failures: never raises; unknown sources are ignored and malformed
    entries render unavailable.
    """
    coverage = coverage_by_source if isinstance(
        coverage_by_source, dict) else {}
    fixed_weights = dict(WEIGHTS)
    if isinstance(weights, dict):
        for key, value in weights.items():
            if key in fixed_weights and value == fixed_weights[key]:
                fixed_weights[key] = value
    ordered = []
    by_key = {}
    for raw_name, raw_entry in coverage.items():
        key = _source_key(raw_name)
        if key is None:
            continue
        entry = raw_entry if isinstance(raw_entry, dict) else {}
        classified = _classify_source(key, entry)
        count = entry.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            count = 0
        ordered.append({
            "key": key,
            "name": SURFACE_NAMES[key],
            "count": count,
            "state": classified["state"],
            "weight": classified["weight"],
            "measured": classified["measured"],
        })
        by_key[key] = {
            "count": count, "state": classified["state"],
            "measured": classified["measured"],
        }
    ordered.sort(key=lambda row: FUNNEL_ORDER.index(row["key"]))
    gapfill = by_key.get(GAPFILL_SOURCE) or {"count": 0,
                                             "state": "unavailable",
                                             "measured": False}
    measured_total = sum(
        row["count"] for row in ordered if row["measured"])
    real_keys = [row["key"] for row in ordered if row["measured"]]
    if real_keys and real_keys[0] == GAPFILL_SOURCE:
        # A gapfill can never stand first among sources carrying data.
        real_keys = [k for k in real_keys if k != GAPFILL_SOURCE]
    residual_rows = []
    for item in residuals if isinstance(residuals, list) else []:
        if not isinstance(item, dict):
            continue
        team = item.get("team")
        side = item.get("side") if item.get("side") in ("home", "away") \
            else "unknown"
        source_key = _source_key(item.get("source")) or "unavailable"
        kind = str(item.get("kind") or "unavailable").strip().lower()
        if kind not in WEIGHTS:
            kind = "unavailable"
        residual_rows.append({
            "team": team, "side": side, "source": source_key,
            "kind": kind, "weight": fixed_weights[kind],
            "measured": kind == "real" and source_key != GAPFILL_SOURCE
            and item.get("low_confidence") is not True,
        })
    counts = {row["key"]: row["count"] for row in ordered}
    split = ", ".join("%s %s" % (row["name"], row["count"])
                      for row in ordered)
    gapfill_first = bool(ordered) and ordered[0]["key"] == GAPFILL_SOURCE \
        and ordered[0]["count"] > 0 and any(
            by_key.get(k, {}).get("count", 0) > 0
            for k in FUNNEL_ORDER if k != GAPFILL_SOURCE)
    return {
        "sources": ordered,
        "counts": counts,
        "source_split": split,
        "measured_total": measured_total,
        "measured_sources": real_keys,
        "gapfill": {
            "count": gapfill["count"],
            "state": gapfill["state"],
            "measured": False,
            "never_first": True,
            "gapfill_first_defect": gapfill_first,
        },
        "weights": fixed_weights,
        "residuals": residual_rows,
        "low_confidence_never_measured": True,
    }


def render_label(data):
    """Render the one canonical expected goals label sentence.

    Inputs: dict returned by label_data.
    Outputs: deterministic sentence used identically on all four
    surfaces. Failures: malformed input renders a safe unavailable
    sentence and never raises.
    """
    data = data if isinstance(data, dict) else {}
    split = data.get("source_split") or "no sources"
    measured = data.get("measured_total")
    measured = measured if isinstance(measured, int) and measured >= 0 else 0
    gapfill = data.get("gapfill") if isinstance(data.get("gapfill"), dict) \
        else {}
    gap_txt = "Google AI Mode gapfill %s, never measured, never first" % (
        gapfill.get("count", 0))
    sentence = ("Expected goals: %s; measured real xG %s; %s."
                % (split, measured, gap_txt))
    residuals = data.get("residuals")
    if isinstance(residuals, list) and residuals:
        parts = []
        for row in residuals:
            if not isinstance(row, dict):
                continue
            parts.append("%s (%s) %s from %s weight %.2f%s" % (
                row.get("team"), row.get("side"), row.get("kind"),
                row.get("source"), row.get("weight", 0.0),
                " measured" if row.get("measured") else " not measured"))
        if parts:
            sentence += " Residuals: " + "; ".join(parts) + "."
    return sentence


def surface_label(surface, data):
    """Render the same sentence for one named surface.

    Inputs: surface name in report, telegram, whatsapp, dashboard;
    label data mapping.
    Outputs: {"surface", "sentence", "data"}. Unknown surface still
    renders but is named. Failures: never raises.
    """
    label = surface if surface in SURFACES else "unknown:%s" % surface
    return {
        "surface": label,
        "sentence": render_label(data),
        "data": copy.deepcopy(data),
    }


def runtime_dependency_check(env=None):
    """Name the expected goals runtime dependency before board start.

    Inputs: optional environment mapping.
    Outputs: dict with tier, browser_required, dependency state and a
    prepended warning sentence. This project has no browser tier for
    expected goals; the lawful non-browser tier is Python source
    fetchers with the gapfill never first. Failures: never raises.
    """
    env = env if isinstance(env, dict) else {}
    browser_forced = bool(env.get("GOAT_XG_BROWSER_REQUIRED"))
    tier = "browser" if browser_forced else "non_browser_python_fetchers"
    return {
        "tier": tier,
        "browser_required": browser_forced,
        "dependency_named_before_board": True,
        "funnel_order": list(FUNNEL_ORDER),
        "statement": (
            "Expected goals dependency before board start: %s, sources "
            "in funnel order Understat, FotMob, Sofascore, FBref, "
            "football-data, then Google AI Mode gapfill only, never first."
            % tier),
    }


def _is_google_source(source):
    """True for any Google AI spelling, composite included."""
    text = re.sub(r"[^a-z0-9+]", "", str(source or "").lower())
    return ("googleai" in text or "aimode" in text
            or _source_key(source) == GAPFILL_SOURCE)


def _side_text(side, kind, source):
    """One side of the canonical verdict label, allowlist only."""
    kind = str(kind or "unavailable").strip().lower()
    kind = {"measured": "real", "proxy_shots": "proxy",
            "shots-proxy": "proxy", "copied": "mirrored"}.get(kind, kind)
    if kind == "google_ai" or _is_google_source(source):
        return ("%s Google AI Mode gapfill low confidence, "
                "weight 0.50, not measured" % side)
    src_key = _source_key(source)
    if src_key is None and isinstance(source, str) and "+" in source:
        parts = [_source_key(x) for x in source.split("+")]
        if parts and all(parts):
            src_key = parts[0]
    if src_key is None or kind not in WEIGHTS or kind == "unavailable":
        return "%s Not publicly available weight 0.00 not measured" % side
    measured = "measured" if kind == "real" else "not measured"
    return "%s %s from %s weight %.2f %s" % (
        side, kind, SURFACE_NAMES[src_key], WEIGHTS[kind], measured)


def verdict_label(verdict):
    """Canonical expected-goals sentence for one verdict.

    Inputs: verdict mapping with xg_kind/xg_source and optional
    per-side xg_home_kind/source, xg_away_kind/source.
    Outputs: identical sentence for report, Telegram, WhatsApp and
    dashboard. Google AI Mode is low confidence, never measured.
    Failures: malformed input renders unavailable, never raises.
    """
    v = verdict if isinstance(verdict, dict) else {}
    overall_kind = str(v.get("xg_kind") or "").strip().lower()
    if overall_kind == "google_ai" or _is_google_source(v.get("xg_source")) \
            or v.get("low_confidence") is True \
            or v.get("xg_low_confidence") is True:
        return "Expected goals data: %s." % _side_text(
            "basis", "google_ai", "google_ai")
    if v.get("xg_home_low_confidence") is True:
        v = dict(v, xg_home_kind="google_ai",
                 xg_home_source="google_ai")
    if v.get("xg_away_low_confidence") is True:
        v = dict(v, xg_away_kind="google_ai",
                 xg_away_source="google_ai")
    if v.get("xg_home_source") and _is_google_source(v.get("xg_home_source")) \
            and not v.get("xg_home_kind"):
        v = dict(v, xg_home_kind="google_ai")
    if v.get("xg_away_source") and _is_google_source(v.get("xg_away_source")) \
            and not v.get("xg_away_kind"):
        v = dict(v, xg_away_kind="google_ai")
    if v.get("xg_home_kind") or v.get("xg_away_kind"):
        # Explicit overall claim caps per-side: proxy/unavailable/
        # unknown-source overall never prints measured per side.
        if overall_kind and overall_kind not in ("real", "measured"):
            return "Expected goals data: %s." % _side_text(
                "basis", overall_kind, v.get("xg_source"))
        if overall_kind in ("real", "measured") and \
                _source_key(v.get("xg_source")) is None and not (
                    isinstance(v.get("xg_source"), str)
                    and "+" in v["xg_source"] and all(
                        _source_key(x)
                        for x in v["xg_source"].split("+"))):
            return "Expected goals data: %s." % _side_text(
                "basis", "unavailable", None)
        return "Expected goals data: %s; %s." % (
            _side_text("home", v.get("xg_home_kind"),
                       v.get("xg_home_source")),
            _side_text("away", v.get("xg_away_kind"),
                       v.get("xg_away_source")))
    kind = str(v.get("xg_kind") or "unavailable").strip().lower()
    if kind == "none":
        kind = "unavailable"
    return "Expected goals data: %s." % _side_text(
        "basis", kind, v.get("xg_source"))


def surface_verdict_label(surface, verdict):
    """Same canonical sentence on every surface, never reworded."""
    return verdict_label(verdict)
