#!/usr/bin/env python3
"""Generate the public legal, claims policy and ledger evidence pages.

Sources of truth, all in this repo:
- app/legal/*-DRAFT.md (approved legal text, 18 December 2026)
- app/web-home/calibration.json (real scored records aggregate)
- app/web-home/test/fixtures/ticker-hits-2026-12-15.json (dated edition)

No number is invented here. Figures below the claims policy bars are
withheld: the page prints the bar and the current count, not the figure.
Run from anywhere: python3 app/web-home/tools/generate_public_pages.py
"""
import html
import json
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent
REPO = WEB.parent.parent

BANNER_OLD = "DRAFT LEGAL TEXT, LAWYER LATER. NOT LEGAL ADVICE. NO LAWYER OPINION EXISTS."
BANNER_NEW = ("Approved legal text, 18 December 2026. Bracketed items are "
              "completed from verified records before live money.")
STATUS_OLD = "Status: DRAFT. No lawyer opinion exists yet."
STATUS_NEW = "Status: approved 18 December 2026."
SUB_STATUS_OLD = "Status: DRAFT, 17 Dec 2026. No lawyer opinion exists yet."

LEGAL = [
    ("PRIVACY-DRAFT.md", "privacy.html", "Privacy Policy"),
    ("TERMS-DRAFT.md", "terms.html", "Terms and Conditions"),
    ("REFUND-DRAFT.md", "refund.html", "Refund Policy"),
    ("RESPONSIBLE-USE-DRAFT.md", "responsible.html", "Responsible Betting"),
    ("SUBPROCESSORS-DRAFT.md", "subprocessors.html", "Subprocessors"),
]

CSS = ("body{font-family:system-ui,sans-serif;max-width:46rem;margin:2rem auto;"
       "padding:0 1rem;line-height:1.55;color:#000000;background:#fff}"
       "a{color:#0B6FC4}.bar{height:.7rem;background:#E3F0FB;border-radius:.35rem}"
       ".bar i{display:block;height:100%;background:#2E96FF;border-radius:.35rem}"
       "table{border-collapse:collapse}td,th{border:1px solid #C7D2DC;padding:.4rem .7rem;text-align:left}"
       "footer{margin-top:3rem;font-size:.9rem;color:#44586B}")


BASE = "https://usedefter.app"
DESCRIPTIONS = {
    "terms.html": "Defter terms of service, recorded 23 December 2026. Blocked legal facts are named plainly. No pick is a guaranteed win. 18+.",
    "privacy.html": "Defter privacy notice, recorded 23 December 2026. What is collected, why, and how to use your in-app support thread.",
    "refund.html": "Defter refund policy: no refunds, credit only, except where law requires one. Betting losses are never credited.",
    "responsible.html": "Defter responsible use policy. 18+ only, no guaranteed winnings, pause and self-exclusion stay available.",
    "subprocessors.html": "Service providers Defter uses, in plain words, with the date this list last changed.",
    "claims-policy.html": "How Defter publishes numbers: the bars a figure must pass before it prints, and the evidence behind each public number.",
    "ledger.html": "Defter ledger evidence: dated wins and losses together, with figures withheld below their claims bars.",
}


def page(title, body, name="index.html"):
    desc = DESCRIPTIONS.get(name, "Defter. Honest football analysis, every fixture. No pick is a guaranteed win. 18+.")
    url = BASE + "/" + ("" if name == "index.html" else name)
    t = html.escape(title)
    d = html.escape(desc)
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{t}</title>"
            f'<meta name="description" content="{d}">'
            '<meta name="robots" content="index,follow">'
            f'<link rel="canonical" href="{url}">'
            f'<meta property="og:title" content="{t}">'
            f'<meta property="og:description" content="{d}">'
            '<meta property="og:type" content="website">'
            f'<meta property="og:url" content="{url}">'
            f'<meta property="og:image" content="{BASE}/og.svg">'
            '<meta name="twitter:card" content="summary_large_image">'
            f'<meta name="twitter:title" content="{t}">'
            f'<meta name="twitter:description" content="{d}">'
            f'<meta name="twitter:image" content="{BASE}/og.svg">'
            '<link rel="icon" href="favicon.svg" type="image/svg+xml">'
            f"<style>{CSS}</style></head>\n<body>\n"
            f"{body}\n<footer><p><a href=\"index.html\">Home</a> · "
            "<a href=\"privacy.html\">Privacy</a> · <a href=\"terms.html\">Terms</a> · "
            "<a href=\"refund.html\">Refund Policy</a> · "
            "<a href=\"responsible.html\">Responsible Betting</a> · "
            "<a href=\"claims-policy.html\">Claims and Proof Policy</a> · "
            "<a href=\"ledger.html\">Ledger Evidence</a></p>"
            "<p>18+. Bet responsibly. No pick is a guaranteed win.</p></footer>\n"
            "</body>\n</html>\n")


def inline(text):
    text = html.escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return text


def md_to_html(md):
    out, para, items = [], [], []

    def flush():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()
        if items:
            out.append("<ul>" + "".join("<li>" + inline(i) + "</li>" for i in items) + "</ul>")
            items.clear()

    for line in md.splitlines():
        line = line.rstrip()
        if not line.strip():
            flush()
        elif line.startswith("# "):
            flush(); out.append("<h1>" + inline(line[2:]) + "</h1>")
        elif line.startswith("## "):
            flush(); out.append("<h2>" + inline(line[3:]) + "</h2>")
        elif line.startswith("### "):
            flush(); out.append("<h3>" + inline(line[4:]) + "</h3>")
        elif line.startswith("> "):
            flush(); out.append("<p><strong>" + inline(line[2:].strip("*")) + "</strong></p>")
        elif line.startswith("- "):
            if para: flush()
            items.append(line[2:])
        else:
            para.append(line)
    flush()
    return "\n".join(out)


def legal_pages():
    for src, out_name, _title in LEGAL:
        md = (REPO / "app/legal" / src).read_text()
        assert "Record: 23 December 2026" in md, src
        assert "GOAT" not in md and "[DRAFT" not in md, src
        title = md.splitlines()[0].lstrip("# ").strip()
        # Drafts keep the bracketed entity placeholder and draft status
        # for counsel proof. Public pages never show placeholder brackets
        # or draft wording; blocked facts stay named in plain words.
        public_md = re.sub(r"^> \*\*Operating entity:.*\n", "", md, flags=re.M)
        public_md = re.sub(r"^> \*\*Status: DRAFT, lawyer later\..*\*\*\n",
            "> **Status: approved legal text, 18 December 2026. Lawyer review comes before live money. Live paid use stays blocked until the verified facts below are published. No lawyer opinion is claimed.**\n",
            public_md, flags=re.M)
        body = md_to_html(public_md)
        if out_name == "privacy.html":
            body += '<p>Our service providers are listed on the <a href="subprocessors.html">Subprocessors</a> page.</p>'
        (WEB / out_name).write_text(page(title, body, out_name))
        print("wrote", out_name)


CLAIMS_COPY = """How we publish numbers. A performance figure prints only when
all of these hold: at least 300 resolved picks in the confidence
bin it describes, at least 30 scored days, a confidence interval
beside the figure, the date it covers, and a link to the ledger
entries it came from. Hit rate is always shown against the
confidence each pick claimed, never alone. Closing-line value
prints only when coverage passes 80 percent, with the coverage
shown beside it. Wins and losses print together, dated, every
morning. Below the bars, we print the bar and the current count,
not the figure. Words we never use for a pick: guaranteed, sure
odds, banker, fixed match, profit, sure win, risk free, 100
percent. Testimonials print only with written permission on
file. No testimonial is published today. No pick is a guaranteed win. 18+. Bet
responsibly."""


def claims_page():
    paras = "<p>" + inline(" ".join(CLAIMS_COPY.split())) + "</p>"
    body = f"""<h1>Defter - Claims and Proof Policy</h1>
{paras}
<p>The bars above are the publishing bars. A code gate also checks every
claim before it prints, with a floor of 30 scored picks, a stated
confidence, closing-line value with its coverage, flat-stake return,
the date, and reproducibility from the ledger. The publishing bars on
this page are stricter than that floor, and the stricter bar wins.</p>
<p>Figures print with their date and interval. The
<a href="ledger.html#dated-chart">dated chart on the ledger evidence
page</a> shows dated counts and progress to each bar. Performance
figures join it only when the bars are met.</p>
<h2 id="evidence-index">Evidence index for public numbers</h2>
<table>
<tr><th>Public number</th><th>Evidence</th></tr>
<tr><td>Scored record, wins and losses, scored days, decisive picks</td>
<td><a href="ledger.html">Ledger evidence page</a>, generated from the scored records aggregate in this repo (app/web-home/calibration.json)</td></tr>
<tr><td>314 market names classified and priced</td>
<td>Count as published on the homepage. No separate catalogue count file lives in this repo yet, so no deeper link is claimed.</td></tr>
<tr><td>0 live proven conversion routes today</td>
<td>Conversion route states in this repo (app/conversion). No route is live proven today, and no conversion link is offered for a refused route.</td></tr>
<tr><td>13 slip categories in the daily report</td>
<td>Daily report category list as published on the homepage.</td></tr>
<tr><td>50 max legs per slip, never padded</td>
<td>Slip builder rule: a slip holds at most 50 legs and short slips stay short.</td></tr>
<tr><td>Tier prices</td>
<td><a href="index.html#pricing">Pricing section</a> on the homepage, with the <a href="refund.html">Refund Policy</a>: payments are final, with a fix or credit if payment succeeds but access does not start.</td></tr>
</table>"""
    (WEB / "claims-policy.html").write_text(page("Defter - Claims and Proof Policy", body, "claims-policy.html"))
    print("wrote claims-policy.html")



def dated_chart(cal, ticker):
    """Dated chart of progress to the claims bars, from repo data only.

    No performance figure prints below its bar: the chart shows dated
    counts and progress to each bar, with wins and losses together.
    """
    s = ticker["summary"]
    # Clamp bar widths to the chart and escape every text value, so a
    # malformed aggregate can neither overflow the chart nor inject
    # markup into the public page.
    days_pct = min(100.0, max(0.0, round(
        100 * cal["scored_days"] / cal["target_days"], 1))) \
        if cal["target_days"] else 0.0
    clv_pct = min(100.0, max(0.0, float(cal["clv_coverage_pct"])))
    updated = html.escape(cal["updated_at"][:10])
    latest = html.escape(str(cal["latest_scored_date"]))
    edition = html.escape(str(ticker["date"]))
    return f"""<h2 id="dated-chart">Dated chart: progress to the publishing bars</h2>
<p>Chart data as at {updated}, latest scored date
{latest}, from app/web-home/calibration.json and the
dated edition record in this repo. The chart shows counts and progress
to each bar. It does not print a hit rate or a closing-line value
figure, because those bars are not met yet.</p>
<svg viewBox="0 0 640 150" width="100%" role="img"
aria-label="Dated chart as at {updated}: {cal["scored_days"]} of {cal["target_days"]} scored days, closing-line coverage {clv_pct} percent against an 80 percent bar">
<text x="0" y="18" font-size="14">Scored days to {latest}: {cal["scored_days"]} of {cal["target_days"]}</text>
<rect x="0" y="26" width="640" height="18" fill="#e3eae5"/>
<rect x="0" y="26" width="{round(6.4 * days_pct, 1)}" height="18" fill="#0b6e3f"/>
<text x="0" y="72" font-size="14">Closing-line coverage as at {updated}: {clv_pct} percent, bar 80 percent</text>
<rect x="0" y="80" width="640" height="18" fill="#e3eae5"/>
<rect x="0" y="80" width="{round(6.4 * clv_pct, 1)}" height="18" fill="#0b6e3f"/>
<line x1="512" y1="76" x2="512" y2="102" stroke="#14201a" stroke-width="2"/>
<text x="0" y="126" font-size="14">Edition {edition}: {s["n_win"]} won, {s["n_loss"]} lost, {s["n_push"]} push</text>
<text x="0" y="146" font-size="14">Cumulative to {latest}: {cal["wins"]:,} won, {cal["losses"]:,} lost</text>
</svg>
<table>
<tr><th>Date</th><th>Scope</th><th>Won</th><th>Lost</th><th>Other</th></tr>
<tr><td>{edition}</td><td>Edition, graded picks</td>
<td>{s["n_win"]} won</td><td>{s["n_loss"]} lost</td>
<td>{s["n_push"]} push, {s["n_graded"]} graded</td></tr>
<tr><td>{latest}</td><td>Cumulative decisive picks</td>
<td>{cal["wins"]:,} won</td><td>{cal["losses"]:,} lost</td>
<td>{cal["decisive_picks"]:,} decisive, {cal["scored_days"]} of {cal["target_days"]} scored days</td></tr>
</table>
<p>Updated {updated}. The next dated row joins this chart when the
calibration aggregate in this repo is regenerated from scored records.</p>
"""


def ledger_page():
    cal = json.loads((WEB / "calibration.json").read_text())
    ticker = json.loads((WEB / "test/fixtures/ticker-hits-2026-12-15.json").read_text())
    s = ticker["summary"]
    days_pct = round(100 * cal["scored_days"] / cal["target_days"], 1)
    clv = cal["clv_record"]["sportybet"]
    body = f"""<h1>Defter - Ledger Evidence</h1>
<p>Dated aggregates from the scored records, generated from
app/web-home/calibration.json in this repo. Updated {html.escape(cal["updated_at"][:10])}.
Latest scored date {latest}. Wins and losses print
together. No figure below its claims bar is printed: the bar and the
current count print instead. See the
<a href="claims-policy.html">Claims and Proof Policy</a>.</p>

<h2 id="edition-{edition}">Edition {edition}</h2>
<p>{s["n_win"]} won, {s["n_loss"]} lost, {s["n_push"]} push, from
{s["n_graded"]} graded picks that day.</p>

<h2 id="scored-days">Scored days</h2>
<p>{cal["scored_days"]} of {cal["target_days"]} scored days. The hit rate
figure is not printed yet: it needs at least 30 scored days, at least
300 resolved picks in each confidence bin, and a confidence interval
beside it.</p>
<div class="bar" role="img" aria-label="{cal["scored_days"]} of {cal["target_days"]} scored days"><i style="width:{days_pct}%"></i></div>

<h2 id="decisive-picks">Hit rate against claimed confidence</h2>
<p>{cal["decisive_picks"]:,} decisive picks so far:
{cal["wins"]:,} won and {cal["losses"]:,} lost, shown together.
Hit rate against the confidence each pick claimed is not printed yet,
sample bars not met. Confidence is interim judgement, checked against
results daily.</p>

<h2 id="clv-coverage">Closing-line value coverage</h2>
<p>Coverage is {cal["clv_coverage_pct"]} percent
({clv["n"]:,} of {clv["denominator"]:,} headline picks with a recorded
close). Closing-line value is not printed yet: it prints only when
coverage passes the 80 percent bar, with the coverage beside it.</p>
<div class="bar" role="img" aria-label="Closing-line value coverage {cal["clv_coverage_pct"]} percent against an 80 percent bar"><i style="width:{cal["clv_coverage_pct"]}%"></i></div>

{dated_chart(cal, ticker)}
<h2>How the ledger works</h2>
<p>Each day bundle is fingerprinted with a hash chain before kickoff.
The score is published against that fingerprint after results, and the
chain is checked so an entry cannot be quietly rewritten. Per-day
fingerprint rows join this page when the daily ledger feed is wired to
it. Until then this page shows the dated aggregates above and claims
no fingerprint it cannot show.</p>"""
    (WEB / "ledger.html").write_text(page("Defter - Ledger Evidence", body, "ledger.html"))
    print("wrote ledger.html")


if __name__ == "__main__":
    legal_pages()
    claims_page()
    ledger_page()
