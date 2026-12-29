"""Adapter around Oracle exactly as imported. Oracle itself is not changed.

Peter doctrine, 20 Dec 2026: Oracle works the way it was imported,
with no modifications and nothing changed. The only work allowed
around Oracle is the joining work that makes it work with GOAT as a
whole. This module is that joining work and nothing more.

The imported Oracle tree lives in the oracle_imported folder beside
this file, byte for byte as imported, with a manifest that records
the imported revision and the hash of every file. Before Oracle
runs, every hash is checked. If any file differs from the manifest,
Oracle does not run and the card names the fault, because a changed
Oracle is not Oracle as imported.

The adapter feeds Oracle its native inputs from the frozen bucket:
the native event shape with every market and exact price, the native
statistics blocks when the bucket carries them, and the football-data
features row when the bucket carries one. Missing features are named
honestly as missing data. Nothing is invented to fill a gap.

Oracle then runs in its own process, in its own tree, through the
same per fixture sequence its imported daily engine uses: price the
pool, annotate the flags, build the features row, analyse the
fixture, then let the story market selection replace the chosen leg.
The adapter reads Oracle's own chosen leg back. It does not score,
select, price, rank, pivot, or swap anything. If Oracle returns no
pick, that no pick and Oracle's own reason travel back unchanged.

The Arbiter then fact-checks and verifies the GOAT card and this
Oracle card and chooses whichever pick aligns best with the data, at
whatever odds GOAT or Oracle chose. The Arbiter does not meddle.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

import oracle_native_plumbing as plumbing

SCHEMA = "oracle-adapter-v1"
ORACLE_VERSION = "oracle-imported-40ddf8a"
_SECRET_KEY = re.compile(
    r"(?i)(secret|token|password|api[_-]?key|cookie|credential|auth)")


def oracle_root() -> str:
    """The imported Oracle tree. An environment override exists only
    so tests can point at a copied tree and prove the hash guard."""
    override = os.environ.get("ORACLE_IMPORTED_ROOT")
    if override:
        return override
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "oracle_imported")


def verify_manifest(root=None):
    """Check every imported file against its recorded hash.

    Returns a list of faults in plain words. An empty list means the
    tree is exactly as imported and Oracle may run. Any fault means
    Oracle must not run, because running a changed tree would break
    Peter's directive that Oracle works as imported.
    """
    root = root or oracle_root()
    manifest_path = os.path.join(root, "MANIFEST.json")
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as err:
        return ["imported Oracle manifest cannot be read: %s" % err]
    faults = []
    for relative, expected in sorted((manifest.get("files") or {}).items()):
        path = os.path.join(root, relative)
        try:
            with open(path, "rb") as handle:
                actual = hashlib.sha256(handle.read()).hexdigest()
        except OSError:
            faults.append("imported Oracle file is missing: %s" % relative)
            continue
        if actual != expected:
            faults.append(
                "imported Oracle file has been changed: %s" % relative)
    if not manifest.get("files"):
        faults.append("imported Oracle manifest records no files")
    return faults


def _strip_secrets(obj):
    # Secret named keys only. No list, string or depth truncation:
    # cutting allMarkets or a native block here is the deviation
    # the audit found, repeated one layer later.
    if isinstance(obj, dict):
        return {str(key): _strip_secrets(value)
                for key, value in obj.items()
                if not _SECRET_KEY.search(str(key))}
    if isinstance(obj, (list, tuple)):
        return [_strip_secrets(value) for value in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def native_event(fixture):
    """Build Oracle's native event from one frozen bucket fixture.

    When the bucket carries the native Oracle event exactly as it was
    acquired, that event travels unchanged apart from secret shaped
    keys, which never travel. Otherwise the adapter translates the
    bucket markets into the native allMarkets shape with the same
    market names, specifiers, outcomes, and exact prices, and names
    the statistics blocks that are missing instead of inventing them.
    """
    carried_missing = [str(row) for row in
                       fixture.get("oracle_missing_features") or []]
    native = fixture.get("oracle_native_event")
    if isinstance(native, dict) and native.get("odds"):
        event = _strip_secrets(native)
        if not event.get("kickoff_utc"):
            alias = (event.get("kickoff_wat") or event.get("kickoff")
                     or fixture.get("kickoff"))
            if alias:
                event["kickoff_utc"] = alias
        return event, carried_missing
    markets = []
    for market in fixture.get("raw_markets") or []:
        markets.append({
            "id": str(market.get("id") or ""),
            "name": market.get("market_name") or "",
            "desc": market.get("desc") or market.get("market_name") or "",
            "specifier": market.get("specifier") or None,
            "outcomes": [
                {"desc": outcome.get("outcome"),
                 "odds": outcome.get("odds")}
                for outcome in market.get("outcomes") or []],
        })
    stats = fixture.get("oracle_stats")
    missing = list(carried_missing)
    if not isinstance(stats, dict) or not stats:
        stats = {}
        missing.append(
            "Oracle native statistics blocks are missing from the "
            "frozen bucket, so Oracle reads the fixture with no "
            "sidecar statistics and says so in its own reason.")
    event = {
        "eventId": str(fixture.get("event_id") or ""),
        "home": fixture.get("home") or "",
        "away": fixture.get("away") or "",
        "league": fixture.get("league") or "",
        "kickoff_utc": fixture.get("kickoff") or "",
        "odds": {"allMarkets": markets},
        "stats": _strip_secrets(stats),
        "statscoverage": _strip_secrets(
            fixture.get("statscoverage") or {}),
    }
    if isinstance(fixture.get("oracle_xg"), dict):
        event["xg"] = _strip_secrets(fixture["oracle_xg"])
    for block in ("weather", "referee", "liveInjuries",
                  "oracle_fd_row"):
        if fixture.get(block):
            event[block] = _strip_secrets(fixture[block])
    carried = fixture.get("oracle_native_event")
    if isinstance(carried, dict):
        for block in ("weather", "referee", "liveInjuries", "xg",
                      "oracle_fd_row", "statscoverage"):
            if carried.get(block) and block not in event:
                event[block] = _strip_secrets(carried[block])
    return event, missing


def run_oracle(fixture, now_ts, timeout_s=180):
    """Run imported Oracle on one bucket fixture and read its pick back.

    The result always names what happened in plain words. A chosen
    leg is Oracle's own chosen leg, unchanged. No pick carries
    Oracle's own reason. A hash fault, a missing tree, or a failed
    process carries the named fault and no invented pick.
    """
    root = oracle_root()
    faults = verify_manifest(root)
    if faults:
        return {"status": "unavailable", "chosen": None,
                "no_bet_reason": "oracle_imported_changed",
                "reason": "Oracle did not run because the imported "
                          "tree does not match its recorded hashes: "
                          + "; ".join(faults[:5]),
                "missing_features": [], "warnings": faults,
                "oracle_version": ORACLE_VERSION}
    event, missing = native_event(fixture)
    payload = {
        "fixtures": [{
            "event": event,
            "fd_row": _strip_secrets(fixture.get("oracle_fd_row")),
        }],
        "now_ts": now_ts,
    }
    env = plumbing.oracle_env(
        os.path.join(tempfile.gettempdir(), "goat-oracle-pycache"),
        root=root)
    env["ORACLE_ANALYST"] = "off"
    with tempfile.TemporaryDirectory(prefix="oracle-adapter-") as store:
        env["ORACLE_D1_STORE"] = store
        env["ORACLE_D6_STORE"] = store
        try:
            proc = subprocess.run(
                [sys.executable, os.path.abspath(__file__), "--runner"],
                input=json.dumps(payload), capture_output=True,
                text=True, timeout=timeout_s, cwd=root, env=env)
        except (OSError, subprocess.TimeoutExpired) as err:
            return {"status": "unavailable", "chosen": None,
                    "no_bet_reason": "oracle_imported_failed",
                    "reason": "Imported Oracle could not run: %s" % err,
                    "missing_features": missing, "warnings": [],
                    "oracle_version": ORACLE_VERSION}
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-500:]
        return {"status": "unavailable", "chosen": None,
                "no_bet_reason": "oracle_imported_failed",
                "reason": "Imported Oracle failed and returned no "
                          "pick. The last words from its process "
                          "were: %s" % tail,
                "missing_features": missing, "warnings": [],
                "oracle_version": ORACLE_VERSION}
    try:
        results = json.loads(proc.stdout.strip().splitlines()[-1])
        result = results[0]
    except (ValueError, IndexError):
        return {"status": "unavailable", "chosen": None,
                "no_bet_reason": "oracle_imported_failed",
                "reason": "Imported Oracle returned output the adapter "
                          "could not read, so no pick was taken.",
                "missing_features": missing, "warnings": [],
                "oracle_version": ORACLE_VERSION}
    result["missing_features"] = missing + list(
        result.get("missing_features") or [])
    result["oracle_version"] = ORACLE_VERSION
    return result


def run_oracle_many(fixtures, now_ts, timeout_s=1800):
    """Run imported Oracle on many bucket fixtures in one process.

    One process matters on a full board, because importing the
    imported Oracle tree fixture by fixture would waste most of the
    morning. Each fixture still runs through the same imported
    sequence, and each result is read back unchanged.
    """
    root = oracle_root()
    faults = verify_manifest(root)
    if faults:
        return [run_oracle(fixture, now_ts) for fixture in fixtures]
    payload_fixtures = []
    missing_rows = []
    for fixture in fixtures:
        event, missing = native_event(fixture)
        payload_fixtures.append({
            "event": event,
            "fd_row": _strip_secrets(fixture.get("oracle_fd_row")),
        })
        missing_rows.append(missing)
    env = plumbing.oracle_env(
        os.path.join(tempfile.gettempdir(), "goat-oracle-pycache"),
        root=root)
    env["ORACLE_ANALYST"] = "off"
    with tempfile.TemporaryDirectory(prefix="oracle-adapter-") as store:
        env["ORACLE_D1_STORE"] = store
        env["ORACLE_D6_STORE"] = store
        proc = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--runner"],
            input=json.dumps({"fixtures": payload_fixtures,
                              "now_ts": now_ts}),
            capture_output=True, text=True, timeout=timeout_s,
            cwd=root, env=env)
    if proc.returncode != 0:
        return [run_oracle(fixture, now_ts) for fixture in fixtures]
    results = json.loads(proc.stdout.strip().splitlines()[-1])
    for result, missing in zip(results, missing_rows):
        result["missing_features"] = missing + list(
            result.get("missing_features") or [])
        result["oracle_version"] = ORACLE_VERSION
    return results


# ------------------------------------------------------------------
# Runner mode. This code runs inside the imported Oracle tree. It
# only calls imported Oracle functions, in the same per fixture order
# the imported daily engine calls them. It changes no Oracle file,
# no Oracle setting, and no Oracle decision.
# ------------------------------------------------------------------

def _jsonable(obj):
    # Readback is unchanged apart from secret named keys and JSON
    # shape. No depth or list truncation of Oracle output.
    if isinstance(obj, dict):
        return {str(key): _jsonable(value)
                for key, value in obj.items()
                if not _SECRET_KEY.search(str(key))}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(value) for value in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def _runner():
    payload = json.loads(sys.stdin.read())
    now_ts = payload.get("now_ts")
    rows = payload.get("fixtures") or []
    results = [_runner_one(row.get("event") or {}, row.get("fd_row"),
                           now_ts) for row in rows]
    sys.stdout.write(json.dumps(results) + "\n")


def _runner_one(event, fd_row, now_ts):
    import datetime as dt

    warnings = []

    from tools import hfpts_cs_model as cs_model
    from tools import hfpts_pool_v6 as pool
    from tools import hfpts_selection_engine as selection
    from tools import hfpts_stats_story as stats_story
    from tools import hfpts_story_market as story_market
    from tools import non_senior_rules as non_senior
    from tools import stats_sidecar_features as sidecar
    from tools import stats_story_gate as gate
    from tools.hfpts_calibration import load_maps

    try:
        from tools import hfpts_flags as flags_module
    except ImportError:
        flags_module = None

    root = os.getcwd()
    with open(os.path.join(root, "contract", "method_params.json"),
              encoding="utf-8") as handle:
        contract = json.load(handle)
    params = contract.get("slips") or {}
    cfg_stats = {key: value
                 for key, value in (params.get("stats") or {}).items()
                 if key != "_doc"}
    live = [story for story in (cfg_stats.get("live_stories") or [])
            if story in stats_story.STORIES]
    kickoff = selection.parse_ts(event.get("kickoff_utc"))
    date = kickoff.date().isoformat() if kickoff else None
    if story_market.enabled():
        suspended = {}
    else:
        state = gate.load_state(
            str(os.environ.get("HFPTS_STATS_STATE") or gate.STATE_PATH),
            today=date)
        suspended = {
            story: str((value or {}).get("reason") or "")
            for story, value in ((state or {}).get("suspended")
                                 or {}).items()
            if story in live}
    live = [story for story in live if story not in suspended]
    story_cal = gate.load_calibration(
        str(os.environ.get("HFPTS_STATS_CALIBRATION")
            or gate.CALIB_PATH), today=date)
    maps = load_maps(today=date)
    if maps is None:
        warnings.append(
            "Oracle calibration maps are missing or stale, so Oracle "
            "uses the plain de-vigged price, exactly as its imported "
            "engine does on such a day.")
    costs = (maps or {}).get("costs")
    cs_params = cs_model.load_params(
        str(os.environ.get("HFPTS_CS_MODEL") or cs_model.DEFAULT_OUT))
    if cs_params is None:
        warnings.append(
            "Oracle correct score model file is missing, so Oracle "
            "uses its imported default grid and league averages.")

    selections = pool.selections_v6(event)
    extra = pool.registry_sels_v6(
        event, {str(sel.get("mid")) for sel in selections},
        stats_story=True)
    extra_keys = {sel["key"] for sel in extra}
    selections = selections + extra
    cutoff = None
    if now_ts:
        cutoff = dt.datetime.fromtimestamp(
            float(now_ts), tz=dt.timezone.utc)
    legs = pool.price_event_v6(
        event, sels=selections, maps=maps, now_cut=cutoff,
        costs=costs, fd=fd_row, banned=set(), evidence=None)
    no_flags = {"d": None, "r": 0.0, "flags": [], "n_agree": 0,
                "n_red": 0}
    flag_errors = 0
    for leg in legs:
        if flags_module is not None:
            try:
                found = flags_module.flags_for_leg(event, leg, fd=fd_row)
                leg.update({
                    "d": found.get("d"),
                    "r": float(found.get("r") or 0.0),
                    "flags": list(found.get("flags") or []),
                    "n_agree": int(found.get("n_agree") or 0),
                    "n_red": int(found.get("n_red") or 0)})
            except Exception:
                flag_errors += 1
                leg.update(no_flags)
        else:
            leg.update(no_flags)
        if leg.get("key") in extra_keys:
            leg["stats_only"] = True
    if flag_errors:
        warnings.append(
            "Oracle flags failed on %d legs, so those legs carry no "
            "data chance, exactly as the imported engine records."
            % flag_errors)

    row, source = sidecar.pick_row(
        fd_row, event, int(cfg_stats.get("min_venue_n") or 5),
        None, kickoff)
    row = dict(row or {}, **sidecar.extras(event, kickoff))
    try:
        from tools.fetch_player_rates import fetch_player_rates
        from tools import market_registry as registry
        if any(str(market.get("id")) in registry.PLAYER_SHOTS
               for market in (event.get("odds") or {}).get(
                   "allMarkets") or []):
            players, why = fetch_player_rates(
                event.get("home") or "", event.get("away") or "",
                str(date), event.get("eventId"))
            row["player_rates"] = {"players": players, "reason": why}
        else:
            row["player_rates"] = {
                "players": [],
                "reason": "fixture lists no player-shots market"}
    except Exception as err:
        row["player_rates"] = {
            "players": [],
            "reason": "player rates failed: %s" % type(err).__name__}

    fixture_class, class_review = story_market.classify_fixture(event)
    analysis = stats_story.analyse_fixture(
        event, legs, row, params, cs_params, story_cal, maps)
    analysis["stats_src"] = source
    if story_market.enabled() and analysis.get("legs"):
        band = stats_story._cfg(params)[1]

        def usable(leg):
            if leg.get("p_stats") is None or leg.get(
                    "stats_skip_reason"):
                return False
            try:
                price = float(leg.get("odds"))
            except (TypeError, ValueError):
                return False
            return price > 1.0 and stats_story.in_band(leg, band)

        try:
            story_market.apply_to_analysis(
                event, analysis, selection.build_ctx, usable, live,
                top_min_odds=cfg_stats.get("top_min_odds", 1.19))
        except Exception as err:
            warnings.append(
                "Oracle story market selection failed (%s), so the "
                "imported engine keeps its earlier pick and reports "
                "the failure." % type(err).__name__)
    analysis["fixture_class"] = fixture_class
    analysis["class_review"] = class_review
    caveat = non_senior.CLASS_CAVEAT.get(fixture_class)
    if caveat:
        for leg in [*(analysis.get("story_legs") or []),
                    analysis.get("chosen") or {}]:
            if isinstance(leg.get("caveats"), list):
                if caveat not in leg["caveats"]:
                    leg["caveats"].append(caveat)
            elif leg and leg.get("caveats") is None:
                leg["caveats"] = [caveat]

    chosen = analysis.get("chosen")
    priced_keys = []
    for leg in analysis.get("legs") or []:
        book_as = leg.get("book_as") or {}
        if book_as.get("market_name"):
            priced_keys.append([
                book_as.get("market_name"),
                book_as.get("specifier") or ""])
    result = {
        "status": "pick" if chosen else "no_bet",
        "chosen": _jsonable(chosen),
        # Native chosen population plumbing: every analysed leg
        # (ladders read legs_all) and per-story legs travel back
        # unchanged, beside the live story list Oracle resolved.
        "legs": _jsonable(analysis.get("legs") or []),
        "story_legs": _jsonable(analysis.get("story_legs") or []),
        "live_stories": list(live),
        "no_bet_reason": analysis.get("no_bet_reason"),
        "story_scores": _jsonable(analysis.get("story_scores") or {}),
        "story_unscored": _jsonable(
            analysis.get("story_unscored") or {}),
        "coverage": _jsonable(analysis.get("coverage") or {}),
        "stats_src": source,
        "fixture_class": fixture_class,
        "priced_market_keys": priced_keys,
        "missing_features": [],
        "warnings": warnings,
    }
    return result


if __name__ == "__main__":
    if "--runner" in sys.argv:
        _runner()
    else:
        faults = verify_manifest()
        if faults:
            print("Imported Oracle tree does not match its manifest:")
            for fault in faults:
                print(" - " + fault)
            raise SystemExit(1)
        print("Imported Oracle tree matches its manifest exactly.")
