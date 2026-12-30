"""Throwaway probe: dump endpoint-map samples for the Phase 7 integration endpoints."""
import json
import re

m = json.load(open(".tmp/api_discovery/sportybet_endpoint_map.json", encoding="utf-8"))
for e in m["endpoints"]:
    if re.search(r"orderedSportList|pcUpcomingEvents|outrightEventSize|popularAndSportList", e["urlTemplate"]):
        print("==", e["urlTemplate"], "==")
        print(e["sampleBody"][:1200])
        print()