#!/usr/bin/env python3
"""Golden-master hook for the C1 merged verifier (coordinate with E7).

Freezes one run's inputs + verifier outputs into a golden-master
directory with a sha256 manifest, so later verifier changes can be
regression-tested against a pinned board.

Usage:
    python3 freeze.py --run-dir <dir> --golden-dir <dir> [--date YYYY-MM-DD]
                      [--verdicts verdicts_v6_corrected.json]
                      [--allow-incomplete] [--check]

--run-dir holds verdicts.json (or the file named by --verdicts),
slips.json, events.json, enrichment_v2.json (or enrichment.json), and,
after a verifier run, verifier_result_<date>.json +
verifier_swaps_<date>.json.

Field-completeness gate: the 1 Dec board (verdicts.json) lacks the B1
fields the verifier re-derives from (market_id, market_family,
raw_prob, p_win/p_draw on DNB/DC, score_breakdown, previews_found).
freeze.py REFUSES to pin a board that fails field-completeness unless
--allow-incomplete is passed — a golden master must be a board the
verifier can actually re-derive from, or the regression is meaningless.
The corrected corpus (verdicts_v6_corrected.json, 124 verdicts with B1
fields) is the default golden corpus.

--check verifies a frozen directory against its manifest (exit 0 =
intact, 1 = mismatch/missing, 2 = usage).
"""
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone

B1_REQUIRED = ("market_id", "market_family", "raw_prob")
B1_DNB_DC = ("p_win", "p_draw")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _verdicts_of(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("verdicts") or data.get("legs") or []
    return []


def field_completeness(verdicts):
    """(complete, total, problems, dnb_dc_gaps): the HARD gate is the
    core B1 triple (market_id, market_family, raw_prob) on every
    SELECTION verdict — those are the legs the verifier re-derives.
    NO_BET verdicts are exempt (no market selected, nothing to carry).
    DNB/DC p_win/p_draw gaps are a SEPARATE, soft signal: the verifier
    degrades gracefully on them (D2/D3 DISAGREE per rule 25), so they
    are counted and recorded in the manifest, not a refusal — but they
    ARE a real board defect (the FCSB gap persists in the corrected
    1 Dec file: 15 of 27 DNB/DC verdicts lack them), so the count is
    printed loudly on every freeze."""
    problems = []
    dnb_dc_gaps = []
    total = 0
    for v in verdicts:
        if not isinstance(v, dict):
            continue
        total += 1
        if str(v.get("verdict") or "").strip().upper() == "NO_BET":
            continue
        missing = [f for f in B1_REQUIRED if v.get(f) in (None, "")]
        if missing:
            problems.append({"eventId": v.get("eventId"),
                             "missing": missing})
        family = str(v.get("market_family") or "").strip().lower()
        market = str(v.get("market") or "").strip().lower()
        if family in ("draw_no_bet", "double_chance") or "draw no bet" in market \
                or "double chance" in market:
            gap = [f for f in B1_DNB_DC if v.get(f) is None]
            if gap:
                dnb_dc_gaps.append({"eventId": v.get("eventId"),
                                    "missing": gap})
    return (len(problems) == 0, total, problems, dnb_dc_gaps)


def freeze(run_dir, golden_dir, date, verdicts_name, allow_incomplete):
    verdicts_path = os.path.join(run_dir, verdicts_name)
    if not os.path.exists(verdicts_path):
        print("freeze: no verdicts file at %s" % verdicts_path)
        return 2
    verdicts = _verdicts_of(_load(verdicts_path))
    complete, total, problems, dnb_dc_gaps = field_completeness(verdicts)
    if dnb_dc_gaps:
        print("freeze: WARNING — %d DNB/DC verdict(s) lack p_win/p_draw "
              "(verifier degrades to D2/D3 DISAGREE per rule 25); "
              "recorded in the manifest, not a refusal" % len(dnb_dc_gaps))
    if not complete and not allow_incomplete:
        print("freeze: REFUSING to pin an incomplete board "
              "(%d SELECTION verdict(s) missing the B1 core triple; "
              "use --allow-incomplete to pin anyway)" % len(problems))
        for p in problems[:10]:
            print("  - %s: missing %s" % (p["eventId"], ", ".join(p["missing"])))
        if len(problems) > 10:
            print("  ... and %d more" % (len(problems) - 10))
        return 2
    os.makedirs(golden_dir, exist_ok=True)
    manifest = {"date": date, "verdicts_file": verdicts_name,
                "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
                "field_complete": complete, "verdicts_total": total,
                "verdicts_incomplete": len(problems),
                "dnb_dc_incomplete": len(dnb_dc_gaps),
                "allow_incomplete": bool(allow_incomplete),
                "files": {}}
    candidates = [verdicts_name, "slips.json", "events.json",
                  "enrichment_v2.json", "enrichment.json",
                  "engine_selfcheck_result_%s.json" % date,
                  "verifier_result_%s.json" % date,
                  "verifier_swaps_%s.json" % date]
    for name in candidates:
        src = os.path.join(run_dir, name)
        if not os.path.exists(src):
            continue
        dst = os.path.join(golden_dir, name)
        shutil.copyfile(src, dst)
        manifest["files"][name] = _sha256(dst)
    with open(os.path.join(golden_dir, "manifest.json"), "w",
              encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=1, sort_keys=True)
    print("freeze: pinned %d file(s) to %s (field_complete=%s, %d/%d verdicts, "
          "%d DNB/DC gap(s))" % (len(manifest["files"]), golden_dir, complete,
                                 total - len(problems), total, len(dnb_dc_gaps)))
    return 0


def check(golden_dir):
    manifest_path = os.path.join(golden_dir, "manifest.json")
    if not os.path.exists(manifest_path):
        print("check: no manifest.json in %s" % golden_dir)
        return 2
    manifest = _load(manifest_path)
    bad = []
    for name, want in (manifest.get("files") or {}).items():
        path = os.path.join(golden_dir, name)
        if not os.path.exists(path):
            bad.append("%s: missing" % name)
        elif _sha256(path) != want:
            bad.append("%s: hash mismatch" % name)
    if bad:
        print("check: GOLDEN MASTER CORRUPT — %s" % "; ".join(bad))
        return 1
    print("check: golden master intact (%d file(s), date %s)"
          % (len(manifest.get("files") or {}), manifest.get("date")))
    return 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    opt = {"run_dir": None, "golden_dir": None, "date": None,
           "verdicts": "verdicts_v6_corrected.json",
           "allow_incomplete": False, "check": False}
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--allow-incomplete":
            opt["allow_incomplete"] = True
            i += 1
        elif arg == "--check":
            opt["check"] = True
            i += 1
        elif arg.startswith("--") and i + 1 < len(args):
            opt[arg[2:].replace("-", "_")] = args[i + 1]
            i += 2
        else:
            print("freeze: unexpected argument %s" % arg)
            return 2
    if opt["check"]:
        if not opt["golden_dir"]:
            print("freeze: --check needs --golden-dir")
            return 2
        return check(opt["golden_dir"])
    if not opt["run_dir"] or not opt["golden_dir"]:
        print("usage: freeze.py --run-dir <dir> --golden-dir <dir> "
              "[--date YYYY-MM-DD] [--verdicts <file>] [--allow-incomplete] [--check]")
        return 2
    date = opt["date"] or datetime.now(timezone.utc).date().isoformat()
    return freeze(opt["run_dir"], opt["golden_dir"], date,
                  opt["verdicts"], opt["allow_incomplete"])


if __name__ == "__main__":
    raise SystemExit(main())
