# Gismo terms check — Karpathy Loop Phase 1, Slice B (Step 2, D6)

**Date:** 3 Dec 2026, ~09:33 WAT (08:33 UTC)
**Checked by:** Slice B agent (gismo current-season stats pull)
**Scope:** whether bulk harvesting of Sportradar's gismo widget backend
(`stats.fn.sportradar.com`, the backend behind SportyBet's stats widgets) is
permitted, before any bulk pull.
**Gstack session:** 782-1796286720-c3c6c85a

## Verdict: BULK USE PROHIBITED — bulk pull STOPPED, no gismo data pulled

No public term authorises direct bulk calls to the gismo backend. Three
independent, publicly visible sources point the same way, and the host's own
`robots.txt` disallows all automated access to the whole host. Per the task
instruction ("if the terms check says bulk use is prohibited, STOP the bulk
pull and report that finding — do not proceed"), **Step 2 does not proceed
via gismo. Zero gismo requests were made by this slice** (no match_info, no
stats_season_*, no stats_team_* calls). The small-pull fallback does not
apply: the finding is not "unclear", it is prohibited, so no pull of any size
was made under this slice.

This is a terms assessment from publicly visible documents, not legal advice.
The judgement below quotes the operative clauses so the coordinator / Peter
can re-weigh it.

## 1. Host robots.txt — disallows everything

Source: `https://stats.fn.sportradar.com/robots.txt`, fetched 3 Dec 2026 ~08:33 UTC.
Verbatim, in full:

```
User-agent: *
Disallow: /
```

The entire gismo host disallows all automated access for all user-agents.
This is the host that serves every gismo query (`match_info`, `stats_season_*`,
`stats_team_*`). A bulk harvest is automated access to a host that says no to
all of it.

## 2. Sportradar Master Terms and Conditions (developer site)

Source: `https://developer.sportradar.com/sportradar-updates/page/terms-and-conditions`
— "SPORTRADAR US - MASTER TERMS AND CONDITIONS", last updated 13 Nov 2026,
read 3 Dec 2026. These terms govern (1) any free trial registered on the
Sportradar developer website and (2) any Order Form. G.O.A.T. holds neither:
we are not a registered trial Customer and have no Order Form, so **no
licence has been granted to us at all** for Sportradar data or products —
including the widget backend, which §1.18 defines as a "Product"
("any visual, editorial or data product, including but not limited to
widgets, cards, API or other interface").

Operative restrictions (all binding on a Customer; a fortiori no grant exists
for a non-customer harvesting the backend directly):

- **§2.1** — "Customer shall not use, or permit any third party to use, the
  Services/Rights or any related data, content or outputs **for any prediction
  market, trading platform, financial product or similar offering without
  Company's prior written consent**... Any breach shall constitute a material
  breach." G.O.A.T. is a game-outcome prediction system whose output is
  betting selections — squarely the use pattern this clause reserves to
  written consent.
- **§2.2(vii)** — Customer must not "reproduce, modify, display, perform,
  transmit, distribute or otherwise use or exploit in any manner the Data or
  Content **other than display on the Properties authorized** for the Products
  through which the Data or Content was obtained." Bulk download + storage +
  analysis is not display on an authorised Property.
- **§2.3** — use is provided "only to enable Customer's display of Data and
  Content **on the Properties specified for the applicable Product**", and not
  "in connection with any website, mobile application or other online service
  other than such Properties."
- **§2.10 No Gambling** — "Customer will not, directly or indirectly, use the
  Products in connection with or in combination with **any gambling or
  betting-related purposes without express written approval** from Company."
- **§3.1 (Free Trial)** — even a registered trial is "solely for purposes of
  internally evaluating the Products" with "no commercial use or any use
  involving publication or display of the Data or Content in any form or
  media", and §3.2(vi) bars reproducing/exploiting Data "other than internal
  use by Customer for purposes of evaluating whether Customer wants to enter
  into a paid Service subscription."

## 3. Sportradar Widget Terms and Conditions for Publishers

Source: `https://developer.sportradar.com/sportradar-updates/page/widget-terms-and-conditions-for-publishers`
(19.08.2021), read 3 Dec 2026. This is the agreement under which a publisher
(here, SportyBet) may display Sportradar widgets. It licenses the **publisher**
to display the widget as provided — §2.2(a): publisher must "display the
Widget – and embed any related API – **as provided by Sportradar, and not
edit it or change it in any way**... without Sportradar's written consent".
It grants nothing to a third party to bypass the widget and call the backend
directly, harvest the underlying data, and store it elsewhere. The widget
backend is a publisher-licensed display product, not a public API.

## 4. SportyBet Terms and Conditions, §E "Use of the Website"

Source: `https://www.sportybet.com/tz/m/help/about/terms-and-conditions/use-of-the-website`
(official SportyBet help pages; same §E text surfaced for the Nigeria-facing
terms), read 3 Dec 2026. Gismo is the stats widget embedded in SportyBet's
site, so SportyBet's own terms also govern the data as presented there:

- **§E.1.1** — "Information accessed by you on the Website (including
  results, **statistics, sporting data and fixture lists**, odds and betting
  figures) is **for your personal use only and the distribution or commercial
  exploitation of such information is strictly prohibited**."
- **§E.3.1 (Fair Use)** — "The Website and SportyBet products may only be
  used **for the purposes of placing bets** on events and/or gaming products."
  Systematic bulk extraction into an analysis database is not placing bets.
- **§E.4.3(a)(iii)** — a user is not permitted to "enter, access or attempt
  to enter or access or otherwise bypass SportyBet's security system or
  **interfere in any way (including but not limited to, robots and similar
  devices)** with the relevant products or the Website". Automated bulk
  harvesting is the pattern this clause names.
- **§E.4.2/4.3** — software made available via the Website may be used only
  "for the purpose of using products on the Website and... for no other
  purposes whatsoever", under a "personal, non-exclusive, non-transferable"
  right.

## 5. What was NOT found (gaps in the terms surface)

- **No gismo-specific public terms page exists.** The `stats.fn.sportradar.com`
  host publishes no terms of use / API terms page that could be found (search
  for the host + "terms"/"robots" returns only the developer-site widget docs
  above). The governing terms are therefore Sportradar's Master T&Cs, the
  Widget T&Cs, and SportyBet's T&Cs — all cited above.
- **SportyBet robots.txt: conflicting third-party reports, not relied upon.**
  One checker (tools.yukai.uk, 26 Nov 2026) reports sportybet.com has no
  robots.txt; another (ai-visibility.lastminutedealshq.com) reports a
  robots.txt permitting core paths. Neither changes the verdict: the
  prohibition rests on the T&Cs and on gismo's own `Disallow: /`, not on
  SportyBet's robots.txt.
- **No gismo terms page grants any scraping/harvesting right.** Absence of a
  permission is not a permission; combined with the four prohibitions above,
  the honest reading is prohibition, not ambiguity.

## 6. Basis for the judgement (summary)

| Source | What it says | Effect on Step 2 |
|---|---|---|
| `stats.fn.sportradar.com/robots.txt` | `User-agent: * / Disallow: /` | All automated access to the gismo host is disallowed |
| Sportradar Master T&Cs §2.1 | No prediction-market/trading use without prior written consent (material breach) | G.O.A.T. is a prediction system for betting — needs consent it does not have |
| Sportradar Master T&Cs §2.2(vii), §2.3 | Data use only as display on authorised Properties under an Order Form | No Order Form exists; bulk download/store/analyse is outside the grant |
| Sportradar Master T&Cs §2.10 | No gambling/betting-related use without express written approval | No approval exists |
| Widget T&Cs for Publishers §2.2(a) | Widget displayed as provided, not edited/changed; licence runs to the publisher | No third-party grant to call the backend directly |
| SportyBet T&Cs §E.1.1, §E.3.1, §E.4.3(a)(iii) | Personal use only; no distribution/commercial exploitation; site only for placing bets; no robots/similar devices | Bulk automated extraction violates all three |

## 7. Consequences and what remains

- **Step 2 (gismo) cannot proceed as scoped.** No seasons covered, no matches
  or teams pulled, no raw files stored by this slice. Disk used: this document
  only (~8 KB).
- **The licensed route is Step 3 (Soccer API trial).** It is the only
  licensed source for the same stats/outcomes data, and it is already the
  plan's system of record. Step 3 should proceed as planned; its trial terms
  (§3 above) permit internal evaluation only, so any trial data used for
  G.O.A.T. analysis must be re-checked against the trial's internal-use-only
  limit before it is relied on beyond evaluation.
- **Flag for the coordinator / Peter (out of this slice's authority to change):
  the daily pipeline already uses gismo for per-match enrichment** (plan §9
  retention note cites ~2,859 gismo files/day). The same terms analysis
  applies to that existing use — the cited clauses draw no bulk-vs-small line;
  the prohibition is on the use pattern (automated extraction of Sportradar
  data for a betting-prediction system outside any licence), not on volume.
  Whether to keep, shrink, or stop the pipeline's gismo enrichment is a
  decision for Peter, not this slice. This slice made no change to the live
  pipeline.
- **Past-season discovery gap: still open, now moot for gismo.** No endpoint
  lists past seasons; season ids are learned only from current matches'
  `match_info`, and `match_info` returns "No such match" for Mar 2025 and
  Aug 2024 matches (Agent B probe, 3 Dec 2026). Even if the terms verdict had
  been different, gismo could only ever have covered the current season.
- **Backfill eventId list unavailable to this slice at run time:** the Phase 1
  staging dir (`~/workspace/scratch/karpathy-loop-phase1-2026-12-03/`) was
  empty when this slice ran (no `backfill/raw/` yet — Slice A had not landed
  it). The daily sweep source (`~/workspace/daily-runs/2026-12-03/events.json`,
  125 events, read-only) was inspected only to confirm the input existed; no
  eventIds were extracted for pulling, because the pull was stopped first.

## 8. Method note

Terms sources were read via public web search and page fetch on 3 Dec 2026
~09:32–09:33 WAT (08:32–08:33 UTC); quotes above are verbatim from the
fetched pages. No login, signup, POST, or gismo API call was made. No live
files or run folders were written to; all output is inside this slice's own
staging dir `b-gismo/`.
