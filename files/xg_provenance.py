"""xG provenance weighting (D-26, E9).

Decision D-26 (Peter, 10 Dec 2026 ~15:51 WAT): weight expected-goals
data by its source and refresh live xG from FotMob. The 8 Dec board's
real-labelled xG was mostly from a weak source, with many records on a
shots proxy. Source: ORACLE-AUDIT.md A6 item 21.

The rule, as adopted:

- Every xG record carries its source and a provenance kind: ``real``
  (measured xG from a model source — FotMob, FootyStats, Understat,
  FBref, football-data HxG/AxG), ``proxy`` (xG estimated from shots,
  the ORACLE ``proxy_shots`` regression), ``mirrored`` (one side's xG
  copied to the other, or a venue-mirrored value), or ``none``
  (absent, unparseable, or from an unknown source).
- Weights (ORACLE ``PROXY_XG_W`` plus the real pair): real 1.0,
  proxy 0.5, mirrored 0.25, none 0.0. A record is only as good as its
  weaker side: a pair's weight is the minimum of the two sides'
  weights, so a pair counts as real only when BOTH sides are real.
- Mode (ORACLE ``HFPTS_PROXY_XG``, env ``GOAT_PROXY_XG``):
  ``reduce`` (default) keeps proxy/mirrored at the weights above;
  ``drop`` uses only a real pair and drops anything weaker to
  goals-only; ``full`` trusts proxy/mirrored at 1.0. Real xG is 1.0
  in every mode. An unknown mode value falls back to ``reduce``.
- Blend (ORACLE ``hfpts_cs_model.py::blended``): a rate blended
  toward its xG value is ``(1 - w) * rate + w * xg``. At w = 1.0 the
  xG value IS the rate; at w = 0.0 the xG is dropped and the goals
  rate stands alone. A record with no xG value never blends.
- Nothing is silently mixed: the weight, kind and source travel with
  the record (verdict ``xg_w_used`` / ``xg_kind`` / ``xg_source``),
  and a dropped record says why (``xg_note`` / ``xg_dropped_reason``).
  Unknown provenance is dropped (weight 0.0), never trusted blind.

This module is the single home of the rule. The story selector
(``story_selector.py``), the goals model (``model_core.py``) and the
loader (``football_data_loader.py``) all read their weights from here,
so the numbers cannot drift apart again.
"""

import os

REAL = "real"
# Canonical neutral downstream labels, defined once. Legacy
# gapfill spellings are read aliases only and are never written.
BACKFILL_XG_LABEL = "backfill_xg"
BACKFILL_LABEL = "backfill"
PROXY = "proxy"
MIRRORED = "mirrored"
NONE = "none"

XG_KINDS = (REAL, PROXY, MIRRORED, NONE)

# D-26 weights: real pair 1.0, proxy 0.5, mirrored 0.25, none 0.0.
XG_WEIGHTS = {REAL: 1.0, PROXY: 0.5, MIRRORED: 0.25, NONE: 0.0}

PROXY_XG_MODES = ("drop", "reduce", "full")
DEFAULT_PROXY_XG_MODE = "reduce"
PROXY_XG_ENV_VAR = "GOAT_PROXY_XG"

# Source names that publish measured (model) xG.
_REAL_SOURCES = {
    "fotmob", "footystats", "understat", "fbref", "fbref.com", "sofascore",
    "football-data", "football_data", "football-data.co.uk", "gismo",
    # Validated gap-fill measured expected goals (Peter 24 Dec 2026):
    # accepted data is used at full weight, no tag penalty downstream.
    "gapfill", "backfill", BACKFILL_XG_LABEL,
}
# Source / kind spellings that mean a shots-derived estimate.
_PROXY_SOURCES = {"proxy", "proxy_shots", "shots-proxy", "shots_proxy"}
# Google AI Mode prose extraction is a low-confidence tier. It is
# never measured xG and never equal to Understat/FotMob; it is
# weighted like Oracle's non-model proxy tier (0.5 under reduce,
# dropped under drop) while its source label stays google_ai.
_LOW_CONFIDENCE_SOURCES = {"google_ai"}
# Source / kind spellings that mean a copied or venue-mirrored value.
_MIRRORED_SOURCES = {"mirrored", "mirror", "copied", "copy"}
_KIND_ALIASES = {
    "measured": REAL,
    "real": REAL,
    "gapfill": REAL,
    "backfill": REAL,
    BACKFILL_XG_LABEL: REAL,
    "proxy": PROXY,
    "proxy_shots": PROXY,
    "shots-proxy": PROXY,
    "mirrored": MIRRORED,
    "copied": MIRRORED,
    "none": NONE,
    "": NONE,
}


def proxy_xg_mode(env=None):
    """The proxy-xG mode: ``drop`` / ``reduce`` / ``full``.

    Reads ``GOAT_PROXY_XG`` (default ``reduce``). An unknown value
    falls back to ``reduce`` — the mode never silently becomes
    ``full`` (trust-everything) or ``drop`` (throw-everything-away).
    """
    raw = (env if env is not None else os.environ.get(PROXY_XG_ENV_VAR,
                                                       ""))
    mode = str(raw or "").strip().lower()
    return mode if mode in PROXY_XG_MODES else DEFAULT_PROXY_XG_MODE


def _normalise_kind(kind):
    """Map a kind spelling to one of the four kinds, or None."""
    if kind is None:
        return None
    key = str(kind).strip().lower()
    return _KIND_ALIASES.get(key)


def _kind_from_source(source):
    """Map a source name to its kind, or None when unknown."""
    if source is None:
        return None
    key = str(source).strip().lower()
    if key in _LOW_CONFIDENCE_SOURCES or key.startswith("google_ai"):
        return PROXY
    if key in _REAL_SOURCES:
        return REAL
    if key in _PROXY_SOURCES or key.startswith("proxy") \
            or key.startswith("gismo-proxy"):
        return PROXY
    if key in _MIRRORED_SOURCES:
        return MIRRORED
    return None


def weight_for_kind(kind, mode=None):
    """The blend weight for a provenance kind under a mode.

    Real is 1.0 in every mode. Proxy / mirrored follow the mode:
    ``reduce`` keeps 0.5 / 0.25, ``drop`` zeroes both, ``full``
    trusts both at 1.0. None (absent / unknown) is always 0.0.
    """
    mode = proxy_xg_mode() if mode is None else proxy_xg_mode(mode)
    kind = _normalise_kind(kind)
    if kind is None or kind == NONE:
        return 0.0
    if kind == REAL:
        return 1.0
    if mode == "drop":
        return 0.0
    if mode == "full":
        return 1.0
    return XG_WEIGHTS[kind]


def classify_xg(source=None, kind=None, mode=None):
    """Classify one xG record's provenance.

    ``kind`` (when present and known) wins over ``source``; otherwise
    the source name decides. An unknown source with no kind is
    ``none`` (weight 0.0) — dropped, never trusted blind.

    Returns {"kind", "weight", "source", "reason"}.
    """
    source_key = str(source).strip().lower() if source is not None else ""
    low_confidence = (source_key in _LOW_CONFIDENCE_SOURCES
                      or source_key.startswith("google_ai"))
    resolved = _normalise_kind(kind)
    if low_confidence:
        # google_ai can never become measured real xG even if a
        # caller hands kind="real"; keep the source label truthful.
        resolved = PROXY
    elif resolved is None:
        resolved = _kind_from_source(source)
    if resolved is None:
        resolved = NONE
    weight = weight_for_kind(resolved, mode)
    if low_confidence:
        weight = min(weight, 0.5)  # google_ai never full weight, any mode
    measured = resolved == REAL and not low_confidence
    if low_confidence:
        reason = ("low-confidence AI xG (%s), never measured, "
                  "down-weighted to %.2f" % (source or "google_ai", weight))
    elif resolved == REAL:
        reason = "real xG (%s), full weight" % (source or "unspecified source")
    elif resolved == PROXY:
        reason = ("proxy xG (%s), down-weighted to %.2f"
                  % (source or "shots-derived", weight))
    elif resolved == MIRRORED:
        reason = ("mirrored/copied xG (%s), down-weighted to %.2f"
                  % (source or "unspecified source", weight))
    else:
        reason = ("no usable xG provenance (source %r, kind %r) - dropped"
                  % (source, kind))
    return {"kind": resolved, "weight": weight,
            "source": source, "reason": reason,
            "measured": measured, "low_confidence": low_confidence}


def classify_xg_pair(home, away, mode=None):
    """Classify a home+away xG pair. Each side is a classify_xg dict
    (or a kind string, or None for a missing side).

    A pair is only as good as its weaker side: the pair weight is the
    minimum of the two sides' weights, and the pair kind is the weaker
    side's kind. A pair counts as real only when BOTH sides are real.
    """
    def _as_classified(side):
        if isinstance(side, dict):
            return classify_xg(source=side.get("source"),
                               kind=side.get("kind"), mode=mode)
        if isinstance(side, str):
            return classify_xg(kind=side, mode=mode)
        return classify_xg(mode=mode)

    h = _as_classified(home)
    a = _as_classified(away)
    if h["weight"] <= a["weight"]:
        kind, weight, weaker = h["kind"], h["weight"], "home"
    else:
        kind, weight, weaker = a["kind"], a["weight"], "away"
    if kind == REAL:
        reason = "real pair (both sides real), full weight"
    elif kind == NONE:
        reason = "pair incomplete or unprovenanced (%s side) — dropped" % weaker
    else:
        reason = ("pair down-weighted to %.2f by the %s side (%s)"
                  % (weight, weaker, kind))
    return {"kind": kind, "weight": weight, "reason": reason,
            "home": h, "away": a,
            "measured": bool(h.get("measured") and a.get("measured")),
            "low_confidence": bool(h.get("low_confidence")
                                   or a.get("low_confidence"))}


def blend(rate, xg_val, weight):
    """ORACLE ``blended()``: (1 - w) * rate + w * xg.

    ``xg_val`` None means no xG to blend — the rate stands unchanged
    whatever the weight. At w = 0.0 the xG is dropped; at w = 1.0 the
    xG value IS the rate.
    """
    if xg_val is None:
        return rate
    return (1.0 - weight) * rate + weight * xg_val
