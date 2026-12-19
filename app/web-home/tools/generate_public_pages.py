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
       "padding:0 1rem;line-height:1.55;color:#14201a;background:#fff}"
       "a{color:#0b6e3f}.bar{height:.7rem;background:#e3eae5;border-radius:.35rem}"
       ".bar i{display:block;height:100%;background:#0b6e3f;border-radius:.35rem}"
       "table{border-collapse:collapse}td,th{border:1px solid #cbd6ce;padding:.4rem .7rem;text-align:left}"
       "footer{margin-top:3rem;font-size:.9rem;color:#44524a}")


def page(title, body):
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>\n<body>\n"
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
        md = md.replace(BANNER_OLD, BANNER_NEW)
        md = md.replace(STATUS_OLD, STATUS_NEW)
        md = md.replace(SUB_STATUS_OLD, STATUS_NEW)
        assert "No lawyer opinion exists" not in md, src
        title = md.splitlines()[0].lstrip("# ").strip()
        body = md_to_html(md)
        if out_name == "privacy.html":
            body += '<p>Our service providers are listed on the <a href="subprocessors.html">Subprocessors</a> page.</p>'
        (WEB / out_name).write_text(page(title, body))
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
file. Example testimonials are labelled as examples and are not
subscriber quotes. No pick is a guaranteed win. 18+. Bet
responsibly."""


def claims_page():
    paras = "<p>" + inline(" ".join(CLAIMS_COPY.split())) + "</p>"
    body = f"""<h1>Claims and Proof Policy</h1>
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
    (WEB / "claims-policy.html").write_text(page("Claims and Proof Policy", body))
    print("wrote claims-policy.html")



def dated_chart(cal, ticker):
    """Dated chart of progress to the claims bars, from repo data only.

    No performance figure prints below its bar: the chart shows dated
    counts and progress to each bar, with wins and losses together.
    """
    s = ticker["summary"]
    days_pct = round(100 * cal["scored_days"] / cal["target_days"], 1)
    clv_pct = cal["clv_coverage_pct"]
    updated = html.escape(cal["updated_at"][:10])
    return f"""<h2 id="dated-chart">Dated chart: progress to the publishing bars</h2>
<p>Chart data as at {updated}, latest scored date
{cal["latest_scored_date"]}, from app/web-home/calibration.json and the
dated edition record in this repo. The chart shows counts and progress
to each bar. It does not print a hit rate or a closing-line value
figure, because those bars are not met yet.</p>
<svg viewBox="0 0 640 150" width="100%" role="img"
aria-label="Dated chart as at {updated}: {cal["scored_days"]} of {cal["target_days"]} scored days, closing-line coverage {clv_pct} percent against an 80 percent bar">
<text x="0" y="18" font-size="14">Scored days to {cal["latest_scored_date"]}: {cal["scored_days"]} of {cal["target_days"]}</text>
<rect x="0" y="26" width="640" height="18" fill="#e3eae5"/>
<rect x="0" y="26" width="{round(6.4 * days_pct, 1)}" height="18" fill="#0b6e3f"/>
<text x="0" y="72" font-size="14">Closing-line coverage as at {updated}: {clv_pct} percent, bar 80 percent</text>
<rect x="0" y="80" width="640" height="18" fill="#e3eae5"/>
<rect x="0" y="80" width="{round(6.4 * clv_pct, 1)}" height="18" fill="#0b6e3f"/>
<line x1="512" y1="76" x2="512" y2="102" stroke="#14201a" stroke-width="2"/>
<text x="0" y="126" font-size="14">Edition {ticker["date"]}: {s["n_win"]} won, {s["n_loss"]} lost, {s["n_push"]} push</text>
<text x="0" y="146" font-size="14">Cumulative to {cal["latest_scored_date"]}: {cal["wins"]:,} won, {cal["losses"]:,} lost</text>
</svg>
<table>
<tr><th>Date</th><th>Scope</th><th>Won</th><th>Lost</th><th>Other</th></tr>
<tr><td>{ticker["date"]}</td><td>Edition, graded picks</td>
<td>{s["n_win"]} won</td><td>{s["n_loss"]} lost</td>
<td>{s["n_push"]} push, {s["n_graded"]} graded</td></tr>
<tr><td>{cal["latest_scored_date"]}</td><td>Cumulative decisive picks</td>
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
    body = f"""<h1>Ledger Evidence</h1>
<p>Dated aggregates from the scored records, generated from
app/web-home/calibration.json in this repo. Updated {html.escape(cal["updated_at"][:10])}.
Latest scored date {cal["latest_scored_date"]}. Wins and losses print
together. No figure below its claims bar is printed: the bar and the
current count print instead. See the
<a href="claims-policy.html">Claims and Proof Policy</a>.</p>

<h2 id="edition-{ticker["date"]}">Edition {ticker["date"]}</h2>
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
    (WEB / "ledger.html").write_text(page("Ledger Evidence", body))
    print("wrote ledger.html")


if __name__ == "__main__":
    legal_pages()
    claims_page()
    ledger_page()
