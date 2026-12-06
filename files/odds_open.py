#!/usr/bin/env python3
"""Opening-odds stamping + movement for G.O.A.T. (ORACLE import item 4).

LOCATED, not deviated: ORACLE's ``run._stamp_odds_open`` was found at
``tools/oracle_engine/run.py:960`` (HEAD 184ce80d, fetched live 1 Dec
2026) and is ported here. The probe's code search could not locate it
because it lives in ``tools/oracle_engine/run.py``, not in the
settlement modules.

What it does (ORACLE WS8 / D9, verbatim semantics):
- The FIRST scrape's price of a candidate (``odds_open``) is stamped
  from an append-only per-date store, ``odds_open_<date>.json`` —
  ``{"odds": {"<eventId>|<key>": price}}`` — merged read-modify-write
  with FIRST WRITE WINS.
- A candidate already in the store (an EARLIER run saw it) gets
  ``odds_open`` = that price and the store is left alone for it; a
  candidate the store has not seen is recorded at its current ``odds``
  and gets NO stamp this run (it is the first sighting, so its open is
  its board price and ``movement`` stays null until a later run
  re-confirms it). Entries survive runs that do not carry the candidate.
- When the store does not exist yet but an earlier verdicts/method file
  does (a date already analysed before the store shipped), the store is
  seeded from it (its own ``odds_open``, else its ``odds``).
- Unreadable store/file = start empty. Returns the number of
  candidates stamped.

G.O.A.T. adaptations (shape only, never the rule):
- ORACLE keys candidates ``eventId|type_key`` from method-file records
  (``records[].candidates[]``). G.O.A.T. has no ``type_key``; the key
  is ``eventId|market_family|market|outcome`` from a verdicts file
  (``verdicts[_v6_corrected].json`` — a list of verdict dicts). The
  first-write-wins rule is unchanged.
- The store lives in the run folder: ``<run_dir>/odds_open_<date>.json``.
  Atomic write is temp file + ``os.replace`` (stdlib; ORACLE uses
  ``tools.atomic_io.atomic_replace_with_retry``).
- ``movement = (odds_open - close) / odds_open`` (learning.py:33-34,
  87-96) — the market's OWN line movement, computed ONLY from a
  stamped ``odds_open``. The board price is NOT a substitute: against
  the same close it would make movement a function of CLV. Null
  without a stamped open.

THE GATE DOES NOT NEED MOVEMENT. This module is ported because the
entry-4 brief asked for the locate-or-deviate answer and the movement
metric; the significance gate reads RPS/ROI only. Item 5's build_rows
consumes ``odds_open``/``movement`` per candidate.

Where it is called in G.O.A.T. (integration note for the coordinator):
after the analysis step writes the day's verdicts file, and again on
any later run of the same date (midday refresh / re-run) — the second
run stamps the first run's prices. It is a post-analysis step, NOT an
acquire.py stage: acquire.py does not know the board price.

Stdlib only.
"""

import json
import os


def _key(verdict):
    """Candidate key: eventId|market_family|market|outcome."""
    return "|".join([
        str(verdict.get("eventId", "")),
        str(verdict.get("market_family", verdict.get("market", ""))),
        str(verdict.get("market", "")),
        str(verdict.get("outcome", verdict.get("bookAs", ""))),
    ])


def _verdicts(doc):
    """Yield verdict dicts from a verdicts file (bare list, or
    {"verdicts": [...]} / {"rows": [...]})."""
    if isinstance(doc, list):
        yield from (v for v in doc if isinstance(v, dict))
    elif isinstance(doc, dict):
        for v in doc.get("verdicts") or doc.get("rows") or []:
            if isinstance(v, dict):
                yield v


def _price(verdict):
    odds = verdict.get("odds")
    if isinstance(odds, bool):
        return None
    try:
        v = float(odds)
    except (TypeError, ValueError):
        return None
    return v if v > 1.0 else None


def stamp_odds_open(verdicts, store_path, seed_path=None):
    """Stamp ``odds_open`` onto verdicts in place (first-write-wins).

    ``verdicts``: list of verdict dicts (mutated in place — a verdict
    already seen gets ``odds_open`` set; a first sighting gets none
    this run but is recorded in the store). ``store_path``: the
    per-date store (``odds_open_<date>.json``). ``seed_path``: an
    earlier verdicts file to seed a missing store from (its own
    ``odds_open``, else its ``odds``).

    Returns (stamped_count, recorded_count). Never raises on an
    unreadable store/seed — starts empty. Raises OSError only if the
    store write itself fails (the caller logs it; the run continues
    without opens for that date).
    """
    seen = {}
    try:
        with open(store_path, encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict) and isinstance(loaded.get("odds"), dict):
            seen = dict(loaded["odds"])
    except FileNotFoundError:
        if seed_path is not None:
            try:
                with open(seed_path, encoding="utf-8") as f:
                    seed_doc = json.load(f)
                for v in _verdicts(seed_doc):
                    price = v.get("odds_open")
                    if price is None:
                        price = _price(v)
                    if isinstance(price, (int, float)) and not isinstance(price, bool):
                        seen.setdefault(_key(v), price)
            except (OSError, ValueError):
                pass
    except (OSError, ValueError):
        pass
    stamped = 0
    fresh = {}
    for v in verdicts:
        k = _key(v)
        if k in seen:
            v["odds_open"] = seen[k]
            stamped += 1
        else:
            price = _price(v)
            if price is not None:
                fresh.setdefault(k, price)
    if fresh or not os.path.exists(store_path):
        merged = {**fresh, **seen}  # earlier prices win over this run
        tmp = f"{store_path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"odds": merged}, ensure_ascii=False, indent=1) + "\n")
        os.replace(tmp, store_path)
    return stamped, len(fresh)


def movement(odds_open, close):
    """(odds_open - close) / odds_open, or None without a stamped open
    (learning.py). The board price is NOT a substitute."""
    if odds_open is None or close is None:
        return None
    try:
        o, c = float(odds_open), float(close)
    except (TypeError, ValueError):
        return None
    if o <= 0 or c <= 0:
        return None
    return (o - c) / o


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Stamp odds_open onto a verdicts file (first-write-wins).")
    ap.add_argument("verdicts", help="verdicts JSON file (updated in place)")
    ap.add_argument("--store", required=True, help="odds_open_<date>.json path")
    ap.add_argument("--seed", default=None, help="earlier verdicts file to seed from")
    args = ap.parse_args(argv)
    with open(args.verdicts, encoding="utf-8") as f:
        doc = json.load(f)
    rows = doc if isinstance(doc, list) else doc.get("verdicts", doc)
    stamped, fresh = stamp_odds_open(rows, args.store, seed_path=args.seed)
    with open(args.verdicts, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(json.dumps({"stamped": stamped, "recorded_fresh": fresh,
                      "store": args.store}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
