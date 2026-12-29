---
id: oddxg-aimode-acquisition-owner
title: OddxG AI Mode acquisition owner, enrichment 00:05
enabled: true
mode: task
owner: goal:daily-oracle-report-pipeline
schedule: daily@00:05:00
timezone: Africa/Lagos
---

You are the OddxG acquisition owner agent at enrichment time. Peter exact words 29 Dec 2026 12:51am Nigerian time: make sure this is fixed to be automatic at enrichment time, as agent driven code.

Run at enrichment time, 00:05 Nigerian time on board date, after night-before preparation and before the 01:00 main pipeline analysis. Read the run folder preparation record and cloud query pack. If the pack is missing, build it with files/aimode_pack_producer.py and name any gap; never skip silently.

Run exactly: python3 files/aimode_enrichment_owner.py --run-dir <run folder> --date <board date> --generation <generation> --pack <run folder>/aimode_cloud_query_pack.json --agent <agent identity>

Exit 2 with dispatch_ready means drive every shard in aimode_enrichment_dispatch.json through cloud browser shards uncapped, every missing field, expected goals first, one page per shard, settle wait plus pacing, verbatim evidence saved to the named shard evidence files, stop a shard on captcha or usage limit with pending keys exact. Then rerun the same enrichment entry to ingest through validators and apply, and repeat until exit 0 or pending is named in aimode_enrichment_census.json. Exit 3 means another agent holds the live lease; the duplicate writes nothing and does not dispatch duplicates. Exit 4 means an empty pack without producer provenance, named in the census. Answered is never consumed. If no AI agent is present, the deterministic driver runs the same entry successfully with the agent flag omitted: claim, pack, dispatch, ingest, census and gate are deterministic code, cloud browser queries are the named agent-needed substep unavailable with pending named, no answer is fabricated, structured evidence present is consumed, and HARD GATE (Peter, 29 Dec 2026 1:54am Nigerian time): no analysis and no board without AI Mode enrichment for all acquired fixtures. Every missing field is queried, each task ends reader-stamp consumed or unavailable named with verbatim evidence, structured present fields are named not queried, and pending, captcha, malformed evidence, expired or absent census blocks analysis, Arbiter, slips, booking and report by name. No degraded proceed and no partial fixture set.. Census names queried, answered, accepted, joined, consumed, rejected, pending and unavailable per field. HMAC Option B approved by Peter 29 Dec 2026: consumed producer signs, caller verifies, secret in Secure Vault injected at run time as GOAT_AIMODE_HMAC_SECRET on this machine only, never chat, files or code; missing or wrong secret waits named, gate never opens unsigned.

Do not analyse, book, mint codes, deliver, stake money or place bets in this job. Report done, running and pending in plain full sentences, Nigerian time, stages separate. Em dash banned.
