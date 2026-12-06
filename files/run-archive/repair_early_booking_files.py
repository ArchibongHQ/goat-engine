#!/usr/bin/env python3
"""Repair early_booking.json / early_codes.json to the 1 Dec booking schema.

No re-booking: reads the authoritative early_booking_journal.json (live
codes minted by book_early_slips.py) + early_slips.json and rewrites the
two record files in the shape run_checklist.py's book-verify expects:
  booking slip: code, loadUrl, requested, booked, ticket_legs, totalOdds,
    booked_legs [{eventId, match, bound_market, bound_outcome, bound_odds,
    analysed_odds, bound_market_id, bound_specifier, bound_outcome_id,
    fallback}], unmatched []
  codes file: {"slips": [{"category", "code", ...}, ...]} (a LIST)
"""
import json, math, os
from datetime import datetime, timezone

RUN = "/home/hatch/workspace/daily-runs/2026-12-03"

def ts():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

journal = json.load(open(os.path.join(RUN, "early_booking_journal.json")))
slips_doc = json.load(open(os.path.join(RUN, "early_slips.json")))
slips = {s["name"]: s for s in slips_doc["slips"]}

booking = {"date": "2026-12-03", "run": "early_pass",
           "booked_at_utc": ts(), "slips": {}}
codes = {"date": "2026-12-03", "run": "early_pass",
         "generated_at_utc": ts(), "slips": []}
for name, j in journal["slips"].items():
    assert j.get("status") == "booked", (name, j)
    s = slips[name]
    leg_by_id = {l["eventId"]: l for l in s["legs"]}
    booked_legs = []
    for jl in j["legs"]:
        sl = leg_by_id[jl["eventId"]]
        booked_legs.append({
            "eventId": jl["eventId"], "match": jl["match"],
            "bound_market": jl["market"], "bound_outcome": jl["outcome"],
            "bound_odds": jl["odds_live"], "analysed_odds": jl["odds_analysed"],
            "bound_market_id": sl["market_id"],
            "bound_specifier": sl["specifier"],
            "bound_outcome_id": None,  # outcome ids are not persisted in the journal; C9 checks marketId/specifier/outcome only
            "fallback": None,
        })
    total = round(math.prod(x["bound_odds"] for x in booked_legs), 2)
    assert abs(total - j["combined_odds_live"]) <= 0.02, (name, total, j["combined_odds_live"])
    booking["slips"][name] = {
        "status": "booked", "code": j["code"], "loadUrl": j["loadUrl"],
        "ticket_legs": j["ticket_legs"], "requested": j["requested_legs"],
        "booked": j["booked_legs"], "totalOdds": total,
        "combined_odds_analysed": j["combined_odds_analysed"],
        "unmatched": [], "booked_at_utc": j["booked_at_utc"],
        "booked_legs": booked_legs,
    }
    codes["slips"].append({"category": name, "code": j["code"],
                           "status": "booked", "loadUrl": j["loadUrl"],
                           "legs": j["booked_legs"], "combined_odds": total})

with open(os.path.join(RUN, "early_booking.json"), "w") as f:
    json.dump(booking, f, indent=2)
with open(os.path.join(RUN, "early_codes.json"), "w") as f:
    json.dump(codes, f, indent=2)
print(f"rewrote early_booking.json + early_codes.json for {len(codes['slips'])} slips")
for c in codes["slips"]:
    print(f"  {c['category']}: {c['code']} ({c['legs']} legs, {c['combined_odds']})")
