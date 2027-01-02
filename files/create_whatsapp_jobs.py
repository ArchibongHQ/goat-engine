#!/usr/bin/env python3
"""create_whatsapp_jobs.py — create the two WhatsApp runonce jobs as part
of the delivery step itself.

Usage (normal 06:00 delivery):
  python3 create_whatsapp_jobs.py --run-dir <run folder>
Usage (corrected / recovery board, supersedes a WITHHELD page):
  python3 create_whatsapp_jobs.py --run-dir <run folder> --corrected
      --board-at 2026-12-10T10:14:00 --fixtures-at 2026-12-10T10:15:00
Usage (REVISED / FRESH board, supersedes this morning's board):
  python3 create_whatsapp_jobs.py --run-dir <run folder> --revised
      --old-code "3 odds=ABC123" --old-code "100 odds=DEF456" ...
      --board-at <future> --fixtures-at <future> --feeling-lucky-at <future>
  (--old-code repeatable, one per superseded morning code, never the
  Feeling Lucky code; --revised and --corrected are mutually exclusive)
Usage (Feeling Lucky only, after board delivery; B20):
  python3 create_whatsapp_jobs.py --run-dir <run folder> \
      --feeling-lucky-only --feeling-lucky-at <future>
Usage (verify only, no writes):
  python3 create_whatsapp_jobs.py --run-dir <run folder> --verify-only

Creates, in the goal's crons/runonce/ directory:
  goat-board-whatsapp-<date>__runonce@<board-at>.md
      — the display-named report + codes text to the WhatsApp side chat
  goat-all-fixtures-whatsapp-<date>__runonce@<fixtures-at>.md
      — the all-fixtures file to the WhatsApp side chat

The job text is built from the run folder's own artifacts (codes.json
for codes/legs/odds, verdicts.json + fixtures.json for the counts,
slips_config.json for the board order) — the codes are read, never
minted, and nothing here books or sends; each created job SELF-RECORDS its
delivery in the ledger (F-320/F-336) immediately before its final
reply, so a fired job can never again read NEVER_ATTEMPTED. The
Feeling Lucky code is never included (same rule as the Telegram text).

Why this exists (standing fix, 9 Dec 2026): the 9 Dec corrected board
reached Telegram + main chat but never WhatsApp, because WhatsApp jobs
were created by hand in recovery and the recovery path had no WhatsApp
step. The delivery step now creates both jobs itself, immediately after
the Telegram send, for EVERY delivery — the normal 06:00 board and any
corrected / recovery board alike — and verifies both exist afterwards
(the wa-deliver checklist item). A delivery is not complete until all
three channels are covered.

Exit codes:
  0  both jobs created (or already verified, with --verify-only)
  1  hard failure: missing codes.json/verdicts.json, a job file already
     exists (refuses to clobber without --force), or verification failed
  2  partial: the board job was created and verified, but the
     all-fixtures job was NOT created because all_fixtures_<date>.html
     does not exist yet in the run folder. The board delivery proceeds
     (step 9B: the fixtures file never blocks the board); re-run this
     script once the file exists — it creates just the missing job —
     then close wa-deliver. Never fabricate a fixtures job for a file
     that does not exist.

Defaults: --date is the run folder's basename (YYYY-MM-DD); --board-at
is <date>T06:10:00 and --fixtures-at <date>T07:15:00, the normal
delivery times; --crons-dir defaults to the goal's crons/runonce/;
--run-dir defaults to $GOAT_RUN_DIR. An existing job file is never
overwritten unless --force is passed (a fired job cannot be
un-delivered by overwriting its file; --force is for a job that was
created but never fired, e.g. a WITHHELD board's job superseded by
the corrected board — check it did not fire before forcing).
"""
import argparse
import hashlib
import json
import re
import os
import shutil
import stat
import sys
import tempfile
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import booking_links
import delivery_deadline as dd
import reader_wording


def _atomic_write_text(path, text):
    """Write text to path through an exclusive temp inode plus replace.

    Why: a fixed temp name such as path + ".tmp" can be planted as a
    hardlink or symlink, and opening it for writing truncates the
    outside file it points at. mkstemp creates a fresh inode nobody
    else can pre-plant, and os.replace swaps it over the target name
    itself, so a planted link at either name is never written through.
    Existing target permission bits are preserved; a new file gets
    0o644. On failure the temp is unlinked and the error re-raised.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(dir=folder, prefix=".wa-jobs.",
                                    suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        try:
            _st = os.lstat(path)
            mode = (_st.st_mode & 0o777
                    if stat.S_ISREG(_st.st_mode) else 0o644)
        except OSError:
            mode = 0o644
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _clean_channel(text, surface="whatsapp", exact_values=()):
    """Whole channel wording proof (lane 119).

    Recorded reason text is rewritten into full words and the
    finished message is scanned whole before it can enter a
    job spec. Exact codes named by the producer and load
    links keep their exact bytes, because a code shape alone
    cannot tell a lower case code from a shorthand word.
    Anything banned remaining fails closed here, at the
    producer, never at send time.
    """
    return reader_wording.clean_and_scan_channel(
        text, surface, exact_values=exact_values)


def _known_codes(run_dir):
    """Every booked code part recorded for this run folder.

    Codes are read, never minted. A missing or unreadable
    codes file names no exact values, and the board payload
    builder then fails on its own missing codes proof.
    """
    try:
        data = load_json(os.path.join(run_dir, "codes.json"))
    except Exception:
        return []
    codes = data.get("codes", {}) if isinstance(data, dict) else {}
    parts = []
    for code in codes.values():
        if isinstance(code, str) and code:
            parts.extend(booking_links.split_codes(code))
    for slip in data.get("slips", []) if isinstance(data, dict) \
            else []:
        if isinstance(slip, dict) and isinstance(
                slip.get("code"), str) and slip["code"]:
            parts.extend(booking_links.split_codes(slip["code"]))
    valid = []
    for part in parts:
        try:
            valid.append(booking_links.validate_share_code(part))
        except ValueError:
            continue
    return valid
def _load_withheld_page():
    """Load the withheld_page.py beside this file, by path.

    A plain import can return a stale copy another module loaded
    from a different tree (live drift): the gate then runs old
    rules or crashes on a new signature. The sibling file is the
    version synced with this one; absence fails closed upstream.
    """
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "withheld_page.py")
    loaded = sys.modules.get("withheld_page")
    if loaded is not None and os.path.abspath(
            getattr(loaded, "__file__", "") or "") == path:
        return loaded
    try:
        spec = importlib.util.spec_from_file_location(
            "withheld_page", path)
        mod = importlib.util.module_from_spec(spec)
        # Register under the plain name: a private alias splits
        # WithheldPageUnsafeError identity, so callers catching the
        # imported class miss the sibling copy's raises.
        sys.modules["withheld_page"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None

_withheld_page = _load_withheld_page()  # fail closed in create()
DEFAULT_CRONS_DIR = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/crons/runonce")
WHATSAPP_CHAT_ID = "63900d8c-9e95-41f7-9cae-791f1141a763"
MAIN_CHAT_ID = "333a271d-42c3-4857-966f-3b789842441b"
ORIGINATING = ('{"chat_id":"%s","origin_provider":"main","chat_kind":"direct",'
               '"event_kind":"message","require_mention":false}' % MAIN_CHAT_ID)


def codes_leg_count(entry):
    """Booked leg count from a codes entry in either shape.

    New entries carry leg detail in legs and leg_detail, with the
    count in leg_count and booked_legs. Legacy entries carry the
    count in legs and may have no count fields. Order: leg_count
    int, booked_legs int, legs int, then the length of leg_detail
    or legs when either is an array. Booleans are not ints. The
    detail itself is never returned, so it cannot leak into a
    message, a scorecard cell or a log line. Local copy in each
    script: these files also run copied into a run folder, where
    a new shared import could be missing.
    """
    if not isinstance(entry, dict):
        return None
    for key in ("leg_count", "booked_legs", "legs"):
        value = entry.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    for key in ("leg_detail", "legs"):
        value = entry.get(key)
        if isinstance(value, list) and value:
            actual=[l for l in value if isinstance(l,dict) and any(isinstance(l.get(f),str) and l.get(f).strip() for f in ("fixture","event_id","eventId","market","market_name","outcome","selection"))]
            return len(actual) if len(actual)==len(value) else 0
    if isinstance(entry.get("leg_detail"), list) \
            or isinstance(entry.get("legs"), list):
        return 0
    return None


def _canon_leg_key(values):
    """Canonical leg identity, specifier folded like basket_contract.

    total=1.50, 1.5 and numeric 1.5 are one leg. Underscore and
    exponent spellings stay distinct, matching the contract.
    """
    vals = list(values or []) + [""] * 4
    text = [" ".join(str(v or "").split()).lower() for v in vals[:4]]
    raw = text[2].rsplit("=", 1)[-1].strip()
    if re.fullmatch(r"[+-]?\d+(\.\d+)?", raw):
        from decimal import Decimal
        number = Decimal(raw)
        text[2] = "0" if number == 0 else format(number.normalize(), "f")
    return tuple(text)

def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fmt_odds(value):
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def board_order(config, codes_slips, codes_dict):
    """Slip display names in board order (config board_order first,
    then any code entry the config does not list, in file order)."""
    order = []
    try:
        order = list((config.get("global") or {}).get("board_order") or [])
    except AttributeError:
        order = []
    names = [s.get("category") for s in codes_slips
             if isinstance(s, dict) and s.get("category")]
    # F-354: slips carry snake_case categories + display_name, while
    # codes{} is keyed by display name -- the same slip under two
    # names. A codes key matching a slip's display_name is that slip,
    # never a second line (13 Dec duplicated every slip with '? legs').
    display_to_category = {
        s["display_name"]: s["category"] for s in codes_slips
        if isinstance(s, dict) and s.get("display_name")
        and s.get("category")}
    for name in list(codes_dict.keys()):
        if name not in names and name not in display_to_category:
            names.append(name)
    order = [display_to_category.get(n, n) for n in order]
    ordered = [n for n in order if n in names]
    ordered += [n for n in names if n not in ordered]
    return ordered


def slip_lines(run_dir, date_str):
    """The '- <Slip>: <CODE> — N legs @odds' lines, in board order.

    Unbooked slips (empty code in codes.json, or absent from the slips
    list) are listed as 'unbooked — no code', with the booking error
    appended when the booking file records one — never silently dropped.
    """
    codes_data = load_json(os.path.join(run_dir, "codes.json"))
    codes = codes_data.get("codes", {}) if isinstance(codes_data, dict) else {}
    slips = codes_data.get("slips", []) if isinstance(codes_data, dict) else []
    by_category = {}
    for item in slips:
        if isinstance(item, dict):
            by_category.setdefault(item.get("category"), []).append(item)
    config = {}
    config_path = os.path.join(run_dir, "slips_config.json")
    if os.path.exists(config_path):
        try:
            config = load_json(config_path)
        except ValueError:
            config = {}
    else:
        live_config = os.path.join(HERE, "slips_config.json")
        if os.path.exists(live_config):
            config = load_json(live_config)
    booking = {}
    booking_path = os.path.join(run_dir, f"booking_{date_str}.json")
    if os.path.exists(booking_path):
        try:
            booking = load_json(booking_path).get("slips", {}) or {}
        except ValueError:
            booking = {}
    lines = []
    seen_basket = False
    order = board_order(config, slips, codes)
    if any("singlesbasket" in re.sub(r"[^a-z0-9]", "", " ".join(
            str(e.get(f) or "") for f in
            ("category", "key", "name", "display_name", "displayName",
             "slip_key", "slipKey", "row_id", "rowId", "subentry_id",
             "subentryId")).lower())
           for rows in by_category.values() for e in rows):
        basket_cats = {cat for cat, rows in by_category.items()
                       if any("singlesbasket" in re.sub(
                           r"[^a-z0-9]", "", " ".join(
                               str(e.get(f) or "") for f in
                               ("category", "key", "name", "display_name",
                                "displayName", "slip_key", "slipKey",
                                "row_id", "rowId", "subentry_id",
                                "subentryId")).lower()) for e in rows)}
        basket_aliases = {str(e.get(f)) for rows in by_category.values()
                          for e in rows if e.get("category") in basket_cats
                          for f in ("category", "key", "name", "display_name",
                                    "displayName", "slip_key", "slipKey",
                                    "row_id", "rowId", "subentry_id",
                                    "subentryId") if e.get(f)}
        order = ["singles_basket"] + [n for n in order
                                      if n not in basket_cats
                                      and re.sub(r"[^a-z0-9]", "", str(n).lower())
                                      not in {re.sub(r"[^a-z0-9]", "", a.lower())
                                              for a in basket_aliases}
                                      and "singlesbasket" not in re.sub(
                                          r"[^a-z0-9]", "", str(n).lower())]
    for raw_name in order:
        norm_name = re.sub(r"[^a-z0-9]", "", str(raw_name).lower())
        name = "singles_basket" if "singlesbasket" in norm_name else raw_name
        if name == "singles_basket":
            if seen_basket:
                continue
            seen_basket = True
            entries = [e for cat, rows in by_category.items()
                       for e in rows
                       if "singlesbasket" in re.sub(
                           r"[^a-z0-9]", "", " ".join(
                               str(e.get(f) or cat or "") for f in
                               ("category", "key", "name", "display_name",
                                "displayName", "slip_key", "slipKey",
                                "row_id", "rowId", "subentry_id",
                                "subentryId")).lower())]
            for e in entries:
                _normcat = re.sub(r"[^a-z0-9]+", "_", str(e.get("category") or "").strip().lower())
                m = re.fullmatch(r"singles_basket_(\d+)", _normcat) or re.search(r"(\d+)$", str(e.get("category") or ""))
                if m and e.get("subentry_index") is None:
                    e = {**e, "subentry_index": int(m.group(1))}
            flat = []
            for e in entries:
                if e.get("subentries"):
                    continue
                _normcat = re.sub(r"[^a-z0-9]+", "_", str(e.get("category") or "").strip().lower())
                m = re.fullmatch(r"singles_basket_(\d+)", _normcat) or re.search(r"(\d+)$", str(e.get("category") or ""))
                idx = e.get("subentry_index")
                if idx is None:
                    idx = e.get("subentryIndex")
                if idx is None and m:
                    idx = int(m.group(1))
                flat.append({**e, "_category_index": int(m.group(1)) if m else None,
                             "subentry_index": idx,
                             "subentry_id": e.get("subentry_id") if e.get("subentry_id") is not None else e.get("subentryId") if e.get("subentryId") is not None else ("singles_basket:%02d" % idx if m and isinstance(idx, int) else None)})
            if flat:
                entries = [e for e in entries if e.get("subentries")] + [
                    {"category": name, "status": "BOOKED",
                     "subentries": flat}]
        else:
            entries = by_category.get(name) or []
        # Basket subentries each emit their own line and code.
        # Parent codes map fallback never resurrects a stale
        # combined basket code on a named exception subentry.
        nested = []
        for parent in entries if name == "singles_basket" else []:
            _pstatus = parent.get("status")
            _pstate = parent.get("state")
            _eligible = isinstance(_pstatus, str) and _pstatus.strip().lower() in ("booked", "short", "short_shipped")
            _excepted = (_pstate is not None and (not isinstance(_pstate, str) or _pstate.strip().lower() != "bookable"))
            if _excepted or (parent.get("subentries") and not _eligible):
                if any(e.get("subentries") for e in entries):
                    nested = []
                    break
                continue
            subs = parent.get("subentries") or []
            _pnums = set()
            for _f in ("category", "key", "slip_key", "slipKey", "row_id", "rowId", "name", "display_name", "displayName", "id", "slip_id", "slipId", "subentry_id", "subentryId"):
                _v = parent.get(_f)
                if isinstance(_v, str):
                    _m3 = re.fullmatch(r"_?(?:featured12_?)?singles_?basket_?(\d+)_?", re.sub(r"[^a-z0-9]+", "_", _v.strip().lower()))
                    if _m3:
                        _pnums.add(int(_m3.group(1)))
            if _pnums:
                _cidx = None
                if isinstance(subs, list) and len(subs) == 1 and isinstance(subs[0], dict):
                    _cidx = subs[0].get("subentry_index")
                    if _cidx is None:
                        _cidx = subs[0].get("subentryIndex")
                if len(_pnums) != 1 or _cidx not in _pnums:
                    nested = []
                    break
            if not isinstance(subs, list) \
                    or any(not isinstance(x, dict) for x in subs) \
                    or len(subs) > 10 or len(nested) + len(subs) > 10:
                nested = []
                break
            for sub in subs:
                _nums = set()
                for _f in ("category", "key", "slip_key", "slipKey", "row_id", "rowId", "name", "display_name", "displayName", "id", "slip_id", "slipId"):
                    _v = sub.get(_f)
                    if isinstance(_v, str):
                        _m2 = re.fullmatch(r"_?(?:featured12_?)?singles_?basket_?(\d+)_?", re.sub(r"[^a-z0-9]+", "_", _v.strip().lower()))
                        if _m2: _nums.add(int(_m2.group(1)))
                _cm = type("M", (), {"group": lambda self, i, n=_nums: str(n.pop() if len(n) == 1 else -1)})() if _nums else None
                nested.append({**sub, "category": name,
                               "_category_index": int(_cm.group(1)) if _cm else sub.get("_category_index"),
                               "subentry_id": sub.get("subentry_id")
                               if sub.get("subentry_id") is not None
                               else sub.get("subentryId"),
                               "display_name": parent.get("display_name") or name,
                               "combined_odds": sub.get("combined_odds")})
        if name == "singles_basket":
            ids = [str(e.get("subentry_id")) for e in nested]
            codes_seen = [e.get("code") for e in nested if e.get("code") is not None]
            if any(not isinstance(c, str) or not re.fullmatch(r"[A-Z0-9]{6}", c) for c in codes_seen):
                nested = []
                codes_seen = [c for c in codes_seen if isinstance(c, str)]
            indexes = []
            for e in nested:
                idx = e.get("subentry_index")
                if idx is None:
                    idx = e.get("subentryIndex")
                if idx is not None:
                    indexes.append(idx)
            leg_keys = []
            leg_invalid = False
            for e in nested:
                _sstatus = e.get("status")
                if e.get("code") and _sstatus is not None and (not isinstance(_sstatus, str) or _sstatus.strip().lower() not in ("booked", "short", "short_shipped")):
                    leg_invalid = True
                if e.get("leg_count") not in (None, 1) or isinstance(e.get("leg_count"), bool) or e.get("booked_legs") not in (None, 1) or isinstance(e.get("booked_legs"), bool):
                    leg_invalid = True
                if isinstance(e.get("legs"), list) and not e.get("legs") and e.get("code"):
                    leg_invalid = True
                if isinstance(e.get("legs"), bool) or (isinstance(e.get("legs"), int) and e.get("legs") != 1):
                    leg_invalid = True
                _state = e.get("state")
                _targets = [e.get(f) for f in ("alias_target", "aliasTarget", "alias_of", "aliasOf") if e.get(f) is not None]
                if _state not in ("bookable", "alias") and e.get("code"):
                    leg_invalid = True
                if e.get("code") and _state == "bookable" and _targets:
                    leg_invalid = True
                if e.get("code") and _state == "alias" and (not _targets or any(not isinstance(t, str) or not re.fullmatch(r"(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])", t) or t == e.get("subentry_id") for t in _targets) or len(set(_targets)) != 1):
                    leg_invalid = True
                if e.get("subentry_id") is not None and e.get("subentryId") is not None and e.get("subentry_id") != e.get("subentryId"):
                    leg_invalid = True
                if e.get("subentry_index") is not None and e.get("subentryIndex") is not None and e.get("subentry_index") != e.get("subentryIndex"):
                    leg_invalid = True
                _catidx = e.get("_category_index")
                _nums = set()
                if _catidx is not None:
                    _nums.add(_catidx)
                for _f in ("category", "key", "slip_key", "slipKey", "row_id", "rowId", "name", "display_name", "displayName", "id", "slip_id", "slipId"):
                    _v = e.get(_f)
                    if isinstance(_v, str):
                        _norm = re.sub(r"[^a-z0-9]+", "_", _v.strip().lower())
                        _mm = re.fullmatch(r"_?(?:featured12_?)?singles_?basket_?(\d+)_?", _norm)
                        if _mm:
                            _nums.add(int(_mm.group(1)))
                if len(_nums) > 1:
                    _catidx = -1
                elif _nums:
                    _catidx = _nums.pop()
                _effidx = e.get("subentry_index") if e.get("subentry_index") is not None else e.get("subentryIndex")
                if _catidx is not None and (_effidx is None or _catidx != _effidx
                        or not isinstance(_sstatus, str)
                        or _sstatus.strip().lower() not in ("booked", "short", "short_shipped")):
                    leg_invalid = True
                _idx = e.get("subentry_index")
                if _idx is None:
                    _idx = e.get("subentryIndex")
                if e.get("code") and (not isinstance(_idx, int) or isinstance(_idx, bool)
                        or e.get("subentry_id") != "singles_basket:%02d" % _idx):
                    leg_invalid = True
                legs = e.get("legs")
                _lid = e.get("leg_identity")
                if _lid is not None and not (isinstance(_lid, (list, tuple)) and len(_lid) == 4 and all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in _lid)):
                    leg_invalid = True
                if isinstance(legs, list) and legs:
                    if len(legs) != 1:
                        leg_invalid = True
                    for leg in legs:
                        if isinstance(leg, dict):
                            def _part(*fields):
                                values = []
                                for field in fields:
                                    if field not in leg or leg.get(field) in (None, ""):
                                        continue
                                    value = leg.get(field)
                                    if not isinstance(value, (str, int)) or isinstance(value, bool):
                                        return None
                                    text = str(value).strip().lower()
                                    if text:
                                        values.append(text)
                                if not values:
                                    return ""
                                return values[0] if all(x == values[0] for x in values) else None
                            event = _part("event_id", "eventId") if ("event_id" in leg or "eventId" in leg) else _part("fixture", "game")
                            key = (event, _part("market", "market_name", "marketName"),
                                   _part("specifier"), _part("outcome", "selection"))
                            if any(x is None for x in key):
                                leg_invalid = True
                            leg_keys.append(_canon_leg_key(key))
                        elif isinstance(leg, (list, tuple)) and all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in leg):
                            leg_keys.append(_canon_leg_key(leg))
                        else:
                            leg_invalid = True
                    if _lid is not None and leg_keys and _canon_leg_key(_lid) != leg_keys[-1]:
                        leg_invalid = True
                elif e.get("legs") is not None:
                    leg_invalid = True
                elif isinstance(e.get("leg_identity"), (list, tuple)) and all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in e["leg_identity"]):
                    leg_keys.append(_canon_leg_key(e["leg_identity"]))
                elif e.get("leg_identity") is not None:
                    leg_invalid = True
                elif e.get("code"):
                    leg_invalid = True
            if any(len(k) != 4 or not k[0] or not k[1] or not k[3]
                   for k in leg_keys):
                leg_invalid = True
            if len(indexes) != len(nested):
                leg_invalid = True
            if len(ids) != len(set(ids)) \
                    or len(codes_seen) != len(set(codes_seen)) \
                    or len(indexes) != len(set(map(repr, indexes))) \
                    or leg_invalid \
                    or len(leg_keys) != len(set(leg_keys)) \
                    or any(isinstance(i, bool) or not isinstance(i, int)
                           or i < 1 or i > 10 for i in indexes):
                nested = []
            queue = nested
            if not queue:
                queue = [{"category": name, "state": "named_exception",
                          "empty_reason": "Singles Basket subentries gated or over cap. No code."}]
        else:
            queue = [entries[0] if entries else {}]
        for entry in queue:
            code = entry.get("code") if entry.get("state") in ("bookable", "alias") or (name != "singles_basket" and entry.get("state") is None) else ""
            code = code or ("" if name == "singles_basket"
                            or entry.get("state") in ("named_exception", "lawful_empty")
                            else codes.get(name) or "")
            _count = codes_leg_count(entry)
            if code and _count is not None and 1 <= _count <= 50:
                legs = _count if _count is not None else "?"
                odds = fmt_odds(entry.get("combined_odds")) if entry.get("combined_odds") is not None else "?"
                # F-351: achieved-odds display name, never the internal
                # category / target name over a sub-band slip.
                heading = entry.get("display_name") or name
                if entry.get("subentry_id"):
                    heading = "%s %s" % (heading, entry["subentry_id"])
                line = (f"- {heading}: "
                        f"{booking_links.codes_text(code, entry.get('loadUrl'))}"
                        f" - {legs} legs @{odds}")
                if entry.get("shortfall"):
                    line += f" - {entry['shortfall']}"
                lines.append(line)
            else:
                # F-344: empty_reason verbatim, never generic unbooked text.
                reason = entry.get("empty_reason")
                if not reason:
                    try:
                        slips_doc = load_json(os.path.join(run_dir, "slips.json"))
                        for s in slips_doc.get("slips", []):
                            if s.get("category") == name or s.get("name") == name:
                                reason = s.get("empty_reason"); break
                    except Exception:
                        pass
                if reason:
                    lines.append(f"- {name}: {reason}")
                else:
                    err = ""
                    b = booking.get(name)
                    if isinstance(b, dict) and b.get("error"):
                        err = f" ({b['error']})"
                    lines.append(f"- {name}: unbooked - no code{err}")
    if not lines:
        raise ValueError("codes.json carries no slips to list")
    return lines


def counts(run_dir):
    """(n_fixtures, n_selections, n_no_bets) from the run folder."""
    verdicts_data = load_json(os.path.join(run_dir, "verdicts.json"))
    verdicts = (verdicts_data.get("verdicts") if isinstance(verdicts_data, dict)
                else verdicts_data)
    if not isinstance(verdicts, list):
        raise ValueError("verdicts.json has no verdicts list")
    n_sel = sum(1 for v in verdicts
                if isinstance(v, dict) and v.get("verdict") == "SELECTION")
    # Fixtures = analysed fixtures (verdicts). fixtures.json is the
    # wider inventory and includes fixtures never analysed (17 Dec
    # 2026: inventory 87, analysed 83); using it printed a count
    # that did not add up with selections plus no-bets.
    return len(verdicts), n_sel, len(verdicts) - n_sel


def day_label(date_str):
    y, m, d = map(int, date_str.split("-"))
    dt = date(y, m, d)
    return f"{dt.strftime('%A')} {dt.day} {dt.strftime('%b')}"


def display_copy(run_dir, date_str, src_name, kind):
    """FILENAME RULE (6 Dec, re-broken 15 Dec): attachments carry the
    full display name on every channel, never bare report.html /
    all_fixtures_<date>.html (WhatsApp showed just "Report").
    Copy (same bytes) to the display name and return that path."""
    y, m, d = map(int, date_str.split("-"))
    dt = date(y, m, d)
    name = (f"G.O.A.T. {kind} - {dt.strftime('%A')} - "
            f"{dt.day}-{dt.month}-{dt.year}.html")
    src = os.path.join(run_dir, src_name)
    dst = os.path.join(run_dir, name)
    if os.path.exists(src) and os.path.abspath(src) != os.path.abspath(dst):
        shutil.copyfile(src, dst)
    return dst


def job_file(crons_dir, job_id, at):
    return os.path.join(crons_dir, f"{job_id}__runonce@{at}.md")


def render_job(job_id, title, at, body):
    return (
        "---\n"
        f"id: {job_id}\n"
        f"title: {title}\n"
        "enabled: true\n"
        "owner: goal:daily-oracle-report-pipeline\n"
        "mode: task\n"
        "schedule:\n"
        "  kind: runonce\n"
        "  timezone: Africa/Lagos\n"
        f"  at: {at}\n"
        "delivery:\n"
        f"  - chat_id: {WHATSAPP_CHAT_ID}\n"
        "metadata:\n"
        "  tags: [cron:exact-time]\n"
        f"  originating_chat_context_json: '{ORIGINATING}'\n"
        "  presentation_locale: en-US\n"
        "---\n"
        f"{body}\n"
    )


def write_job(crons_dir, job_id, at, title, body, force):
    path = job_file(crons_dir, job_id, at)
    if os.path.exists(path) and not force:
        raise FileExistsError(
            f"job file already exists (refusing to clobber; pass --force "
            f"only if it never fired): {path}")
    os.makedirs(crons_dir, exist_ok=True)
    _atomic_write_text(path, render_job(job_id, title, at, body))
    # Dedupe (19 Dec 2026): one definition per job id. A re-created
    # job at a later time supersedes the earlier file; leaving both
    # made stale earlier-time definitions look registerable again.
    for name in os.listdir(crons_dir):
        if name.startswith(job_id + "__runonce@") and \
                os.path.join(crons_dir, name) != path:
            os.remove(os.path.join(crons_dir, name))
    return path


def verify_jobs(crons_dir, date_str):
    """(board_found, fixtures_found): the wa-deliver check, on disk."""
    try:
        names = os.listdir(crons_dir)
    except OSError:
        return False, False
    board = any(n.startswith(f"goat-board-whatsapp-{date_str}__runonce@")
                for n in names)
    fx = any(n.startswith(f"goat-all-fixtures-whatsapp-{date_str}__runonce@")
             for n in names)
    return board, fx


def feeling_lucky_job_id(date_str, revised=False):
    return (f"goat-feeling-lucky-whatsapp-{date_str}"
            + ("-revised" if revised else ""))


def feeling_lucky_job_exists(crons_dir, date_str, revised=False):
    try:
        names = os.listdir(crons_dir)
    except OSError:
        return False
    return any(
        n.startswith(feeling_lucky_job_id(date_str, revised)
                     + "__runonce@")
        for n in names)


LEDGER_CLI = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files/"
    "delivery_ledger.py")


def self_record_instruction(date_str, job_id, artifact, source_file=None):
    """F-336: the job records its own delivery (F-320 evidence) just
    before the final reply -- the reply IS the delivery, so recording
    after it is impossible and recording by a later coordinator was
    exactly what was forgotten on 12 Dec (WhatsApp board/all-fixtures/
    feeling_lucky all delivered, all NEVER_ATTEMPTED). Identical
    evidence deduplicates in the ledger, so a re-fired job is safe.

    The evidence carries the artifact sha256 when the source file
    exists at job creation (14 Dec 2026): a revised board reuses the
    morning job id, so job-id-only evidence was identical to the
    morning entry and the revised self-record deduplicated against
    it. With the hash in the evidence, morning and revised evidence
    differ; the ledger's content-hash dedupe check is the second
    guard when the file is not yet on disk here."""
    src = f" --source-file {source_file}" if source_file else ""
    digest = ""
    if source_file and os.path.isfile(source_file):
        with open(source_file, "rb") as f:
            digest = ("; artifact sha256:"
                      + hashlib.sha256(f.read()).hexdigest())
    return (
        "Before your final reply, record this delivery in the ledger "
        "(F-320 self-record; identical evidence deduplicates): run "
        f"`python3 {LEDGER_CLI} record-delivery --run-date {date_str} "
        f"--channel whatsapp:{WHATSAPP_CHAT_ID} --artifact {artifact} "
        f'--evidence "whatsapp job {job_id} fired; final reply is the '
        f'delivery{digest}"{src}`. Then verify it landed: run '
        f"`python3 {LEDGER_CLI} completeness --run-date {date_str} "
        "--expect-channel whatsapp` and check this artifact is no "
        "longer named missing (F-351: WhatsApp deliveries went "
        "unrecorded on fire). If the record or completeness check "
        "fails, retry the record once, then say so in one line "
        "after the message; never resend because of it.\n")


def ledger_fields(date_str, job_id, artifact, source_file=None):
    """Structured ledger data for the specs file (17 Dec 2026).

    The specs file is pure data: delivery text, attachment path and
    these ledger fields. Imperative instructions live only in the
    cron body, never mixed into the data file a reader must open."""
    digest = ""
    if source_file and os.path.isfile(source_file):
        with open(source_file, "rb") as f:
            digest = ("; artifact sha256:"
                      + hashlib.sha256(f.read()).hexdigest())
    return {"run_date": date_str,
            "channel": f"whatsapp:{WHATSAPP_CHAT_ID}",
            "artifact": artifact,
            "evidence": (f"whatsapp job {job_id} fired; final reply "
                         f"is the delivery{digest}"),
            "source_file": source_file}


def timing_guard(run_dir, job_id, payload, specs_path):
    """Slice E2 (19 Dec 2026): no premature missing line.

    A board job firing at 06:10 (all-fixtures at 07:15) while the
    pipeline is still running must wait and recheck, not tell
    WhatsApp the board is missing. Board deadline 07:05 WAT,
    all-fixtures 07:30 WAT, recheck every 5 minutes. A withheld
    notice is a real result, so it sends at once at any time.
    Feeling Lucky and any other job carry no guard."""
    date_str = payload["ledger"]["run_date"]
    # FA (19 Dec 2026): exact clause first, word for word the
    # text the 06:05 enforcement job prepends, so a generated
    # dated body is guarded at birth and the 06:10 race window
    # cannot leave it unguarded. Enforcement stays as backup.
    if job_id.startswith("goat-board-whatsapp-"):
        deadline = "07:05"
        clause = (
            "Timing guard: do not send a missing or not shipped "
            "line before 07:05 WAT. If the board is not shipped "
            f"at 06:10 WAT and no withheld file for {date_str} "
            "exists, wait and recheck the run folder and ledger "
            "every 5 minutes until the board ships or 07:05 "
            "WAT, whichever comes first. Send the board once "
            "when it ships. Send the one missing line only at "
            "or after 07:05 WAT, or at once if a withheld file "
            "exists. Record which path was taken and the send "
            "time in WAT in the ledger. ")
    elif job_id.startswith("goat-all-fixtures-whatsapp-"):
        deadline = "07:30"
        clause = (
            "Timing guard: do not send a missing line before "
            "07:30 WAT. If the all-fixtures artifact is not "
            "shipped at 07:15 WAT and no withheld file exists, "
            "wait and recheck every 5 minutes until it ships "
            "or 07:30 WAT. Send it once when it ships. Send "
            "the one missing line only at or after 07:30 WAT, "
            "or at once if a withheld file exists. Record the "
            "path and send time in WAT. ")
    else:
        return ""
    required = [specs_path]
    for key in ("attachment_path", "delivery_text_source"):
        if payload.get(key):
            required.append(payload[key])
    withheld = [os.path.join(run_dir, name) for name in (
        "withheld.html", f"withheld_{date_str}.json",
        f"all_fixtures_withheld_{date_str}.txt")]
    return (
        clause
        + "Timing guard (19 Dec 2026): before sending anything, "
        "check that these files exist: " + ", ".join(required)
        + ". If all exist, deliver as instructed below. If any is "
        "missing, first check for a withheld notice: "
        + ", ".join(withheld) + ". If any withheld file exists, "
        "send the withheld notice at once as your final reply "
        "(attach withheld.html when present, otherwise send the "
        "exact contents of the withheld file present); do not "
        "wait for the deadline and do not send a missing line "
        "instead. If no withheld file exists: Do not send a "
        "missing, not-ready or still-running line before "
        f"{date_str}T{deadline}:00 Africa/Lagos ({deadline} WAT). "
        "Wait and recheck every 5 minutes for the required files "
        "and the withheld files. As soon as the required files "
        "exist, deliver as instructed below. As soon as a "
        "withheld file appears, send the withheld notice at "
        f"once. Only at or after {deadline} WAT, if a required "
        "file is still missing and no withheld file exists, may "
        "you send one missing line naming what is missing. ")


def payload_body(run_dir, job_id, payload):
    """Cron body referencing the structured payload by field name.

    The delivery text itself stays in whatsapp_job_specs.json as
    data; this body names the fields and the ledger step only."""
    specs_path = os.path.join(run_dir, "whatsapp_job_specs.json")
    attach = (" with the file in its attachment_path field attached"
              if payload.get("attachment_path") else "")
    source = (" When delivery_text is null, the text is the exact "
              "contents of the file in delivery_text_source."
              if payload.get("delivery_text_source") else "")
    return (
        timing_guard(run_dir, job_id, payload, specs_path)
        + f"Deliver the structured WhatsApp payload for job {job_id} "
        f"in {specs_path}: send its delivery_text field exactly as "
        f"your final reply to this WhatsApp chat{attach}.{source} "
        "Add nothing else. Before the final reply, record the "
        "delivery in the ledger from its ledger fields: run "
        f"`python3 {LEDGER_CLI} record-delivery --run-date "
        f"{payload['ledger']['run_date']} --channel "
        f"{payload['ledger']['channel']} --artifact "
        f"{payload['ledger']['artifact']} --evidence "
        f"\"{payload['ledger']['evidence']}\""
        + (f" --source-file {payload['ledger']['source_file']}"
           if payload['ledger'].get('source_file') else "")
        + "`. Then verify with "
        f"`python3 {LEDGER_CLI} completeness --run-date "
        f"{payload['ledger']['run_date']} --expect-channel whatsapp` "
        "and check the artifact is no longer named missing. If the "
        "record or completeness check fails, retry the record once, "
        "then say so in one line after the message; never resend "
        "because of it. Do not include the Feeling Lucky code in "
        "any other job. Do nothing else.")


def revised_note(run_dir, date_str, old_code_specs):
    """REVISED note or None (old_code_specs None = not revised).
    Lazy import: normal/corrected boards never need revised_board.py;
    --revised without it fails loud, never ships unlabelled."""
    if old_code_specs is None:
        return None, []
    try:
        import revised_board
    except ImportError as exc:
        raise ValueError(
            "--revised needs revised_board.py beside this script "
            f"(sync it into the run folder): {exc}")
    pairs = revised_board.require_old_codes(
        revised_board.parse_old_codes(old_code_specs))
    codes_data = load_json(os.path.join(run_dir, "codes.json"))
    new_codes = []
    if isinstance(codes_data, dict):
        new_codes += [part.strip()
                      for c in (codes_data.get("codes") or {}).values()
                      if isinstance(c, str) for part in c.split(",")]
        new_codes += [sl.get("code")
                      for sl in codes_data.get("slips") or []
                      if isinstance(sl, dict)]
    revised_board.assert_disjoint(pairs, new_codes)
    y, m, d = map(int, date_str.split("-"))
    label = date(y, m, d).strftime("%A %-d %b %Y")
    # Cancelled morning codes are named exact beside the
    # note, so a code spelled like a shorthand word still
    # prints exactly as cancelled on every channel.
    return (revised_board.revised_note(label, pairs),
            [code for _name, code in pairs])


def _strongest_lines_inner(run_dir):
    """Strongest pick lines with the canonical expected-goals label.

    Purpose: WhatsApp prints the identical per-pick sentence the
    shared builder produces, matching Telegram strongest lines and
    the report. Inputs: run folder holding verdicts.json. Outputs:
    display lines for the headline pool only, the recorded
    strongest_5 order honoured where its picks are pool members,
    other slots refilled by combined score from the pool, exactly
    as Telegram strongest_five. Failures: unreadable verdicts
    return empty; the board payload counts step already refuses a
    missing verdicts file by name. A stamped label in the verdict
    is never trusted here; the builder sentence governs, so a
    forged stamp cannot print. Display fields collapse whitespace
    so external fixture text cannot forge an extra channel line.
    """
    try:
        data = load_json(os.path.join(run_dir, "verdicts.json"))
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    verdicts = data.get("verdicts")
    if not isinstance(verdicts, list):
        return []
    import board_presentation
    from datetime import datetime, timezone
    from market_register import is_under_direction
    now = datetime.now(timezone.utc)
    pool = [v for v in verdicts if isinstance(v, dict)
            and board_presentation.headline_pass(v, now)
            and not is_under_direction(
                v.get("market"), v.get("outcome"),
                v.get("market_family"))]
    by_id = {v.get("eventId"): v for v in pool if v.get("eventId")}
    ranked = sorted(pool, key=lambda v: (
        v.get("combined_score") if isinstance(
            v.get("combined_score"), (int, float))
        and not isinstance(v.get("combined_score"), bool)
        else v.get("confidence", 0)
        if isinstance(v.get("confidence"), (int, float))
        and not isinstance(v.get("confidence"), bool) else 0),
        reverse=True)
    chosen = []
    strongest = data.get("strongest_5")
    if isinstance(strongest, list):
        for event_id in strongest:
            verdict = by_id.get(event_id)
            if verdict is not None and verdict not in chosen:
                chosen.append(verdict)
    for verdict in ranked:
        if len(chosen) >= 5:
            break
        if verdict not in chosen:
            chosen.append(verdict)
    chosen = chosen[:5]
    if not chosen:
        return []
    def _flat(value):
        return " ".join(str(value or "?").split())
    lines = ["Strongest picks:"]
    for number, verdict in enumerate(chosen, 1):
        import xg_label as _xl
        pick = " ".join(_flat(x) for x in (
            verdict.get("market"), verdict.get("outcome")) if x)
        lines.append("%d. %s v %s - %s at %s odds" % (
            number, _flat(verdict.get("home")),
            _flat(verdict.get("away")), pick,
            fmt_odds(verdict.get("odds"))))
        lines.append("   " + _xl.verdict_label(verdict))
    return lines

def strongest_lines(run_dir):
    """Fail-soft wrapper: one malformed verdict must never kill
    WhatsApp job creation; the slips section still ships and the
    label section is simply absent. Inputs and outputs as
    _strongest_lines_inner."""
    try:
        return _strongest_lines_inner(run_dir)
    except Exception:
        return []


def build_board_payload(run_dir, date_str, corrected, old_code_specs=None):
    n_fx, n_sel, n_nb = counts(run_dir)
    lines = slip_lines(run_dir, date_str)
    label = day_label(date_str)
    note, revised_old_codes = revised_note(
        run_dir, date_str, old_code_specs)
    head = f"{'Corrected board' if corrected else 'Board'} for {label} — " \
           f"{n_fx} fixtures, {n_sel} selections, {n_nb} no-bets."
    if corrected:
        head += (" This supersedes the WITHHELD page sent earlier — the "
                 "board is fixed and the codes below are verified.")
    if note:
        head = note + "\n\n" + head
    report_path = display_copy(run_dir, date_str, "report.html", "Punter Report")
    _decision, _err = checklist_delivery_decision(run_dir)
    if _decision and _decision["cosmetic"]:
        head += "\n" + _withheld_page.cosmetic_disclosure(
            _decision["cosmetic"])
    strongest = strongest_lines(run_dir)
    if strongest:
        head += "\n\n" + "\n".join(strongest)
    text = (head + "\n\nSlips (SportyBet code and load link for each "
            "slip — the codes are verified):\n"
            + "\n".join(lines))
    return {"delivery_text": _clean_channel(
                text, exact_values=(
                    _known_codes(run_dir)
                    + revised_old_codes)),
            "attachment_path": report_path,
            "ledger": ledger_fields(
                date_str, f"goat-board-whatsapp-{date_str}",
                "whatsapp_board", report_path)}


def build_board_body(run_dir, date_str, corrected, old_code_specs=None):
    return payload_body(
        run_dir, f"goat-board-whatsapp-{date_str}",
        build_board_payload(run_dir, date_str, corrected,
                            old_code_specs))


def build_fixtures_payload(run_dir, date_str, withheld_reason=None,
                           revised=False):
    if withheld_reason is not None:
        # F-336 withheld variant: the fixtures file exists but is
        # withheld (e.g. determinism unverified, 12 Dec) or missing.
        # The family must still be delivered -- as an honest notice
        # under its own artifact -- never silently NEVER_ATTEMPTED.
        notice = os.path.join(
            run_dir, f"all_fixtures_withheld_{date_str}.txt")
        text = withheld_reason
        if os.path.exists(notice):
            with open(notice, encoding="utf-8") as f:
                text = f.read().strip() or text
        # Lane 119: the notice is channel text, so it cleans
        # and scans whole here. The file bytes are rewritten
        # to the cleaned text whenever cleaning changed them,
        # so the self-record hash binds the exact text sent.
        # A wording failure must never suppress the notice
        # that explains the withholding, so it falls back to
        # a generic safe notice without recorded evidence.
        try:
            text = _clean_channel(text)
        except reader_wording.ReaderWordingError:
            text = ("The all fixtures file for %s is withheld. "
                    "The recorded reason could not be printed "
                    "in full words, so it is not repeated here. "
                    "The board delivery explains what happens "
                    "next." % date_str)
            text = _clean_channel(text)
        existing = None
        if os.path.exists(notice):
            with open(notice, encoding="utf-8") as f:
                existing = f.read()
        if existing != text + "\n":
            # Slice 7: the self-record binds to the sent file hash;
            # the notice must exist on disk to be that file.
            with open(notice, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        # Delivery text carries the same trailing newline as
        # the fingerprinted file, so sent bytes and hashed
        # bytes are one and the same.
        return {"delivery_text": text + "\n",
                "attachment_path": None,
                "ledger": ledger_fields(
                    date_str, f"goat-all-fixtures-whatsapp-{date_str}",
                    "all_fixtures_withheld", notice)}
    path = display_copy(run_dir, date_str, f"all_fixtures_{date_str}.html", "All Fixtures")
    text = (("REVISED / FRESH BOARD — this all-fixtures file supersedes "
             "this morning's.\n\n" if revised else "")
            + "Here's today's all-fixtures file — every fixture with "
              "its data, markets and odds.")
    return {"delivery_text": _clean_channel(text),
            "attachment_path": path,
            "ledger": ledger_fields(
                date_str, f"goat-all-fixtures-whatsapp-{date_str}",
                "all_fixtures", path)}


def build_fixtures_body(run_dir, date_str, withheld_reason=None,
                        revised=False):
    return payload_body(
        run_dir, f"goat-all-fixtures-whatsapp-{date_str}",
        build_fixtures_payload(run_dir, date_str, withheld_reason,
                               revised))


def build_withheld_payload(run_dir, date_str, why):
    """Payload for the honest withheld notice, or None.

    31 Dec 2026: WhatsApp job creation was refused by the stale
    board proof gate, so the withheld notice never reached
    WhatsApp. The notice is not a board. It carries no codes,
    no slips and no booking, so shipped board proof must never
    gate it. It exists only when a withheld artefact already
    exists in the run folder, it must be code-free at this
    boundary, and it never creates board, all-fixtures or
    Feeling Lucky jobs. ``why`` names the gate failure for the
    operator log; it is not printed to the channel, because a
    raw gate string is not reader wording.
    """
    page = os.path.join(run_dir, "withheld.html")
    record = os.path.join(run_dir, f"withheld_{date_str}.json")
    message = os.path.join(run_dir, "telegram_withheld_message.txt")
    if not any(os.path.exists(p) for p in (page, record, message)):
        return None
    if _withheld_page is None:
        return None
    generic = (f"WITHHELD: {date_str} board. No slip codes were "
               "booked. A fix is underway. If the gate clears, a "
               "corrected board will supersede this withheld "
               "notice in words.")
    text = generic
    source = page if os.path.exists(page) else record
    if os.path.exists(message):
        try:
            with open(message, encoding="utf-8") as f:
                recorded = f.read().strip()
            _withheld_page.assert_code_free(recorded)
            text = _clean_channel(recorded)
            source = message
        except Exception:  # noqa: BLE001 - generic notice still sends
            text = _clean_channel(generic)
    else:
        text = _clean_channel(generic)
    attachment = None
    if os.path.exists(page):
        try:
            with open(page, encoding="utf-8", errors="ignore") as f:
                _withheld_page.assert_code_free(f.read())
            attachment = page
            source = page
        except Exception:  # noqa: BLE001 - never attach unsafe page
            attachment = None
    return {"delivery_text": text + "\n",
            "attachment_path": attachment,
            "ledger": ledger_fields(
                date_str, f"goat-board-whatsapp-{date_str}",
                "whatsapp_withheld", source)}


def build_feeling_lucky_payload(run_dir, date_str, revised=False):
    path = os.path.join(run_dir, "feeling_lucky_message.txt")
    # Lane 119: the job sends the exact contents of this file,
    # so the file itself cleans and scans whole here, before
    # the spec binds its hash. A missing file stays missing;
    # the caller already refuses that case by name.
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            recorded = f.read()
        exact = []
        for name in ("feeling_lucky_code.json",
                     "feeling_lucky.json"):
            try:
                record = load_json(os.path.join(run_dir, name))
            except Exception:
                continue
            code = record.get("code") if isinstance(
                record, dict) else None
            if isinstance(code, str) and code:
                for part in booking_links.split_codes(code):
                    try:
                        exact.append(
                            booking_links.validate_share_code(part))
                    except ValueError:
                        continue
        cleaned = _clean_channel(recorded.rstrip("\n"),
                                 exact_values=exact)
        if recorded.endswith("\n"):
            cleaned += "\n"
        if cleaned != recorded:
            _atomic_write_text(path, cleaned)
    ledger = ledger_fields(
        date_str, feeling_lucky_job_id(date_str, revised),
        "feeling_lucky", path)
    if revised:
        # Bind the receipt to the board the revised slip came
        # from, so morning and revised evidence can never dedupe
        # against each other in the ledger.
        try:
            slip = load_json(os.path.join(run_dir,
                                          "feeling_lucky.json"))
            fp = slip.get("board_fingerprint") or ""
        except (OSError, ValueError, AttributeError):
            fp = ""
        ledger["evidence"] += f"; revised board fingerprint {fp}"
    return {"delivery_text": None, "delivery_text_source": path,
            "attachment_path": None, "ledger": ledger}


def build_feeling_lucky_body(run_dir, date_str, revised=False):
    return payload_body(
        run_dir, feeling_lucky_job_id(date_str, revised),
        build_feeling_lucky_payload(run_dir, date_str, revised))


def feeling_lucky_spec(run_dir, date_str, at, revised=False):
    """Structured spec for the Feeling Lucky job (B20). The
    revised route (18 Dec 2026) carries a distinct job id so a
    replaced board can send its fresh slip through the same
    ledger route; the artifact stays feeling_lucky."""
    label = "REVISED Feeling Lucky" if revised else "Feeling Lucky"
    return {"id": feeling_lucky_job_id(date_str, revised),
            "title": f"GOAT AI — {label} on WhatsApp, {date_str}",
            "at": at, "timezone": "Africa/Lagos",
            "delivery_chat_id": WHATSAPP_CHAT_ID,
            "body": build_feeling_lucky_body(run_dir, date_str,
                                             revised),
            **build_feeling_lucky_payload(run_dir, date_str,
                                          revised)}


def create_feeling_lucky_only(args):
    """B20 (18 Dec 2026): Feeling Lucky runs after board delivery,
    when the board jobs already exist, so the full create() route
    refused on the board job and the cron hand-created a bare
    runonce that never recorded a delivery receipt. This route
    creates only the Feeling Lucky job, self-recording in the
    delivery ledger, and merges its spec into
    whatsapp_job_specs.json without dropping the board specs."""
    run_dir = args.run_dir
    date_str = args.date or os.path.basename(os.path.normpath(run_dir))
    try:
        y, m, d = map(int, date_str.split("-"))
        date(y, m, d)
    except (ValueError, AttributeError):
        print(f"create_whatsapp_jobs: cannot determine a YYYY-MM-DD "
              f"date from run dir {run_dir!r} (pass --date)",
              file=sys.stderr)
        return 1
    msg_path = os.path.join(run_dir, "feeling_lucky_message.txt")
    if not os.path.isfile(msg_path):
        print("create_whatsapp_jobs: feeling_lucky_message.txt "
              "missing; no Feeling Lucky job created", file=sys.stderr)
        return 1
    revised = getattr(args, "feeling_lucky_revised", False)
    if revised:
        # A revised send is only for a slip the builder stamped
        # as superseding a replaced board. Anything else would
        # be a second send for the same board.
        try:
            slip = load_json(os.path.join(run_dir,
                                          "feeling_lucky.json"))
        except (OSError, ValueError):
            slip = {}
        if not (slip.get("board_fingerprint")
                and slip.get("supersedes_board_fingerprint")):
            print("create_whatsapp_jobs: --feeling-lucky-revised "
                  "needs a superseding slip (board fingerprint "
                  "plus supersedes stamp); refusing",
                  file=sys.stderr)
            return 1
    if feeling_lucky_job_exists(args.crons_dir, date_str, revised) \
            and not args.force:
        print("create_whatsapp_jobs: Feeling Lucky job already "
              "exists for " + date_str + "; refusing a second one "
              "(--force only if it never fired)", file=sys.stderr)
        return 1
    at = getattr(args, "feeling_lucky_at", None) \
        or f"{date_str}T06:12:00"
    spec = feeling_lucky_spec(run_dir, date_str, at, revised)
    try:
        job_path = write_job(args.crons_dir, spec["id"], at,
                             spec["title"], spec["body"], args.force)
    except (FileExistsError, OSError) as e:
        print(f"create_whatsapp_jobs: feeling-lucky job: {e}",
              file=sys.stderr)
        return 1
    print(f"create_whatsapp_jobs: wrote {job_path}")
    jobs = []
    specs_path = os.path.join(run_dir, "whatsapp_job_specs.json")
    if os.path.isfile(specs_path):
        try:
            jobs = [j for j in load_json(specs_path).get("jobs") or []
                    if j.get("id") != spec["id"]]
        except (OSError, ValueError, AttributeError):
            jobs = []
    jobs.append(spec)
    write_job_specs(run_dir, date_str, jobs)
    print("create_whatsapp_jobs: Feeling Lucky spec merged into "
          "whatsapp_job_specs.json but NOT registered with the "
          "scheduler; register it with cron.add and confirm in "
          "cron.list. The job self-records its delivery in the "
          "ledger (artifact feeling_lucky) before its final reply.")
    return 0


def write_main_chat_package(run_dir, date_str, corrected,
                            old_code_specs=None):
    """F-354: the main-chat presentation package, written by the
    delivery step itself. Previously an agent wrote
    main_chat_board_delivery.txt by hand; on 13 Dec nobody did, so
    validate_delivery_plan failed the deliver stage even though the
    board was presented in chat."""
    n_fx, n_sel, n_nb = counts(run_dir)
    lines = slip_lines(run_dir, date_str)
    label = day_label(date_str)
    note, revised_old_codes = revised_note(
        run_dir, date_str, old_code_specs)
    # Slice C item 4: cosmetic failures disclose on the board face
    # in main chat too, not only on WhatsApp.
    _decision, _err = checklist_delivery_decision(run_dir)
    _disclosure = None
    if _decision and _decision["cosmetic"]:
        _disclosure = _withheld_page.cosmetic_disclosure(
            _decision["cosmetic"])
    text = (
        (note + "\n\n" if note else "")
        + f"{'Corrected board' if corrected else 'Board'} for {label} — "
        f"{n_fx} fixtures, {n_sel} selections, {n_nb} no-bets.\n"
        + ((_disclosure + "\n") if _disclosure else "")
        + "\n"
        "Slips (SportyBet code and load link for each slip — "
        "the codes are verified):\n"
        + "\n".join(lines)
        + f"\n\nReport: {display_copy(run_dir, date_str, 'report.html', 'Punter Report')}"
        + f"\nAll fixtures: "
          f"{display_copy(run_dir, date_str, f'all_fixtures_{date_str}.html', 'All Fixtures')}\n")
    # BG-02 (line 340): the main-chat package carries the labelled
    # full slip win chance and trimmer lines itself, so proof does
    # not depend on an agent remembering the stamp step. Fail-open:
    # a BG-02 fault never blocks delivery, and the stamp step in
    # the pipeline cron remains as the second route.
    try:
        import tomorrow_close as _tc_main
        _slips_doc = load_json(os.path.join(run_dir, "slips.json"))
        _slips = (_slips_doc.get("slips")
                  if isinstance(_slips_doc, dict) else _slips_doc)
        _codes_doc = load_json(os.path.join(run_dir, "codes.json"))
        _block = _tc_main.bg02_block(
            _slips or [], _tc_main._coded_slip_names(_codes_doc))
        if _block:
            text = text.rstrip() + "\n\n" + _block
    except Exception:
        pass
    # Lane 119: the main chat package is channel text too, so
    # the exact written bytes clean and scan whole here.
    text = _clean_channel(
        text, "main chat",
        exact_values=_known_codes(run_dir)
        + revised_old_codes)
    path = os.path.join(run_dir, "main_chat_board_delivery.txt")
    _atomic_write_text(path, text)
    return path


def write_job_specs(run_dir, date_str, jobs):
    """F-354: job files under crons/runonce/ are read-only copies of
    saved definitions -- writing one does NOT register it with the
    scheduler (13 Dec: both WhatsApp jobs 'verified' on disk, neither
    ever fired). Emit the exact specs so the coordinator registers
    each with cron.add and confirms via cron.list; until then the
    jobs are explicitly unregistered."""
    # Dedupe specs by job id, last wins (19 Dec 2026): a stale
    # earlier-time spec for the same id must never be re-registered
    # after the later job already sent.
    deduped = {}
    for job in jobs:
        deduped[job.get("id")] = job
    jobs = list(deduped.values())
    doc = {"run_date": date_str, "registered": False,
           "note": "Structured delivery data. Each job carries "
                   "delivery_text, attachment_path and ledger "
                   "fields as data; registration state is the "
                   "registered field. Job files on disk alone "
                   "never fire.",
           "jobs": jobs}
    path = os.path.join(run_dir, "whatsapp_job_specs.json")
    _atomic_write_text(path, json.dumps(doc, indent=1))
    return path


def checklist_delivery_decision(run_dir):
    """(decision, error): blocking FAIL withholds hard (slice 3).

    No checklist.json yet is not a pass for a board delivery: the
    checklist runs before delivery, so its absence refuses. A
    corrupt checklist refuses too. Cosmetic failures ride in the
    decision for disclosure.
    """
    if _withheld_page is None:
        return None, "withheld_page module absent; delivery refused"
    # Rebook proof (17 Dec 2026): a rebook after the checklist ran
    # leaves a stale fingerprint and a stale bundle commitment.
    # Refresh both before delivery; still stale withholds.
    try:
        import rebook_commit
        stale = rebook_commit.ensure_current(run_dir)
    except Exception as e:  # noqa: BLE001 - fail closed, never send stale
        return None, f"rebook proof refresh failed ({e}); delivery refused"
    if stale:
        return None, ("stale board proof after rebook: "
                      + "; ".join(stale) + "; delivery refused")
    path = os.path.join(run_dir, "checklist.json")
    if not os.path.exists(path):
        return None, ("checklist.json absent in run folder; delivery "
                      "refused until run_checklist.py --final passes")
    try:
        checklist = load_json(path)
        items = checklist.get("items") or []
    except (OSError, ValueError, AttributeError) as e:
        return None, f"checklist.json unreadable ({e}); delivery refused"
    # Slice C item 4: validator_exit rides into the decision; an
    # exit 1 board withholds even if slip-validate recorded WARN.
    return _withheld_page.delivery_decision(
        items, checklist=checklist, run_dir=run_dir), None


def create(args):
    run_dir = args.run_dir
    date_str = args.date or os.path.basename(os.path.normpath(run_dir))
    try:
        y, m, d = map(int, date_str.split("-"))
        date(y, m, d)
    except (ValueError, AttributeError):
        print(f"create_whatsapp_jobs: cannot determine a YYYY-MM-DD date "
              f"from run dir {run_dir!r} (pass --date)", file=sys.stderr)
        return 1
    # Revised old-code validation runs before the checklist gate so
    # a revised board with no do-not-place codes fails for that
    # reason (exit 1), not masked by checklist refusal.
    if getattr(args, "revised", False):
        try:
            revised_note(run_dir, date_str,
                         getattr(args, "old_code", []) or [])
        except (OSError, ValueError) as e:
            print(f"create_whatsapp_jobs: cannot build the board job: {e}",
                  file=sys.stderr)
            return 1
    # A withheld-fixtures notice is the honest delivery when the
    # board is withheld; it must not be blocked by the very
    # checklist failure it discloses.
    # 20 Dec 2026 P0: a fixtures-withheld notice never clears the
    # board gate. Board, main package and Feeling Lucky jobs need a
    # passing checklist decision; the fixtures notice variant is
    # created only when the board itself may ship.
    decision, error = checklist_delivery_decision(run_dir)
    if error or (decision and decision["withhold"]):
        why = error or ("hard checklist failure(s): " + ", ".join(
            f"{i.get('id')} {i.get('status')}"
            for i in decision["blocking"]))
        # Withheld notice path (31 Dec 2026): the gate failure is
        # exactly what the notice discloses, so stale shipped
        # board proof must not block the notice itself. Only the
        # code-free withheld notice job is created. Board,
        # all-fixtures, main package and Feeling Lucky jobs are
        # never created from a withheld run.
        payload = build_withheld_payload(run_dir, date_str, why)
        if payload is None:
            print(f"create_whatsapp_jobs: WITHHELD -- {why}; no "
                  "WhatsApp jobs created, board not delivered",
                  file=sys.stderr)
            return 3
        board_id = f"goat-board-whatsapp-{date_str}"
        board_at = args.board_at or f"{date_str}T06:10:00"
        try:
            body = payload_body(run_dir, board_id, payload)
            path = write_job(
                args.crons_dir, board_id, board_at,
                f"GOAT AI - Board withheld on WhatsApp, {date_str}",
                body, args.force)
        except (OSError, ValueError) as e:
            print(f"create_whatsapp_jobs: cannot write the withheld "
                  f"notice job: {e}", file=sys.stderr)
            return 1
        print(f"create_whatsapp_jobs: wrote {path}")
        write_job_specs(run_dir, date_str, [{
            "id": board_id,
            "title": (f"GOAT AI - Board withheld on WhatsApp, "
                      f"{date_str}"),
            "at": board_at, "timezone": "Africa/Lagos",
            "delivery_chat_id": WHATSAPP_CHAT_ID, "body": body,
            **payload}])
        print(f"create_whatsapp_jobs: WITHHELD -- {why}; withheld "
              "notice WhatsApp job created, board not delivered",
              file=sys.stderr)
        return 0
    if decision and decision["cosmetic"]:
        print("create_whatsapp_jobs: "
              + _withheld_page.cosmetic_disclosure(
                  decision["cosmetic"]),
              file=sys.stderr)
    board_at = args.board_at or f"{date_str}T06:10:00"
    fx_at = args.fixtures_at or f"{date_str}T07:15:00"
    board_id = f"goat-board-whatsapp-{date_str}"
    fx_id = f"goat-all-fixtures-whatsapp-{date_str}"
    try:
        board_body = build_board_body(
            run_dir, date_str, args.corrected,
            old_code_specs=(getattr(args, "old_code", [])
                            if getattr(args, "revised", False) else None))
    except (OSError, ValueError) as e:
        print(f"create_whatsapp_jobs: cannot build the board job: {e}",
              file=sys.stderr)
        return 1
    fx_path = display_copy(run_dir, date_str, f"all_fixtures_{date_str}.html", "All Fixtures")
    withheld = getattr(args, "fixtures_withheld", None)
    if withheld is None and os.path.exists(os.path.join(
            run_dir, f"all_fixtures_withheld_{date_str}.txt")):
        withheld = "all-fixtures file withheld (see notice)"
    fx_missing = not os.path.exists(fx_path) and withheld is None
    try:
        board_path = write_job(args.crons_dir, board_id, board_at,
                               f"GOAT AI — Board on WhatsApp, {date_str}",
                               board_body, args.force)
    except FileExistsError as e:
        print(f"create_whatsapp_jobs: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"create_whatsapp_jobs: cannot write the board job: {e}",
              file=sys.stderr)
        return 1
    print(f"create_whatsapp_jobs: wrote {board_path}")
    board_payload = build_board_payload(
        run_dir, date_str, args.corrected,
        old_code_specs=(getattr(args, "old_code", [])
                        if getattr(args, "revised", False) else None))
    specs = [{"id": board_id,
              "title": f"GOAT AI — Board on WhatsApp, {date_str}",
              "at": board_at, "timezone": "Africa/Lagos",
              "delivery_chat_id": WHATSAPP_CHAT_ID, "body": board_body,
              **board_payload}]
    try:
        pkg = write_main_chat_package(
            run_dir, date_str, args.corrected,
            old_code_specs=(getattr(args, "old_code", [])
                            if getattr(args, "revised", False) else None))
        print(f"create_whatsapp_jobs: wrote {pkg}")
    except (OSError, ValueError) as e:
        print(f"create_whatsapp_jobs: main-chat package failed: {e}",
              file=sys.stderr)
        return 1
    if fx_missing:
        print(f"create_whatsapp_jobs: WARNING — all-fixtures file missing "
              f"({fx_path}); all-fixtures WhatsApp job NOT created. "
              f"Re-run this script once the file exists (exit 2).",
              file=sys.stderr)
        write_job_specs(run_dir, date_str, specs)
        board_ok, _ = verify_jobs(args.crons_dir, date_str)
        if not board_ok:
            print("create_whatsapp_jobs: verification FAILED — board job "
                  "not found after writing it", file=sys.stderr)
            return 1
        return 2
    try:
        fx_body = build_fixtures_body(
            run_dir, date_str, withheld_reason=withheld,
            revised=getattr(args, "revised", False))
        fx_job = write_job(args.crons_dir, fx_id, fx_at,
                           f"GOAT AI — All-fixtures on WhatsApp, {date_str}",
                           fx_body, args.force)
    except FileExistsError as e:
        print(f"create_whatsapp_jobs: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"create_whatsapp_jobs: cannot write the all-fixtures job: {e}",
              file=sys.stderr)
        return 1
    print(f"create_whatsapp_jobs: wrote {fx_job}")
    specs.append({"id": fx_id,
                  "title": f"GOAT AI — All-fixtures on WhatsApp, {date_str}",
                  "at": fx_at, "timezone": "Africa/Lagos",
                  "delivery_chat_id": WHATSAPP_CHAT_ID, "body": fx_body,
                  **build_fixtures_payload(
                      run_dir, date_str, withheld_reason=withheld,
                      revised=getattr(args, "revised", False))})
    # Feeling Lucky job (F-336): created here too when its message
    # exists, self-recording -- hand-created jobs never recorded.
    fl_path = os.path.join(run_dir, "feeling_lucky_message.txt")
    if os.path.exists(fl_path) and not feeling_lucky_job_exists(
            args.crons_dir, date_str):
        fl_at = getattr(args, "feeling_lucky_at", None) \
            or f"{date_str}T06:12:00"
        try:
            fl_job = write_job(
                args.crons_dir, f"goat-feeling-lucky-whatsapp-{date_str}",
                fl_at, f"GOAT AI — Feeling Lucky on WhatsApp, {date_str}",
                build_feeling_lucky_body(run_dir, date_str), args.force)
            print(f"create_whatsapp_jobs: wrote {fl_job}")
            # B20: the job file alone never registers; the spec is
            # what the coordinator registers from.
            specs.append(feeling_lucky_spec(run_dir, date_str, fl_at))
        except (FileExistsError, OSError) as e:
            print(f"create_whatsapp_jobs: feeling-lucky job: {e}",
                  file=sys.stderr)
            return 1
    write_job_specs(run_dir, date_str, specs)
    board_ok, fx_ok = verify_jobs(args.crons_dir, date_str)
    if board_ok and fx_ok:
        print(f"create_whatsapp_jobs: job files written for {date_str} "
              f"but NOT registered with the scheduler — register each "
              f"spec in whatsapp_job_specs.json with cron.add and "
              f"confirm in cron.list before calling wa-deliver done "
              f"(F-354: files on disk never fire)")
        return 0
    print("create_whatsapp_jobs: verification FAILED — "
          f"board={board_ok} all-fixtures={fx_ok}", file=sys.stderr)
    return 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-dir", default=os.environ.get("GOAT_RUN_DIR"),
                   help="run folder (default: $GOAT_RUN_DIR)")
    p.add_argument("--date", default=None,
                   help="run date YYYY-MM-DD (default: run folder basename)")
    p.add_argument("--crons-dir", default=DEFAULT_CRONS_DIR)
    p.add_argument("--board-at", default=None,
                   help="board job time, e.g. 2026-12-10T06:10:00 (default: <date>T06:10:00)")
    p.add_argument("--fixtures-at", default=None,
                   help="all-fixtures job time (default: <date>T07:15:00)")
    p.add_argument("--fixtures-withheld", default=None, metavar="REASON",
                   help="all-fixtures file is withheld: create the "
                        "withheld-notice job (artifact "
                        "all_fixtures_withheld) instead of the file job; "
                        "auto-detected when all_fixtures_withheld_"
                        "<date>.txt exists (F-336)")
    p.add_argument("--feeling-lucky-at", default=None,
                   help="feeling-lucky job time (default <date>T06:12:00); "
                        "job created when feeling_lucky_message.txt exists")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--corrected", action="store_true",
                      help="corrected / recovery board (supersedes a "
                           "WITHHELD page)")
    mode.add_argument("--revised", action="store_true",
                      help="REVISED / FRESH board (supersedes this "
                           "morning's board; requires --old-code)")
    p.add_argument("--old-code", action="append", default=[],
                   metavar="'Name=CODE'",
                   help="a superseded morning code, repeatable; "
                        "required with --revised; never the "
                        "Feeling Lucky code")
    p.add_argument("--force", action="store_true",
                   help="overwrite an existing job file (only if it never fired)")
    p.add_argument("--feeling-lucky-revised", action="store_true",
                   help="with --feeling-lucky-only: distinct "
                        "revised job for a replaced board "
                        "(superseding slip required)")
    p.add_argument("--feeling-lucky-only", action="store_true",
                   help="create only the self-recording Feeling "
                        "Lucky WhatsApp job and merge its spec "
                        "(board jobs already exist; B20)")
    p.add_argument("--timeout-seconds", type=float, default=180.0,
                   help="whole-step deadline; expiry exits 124 "
                        "named, never a silent hang (default 180)")
    p.add_argument("--verify-only", action="store_true",
                   help="check both jobs exist, create nothing")
    args = p.parse_args(argv)
    if args.old_code and not args.revised:
        p.error("--old-code only makes sense with --revised")
    if not args.run_dir:
        print("create_whatsapp_jobs: --run-dir is required (or set GOAT_RUN_DIR)",
              file=sys.stderr)
        return 1
    if args.feeling_lucky_revised and not args.feeling_lucky_only:
        p.error("--feeling-lucky-revised needs --feeling-lucky-only")
    print("create_whatsapp_jobs: start (deadline %.3gs)" % args.timeout_seconds, flush=True)
    try:
        with dd.deadline(args.timeout_seconds,
                         "whatsapp_jobs"):
            if args.feeling_lucky_only:
                if args.corrected or args.revised or args.verify_only:
                    p.error("--feeling-lucky-only cannot combine with "
                            "--corrected/--revised/--verify-only")
                return create_feeling_lucky_only(args)
            if args.verify_only:
                date_str = args.date or os.path.basename(os.path.normpath(args.run_dir))
                board_ok, fx_ok = verify_jobs(args.crons_dir, date_str)
                if board_ok and fx_ok:
                    print(f"create_whatsapp_jobs: verified — both WhatsApp jobs exist "
                          f"for {date_str}")
                    return 0
                missing = [n for n, ok in (("board", board_ok),
                                           ("all-fixtures", fx_ok)) if not ok]
                print(f"create_whatsapp_jobs: WhatsApp job(s) missing for {date_str}: "
                      f"{', '.join(missing)}", file=sys.stderr)
                return 1
            return create(args)

    except dd.DeliveryTimeout as exc:
        print("create_whatsapp_jobs: %s; job files already written stay written and a re-run refuses to clobber them, so no duplicate job is created" % exc,
              file=sys.stderr, flush=True)
        return 124

if __name__ == "__main__":
    raise SystemExit(main())
