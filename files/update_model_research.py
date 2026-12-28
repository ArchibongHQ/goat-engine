#!/usr/bin/env python3
"""Fold the preview research (research/slice_*.json) into model_2026-12-06.json.

Per fixture: previews count -> Data +15 (>=5) / +5 (>=1); team-news
(injury/suspension/lineup facts) -> Data +10; thin recomputed (data < 40);
news_note summarised; research recommendation + contradiction + key facts
stored in notes for rationale writing. Never invents a preview: counts come
straight from the research files.
Run: python3 update_model_research.py
"""
import json, os, re, stat, sys, tempfile
from datetime import datetime, timezone

WORK = "/home/hatch/workspace/daily-runs/2026-12-06"
NEWS_RE = re.compile(r"injur|suspend|line-?up|unavailable|doubtful|ruled out|"
                     r"returns from injury|squad named|missing|out \(|concussion",
                     re.IGNORECASE)


def _write_json(path, doc):
    """Write a JSON doc through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written model file behind,
    and a fixed temp name could be planted as a hardlink or symlink
    and written through, so the temp file is created exclusively in
    the target folder, flushed and fsynced, given the existing file
    mode with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. The byte
    format is unchanged. A failure removes only this temp, keeps the
    old target, and re-raises under the existing contract.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".update-model-research-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def rec_market(fx):
    rm = fx.get("recommended_market")
    if isinstance(rm, dict):
        return rm.get("market"), rm.get("confidence_pct")
    conf = fx.get("confidence_pct")
    return rm, conf


def main():
    mpath = os.path.join(WORK, "model_2026-12-06.json")
    m = json.load(open(mpath))
    research = {}
    for s in "ABCD":
        d = json.load(open(os.path.join(WORK, "research", f"slice_{s}.json")))
        for fx in d.get("fixtures", []):
            eid = fx.get("eventId") or fx.get("event_id")
            if eid:
                research[eid] = fx
    missing = [eid for eid in m["order"] if eid not in research]
    if missing:
        print("WARNING: no research for", missing)
    for eid in m["order"]:
        fx = research.get(eid)
        if not fx:
            continue
        pv = fx.get("previews_found")
        if isinstance(pv, list):
            pv = len(pv)
        pv = int(pv or 0)
        sources = fx.get("preview_sources") or []
        if isinstance(sources, str):
            sources = [sources]
        rm, conf = rec_market(fx)
        facts = fx.get("key_facts") or []
        fact_texts = []
        for f in facts:
            if isinstance(f, dict):
                fact_texts.append(f.get("fact", ""))
            elif isinstance(f, str):
                fact_texts.append(f)
        has_news = any(NEWS_RE.search(t) for t in fact_texts)
        md = m["model"][eid]
        md["data"] = md["data"] + (15 if pv >= 5 else (5 if pv >= 1 else 0)) \
            + (10 if has_news else 0)
        m["meta"][eid]["previews"] = pv
        m["meta"][eid]["thin"] = md["data"] < 40
        md["news_note"] = (f"{pv} previews ({', '.join(sources[:3])}); "
                           f"research pick {rm} ({conf}%)" if rm else
                           f"{pv} previews; no research pick")
        m["notes"][eid].update({
            "previews": pv,
            "preview_sources": sources,
            "research_pick": rm,
            "research_conf": conf,
            "research_reasoning": (fx.get("reasoning") or
                                   (fx["recommended_market"].get("reasoning", "")
                                    if isinstance(fx.get("recommended_market"), dict) else "")),
            "contradiction": fx.get("contradiction") or "",
            "key_facts": fact_texts,
            "has_team_news": has_news,
        })
    _write_json(mpath, m)
    print(f"research folded: {len(research)} fixtures, missing: {missing}")
    for eid in m["order"]:
        md = m["model"][eid]
        print(f"  {m['meta'][eid]['kickoff']} {m['meta'][eid]['home'][:20]:20s} "
              f"previews={m['meta'][eid]['previews']} data={md['data']} "
              f"thin={m['meta'][eid]['thin']} rec={m['notes'][eid].get('research_pick')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
