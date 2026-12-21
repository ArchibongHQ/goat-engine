#!/usr/bin/env python3
"""Statistics inventory spine and reliability picture for the board.

Combined reports research grounding owner lane, 20 December 2026.
The research grounding read and the Engine and verifier decisions
asked for one named spine that carries coverage tiers, freshness
rules, fallback order, the minimum dataset, the expansion order,
and the gaps watchlist together as one wired surface, and for the
reliability diagram with the Brier decomposition on the board the
reader actually reads, rather than hit rate alone.

This module is that spine. It reads only data already on the board
path: the coverage document, the verdict rows, and scored picks
when a scores document is present in the run folder. It invents
nothing. A family with no usable data is named as not publicly
available. Confidence stays interim agent judgement until about
thirty scored days allow fitted calibration, and nothing here
claims calibrated confidence before that gate.

It changes no pick, no rank, no slip, and no code. Oracle is not
touched. The Arbiter is not touched.
"""

import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# One row per statistics family in the spine. The tier says how
# much the analysis leans on the family. The freshness rule says
# how old the data may be before it must be named stale. The
# fallback says what the engine uses when the family is missing,
# in order, so a missing family never becomes an invented value.
# The expansion order says which gap closes first when a lawful
# source appears. Minimum dataset families are the ones a fixture
# needs before its card may read as a full analysis.
SPINE = [
    {"family": "odds", "label": "Offered odds and markets",
     "tier": "core", "minimum": True, "expansion": 0,
     "freshness": "live reprice at booking; odds older than four "
                  "hours need a live reprice pass for slip use",
     "fallback": "no odds means no bet with the reason named; "
                 "odds are never invented"},
    {"family": "xG", "label": "Expected goals",
     "tier": "core", "minimum": False, "expansion": 1,
     "freshness": "season to date rates refreshed each run",
     "fallback": "goals only rates from scored history, labelled "
                 "goals only; external expected goals stays "
                 "provenance only until licensed"},
    {"family": "Elo", "label": "Elo and pi ratings",
     "tier": "core", "minimum": True, "expansion": 2,
     "freshness": "ratings updated from settled results each run",
     "fallback": "league prior strength with shrinkage; league "
                 "points and position are never a rating input"},
    {"family": "availability", "label": "Availability, injuries, line ups",
     "tier": "enrichment", "minimum": False, "expansion": 3,
     "freshness": "as of stamp on every row; line ups only near "
                  "kickoff",
     "fallback": "shrunk line up adjustment with a goalkeeper "
                 "check; missing line ups are named not publicly "
                 "available"},
    {"family": "weather", "label": "Weather",
     "tier": "enrichment", "minimum": False, "expansion": 4,
     "freshness": "forecast for kickoff hour, fetched each run",
     "fallback": "no weather adjustment; the card names weather "
                 "as not publicly available"},
    {"family": "news", "label": "Verified news",
     "tier": "context", "minimum": False, "expansion": 5,
     "freshness": "verified rows only, dated inside the run window",
     "fallback": "no news weight moves without scored evidence "
                 "and an approved rule change"},
    {"family": "odds age", "label": "Odds age stamp",
     "tier": "core", "minimum": True, "expansion": 6,
     "freshness": "retrieval time printed in the header and per leg",
     "fallback": "unknown age is named unknown, never read as fresh"},
]

GAP_SHARE = 0.5  # below half usable, a family joins the watchlist


def _esc(value):
    return html.escape(str(value), quote=True)


def _coverage_shares(verdicts):
    """Usable share per spine family from the verdict rows.

    Reuses the board coverage vector so the spine and the fixture
    cards can never disagree about what present means.
    """
    try:
        import board_presentation
    except Exception:
        board_presentation = None
    rows = [v for v in verdicts or [] if isinstance(v, dict)]
    counts = {}
    for row in rows:
        if board_presentation is not None:
            result = board_presentation.coverage_vector(row)
            vector = result.get("vector") if isinstance(
                result, dict) else {}
            vector = vector if isinstance(vector, dict) else {}
        else:
            vector = {}
        for family in ("xG", "Elo", "availability", "weather",
                       "news", "odds age"):
            if vector.get(family) == "present":
                counts[family] = counts.get(family, 0) + 1
        if row.get("verdict") in ("SELECTION", "NO_BET", "NO BET") \
                or row.get("odds") or row.get("markets"):
            counts["odds"] = counts.get("odds", 0) + 1
    total = len(rows)
    shares = {}
    for entry in SPINE:
        family = entry["family"]
        present = counts.get(family, 0)
        shares[family] = {
            "present": present, "total": total,
            "share": (present / total) if total else None,
        }
    return shares


def build_spine(coverage, verdicts):
    """The spine record for one board, computed from board data."""
    shares = _coverage_shares(verdicts)
    payload = (coverage or {}).get("payload_coverage")
    families = []
    gaps = []
    minimum_missing = []
    for entry in SPINE:
        share = shares[entry["family"]]
        row = dict(entry)
        row.update(share)
        if isinstance(payload, dict) and isinstance(
                payload.get(entry["family"]), dict):
            row["payload_nonempty_share"] = payload[
                entry["family"]].get("nonempty_share")
        if share["share"] is None or share["share"] < GAP_SHARE:
            gaps.append(entry["family"])
            row["state"] = "gap: not publicly available at usable "
            row["state"] += "coverage on this board"
        else:
            row["state"] = "usable on this board"
        if entry["minimum"] and entry["family"] in gaps:
            minimum_missing.append(entry["family"])
        families.append(row)
    gaps.sort(key=lambda name: next(
        e["expansion"] for e in SPINE if e["family"] == name))
    return {
        "families": families,
        "gaps_watchlist": gaps,
        "minimum_dataset": [e["family"] for e in SPINE
                            if e["minimum"]],
        "minimum_missing": minimum_missing,
        "expansion_order": [e["family"] for e in sorted(
            SPINE, key=lambda e: e["expansion"])],
        "fixtures": shares["odds"]["total"],
    }


def reliability_record(picks):
    """Reliability bins and Brier decomposition from scored picks.

    Returns None with a named reason when no decisive scored picks
    exist yet, so the board prints the honest gap instead of a
    picture drawn from nothing.
    """
    try:
        import calibration_diagnostics as diag
    except Exception:
        return None, "calibration diagnostics module unavailable"
    pairs, skipped = diag.decisive_pairs(picks or [])
    if not pairs:
        return None, ("no decisive scored picks in the run folder "
                      "yet; the reliability picture waits for scored "
                      "evidence and confidence stays interim agent "
                      "judgement until about thirty scored days "
                      "allow fitted calibration")
    _, blocks = diag.pav_fit(pairs)
    decomposition = diag.mcb_dsc_unc(pairs)
    return {
        "n": len(pairs),
        "skipped": skipped,
        "bins": blocks,
        "decomposition": decomposition,
        "brier": diag.brier_score(pairs),
    }, None


def _reliability_svg(bins):
    """Inline reliability picture: claimed chance against observed
    share per bin, with the honest diagonal. Plain shapes only, so
    it renders the same on a phone and on a desktop."""
    size, pad = 260, 28
    plot = size - 2 * pad

    def xy(x, y):
        return (pad + x * plot, size - pad - y * plot)

    parts = [
        "<svg width='%d' height='%d' viewBox='0 0 %d %d' "
        "role='img' aria-label='Reliability picture: claimed chance "
        "against observed share'>" % (size, size, size, size),
        "<rect x='%d' y='%d' width='%d' height='%d' fill='none' "
        "stroke='currentColor' stroke-width='1'/>" % (pad, pad, plot, plot),
    ]
    x1, y1 = xy(0, 0)
    x2, y2 = xy(1, 1)
    parts.append(
        "<line x1='%.1f' y1='%.1f' x2='%.1f' y2='%.1f' "
        "stroke='currentColor' stroke-dasharray='4 3'/>" % (x1, y1, x2, y2))
    for block in bins or []:
        cx, cy = xy(block["p_mean"], block["y_mean"])
        radius = max(3.0, min(9.0, 2.0 + block["n"] ** 0.5 / 2.0))
        parts.append(
            "<circle cx='%.1f' cy='%.1f' r='%.1f' fill='#2E96FF'>"
            "<title>claimed %.1f%%, observed %.1f%%, %d picks</title>"
            "</circle>" % (cx, cy, radius, block["p_mean"] * 100,
                           block["y_mean"] * 100, block["n"]))
    parts.append(
        "<text x='%d' y='%d' font-size='10' fill='currentColor'>"
        "claimed chance</text>" % (pad, size - 6))
    parts.append(
        "<text x='2' y='%d' font-size='10' fill='currentColor'>"
        "observed</text>" % pad)
    parts.append("</svg>")
    return "".join(parts)


def render_html(coverage, verdicts, picks=None):
    """Board section: spine table, gaps watchlist, reliability."""
    spine = build_spine(coverage, verdicts)
    rows = []
    for row in spine["families"]:
        share = row["share"]
        share_txt = ("not publicly available" if share is None
                     else "%.1f%% (%d/%d)" % (share * 100,
                                              row["present"],
                                              row["total"]))
        rows.append(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
            "<td>%s</td><td>%s</td></tr>" % (
                _esc(row["label"]), _esc(row["tier"]),
                _esc(share_txt), _esc(row["freshness"]),
                _esc(row["fallback"]), _esc(row["state"])))
    gaps = spine["gaps_watchlist"]
    gap_txt = (", ".join(gaps) if gaps else "none on this board")
    minimum_txt = ", ".join(spine["minimum_dataset"])
    if spine["minimum_missing"]:
        minimum_txt += ("; missing at usable coverage on this "
                        "board: " + ", ".join(spine["minimum_missing"])
                        + ", so affected cards are thin and must "
                          "read as thin")
    else:
        minimum_txt += "; all present at usable coverage on this board"
    parts = [
        "<h3>Statistics inventory spine</h3>",
        "<p class='note'>One named spine for every statistics "
        "family: its tier, its usable share on this board, its "
        "freshness rule, and its fallback order when the family is "
        "missing. A missing family is named not publicly "
        "available and is never invented. Minimum dataset: %s. "
        "Gaps watchlist in expansion order: %s.</p>"
        % (_esc(minimum_txt), _esc(gap_txt)),
        "<table><thead><tr><th>Family</th><th>Tier</th>"
        "<th>Usable share</th><th>Freshness rule</th>"
        "<th>Fallback order</th><th>State</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table>",
    ]
    record, reason = reliability_record(picks)
    parts.append("<h3>Reliability picture and Brier decomposition</h3>")
    if record is None:
        parts.append(
            "<p class='note'>Reliability picture unavailable: %s.</p>"
            % _esc(reason))
    else:
        decomp = record["decomposition"]
        parts.append(_reliability_svg(record["bins"]))
        parts.append(
            "<p class='note'>Scored decisive picks: %d. Brier score "
            "%.4f, which is the mean squared gap between claimed "
            "chance and outcome, lower is better. Decomposition: "
            "miscalibration %.4f, discrimination %.4f, uncertainty "
            "%.4f, and miscalibration minus discrimination plus "
            "uncertainty equals the Brier score. Log loss stays the "
            "primary gate metric; this picture is the reliability "
            "read beside it, never a calibrated claim before the "
            "scored days gate.</p>" % (
                record["n"], record["brier"] or 0.0,
                decomp["mcb"] or 0.0, decomp["dsc"] or 0.0,
                decomp["unc"] or 0.0))
    return "\n".join(parts)
