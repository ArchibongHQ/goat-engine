#!/usr/bin/env python3
"""Generic adapter framework for blocked, keyed, paid and conflict sources.

One shape for every source that cannot lawfully run free today, so the day
a key, licence or owner decision lands, the source becomes consumable in
shadow without new plumbing. Rules enforced here, in code:

- Fail closed. A source is off by default, off under the kill switch, and
  off without its key. Key values are never read into output, only their
  presence is checked. Keys belong in the secure vault or the deployment
  secret store, named here by environment variable name only.
- No transport lives in this module. ``fetch`` only calls a transport the
  caller injects, and only when the source is available. Nothing here
  scrapes, logs in, or works around a block, paywall or rate limit.
- Conflict sources are never available as-is. Their compliant part runs
  through an existing route named as the substitute.
- The owner reversed the reference only rule on 21 December 2026.
  Consensus, prediction, and language model information sources vote
  as decision makers through decision_sources with named weights,
  provenance, and daily scoring. This adapter still fails closed for
  blocked, keyed, and conflict routes.
- A proxy is never relabelled measured or real. The kind a payload
  arrives with is the kind it keeps.
- Identity gate: the record must name the same Sportradar event id and
  the same two teams as the fixture. The fixture universe stays the one
  book already in use; no source here adds fixtures.
- Freshness gate: stale or future-dated records are rejected, with the
  reason kept. Absent data stays absent; nothing is invented.
- Shadow consumption: ``consume_shadow`` merges records into a copy of
  the packet under ``external_shadow``, computes a capped shadow goal
  delta, and logs the diff. It never mutates the packet, the pick, or
  any probability. ``affects_selections`` is False on every record.
  Promotion out of shadow is a separate owner decision after scored
  shadow days, and any promoted weight stays under the cap here.
- Under-direction and GG-No selections stay banned downstream; nothing
  in this module can create a selection at all.

Config shape (see external_sources_config.json): ``kill_switch`` bool,
``enabled`` mapping of source id to bool. Bring your own key: set the
named environment variable from your secret store, flip ``enabled`` for
that source, inject a lawful transport. That is the whole switch-on.
"""
import csv
import io
import math
import re
import unicodedata
from datetime import datetime, timezone

# disposition: BLOCKED-PETER | LAWFUL SUBSTITUTE |
#              CONFLICT-DO-NOT-WIRE-AS-IS | WIRE SHADOW-CONSUMED
# weight_cap: largest shadow weight this source may ever carry (0 for
# reference or prediction sources). max_age_days: freshness gate.
def _spec(disposition, family, packet_field, weight_cap, key_env=None,
          substitute="", owner_step="", conflict_rule="",
          reference_only=False, max_age_days=45):
    return {"disposition": disposition, "family": family,
            "packet_field": packet_field, "weight_cap": weight_cap,
            "key_env": key_env, "substitute": substitute,
            "owner_step": owner_step, "conflict_rule": conflict_rule,
            "reference_only": reference_only,
            "max_age_days": max_age_days}


_KAGGLE_STEP = ("Owner: provide Kaggle account access through the secure "
                "vault, or drop the downloaded CSV in the import folder; "
                "confirm the dataset licence allows this use.")
_KEY_STEP = ("Owner: approve any paid tier, then put the key in the "
             "secure vault under the named variable and enable the "
             "source in config.")
_LLM_SUB = "Existing Gemini and Helium route already wired for chat and briefing."
_ODDS_SUB = "Existing OddsPapi sharp reference route, closing-line use only."

REGISTRY = {
    # Credentialed Sportradar shells. Exact host and path are not in the
    # docs read, so no transport can be written from evidence yet.
    "gismo_sir_goal_minutes": _spec(
        "BLOCKED-PETER", "goal_timing", "external_shadow.goal_timing",
        0.15, key_env="SIR_TOKEN",
        owner_step="Owner: obtain a licensed SIR token through the "
                   "secure vault and confirm the exact query contract."),
    "gismo_sir_injuries": _spec(
        "BLOCKED-PETER", "injuries", "external_shadow.injuries",
        0.20, key_env="SIR_TOKEN",
        owner_step="Owner: obtain a licensed SIR token through the "
                   "secure vault and confirm the exact query contract."),
    # Browser interception and scrape routes that work around a block or
    # a signed header. Compliant part: the plain routes already in use.
    "fotmob_playwright_interception": _spec(
        "CONFLICT-DO-NOT-WIRE-AS-IS", "xg", "external_shadow.xg", 0.20,
        substitute="Plain FotMob route already in use; it returned 403 "
                   "on 20 Dec 2026 and stays blocked, not worked around.",
        conflict_rule="No bypass of 403, signed headers or bot checks."),
    "sofascore": _spec(
        "CONFLICT-DO-NOT-WIRE-AS-IS", "team_stats",
        "external_shadow.team_stats", 0.15,
        substitute="Gismo team stats plus FotMob and APWin shadow xG.",
        conflict_rule="Non-headless fingerprint route and odds fallback "
                      "break the no-bypass rule and the rule that "
                      "consensus is never a pick input."),
    "understat": _spec(
        "CONFLICT-DO-NOT-WIRE-AS-IS", "xg", "external_shadow.xg", 0.25,
        substitute="FotMob xG, football-data HxG and AxG, APWin shadow.",
        conflict_rule="Scrape route with unconfirmed licence; the "
                      "documented endpoint returns HTML, not JSON. "
                      "Wire only under a confirmed licence."),
    "transfermarkt_squad_value": _spec(
        "CONFLICT-DO-NOT-WIRE-AS-IS", "squad_value",
        "external_shadow.squad_value", 0.10,
        substitute="Kaggle Transfermarkt secondary import once licensed, "
                   "or ratings already in use.",
        conflict_rule="Live scrape with unconfirmed terms. Wire only "
                      "under a confirmed licence."),
    # Kaggle family: account or manual file drop, licence check first.
    "fbref_kaggle_csv": _spec(
        "BLOCKED-PETER", "xg", "external_shadow.xg", 0.20,
        key_env="KAGGLE_API_TOKEN", owner_step=_KAGGLE_STEP),
    "kaggle_player_scores": _spec(
        "BLOCKED-PETER", "player_stats", "external_shadow.player_stats",
        0.10, key_env="KAGGLE_API_TOKEN", owner_step=_KAGGLE_STEP),
    "kaggle_xg_ppda": _spec(
        "BLOCKED-PETER", "xg", "external_shadow.xg", 0.20,
        key_env="KAGGLE_API_TOKEN", owner_step=_KAGGLE_STEP),
    "kaggle_beat_the_bookie": _spec(
        "BLOCKED-PETER", "odds_history", "external_shadow.odds_history",
        0.0, key_env="KAGGLE_API_TOKEN", reference_only=True,
        max_age_days=3650,
        owner_step=_KAGGLE_STEP + " Series ends 2016, so history and "
                                  "backtest use only, never a pick input."),
    "kaggle_manual_injuries": _spec(
        "BLOCKED-PETER", "injuries", "external_shadow.injuries", 0.15,
        owner_step=_KAGGLE_STEP),
    "kaggle_manual_match_stats": _spec(
        "BLOCKED-PETER", "match_stats", "external_shadow.match_stats",
        0.15, owner_step=_KAGGLE_STEP),
    "kaggle_manual_odds_time_series": _spec(
        "BLOCKED-PETER", "odds_movement",
        "external_shadow.odds_movement", 0.0, reference_only=True,
        max_age_days=3650, owner_step=_KAGGLE_STEP),
    "kaggle_manual_reverse_line_movement": _spec(
        "BLOCKED-PETER", "odds_movement",
        "external_shadow.odds_movement", 0.0, reference_only=True,
        max_age_days=3650, owner_step=_KAGGLE_STEP),
    "kaggle_manual_ppda": _spec(
        "BLOCKED-PETER", "ppda", "external_shadow.ppda", 0.15,
        owner_step=_KAGGLE_STEP),
    "kaggle_manual_transfermarkt": _spec(
        "BLOCKED-PETER", "squad_value", "external_shadow.squad_value",
        0.10, owner_step=_KAGGLE_STEP),
    "kaggle_manual_spi": _spec(
        "BLOCKED-PETER", "ratings", "external_shadow.ratings", 0.10,
        max_age_days=3650, owner_step=_KAGGLE_STEP),
    # Lawful substitutes already wired; the named source stays optional.
    "football_data_org": _spec(
        "LAWFUL SUBSTITUTE", "results", "external_shadow.results", 0.10,
        key_env="FOOTBALL_DATA_API_KEY",
        substitute="football-data.co.uk CSVs already wired for results, "
                   "shots, corners, cards and HxG and AxG.",
        owner_step=_KEY_STEP),
    "fivethirtyeight_spi": _spec(
        "LAWFUL SUBSTITUTE", "ratings", "external_shadow.ratings", 0.10,
        substitute="beyondELO ratings already wired; SPI freshness is "
                   "unproven and the series may be stale.",
        owner_step="Owner: none for the substitute. SPI itself needs a "
                   "freshness and licence check before any use."),
    "the_odds_api_pinnacle": _spec(
        "LAWFUL SUBSTITUTE", "odds_reference",
        "external_shadow.odds_reference", 0.0, key_env="ODDS_API_KEY",
        reference_only=True, substitute=_ODDS_SUB, owner_step=_KEY_STEP),
    "claude_anthropic_analyst": _spec(
        "LAWFUL SUBSTITUTE", "verification",
        "external_shadow.verification", 0.0, key_env="ANTHROPIC_API_KEY",
        reference_only=True, substitute=_LLM_SUB, owner_step=_KEY_STEP),
    "openrouter_cascade": _spec(
        "LAWFUL SUBSTITUTE", "extraction", "external_shadow.extraction",
        0.0, key_env="OPENROUTER_API_KEY", reference_only=True,
        substitute=_LLM_SUB, owner_step=_KEY_STEP),
    "kimi_extraction": _spec(
        "LAWFUL SUBSTITUTE", "extraction", "external_shadow.extraction",
        0.0, key_env="KIMI_API_KEY", reference_only=True,
        substitute=_LLM_SUB, owner_step=_KEY_STEP),
    "resend_mail": _spec(
        "LAWFUL SUBSTITUTE", "delivery", "external_shadow.delivery",
        0.0, key_env="MAIL_API_KEY", reference_only=True,
        substitute="Telegram and WhatsApp delivery already wired.",
        owner_step=_KEY_STEP),
    "postgres_railway": _spec(
        "LAWFUL SUBSTITUTE", "storage", "external_shadow.storage", 0.0,
        reference_only=True,
        substitute="Neon Postgres already proven; local files stay the "
                   "pipeline store until a deploy decision is made.",
        owner_step="Owner: approve any Railway spend and deploy before "
                   "a database URL is provisioned through the vault."),
    # Keyed sharp odds: reference only even once keyed.
    "sharpapi": _spec(
        "BLOCKED-PETER", "odds_reference",
        "external_shadow.odds_reference", 0.0, key_env="SHARPAPI_IO_KEY",
        reference_only=True, substitute=_ODDS_SUB, owner_step=_KEY_STEP),
    "odds_api_io": _spec(
        "BLOCKED-PETER", "odds_reference",
        "external_shadow.odds_reference", 0.0,
        key_env="ODDS_API_IO_KEY", reference_only=True,
        substitute=_ODDS_SUB, owner_step=_KEY_STEP),
    "sportsgameodds": _spec(
        "BLOCKED-PETER", "odds_reference",
        "external_shadow.odds_reference", 0.0,
        key_env="SPORTS_GAMEODDS_KEY", reference_only=True,
        substitute=_ODDS_SUB, owner_step=_KEY_STEP),
    # Exchange and prediction routes: conflicts as pick inputs.
    "betfair_exchange": _spec(
        "CONFLICT-DO-NOT-WIRE-AS-IS", "odds_reference",
        "external_shadow.odds_reference", 0.0, reference_only=True,
        substitute="football-data closing odds and OddsPapi reference.",
        conflict_rule="Account-gated in standing rules; the public JSON "
                      "claim is unverified. Exchange prices are "
                      "reference only, never a pick input."),
    "perplexity_sonar": _spec(
        "CONFLICT-DO-NOT-WIRE-AS-IS", "previews_news",
        "external_shadow.previews_news", 0.0, key_env="PERPLEXITY_API_KEY",
        reference_only=True,
        substitute="RSS previews and the existing Gemini route for news.",
        conflict_rule="Platform predictions and leans are never pick "
                      "inputs. News text only, cross-verified, if keyed."),
    "openai_fixture_intel": _spec(
        "CONFLICT-DO-NOT-WIRE-AS-IS", "previews_news",
        "external_shadow.previews_news", 0.0, key_env="OPENAI_API_KEY",
        reference_only=True,
        substitute="RSS previews and the existing Gemini route for news.",
        conflict_rule="Fixture intel predictions are never pick inputs. "
                      "News text only, cross-verified, if keyed."),
}

SHADOW_DELTA_CAP = 0.15


def _norm(name):
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _parse_time(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def availability(source_id, env=None, config=None):
    """Fail-closed availability. Checks key presence, never its value."""
    spec = REGISTRY.get(source_id)
    if spec is None:
        return {"available": False, "reason": "unknown source"}
    env, config = env or {}, config or {}
    if spec["disposition"] == "CONFLICT-DO-NOT-WIRE-AS-IS":
        return {"available": False,
                "reason": "conflict: do not wire as-is; use substitute",
                "substitute": spec["substitute"]}
    if config.get("kill_switch"):
        return {"available": False, "reason": "kill switch on"}
    if not (config.get("enabled") or {}).get(source_id):
        return {"available": False,
                "reason": "disabled in config (default off)"}
    if spec["key_env"] and not env.get(spec["key_env"]):
        return {"available": False,
                "reason": "key missing: set %s from the secure vault"
                          % spec["key_env"]}
    return {"available": True, "reason": "enabled and keyed"}


def normalize_payload(source_id, payload, fixture, now=None):
    """Gate one payload into a shadow record, or reject with a reason."""
    spec = REGISTRY.get(source_id)
    if spec is None or not isinstance(payload, dict):
        return {"ok": False, "reason": "unknown source or payload shape"}
    now = now or datetime.now(timezone.utc)
    # Identity gate: same event id, same two teams. No fixture creation.
    if payload.get("event_id") and fixture.get("event_id") and \
            payload["event_id"] != fixture["event_id"]:
        return {"ok": False, "reason": "identity: event id mismatch"}
    for side in ("home", "away"):
        if payload.get(side) and fixture.get(side) and \
                _norm(payload[side]) != _norm(fixture[side]):
            return {"ok": False,
                    "reason": "identity: %s team mismatch" % side}
    if not payload.get("event_id") and not (
            payload.get("home") and payload.get("away")):
        return {"ok": False, "reason": "identity: no event id or teams"}
    # Freshness gate.
    as_of = _parse_time(payload.get("as_of"))
    if as_of is None:
        return {"ok": False, "reason": "freshness: missing as_of"}
    age_days = (now - as_of).total_seconds() / 86400.0
    if age_days < -0.05:
        return {"ok": False, "reason": "freshness: future dated"}
    if age_days > spec["max_age_days"]:
        return {"ok": False, "reason": "freshness: stale record"}
    # Numeric fields only; text families keep a bounded summary string.
    fields = {}
    for key, value in (payload.get("fields") or {}).items():
        try:
            num = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(num):
            fields[str(key)] = num
    kind = str(payload.get("kind") or "measured").lower()
    if kind not in ("measured", "proxy", "reference", "prediction",
                    "news", "rating", "history"):
        kind = "proxy"
    if spec["reference_only"]:
        kind = "reference" if kind == "measured" else kind
    weight = 0.0 if spec["reference_only"] or kind in (
        "reference", "prediction") else spec["weight_cap"]
    record = {
        "source": source_id, "family": spec["family"],
        "packet_field": spec["packet_field"],
        "disposition": spec["disposition"], "kind": kind,
        "xg_kind": kind if spec["family"] == "xg" else None,
        "fields": fields, "as_of": as_of.isoformat(),
        "event_id": fixture.get("event_id"),
        "weight": weight, "weight_cap": spec["weight_cap"],
        "reference_only": spec["reference_only"],
        "affects_selections": False, "shadow": True,
        "synthetic": bool(payload.get("synthetic")),
        "provenance": payload.get("provenance") or source_id,
    }
    return {"ok": True, "record": record}


def fetch(source_id, fixture, transport=None, env=None, config=None,
          now=None):
    """Fetch through a caller-injected lawful transport, fail closed."""
    state = availability(source_id, env=env, config=config)
    if not state["available"]:
        return {"ok": False, "reason": state["reason"], "record": None}
    if transport is None:
        return {"ok": False, "record": None,
                "reason": "no transport injected; adapter ready only"}
    payload = transport(source_id, fixture)
    return normalize_payload(source_id, payload, fixture, now=now)


def import_manual_csv(source_id, csv_text, fixture, now=None):
    """Manual file-drop import (Kaggle family). First matching row wins."""
    spec = REGISTRY.get(source_id)
    if spec is None:
        return {"ok": False, "reason": "unknown source"}
    rows = list(csv.DictReader(io.StringIO(csv_text or "")))
    for row in rows:
        if fixture.get("home") and row.get("home") and \
                _norm(row["home"]) != _norm(fixture["home"]):
            continue
        if fixture.get("away") and row.get("away") and \
                _norm(row["away"]) != _norm(fixture["away"]):
            continue
        fields = {k: v for k, v in row.items()
                  if k not in ("home", "away", "as_of", "event_id")}
        return normalize_payload(
            source_id,
            {"home": row.get("home"), "away": row.get("away"),
             "event_id": row.get("event_id"), "as_of": row.get("as_of"),
             "kind": row.get("kind") or "history", "fields": fields,
             "provenance": "manual file import: " + source_id},
            fixture, now=now)
    return {"ok": False, "reason": "identity: no matching row"}


def consume_shadow(packet, records):
    """Merge records into a packet copy and log the shadow diff.

    The capped delta is a measurement of what the data would move, for
    scored shadow comparison. It changes no probability and no pick.
    """
    merged = dict(packet or {})
    shadow = dict(merged.get("external_shadow") or {})
    diff_log, delta = [], 0.0
    for rec in records or []:
        if not rec or rec.get("affects_selections"):
            continue
        shadow.setdefault(rec["family"], []).append(rec)
        move = 0.0
        fields = rec.get("fields") or {}
        if rec["weight"] > 0 and "xg_for" in fields:
            base = float(merged.get("lambda_home") or 0.0) + \
                float(merged.get("lambda_away") or 0.0)
            move = rec["weight"] * (fields["xg_for"]
                                    + fields.get("xg_against", 0.0)
                                    - base) if base else 0.0
        delta += move
        diff_log.append({"source": rec["source"], "family": rec["family"],
                         "kind": rec["kind"], "weight": rec["weight"],
                         "shadow_move": round(move, 4),
                         "affects_selections": False})
    delta = max(-SHADOW_DELTA_CAP, min(SHADOW_DELTA_CAP, delta))
    merged["external_shadow"] = shadow
    return {"packet": merged, "shadow_goal_delta": round(delta, 4),
            "diff_log": diff_log, "affects_selections": False}
