"""Repair EV/edge fields on reused verdicts (A5/C4).

Usage: python3 repair_pricing.py verdicts.json [events.json] out.json

Deterministic and idempotent: every EV/edge field is recomputed by
goat_pricing.repair_verdict_pricing. With an events file, Double
Chance picks are priced from the actual DC odds triple in the event
packet, margin removed. Without it, DC edge claims are suppressed
with a flag. A uniform implied placeholder always suppresses.
"""
import json
import sys

from goat_pricing import repair_verdict_pricing

DC_OUTCOMES = ("Home or Draw", "Home or Away", "Draw or Away")


def dc_triples(events):
    out = {}
    for e in events or []:
        for m in ((e.get("odds") or {}).get("markets") or []):
            if str(m.get("name") or "") == "Double Chance":
                o = m.get("outcomes") or {}
                if all(isinstance(o.get(k), (int, float))
                       for k in DC_OUTCOMES):
                    out[e.get("eventId")] = {
                        "1X": o["Home or Draw"], "12": o["Home or Away"],
                        "X2": o["Draw or Away"]}
    return out


def main(argv):
    if len(argv) not in (3, 4):
        print(__doc__)
        return 2
    with open(argv[1], encoding="utf-8") as f:
        doc = json.load(f)
    verdicts = doc["verdicts"] if isinstance(doc, dict) else doc
    triples = {}
    if len(argv) == 4:
        with open(argv[2], encoding="utf-8") as f:
            events = json.load(f)
        triples = dc_triples(
            events if isinstance(events, list) else events.get("events"))
    repaired = [repair_verdict_pricing(v, dc_odds=triples.get(v.get("eventId")))
                for v in verdicts]
    if isinstance(doc, dict):
        doc = dict(doc, verdicts=repaired)
    else:
        doc = repaired
    with open(argv[-1], "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    suppressed = [v for v in repaired if v.get("edge_suppressed")]
    print("repair_pricing: %d verdicts, %d edge-suppressed %s"
          % (len(repaired), len(suppressed),
             [(v.get("home"), v.get("edge_suppressed_reason"))
              for v in suppressed]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
