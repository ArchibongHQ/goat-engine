#!/usr/bin/env python3
"""FootyMetrics league-rates refresh for the GOAT AI night-before prep.

Canonical live copy. The prep seeds tomorrow's run folder with this
script from the live files dir, then runs it there. It must never
carry a hardcoded date: the run-folder-only copies (8-14 Dec 2026)
each hardcoded their own WORK/DATE, so copying one forward without
editing would have written the previous day's output names.

Fetches the FootyMetrics league index (https://footymetrics.com/leagues),
matches it against the distinct league names in fixtures.json, and fetches
the matched league pages into raw/. Matching tiers (recorded, never hidden):
  exact   — normalised fixture league == normalised index name
  compact — same after removing all spaces
  loose   — one normalised name is a prefix of the other, or one endswith
            the other (min 3 chars). Loose matches MUST be verified at
            02:00 before use; they are listed in the log + JSON.
Unmatched fixture leagues (cups/internationals/U21s/obscure) are expected
and recorded, never an error. Exit 0 on a completed run; a failed index
fetch is logged and the run continues with 0 matched. Exit 1 only when
fixtures.json cannot be read.

Run date comes from --date, else the run folder's YYYY-MM-DD basename
(the prep creates tomorrow's folder, so the basename is
authoritative), else tomorrow in Africa/Lagos.
Run: python3 footymetrics_prep.py [--run-dir DIR] [--date YYYY-MM-DD]
     (cwd = run folder, GOAT_RUN_DIR exported)
"""
import argparse
import json, os, re, subprocess, sys, unicodedata
from datetime import datetime, timedelta, timezone

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
LOG = []

def log(msg):
    print(msg, flush=True)
    LOG.append(f"{datetime.now(timezone.utc).strftime('%H:%M:%S')} {msg}")

def resolve_run_date(work, explicit=None):
    if explicit:
        if not DATE_RE.match(explicit):
            raise ValueError(f"--date must be YYYY-MM-DD, got {explicit!r}")
        return explicit
    base = os.path.basename(os.path.normpath(work))
    if DATE_RE.match(base):
        return base
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Africa/Lagos"))
    except Exception:  # noqa: BLE001 - fall back to local clock
        now = datetime.now()
    return (now + timedelta(days=1)).strftime("%Y-%m-%d")

def norm(name):
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for suf in (" fc", " cf", " sc", " afc", " ac", " u21", " u23", " ii", " b"):
        if s.endswith(suf):
            s = s[:-len(suf)].strip()
    return s

def curl_get(url, out_path, max_attempts=3):
    backoff = 2.0
    for attempt in range(1, max_attempts + 1):
        try:
            r = subprocess.run(["curl", "-sL", "-m", "30", "-A", UA,
                                "-o", out_path, "-w", "%{http_code}", url],
                               capture_output=True, text=True, timeout=40)
        except Exception as e:
            log(f"  curl {url[:80]} attempt {attempt}: exception {e}")
            if attempt < max_attempts:
                import time; time.sleep(backoff); backoff *= 2
            continue
        code = (r.stdout or "").strip()
        if r.returncode == 0 and code == "200" and os.path.getsize(out_path) > 0:
            return True
        log(f"  curl {url[:80]} attempt {attempt}: exit={r.returncode} http={code or '?'}")
        if attempt < max_attempts:
            import time; time.sleep(backoff); backoff *= 2
    return False

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir",
                    default=os.environ.get("GOAT_RUN_DIR") or os.getcwd())
    ap.add_argument("--date", default=None, help="YYYY-MM-DD")
    args = ap.parse_args(argv)
    work = os.path.normpath(args.run_dir)
    date = resolve_run_date(work, args.date)
    raw = os.path.join(work, "raw")
    LOG.clear()
    os.makedirs(raw, exist_ok=True)
    fixtures_path = os.path.join(work, "fixtures.json")
    try:
        fixtures = json.load(open(fixtures_path, encoding="utf-8"))
    except (OSError, ValueError) as e:
        log(f"FATAL: cannot read {fixtures_path}: {e}")
        return 1
    fixture_leagues = sorted({f.get("league", "") for f in fixtures if f.get("league")})
    log(f"fixture leagues: {len(fixture_leagues)} from {len(fixtures)} fixtures")

    index_path = os.path.join(raw, "footymetrics_leagues.html")
    ok = curl_get("https://footymetrics.com/leagues", index_path)
    if not ok:
        log("index fetch FAILED — no leagues indexed; continuing with 0 matched")
        out = {"date": date, "index_file": "raw/footymetrics_leagues.html",
               "index_ok": False, "leagues_indexed": 0,
               "fixture_leagues": len(fixture_leagues), "matched": 0,
               "matched_exact": 0, "matched_compact": 0, "loose_matches": [],
               "pages_fetched": 0, "failed": 1, "page_files": [],
               "unmatched_fixture_leagues": fixture_leagues,
               "note": "FootyMetrics index fetch failed; 02:00 run retries."}
        with open(os.path.join(work, f"footymetrics_prep_{date}.json"), "w") as f:
            json.dump(out, f, indent=1)
        with open(os.path.join(work, f"footymetrics_prep_{date}.log"), "w") as f:
            f.write("\n".join(LOG) + "\n")
        return 0

    html = open(index_path, encoding="utf-8", errors="replace").read()
    league_links = {}
    for m in re.finditer(r'href="(/leagues/\d+-[^"]+)"[^>]*>(.*?)</a>', html, flags=re.S):
        name = re.sub(r"<[^>]+>", " ", m.group(2))
        name = re.sub(r"\s+", " ", name).strip()
        if name:
            league_links[norm(name)] = ("https://footymetrics.com" + m.group(1), name)
    log(f"leagues indexed: {len(league_links)} ({os.path.getsize(index_path)} bytes index)")

    compact_index = {"".join(k.split()): v for k, v in league_links.items()}
    matched, loose, page_files = {}, [], []
    failed = 0
    for fl in fixture_leagues:
        n = norm(fl)
        if n in league_links:
            matched[fl] = ("exact", league_links[n])
            log(f"  exact   fixture='{fl}' -> index='{league_links[n][1]}'")
        elif "".join(n.split()) in compact_index:
            matched[fl] = ("compact", compact_index["".join(n.split())])
            log(f"  compact fixture='{fl}' -> index='{compact_index[''.join(n.split())][1]}'")
        else:
            # loose: prefix / endswith in either direction, min 3 chars
            best = None
            for idx_norm, (url, idx_name) in league_links.items():
                if len(n) >= 3 and len(idx_norm) >= 3 and (
                        idx_norm.startswith(n) or n.startswith(idx_norm)
                        or idx_norm.endswith(n) or n.endswith(idx_norm)):
                    best = (url, idx_name)
                    break
            if best:
                matched[fl] = ("loose", best)
                loose.append({"fixture": fl, "index": best[1], "url": best[0]})
                log(f"  loose   fixture='{fl}' -> index='{best[1]}'")
    exact = sum(1 for v in matched.values() if v[0] == "exact")
    compact = sum(1 for v in matched.values() if v[0] == "compact")
    log(f"matched: {len(matched)}/{len(fixture_leagues)} (exact={exact} compact={compact} loose={len(loose)})")

    seen_urls = set()
    for fl, (tier, (url, idx_name)) in sorted(matched.items()):
        if url in seen_urls:
            continue
        seen_urls.add(url)
        safe = re.sub(r"[^a-z0-9]+", "_", norm(idx_name)).strip("_")
        dest = os.path.join(raw, f"footymetrics_league_{safe}.html")
        if curl_get(url, dest):
            page_files.append(os.path.basename(dest))
            log(f"  fetched {tier} '{idx_name}' ({os.path.getsize(dest)} bytes) -> {os.path.basename(dest)}")
        else:
            failed += 1
            log(f"  FAILED {tier} '{idx_name}' ({url})")

    unmatched = [fl for fl in fixture_leagues if fl not in matched]
    out = {"date": date, "index_file": "raw/footymetrics_leagues.html",
           "index_ok": True, "leagues_indexed": len(league_links),
           "fixture_leagues": len(fixture_leagues), "fixtures_source": "fixtures.json league names",
           "matched": len(matched), "matched_exact": exact, "matched_compact": compact,
           "loose_matches": loose, "pages_fetched": len(page_files), "failed": failed,
           "page_files": page_files, "unmatched_fixture_leagues": unmatched,
           "note": "Loose matches MUST be verified at 02:00 before use."}
    with open(os.path.join(work, f"footymetrics_prep_{date}.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(work, f"footymetrics_prep_{date}.log"), "w") as f:
        f.write("\n".join(LOG) + "\n")
    log(f"DONE footymetrics: {len(matched)}/{len(fixture_leagues)} matched, {len(page_files)} pages, {failed} failed")
    return 0

if __name__ == "__main__":
    sys.exit(main())
