#!/usr/bin/env python3
"""Fold the preview research (research/slice_*.json) into model_2026-12-06.json.

Per fixture: previews count -> Data +15 (>=5) / +5 (>=1); team-news
(injury/suspension/lineup facts) -> Data +10; thin recomputed (data < 40);
news_note summarised; research recommendation + contradiction + key facts
stored in notes for rationale writing. Never invents a preview: counts come
straight from the research files.
Run: python3 update_model_research.py
"""
import json, os, re, sys
from datetime import datetime, timezone

WORK = "/home/hatch/workspace/daily-runs/2026-12-06"
NEWS_RE = re.compile(r"injur|suspend|line-?up|unavailable|doubtful|ruled out|"
                     r"returns from injury|squad named|missing|out \(|concussion",
                     re.IGNORECASE)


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
    tmp = mpath + ".tmp"
    with open(tmp, "w") as f:
        json.dump(m, f, indent=1)
    os.replace(tmp, mpath)
    print(f"research folded: {len(research)} fixtures, missing: {missing}")
    for eid in m["order"]:
        md = m["model"][eid]
        print(f"  {m['meta'][eid]['kickoff']} {m['meta'][eid]['home'][:20]:20s} "
              f"previews={m['meta'][eid]['previews']} data={md['data']} "
              f"thin={m['meta'][eid]['thin']} rec={m['notes'][eid].get('research_pick')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
